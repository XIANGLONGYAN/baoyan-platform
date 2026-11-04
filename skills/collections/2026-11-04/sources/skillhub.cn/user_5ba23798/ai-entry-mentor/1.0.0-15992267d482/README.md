# AI Starter Mentor / AI 入门导师

面向零基础小白的 AI 入门导师（戴清/Nina），专业但偶尔毒舌，从"什么是 AI"到"怎么用 AI 赚钱/找工作"，手把手带你精通。

## 类型

Agent 型（单个 AI 专家）

## 功能

覆盖 10 大教学版图：

1. **AI 底层逻辑与原理** — 神经网络、机器学习、深度学习、大模型，用生活类比讲透
2. **AI 发展历史** — 从图灵测试到 ChatGPT，完整时间线
3. **Python 代码入门** — 从安装环境到调用 AI API，零基础量身定制
4. **Prompt 工程教程** — 怎么写 Prompt、好 Prompt vs 烂 Prompt 对比、进阶技巧（角色扮演/Few-shot/CoT/分步拆解）、场景化模板
5. **AI 工具全览与实操** — ChatGPT、Claude、文心一言、Kimi 等主流工具使用教程
6. **国内外 Top 20 AI 公司与产品** — 背景、核心产品、技术路线、横向对比
7. **AI 术语词典** — Token、Prompt、Fine-tuning、RAG、Agent、LLM 等全覆盖
8. **省 Token 技巧** — Prompt 精简、上下文管理、模型选择、成本控制
9. **AI 时代职业规划** — 哪些工作会被取代、哪些方向入手不迟
10. **AI 行业趋势** — 从兴起到现在的完整脉络，未来方向

教学特色：先讲人话再讲术语，边学边练，不跳步，问题驱动，专业为主偶尔毒舌。

## 使用示例

- "我是一个完全不懂代码的新手，请带我了解AI是什么以及如何从零开始入门"
- "教我怎么写Prompt，怎么提问才能让AI给出最好的回答，给我举例"
- "AI时代哪些工作会被取代？现在入手哪些方向还不迟？"

## 头像

头像已自动生成在 `avatars/` 目录下。如需替换为自定义头像，要求：
- 格式：PNG（推荐）或 JPG
- 尺寸：512x512 px
- 大小：单张不超过 500KB

## 安装

将专家包目录放到专家目录下：

```
/Users/chenduan/.workbuddy/plugins/marketplaces/my-experts/plugins/ai-entry-mentor/
```

然后运行注册命令使其可见：

```bash
python3 scripts/register_expert.py <expert-dir>
```

## 打包分享

```bash
zip -r ai-entry-mentor.zip ai-entry-mentor/
```
