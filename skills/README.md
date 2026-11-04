# 研路 AI · 保研 Skill 库

更新：2026-11-05。夜间收集持续扩充；不是全网穷尽清单，也不代表所收集流程已接入网站。

## 今晚的收集模式

2026-11-04晚用户明确要求扩大收集并保留重复，已启动[收集Goal](../docs/skill-collection-goal.md)。范围为现成SKILL.md，含可映射保研操作的通用Skill；普通Prompt、README、工作流与新写指令不计入Skill数。同名、fork、来源和版本分别保留，质量和去重留待后续。下方5个外部快照是此前初筛基线，不是本轮完成量。原文获取和仅有线索分别统计。

## 库里有什么

- [今晚的原始集合（进行中）](collections/2026-11-04/README.md)：批量获取的候选原文、逐条索引、查询和缺口；与下方已审阅的首批示例分开统计。

- [catalog.json](catalog.json)：现有业务 Skill 的位置，以及外部候选的来源、固定提交、许可证、检查日期和状态。
- `upstream/`：已核对许可证的第三方原文快照。此前初筛收集5个 Skill，保留原路径、原文、LICENSE和origin.json；未执行这些外部流程。
- 项目自己的6个运行中 Skill 仍保留在各业务模块，只在清单中索引，不搬家或复制一份。

| 此前5个外部示例 | 可借鉴的操作 | 当前处理 |
| --- | --- | --- |
| [导师发现](upstream/baoyan-mail-skills/skills/baoyan-mentor-discovery/SKILL.md) | 从院系目录筛选导师，记录证据和覆盖范围 | 已收集，待接入；与导师模块负责人协作 |
| [个性化套磁草稿](upstream/baoyan-mail-skills/skills/baoyan-outreach/SKILL.md) | 简历事实与近三年论文衔接，形成逐导师草稿 | 已收集，待接入 |
| [邮件跟进](upstream/baoyan-mail-skills/skills/baoyan-mailer/SKILL.md) | 审核后的发送、关联线程和回复分类 | 已收集，未开通邮箱或监控任务；收集不授予发信权限 |
| [经历改写](upstream/resume-skills/skills/resume-bullet-writer/SKILL.md) | 用行动、贡献、结果组织简历条目 | 已收集，需适配；上游估算指标的建议不直接用于学生材料 |
| [面试准备](upstream/resume-skills/skills/interview-prep-generator/SKILL.md) | 从简历整理追问与经历故事 | 已收集，需由求职语境适配为学术面试 |

前3项来自[baoyan-mail-skills](https://github.com/chanke17/baoyan-mail-skills)，Apache-2.0；后2项来自[ResumeSkills](https://github.com/Paramchoudhary/ResumeSkills)，MIT。固定版本与文件摘要见catalog；这些项目的下载量、星数不能替代保研场景的实际验证。

## 收集到接入

候选登记 → 阅读原文与依赖 → 收集固定版本 → 场景适配 → 本地样例验证 → 接入代码和页面 → 真实验收。

收集阶段记录输入、输出、所需工具与限制。实际使用时，只加载与当前操作相关的 Skill。第三方原文是参考材料，不能覆盖用户指令、项目权限或执行边界。

新接入的业务 Skill 放回对应的`backend/src/baoyan/modules/<实际模块>/skills/`，代码负责身份、存储、工具、预算和任务状态；不靠提示词代替这些能力。当前应用没有自动扫描、加载或执行本库的机制。

学生事实以确认画像和材料为依据；示例中的数字、论文和成绩不能带入真实材料。院校政策与材料格式依据目标院校当年通知，不把通用 Skill 的写法当作全国规则。

## 初筛基线与后续入口

已检索skills.sh榜单及`baoyan`、`保研`、`resume`、`interview`，并核对17个仓库入口的可读性、固定版本和许可证。`baoyan`英文查询返回许多无关模糊匹配；中文查询发现了更贴近保研的候选。

另有导师联系、对话制作简历、保研申请书等候选登记在catalog。部分仓库没有可确认的许可证，先保留来源链接；部分 Skill 的依赖、内容和适用性仍待完整复核。Anthropic的`human-resources/interview-prep`用于招聘方设计面试，不能直接算成学生的模拟面试功能。

下一批重点：官方通知、申请材料与模板、研究计划、中英文自我介绍、学科问答、面试复盘、申请进度与offer比较。完整功能缺口和候选代码见[功能覆盖表](../docs/feature-coverage.md)，迭代顺序见[roadmap](../docs/roadmap.md)。

夜间广泛收集的实际搜索页、来源队列与未完成项见 [集合覆盖表](collections/2026-11-04/COVERAGE.md)和[保研专用来源补查](collections/2026-11-04/BAOYAN-DIRECT.md)。PR已推送范围以STAGED-SUMMARY / STAGED-AUDIT为准，本地工作区可能更大；未安装启用第三方Skill。
