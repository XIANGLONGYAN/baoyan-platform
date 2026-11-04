# 单导师材料包合同

## 输入与稳定连接

从 `workspace.yaml` 读取 `profile`、`materials`、`preferences`、`research_stories`、`resume` 与 `targets` 的相对路径；解析后必须仍在 workspace 内。读取当前目标的 `target.yaml`，只读取 `targets/<target_id>/mentor-outreach/screening.yaml` 作为筛选真源，不得读取 `targets/<target_id>/screening.yaml`，并只读取用户选择的私有事实；不读取其他申请人的材料、真实发送样本或来源未闭合文本。

`target_id` 来自创建后不可变的 `target.yaml`，也是目录 `targets/<target_id>/` 的唯一 `<target>`；不得用院校或项目的 `display_name` 建目录。`mentor_key` 必须直接采用当前 `screening.yaml` 候选中已存在的显式稳定键：小写 ASCII `a-z`、数字和单个连字符，首尾不得是连字符，创建后不按姓名、邮箱或目录名重新推导。目录 `<mentor>` 必须是候选的精确 `display_name`，不得改用 `mentor_key`；跨文件只用 `target_id + mentor_key` 关联。

收件人只可取自同一 `mentor_key` 的 `sources[]` 记录：该记录的 `official_email` 必须恰含非空 `value` 与 `status: verified`。邮件第一行使用该 `value`；notes 正文必须记录唯一的 `official_email_source_key: <source_key>`、地址和核验状态。notes 正文还必须各且仅有一条 `research_claim_key: <claim_key>` 和 `research_source_key: <source_key>`：前者必须引用同一 `mentor_key` 的 `claims[]` 条目；后者必须同时属于该 claim 的 `source_keys` 和同一 `mentor_key` 的 `sources[]` 记录。不得把 `verified_email` 或 `research_connection` 加到 candidate，也不得猜测、拼接或跨导师复用邮箱；有冲突的已核验地址时停止并保持 `DRAFT`。

附件选择只读取 `materials.yaml` 已登记条目，用户保留最终选择。选择模式互斥：

- 推荐模式：所有条目都未显式包含 `selected_for_package` 时，推荐预选同时满足已登记、可读、路径已核验、本合同允许的 PDF，且属于 `material_kind: resume`、`material_kind: academic_record` 或 `material_kind: research_material` 的条目。推荐仅是默认值，用户可增删或拒绝。
- 显式模式：任一条目显式包含 `selected_for_package` 时，进入显式模式；只有值为 `true` 的条目纳入；`false` 或省略均排除。该规则保持已有 workspace 的显式选择行为不变。

不得扫描未声明目录、伪造缺失文件或静默加入其他 `material_kind`。文件缺失、不可读、路径不安全或纳入权限不清时保持 `DRAFT`。入选标记或推荐都不是事实证明、联系授权或发送授权；仅复制可读、路径已核验且与正文一致的入选材料。每个入选材料的路径、SHA-256、用途和可支持的事实编号只记录在 `.meta/source-notes.md`。在 `## 简历与附件` 中，显式模式的每个 `selected_for_package: true` 材料恰有一条来源行，推荐模式的每个最终入选材料也恰有一条：`- <material_id>: <source_path>; sha256: <hash>; fact_ids: <按 materials.yaml 顺序的 ID 列表>`。该行把路径、哈希和事实编号绑定；必须逐项原样记录 `materials.yaml` 中该材料的 `fact_ids`，并按 `materials.yaml` 顺序，不得只写自然语言概述或加入额外 ID；阻断项使材料未进入 `attachments/` 时也仍须记录该来源行。

## 唯一写入根与 allowlist

新包只写 `targets/<target_id>/mentor-outreach/<mentor>/`。包内新建文件只能是：

- `套磁信-<mentor>老师.md`；
- `attachments/` 下被选中的简历 PDF 与附件，文件名与 `materials.yaml` 一致；
- `.meta/source-notes.md`；
- 仅 `latex_interest_line` 模式下的 `resume-latex/` 受管 `.tex` 副本。

不得写入缓存、构建日志、额外摘要、通信状态、manifest、receipt 或未选材料。已有内容先比较；同名不同内容不覆盖。若已有 `resume-latex/` 无法由 notes 证明同一 `target_id`、`mentor_key`、模式和源文件，标记 `DRAFT / EXISTING_UNMANAGED`，保持其字节不变；可在不触碰该目录的前提下完成其他允许文件。

## 简历与附件

`latex_interest_line`：复制经声明的 LaTeX 源码到受管 `resume-latex/`，要求兴趣行唯一匹配，只改这一个副本中的一行；在临时目录构建一页 A4 PDF，不保留缓存。notes 必须同时记录 `materials.yaml` 中该简历的 `source_path` 与 SHA-256、`latex_source_path` 与 SHA-256，以及 `managed_copy_sha256: <hash>`；不可用 LaTeX 来源替代所选 PDF 的证据。记录 `resume_customization: interest-line-only`。受管兴趣行必须在构建出的简历 PDF 中可见。任何额外 diff 都是 `DRAFT`。若既有 `resume-latex/` 触发 `EXISTING_UNMANAGED`，本模式不得写入该目录、不得以原简历 PDF 作为回退附件；只完成其余允许材料，在 notes 记录 `resume_customization: not-applied-existing-unmanaged`、简历来源与 `fact_ids`，并保持 `DRAFT`。

所有选中附件都必须是可读 PDF。除 `latex_interest_line` 重新构建的简历外，源和目标 SHA-256 必须相同；notes 必须记录每个选中附件的源路径与 SHA-256。`pdf_passthrough`：原样复制已核验 PDF 到 `attachments/`，不得创建 `resume-latex/`；源和目标 SHA-256 必须相同，并记录 `resume_customization: none-pdf-passthrough`。

正文声称的学期、排名、项目或成果必须有当前可读材料支持。证明范围不足时写 `DRAFT / PROOF_SCOPE_MISMATCH`，不以措辞掩盖差异；若需明确说明“五学期证明不足以支持六学期口径”，唯一允许包含该六学期字样的非声明句是 `不据此声称已完成六学期`，其他正向六学期声称仍须拒绝。附件目录、邮件中的附件描述和 notes 必须一致。

## 唯一材料状态记录

`.meta/source-notes.md` 的 frontmatter 只能有以下五键：

```markdown
---
version: 1
target_id: <来自 target.yaml 的不可变 ID>
mentor_key: <当前目标内稳定导师键>
no_send: true
material_status: DRAFT
---
```

正文使用以下标题，记录来源而不是复制私人原文：

```markdown
# 来源与材料记录

- package_authorization: `用户本次明确授权制作或审阅`
- resume_mode: `latex_interest_line / pdf_passthrough`
- resume_customization: `interest-line-only / none-pdf-passthrough / not-applied-existing-unmanaged`
- official_email_source_key: `<同导师且 status: verified 的 source_key>`
- research_claim_key: `<同一 mentor_key 的 claims[] 条目的 claim_key>`
- research_source_key: `<该 claim 的 source_keys 中同导师 source 的 source_key>`

## 申请人事实来源
## 导师事实来源
## 简历与附件
## 复核
- 盲读复核：`ACCEPT`
- 事实复核：`ACCEPT`
## 阻断项
```

`## 阻断项` 无阻断时固定写 `- none`。只有该节恰为 `- none`、`official_email_source_key` 指向同导师且 `status: verified` 的来源、邮件与附件一致、简历核验通过、两阶段复核均为 `ACCEPT` 时，才把 `material_status` 改为 `READY_FOR_USER_REVIEW`；其余四键不得改变。未知邮箱可在邮件头写“待核实”，但绝不满足 READY。
