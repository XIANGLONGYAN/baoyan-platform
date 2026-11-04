# Release Gate v2.1.0 · 上架前核查

> **撤销单一总分**：v2.0.0 用「TRACE 93/100」一个数字掩盖了3 项未闭环项。
> v2.1.0 改为**分维度结论**，每个维度独立给证据，不允许用总分抵消未闭环项。

## 维度一：内容层（可验证）

- [x] Author = **小浣熊肖恩**（SKILL.md / package.json / README.md / agent.yaml 四处一致）
- [x] 版本号四处一致（SKILL.md / package.json / CHANGELOG.md / 本文件）
- [x] LICENSE 存在且含 MIT 全文；`package.json.license` = MIT-0
- [x] frontmatter 12 字段齐全（含 triggerKeywords ≥ 30、license、category、entry、modes、compatibility）
- [x] workflows 10 份**全部含 CP 检查点标记**（`--depth 1` 校验）
- [x] references 索引（playbook.md）已收录全部文件，无孤儿
- [x] templates 决策树覆盖全部模板
- [x] 三门禁在 SKILL.md 与 workflow.yaml 中一致

## 维度二：工程层（可执行验证）

- [x] `python3 scripts/health_check.py --depth 1` → `ok: true`，exit 0
- [x] `python3 scripts/validate-skill.py --depth 1` → `ok: true`，exit 0
- [x] `cite_verify.py --doi <真 DOI>` → exit 0
- [x] `cite_verify.py --doi <假 DOI>` → exit 1
- [x] `cite_verify.py --bib --manuscript` → 报THIN_COVERAGE / SINGLE_SOURCE / DANGLING_CITEKEY
- [x] `verify_provenance.py` → 数字失配判 high；**无 removed_claims 键**；`--in-place` 被拒
- [x] 全部脚本纯标准库（无 requests/yaml/pdfplumber/numpy/certifi）
- [x] `validate-skill.py --skip-platform-checks` 恢复 v2.0.0 行为

## 维度三：一致性层

- [x] 包内 Markdown 相对链接全部可解析（`health_check` 校验）
- [x] 包内无外部对标目录、打包产物目录、相对上级路径等包外引用（由 `health_check` 的 `out_of_package_ref` 项校验）
- [x] 无绝对路径（主机名/用户名）泄露
- [x] 无品牌专有词
- [x] `.DS_Store` / `__pycache__` / `*.pyc` 无error 级残留
- [x] 借鉴来源统一登记在 `references/source-map.md` §二（含授权判断）
- [x] `examples/trigger-positive.md` 10 条逐条命中 `route-signals.md` 强信号

## 维度四：证据层（**尚未闭环，不得用内容层成绩抵消**）

- [ ] 会话 AC transcript 归档（正式全量）
- [ ] 北极星指标 ≥70%（正式全量）
- [ ] 独立安全审计（第三方或第二人复核）
- [ ] 真实用户场景试用反馈

**责任归属与时点**：本维度四项为**平台/运营层证据**，需在正式全量发布前补齐。
本清单不设「默认通过」；未闭环即阻断正式全量发布。

---

## 结论模板

| 结论类型 | 条件 |
|---|---|
| **正式全量通过** | 维度一至四**全部**勾选 |
| **条件上架 / 试运行** | 维度一至三全部勾选，维度四存在未闭环项（须逐项列明） |
| **阻断** | 维度一至三任一存在未勾选 |

**v2.1.0 状态**：待运行 `validate-skill.py --depth 1` 与维度三一致性扫描后填写。

**明确不做**：不给「内容层≈100%」这类无法逐项验证的比例表述（对齐 v2.0.0 的 `prd-implementation-audit.md` 教训）。
