#!/usr/bin/env python3
"""Collect RSS/RSSHub items, retrieve public article text, analyze, archive and send."""
from __future__ import annotations

import calendar
import hashlib
import html
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import requests
import trafilatura
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "config" / "sources.yml"
STATE_FILE = ROOT / "data" / "state.json"
ARCHIVE_DIR = ROOT / "data" / "archive"
UTC = timezone.utc
SHANGHAI = ZoneInfo("Asia/Shanghai")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "GlobalPoliticalEconomyDigest/1.0 (+RSS aggregation; contact: repository owner)"})

KEYWORDS = [
    "government", "president", "election", "diplomacy", "sanction", "tariff",
    "military", "war", "conflict", "ceasefire", "energy", "oil", "gas",
    "debt", "fiscal", "central bank", "interest rate", "inflation", "currency",
    "capital", "trade", "supply chain", "semiconductor", "export control",
    "china", "chinese", "beijing", "taiwan", "europe", "united states",
    "investment", "imf", "world bank", "shipping", "commodity"
]
NOISE = ("sports", "celebrity", "entertainment", "horoscope", "recipe", "football results")


def log(message: str) -> None:
    print(message, flush=True)


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception as exc:
            log(f"[WARN] State file unreadable; starting with empty state: {exc}")
    return {"sent_ids": [], "last_run": None}


def story_id(link: str, title: str) -> str:
    return hashlib.sha256((link.strip() or title.strip()).encode("utf-8")).hexdigest()


def clean_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def parse_date(entry) -> datetime | None:
    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                from email.utils import parsedate_to_datetime
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                return dt.astimezone(UTC)
            except Exception:
                try:
                    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=UTC)
                    return dt.astimezone(UTC)
                except Exception:
                    pass
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        return datetime.fromtimestamp(calendar.timegm(parsed), UTC)
    return None


def load_source_url(source: dict, base_url: str) -> str:
    if source.get("type") == "rsshub":
        route = source.get("route", "")
        if not route.startswith("/"):
            raise ValueError(f"RSSHub route must start with '/': {route}")
        return base_url.rstrip("/") + route
    return source.get("url", "")


def relevance(title: str, summary: str, weight: int) -> int:
    text = f" {title} {summary} ".lower()
    score = weight
    score += min(sum(1 for word in KEYWORDS if word in text), 10)
    if any(word in text for word in NOISE):
        score -= 8
    return score


def collect(hours_back: int, max_stories: int, state: dict) -> list[dict]:
    config = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
    rsshub_primary = os.environ.get("RSSHUB_BASE_URL", config.get("rsshub_base_url", "https://hub.slarker.me")).rstrip("/")
    rsshub_instances = [rsshub_primary] + [
        str(item).rstrip("/") for item in config.get("rsshub_fallback_instances", [])
        if str(item).rstrip("/") != rsshub_primary
    ]
    cutoff = datetime.now(UTC) - timedelta(hours=hours_back)
    seen = set(state.get("sent_ids", []))
    found: dict[str, dict] = {}
    stats = {"ok": 0, "failed": 0, "undated": 0, "old": 0, "entries": 0}

    for source in config.get("sources", []):
        name = source.get("name", "Unknown")
        try:
            if source.get("type") == "rsshub":
                route = source.get("route", "")
                if not route.startswith("/"):
                    raise ValueError(f"RSSHub route must start with '/': {route}")
                candidate_urls = [base + route for base in rsshub_instances]
            else:
                native_url = source.get("url", "")
                candidate_urls = [native_url] if native_url else []
            if not candidate_urls:
                raise ValueError("source has no configured feed URL")
            feed = None
            url = ""
            errors = []
            for candidate_url in candidate_urls:
                try:
                    response = SESSION.get(candidate_url, timeout=25)
                    response.raise_for_status()
                    parsed_feed = feedparser.parse(response.content)
                    if not parsed_feed.entries:
                        raise RuntimeError(f"feed returned no entries (bozo={getattr(parsed_feed, 'bozo', False)})")
                    feed, url = parsed_feed, candidate_url
                    break
                except Exception as source_error:
                    errors.append(f"{candidate_url}: {type(source_error).__name__}: {source_error}")
            if feed is None:
                raise RuntimeError("all configured feed endpoints failed: " + " | ".join(errors))
            stats["ok"] += 1
            log(f"[RSS OK] {name}: {len(feed.entries)} entries | {url}")
            for entry in feed.entries:
                stats["entries"] += 1
                title = clean_text(entry.get("title", ""))
                link = entry.get("link", "")
                if not title or not link:
                    continue
                published = parse_date(entry)
                if published is None:
                    stats["undated"] += 1
                    continue
                if published < cutoff:
                    stats["old"] += 1
                    continue
                summary = clean_text(entry.get("summary", "") or entry.get("description", ""))[:3500]
                sid = story_id(link, title)
                if sid in seen:
                    continue
                score = relevance(title, summary, int(source.get("weight", 1)))
                if score < 3:
                    continue
                item = {
                    "id": sid, "title": title, "link": link, "summary": summary,
                    "source": name, "source_type": source.get("type", "rss"),
                    "region": source.get("region", "global"),
                    "section_hint": source.get("section", ""),
                    "published": published.isoformat(), "score": score,
                }
                found.setdefault(sid, item)
        except Exception as exc:
            stats["failed"] += 1
            log(f"[RSS FAIL] {name}: {type(exc).__name__}: {exc}")

    ranked = sorted(found.values(), key=lambda item: (item["score"], item["published"]), reverse=True)
    selected = ranked[:max_stories]
    log("[COLLECT] " + json.dumps({**stats, "new_candidates": len(found), "selected": len(selected)}, ensure_ascii=False))
    return selected


def retrieve_public_text(story: dict) -> dict:
    """Fetch publicly accessible article text; do not bypass paywalls or access controls."""
    try:
        downloaded = trafilatura.fetch_url(story["link"])
        if not downloaded:
            story["full_text"] = ""
            story["full_text_status"] = "未取得（网页不可访问或请求失败）"
            return story
        extracted = trafilatura.extract(
            downloaded, include_comments=False, include_tables=False,
            favor_precision=True, deduplicate=True
        )
        if extracted and len(extracted.strip()) >= 500:
            story["full_text"] = extracted.strip()[:12000]
            story["full_text_status"] = "已取得公开网页正文（截取最多 12000 字）"
        else:
            story["full_text"] = ""
            story["full_text_status"] = "未取得有效正文，使用 RSS 摘要；可能为动态页面、付费墙或正文抽取失败"
    except Exception as exc:
        story["full_text"] = ""
        story["full_text_status"] = f"未取得（抽取错误：{type(exc).__name__}）"
    return story


def token_set(text: str) -> set[str]:
    # English-language source headlines; retain meaningful alphanumeric tokens.
    return {token for token in re.findall(r"[a-zA-Z0-9]{3,}", text.lower())
            if token not in {"the", "and", "for", "with", "from", "that", "this", "after", "over"}}


def build_event_groups(stories: list[dict]) -> list[dict]:
    """Conservative headline overlap grouping; never claims independent verification by itself."""
    groups: list[list[dict]] = []
    for story in stories:
        words = token_set(story["title"])
        best_group = None
        best_score = 0.0
        for group in groups:
            other_words = set().union(*(token_set(x["title"]) for x in group))
            union = words | other_words
            score = len(words & other_words) / len(union) if union else 0
            if score > best_score:
                best_score, best_group = score, group
        if best_group is not None and best_score >= 0.28:
            best_group.append(story)
        else:
            groups.append([story])

    output = []
    for index, group in enumerate(groups, 1):
        distinct_sources = sorted({x["source"] for x in group})
        output.append({
            "event_id": f"E{index:02d}",
            "story_ids": [x["id"] for x in group],
            "source_count": len(distinct_sources),
            "sources": distinct_sources,
            "cross_source_status": "有多个独立媒体/机构来源，仍需逐条核对事实一致性" if len(distinct_sources) > 1
                else "当前仅一个来源，未形成多源交叉验证",
        })
    return output


def call_ai(stories: list[dict], event_groups: list[dict]) -> dict:
    api_key = os.environ.get("AI_API_KEY", "")
    base_url = os.environ.get("AI_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
    model = os.environ.get("AI_MODEL", "google/gemini-3.8-flash")
    if not api_key:
        raise RuntimeError("缺少 OPENROUTER_API_KEY；请在 GitHub Actions Secrets 中创建该密钥。")
    compact = [{
        "id": s["id"], "title": s["title"], "source": s["source"],
        "published_utc": s["published"], "rss_summary": s["summary"],
        "public_article_text": s["full_text"], "full_text_status": s["full_text_status"],
        "url": s["link"], "section_hint": s["section_hint"]
    } for s in stories]
    system = """你是严谨的全球政治经济情报分析员。只能依据输入材料，不得编造事实、幕后操盘者、隐秘关系、动机或因果链。
输出合法 JSON，且只能包含以下结构：
{
 "daily_judgment":"今日总判断；证据不足须明确写证据不足",
 "stories":[
  {"id":"必须原样对应输入ID","section":"国际政治/地缘战略/政治经济","subtopic":"对应模板中的具体子项",
   "headline_zh":"中文标题","facts":"只写材料能支持的事实，注明来源和时间",
   "signal":"可观察信号；区分事实和推断",
   "known_interests":"材料明确披露的参与方、立场或利益",
   "inference":"基于材料的有限推断；没有依据写暂无足够证据",
   "counter_evidence":"可能推翻该判断的证据或替代解释",
   "china_short":"短期影响","china_medium":"中期影响","china_long":"长期影响",
   "confidence":"高/中/低"}
 ],
 "section4_signals":["重点信号及其可观察指标"],
 "section5_interests":["推动方/受益方/成本承担方；每项标注事实或推断"],
 "section6_countercheck":["反向验证问题、可能的反证和下一步需要查证的来源"],
 "section7_china_impact":{"short":"短期","medium":"中期","long":"长期"}
}
固定分类边界：
国际政治：美国外交政策变化、中美关系新动向、欧洲政治格局变化。
地缘战略：国际冲突与军事动态、能源与战略资源博弈、全球供应链变化。
政治经济：全球资本流动、各国财政与债务、货币政策变化。
不得增加第四个新闻大类。不要把相关性写成因果，不要把单一来源写成多源证实。
输入附有按标题相似度初步聚合的事件组；聚合只用于提示线索，不能视为事实核实。只有不同来源实际报道同一事实时，才可称交叉印证。
每条新闻保留原始 ID；不要遗漏、不要新增。中文简洁，避免空洞套话。"""
    user = (
        "请按固定结构分析。先逐条核对来源数量、原文正文状态和证据边界，再给综合判断。"
        "\n事件聚合线索：" + json.dumps(event_groups, ensure_ascii=False) +
        "\n新闻材料：" + json.dumps(compact, ensure_ascii=False)
    )
    payload = {
        "model": model, "temperature": 0.2,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "provider": {"zdr": True, "data_collection": "deny"}
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    response = SESSION.post(f"{base_url}/chat/completions", headers=headers,
                            json={**payload, "response_format": {"type": "json_object"}}, timeout=240)
    if response.status_code in (400, 422):
        # Some OpenAI-compatible providers reject JSON mode; retry without that optional field.
        response = SESSION.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=240)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    result = json.loads(content)
    expected = {s["id"] for s in stories}
    returned = {s.get("id") for s in result.get("stories", [])}
    if returned != expected:
        missing = expected - returned
        extra = returned - expected
        raise RuntimeError(f"AI 新闻 ID 不匹配；遗漏 {len(missing)} 条，新增 {len(extra)} 条。拒绝发送不完整报告。")
    return result


def category_label(section: str) -> str:
    return section if section in ("国际政治", "地缘战略", "政治经济") else "待分类"


def render_report(stories: list[dict], analysis: dict, event_groups: list[dict]) -> str:
    by_id = {item["id"]: item for item in analysis["stories"]}
    group_by_id = {}
    for group in event_groups:
        for sid in group["story_ids"]:
            group_by_id[sid] = group
    now = datetime.now(SHANGHAI)
    lines = [
        "【全球政治经济情报日报】",
        f"日期：{now:%Y-%m-%d}",
        "",
        "一、国际政治",
        "1. 美国外交政策变化",
        "2. 中美关系新动向",
        "3. 欧洲政治格局变化",
        ""
    ]
    subtopics = {
        "国际政治": ["美国外交政策变化", "中美关系新动向", "欧洲政治格局变化"],
        "地缘战略": ["国际冲突与军事动态", "能源与战略资源博弈", "全球供应链变化"],
        "政治经济": ["全球资本流动", "各国财政与债务", "货币政策变化"],
    }
    ordered = sorted(stories, key=lambda x: (x["score"], x["published"]), reverse=True)
    for section, heading in [("国际政治", "一、国际政治"), ("地缘战略", "二、地缘战略"), ("政治经济", "三、政治经济")]:
        if section != "国际政治":
            lines.extend(["", heading])
            lines.extend([f"{i}. {topic}" for i, topic in enumerate(subtopics[section], 1)])
        selected = [s for s in ordered if category_label(by_id[s["id"]].get("section", "")) == section]
        for story in selected:
            item = by_id[story["id"]]
            group = group_by_id[story["id"]]
            published = datetime.fromisoformat(story["published"]).astimezone(SHANGHAI).strftime("%m-%d %H:%M")
            lines.extend([
                "",
                f"【{item.get('subtopic', section)}】{item.get('headline_zh', story['title'])}",
                f"事实：{item.get('facts', '材料不足，无法形成事实摘要。')}",
                f"来源：{story['source']}｜发布时间：{published}",
                f"正文状态：{story['full_text_status']}",
                f"交叉验证：{group['cross_source_status']}；来源数 {group['source_count']}（{', '.join(group['sources'])}）",
                f"原文链接：{story['link']}",
                f"分析信号：{item.get('signal', '待验证')}",
                f"已知利益：{item.get('known_interests', '材料未披露')}",
                f"有限推断：{item.get('inference', '暂无足够证据')}",
                f"反向验证：{item.get('counter_evidence', '需要补充独立材料')}",
                f"分析置信度：{item.get('confidence', '低')}"
            ])

    def add_list(title: str, values) -> None:
        lines.extend(["", title])
        if not values:
            lines.append("暂无足够证据形成可靠判断。")
        else:
            lines.extend([f"- {value}" for value in values])

    add_list("四、重点信号\n哪些事情值得持续观察？", analysis.get("section4_signals", []))
    add_list("五、利益关系分析\n谁在推动？谁获得利益？谁承担成本？", analysis.get("section5_interests", []))
    add_list("六、反向验证\n有哪些证据可能推翻当前判断？", analysis.get("section6_countercheck", []))
    impact = analysis.get("section7_china_impact", {})
    lines.extend([
        "", "七、对中国的影响",
        f"短期：{impact.get('short', '证据不足，暂无法判断。')}",
        f"中期：{impact.get('medium', '证据不足，暂无法判断。')}",
        f"长期：{impact.get('long', '证据不足，暂无法判断。')}",
        "", "今日总判断：", analysis.get("daily_judgment", "证据不足，暂不下结论。")
    ])
    return "\n".join(lines).strip()


def split_telegram(text: str, limit: int = 3600) -> list[str]:
    chunks, current = [], ""
    for paragraph in text.split("\n"):
        if len(paragraph) > limit:
            if current:
                chunks.append(current)
                current = ""
            while len(paragraph) > limit:
                chunks.append(paragraph[:limit])
                paragraph = paragraph[limit:]
            current = paragraph
            continue
        candidate = (current + "\n" + paragraph).strip()
        if len(candidate) > limit and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def telegram_send(report: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise RuntimeError("缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID。")
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    for chunk in split_telegram(report):
        response = SESSION.post(endpoint, json={
            "chat_id": chat_id, "text": chunk, "disable_web_page_preview": True
        }, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("ok") is not True:
            raise RuntimeError(f"Telegram API 未确认送达：{body}")


def archive_report(report: str) -> Path:
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    path = ARCHIVE_DIR / f"{datetime.now(SHANGHAI):%Y-%m-%d}.md"
    path.write_text(report + "\n", encoding="utf-8")
    return path


def main() -> int:
    hours = int(os.environ.get("HOURS_BACK", "30"))
    limit = int(os.environ.get("MAX_STORIES", "18"))
    state = load_state()
    stories = collect(hours, limit, state)
    if not stories:
        log("[STOP] 没有采集到可用的新新闻；不发送空洞的日报，也不写入已发送 ID。")
        state["last_run"] = datetime.now(UTC).isoformat()
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    log(f"[ARTICLE] Attempting public-text extraction for {len(stories)} stories.")
    stories = [retrieve_public_text(story) for story in stories]
    groups = build_event_groups(stories)
    analysis = call_ai(stories, groups)
    report = render_report(stories, analysis, groups)

    # Archive only after the Telegram API confirms every message was accepted.
    telegram_send(report)
    archived = archive_report(report)
    state["sent_ids"] = (list(state.get("sent_ids", [])) + [s["id"] for s in stories])[-5000:]
    state["last_run"] = datetime.now(UTC).isoformat()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[SUCCESS] Telegram accepted report; archive saved: {archived}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        log(f"[ERROR] {type(exc).__name__}: {exc}")
        raise
