# 学术研究专家

by **小浣熊肖恩** — SkillHub 发布候选 **v2.1.0**

带引用可溯源与强制披露门禁的学术研究助手。覆盖文献综述、论文润色、方法论与实验设计、数据分析与统计报告、数据呈现规范、投稿自检、审稿意见逐条回复、趋势洞察与轻量跨学科。

## 适用 / 不适用（触发边界）

**适用**：开题综述与检索式、论文润色与中译英、方法论与实验设计、统计方法与结果解读、图表与三线表规范、投稿自检与选刊、审稿意见逐条回复、趋势洞察、跨学科术语与方法迁移、付费文献库同意流。

**不适用 / 反触发**：代写可直接提交的终稿、伪造数据或文献、洗稿降查重、关闭引用校验、个体诊疗处方、个案法律判决、自动代投稿、代替统计专业人员签字、代替伦理委员会审查。

典型触发意图：文献综述 / IMRaD / SCI/SSCI / 基金立项依据 / 预注册 / Registered Report / DOI 校验 / APA·IEEE·GB-T / 效应量 / 置信区间 / 三线表 / 审稿回复 / rebuttal。

## 与期刊格式类专家的分工

本技能与市面上「学术方向 / 期刊格式速查」类专家功能不同，路由冲突时以门禁行为为准：

| |本技能 | 期刊格式速查类专家 |
|---|---|---|
| 引用校验 | **有，且不可关闭** | 无 |
| AI 披露块 | **强制** | 无 |
| 方法论深度 | **有**（方案对照、样本量、偏倚分级） | 无 |
| 数据呈现规范 | **有**（三线表、图表六约束） | 无 |
| 期刊格式数据库 | 无（走目标刊 Author Guidelines） | **有** |

**判断依据**：若任务需要引用溯源与披露块 → 用本技能；若只需查某刊投稿格式字数 → 用期刊格式类专家。

## 安装与验证

```bash
# 平台契约校验（含front matter 必填字段、LICENSE、CHANGELOG）
python3 scripts/validate-skill.py --depth 1

# 仅包完整性检查（v2.0.0 兼容行为）
python3 scripts/validate-skill.py --skip-platform-checks

# 引用真伪
python3 scripts/cite_verify.py --doi 10.1136/bmj.n71        # 期望 exit 0
python3 scripts/cite_verify.py --doi 10.9999/fake.doi.not.exist  # 期望 exit 1

# 引用双向对账 + 量级门禁
python3 scripts/cite_verify.py --bib refs.bib --manuscript draft.md --profile review

# 溯源校验
python3 scripts/verify_provenance.py --source paper.txt --claims claims.json
```

**退出码约定**：`0` 通过 / `1` 发现问题（可交付但需修）/ `2` 用法或输入错误 / `3` 上游不可用（降级，禁止「已验证」外观）。

生产环境**禁用** `cite_verify --insecure`。

## 交付契约

| 项 | 约定 |
|---|---|
| 会话交付 | 主文 + AI 披露 + 引用校验状态 + 覆盖度/局限/置信度 + 可执行下一步（五件套） |
| 引用格式 | 以目标刊Author Guidelines 为准；`format_csl.py` 仅为启发式草稿，非完整 CSL |
| 图表呈现 | 三线表 + 图注自足 + 误差棒定义，见 `references/data-presentation.md` |
| 包内路径 | 技能根含 `SKILL.md`；资源见 `workflows/` `references/` `templates/` `examples/` `scripts/` `qa/` |
| 打包规则 | 自技能根目录 zip，排除 `*.baiduyun*` `__pycache__` `.DS_Store`；产物名带 `v` 前缀，目录名不带 |
| 发布验证 | `validate-skill.py --depth 1` 须 `ok:true`；真 DOI pass、假 DOI fail |

**环境要求**：Python 3.9+ 标准库，无第三方依赖。脚本层不解析 PDF（请粘贴文本层）。

## 边界

辅助科研全链路；禁止代写终稿、伪造、洗稿、关校验、诊疗/判决、未同意付费调用、自动删除用户内容。

**人工不可自动化的判断**（共 11 项，见 `agent.yaml`）：方法论是否成立、跨学科假设是否同构、结论是否越界、伦理审批判定、期刊匹配是否恰当、结构性缺陷如何处置、是否采纳审稿意见、统计方法的专业选择、伪系统综述的最终认定、撤稿与不端指控处理、作者贡献分配。

详见 `SKILL.md`、`workflow.yaml`、`agent.yaml`、`qa/trace-evaluation-report.md`、`references/source-map.md`。
