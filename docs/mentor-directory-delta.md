# 官网师资目录消化

## 2026-11-24 PR73复审修复与版本撤换

下方旧准入数量/合并规则为历史。修复后不同pending身份键或多个主页即使学校/姓名/院系相同也整体隔离，只有同一pending条目的重复记录可自动归并；暂不支持人工同人映射导入。准入来源逐条要求获准官网目录和有效核查日期，批量身份批准不替代来源要求。已有导师只允许原pending IDs完全相同的幂等重跑。

12项测试通过，其中prepare到SQLite build覆盖非官网、缺日期、无效日期及正常官网来源。真实v2新增17939位，总22278位，隔离168组；旧版多出的111组等待同人核验，旧99条正文中1条受影响。本地18144预览已撤下旧评价版本并切修正v2，正文需重新核对迁移。旧库留作历史，未上线。

PR63复审中生产许可、身份/内容、激活权限、整套恢复、真实模型/HTTPS/账号切换验收缺口仍有效。本轮只修PR73两项代码问题，不声称生产条件已满足；依赖合入顺序须按更新后的实际main重新核对。

## 2026-11-24 用户批准主库外身份准入

用户明确批准主库外待核对档案，授权按主库格式加入主库。本条替代下方旧阶段“本轮不增加正式导师”的限制；现有导师395项字段候选未因此自动批准，评价正文仍不放行。

新增`admit_directory_profiles.py`，读取固定暂存manifest并核对各文件哈希，按学校/姓名/院系生成稳定D前缀ID；同身份多个目录条目合并，缺身份或跨身份共用主页隔离。复制源SQLite构建新版本，保留原导师、分类、记录ID和附件，补关联官网目录证据，重建新增导师关键词关联；新导师地域保持unknown，不能凭名称当成已登记地域。缺字段保留空，招生not_checked，评价无正文，原始证据与用户批准依据保存在admission_provenance。

```powershell
python scripts/mentor_knowledge_base/admit_directory_profiles.py --source <原版本目录> --stage <已批准目录暂存目录> --destination <新私有库根> --version directory-admitted-20261124-v1
```

命令会真实执行准入，只能用于已取得用户批准的暂存批次。输出目录不得已存在；构建失败保留BUILD_FAILED标记，不应激活。生成SQLite、manifest、隔离清单和三个主库格式JSONL（主库/分类/详情）。它们是新版本快照，不是原19文件交付包的完整替代包；源manifest中的交付哈希仍用于追溯旧输入，新导出文件另列snapshot_exports。没有自动修改current.json。

真实版本位于本工作树私有`var/admitted-library/versions/directory-admitted-20261124-v1`：新增18050位，总22389位；18172条目录行归入新增导师（122条同身份额外目录条目归并），57组隔离。旧4339位body/classification逐条相等，旧records/attachments/mentor_aliases条数保持，SQLite完整性/外键通过，重复准入规划新增0，所有导出档案通过MentorInput格式检查，10个真实姓名/学校查询通过。

新增导师字段覆盖：主页16335、研究方向2874、职称5889、教育3910、工作经历0、荣誉0。这是已保存来源陈述的非空字段统计，不代表本轮逐页联网复验；混杂内容规则只是保守筛查，后续仍需内容抽查。源日期保留，来源未补足的信息不推断。

7项专项测试通过，包含真实SQLite合成构建/导出、源库指纹不符拒绝及导出失败不留ready清单。本地构建和查询已验收；没有修改线上、上传或合并PR。此前现有导师字段增量继续待审，与本次新导师准入分开。

用户要求本地测试后，已在独立预览根激活该版本，监听`http://127.0.0.1:18144/mentor-library`；旧导师预览库current不变。预览脚本、专用合成测试账号及日志在本工作树私有var目录，不入Git。已通过实际HTTP登录、status及全库查询，总22389位；进程后续需重新核对，不以历史PID推断存活。

2026-11-24，用户授权先消化已有目录：核对现有导师关联、生成有证据的字段增量，为主库外导师建立待核对档案。本轮不修改原交付包、不激活线上版本，不恢复评价正文放行。

## 基线与产物

独立分支`feat/mentor-directory-delta`、工作树`var/worktrees/mentor-directory-delta`，依赖导师库PR #63基线`22ad790c8`，不包含评价暂存分支的未提交修改。后续合入前须同步届时最新main、明确PR依赖并严格审查完整差异。

使用只读的`delivery-20261120-v2/mentors.sqlite3`与用户指定的`官网师资目录.jsonl`。所有真实档案、字段值及冲突清单位于本工作树被Git忽略的`var/`，Git只存工具、合成测试和说明。

```powershell
python scripts/mentor_knowledge_base/stage_directory_delta.py --directory <官网师资目录.jsonl> --database <原版本/mentors.sqlite3> --output <不存在的私有输出目录>
```

- `associations.jsonl`：通过学校、姓名、院系完全一致规则的关联证据，状态为identity_supported_not_human_reviewed；不是人工确认。
- `identity-conflicts.jsonl`：同名、院系缺失/不同、跨身份共用主页或来源不足的隔离记录。
- `field-proposals.jsonl`：旧值、候选值、原字段、来源URL、源核查日期、物理行和记录哈希；全部pending_review。
- `pending-profiles.jsonl`：主库外的待核对档案条目，保留完整目录陈述和来源，使用pending前缀ID，不生成正式导师ID。
- `manifest.json`：输入和输出文件哈希、规则与计数；输出目录必须不存在，重放用新目录。

## 关联与字段边界

主库外档案按标准化学校、姓名、院系、原identity_key分组；不同URL/身份键暂不合并，所以待核对档案数量不能等同独立导师人数。全部原目录行分入关联、冲突或主库外三组，不丢行；工作树原主库及官网目录输入字节不变。

官网来源只接受明确教育/科研机构域名。目录读取日期原样保留，不改成当前日期；本轮没有重新联网核验链接或当前任职。

明确映射：official_url→official_profile、research_summary→directions、title→title、education→education、career→career、honors→honors。rank不自动当作职称，招生专业不自动当作个人研究方向。工作经历和荣誉缺少独立字段时不从整段简介猜测填充。

`fill_missing`表示可供审核的非空补缺候选，仍不是已批准入库。`existing_value_conflict`不覆盖旧值，`multiple_source_value_conflict`隔离同字段不同来源值。`source_content_requires_review`标记专业目录方向、混杂的教育简介、非职称文本及读取不足的来源。启发式内容检查只提供问题线索，不代表未标记项已经完成内容审核。即使官网目录中的原字段已命名，也不能绕过审核。

## 验证与下一步

合成测试覆盖重放一致、稳定增量ID、保留旧主库、同名和院系冲突、共用主页隔离、多值冲突及混杂字段标记。真实批次独立执行两次并比较完整manifest和各输出哈希；回查关联证据的学校/姓名/院系及原始物理行。

本轮仅形成增量和待核对档案，不应用字段、不增加正式导师，也不改变current.json。后续内容清洗与身份确认后，才能构建新版本、重建详情与关键词证据并验收；不能把本轮工具重放等同正式入库幂等验证。联网补缺应从本轮剩余缺口清单开始，不重复检索已有可用证据。
