# China-US Global Intelligence Radar

一个面向个人研究使用的 OSINT 情报雷达仪表盘。

## 监测范围
- 中国：金融经济、军事、内政、安全、政策
- 美国：金融经济、军事、内政、安全、政策
- 中美战略竞争：贸易、科技、投资、供应链、外交与军力
- 全球：地缘政治风险、全球化、冲突、能源安全与关键航运

## 架构
静态网页 + `data/news.json` 数据层 + GitHub Actions 自动采集/更新。网页本身不需要服务器。

> 当前提交包含 UI 与演示数据。下一步接入新闻/RSS/GDELT 等公开信息源，以及 GitHub Actions 的每日自动更新流程，并对来源、发布时间、重复新闻和风险评分进行规范化处理。


## Telegram 每日情报推送

仓库已提供 `.github/workflows/telegram-daily.yml` 和 `scripts/send_telegram_digest.py`，用于把 `data/ai_summaries.json` 中最新的每日 AI 摘要发送到 Telegram。

在 GitHub 仓库 Settings → Secrets and variables → Actions → New repository secret 中添加：

- `TELEGRAM_BOT_TOKEN`：从 BotFather 获取的**新 Token**（不要写入代码或提交到仓库）
- `TELEGRAM_CHAT_ID`：个人聊天 ID

然后进入 Actions → Telegram Intelligence Daily → Run workflow 手动测试。首次测试前，先在 Telegram 打开机器人并发送 `/start`。每日定时推送按新加坡时间 13:15 运行（UTC 05:15）。

注意：此推送流程依赖现有 AI 摘要工作流先生成 `data/ai_summaries.json`；如果当日摘要尚未生成，推送会明确失败，不会发送伪造日报。
