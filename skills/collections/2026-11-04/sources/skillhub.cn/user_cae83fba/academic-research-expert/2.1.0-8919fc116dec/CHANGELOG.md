# Changelog

## v2.1.0 — 2026-10-07

作者： 小浣熊肖恩

### 新增

| 项 | 说明 |
|---|---|
| `workflow.yaml` | 18 态控制流，含 3 个等待态（`wait_status` + `resume_when`）与 8 条不变量 |
| `agent.yaml` | 编排定义：任务上下文必需字段、产物命名规范、5 段交互话术、安全清单、11 项人工不可自动化清单 |
| `references/provenance-rules.md` | 页码级溯源三级校验（强/中/弱）+ 5-gram 主匹配 / 3-gram 兜底 + 数字专名精确匹配 + 置信度降级 |
| `scripts/verify_provenance.py` | 溯源校验脚本（纯标准库）。**只标记不删除**高风险 claim |
| `references/data-presentation.md` | 数据样式总纲：三线表规范 + 统计表必报列 + 坐标轴规则 |
| `references/figure-specs.md` | 图表选型决策表 + 图注自足 5 要素 + 六条硬约束 |
| `references/stats-reporting.md` | 必报/禁报对照 + 主探索分离 + 多重比较 + 缺失数据 |
| `references/route-signals.md` | 9 路由强/弱信号词 + 消歧问句 |
| `references/clarification-policy.md` | 澄清槽位三级分级 + 额度分配 |
| `references/coverage-declaration.md` | 覆盖度量化口径 + 文献矩阵规范 |
| `references/unverifiable-language.md` | 不可判定表述黑名单 20 条 + 替换写法 |
| `references/rebuttal-playbook.md` | 四类回复结构 + 六类高频意见应对 + 高危动作清单 + 多审稿人冲突 |
| `references/discipline-cards.md` | 八门类差异化执行提示词卡 |
| `references/journal-matching.md` §边界表 | 期刊格式速查的能力边界与查询维度（不复制他方数据库） |
| `templates/` 8 份新模板 | 统计表、图注、审稿回复、PRISMA 流程、方法与工具对照、数据可用性、学位论文结构、模板决策树 |
| `assets/` 2 份样例 | 五维评分表脱敏样例 +拒答样例 |
| `examples/trigger-disambiguation.md` | 撞名与易混淆路由消歧示例 |
| `qa/upload-audit-report.md` | 上传前 9 项审核报告与清理结果 |
| `LICENSE` | MIT 全文 |
| `CHANGELOG.md` | 本文件 |
### 修改

| 项 | 说明 |
|---|---|
| `SKILL.md` | frontmatter 补齐至 12 字段（含 `display_name`/`license`/`category`/`triggerKeywords` 48 项）；description 重写为三段式；门禁表加「执行者」列；输入检查表按阻断/必要/优化三级重排；9 步总控各加播报句；路由表加「覆盖态」列；状态机改为指向 `workflow.yaml` |
| `scripts/cite_verify.py` | 119 → 355 行。新增 BibTeX 双向对账、7 类红旗、量级门禁（4 档profile + 阈值回显）、四态统计（valid/invalid/empty/error）、顶层 JSON 规格（`config`/`stats`/`red_flags`/`findings`/`pass`/`gate_status`）、退出码 0/1/2/3、移除 `certifi` 软依赖 |
| `scripts/health_check.py` | 82 → 235 行。REQUIRED 扩至 44 项；版本白名单改正则；新增包内链接可解析检查、包外路径引用检查、绝对路径泄露检查、品牌词检查、结构扫描（`--depth 1`）；`.DS_Store` 从 error 降为 warning |
| `scripts/validate-skill.py` | 13 → 168 行。从纯转发改为平台契约层（12 个必填字段 + description 长度与语言 + LICENSE 与 package.json 一致性 + CHANGELOG 版本）；`--skip-platform-checks` 保留 v2.0.0 行为 |
| `workflows/methodology.md` | 13 → 68 行。7 个 CP 点、两个方案硬门、样本量五要素、偏倚四层分级、三类注册判别 |
| `workflows/experiment-design.md` | 12 → 79 行。可行性三问前置到第 1 步、8 个 CP 点、对照选型、随机化与盲法分级、伦理不替代声明 |
| `workflows/data-analysis.md` | 13 → 84 行。真实性闸、统计方法选择树五枝、结果解读五陷阱、代码草稿边界、统计表生成 |
| `workflows/trend-insight.md` | 12 → 68 行。证据五级 E1–E5 判定、热度三伪信号分离、反阳性扫描 |
| `workflows/cross-discipline.md` | 12 → 68 行。目标类型先行、源域假设提取、假设同构三态硬闸、八组术语同名异义 |
| `workflows/submission-checklist.md` | 断链修复（包外路径改为 `references/rebuttal-playbook.md`） |
| `workflows/literature-review.md` | 补检索式构造、筛选可复现性、PRISMA 骨架、覆盖度数字 |
| `workflows/polish.md` | 补文体判定表、灰区三问、图表建议接入 |
| `references/playbook.md` | 17 → 68 行。改为三层索引（任务→工作流→必读参考→读到哪算够；CP 编号→检查内容→不通过怎么办） |
| `references/source-map.md` | 27 → 78 行。去掉「已覆盖」空断言，改为「落点 + 验证方法 + 状态」三列；新增对标借鉴登记与授权判断 |
| `references/review-rubric.md` | 扩写：新增方法设计自评锚点与结果证据自评锚点 |
| `references/citation-styles.md` | 扩写：APA/IEEE/GB-T 三套可粘贴条目骨架 |
| `references/phrasebook.md` | 补进度播报句式、等待态话术、澄清问句 |
| `references/skill-scorecard.md` | 修正行数数据；由「全打勾」改为分维度状态 |
| `qa/smoke-tests.md` | 新增 AC-020–031 覆盖新维度 |
| `qa/release-gate.md` | 撤销单一总分，改分维度结论 |
| `README.md` | 版本与验证命令更新、补撞名分工说明 |

### 修复

- **包内 4 处断链**：指向包外对标目录的引用改为包内相对路径，借鉴出处移入 `source-map.md`
- **发布包与工作树不同步**：打包规则改为「工作树 vs ZIP 清单逐项diff」
- **`health_check.py` 误报**：`.DS_Store` 从 error 降为 warning，此前导致发布门禁恒为红
- **索引漂移**：`playbook.md` 与 `source-map.md` 现已收录全部文件

### 破坏性变更

无。v2.0.0 的公开接口保持兼容：

- `SKILL.md` 的 `name` / `author` / `description` 主字段未删除原句，仅追加
- `cite_verify.py` 保留 `passed` / `total` / `results` 旧顶层键，新增字段并列
- `validate-skill.py --skip-platform-checks` 恢复 v2.0.0 行为
- 所有 workflow 保留原有关键小节名作为锚点

## v2.0.0 — 2026-09-07

作者： 小浣熊肖恩

首版：单入口专家 + 三门禁混合流水线，M1–M8 轻量全量覆盖。
