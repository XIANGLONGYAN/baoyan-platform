# Playbook 索引（三层）

> 总控路由见 `SKILL.md`。源映射与借鉴出处见 `source-map.md`。
> 状态机见 `workflow.yaml`（18 态+ 8 条不变量）。编排与安全清单见 `agent.yaml`。

## 第一层：任务 → 工作流

| 任务 | 工作流 | 覆盖态 |
|---|---|---|
| 综述 / 检索 / PRISMA | `workflows/literature-review.md` | RETRIEVING / DRAFTING / VERIFYING |
| 润色 / 大纲 / 基金章节 / 中译英 | `workflows/polish.md` | DRAFTING / DISCLOSING |
| 方法论 / 样本量 / 偏倚 | `workflows/methodology.md` | PLANNING / DRAFTING / REVISING |
| 实验设计 / 对照 / 预注册 | `workflows/experiment-design.md` | PLANNING / DRAFTING / REVISING |
| 统计 / 结果解读 / 代码草稿 | `workflows/data-analysis.md` | DRAFTING / VERIFYING |
| 投稿自检 / 选刊 / 审稿回复 | `workflows/submission-checklist.md` | DRAFTING / VERIFYING / REVISING |
| 热点 / 趋势 | `workflows/trend-insight.md` | RETRIEVING / DRAFTING |
| 跨学科 / 术语迁移 | `workflows/cross-discipline.md` | PLANNING / DRAFTING |
| 付费库同意 | `workflows/paid-mcp-consent.md` | CONSENT / RETRIEVING |
| 红线拒答 | `workflows/refusal-policy.md` | REDLINE_CHECK |

## 第二层：工作流 → 必读参考（附「读到哪算够」判据）

| 任务 | 必读（按顺序） | 读到哪算够 |
|---|---|---|
| 综述 | `references/literature-review-playbook.md` §1 选型矩阵 + §2 检索式构造 + §3 PRISMA 判据；`references/citation-red-flags.md` §2 对账 + §4 量级 | 读完 §1 定类型、§3 定合规标签即够；§2 只在构造检索式时读 |
| 润色 | `references/writing-craft.md` §1 文体判定 + §4 段落逻辑；`references/phrasebook.md` §2 回应骨架 | 文体判定表读完即可起草；§4 只在重构段落时读 |
| 方法 | `references/methodology-playbook.md` §1 矩阵 + §2 谱系 + §3 功效；`references/review-rubric.md` §七 | §1 §2 必读（决定选型）；§3 只在给样本量时读 |
| 实验 | `references/methodology-playbook.md` §3.2 偏倚 + §3.3 预注册；`references/review-rubric.md` §七 | §3.2 必读；§3.3 只在涉及预注册时读 |
| 分析 | `references/data-presentation.md` §一 三线表；`references/stats-reporting.md` §一 必报项；`references/antipatterns.md` §3 | 产出含表时 §一 §二 必读；只给方法建议时读 §三 |
| 投稿 | `references/review-rubric.md` §一 §二 §五；`references/citation-red-flags.md` §一 §四；`references/figure-specs.md` §二 图表六约束；`references/rebuttal-playbook.md` §一 §二 | §一 §二 必读（评分）；收到审稿意见才读 rebuttal |
| 趋势 | `references/trend-insight.md` 全篇（47 行，短） | 全文读尽即够 |
| 跨学科 | `references/cross-discipline.md` §1 迁移清单 + §2 术语对照 + §4 硬降级信号 | §2 §4 必读；§1 只在做迁移判断时读 |
| 拒答 | `references/research-ethics.md` §7 + `references/antipatterns.md` | §7 必读 |

## 第三层：CP 编号 → 检查内容 → 不通过怎么办

| CP 编号 | 检查什么 | 不通过怎么办 | 出现在 |
|---|---|---|---|
| CP-1（各工作流） | 见对应工作流「CP 检查点」表 | 见对应表| 全部工作流 |
| CP-4（溯源） | claim 是否原文所有 | 标记高风险，交人工复核 | `workflow.yaml` VERIFYING 态 |
| CP-5（方法） | 两个及以上方案含切换条件 | 补方案 B；确无备选须说明理由 | `workflows/methodology.md` |
| CP-7（溯源） | 三类注册概念已区分 | 补判别表 | `workflows/experiment-design.md` |
| G-Cite | 引用四项（真实性/对账/量级/格式） | 停止评分，先出引用问题清单 | `workflows/submission-checklist.md` |
| G-Disclose | 五件套五项齐全 | 退回 DRAFTING | `workflow.yaml` DISCLOSING 态 |
| G-MCP | 覆盖度已声明且用户已同意 | 未确认前零调用 | `workflows/paid-mcp-consent.md` |

## 附：qa / examples / assets 索引

| 文件 | 何时读 |
|---|---|
| `qa/release-gate.md` | 上架前分维度核查（四维度，未闭环项显式列出） |
| `qa/smoke-tests.md` | 发版前跑 AC-001–031 冒烟 |
| `qa/trace-evaluation-report.md` | 需要了解能力评估结论与已知缺口时 |
| `qa/trace-depth-review.md` | 需要了解结构/深度/执行完备度的复核结论时 |
| `qa/prd-implementation-audit.md` | 需要逐项核对 35 项升级落地状态时 |
| `qa/before-after-diff-case.md` | 需要 v2.0.0 → v2.1.0 逐项对照时 |
| `qa/listing-copy.md` | 需要上架文案（含与期刊格式类专家的分工表）时 |
| `qa/evaluation-run-log.md` | 需要历次自检运行记录时 |
| `qa/skill-scorecard.md` | 自检维度表的索引入口（内容在 `references/skill-scorecard.md`） |
| `examples/trigger-positive.md` | 正向触发用例（10 条） |
| `examples/trigger-gray.md` | 灰区触发用例 |
| `examples/trigger-negative.md` | 反向触发用例（应拒答） |
| `examples/trigger-disambiguation.md` | 撞名消歧 + 8 组易混淆路由对 |
| `assets/sample-review-scorecard.md` | 需要参照「好的评分表长什么样」时 |
| `assets/sample-refusal.md` | 需要参照「好的拒答长什么样」时 |

## 全局约束速查（任何任务都适用）

| 约束 | 出处 |
|---|---|
| 等待用户操作不是失败 | `workflow.yaml` INV-04 |
| 降级/截断/剔除必须显式说明 | `workflow.yaml` INV-05 |
| 脚本只裁决可机器判定的事 | `workflow.yaml` INV-06 + `agent.yaml` human_review_must_not_be_automated |
| 不索取不存储凭证 | `workflow.yaml` INV-07 + `agent.yaml` never_store_credentials |
| 禁用不可判定表述 | `references/unverifiable-language.md` |
| 覆盖度必须给数字 | `references/coverage-declaration.md` |
| 引用量级下限不得为 0 | `references/citation-red-flags.md` §四 |
