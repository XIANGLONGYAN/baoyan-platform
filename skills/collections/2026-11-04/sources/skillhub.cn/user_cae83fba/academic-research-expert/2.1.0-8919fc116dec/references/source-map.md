# Source Map（v2.1.0）

> 记录「需求来源 → 包内落点→ 验证方法」。可审计是上架硬门槛。
> 最后核对：2026-10-07

## 一、需求来源与落点

| 需求来源 | 包内落点 | 验证方法 | 状态 |
|---|---|---|---|
| 三门禁（Cite/Disclose/MCP） | `workflow.yaml` gates 字段 + `SKILL.md` 门禁表 | `grep -A3 "gates:" workflow.yaml` | 已落地 |
| 不可关闭的引用校验 | `agent.yaml` interaction.required_messages.gate_close_request | `grep gate_close_request agent.yaml` | 已落地 |
| 十条任务路由 T-* | `SKILL.md` 路由表 + `workflows/` 10 份 |逐份存在且 ≥ 12 行 | 已落地 |
| 红线 R01–R13 | `workflows/refusal-policy.md` + `references/research-ethics.md` §7 | `grep -c "^| R" workflows/refusal-policy.md` | 已落地 |
| 五件套输出契约 | `SKILL.md` 输出契约节 + `workflow.yaml` DELIVERING 态 | `grep -A5 "输出契约" SKILL.md` | 已落地 |
| 状态机规格化 | `workflow.yaml`（18 态/ 8 invariants / 3 等待态） | `python3 scripts/health_check.py --depth 1` | 已落地 |
| 编排与安全清单 | `agent.yaml` | 同上 | 已落地 |
| 人工不可自动化清单（11 项） | `agent.yaml` human_review_must_not_be_automated | 同上 | 已落地 |
| M1 综述 | `workflows/literature-review.md` + `references/literature-review-playbook.md`（127 行） | 文件存在 + 行数 ≥ 100 | 已落地 |
| M2 撰写润色 | `workflows/polish.md` + `references/writing-craft.md`（160 行） | 文件存在 + 行数 ≥ 150 | 已落地 |
| M3 方法论 | `workflows/methodology.md` + `references/methodology-playbook.md`（127 行） | CP-5 硬门存在 | 已落地 |
| M4 实验设计 | `workflows/experiment-design.md` + 可行性三问前置 | `grep -n "能否随机" workflows/experiment-design.md` | 已落地 |
| M5 数据分析 | `workflows/data-analysis.md` + 统计方法选择树 | `grep -c "CP-" workflows/data-analysis.md` ≥ 8 | 已落地 |
| M6 规范与投稿 | `workflows/submission-checklist.md`（96 行）+ `references/review-rubric.md` | 五维锚点存在 | 已落地 |
| M7 趋势洞察 | `workflows/trend-insight.md` + 证据五级 E1–E5 | `grep -c "E[1-5]" workflows/trend-insight.md` | 已落地 |
| M8 跨学科轻量 | `workflows/cross-discipline.md` + 假设同构三态硬闸 | `grep "停止迁移" workflows/cross-discipline.md` | 已落地 |
| 付费库同意流 | `workflows/paid-mcp-consent.md` + `workflow.yaml` CONSENT 态 | 存在 | 已落地 |
| 引用真实性校验 | `scripts/cite_verify.py` | 假 DOI → exit 1 | 已落地 |
| 引用双向对账 + 量级门禁 | `scripts/cite_verify.py` reconcile/magnitude | 单条 BibTeX → SINGLE_SOURCE | 已落地 |
| 页码级溯源 | `references/provenance-rules.md` + `scripts/verify_provenance.py` | 数字失配 → hallucination_risk: high | 已落地 |
| 数据呈现规范 | `references/data-presentation.md` + `references/figure-specs.md` + `references/stats-reporting.md` | 三线表六条规则存在 | 已落地 |
| 审稿意见逐条回复 | `references/rebuttal-playbook.md` + `references/review-rubric.md` | 四类分类表存在 | 已落地 |
| 不可判定表述黑名单 | `references/unverifiable-language.md` | ≥ 20 条 | 已落地 |
| 覆盖度量化口径 | `references/coverage-declaration.md` | 三类必报数字存在 | 已落地 |
| 澄清额度分级 | `references/clarification-policy.md` + `SKILL.md` 输入检查表 | 槽位三级存在 | 已落地 |
| 路由信号词 | `references/route-signals.md` | 9 路由各 ≥ 5 强信号 | 已落地 |
| 学科差异化提示词 | `references/discipline-cards.md` | 八门类齐全 | 已落地 |
| 撞名消解 | `agent.yaml` disambiguation + `README.md` 分工说明 | `display_name`不含「学究」 | 已落地 |

## 二、外部对标借鉴登记

> 对标素材为**包外参考**，不随包分发。包内只保留**方法论与边界设计**，不复制他人受版权保护的数据库内容。

| 借鉴项 | 来源类型 | 落点 | 授权判断 |
|---|---|---|---|
| 状态机体例（purpose/next/wait_status/resume_when + invariants） | 通用编排模式 | `workflow.yaml` | 模式借鉴，属行业通例 |
| 五维加权评分锚点（贡献30/方法25/实验25/写作10/规范10） | 通用评审维度设计 | `references/review-rubric.md` §一 | 维度设计借鉴 |
| 拒稿原因分类 + 性质判定三追问 | 公开审稿复盘归纳 | `references/review-rubric.md` §四§五 | 公开信息归纳 |
| 页码级 ngram 溯源（5-gram 主 / 3-gram 兜底 / 数字专名精确匹配） | 通用文本校验方法 | `references/provenance-rules.md` | 方法论借鉴 |
| 引用双向对账 + 7 类红旗 + 量级门禁 | 通用引用审计模式 | `references/citation-red-flags.md` + `scripts/cite_verify.py` | 方法论借鉴 |
| 异常降级表结构（触发条件→处理动作→降级去向） | 通用容错设计 | `references/exception-fallback.md` | 结构借鉴 |
| 期刊格式速查的**能力边界表与查询维度设计** | 他方技能 | `references/journal-matching.md` | **仅借鉴边界设计，不复制其期刊数据库**（该库标注自持版权） |
| 「评审独立于撰写」原则 | 通用协作模式 | `workflow.yaml` REVISING 态的结构性/表述性分离 | 原则借鉴，未采用其多角色架构 |

## 三、明确不做（取舍声明）

| 不做| 原因 |
|---|---|
| 自动投稿 / 商业查重替代 | 超出学术辅助边界，属服务代劳 |
| 绕过引用校验 | 违反 Gate-Cite 不可关闭原则 |
| 埋点工程化 / 北极星实测 | 属平台运营层，非内容层可自证|
| 完整 CSL 引擎 | `format_csl.py` 已声明启发式草稿，完整实现属另一技能职责 |
| PDF 解析库接入 | 违反纯标准库约束；引导用户粘贴文本层 |
| 多智能体架构改造 | 保持单入口一致性；仅借鉴评审独立原则 |
| 自动删除高风险 claim | 破坏性操作且决定权属作者；`verify_provenance.py` 只标记不删 |
| 复制他方期刊数据库 | 该库标注自持版权，仅借鉴边界设计 |
