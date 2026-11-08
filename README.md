# 研路 AI · 保研网页工作台

更新日期：2026-11-08。面向国内推免学生，以一个私有主仓库组织网页和后端业务模块。

`feat/profile-intake` 已接入[研究画像](backend/src/baoyan/modules/profile_intake/README.md)，见[已合并PR #4](https://github.com/XIANGLONGYAN/baoyan-platform/pull/4)：原版材料辅助与18题分支、学科目录、细分经历与考试、五项DeepSeek辅助、当前账号草稿、确认版本及恢复。沿用React／Python／Cookie登录；导师匹配见独立模块 `backend/src/baoyan/modules/mentor_matching` 与 `/mentor-matching`。当前发布结果见项目状态和PR检查，不能由代码存在推断云端已启用。

GitHub：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)。

日常开发与上下文恢复从[当前项目状态](docs/project-state.md)和[产品方向与用户决策](docs/product-context.md)开始；多人开发先看[协作与分支说明](CONTRIBUTING.md)。协作基线统一为 `main`，功能分支通过PR接入；完整工作台的集成记录见[PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2)。PR检查不发布网站，合并main后自动发布。

竞品功能开发接手请先读[竞品功能吸纳交接](docs/competitor-feature-handoff.md)，其中区分最新分工、已上线范围、未发布原型和同事正在进行的工作。

**团队内测入口：[yanluai.cn](https://yanluai.cn)。** 香港网页/API、worker、HTTPS和GitHub自动发布已完成验收；关闭公开注册，管理员开通账号，用户通过私有一次性链接自行设置密码。登录、个人资料保存及用户隔离可用。

**小红书关键词采集已完成真实HTTPS验收。** 2026-11-03香港登录、搜索、正文与任务历史通过，采集已开启；11月4日接入DeepSeek并升级采集器v2.7.0，总结与自主调研均已通过真实HTTPS验收，见项目状态。信息调研模块的持续订阅、图片识别和文件上传尚未实现；研究画像已支持PDF/DOCX/TXT材料辅助。

**材料工作台**：`/materials`已上线，按账号保存原文件，基于确认画像起草七类申请材料，编辑历史版本并导出MD/TXT/DOCX/PDF/PPTX。生成稿仍需本人核对，详见[模块说明](backend/src/baoyan/modules/materials/README.md)。

**联网找导师**：`/mentor-discovery`已实现原生DeepSeek搜索/读取和可恢复任务，复用现有Key，无需Tavily；PR16已发布并通过真实HTTPS小样本检索及账号隔离；域名目前仅覆盖edu.cn/ac.cn/cas.cn，招生仍需核实。原`/mentor-matching`两样本工作台保留，详见[导师模块](backend/src/baoyan/modules/mentor_matching/README.md)。

**面试练习**：`/interview`已上线，按固定画像与可选材料进行逐题回答、动态追问、反馈和复盘，支持暂停、历史与重练条件准备。科研/英文真实HTTPS两题样本通过；题目为AI练习题，语音/录像和院校真题库待实现，见[面试模块](backend/src/baoyan/modules/interview/README.md)。

**申请工作台**：`/applications`已上线，记录申请项目与材料版本、截止和面试时间、联系日志与Offer，支持站内提醒、历史/归档恢复及并列比较；双账号真实HTTPS流程通过。本批日期由本人填写，不代发邮件或提交申请，见[模块说明](backend/src/baoyan/modules/applications/README.md)。

**官方公告雷达**：`/notices`已上线，按院校/学科/入学年查找，保存官网原文、引文、年份/日期线索、历史与匹配参考；支持明确启用的持续关注及核对后转入申请。一次真实到期订阅HTTPS链路已通过；限官方域名与页面预算，未知时间不补造，见[模块说明](backend/src/baoyan/modules/official_notices/README.md)。

## 启动工作台

在仓库根目录安装依赖：

```bash
uv sync --project backend --extra api --extra model --frozen
```

进入 `frontend/` 安装并构建页面：

```bash
npm ci
npm run api:check
npm run build
```

回到仓库根目录，按 `.env.example` 准备 `.env`，启动网页和 API：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-web serve
```

打开 [本机工作台](http://127.0.0.1:18080)。此命令替代 `baoyan-xhs-api serve`，不要让两个服务占用同一端口。导师联网查找需要启动现有worker；小红书真实采集还需要MCP服务及扫码登录，按[前端启动说明](frontend/README.md)操作；开发模式也在该文档中。

本机默认开发配置下，打开页面后先注册并验证邮箱。本地开发邮件保存在 `var/accounts/outbox/`，不会发送到真实邮箱；从私有 `.eml` 邮件打开验证链接后登录。团队内测使用关闭注册/停用邮件，开放邀请注册时另配SMTP；生产使用固定HTTPS地址，具体操作见[账号与部署指南](docs/accounts-and-deployment.md)。

网页 `/web-api/*` 使用 HttpOnly Cookie 会话；后端根据验证后的用户身份访问个人资料和任务。公共网页服务不再挂载内部 Bearer API；脚本需要时另启 `baoyan-xhs-api serve --port 18082`（仅本机）。旧 `internal` 任务保留在数据库，由内部 API 查看，不自动分配给新用户。

## 代码位置与模块边界

```text
frontend/src/
├── app/                     # 首页、路由、导航和工作台样式
├── modules/accounts/        # 注册登录、邮箱验证、资料编辑
├── modules/profile-intake/  # 研究画像采集、核对、草稿及确认版本
├── modules/xiaohongshu/      # 信息调研页面及接口调用
├── modules/materials/        # 原文件、生成草稿、编辑版本与导出
├── modules/mentor-matching/  # 原导师样本工作台
├── modules/mentor-discovery/ # 联网查找、依据及历史
└── shared/                  # 实际共用的组件与工具
backend/src/baoyan/
├── web.py                   # 网页入口、身份注入、浏览器请求边界
├── accounts/                # 共用账号、会话、资料、邮件与配置
├── modules/profile_intake/  # 确认画像、版本存储及本人API
├── modules/mentor_matching/ # 原Node工作流和新增Python原生联网发现
├── modules/materials/       # 私有文件/版本、生成及导出
└── modules/xiaohongshu/      # 连接器、完整流程、Skill、API、存储和共用Huey worker
backend/tests/               # 后端行为检查与隔离的合成预览入口
```

业务按功能聚合，后续导师推荐、问卷等模块按实际职责形成，不固定数量，也不要求一个模块对应一个 Agent。小红书采用 FastAPI、Huey SQLite 队列和 SQLite 任务库；工具允许列表、预算、取消、鉴权和来源记录由代码保证，Skill 提供调研方法。

- [账号与部署指南](docs/accounts-and-deployment.md)：本地验证邮件、资料保存、上线配置和需要操作者准备的服务。
- [网页 README](frontend/README.md)：启动、开发、类型生成和接入新功能。
- [查询模块 README](backend/src/baoyan/modules/xiaohongshu/README.md)：请求格式、Skill、任务保存、预算和限制。
- [查询 Skill](backend/src/baoyan/modules/xiaohongshu/skills/xhs-research/SKILL.md)：关键词、相关性、出处和信息缺口。
- [HTTP API 调用示例](backend/examples/xhs_task_api.py)：通过认证接口提交与轮询任务。
- [底层 MCP 连接器](backend/src/baoyan/modules/xiaohongshu/connector/README.md)：锁定的上游浏览器服务和官方 MCP SDK。
- [通用模型调用示例](backend/examples/xhs_api_model.py)：用于底层工具调用验证。

## 验证范围

2026-10-06 底层连接器在本机完成真实登录、搜索和一篇正文读取，图片只取得链接；这不是云端或完整模型流程验收。2026-10-29 后端264项检查及前端API一致性、类型和构建通过；GitHub实际自动发布成功，首次约102秒。

云端已验证关闭注册、一次性密码链接、Secure/HttpOnly会话、资料隔离、发布/重启后会话与资料保留，以及SQLite一致性备份的隔离恢复。浏览器核对登录、资料保存、桌面与360px窄屏和采集未启用提示。合成账号验收后已删除，真实账号保留。以上为10月29日验收范围；11月3日已追加真实云端小红书搜索/正文/历史验收，11月4日模型闭环进度见项目状态。

仓库根目录运行后端检查：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

`frontend/` 中运行 `npm run api:check`、`npm run typecheck` 和 `npm run build`。浏览器交互检查与真实服务、研究内容质量分别验收；不能用合成结果代表真实调研质量。2026-10-25 上海SSH内测是历史记录；当前香港公开入口及发布方式见[部署说明](docs/accounts-and-deployment.md)和[GitHub配置](.github/README.md)。

## 架构与设计文档

- [保研 Skill 库](skills/README.md)：已有业务Skill索引、外部原文快照及候选。
- [竞品功能覆盖台账](docs/feature-coverage.md)：第一批39项功能、参考来源与待开发交付。

- [小红书 v0.1 决策记录](docs/adr/0002-xhs-research-v01.md)
- [接口说明](docs/contracts.md)
- [迭代路线和验收顺序](docs/roadmap.md)
- [参考项目与架构修订](docs/architecture.md)
- [用户数据与上传文件](docs/data-and-files.md)：长期档案、文件与记忆设计，尚未完整实现。
- [2026-10-03 架构汇报](docs/architecture-report-2026-10-03.md)：历史快照，最新实现以代码和当前 README 为准。
- [主仓库决策](docs/adr/0001-monorepo.md)
- [开发规则](AGENTS.md)

实际路由与 Pydantic 模型生成 `/openapi.json`；前端生成 `api.generated.ts` 并实际使用，不维护独立接口草案。顶层 `contracts/`、`apps/`、`tests/`、`infra/`、`evals/` 占位已清理，文档保留，小红书评测材料归模块内部。`pilot.json` 仍是未执行的采样计划。

`.env`、登录状态、任务数据库与真实资料留在 Git 忽略的私有路径中。`scripts/` 保存小红书服务启动入口和已实际使用的发布、备份、Caddy及systemd配置；公共代码在确有复用时提取。

**图文与扫描件**：`/reading`已上线，可选材料PDF/图片或本人小红书来源图片，保留预览、原始转写和人工修订，整理后另存材料库。真实PNG、扫描PDF及公开笔记三图HTTPS检查通过；只覆盖所选页图，识别仍须核对，见[模块说明](backend/src/baoyan/modules/reading/README.md)。

**导师联系前准备**：`/mentor-outreach`已上线，固定导师和画像、核对公开论文/作者后生成可编辑草稿，并把指定版本转入同校申请联系记录。真实链路和定向写作检查通过；仍需本人核对事实与措辞，见[模块说明](backend/src/baoyan/modules/mentor_matching/outreach/README.md)。

**简历逐条修改**：`/resume-review`已上线，导入或选择一版简历，按目标核对建议与依据，逐条选用、手改或撤回，再另存目标版或新版本。原件/历史保留，真实HTTPS和模型小样本通过；见[模块说明](backend/src/baoyan/modules/materials/revision/README.md)。
