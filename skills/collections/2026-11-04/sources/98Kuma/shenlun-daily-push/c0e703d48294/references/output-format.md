# Daily Digest Output Format

Use this exact structure unless the user asks for a different format.

```markdown
# 申论每日素材推送｜YYYY-MM-DD

## 要闻与政策风向
- **标题**（来源｜日期）
  摘要：2-4 句，说明政策背景、治理问题和申论可用角度。
  可用场景：一句话说明可迁移到哪些申论主题。

## 法治专题
- **标题**（来源｜日期）
  摘要：2-4 句，突出依法治理、法治政府、基层治理、营商环境等角度。
  可用场景：一句话说明可迁移到哪些申论主题。

## 理论评论与高分表达
- **标题**（来源｜日期）
  摘要：2-4 句，提炼规范表述、论证逻辑和文章结构。
  可积累表达：摘出不超过 25 个字的短表达，或用自己的话改写。

## 江苏省考本地素材
- **标题**（来源｜日期）
  摘要：2-4 句，突出江苏实践、基层经验、干部作风或社会治理案例。
  可用场景：一句话说明适合江苏省考的主题。

## 公众号更新线索
- **标题**（公众号｜日期）
  简介：1-2 句说明内容方向。
  链接：URL

## 今日可积累金句
1. 用自己的话改写出的申论表达。
2. 用自己的话改写出的申论表达。
3. 用自己的话改写出的申论表达。

## 可迁移申论话题
- 主题一：对应素材标题
- 主题二：对应素材标题
- 主题三：对应素材标题

## 来源链接
- [标题](URL) — 来源｜日期
```

## Obsidian Save Rule

Save the final complete Markdown digest to:

`/Users/shaoyue/Desktop/codex/申论/申论每日素材推送-YYYY-MM-DD.md`

Use `scripts/save_digest.py` so the filename stays consistent. The saved file should contain the same digest that is shown to the user.

## Writing Rules

- Keep the report practical for exam preparation, not a general news digest.
- Do not quote long passages. Use short compliant excerpts or paraphrase.
- Never claim an article says something that was not verified from the original page.
- If a source failed, include a short note such as `人民网江苏频道：未能访问，已跳过`.
- Prefer fewer strong items over many weak ones.
