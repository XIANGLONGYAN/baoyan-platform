# 质量检查与精读回填（0.3）

## 三层检查

Schema 检查类型；Source check 检查引文、页码、引用；Semantic review 判断原文是否支持主张。脚本只能检查审阅记录是否对应当前内容，不能代替数学判断。

audit 在硬错误时退出 2；未审阅但无硬错误时退出 0，同时 review_required=true。--require-reviewed 同时要求核心主张和四项数学审查完成。不能将默认退出码 0 单独解释为精读完全正确。

兼容 schema_version 1.0.0，新增字段可选。0.3 的 evidence_coverage 表示经来源与语义审阅支持的核心主张比例；completeness 表示逐问 task/inputs/outputs/constraints/model/equations/solver 字段占比；code_reproducibility 只计论文结果级复现。缺口列表比单一分数更重要。旧质量分数在 audit/distill 时重算，不批量修改历史文件。

## 修订包

review-packet 包含 paper_id、base_ir_sha256、reviewer、reason、changes、claims_to_review、mathematical_subject_sha256。

- changes 的每个键替换一整个顶层业务章节；更新 models 时提供完整模型数组，不是名称列表。
- 可编辑：bibliographic/problem/evidence/assumptions/variables/data/modeling_chain/models/algorithms/validation/limitations/innovations/case/claim_reviews/mathematical_review/learning_notes/reproduction_targets。
- source/paper_id/quality/revision_history/code_recipes 不可通过 patch 自行修改。
- reviewer 如实写 agent:审阅者或实际人工审阅者；不能将 AI 补写称为人工校订。
- base_ir_sha256 不匹配时拒绝应用，先重新生成包并检查冲突。

例如在已生成的包中填 reviewer、reason，然后设置 `changes={"limitations": [完整的新局限列表]}`。不是只追加一句；请保留仍成立的旧条目。

## 主张审阅契约

claim_reviews 每项包含：path（包中的 JSON Pointer）、claim_sha256、evidence_sha256、evidence_ids、verdict（supported/contradicted/uncertain）、reviewer、rationale。

从 modeling_mastery.quality 导入 fingerprint。claim_sha256 是主张值的 fingerprint；evidence_sha256 是按 IR evidence 原有顺序选取 evidence_ids 对应证据对象后的 fingerprint。不得用无关摘要支持细节。

原文上下文与 PDF 图像需要实际阅读；定位脚本不能证明 OCR 数学符号忠实于图像。主张、证据或规范化路径变化会使旧审阅失效。先完成结构修订，再生成新审阅包记录审查结果，不要篡改内容来迁就旧哈希。

## 数学审查

mathematical_review 每问四项：task_coverage、units_domains、solver_conditions、result_validity。每项包含 subproblem_id/check/verdict/rationale/reviewer/evidence_ids/subject_sha256。最后一个字段使用包中的 mathematical_subject_sha256。

verdict 为 passed/issue/uncertain/not_applicable。not_applicable 必须有具体理由；缺原题附件应填 uncertain，不能当作不适用。数学主体变化后重新审查。此处没有通用符号证明引擎。

## 学习层

learning_notes 每项含 target_id、intuition、worked_example、transfer_conditions、self_tests（question/answer）、provenance、evidence_ids。

围绕关键建模决定写直观原因、最小算例、假设变化后的边界和迁移题。教学例子和推荐方案通常是 AI_INFERRED/EXTERNAL_REFERENCE。Paper Note 渲染正文及可折叠答案。

## 历史与恢复

revise 先验证，再保存 revisions/<base hash>.json 快照、更新 IR 和 revision-report。revision_history 保留 before/after、原因与审阅者。

传 --vault 同步渲染并建索引。若写库失败，IR 与历史保留，报告记录 vault_error，可用 distill 重试。再次 pipeline 不覆盖带修订历史的 IR。模型、数据、证据或验收目标改变后旧代码状态失效。

已有 curated_analysis.json 需要逐字段对照原文后转为 changes；模型名称本身不足以构成完整且已核验的模型卡。
