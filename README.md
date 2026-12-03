# 全球政治经济情报日报

本仓库严格按既定路线运行：GitHub Actions 自动执行、RSSHub + RSS 采集、Python 清洗去重、AI API 中文分析、Telegram Bot 推送、GitHub 保存每日历史。第一阶段不需要独立服务器；Notion 留待第二阶段接入。

## 自动执行
- 每天北京时间 07:30（UTC 23:30）运行。
- Actions 页面支持手动触发。
- 每轮读取最近 30 小时新闻，最多分析 18 条。
- 推送成功后，将报告归档到 `data/archive/YYYY-MM-DD.md`，并更新 `data/state.json`。
- 新闻条目保留原始来源、发布时间和原文链接。

## 固定日报结构
1. 国际政治：美国外交政策变化、中美关系新动向、欧洲政治格局变化。
2. 地缘战略：国际冲突与军事动态、能源与战略资源博弈、全球供应链变化。
3. 政治经济：全球资本流动、各国财政与债务、货币政策变化。
4. 重点信号：值得持续观察的变化。
5. 利益关系分析：谁在推动、谁获得利益、谁承担成本；证据不足时标注未知。
6. 反向验证：可能推翻当前判断的证据和替代解释。
7. 对中国的影响：短期、中期、长期分别判断。

## RSSHub 与原生 RSS 的边界
`config/sources.yml` 中标记为 `type: rsshub` 的源会通过 RSSHub 路由采集；标记为 `type: rss` 的源是媒体或机构自己提供的原生 RSS，不会冒充 RSSHub 路由。RSSHub 公共实例可能限流或暂时不可用，程序会按配置的实例顺序自动切换，日志会记录实际成功实例及失败原因。

RSSHub 路由依据 RSSHub 路由文档配置：
- Reuters: `/reuters/world`、`/reuters/business`
- AP 路由当前在已测公共实例上返回 503，暂不纳入采集源，待恢复后再添加。
- BBC: `/bbc/world`、`/bbc/business`

默认先使用 `hub.slarker.me`，失败后切换到 `rss.noleron.com`。可通过仓库 Variables 中的 `RSSHUB_BASE_URL` 替换首选实例；不需要新增服务器。

## 证据与分析边界
- 程序尝试读取公开网页正文；若正文无法取得或页面受付费墙限制，只使用 RSS 摘要，并在报告中标记“全文未取得”。
- 事件交叉验证只统计实际采集到的不同来源。没有第二个独立来源时，不会写成“多源证实”。
- 事实、分析推断、未知事项分开呈现；不推测未被材料支持的幕后推动者或利益关系。
- 没有可靠发布时间的条目不会伪装成最近发生的新闻。
- AI 输出必须对应输入新闻 ID；模型漏项会在日志中报错，不以伪造内容补齐。

## GitHub Secrets
沿用仓库现有配置：
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `OPENROUTER_API_KEY`（OpenRouter 控制台创建的 API Key）
- 可选 Repository Variable：`AI_MODEL`（默认 `google/gemini-3.8-flash`）

OpenRouter API Key 只保存在 GitHub Secrets，不写入代码或配置文件。AI 接口固定为 `https://openrouter.ai/api/v1`。请求会附带 `provider.zdr=true` 与 `provider.data_collection=deny`：只允许符合零数据保留要求、且不收集用户数据的上游端点；没有符合条件的端点时请求失败，不降级到不符合条件的端点。还应在 OpenRouter 账户 Privacy 设置中选择 **ZDR Only**；仅靠请求参数在部分账户配置下仍可能允许 Safety Retention。RSSHub 地址可选使用 Repository Variables：`RSSHUB_BASE_URL`。

## 本地依赖与运行
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..."
export TELEGRAM_CHAT_ID="..."
export AI_API_KEY="$OPENROUTER_API_KEY"
export AI_BASE_URL="https://openrouter.ai/api/v1"
export AI_MODEL="google/gemini-3.8-flash"
python scripts/run_digest.py
```

## 当前验证状态
代码和配置更新不等于端到端验收。必须以实际 GitHub Actions 运行日志、RSS 源成功数量、AI 返回情况及 Telegram API 的 `ok: true` 为准。GitHub Actions 的手动触发需要在仓库 Actions 页面执行；本连接当前只提供运行记录读取，没有 workflow_dispatch 写入操作。
