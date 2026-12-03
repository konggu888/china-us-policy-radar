# 全球政治经济情报日报

本仓库已重置，现用于构建独立运行的全球政治经济新闻采集与 Telegram 中文日报系统。

## 项目目标
- 每日自动采集国际政治、地缘战略与政治经济新闻
- 保留每条新闻的原文链接与来源信息
- 使用可配置的大模型进行中文翻译、摘要和结构化分析
- 输出重点信号、利益关系、反向验证及对中国的影响
- 通过 GitHub Actions 定时运行并推送到 Telegram

## 安全配置
在 GitHub 仓库 Settings → Secrets and variables → Actions 中配置：
- TELEGRAM_BOT_TOKEN
- TELEGRAM_CHAT_ID
- AI_API_KEY
- AI_BASE_URL
- AI_MODEL

密钥不得写入代码或提交到仓库。

## 当前状态
仓库内容已清理，项目正在从干净基线重新搭建。