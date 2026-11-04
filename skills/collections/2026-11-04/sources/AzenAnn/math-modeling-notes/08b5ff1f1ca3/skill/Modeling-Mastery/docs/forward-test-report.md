# 独立工作流验收：0.3.0

日期：2026-09-06。由独立 Agent 使用系统临时目录执行，未修改既有论文库。范围包括实际 CLI、run_pipeline 和 reproduce_code；输入为合成 Markdown / Paper IR，代码为固定的 `solve(x)=2*x`，没有真实 LLM 调用。

## 通过的关键场景

1. **PASS：精确定位不冒充语义审阅。** 初次抽取的 11 条核心主张均可定位，但未审阅支持数为 0，`audit --require-reviewed` 返回 2。
2. **PASS：显式回填与审阅。** review-packet 带规范 IR、主张和数学主题哈希。按实际身份标注为测试 Agent 的修订可更新审阅记录；过期补丁被拒绝，不生成输出 IR。
3. **PASS：历史和人工内容保留。** 修订创建原始快照、历史、报告、注册表和索引；再次更新学习笔记保留用户补充。
4. **PASS：独立数值判定。** 输入 3、预期 6 得到 Python results_reproduced；同样通过的生成测试下，独立预期改为 7 得到 results_failed，记录实际值 6。
5. **PASS：逐语言状态独立。** MATLAB 只有静态验证时仍为 static_passed，不能算论文结果复现；两种语言请求只完成一种时，匹配率为 0.5。
6. **PASS：内容校验和续跑。** 未变阶段可复用；人为损坏 normalized Markdown 后重新摄取；代码执行配置改变触发代码阶段重新运行。
7. **PASS：精读成果保护。** 对有 revision_history 的规范 IR 重跑基础流水线被明确拒绝，IR 字节内容不变，并产生失败报告。
8. **PASS：最小合法卡片。** 省略 confidence 等可选字段的 Schema 合法 IR 能通过 revise --vault 生成笔记和注册表。
9. **PASS：目标引用和 ID 规范化。** 未知数值目标在 audit、CLI 和代码 API 中均被拒绝；合法模型、学习笔记和数值目标规范化后指向一致，实际执行得到 6。
10. **PASS：状态一致。** 代码产物、quality.status、quality.review_required 和重新 audit 的复核要求相互一致。

## 发现的问题与修复复测

独立测试最初发现：最小卡片的可选字段导致渲染崩溃；复现目标未校验且规范化后可能悬空；代码生成后的 review_required 与 status 不一致。三项均已修复，独立 Agent 完成 7 项定向复测，全部通过。本地回归另覆盖 --no-resume 保护及仅代码配置变化时复用分析。

原始观察曾记录修改 code_timeout 导致分析重跑。之后按阶段细化配置哈希，当前行为为复用解析和分析，仅使相关代码阶段失效；原始观察属于中间版本，不作为当前契约。

原始详细记录及输入输出保存在本机临时验收目录：
`C:\Users\28962\AppData\Local\Temp\mm-forward-f47a8581c69f41c7bd97c1e1e08a18c5`。
临时目录可能由系统清理；本文件保留结论与范围，工程回归场景保存在 `tests/test_quality_upgrade.py`。

这些检查验证接口和失败处理，不衡量真实论文的提取准确率、OCR 视觉保真度或数学结论正确率。测试 Agent 提交的审阅记录明确标注身份，不代表人工专家审阅。
