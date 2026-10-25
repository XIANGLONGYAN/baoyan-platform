# 保研网页工作台

更新日期：2026-10-08。面向国内推免学生，以一个私有主仓库组织网页和后端业务模块。

GitHub：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)。

日常开发与上下文恢复从[当前项目状态](docs/project-state.md)和[产品方向与用户决策](docs/product-context.md)开始。2026-10-24 核对：最新前端/账号代码在 `feat/frontend-workbench`，[PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2) 仍为未合并草稿；接续时先核对实时 Git/PR 状态。

**当前已实现功能入口首页、工作台布局，以及小红书信息调研页面和后端模块。** 页面支持关键词采集、自然语言调研、任务进度、来源、历史和停止任务；模型相关方式需要服务端配置。已加入邮箱注册/验证/登录/找回密码、个人资料保存及按用户隔离的任务。已完成本地验证并部署云端 SSH 内测版，尚未开放公开域名访问；持续订阅、图片识别、文件上传和其他保研模块尚未实现。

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

打开 [本机工作台](http://127.0.0.1:18080)。此命令替代 `baoyan-xhs-api serve`，不要让两个服务占用同一端口。真实任务还需要独立 worker、MCP 服务及扫码登录，按[前端启动说明](frontend/README.md)操作；开发模式也在该文档中。

打开页面后先注册并验证邮箱。本地开发邮件保存在 `var/accounts/outbox/`，不会发送到真实邮箱；从私有 `.eml` 邮件打开验证链接后登录。上线须配置 SMTP 和 HTTPS，具体操作见[账号与部署指南](docs/accounts-and-deployment.md)。

网页 `/web-api/*` 使用 HttpOnly Cookie 会话；后端根据验证后的用户身份访问个人资料和任务。公共网页服务不再挂载内部 Bearer API；脚本需要时另启 `baoyan-xhs-api serve --port 18082`（仅本机）。旧 `internal` 任务保留在数据库，由内部 API 查看，不自动分配给新用户。

## 代码位置与模块边界

```text
frontend/src/
├── app/                     # 首页、路由、导航和工作台样式
├── modules/accounts/        # 注册登录、邮箱验证、资料编辑
├── modules/xiaohongshu/      # 信息调研页面及接口调用
└── shared/                  # 实际共用的组件与工具
backend/src/baoyan/
├── web.py                   # 网页入口、身份注入、浏览器请求边界
├── accounts/                # 共用账号、会话、资料、邮件与配置
└── modules/xiaohongshu/      # 连接器、完整流程、Skill、API、存储和 worker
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

2026-10-06 底层连接器已完成真实登录、关键词搜索和一篇正文读取，图片只取得链接。本轮账号、资料和任务隔离通过 252 项后端测试；页面通过类型生成一致性、类型检查和生产构建。浏览器已验证注册/验证/登录、资料保存后刷新、未保存离开提醒、切账号隔离、找回密码请求、窄屏和合成调研流程；没有新增真实模型或小红书查询。**网页提交到真实 MCP、worker、模型的完整效果，需要与操作者另行联合验收。**

仓库根目录运行后端检查：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

`frontend/` 中运行 `npm run api:check`、`npm run typecheck` 和 `npm run build`。浏览器交互检查与真实服务、研究内容质量分别验收；不能用合成结果代表真实调研质量。2026-10-25 已在云机通过账号/资料 HTTP 冒烟与网页服务重启持久化检查，并经 SSH 转发看到登录页；当前没有公开域名服务或 GitHub Actions。

## 架构与设计文档

- [小红书 v0.1 决策记录](docs/adr/0002-xhs-research-v01.md)
- [接口说明](docs/contracts.md)
- [迭代路线和验收顺序](docs/roadmap.md)
- [参考项目与架构修订](docs/architecture.md)
- [用户数据与上传文件](docs/data-and-files.md)：长期档案、文件与记忆设计，尚未完整实现。
- [2026-10-03 架构汇报](docs/architecture-report-2026-10-03.md)：历史快照，最新实现以代码和当前 README 为准。
- [主仓库决策](docs/adr/0001-monorepo.md)
- [开发规则](AGENTS.md)

实际路由与 Pydantic 模型生成 `/openapi.json`；前端生成 `api.generated.ts` 并实际使用，不维护独立接口草案。顶层 `contracts/`、`apps/`、`tests/`、`infra/`、`evals/` 占位已清理，文档保留，小红书评测材料归模块内部。`pilot.json` 仍是未执行的采样计划。

`.env`、登录状态、任务数据库与真实资料留在 Git 忽略的私有路径中。`scripts/` 保存小红书服务启动入口和已实际使用的 systemd 网页/worker 配置；公共代码在确有复用时提取。
