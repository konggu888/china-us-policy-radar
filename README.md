# 全球政治经济情报日报

本仓库现用于运行一个独立的全球政治经济新闻采集、中文分析与 Telegram 推送系统。

## 自动运行
- 每天北京时间 07:30 自动执行（GitHub Actions）
- 支持 Actions 页面手动触发
- 通过 RSS 采集国际政治、地缘战略、政治经济与市场资源新闻
- 自动去重、筛选、中文翻译和结构化分析
- 推送包含原文链接的中文日报

## 日报分析结构
每条新闻尽量提供：
1. 事实摘要
2. 重点信号
3. 参与方利益关系（事实与推测分开）
4. 反向验证 / 替代解释
5. 对中国的潜在影响
6. 分析置信度与原文链接

模型不得编造事实或把推测写成事实；证据不足时应明确标注待验证。

## GitHub Secrets 配置
进入仓库 **Settings → Secrets and variables → Actions → New repository secret**，添加：

| Secret | 用途 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Telegram Bot Token |
| `TELEGRAM_CHAT_ID` | 接收日报的 Chat ID |
| `DEEPSEEK_API_KEY` | 优先读取；兼容保留 `AI_API_KEY` 作为备用 |
| `AI_BASE_URL` | 可选；默认 `https://api.deepseek.com/v1` |
| `AI_MODEL` | 可选；默认 `deepseek-v4-flash` |

Telegram 沿用本仓库已有的 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`。AI 优先读取旧项目使用过的 `DEEPSEEK_API_KEY`；若未配置，需在 Secrets 中补上该项。模型与接口地址可通过 `AI_MODEL`、`AI_BASE_URL` 覆盖默认值。所有密钥只放在 GitHub Secrets，禁止写入代码、配置文件或聊天消息。

## RSS 来源
编辑 `config/sources.yml` 即可增删新闻源。当前包含 Reuters、AP、BBC、The Guardian、Al Jazeera、DW、France 24、CNBC、IMF、World Bank、UN News、Politico Europe 等来源。RSS 可用性会变化，运行日志会记录不可用源。

## 本地运行
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..."
export TELEGRAM_CHAT_ID="..."
export AI_API_KEY="..."
export AI_BASE_URL="https://你的服务商兼容接口地址/v1"
export AI_MODEL="你的模型ID"
python scripts/run_digest.py
```

## 当前限制
- RSS 只提供标题、摘要和链接，不保证取得付费墙后的全文。
- 不同 AI 服务商对 JSON 模式的支持不同；若服务商不支持 `response_format`，需要按服务商接口调整。
- 第一次正式推送前，必须在 GitHub Actions 中手动运行一次，检查采集数量、模型返回和 Telegram 实际送达情况。
- 本仓库当前分支已重置为新项目内容；Git 历史中的旧提交仍可追溯，尚未执行历史记录彻底清除。
