# 工作区协议

使用可见的 `career-prep/` 保存长期状态。把 Skill 安装目录视为只读程序包，不在其中保存候选人资料。

## 初始化

在用户希望跨任务继续、生成文件或建立故事库时运行：

```bash
python3 scripts/init_workspace.py <project-root>
```

没有持久化需求时，直接在 Codex 对话中完成任务，不强制初始化。

## 目录

```text
career-prep/
├── workspace.json
├── candidate/
│   ├── profile.md
│   ├── preferences.json
│   ├── claims.json
│   ├── retracted-claims.json
│   └── resumes/
│       ├── index.json
│       └── baseline/
├── opportunities/
│   ├── sources.json
│   ├── jobs.json
│   ├── scores.json
│   ├── snapshots/
│   └── scan-runs/
├── materials/index.json
├── story-bank/
├── question-bank/questions.json
├── targets/
│   └── <target_id>/
│       ├── target.json
│       ├── approvals.json
│       ├── submitted-materials/
│       └── outputs/
│           ├── cover-letters/
│           └── ats-resumes/
├── .runtime/
│   └── context-pack.json
└── outputs/
    ├── resumes/
    └── interview-packs/
```

## 命名空间

- 把候选人教育、实习、项目、技能和事实声明放入 `candidate/`。
- 把目标公司、JD、投递材料、研究、轮次、模拟和复盘放入 `targets/`。
- 不得把实习公司误写成目标面试公司，不得把目标公司的业务写成候选人的经历。
- 把真实面试问题、通用题和 JD 推断题放入 `question-bank/`，并保留来源类型。

## 目标与输出命名

目标目录使用：

```text
<company>-<role>-<YYYYMMDD>
```

输出文件使用：

```text
<company>-<role>-<YYYYMMDD>-v<integer>.<ext>
```

先扫描已有版本，再使用下一个整数。不得覆盖原简历、实际投递版本或既有输出。

离线面试报告可以把输出参数设为目录；输入 JSON 同时提供 `company`、`role` 和 `date`（`YYYYMMDD`）后，`render_interview_html.py` 会自动扫描并分配下一个 `vN`。传入明确的 `.html` 路径时仍使用排他创建，文件已存在就停止。

## 工作区状态

在 `workspace.json` 保存：

- `schema_version`：新建工作区当前为 `2`；
- `workspace_id`：`workspace-` 加 12 位小写十六进制标识；
- `revision`：从 `0` 开始的非负整数；每次状态更新成功后加一；
- `language`：默认 `zh-CN`；
- `current_target`：当前目标目录名或 `null`；
- `current_scope`：`target` 或 `opportunity`；旧 V2 缺失时按 `target` 读取；
- `current_scan_run_id`：当前机会扫描 run 的直接 ID 或 `null`；
- `current_workflow`：当前流程；
- `current_step`：当前可恢复步骤；
- `completed_steps`：不重复的已完成步骤名；
- `blocked_by`：不重复的阻塞项；
- `next_action`：唯一的下一步。
- `last_session_id`：最近会话标识或 `null`；
- `updated_at`：带时区的 ISO 日期时间。

每次完成一个可恢复阶段后，以预期 `revision` 更新状态。写入先把旧状态保存到
`.recovery/workspace-r<revision>.json`，再用同目录临时文件和原子替换写入新状态。
修订号冲突时停止，不采用最后写入覆盖。重新开始任务时，先读取该文件，再读取当前阶段直接依赖的材料。
状态更新在 `.workspace-state.lock` 的跨进程排他锁内重新读取、校验和写入，避免相同
修订号的并发调用相互覆盖。

机会级流程允许 `current_target: null`。它只读取 `opportunities/` 中的来源、run、职位和评分 ID，不调用目标级上下文构建器。旧 V2 工作区可用 `migrate_workspace.py --apply` 补齐机会目录和状态字段；首次机会动作也会执行同一幂等扩展，不覆盖已有文件。V1 仍保持显式迁移，不自动升级。

## 机会发现、评分与目标冻结

`opportunities/sources.json` 只登记用户明确给出的公开 HTTPS 来源；扫描运行写入
`scan-runs/`，岗位规范记录写入 `jobs.json`，原始变化以不可变内容哈希保存在
`snapshots/<job_id>/<content_sha256>.json`。相同内容只更新检查时间，不重复保存正文。
部分来源失败时保留已经验证的岗位和续扫游标，不把缺失字段推测成真。

`scores.json` 保存批量排序结果、硬门槛、证据覆盖率、置信度和近似并列信息。分数只用于
当前岗位集的解释性比较，不是录取概率。候选人未确认的到岗时间、地点和偏好保持未知，
不能被默认值悄悄转成硬门槛通过。

只有用户显式选择一个 `job_id` 后，`select_opportunity.py` 才会以事务方式创建
`targets/<target_id>/`，冻结岗位快照和 JD 内容，并把 `current_scope` 切换到 `target`。
扫描、评分、生成文件、打开文件或上传动作本身都不会创建 `submitted_resume` 记录。

### V1 迁移

已有 V1 工作区不会被 `init_workspace.py` 自动改写，仍可校验，以便先预检：

```bash
python3 scripts/migrate_workspace.py <project-root> --check
python3 scripts/migrate_workspace.py <project-root> --apply
```

预检不写入文件。迁移仅接受完整、可校验的 V1 工作区；先把原始
`workspace.json` 复制到 `.recovery/v1-<timestamp>.json`，在临时目录验证 V2
状态后原子替换状态文件。已是 V2 的工作区不重复迁移；未知版本和损坏 JSON
只报告错误，不修改原文件。`--apply` 在同一 `.workspace-state.lock` 内完成预检、
备份和替换，因此并发调用只有一个会执行迁移，其余调用重新读取后返回 V2 状态。

## 原始材料

V2 的 `materials/index.json` 使用 `schema_version: 2`，并包含严格的 `materials`
数组与保留的 `legacy_materials` 数组。使用 `scripts/intake_materials.py` 的
`register_material()` 在严格数组登记原始材料。每条记录包含唯一 `material_id`、材料类型、绝对原路径、SHA-256、
大小、纳秒级修改时间、登记/更新时间、可选 `target_id`、解析状态和来源可靠性。
原文件只读：索引不得复制其字节或文本快照。哈希按 1 MiB 分块计算，路径和内容都
未变时复用既有记录；内容相同但路径不同返回既有规范记录，不重复入库；同一路径内容
变化则保留旧记录并创建新版本。索引通过同目录临时文件和原子替换写入。

`target_id` 只能是直接的 `<company>-<role>-<YYYYMMDD>` 目录名，不能含路径分隔符。
允许的 `parse_status` 为 `indexed`、`ready` 或 `failed`；`failed` 记录必须保留非空
`parse_error`，以便说明材料已登记但内容尚未成功读取。

从 V1 迁移时，旧 `id`/`type`/`path` 记录会原样移入 `legacy_materials`；不会为不存在或
不可读取的旧来源伪造哈希、大小或修改时间。严格材料 ID 与旧材料 ID 不能冲突。

实际投递简历和求职信放入目标目录的 `submitted-materials/` 快照或索引。把它们用于检查口头答案一致性，不把其中未确认的内容自动升级为个人事实。

## 申请审批与简历生命周期

申请文档发布前先生成事实审计。`targets/<target_id>/approvals.json` 以追加记录保存用户的
显式确认，并绑定目标、冻结 JD、正文、候选人 claim 集合、模板版本和前一条记录的内容哈希。
任何绑定依赖变化都会让旧审批失效；审批成功也只授权本地生成，不授权发送、登录或提交。
未确认、已撤回、证据缺失或未允许用于 `resume`/`cover_letter` 的 claim 必须被整段排除，
不能改写成泛化职责或带“待核验”的正式文案。

`candidate/resumes/index.json` 用三个互不混淆的状态维护简历：

- `baseline_resume`：用户登记的原始基线，只读并绑定来源内容哈希；
- `tailored_draft`：针对单一目标生成的草稿，绑定产物和 manifest 哈希；
- `submitted_resume`：只有用户显式确认已提交，且草稿与 manifest 哈希仍一致时，才复制到
  `targets/<target_id>/submitted-materials/` 的不可变快照。

求职信输出写入 `targets/<target_id>/outputs/cover-letters/`，ATS 简历写入
`targets/<target_id>/outputs/ats-resumes/`。每次发布使用下一版本号并保留 manifest；失败不覆盖
既有版本。PDF 能力不可用时保留已验证的 Markdown/HTML，绝不把降级结果登记为提交记录。

## 最小上下文包

`scripts/build_context_pack.py` 为一个固定流程动作生成 `.runtime/context-pack.json`。
它只保存当前目标、相关材料、有效已确认声明、关联故事/问题的 ID 和短状态，以及最多两条通用参考和一条赛道参考；不复制原始材料、问题或故事正文。故事只能从 `story-bank/index.json` 的 V2 `stories` 元数据列表选择；每条记录只能有 `id`、`target_id`、`material_ids`、`claim_ids`、`status` 和 `capability_ids`，其中状态为 `ready`、`pending`、`missing_evidence` 或 `draft`。没有该索引时不选择故事，且不会读取 Markdown 故事文件。问题索引的短状态只能为 `已完成`、`待补充`、`ready`、`draft`、`pending`、`missing_evidence` 或 `practiced`；未知状态会被验证器拒绝，不能进入上下文包。选择只包含当前目标和共享候选人材料，排除其他目标及待确认、已撤回声明；只要故事或问题声明了材料/声明依赖，就必须全部落在已选材料和有效已确认声明内。上下文包经同目录临时文件原子替换，原始材料和索引保持不变。

## Artifact 索引

V2 的状态热路径只读取 JSON 索引，不读取故事、公司研究、模拟或复盘的 Markdown 正文。结构化索引使用：

- `targets/<target_id>/target.json`：目标公司、岗位、日期、核心能力、来源材料和目标状态；
- `story-bank/index.json`：故事与目标、材料、声明和能力的关系；
- `question-bank/questions.json` V2：问题来源、轮次、赛道、优先级、故事/声明依赖、答案状态和练习状态；
- `targets/<target_id>/mock-events.json`：按时间追加的问题、原始回答、追问、反馈、重答和推荐答案事件；
- `targets/<target_id>/debriefs/index.json`：复盘来源及其问题、材料、模拟事件和声明关系；
- `targets/<target_id>/research/index.json`：公司研究文档的路径、来源类型和候选人声明边界；
- 可选 `targets/<target_id>/readiness.json`：持久化时保存与实时计算结果相同的严格准备度记录。

上述 envelope 的 `schema_version` 必须是整数，记录使用精确字段、非空字符串 ID 和固定状态枚举。重复 ID、错误类型、未知状态及指向不存在 target/story/claim/material/question/event 的关系以稳定的 `E_ARTIFACT_*` 错误停止。`target_id` 始终是 `targets/` 下的直接目录名，不是路径。材料、故事、问题、模拟事件和复盘都按目标建立所有权；目标只能引用本目标或显式共享（允许 `target_id: null` 的类型）的记录，不能串用其他目标的数据。共享故事在校验、上下文包和准备度中采用同一规则。

模拟记录是追加式事件。每条事件包含严格递增的 `sequence` 和时间戳，以及由规范 UTF-8 `content` 计算的 `content_sha256`。同一 session/question 只有一条 `original_answer`，且 `feedback`、`reanswer` 必须在原回答之后；后续修改必须新增 `reanswer`，不得使用 `updated_answer`、`updated_at` 或推荐答案覆盖历史回答。这用于发现意外改写和历史次序损坏，不宣称能抵御有意同时重写内容及摘要的篡改。

公司研究目录存在文本文件时，所有 `.md`/`.txt` 文件都必须登记在 `research/index.json`；结构化记录的 `claim_ids` 必须为空，保持公司研究与候选人声明命名空间隔离。默认 `validate_workspace(..., deep=False)` 和 `status` 只查索引；显式 CLI `validate` 使用深度模式，额外读取正文并拒绝字面量 `[claim:`。

## 准备度与失效

`calculate_readiness.py` 仅计算五个维度：事实安全、故事覆盖、核心问题覆盖、已完成练习和来源完整。`allowed_uses` 的唯一词表是 `resume` 和 `interview`；它必须是由非空、无重复词表值组成的列表，不能混入未知值。可用于面试覆盖的声明必须已确认、当前未撤回，并在这个合法列表中字面包含 `interview`；仅允许简历使用、空用途或格式错误的声明不能支撑面试准备度。可用于覆盖的故事必须至少关联一条这种当前有效的声明；可直接使用的问题必须有自己的有效声明，或只关联有声明支撑且可直接使用的故事。核心能力以确定性的最大匹配分配不同故事，一条故事最多直接覆盖一项能力。练习完成只由同目标同问题的有序 `original_answer`、`feedback`、`reanswer` 事件链证明，问题记录自报的练习状态不算完成证据；问题的面试声明不可用时，事件链也不能把练习维度提升为可直接使用。来源完整只检查当前目标 `target.json` 明确列出的 `source_material_ids`；职位描述只接受字面量 `jd`，已投简历只接受字面量 `submitted_resume` 或 `submitted_cv`，不转换大小写，共享材料也必须显式列入。用户可见状态只有 `可直接使用`、`建议补强`、`缺少证据` 和 `尚未覆盖`。结果始终包含按“严重度、问题优先级、稳定 ID”排序的三项今日行动、最大事实风险、最薄弱能力和唯一下一步。不输出录取概率、录取率或冒充成功几率的分数。

持久化 `readiness.json` 必须保留精确五维、由五维确定的总体状态、恰好三条唯一且可解析的行动，以及与第一条行动文本相同的 `next_action`；其中故事和问题键只能解析到本目标或共享记录。行动必须使用与实时计算相同的“状态严重度、精确整数问题优先级、稳定行动 ID”顺序，且行动状态必须等于它引用的维度、故事或问题状态；非引用行动只允许固定的显式 ID。矛盾、乱序或悬空的准备度记录不能进入状态结果。V1 问题 ID 也必须全局唯一，直接准备度计算会防御性拒绝重复问题 ID 和悬空/跨目标故事引用。

声明状态以 `candidate/claims.json` 中的规范声明为基础，并按 `candidate/retracted-claims.json` 的事件顺序处理撤回和恢复。故事或问题依赖 `pending` 声明或当前仍被撤回的声明时，无论原状态如何都变为 `缺少证据`；恢复事件必须与规范声明文本一致，经用户明确确认，并至少包含一个规范声明原来没有的新证据引用。恢复事件的全部证据引用都必须解析到已登记的活跃或旧版材料 ID，否则声明继续视为失效。

## 恢复与异常

- 已存在的文件保持不变；初始化只补齐缺失项。
- JSON 无法解析时，报告具体路径，不凭猜测重建内容。
- 修复或迁移前创建可恢复副本；未经用户同意不删除损坏文件。
- 找不到当前目标时，把 `current_target` 设为 `null`，保留其他候选人资料。
- 只在用户明确要求时创建 HTML、DOCX 或 PDF；对话仍是默认输出。

## 隐私

保持工作区本地化。不要把真实候选人资料复制到测试夹具、示例、Skill 仓库或公开 Git 历史。自动投递、代发消息和提交表单不属于本 Skill。
