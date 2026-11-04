# 工作流与项目状态契约

## 项目目录

```text
project/
├── run-manifest.json
├── plan.md
├── todo.md
├── inputs/
├── code/run_all.py
├── results/results.json
├── figures/manifest.json
├── references/references.json
├── references/references.bib
├── reports/
│   ├── ANALYSIS_MODELING_REPORT.md
│   ├── CLAIM_EVIDENCE_LEDGER.md
│   ├── RESULTS_REPORT.md
│   ├── FIGURE_REPORT.md
│   ├── VERIFY_REPORT.md
│   └── verify.json
└── paper/
    ├── main.typ 或 main.tex
    ├── generated/results.typ
    ├── generated/results.tex
    ├── visual-qa.json
    └── submission.pdf
```

允许题面与附件保留在用户原位置，但 manifest 必须记录规范化路径和 SHA-256。不要搬动、重命名或覆盖用户输入。

## 项目与阶段状态

项目状态只使用：`active`、`awaiting_approval`、`blocked`、`complete`、`aborted`。

阶段按固定 ID 排序：`intake`、`analysis`、`implementation`、`visualization`、`writing`、`audit`。这些 ID 是 CLI、manifest 和审批记录的唯一合法值。阶段状态只使用：

- `pending`：尚未开始。
- `in_progress`：正在生成或修订产物。
- `awaiting_approval`：产物已检查，等待用户确认。
- `approved`：用户已明确接受该阶段。
- `stale`：上游输入或已批准产物改变，必须重做。
- `revision_required`：用户退回本阶段，需修订但保留原产物。
- `failed`：本阶段执行失败，修复后可重试。
- `blocked`：存在无法在当前权限或环境内解决的阻塞。

最终验收通过后，`audit` 为 `approved`，项目为 `complete`。不要设置一个与事实不符的成功状态来绕过门禁。

## 状态转换

```text
pending/stale -> in_progress -> awaiting_approval -> approved
                       |                 |
                       v                 v
                 blocked       revision_required (用户退回)
```

- 开始修订已批准阶段时，把该阶段置为 `in_progress`，把其后所有非 `pending` 阶段置为 `stale`。
- 输入文件内容改变时，从最早受影响阶段开始传播 `stale`；题面或原始数据改变通常使 `analysis` 及以后全部失效。
- 用户只批准当前阶段，不自动批准下游阶段。没有明确批准记录时不得推断同意。
- `await` 后的产物快照、manifest basis 或最终验收绑定发生任何变化时，拒绝批准，将当前及下游阶段标为 `stale`，并记录完整性失败。
- 阻塞解除后回到 `in_progress`，保留阻塞说明和历史记录。
- `aborted` 只在用户明确终止项目时使用；不得删除产物。

## Manifest 最低信息

`run-manifest.json` 至少记录：`schema_version`、`skill_version`、`project_status`、创建/更新时间、`profile`、`inputs`、`phases`、`decision_log`、`commands` 和 `open_issues`。输入记录包含项目相对路径、SHA-256、字节数和角色。

每条审批记录包含阶段、决定（批准/退回）、时间、用户原话或忠实摘要、待审产物哈希和 `manifest_basis_sha256`。basis 只由稳定的项目标识、profile、输入快照及上游批准产物快照计算；`audit` basis 还包含不带时间戳的开放问题快照。basis 不包含命令历史或当前阶段状态。批准时必须复算并与 `await` 时保存的值逐项一致；缺少这些字段的旧审批必须退回重审。每条命令记录包含阶段、工作目录、命令、退出码和时间。每个开放问题包含稳定 ID、阶段、严重性、说明和状态；任何未解决项都阻断 `audit` 批准。

不得把密码、API key、cookie、登录态或完整环境变量写进 manifest。命令含敏感参数时只记录脱敏版本。

## 不覆盖规则

- 脚本默认拒绝覆盖非空用户文件。只有用户明确授权并已创建可恢复备份时才可使用覆盖选项。
- 重跑产生新版本时优先写临时文件，验证成功后原子替换由本 skill 生成的目标文件。
- 对用户手工修改过的模板、报告或代码先比较哈希；发生冲突时停止并记录开放问题。
- 首次初始化拒绝已有或符号链接形式的 `plan.md`、`todo.md`。后续仅在视图仍匹配 `generated_views` 中的上次生成哈希时自动更新；用户改动必须保留并告警。
- `stale` 只表示不能继续信任，不表示删除。历史输出可保留用于对照，但不得被最终论文引用。

## 阶段交接

| 阶段 | 必须存在且检查通过的交付物 |
| --- | --- |
| intake | manifest、plan、todo、输入哈希、工具检查结果 |
| analysis | 分析建模报告、子问题接口、主张-证据与假设清单 |
| implementation | 可执行入口、结果台账、结果报告、运行记录 |
| visualization | 图表清单、真实数据来源、生成脚本、正式文件、图表报告 |
| writing | 论文源文件、数值宏、引用数据、成功编译的 PDF、绑定 PDF 哈希与全部页码的视觉检查记录 |
| audit | 带 manifest/PDF/视觉 QA provenance 的 verify.json、验收报告 |

## 机器可读产物

`results/results.json` 是对象，顶层含 `schema_version`、`generated_at` 和 `results`。每条结果必须含 `key`、`question_id`、`metric`、`raw_value`、`display_value`、`unit`、`source_run`、`source_artifact` 和非负数值 `tolerance`。`key` 为唯一 ASCII 标识；未知的计算值不得用 `null` 伪装。

`figures/manifest.json` 顶层含 `schema_version` 和 `figures`。每张图必须含 `id`、`kind`、`files`、`source_data`、`generator`、`caption`、`target_section`、`qa_record` 和 `synthetic`。`kind` 为 `data` 或 `diagram`；正式数据图的 `synthetic` 必须为 `false`。

每个 `qa_record` 必须含相同的 `figure_id` 和 `synthetic`，并用 `generator_sha256`、`source_sha256`、`output_sha256` 分别绑定生成器、全部真实数据源和全部导出文件；正式验收还要求 `visual_inspection` 为 `pass`。

`references/references.json` 顶层含 `schema_version` 和 `references`。每条引用必须含 `cite_key`、`title`、`authors`、`year`、`venue`、`doi` 或 `url`、`discovery_source`、`verification_source` 和 `verification_status`。状态只使用 `verified`、`partially_verified`、`unverifiable` 或 `rejected`。

## 暂停确认格式

每个阶段结束只报告四类信息：完成的产物、最重要的决定或数值、剩余风险、需要用户确认的范围。把阶段置为 `awaiting_approval` 后暂停，不在同一轮继续下游工作。
