#!/usr/bin/env python3
"""Fetch RSS news, rank and deduplicate stories, analyze in Chinese, send Telegram digest."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import feedparser
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "config" / "sources.yml"
STATE_FILE = ROOT / "data" / "state.json"
UTC = timezone.utc

KEYWORDS = {
    "geopolitics": ["war", "military", "sanction", " nato", "missile", "border", "ceasefire",
                    "diplomacy", "election", "coup", "security", "tariff", "trade war"],
    "political_economy": ["central bank", "interest rate", "inflation", "debt", "fiscal",
                          "currency", "energy", "oil", "gas", "supply chain", "semiconductor",
                          "export control", "investment", "recession", "imf", "world bank"],
    "china_impact": ["china", "chinese", "beijing", "taiwan", "south china sea", "yuan",
                     "renminbi", "asia", "rare earth", "trade"],
}
NOISE = ["sports", "celebrity", "entertainment", "horoscope", "recipe"]


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"sent_ids": [], "last_run": None}


def story_id(link: str, title: str) -> str:
    return hashlib.sha256((link or title).encode("utf-8")).hexdigest()


def parse_date(entry: Any) -> datetime:
    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                return dt.astimezone(UTC)
            except Exception:
                pass
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        return datetime.fromtimestamp(time.mktime(parsed), UTC)
    return datetime.now(UTC)


def clean_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def relevance(title: str, summary: str, weight: int) -> int:
    text = f" {title} {summary} ".lower()
    score = weight
    for group, words in KEYWORDS.items():
        hits = sum(1 for word in words if word in text)
        score += min(hits, 5) * (3 if group == "geopolitics" else 2)
    if any(word in text for word in NOISE):
        score -= 8
    return score


def collect(hours_back: int, max_stories: int, state: dict[str, Any]) -> list[dict[str, Any]]:
    config = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
    cutoff = datetime.now(UTC) - timedelta(hours=hours_back)
    seen = set(state.get("sent_ids", []))
    found: dict[str, dict[str, Any]] = {}

    for source in config.get("sources", []):
        name, url = source.get("name", "Unknown"), source.get("url")
        if not url:
            continue
        try:
            feed = feedparser.parse(url, request_headers={"User-Agent": "GlobalIntelligenceDaily/1.0"})
            if getattr(feed, "bozo", False) and not feed.entries:
                print(f"[WARN] RSS parse failed: {name}: {feed.bozo_exception}")
                continue
            for entry in feed.entries:
                title = clean_text(entry.get("title", ""))
                link = entry.get("link", "")
                if not title or not link:
                    continue
                published = parse_date(entry)
                if published < cutoff:
                    continue
                summary = clean_text(entry.get("summary", "") or entry.get("description", ""))[:1800]
                sid = story_id(link, title)
                if sid in seen:
                    continue
                score = relevance(title, summary, int(source.get("weight", 1)))
                if score < 4:
                    continue
                item = {
                    "id": sid, "title": title, "link": link, "summary": summary,
                    "source": name, "region": source.get("region", "global"),
                    "published": published.isoformat(), "score": score,
                }
                if sid not in found or score > found[sid]["score"]:
                    found[sid] = item
        except Exception as exc:
            print(f"[WARN] RSS source failed: {name}: {exc}")

    ranked = sorted(found.values(), key=lambda x: (x["score"], x["published"]), reverse=True)
    return ranked[:max_stories]


def analyze(stories: list[dict[str, Any]]) -> dict[str, Any]:
    api_key = os.environ.get("AI_API_KEY", "")
    base_url = os.environ.get("AI_BASE_URL", "").rstrip("/")
    model = os.environ.get("AI_MODEL", "")
    if not (api_key and base_url and model):
        raise RuntimeError("Missing AI_API_KEY, AI_BASE_URL or AI_MODEL GitHub Secrets.")

    compact = [{
        "id": s["id"], "title": s["title"], "source": s["source"],
        "published": s["published"], "summary": s["summary"], "url": s["link"]
    } for s in stories]
    system = """你是严谨的国际政治经济新闻分析员。只根据输入材料分析，不得编造事实、动机、幕后操盘者或因果关系。
输出必须是合法 JSON，不要 Markdown 代码围栏，结构为：
{"briefing":"不超过120字的今日总判断","stories":[
{"id":"原样保留输入id","category":"国际政治/地缘战略/政治经济/市场与资源","headline_zh":"中文标题","summary_zh":"2句事实摘要",
"signal":"这条新闻释放的可观察信号；若证据不足写待验证",
"interests":"明确区分已知参与方利益与推测，不得臆测隐秘关系",
"countercheck":"至少给出一个可能推翻当前解读的证据或替代解释",
"china_impact":"对中国的可能影响；无直接证据则说明不确定",
"confidence":"高/中/低"}]}
规则：新闻事实与分析分开；不能把媒体评论写成事实；不能把时间相关性写成因果；不同来源观点冲突时指出冲突。每条内容精炼。"""
    user = "请分析以下新闻，所有 id 必须原样保留，不能遗漏或新增：\n" + json.dumps(compact, ensure_ascii=False)
    response = requests.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": model, "temperature": 0.2, "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=180,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def telegram_send(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID GitHub Secrets.")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    # Telegram message limit is 4096 characters; split at safe paragraph boundaries.
    chunks, current = [], ""
    for paragraph in text.split("\n\n"):
        candidate = (current + "\n\n" + paragraph).strip()
        if len(candidate) > 3800 and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    for chunk in chunks:
        resp = requests.post(url, json={"chat_id": chat_id, "text": chunk,
                                        "disable_web_page_preview": True}, timeout=30)
        resp.raise_for_status()
        if not resp.json().get("ok"):
            raise RuntimeError(f"Telegram API rejected message: {resp.text[:500]}")


def render(stories: list[dict[str, Any]], analysis: dict[str, Any]) -> str:
    by_id = {x.get("id"): x for x in analysis.get("stories", [])}
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M")
    lines = [f"🌍 全球政治经济情报日报｜{now}", "", analysis.get("briefing", "今日重点新闻与信号"), ""]
    categories = ["国际政治", "地缘战略", "政治经济", "市场与资源"]
    ordered = sorted(stories, key=lambda x: x["score"], reverse=True)
    for category in categories:
        selected = [s for s in ordered if (by_id.get(s["id"], {}).get("category") == category)]
        if not selected:
            continue
        lines.extend([f"【{category}】", ""])
        for s in selected:
            a = by_id.get(s["id"], {})
            lines.append(f"• {a.get('headline_zh') or s['title']}")
            lines.append(f"事实：{a.get('summary_zh', s['summary'][:240] or '原文摘要未提供')}")
            lines.append(f"信号：{a.get('signal', '待验证')}")
            lines.append(f"利益关系：{a.get('interests', '材料不足，暂不判断')}")
            lines.append(f"反向验证：{a.get('countercheck', '需补充独立来源')}")
            lines.append(f"对中国影响：{a.get('china_impact', '暂无法判断')}")
            lines.append(f"置信度：{a.get('confidence', '低')}｜来源：{s['source']}")
            lines.append(f"原文：{s['link']}")
            lines.append("")
    # Keep a source list even if the model omitted or misclassified any story.
    rendered = "\n".join(lines)
    if len(by_id) < len(stories):
        missing = [s for s in stories if s["id"] not in by_id]
        rendered += "\n【未完成 AI 分析的新闻｜仅供查阅】\n"
        for s in missing:
            rendered += f"• {s['title']}\n来源：{s['source']}\n原文：{s['link']}\n\n"
    return rendered.strip()


def main() -> int:
    hours = int(os.environ.get("HOURS_BACK", "30"))
    limit = int(os.environ.get("MAX_STORIES", "18"))
    state = load_state()
    stories = collect(hours, limit, state)
    print(f"[INFO] Collected {len(stories)} new stories.")
    if not stories:
        telegram_send("🌍 全球政治经济情报日报\n本轮没有采集到符合条件的新新闻。可能是 RSS 源暂时不可用，也可能是过去窗口内没有新条目。")
    else:
        result = analyze(stories)
        telegram_send(render(stories, result))
        sent = list(state.get("sent_ids", [])) + [s["id"] for s in stories]
        state["sent_ids"] = sent[-5000:]
    state["last_run"] = datetime.now(UTC).isoformat()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        raise
