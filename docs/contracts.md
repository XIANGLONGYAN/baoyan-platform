# 实际接口与历史草案

更新：2026-10-15。网页账号、个人资料和小红书查询已实现接口；实际路由和 Pydantic 模型是接口的唯一来源。其他业务边界仍未固定，不要求所有未来功能采用同一种任务模型。

## 小红书 v0.1 的来源

- 数据模型：[`backend/src/baoyan/modules/xiaohongshu/schemas.py`](../backend/src/baoyan/modules/xiaohongshu/schemas.py)
- 路由与认证：[`backend/src/baoyan/modules/xiaohongshu/api.py`](../backend/src/baoyan/modules/xiaohongshu/api.py)
- 生成定义：运行中的服务提供 `/openapi.json`；需要文件时按下面命令导出，不在仓库维护副本。
- 请求示例、状态与限制：[模块 README](../backend/src/baoyan/modules/xiaohongshu/README.md)

从仓库根目录生成：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api export-openapi --output var/generated/xhs-openapi.json
```

该命令不访问小红书或模型，不执行任务；本地配置会初始化私有目录和令牌。输出路径是生成物，不要手动另写一套字段。开发时修改模型/路由、重跑相关测试，再重新导出。前端已通过 `frontend/scripts/generate-api.mjs` 从真实账号路由和小红书 API 生成各自的 `api.generated.ts` 并实际使用。在 frontend 运行 `npm run api:generate` 更新、`npm run api:check` 检查；不需要先导出此 JSON 才能生成类型。参考 [FastAPI 官方 SDK 生成说明](https://fastapi.tiangolo.com/advanced/generate-clients/)。

## 网页与内部脚本接口

网页由 `baoyan.web` 装配 `/web-api/auth/*`、`/web-api/account/profile` 与 `/web-api/xhs/*`。网页通过可撤销的 HttpOnly Cookie 会话取得已验证用户身份，小红书任务按用户隔离。接口和限制见[账号说明](../backend/src/baoyan/accounts/README.md)与[模块说明](../backend/src/baoyan/modules/xiaohongshu/README.md)。网页应用不挂载内部 Bearer API。

下表描述独立 `baoyan-xhs-api` 内部脚本入口；它与网页复用小红书业务 APIRouter，但使用不同认证依赖和路径前缀。

## 内部脚本接口约定

| 接口 | 响应 |
| --- | --- |
| `POST /api/xhs/tasks` | HTTP 202 + `TaskRecord`；支持 `Idempotency-Key`，返回 `Location` 与 `Idempotency-Replayed` |
| `GET /api/xhs/tasks` | 当前操作者任务列表，新到旧，`limit` 默认 20、范围 1–100 |
| `GET /api/xhs/tasks/{id}` | 当前快照及已保存来源 |
| `POST /api/xhs/tasks/{id}/cancel` | 最新取消状态，终态不被覆盖 |

上述内部脚本接口使用 Bearer 令牌，解析为内部操作者 `internal`；网页对应的 `/web-api/xhs/*` 使用已验证网站用户的 UUID。无效身份为 401；不存在或非该 owner 的任务为 404；幂等键与请求冲突为 409；参数不符为 422；需要模型但配置缺失、或队列不可用为 503。网站账号与任务隔离已实现；逐用户小红书账号绑定仍未实现。

`mode=collect` 必须有关键词，可不依赖模型；`research` 必须有问题。`collect` 设置 `summarize=true` 时也需要模型。字段范围、默认预算和结果详情以生成定义为准。

`TaskRecord` 包含任务 ID、owner、status/stage、时间、原请求、`ResearchResult`、错误及取消标记。结果分开保存模型回答、来源列表、警告、执行计数和 Skill 哈希。来源使用稳定笔记 ID，不把 MCP 临时 `note_ref` 或访问 token 当成公开结果。

## 历史文件如何处理

顶层 `contracts/` 的手写草案、空模块登记和提交的生成文件已清理。它们不参与实际服务运行，历史内容仍可从Git记录查看。`docs/proposals/` 中的方案仅供回溯，不驱动当前接口。

接口字段修改在Pydantic模型和路由中完成，验证实际请求与响应后按需导出，不同时手工维护多套定义。导出的文件位于忽略目录，不要求每次代码修改都提交一份JSON副本。

## 继续保留的原则

- 认证身份和资源归属由服务端决定；终端页面不接触 MCP Cookie 和模型密钥。
- 任务状态与资料需要保存；关闭网页不丢任务，取消和中断有明确结果。
- 外部调用受预算约束；幂等提交和原子认领用于避免同一任务重复执行，不宣称跨系统恰好一次。
- 原始来源、模型推断与官方事实分开表达。引用存在检查不代替内容核验。
- 新接口按实际调用需求形成，不固定业务模块数量。
