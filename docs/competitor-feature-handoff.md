# 竞品功能吸纳与开发交接

核对日期：2026-11-08（北京时间）。面向接手研路 AI 竞品功能开发的同事或 AI。

## 1. 先确认分工和现状

用户已清除原“竞品功能覆盖开发”Goal，本次实际查询 `get_goal` 返回空；用户最新明确：**本聊天只负责 Skills 库**。本文是已有功能工作的交接，不是恢复旧 Goal、启动新 Goal、继续原型或发布新功能的指令。接手者按自己获得的任务安排推进。

原产品方向仍有参考价值：面向国内保研、优先大三申请季，以网页工作台聚合信息、材料、导师和面试能力；尽量复用成熟开源实现，先做可用闭环，再整理体验。用户认可温和成长感、探索地图、技能树与真实里程碑。名称“研路 AI”，口号“让你研路无碍”，域名 `yanluai.cn`。

功能吸纳指借鉴公开产品的用户操作与交付物、按许可复用开源代码；公开宣传不等于经过试用验证，也不授予复制闭源代码、界面资产或用户资料的权利。

### 本次核对的版本

| 对象 | 本次核对结果 | 使用方式 |
| --- | --- | --- |
| 私有主仓库 | [XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform) | `main` 是集成与发布入口 |
| `origin/main` | `439e7880c2a9b9a8873fa34bf5a253cb3167374b`，含 PR #35 | 最近文档合并，不代表重新部署 |
| 真实 HTTPS `/health` | `status=ok`、`scope=api_process_only`、运行版 `c32b190bee442e63ecab94618b52acbd24241f75` | 只证明网页 API 进程响应及版本，不证明全部依赖健康 |
| 最近应用发布 | [PR #34](https://github.com/XIANGLONGYAN/baoyan-platform/pull/34)，[run 42448093359](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/42448093359) 成功 | 小红书错误识别和停止采集修复 |
| 当前 Goal | 已清除 | 不按历史文档中的“active”自动续跑 |

本次没有重跑全部功能、调用付费模型或重新采集竞品。下表“已上线”来自各批已有验收记录，必须连同其局限阅读。

## 2. 接手前先处理协作边界

这些目录属于同一 Git 仓库的不同工作树，文件不会自动同步。不要把它们全部合并、覆盖或清理。

| 本机目录（共同前缀 `/Users/yanxianglong/Desktop/保研agent/`） | 实际用途与处理 |
| --- | --- |
| `yanlu-feature-rollout/` | 已开发功能与历史验收证据的主要位置；本次分支 `docs/xhs-recovery-delivery`、HEAD `925887e2a`，不是最新 main 的同义词 |
| `baoyan-platform/` | 旧 Skills 研究树，分支 `research/skills-collection-20261104`；大量未提交原文和记录必须保留，不能在此直接开发网页 |
| `yanlu-preparation-tracking/` | 未发布准备计划原型，详见第 6 节；当前本地分支 `feat/preparation-tracking`、WIP `9393ed95b`，已停止 |
| `yanlu-frontend-redesign/` | 已发现同事前端工作树及开放的 [PR #36](https://github.com/XIANGLONGYAN/baoyan-platform/pull/36)；本文未审查或接管该实现 |
| `yanlu-competitor-handoff/` | 本次纯文档交接工作树，不含原型功能改动 |

`yanlu-feature-rollout` 当前另有同事未提交改动：

- `docs/feature-coverage.md`、`docs/product-context.md`、`docs/project-state.md`、`docs/reports/README.md`。
- 新目录 `docs/reports/benchmark-research/`，含 `results.md`、`search-state.json`；不是 main 已收录的交付。
- 内容涉及 benchmark 调研与分工。先与负责人协调，不重新做一套、覆盖文件或替其提交。

本次还发现开放的研究草稿 [PR #13](https://github.com/XIANGLONGYAN/baoyan-platform/pull/13) 和路线讨论稿 [PR #3](https://github.com/XIANGLONGYAN/baoyan-platform/pull/3)。它们不等于已集成到 main，不因本文交接而合并。

接手功能时先 `git fetch origin main`，从当时最新 `origin/main` 建自己的短期分支或工作树，核对是否已有同事负责。历史 F39“重设计后置”不能覆盖同事后来单独获得的任务；当前应协调 PR #36，而不是重复实现整站设计。

## 3. 竞品来源和功能台账在哪里

先读以下现有材料，避免从头做一次全网大调研：

1. [功能覆盖台账](feature-coverage.md)：F01–F39、C01–C14 产品来源、R01–R11 开源线索与缺口。
2. [原开发目标](competitor-rollout-goal.md)：原范围、交付要求与各批记录。**其中“Goal active”已是历史状态**。
3. [项目状态](project-state.md)：各批真实模型/HTTPS、失败反例、调用量、清理和证据位置。
4. [产品上下文](product-context.md)、[架构](architecture.md)、[协作说明](../CONTRIBUTING.md)、[路线图](roadmap.md)。路线图部分“下一批”已完成，不能仅按其段落顺序开发。
5. [小红书故障记录](xhs-search-incident.md)：比旧 README 中 v2.7.0/图片未接入的描述更新。

用户提供的原始产品包括保研岛、高顿、后保研、保研圈、保研信息通知网、baoyan.site、轻保研、保研 AI、面包面试、职悟空、简小派、OfferReady，以及 baoyan-radar-skill。准确 URL 与核实范围见台账，不根据名字猜功能。

C04/C06/C13 曾读取失败，C08 宣称的源码入口曾为 404，仍需补证，不能当成已取得可复用代码。新增 C14 是用户提供的小红书笔记 [6acf7e4a000000001b01e4ae](https://www.xiaohongshu.com/explore/6acf7e4a000000001b01e4ae)：正文和 3 张图片已读，宣传海外导师发现、论文/资助/日期信息和邮件草稿。只吸纳可迁移流程，不把海外资格或全奖条件变成国内保研规则，也未宣称试用过其产品。

开源线索中优先看 ProfFound、baoyan_teacher_search、baoyan-mail-skills、baoyan-prep、ResumeAgent、ai-resume-agent、ResumeSkills、Light-Interview。实际复制或改写前核对文件、固定版本、许可证和依赖；“列为参考”不等于已经使用其代码。每批 README 写明到底复用了什么。

## 4. 当前已上线基础与边界

| 功能编号 | 网页入口 | 已有闭环及主要代码 | 不能由此推出的完成范围 |
| --- | --- | --- | --- |
| F01/F04 | `/application-profile` | 确认画像、材料辅助、问卷、草稿及历史；`modules/profile_intake` | 自报资料不等于独立验证，偏好不等于已掌握能力 |
| F02/F03/F21–F26 | `/materials` | 原文件保存/解析；七类材料起草、编辑、历史；MD/TXT/DOCX/PDF/PPTX 导出；`modules/materials` | 未完成精细简历版式、一页模板、精确介绍时长；提纲 PPTX 不等于精修答辩成品 |
| F15/F16 | `/mentor-discovery` | 同一 DeepSeek Key 原生 Search/Fetch、官网依据、可恢复任务；`modules/mentor_matching` | 真实社会学样本跨 3 校，非全网覆盖；同名、招生、资助与语义仍需核实 |
| F17 及原咨询 | `/mentor-matching` | 保留原 Node 导师工作流、有限样本、画像修订与咨询 Skill | 不能冒充跨校院校梯度定位或全面导师库 |
| F18/F19 | `/mentor-outreach` | 固定导师/画像→论文/作者证据→核对→邮件草稿→指定材料版本转申请联系记录；`mentor_matching/outreach` | 不读取或发送邮件；论文元数据不等于通读全文；能力、意向和日期措辞仍需复核 |
| F20 | `/resume-review` | 固定原简历/画像/目标→最多 12 条有据建议→选用/拒绝/撤回/手改→差异→副本或新版本；`materials/revision` | 不是全部条目的全面语义审核；必须保留原文、本人决定和待补事实 |
| F27/F28/F29/F30 | `/interview` | 固定画像/可选材料出 AI 练习题，多轮回答、追问、逐题反馈、整轮复盘，暂停/恢复/历史；`modules/interview` | 科研/英文小样本通过；没有真实院校题库、语音录像或全学科准确性保证 |
| F32/F34 及部分 F09/F19 | `/applications` | 申请项目、材料版本、阶段、截止/面试时间、站内提醒、手工联系、归档恢复、2–6 份 Offer 并列比较；`modules/applications` | 不自动投递/确认 Offer；不发送邮件、短信或系统推送 |
| F07/F08/F09 | `/notices` | 有限官网检索/正文/结构化公告/筛选匹配/URL 去重和更新；本人启用关注、变更未读、核对后转申请；`modules/official_notices` | 不保证公告全量覆盖或自动判定资格；不把新抓取日期直接覆盖本人确认时间 |
| F10/F11 | `/research` | 小红书关键词、正文、历史、来源；DeepSeek 总结/自主工具调研；`modules/xiaohongshu` | 单账号仍可能触发平台验证；不表示所有笔记都可读取或均与目标人物相关 |
| F02/F12 | `/reading` | 上传文件页/小红书所选图片→预览→逐项转写→本人修订→引用整理→材料保存；`modules/reading` | 所选图片识别不等于自动识别全部采集图片；原采集快照不自动回填识别结果 |

后端共同前缀：`backend/src/baoyan/`；前端页面位于 `frontend/src/modules/`，具体接入见 `frontend/src/app/App.tsx`。上述模块目录可有子流程，不固定模块数量，也不强制每模块一个 Agent。

### 已有质量反例必须保留

- 研究方法意向被改写成已有训练/能力；拟申请研究生年份被填进本科教育时间；拟开展访谈被写成已完成。已有窄范围检查，不等于语义问题解决。
- 导师报告需核对同名身份、作者、年份/发表状态；摘要/节选不能冒充论文全文。生成草稿不能冒充真实发送或已达成联系。
- 简历逐条修订只验证部分引用、数字、明确成果和否定/计划等情况，不保证所有跨项目语义正确；已保存原文/冻结请求/修订历史不得丢失。
- 原失败样本和实际调用量在项目状态及私有报告中；不能只保留最后成功的一次，或把 fixture 结果当真实模型效果。

## 5. 仍需推进的功能及建议衔接

这是一份接手顺序建议，不是已获新 Goal 的执行安排。先与对应负责人核对最新 main 和台账，再选择一批。

| 范围 | 当前缺口 | 可验收方向 |
| --- | --- | --- |
| F05 | 导师匹配不是院校梯度定位 | 确认画像＋有时间/来源的院校条件→定位理由、缺失信息和人工核对；不编造录取概率 |
| F06/F35 | 有准备咨询 Skill，没有线上可执行日程和训练追踪 | 复用第 6 节原型或自行评估后实现；任务、时间预算、产物、自查、本人进展、编辑历史和提醒分别验收 |
| F13 | 目前资料分散，缺统一经验/真题资料检索库 | 来源、年份、院校/学科和可使用范围可检索；真实题与 AI 练习题分开 |
| F14 | 社区/经验复盘未实现 | 先确认当前产品是否需要，不搬运他人社区内容 |
| F15/F16/F37 | 来源覆盖、身份消歧、逐句语义支持仍有限 | 由导师负责人推进检索覆盖；官网任职、论文身份、招生未知分开记录，保留失败院系 |
| F19 | 联系记录为手工，没有邮箱收发/线程 | 账号与授权、草稿审核、发送回执和回复识别需独立设计；现有权限不自动授权真实发信 |
| F21/F23/F26 | 精细材料排版、时长控制、PPT 模板未完成 | 在现有材料/版本/导出上迭代，避免新建重复材料库 |
| F29/F31 | 专业质量广泛验证、语音/视频/转写/回放未完成 | 复用文字面试，核对必要接口后做真实录音/转写/回放闭环；未验证前不声称现有 Key 已支持 |
| F33 | 网申识别与辅助填写未实现 | 普通网页不能操作其他站点登录页；先验证浏览器连接，逐字段预览确认，不代提交真实申请 |
| F36 | 上下文分散保存，尚未统一复用 | 明确每次使用的确认画像/材料/任务版本，修改和跨身份后缓存清理有证据 |
| F38 | 有行为测试和连通样本，无正式跨流程效果基准 | 同事已有 benchmark 调研和分工，先同步其未提交文件；不重复启动另一套评测项目 |
| F39 | 成长视觉、真实技能树/里程碑尚需按新设计协调 | 原优先级后置；目前 PR #36 已在做前端，先协调，不能把装饰进度当真实成果 |

每一项进一步拆成“触发操作→读取哪些确认资料→输出/保存什么→用户怎样修改→失败后怎样恢复→如何验证”。先交付一批完整流程，不以建目录、写提示词、挂按钮或统计采集数量结项。

## 6. 未发布准备计划原型：可接手，不可直接上线

- 路径：`/Users/yanxianglong/Desktop/保研agent/yanlu-preparation-tracking`。
- 分支：`feat/preparation-tracking`，本地 WIP `9393ed95b`，基于 `439e7880c`；未推送、未建 PR、未合并、未部署，工作树已保存干净。
- 说明：该树 `backend/src/baoyan/modules/applications/planning/README.md`。main 中没有这个子目录，不要误认为线上已有 `/preparation`。

已有代码：

1. `planning/schemas.py`：起始日、1–56 天、每日 10–240 分钟、目标/约束、可选申请项目、任务建议/选用/执行状态。
2. `planning/store.py`：私有 SQLite、冻结画像/项目/Skill、乐观版本、不可变历史、幂等回执、领取/取消/最多 2 次生成尝试、重启恢复。
3. `planning/service.py`：复用既有 `yanlu-preparation-plan/SKILL.md` 和 `model_api.json_completion`；验证日程范围、每日选用预算、证据编号；建议默认不选用、不视为已完成。
4. `planning/api.py`：账号归属、项目/材料版本校验、创建/读取/编辑/历史/取消/重试；只保存本人报告的进度。
5. `jobs.py`、现有 worker 和 `web.py` 的装配修改；前端类型生成脚本及 `frontend/src/modules/preparation/api.generated.ts`。
6. `backend/tests/test_preparation.py`：7 项离线测试通过；全部使用合成模型，无实际付费调用。

尚缺：前端页面/API 客户端/导航/表单及恢复、窄屏与可访问性核对、完整回归、真正队列/模型/HTTPS验收、部署检查脚本、台账与正式交付记录。代码仅是原型，仍需审查事务/并发/用量与取消、幂等语义、时间边界及历史恢复；7 项测试不是全面验收。

接手者先比较当前 main，决定继续利用或另行实现；不要直接合并整条分支。若利用原型，先在自己的新分支审查 `9393ed95b`，补齐真实闭环后再走正常 PR。

## 7. 技术和复用规则

- 已有栈：React/TypeScript/Vite、TanStack Query；Python/FastAPI/Pydantic；HttpOnly Cookie 身份；私有 SQLite 和已有 Huey worker。导师原 Node 流程保留。实际版本看锁文件。
- 公共装配：`backend/src/baoyan/web.py`；模型传输：`model_api.py`；队列注册：`jobs.py`；当前消费者仍在 `modules/xiaohongshu/worker.py`。名字历史上来自小红书，不代表需要为每个功能新增 worker 服务。
- 业务代码/connector/流程/Skill/README 尽量归同一业务模块；真正复用出现后再提公共层，不预建 infra、contracts、evals 等占位体系。
- 接口以实际 Pydantic/FastAPI 为源，`frontend/scripts/generate-api.mjs` 生成前端类型；不要手改 `api.generated.ts` 或维护第二份接口草案。
- 画像和材料必须固定本次版本。本人事实、偏好、计划、模型推断、经验帖、官方条件分开；引用存在不等于语义支持。
- 复用既有账号隔离、私有请求、缓存/草稿身份清理、版本与幂等机制。前端拿不到服务器 Key、Cookie 或数据库凭据。

Skills 由本聊天维护。main 的 `skills/` 当前只有首批 5 个外部原文快照；旧研究树还有大量原文和索引。资料存在不表示已运行或可投入生产，不要搬运整个研究树到功能分支；需要具体方法时与 Skills 负责人协调。运行中的 Skill 继续留在业务模块，权限、存储、预算和状态不能靠 Skill 提示词替代。

## 8. 开发、验收与发布

常规后端验证（仓库根）：

```bash
uv sync --project backend --extra api --extra model --frozen
uv run --project backend --extra api --extra model --frozen pytest -q
```

前端接口改变先生成，再检查（`frontend/`）：

```bash
npm ci
npm run api:generate
npm run api:check
npm run typecheck
npm run build
```

已有 `scripts/check_profile_intake.py`、`check_materials.py`、`check_mentor_discovery.py`、`check_interview.py`、`check_applications.py`、`check_notices.py`、`check_reading.py`、`check_mentor_outreach.py`、`check_resume_review.py`。先阅读参数和清理逻辑；默认合成/seeded 检查不等于真实模型测试，避免机械重跑旧付费探针或已删测试输入。

一批交付至少应包含：

- 实际网页入口和真实后端；确认输入、保存/恢复、失败/取消/重试边界。
- 双账号隔离、关联资源归属、固定版本、过期编辑和重复请求的必要行为检查。
- 实际目标页面的桌面/窄屏和关键交互验证；既有 `frontend-design`、`web-design-guidelines` 可沿用，不因此重设计整站。
- 必要的真实模型和 HTTPS 小样本，记录实际可取得的调用/用量、失败样本与局限；不把模型 fixture、源码或按钮当上线证据。
- 模块 README、F01–F39 台账、项目状态与用户决策的对应更新，尊重同事正在编辑的文件。
- 可审查 PR，通过检查后按已授权流程合并 main 自动发布，核对 Actions 与 `/health` 的实际运行 SHA；纯文档合并不会重新发布。
- 测试使用合成账号并按确切 owner 清理，仅清本次数据，保留真实账号、密码、任务和历史。

现有站点为关闭注册的团队内测站。未获新的具体授权，不改公开注册、不重置真实用户密码、不实际向导师发信、不提交真实申请、不购买服务。

## 9. 服务器、模型与小红书注意事项

服务器为用户已授权的香港 ECS。优先使用本机已有 Workbench 配置 `yanluai-hk`（`cn-hongkong`），不混用早期上海连接；已有凭据不再向用户重复索取，也不输出到聊天/Git。具体私有运行文件按部署文档和实际环境核对。

- 当前程序：`/srv/yanluai/current`；服务端配置：`/etc/yanluai/workbench.env`、`/etc/yanluai/xhs-mcp.env`。
- 持久业务数据在 `/var/lib/yanluai/`，不随发布删除。服务与数据库归属实际检查后再操作，不复制真实账号会话去做验收。
- 既有 DeepSeek 配置可支持已验证的 JSON 生成、原生 Search/Fetch 和已接入视觉流程；不是模型“凭空联网”。用户未设必要测试的日费用上限，记录用量，余额不足或真正缺少新能力时再对齐。
- 小红书生产 MCP 已单独更新到官方 `v2.7.3`，仅 loopback `127.0.0.1:18060`，官方 SHA 在 `connector/upstream.json`。普通应用发布不自动替换现有 MCP 二进制。
- 最近故障根因为平台要求采集账号本人安全验证，旧版本掩盖为超时。本人验证完成后，真实网页任务 [95289c47f2c54888a936b2b8d31b6810](https://yanluai.cn/research/95289c47f2c54888a936b2b8d31b6810) 成功搜索 1 次、读取 3 篇正文；新二进制登录/搜索/1 篇 997 字正文也通过，0 模型。
- 结果含同名无关人物，只证明链路恢复。再遇 `VERIFICATION_REQUIRED` / `UPSTREAM_RATE_LIMITED` 等应停止，不能换账号、无限重试或把失败当无笔记；网站登录和采集账号验证是两回事。
- 临时验证/诊断服务已停，二维码已清理，原状态回滚备份保留。不要复用旧二维码、恢复临时采集器或凭旧 PID 重启。
- Windows 导师批量队列的权威 `state.json` 未提供。本次没有续跑其 215 条，也没有重复其 90 条整理；应由原负责人依据真实状态去重续跑。

私有证据主要在 `yanlu-feature-rollout/var/deployment/` 和 `var/frontend-qa/`，被 Git 忽略；不把 Cookie、Key、二维码或真实学生资料补进交接 PR。

## 10. 接手后的第一轮建议

先回报“当前最新 main/运行版、负责哪项 F 编号、是否已有同事在做、准备复用哪些现成模块、这批怎样算可用”，再动代码。若接手 F06/F35，可从本地原型开始审查；若做前端或 benchmark，先协调已有负责人和未提交改动。完成一批不代表竞品全覆盖，未核实、未上线和剩余缺口继续明确记账。
