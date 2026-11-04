---
name: ai-tutorial-daily
description: AI 实战教程多源日报生成器。从 AI HOT、Hacker News、掘金、阮一峰周刊四个免费源聚合数据，去重后用教程关键词过滤出纯实操内容（教程/指南/playbook/手册/实战/白皮书），生成单文件 HTML 仪表盘。触发词：AI 教程日报、教程聚合、多源日报、实战教程推荐、tutorial daily。
version: 1.0.0
author: liyunxiao
license: MIT
agent_created: true
---

# AI 实战教程多源日报

聚合四个免费数据源，过滤出"能上手用"的 AI 实战教程，生成单文件 HTML 仪表盘。
专治资讯太杂——只要白皮书/蓝皮书/playbook/教程，不要纯新闻。

## 何时使用

- 用户想要 AI 教程日报 / 实战教程精选 / 多源资讯聚合
- 用户抱怨"资讯太杂"，只想要实操内容
- 用户提到白皮书、蓝皮书、橙皮书、playbook、上手指南等
- 定时任务每日自动生成

## 数据源（全部免认证，实测可用）

| 源 | 接口 | 特点 |
|---|---|---|
| AI HOT | `https://aihot.virxact.com/api/v1/items` | 中文结构化分类，UA 需带 `aihot-skill/1.2.1` |
| Hacker News | `https://hn.algolia.com/api/v1/search` | 英文实战教程，`numericFilters=points>N` 按赞滤噪 |
| 掘金 | `https://api.juejin.cn/recommend_api/v1/article/recommend_cate_feed` | 中文上手贴，AI 分类 `cate_id=6809637767543259144`，POST 请求 |
| 阮一峰周刊 | `https://api.github.com/repos/ruanyf/weekly/issues` | 中文周精选，GitHub API |

## 使用步骤

1. **运行脚本**（纯 Python 标准库，无第三方依赖）：

```bash
# OUTPUT_DIR 指定输出目录（默认当前目录）
OUTPUT_DIR=/path/to/output python3 {SKILL_ROOT}/scripts/multi_source_tutorial_daily.py
```

2. **展示结果**：用 present_files 展示生成的 `multi-source-tutorial-daily.html`

3. **（可选）发布云端**：复制 HTML 为 index.html 后用 cloudstudio 部署工具发布，获得公开访问链接

## 脚本核心流程

```
fetch_aihot() + fetch_hn() + fetch_juejin() + fetch_ruanyf()
  → dedup()（URL + 标题相似度 0.72 阈值）
  → is_tutorial()（30+ 教程关键词命中，排除融资/股价类新闻）
  → categorize()（5 版块：官方手册/工具上手/开发实战/提示词技巧/课程学习）
  → gen_html()（全局连续编号、北京时间人话格式、响应式卡片、锚点导航）
```

## 注意事项

- **AI HOT API**：`window` 参数仅支持 `24h`/`7d`，传 `30d` 会 400
- **某源失败不中断**：脚本对每个源独立容错，单源网络失败只打 WARN 继续
- **Reddit 不可用**：部分网络环境 502，未纳入
- **掘金有水贴**：脚本已按标题关键词过滤跳槽/薪资类，但仍建议结果中人工抽查
- **HN 时间戳**：`created_at_i` 是秒级 Unix 时间戳，需 ×1（非毫秒）

## 输出规格

- 单文件 HTML，零外部资源，手机/桌面自适应
- 全局连续编号（#1 起跨版块累计）
- 每卡片：序号、标题、来源 chip（按源配色）、≤60 字摘要、`target="_blank" rel="noopener noreferrer"` 原文链接
- 时间为北京时间相对格式（今天 HH:MM / 昨天 / N 天前 / M月D日），无 ISO 字符串
