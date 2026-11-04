# PRD Implementation Audit · v2.1.0

> 对照：升级方案 P0–P3 共 35项。
> **撤销 v2.0.0 的「能力层落地率约 100%」** —— 比例无法逐项验证，改为逐项给状态与证据。

## 一、v2.0.0 遗留项

| 项| 状态 | 证据 |
|---|:---:|---|
| M1–M8 内容 | 已落地 | `workflows/` 10 份 + `references/` 22 份 |
| 三门禁 | 已落地 | `SKILL.md` 门禁表 + `workflow.yaml` gates + `agent.yaml` 禁止关闭话术 |
| 灰区冻结 | 已落地 | `SKILL.md` 灰区节 + `examples/trigger-gray.md` |
| R01–R13 | 已落地 | `workflows/refusal-policy.md` + `assets/sample-refusal.md` |
| 状态机含 consent | 已落地 | `workflow.yaml` CONSENT 态 + `workflows/paid-mcp-consent.md` |
| AC-001–019 | 规格已落地 | `qa/smoke-tests.md`（**会话实测 transcript 未归档**） |
| GB/T 7714-2025 | 已落地 | `references/citation-styles.md` 三套骨架 + 版次确认流程 |
| 伪系统综述纪律 | 已落地 | `workflows/literature-review.md` CP-2 硬门 + `templates/prisma-flow.md` |
| 中文元数据 | 已落地 | `SKILL.md` frontmatter + `package.json` |
| 埋点工程化 | 未具备（已声明） | 属平台层；`workflows/paid-mcp-consent.md` 定义字段名 |
| 付费库实连 | 未具备（已声明） | 仅实现同意流；平台连接器不在包内 |
| 完整 CSL | 明确降级 | `format_csl.py` 自注 `heuristic_format_not_full_csl` |
| 北极星 ≥70% | 未验证 | 需正式全量运行统计 |

## 二、v2.1.0 新增 35 项

### P0 结构性必做（8 项）

| 编号 | 项| 状态 | 落地位置 |
|---|:--:|---|---|
| G-01 | 修包内断链 | 已落地 | 4 处包外引用改为包内相对路径；出处移入 `source-map.md` |
| G-02 | 发布包同步 | 已落地 | 打包规则写入 `README.md`；`release-gate.md` 维度三校验 |
| G-03 | health_check 改造 | 已落地 | 82 → 235 行；REQUIRED 44 项 + 5 类新检查 + `.DS_Store` 降 warn |
| G-04 | 5 条纸面路由重写 | 已落地 | 均 ≥ 45 行，含 CP 检查点与降级路径 |
| G-05 | 索引漂移修复 | 已落地 | `playbook.md` 三层索引；`source-map.md` 三列可追溯 |
| G-06 | cite_verify 量级门禁 | 已落地 | 119 → 355 行；4 档 profile + 阈值回显 + 7 类红旗 |
| G-07 | 撞名消解 | 已落地 | `display_name: 学术研究专家` + `agent.yaml` disambiguation + README 分工表 |
| G-08 | frontmatter 补齐 | 已落地 | 5 → 12 字段；`triggerKeywords` 48 项 |

### P1 能力补强（13 项）

| 编号 | 项 | 状态 | 落地位置 |
|---|:--:|---|---|
| G-09 | 数据呈现总纲 | 已落地 | `references/data-presentation.md` |
| G-10 | 图表规范与图注| 已落地 | `references/figure-specs.md` + `templates/figure-caption.md` |
| G-11 | 统计报告口径 | 已落地 | `references/stats-reporting.md` + `templates/statistical-table.md` |
| G-12 | 页码级溯源规则 | 已落地 | `references/provenance-rules.md` |
| G-13 | 溯源校验脚本 | 已落地 | `scripts/verify_provenance.py`（只标记不删除） |
| G-14 | 参考文献三套模板 | 已落地 | `references/citation-styles.md` §二 |
| G-15 | 评分锚点扩展 | 已落地 | `references/review-rubric.md` §七 §八 |
| G-16 | 覆盖度量化口径 | 已落地 | `references/coverage-declaration.md` + `templates/prisma-flow.md` |
| G-17 | 不可判定表述黑名单 | 已落地 | `references/unverifiable-language.md`（25 条） |
| G-18 | 状态机规格化 | 已落地 | `workflow.yaml` 18 态 + 8 invariants |
| G-19 | 澄清额度分级 | 已落地 | `references/clarification-policy.md` |
| G-20 | Rebuttal 能力闭环 | 已落地 | `references/rebuttal-playbook.md` + `templates/rebuttal-response.md` |
| G-21 | 路由信号词表 | 已落地 | `references/route-signals.md` |

### P2 工程完善（7 项）

| 编号 | 项 | 状态 | 落地位置 |
|---|:--:|---|---|
| G-22 | qa 扩充 AC-020–031 | 已落地 | `qa/smoke-tests.md` 31 条 |
| G-23 | qa 文档更新 | 已落地 | 本文件 + `qa/skill-scorecard.md` 合并 + `references/skill-scorecard.md` 重写 |
| G-24 | release-gate 升版 | 已落地 | `qa/release-gate.md` 四维度分结论（撤销单一总分） |
| G-25 | format_csl 双系与阈值 | 未落地 |见下「已知缺口」 |
| G-26 | DOCX 导出 | 未落地 | 见下「已知缺口」 |
| G-27 | 自检提示词落地 | 已落地 | 6 份 workflow 均含「自检：交付前逐条核对禁止段」 |
| G-28 | 学科提示词卡 | 已落地 | `references/discipline-cards.md` 八门类 |

### P3 体验打磨（7 项）

| 编号 | 项 | 状态 | 落地位置 |
|---|:--:|---|---|
| G-29 | 模板引导层 | 已落地 | `templates/README.md` 三问决策树 |
| G-30 | 进度可见性 | 已落地 | `SKILL.md` 9 步播报句 + `phrasebook.md` §3 |
| G-31 | 样例入库 | 已落地 | `assets/` 2 份样例 + 禁写清单 |
| G-32 | 模板结构化升级 | 已落地 | 5 份薄弱模板（9–14 行）升级为 25–126 行可填表格 |
| G-33 | 文献矩阵规范 | 已落地 | `references/coverage-declaration.md` §4 |
| G-34 | PRISMA 流程图骨架 | 已落地 | `templates/prisma-flow.md` |
| G-35 | 期刊格式库边界声明 | 已落地 | `references/journal-matching.md` §一能力边界表 |

## 三、已知缺口（诚实记录）

| 编号 | 缺口 | 原因 | 影响 |
|---|---|---|---|
| G-25 | `format_csl.py` 未加 Chicago 双系与et al. 阈值 | 双系需先确认目标刊体系，脚本无法自动判定 | 需用户在 `citation-styles.md` §二骨架基础上人工核对 |
| G-26 | 无 DOCX 导出脚本 | 引入 docx 生成会突破纯标准库硬约束；导出属平台侧能力 | 用户在 Word/LaTeX 侧自行导出；技能只给合规的图表与表格规范 |
| 会话实测 | AC transcript 未归档 | 需真实会话运行 | `release-gate.md` 维度四已标为未闭环，阻断正式全量发布 |
| 安全审计 | 未执行 | 需第三方或第二人复核 | 同上 |

## 四、结论

| 层 | 结论 |
|---|---|
| 内容层 | **可宣称完成** —— 35 项中 33 项已落地，2 项有明确技术理由不做 |
| 工程层 | **可宣称完成** —— 双脚本校验 exit 0，包内一致性零错误 |
| 证据层 | **未完成** —— 4 项未闭环，已在 `release-gate.md` 逐项列明 |

**不宣称「正式全量 GA」**；可宣称「条件上架 / 试运行通过」。
