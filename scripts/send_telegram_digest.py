import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "data" / "ai_summaries.json"
HEALTH = ROOT / "data" / "ai_health.json"

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

def load_summary():
    if not SUMMARY.exists():
        raise SystemExit("data/ai_summaries.json not found; run AI summary workflow first")
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    daily = data.get("daily", {})
    if not daily:
        raise SystemExit("No daily AI summary exists yet")
    key = sorted(daily.keys())[-1]
    today = datetime.now(ZoneInfo("Asia/Singapore")).date().isoformat()
    if key != today:
        raise SystemExit(f"Latest AI summary is {key}, but today is {today} (Asia/Singapore); refusing to send a stale digest. Run the AI daily summary first.")
    return key, daily[key]

def esc(value):
    return str(value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def build_message(date_key, record):
    s = record.get("summary") or {}
    lines = [
        f"🌐 <b>全球政治经济情报日报｜{esc(date_key)}</b>",
        "",
        f"<b>今日总览</b>\n{esc(s.get('headline', '暂无标题'))}",
        "",
        f"<b>核心摘要</b>\n{esc(s.get('executive_summary', '暂无摘要'))}",
    ]
    for title, key in [("中国动态", "china"), ("美国动态", "us"), ("全球动态", "global")]:
        value = s.get(key)
        if value:
            if isinstance(value, dict):
                body = "\n".join(f"• {esc(k)}：{esc(v)}" for k, v in value.items() if v)
            else:
                body = esc(value)
            lines += ["", f"<b>{title}</b>", body]
    for title, key in [("重点风险", "key_risks"), ("机会线索", "key_opportunities"), ("持续观察信号", "signals_to_watch")]:
        value = s.get(key)
        if value:
            if isinstance(value, list):
                body = "\n".join("• " + esc(x) for x in value[:6])
            else:
                body = esc(value)
            lines += ["", f"<b>{title}</b>", body]
    lines += ["", f"<i>证据条目：{esc(s.get('evidence_count', record.get('evidence', {}).get('count', '未统计')))}｜置信度：{esc(s.get('confidence', '未标注'))}</i>",
              "", "原始情报与来源链接：", "https://github.com/" + os.getenv("GITHUB_REPOSITORY", "konggu888/china-us-policy-radar") + "/tree/main/data"]
    return "\n".join(lines)

def send(text):
    if not TOKEN or not CHAT_ID:
        raise SystemExit("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID GitHub Actions secrets")
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": CHAT_ID, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": "true"
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise SystemExit("Telegram API returned ok=false")
    print("Telegram delivery confirmed.")

if __name__ == "__main__":
    date_key, record = load_summary()
    message = build_message(date_key, record)
    # Telegram sendMessage limit is 4096 characters; split safely below the limit.
    chunks = [message[i:i+3800] for i in range(0, len(message), 3800)]
    for chunk in chunks:
        send(chunk)
