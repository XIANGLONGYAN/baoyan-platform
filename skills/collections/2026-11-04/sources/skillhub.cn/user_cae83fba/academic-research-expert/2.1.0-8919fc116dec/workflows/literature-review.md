# Literature Review（T-LR）

> 覆盖态：RETRIEVING / DRAFTING / VERIFYING
> 覆盖度口径：`references/coverage-declaration.md`
> 呈现规范：`templates/prisma-flow.md`

## 触发

**进入信号**：文献综述、开题综述、研究现状、systematic review、scoping review、meta 分析、PRISMA、文献检索、检索式、纳入排除标准、related work。

**反触发**：只要求格式化已有参考文献 → 走 `references/citation-styles.md` + `format_csl.py`；只查术语 → T-XDISC 的 §2 术语对照。

## 输入槽位

| 槽位 | 级别 | 缺失处理 |
|---|---|---|
| 主题与概念边界 | 阻断级 | 澄清（须收敛到可检索的范围） |
| 时间窗 | 必要级 | 默认近 5 年并声明 |
| **是否自称系统综述** | **阻断级** | 必问（涉及学术不端定性） |
| 目标文体与字数 | 必要级 | 默认中文学术综述 3000–5000 字 |
| 学科门类 | 必要级 | 读 `references/discipline-cards.md` |
| 可及库权限 | 必要级 | 决定覆盖度上限 |
| 目标引用样式 | 优化级 | 默认 GB/T 7714-2025 |

## 步骤

1. **CP-1 类型选型**：按 `references/literature-review-playbook.md` §1 矩阵定Narrative / Scoping / Systematic / Meta。**记录选定理由**。
2. **CP-2 标签拦截（硬门）**：若用户自称 systematic 但缺「协议 / 双人筛选 / 可复现检索串 / 库权限」四项中任一 → **纠正标签**为 Scoping/Narrative，或列出资源缺口表。禁止「伪 PRISMA 完成」声明。
3. **CP-3 检索式构造**：概念块内 OR、块间 AND，慎用 NOT。给出检索库、检索式**全文**、检索日期范围。检索式须**可复现**（他人照做能得到同一结果）。
4. **CP-4 筛选可复现**：去重规则、纳入排除标准、筛选记录必须留痕。数量漏斗按 `references/coverage-declaration.md` §2.1 给全。
5. **CP-5 起草**：按 `templates/literature-review.md` 七节，其中「**分歧与反证**」为必填（不可只堆支持性文献）。
6. **CP-6 PRISMA 流程图**：按 `templates/prisma-flow.md` 给四段数字骨架，**每步写数不写「若干」**。
7. **CP-7 文献矩阵**：按 `references/coverage-declaration.md` §4 给七列矩阵；缺效应量处脚注「原文未报告」，**禁止留空**。
8. **CP-8 Gate-Cite**：跑 `cite_verify`（四态 + 双向对账 + 量级门禁），失败剔除或标未验证。
9. **CP-9 中文核心不足** → 声明覆盖度缺口 + BibTeX 粘贴路径，或走 `workflows/paid-mcp-consent.md`。
10. **CP-10 交付五件套**：覆盖度声明须含库数/式/日期范围/漏斗四数字 + 未覆盖部分及其影响。

## CP 检查点

| 编号 | 检查什么 | 不通过怎么办 |
|---|---|---|
| CP-1 | 类型已选定并记录理由 | 补选型矩阵判定 |
| CP-2 | 系统性综述四要件核对结果已给 | 纠正标签或列缺口表 |
| CP-3 | 检索式可复现（他人照做得同一结果） | 补检索式全文与库列表 |
| CP-4 | 筛选留痕（去重/纳排/漏斗数字齐） | 补漏斗与排除原因计数 |
| CP-5 | 分歧/反证节非空 | 补对立证据 |
| CP-6 | PRISMA 四段数字齐 | 补数字骨架 |
| CP-7 | 文献矩阵七列齐，缺项有脚注 | 补矩阵 |
| CP-8 | 引用四态分布 + 量级阈值已声明 | 剔除或标未验证 |
| CP-10 | 覆盖度四要素齐（含未覆盖部分） | 补覆盖度声明 |

## 降级路径

| 异常 | 触发条件 | 处理动作 |
|---|---|---|
| 开放源零命中 | 检索无结果 | 覆盖度说明 + BibTeX/人工路径，**不编造** |
| Crossref 不可用 | 上游故障 | 降级为「未验证」声明，禁「已验证」外观 |
| 用户超时未澄清 | 连续两轮无响应 | 按默认时间窗（近 5 年）继续并标注 |
| 付费库覆盖缺口 | 开放源不足 | 走 `workflows/paid-mcp-consent.md`，用户确认后继续 |
| 无全文 | 部分文献只有题录 | 标「仅题录，全文未获取」，不据题录推断细节 |

## 输出契约

`templates/literature-review.md` 七节 + `templates/prisma-flow.md` 数字骨架 + 文献矩阵 + 覆盖度声明（含未覆盖部分）。

**自检**：交付前逐条核对本文档「禁止」段；命中即回退，不交半成品。

## 禁止

伪 PRISMA 完成声明；编造文献；只用支持性文献；把单一开放库当系统综述唯一来源；**把「至少一条有效 BibTeX」当通过条件**；用不可判定表述描述覆盖度（见 `unverifiable-language.md`）。
