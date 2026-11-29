# 个人反馈消费与全站提示词候选离线评估

2026-11-29。基线main `c2d4d09d19075634dc43e82e5a132c6e42806eac`。本批不改变部署、不合并PR。

用户确认：个人用词记忆、上下文按本人优化；通用规则可从大量用户使用习惯形成全站优化。全站先候选、离线对照、团队确认后发布，个人原话/用词不传其他用户、不拼入共享提示词。充分样本、行为指标与发布阈值尚未确定，本批不自行设阈值，也不开放自动共享候选生成。

## 当前实现

- 复用#98已有逐篇反馈→模型学习→owner Profile版本和预算。只读已提交版本，不新增学习模型请求，也不建第二套记忆库；缺库/坏JSON等可选偏好读取失败降级为空。
- 新默认入口仅在需要微信联网规划时读取本人反馈。混合来源分成非微信与微信独立规划；非微信调用不接收个人反馈，也不接收微信既往查询词。程序校验每组查询不得越过该组来源/目标边界。
- 微信软偏好仅用于与当前目标相符的等价表达，显式学校、时间、内容、排除项等始终优先。它不作为新的硬条件。缓存足够直接返回时不读取反馈、不联网规划。
- `aggregate` 通过SQLite只读连接汇总固定状态、新题/追问计数、去重人数。SQL不返回owner、问题、上下文、材料、URL或个人词汇；未知状态只计other。这些计数只供团队诊断，不能解释失败根因或证明规则有效。
- 不存在自动propose入口。只有团队主动提供通用候选文件，CLI才能离线配对评测；单个用户或任意数量使用记录都不能自行触发共享候选生成。
- 配对评测复用生产 `workflow_model.call`→`model_json` 的模型配置、提示装配、QueryPlan Schema、超时和重试。仅注入该次候选指令，不修改PROMPTS全局对象。两侧使用同组经审查的synthetic案例；逐项核对来源/目标路由、显式词、排除词和可信链接。
- 产物固定candidate_only/team_review_required，无自动获胜阈值、自动生产修改、定时发布或公开管理接口。模型异常只记录类型，不落原始回答/错误正文。

## 可重复入口

仓库根目录设置PYTHONPATH=backend/src，用项目Python执行：

```powershell
python -m baoyan.modules.information_search.prompt_iteration PRIVATE_WORKFLOW.sqlite var/prompt-review
# 团队审查通用候选和合成案例后，显式执行离线模型评估：
python -m baoyan.modules.information_search.prompt_iteration PRIVATE_WORKFLOW.sqlite var/prompt-review --candidate TEAM_CANDIDATE.json --cases docs/verification/prompt-iteration/synthetic-query-cases.json --model-choice configured
```

TEAM_CANDIDATE.json只含团队提供的instruction。本工具只支持queries阶段，其他阶段仍采用生产规则。默认不调用模型；评估每案例两侧各一次逻辑调用，生产包装可因Schema错误作有界重试。调用前由团队确认案例及成本；报告留在私有审核目录，不自动上传。

## 验证与未交付范围

受控测试验证本人Profile改版/他人空结果、混合规划和扩展历史隔离、缓存足够零外搜、官网限定不读微信偏好；同案例配对、基线哈希、拒绝真实私有案例、排除词/错源/不可信链接负例、正式生产包装调用，以及既有工作流、个人反馈、真实队列恢复受控回归。

本轮尚未调用真实模型评测团队通用候选，不声称检索质量提升。小型合成样本不能证明全站有效；大量用户的充分性、行为指标及候选生成门槛留待用户/团队确定。持续全站自动优化、生产流量A/B和自动发布未启用。

## 原资料比较

[DSPy GEPA](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/api/optimizers/GEPA/overview.md)采用反馈、反思候选、验证集和预算；[GEPA接受条件](https://github.com/gepa-ai/gepa/blob/main/docs/docs/guides/acceptance-criterion.md)的默认批次分数比较不等于全站上线证明。[Microsoft PromptWizard](https://github.com/microsoft/PromptWizard/)提供生成、批评、修订循环。

本批借鉴同案例配对及候选隔离，复用现有模型/Schema/个人学习，不引入新的优化框架依赖。

## 2026-11-29 审核补交：硬条件与主动反馈优先

P1修前从实际FastAPI→适配器路径复现：模型按个人反馈生成含排除词、错校、错年或错内容的四种查询均会执行；修后反馈增强的微信子规划先对明确学校/院系/方向/阶段/内容/关注点、时间表达及排除项作规范化检查。已知英文标签采用固定中文等价词，全角年份和常见时间单位归一；自由表达不能证明等价则拒绝并走有界纠错，不自动补匹配、不让未执行post_filters顶替硬条件。含正确校名再加另一大学亦拒绝。正常查询和纠正后的查询仍进入适配器。该程序检查也接入离线案例评估。

全站学习当前优先主动反馈：`--feedback-database`只读既有personal_wechat_ratings与对应文章ID关联，article主键只保留最终有效评分，改选不累计旧选择。只输出helpful/neutral/less/other枚举计数、有效评分文章数量和去重人数；不选择个人偏好词、原文、URL或账号值。表不可用明确报告unavailable，不伪装成零反馈。现有states/usage仅为间接诊断信号，与explicit_feedback分开；报告signal_basis明确主动反馈优先、自动选择间接信号尚未启用。候选仍由团队提供、团队确认后发布，不自动按单人或少量数据生成规则。

```powershell
python -m baoyan.modules.information_search.prompt_iteration PRIVATE_WORKFLOW.sqlite var/prompt-review --feedback-database PRIVATE_FOLLOWS.sqlite --candidate TEAM_CANDIDATE.json --cases docs/verification/prompt-iteration/synthetic-query-cases.json
```

受控评分改选helpful→less后只计less；另一账号不能替本人评分，汇总含两人计数但不含身份/原文。运行指令与设计JSON的queries文本已同步。没有新增真实模型效果声明。
