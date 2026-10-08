# 保研网页工作台

更新日期：2026-10-08。面向国内推免学生，以一个私有主仓库组织网页和后端业务模块。

GitHub：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)。

**当前已实现功能入口首页、工作台布局，以及小红书信息调研页面和后端模块。** 页面支持关键词采集、自然语言调研、任务进度、来源、历史和停止任务；模型相关方式需要服务端配置。当前供本机单操作者验证，尚未实现多用户登录、持续订阅、图片识别或其他保研模块。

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

前端通过本机 `/web-api/xhs/*` 桥接调用业务能力，服务端令牌不进入浏览器。原 `/api/xhs/*` 继续要求 Bearer，供脚本和后续流程调用。此本机桥接不是用户登录系统，不应通过公开代理或隧道对外暴露。

## 代码位置与模块边界

```text
frontend/src/
├── app/                     # 首页、路由、导航和工作台样式
├── modules/xiaohongshu/      # 信息调研页面及接口调用
└── shared/                  # 实际共用的组件与工具
backend/src/baoyan/
├── web.py                   # 本机网页服务与浏览器桥接
└── modules/xiaohongshu/      # 连接器、完整流程、Skill、API、存储和 worker
backend/tests/               # 后端行为检查与隔离的合成预览入口
```

业务按功能聚合，后续导师推荐、问卷等模块按实际职责形成，不固定数量，也不要求一个模块对应一个 Agent。小红书采用 FastAPI、Huey SQLite 队列和 SQLite 任务库；工具允许列表、预算、取消、鉴权和来源记录由代码保证，Skill 提供调研方法。

- [网页 README](frontend/README.md)：启动、开发、类型生成和接入新功能。
- [查询模块 README](backend/src/baoyan/modules/xiaohongshu/README.md)：请求格式、Skill、任务保存、预算和限制。
- [查询 Skill](backend/src/baoyan/modules/xiaohongshu/skills/xhs-research/SKILL.md)：关键词、相关性、出处和信息缺口。
- [HTTP API 调用示例](backend/examples/xhs_task_api.py)：通过认证接口提交与轮询任务。
- [底层 MCP 连接器](backend/src/baoyan/modules/xiaohongshu/connector/README.md)：锁定的上游浏览器服务和官方 MCP SDK。
- [通用模型调用示例](backend/examples/xhs_api_model.py)：用于底层工具调用验证。

## 验证范围

2026-10-06 底层连接器已完成真实登录、关键词搜索和一篇正文读取，图片只取得链接。本轮网页与浏览器桥接采用离线行为检查和标注为合成内容的状态预览；没有新增真实模型或小红书查询。**网页提交到真实 MCP、worker、模型的完整效果，需要与操作者另行联合验收。**

仓库根目录运行后端检查：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

`frontend/` 中运行 `npm run api:check`、`npm run typecheck` 和 `npm run build`。浏览器交互检查与真实服务、研究内容质量分别验收；不能用合成结果代表真实调研质量。目前没有对外上线服务或 GitHub Actions。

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

`.env`、登录状态、任务数据库与真实资料留在 Git 忽略的私有路径中。`scripts/` 只保留小红书服务启动入口；公共代码在确有复用时提取。
