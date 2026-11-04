# Evaluation Run Log

> 历次自检运行记录。新记录追加在下方，不覆盖历史行。

| 时间 | 项 | 结果 | 备注 |
|---|---|---|---|
| 2026-09-07 | health_check | PASS | v2.0.0 errors=[] |
| 2026-09-07 | validate-skill --depth | PASS | errors=0 warnings=0 |
| 2026-09-07 | DOI 真/假冒烟 | PASS | 真 pass / 假 404 |
| 2026-09-07 | score-skill.py | 100/100 A 标杆级 | 结构半自动分；≠ TRACE 业务实测 |
| 2026-09-07 | 上架前 TRACE 复评 | 93/100 | 条件上架 |
| 2026-09-07 | 补 validate-skill.py + skill-scorecard + 交付契约 | PASS | 抬升可审计/交付分 |
| 2026-09-07 | AC-001–019 会话 | 待归档 | L2 |
| 2026-10-07 | health_check（v2.0.0 基线） | **FAIL** | exit 1，`.DS_Store` 被判 error，门禁恒红 |
| 2026-10-07 | 包内断链扫描 | **FAIL** | 4 处指向包外对标目录 |
| 2026-10-07 | 发布包 vs 工作树 diff | **FAIL** | ZIP 内 submission-checklist 仅 13 行；缺 3 份 references |
| 2026-10-07 | health_check --depth 0（改造后） | PASS | exit 0，errors=[] warnings=[] |
| 2026-10-07 | health_check --depth 1（结构扫描） | PASS | exit 0；10/10 workflow 含 CP 标记；yaml 18 态 8 invariants |
| 2026-10-07 | validate-skill --depth 1 | PASS | exit 0；12 必填字段齐；LICENSE/CHANGELOG 校验通过 |
| 2026-10-07 | validate-skill --skip-platform-checks | PASS | v2.0.0 兼容行为验证通过 |
| 2026-10-07 | cite_verify 真 DOI | PASS | exit 0 |
| 2026-10-07 | cite_verify 假 DOI | PASS | exit 1 |
| 2026-10-07 | cite_verify 量级门禁 | PASS | 单条 → SINGLE_SOURCE；3 条 journal profile → THIN_COVERAGE |
| 2026-10-07 | cite_verify 双向对账 | PASS | 正文引 [@missing2021] → DANGLING_CITEKEY |
| 2026-10-07 | cite_verify 阈值回显 | PASS | config 含 profile 与两个阈值 |
| 2026-10-07 | verify_provenance 数字失配 | PASS | 判 failed / risk=high / action=human_review |
| 2026-10-07 | verify_provenance 只标记不删 | PASS | 输出无 removed_claims；`--in-place` 被拒 |
| 2026-10-07 | verify_provenance PDF 输入 | PASS | exit 2 + stderr 提示粘贴文本 |
| 2026-10-07 | 纯标准库约束 | PASS | 四脚本零第三方 import |
| 2026-10-07 | 上传前审核（8 项） | PASS | 见 `qa/upload-audit-report.md` |
| 2026-10-07 | **BUG: cite_verify 纯 DOI 模式恒返回 0** | **发现→修复** | 红旗只在 BibTeX 分支累加；新增 `UNVERIFIED_DOI` 红旗；退出码 0/1/2/3 全部复测通过 |
| 2026-10-07 | 全量退出码回归 | PASS | 真DOI 0 / 假DOI 1 / 无参数 2 / 溯源 0·1·2 / `--in-place` 拒 |
| 2026-10-07 | 解压后 diff -r 校验 | PASS | 解压内容 == 源目录，退出码 0 |
| — | AC-001–031 会话实测 | **待归档** | L2 证据层，阻断正式全量发布 |

## 尚未闭环（阻断正式全量发布）

| 项 | 需什么 |
|---|---|
| AC-001–031 会话 transcript | 真实会话运行并脱敏归档 |
| 北极星指标 ≥70% | 正式全量运行统计 |
| 独立安全审计 | 第三方或第二人复核 |
| 真实用户场景反馈 | 试运行收集 |

（会话 transcript 脱敏后追加本文件。）
