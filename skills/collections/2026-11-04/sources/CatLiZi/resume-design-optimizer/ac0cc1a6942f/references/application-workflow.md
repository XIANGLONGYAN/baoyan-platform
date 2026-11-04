# 单目标申请工作流

## 目录约定

在使用 `init_career_workspace.py` 初始化的新工作区中，单目标目录位于 `targets/`；未初始化的旧版工作区仍使用 `applications/` 以保持兼容：

```text
facts/
  career-profile.md
  evidence-ledger.csv
targets/
  YYYY-MM-DD--单位--岗位/
    00-source-jd.md
    01-requirements.md
    02-fit.md
    03-resume.md
    04-claim-map.csv
    05-claim-check.md
    06-interview.md
    07-form-fields.md
    08-evidence-upgrade.md
```

原始 JD 只追加来源说明，不静默改写。对外文件与内部分析分开。

目标目录通过临时目录和互斥锁创建，拒绝覆盖、符号链接逃逸及未确认的 Git-tracked 路径。脚本不会执行 `git rm`、commit 或 push；只有确认重建已跟踪目标时才使用 `--allow-git-tracked`。

## `01-requirements.md`

按以下表格拆解：

| ID | 类型 | 原文要求 | 是否硬门槛 | 截止/有效期 | 官方来源 |
|---|---|---|---|---|---|

类型使用 `eligibility`、`responsibility`、`must-have`、`preferred`、`process`、`document`。

## `02-fit.md`

按以下表格分析：

| 要求 ID | 用户证据 ID | 状态 | 证据摘要 | 缺口或风险 | 下一步 |
|---|---|---|---|---|---|

状态使用 `满足`、`部分满足`、`不满足`、`待核验`。先报告硬门槛，再报告竞争力；不要用一个百分比分数掩盖资格问题。

### JD 术语语义覆盖

为每个定制版本维护下面的映射；它可以直接放在 `02-fit.md` 中，也可以作为该文件的附表：

| 要求 ID | 雇主术语 | 证据 ID | 状态 | 对外落点 | 批准措辞 |
|---|---|---|---|---|---|

- `雇主术语` 保留 JD 中真正影响筛选的岗位族、职责、技能、方法或业务对象；不要收集所有词频。
- `对外落点` 说明术语应自然出现在标题、副标题、经历 bullet、项目或技能中的哪一处；同一个词不需要机械重复。
- 只有证据含义与雇主术语一致时才能使用原词。工具接触不能改写成项目实现，目标岗位名称不能替换候选人真实任职头衔。
- `部分满足`、`不满足` 和 `待核验` 保持为缺口，不用同义词堆砌伪造覆盖。
- 该表提高内容可发现性和人与机器的语义一致性，不代表任何 ATS 通过率、筛选概率或录用结果。

## `03-resume.md`

根据目标轨道排序：

1. 姓名与必要联系方式。
2. 教育背景。
3. 与岗位最相关的实习/工作/项目/研究。
4. 技能、论文专利、竞赛荣誉等按相关性选择。

页数、纸张、语言和字段以具体招聘或申请要求为准。只有目标场景适用时，才采用“一页中文主简历”作为起点；多页学术 CV、Letter 尺寸或官方表格不执行该默认。

## `04-claim-map.csv`

每个实质性主张写一行：

```csv
output_file,claim_text,evidence_ids,claim_status,notes
03-resume.md,负责检索模块并构建离线评测集,E-PROJ-003;E-PROJ-004,ready,
```

`claim_status` 使用 `draft`、`ready`、`blocked`。只有全部证据为 `verified-artifact` 或 `user-confirmed` 时才能标记 `ready`。

## `05-claim-check.md`

报告：

1. 扫描范围。
2. hard/soft/cosmetic 发现。
3. 已修改内容。
4. 仍需用户确认的内容。
5. 是否允许进入对外版本。

## `06-interview.md`

保存岗位重点、简历可追问点、技术题、行为题、动机题、反问题和待补证项。面试答案必须与最终投递版本一致。

## `07-form-fields.md`

把招聘系统要求重复填写的教育、项目、经历、证书和求职意向整理成字段表。每个字段保留证据 ID、字符限制和确认状态，防止在线表单与 PDF 简历出现不一致。

## `08-evidence-upgrade.md`

只针对真实缺口给出补证计划，可按半天、1 天、3 天、1 周拆分。按 [positioning-and-packaging.md](positioning-and-packaging.md) 标记当前和目标能力等级，定义最小可验证闭环。可以预写 `blocked` 的“补证后版”，但学习、复现和新做项目只有在完成、留存证据并通过 claim map 后才能进入投递版本；计划本身不是经历。

## 输出格式

- 报名系统要求在线字段时，维护 `07-form-fields.md`，避免从视觉简历重复摘录时出现日期或名称不一致。
- DOCX/PDF 使用简洁标题、标准项目符号、可复制文本和清晰日期。
- 不假设某单位使用特定 ATS；只有官方入口、URL 或平台说明能确认时才记录系统类型。
