# Skill Scorecard（自检 / TRACE 对齐）

> **权威版本**。`qa/skill-scorecard.md` 仅作索引，不重复维护内容。
> **v2.1.0 修订**：撤销「全部已具备」的笼统表述，改为分维度给可验证证据，允许「部分具备」与「未具备（已声明）」。
> 最后核对：2026-10-07

| 维度 | 状态 | 可验证证据 |
|---|:---:|---|
| 触发与边界 | 已具备 | `SKILL.md` frontmatter 12 字段 + `triggerKeywords` 48 项 + 使用边界节 + `examples/` 四份 |
| 结构与元数据 | 已具备 | name / version / author=小浣熊肖恩 在 SKILL.md、package.json、agent.yaml、README.md 四处一致 |
| 渐进式加载 | 已具备 | 控制层（`workflow.yaml` + `agent.yaml`）/ 执行层（`workflows/` 10 份）/ 知识层（`references/`）/ 呈现层（`templates/` 15 份） |
| 状态机规格化 | 已具备 | `workflow.yaml` 18 态 + 8 invariants + 3 个等待态带 `resume_when`；由 `--depth 1` 校验 |
| 编排与安全 | 已具备 | `agent.yaml` 含 11 项 `human_review_must_not_be_automated` + 16 项 `prohibited` + 6 段交互话术 |
| 执行层门禁 | 已具备 | `cite_verify.py`：真伪 + 双向对账 + 量级门禁 + 7 类红旗 + JSON 规格 + 退出码 0/1/2/3 |
| 溯源校验 | 已具备 | `verify_provenance.py`：三级校验 + ngram 双粒度 + 跨语言放宽 + 置信度降级；**只标记不删除** |
| 可审计性 | 已具备 | `validate-skill.py --depth 1` exit 0；`source-map.md` 三列可追溯；`release-gate.md` 四维度分结论 |
| 包内一致性 | 已具备 | `health_check.py` 校验：链接可解析 / 无包外引用 / 无绝对路径 / 无品牌词 / 无版本控制残留 |
| 异常处理 | 已具备 | `exception-fallback.md` 五类异常 + 恢复语义 + 6 项禁止 |
| 交付契约 | 已具备 | 五件套 + `SKILL.md` 9 步播报句 + `agent.yaml` 产物命名规范 |
| 知识厚度 | 已具备 | `references/` 22 份，其中 14 份 ≥ 50 行 |
| 数据呈现规范 | 已具备 | `data-presentation.md` + `figure-specs.md` + `stats-reporting.md` + 3 份配套模板 |
| 拒答能力 | 已具备 | R01–R13 四段式 + 合法替代必填 + `assets/sample-refusal.md` 5 份样例 |
| 模板可用性 | 已具备 | 15 份模板全部 ≥ 25 行；`templates/README.md` 决策树覆盖无孤儿 |
| **测试覆盖** | **部分具备** | `qa/smoke-tests.md` 31 条 AC 已定义；**AC transcript 尚未归档**（见 release-gate 维度四） |
| **平台埋点 / MCP 实连** | **未具备（已声明）** | 属平台/运营层，非内容层可自证；不伪装完成 |
| **北极星指标** | **未验证** | 需正式全量运行统计，本清单不代填 |
| **独立安全审计** | **未执行** | 需第三方或第二人复核 |

## 撤销的旧表述

v2.0.0 曾写「references≈1008 行」「能力层落地率 ≈100%」「TRACE 93/100」。经实测：

| 旧表述 | 问题 | v2.1.0 处理 |
|---|---|---|
| references ≈1008 行 | 与实测不符 | 按实测重写 |
| 能力层落地率 ≈100% | 比例无法逐项验证 | 撤销，改为分维度结论 |
| TRACE 93/100 | 单一总分掩盖 3 项未闭环证据 | 改为 `release-gate.md` 四维度分别给结论 |

**原则**：宁可写「未具备（已声明）」，不写无法验证的比例。
