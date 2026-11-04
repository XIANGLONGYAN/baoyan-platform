# 筛选真源 schema

`targets/<target>/mentor-outreach/screening.yaml` 是导师候选、来源、claim、评分、筛选状态和联系准备度的唯一机器真源。阅读 Markdown 必须由它派生，不能独立编辑。`target_id` 和 `mentor_key` 均为小写稳定键 `[a-z0-9][a-z0-9-]*`；`target_id` 跨目标稳定，`mentor_key` 在同一目标内唯一，均不能由姓名、邮箱或目录名推断。

## 两种合法形态

初始化模板允许一个空的 bootstrap 文档：只有 `schema_version`、`target` 和四个空集合 `candidates/sources/claims/scores`；它不能含 `run`，也不能声明任何结论。一次实际筛选必须使用下面的完整骨架。不要把申请状态写进 `target.yaml` 或 `screening.yaml`；它只属于 `targets/index.md`。

```yaml
schema_version: "1.0"
run:
  run_id: synthetic-screening
target:
  target_id: synthetic-computing-2027
  institution: 虚构甲大学（合成）
  department: 虚构计算学院（合成）
  application_year: 2027
  application_level: 推免硕士
  blind_identity_tokens: [虚构甲大学, 合成项目甲]
  user_constraints:
    unacceptable: [长期固定坐班]
    strong_preferences: [时间可预期]
    compromises: [沟通频率可协商]
weights:
  freedom: 25
  graduation: 20
  internship: 20
  communication: 15
  guidance: 10
  resources: 5
  reputation: 5
core_dimensions: [freedom, graduation, internship, communication, guidance]
sources: []
claims: []
candidates: []
scores: []
reported_metrics: {}
```

完整文档的权重是 0--100 整数、总和为 100；`core_dimensions` 必须恰为五个培养维度，且均在 `weights` 中。所有 `source_key`、`claim_key` 和 `mentor_key` 分别唯一；所有交叉引用必须指向同一份文档内的记录。

## 候选与三轴状态

每个候选至少包含：

```yaml
mentor_key: synthetic-m-001
display_name: 合成导师甲
identity_status: confirmed # confirmed | unverified
eligibility_status: confirmed # confirmed | unverified | ineligible
direction_status: confirmed # confirmed | unverified
recommendation_layer: UNRATED # A | B | C | UNRATED
workflow_state: EVIDENCE_QUEUE # EVIDENCE_QUEUE | READY_FOR_USER_REVIEW | EXCLUDED
contact_readiness: VERIFY_FIRST # "NO" | VERIFY_FIRST | READY_FOR_USER_CONFIRMATION | PREPARE_CONTACT
material_authorization_basis: null
unknown_dimensions: [graduation, internship, communication, guidance, resources]
```

`PREPARE_CONTACT` 必须有非空的 `material_authorization_basis`，但它只表示用户允许制作材料，永不表示已经发送。`EXCLUDED` 表示筛选排除，不是联系状态。`recommendation_layer` 只是证据化分层，不能推导名额、培养质量或发送顺序。

## 来源、claim 与分数

来源记录使用稳定键及可复核 locator：

```yaml
source_key: SYN-S-001
mentor_key: synthetic-m-001
channel_id: official-faculty
locator: https://faculty.example.invalid/people/synthetic-a
retrieved_at: 2026-08-14
identity_status: confirmed # confirmed | unconfirmed
application_level: 推免硕士
independence_group: official-profile-a
official_email: # 可选；只属于此 source 的 mentor_key
  value: mentor.a@faculty.example.invalid
  status: verified # verified | unverified
```

source 只允许 `source_key`、`mentor_key`、`channel_id`、`locator`、`retrieved_at`、`identity_status`、`application_level`、`independence_group` 和可选的 `official_email`。后者必须恰为 `value` 与 `status`；`value` 必须是非空单行邮箱形状：恰有一个 `@`，不含空白或控制字符。它记录由该 source 的 `mentor_key` 绑定的地址证据。`verified` 要求该 source 的 `identity_status: confirmed`，且同一已核验 `value` 不能绑定不同的 `mentor_key`（同导师可保留多条来源证据）。它不是候选通信字段，也不表示已发送、回复或联系状态。

claim 至少包含 `claim_key`、`mentor_key`、`dimension`、`claim_type`、`value`、`source_keys`、`confidence`、`freshness`、`identity_confirmed`、`application_level`、`scope`、`evidence_type`、`score_eligible` 和 `blind_tags`。引用的 source 必须属于同一 `mentor_key`。`claim_type` 为 `fact|inference|rumor|unknown|absence`；`confidence` 为 `high|medium|low`；`freshness` 为 `current|stale|possibly_stale`；`scope` 为 `exact|limited|none`；`evidence_type` 为 `direct|triangulated|indirect`。

每个 score 为一个 `mentor_key + dimension` 的唯一 0--5 整数估计，并引用一个或多个符合评分资格的 claim。`reported_metrics` 必须以每个 `mentor_key` 为键，分别记录由验证器重算的 `known_weighted_score`、`known_coverage`、`normalized_score` 和核心维度的 `unknown_dimensions`；未满足五个核心维度闭合条件时 `normalized_score` 必须为 `null`。

## 状态边界

候选只允许 schema 中列出的字段；不得新增 `communication_status`、`contact_state`、`send_status`、`reply_state`、`通信状态`、`发送状态` 等通信字段。筛选状态禁止写入 `已联系`、`待跟进`、`积极回复`、`考核机会` 或任何发送/回复事实。此类事实只可由用户确认或可核验的外部证据写入 `targets/导师套磁状态表.md`。
