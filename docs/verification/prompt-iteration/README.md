# 个人反馈接入与全站提示词候选评估

2026-11-29。基线 main `c2d4d09d19075634dc43e82e5a132c6e42806eac`。本批不改变部署、不合并PR。

用户确认：个人用词记忆、上下文按本人优化；通用规则可从大量用户使用习惯形成全站优化。全站先生成候选、离线对照、团队确认再发布。原话/个人用词不传其他用户、不拼接进共享提示词。未授权按少量样本自动生效，也不由实现者设定发布硬阈值。

## 实际改动

- #98 已有逐篇反馈→模型学习→owner Profile版本和预算，以及旧微信主动搜索消费。复用已提交版本，不新增学习请求/配额，也不建第二套记忆库。
- 新默认四阶段入口只在需要微信联网规划时读本人的已提交Profile。反馈作为微信等价表达的软参考，当前明确条件优先；不作为学校、时间、排除项等硬条件，不传入其他阶段。本人缓存足够直接返回时不读反馈、不请求外部检索。
- `prompt_iteration.aggregate` 以SQLite只读连接计算固定状态/新题与追问计数、去重用户数量。SQL不返回owner、问题、上下文、材料、URL或个人词汇。未知状态只记other。
- `propose` 可调用现有工作台DeepSeek Flash，输入仅共享基线和计数，生成通用候选；允许无候选。`compare` 对同一组经审查的synthetic样例配对运行基线/候选，输出程序检查结果和错误类型；不输出模型原始回答或错误正文。
- 评估产物始终candidate_only/team_review_required。没有自动修改PROMPTS、自动获胜阈值、定时全站发布或新公开管理接口。

## 可重复入口

从仓库根目录，设置PYTHONPATH=backend/src，用项目Python执行：

```powershell
python -m baoyan.modules.information_search.prompt_iteration PRIVATE_WORKFLOW.sqlite var/prompt-review
# 明确启用模型调用（本地正式模型配置应已装入进程环境）：
python -m baoyan.modules.information_search.prompt_iteration PRIVATE_WORKFLOW.sqlite var/prompt-review --model-proposal --cases docs/verification/prompt-iteration/synthetic-query-cases.json
```

默认只做只读汇总。模型模式花费1次候选调用加每案例2次评估；无内部自动重试。运行前由团队审查案例与调用数量。产物应保留在私有团队审核目录，不自动上传。

## 验证及限度

53项（含官网限定不读微信偏好、现有信息检索及真实队列恢复受控回归）：新聚合隐私/只读/枚举约束、同案例配对/基线哈希/禁止真实私有案例、本人Profile改版和另账号空结果、真实FastAPI工作流规划接收与隔离、本人缓存足够零规划零外搜，以及既有工作流17项、微信个人反馈11项。`git diff --check`通过。

本轮模型/适配器均为受控样本，尚未调用真实模型生成或评价通用候选，不声称提高真实检索质量。枚举计数不能解释失败根因，候选只是供团队评估的假设。给定两例离线样本也不能证明全站有效；发布仍需团队选择更充分的案例和真实验收。

## 原资料比较

[DSPy GEPA](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/api/optimizers/GEPA/overview.md)采用反馈、反思候选、验证集和预算；[GEPA接受条件](https://github.com/gepa-ai/gepa/blob/main/docs/docs/guides/acceptance-criterion.md)默认批次分数比较不是全站上线证明。[Microsoft PromptWizard](https://github.com/microsoft/PromptWizard/)提供生成/批评/修订循环。

本批借鉴同案例配对和候选隔离，复用已有模型/Schema/个人学习，未引入新优化框架依赖。尚未做生产流量A/B、自动全站策略发布或跨用户原文训练。

