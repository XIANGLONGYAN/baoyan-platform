# 实际接口与历史草案

更新：2026-10-06。小红书查询 v0.1 已实现业务 API；其实际路由和 Pydantic 模型是接口的唯一来源。其他业务边界仍未固定，不要求所有未来功能采用同一种任务模型。

## 小红书 v0.1 的来源

- 数据模型：[`backend/src/baoyan/modules/xiaohongshu/schemas.py`](../backend/src/baoyan/modules/xiaohongshu/schemas.py)
- 路由与认证：[`backend/src/baoyan/modules/xiaohongshu/api.py`](../backend/src/baoyan/modules/xiaohongshu/api.py)
- 生成定义：[`contracts/generated/xhs-openapi.json`](../contracts/generated/xhs-openapi.json)
- 请求示例、状态与限制：[模块 README](../backend/src/baoyan/modules/xiaohongshu/README.md)

从仓库根目录生成：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api export-openapi --output contracts/generated/xhs-openapi.json
```

该命令不访问小红书或模型，不执行任务；本地配置会初始化私有目录和令牌。输出路径是生成物，不要手动另写一套字段。开发时修改模型/路由、重跑相关测试，再重新导出。前端确定后可根据生成定义接入 TypeScript 客户端，当前尚未交付自动客户端生成链路。参考 [FastAPI 官方 SDK 生成说明](https://fastapi.tiangolo.com/advanced/generate-clients/)。

## 当前接口约定

| 接口 | 响应 |
| --- | --- |
| `POST /api/xhs/tasks` | HTTP 202 + `TaskRecord`；支持 `Idempotency-Key`，返回 `Location` 与 `Idempotency-Replayed` |
| `GET /api/xhs/tasks` | 当前操作者任务列表，新到旧，`limit` 默认 20、范围 1–100 |
| `GET /api/xhs/tasks/{id}` | 当前快照及已保存来源 |
| `POST /api/xhs/tasks/{id}/cancel` | 最新取消状态，终态不被覆盖 |

任务接口统一使用 Bearer 令牌，当前解析为内部操作者 `internal`。无效身份为 401；不存在或非该 owner 的任务为 404；幂等键与请求冲突为 409；参数不符为 422；需要模型但配置缺失、或队列不可用为 503。没有承诺多用户产品身份与账号隔离。

`mode=collect` 必须有关键词，可不依赖模型；`research` 必须有问题。`collect` 设置 `summarize=true` 时也需要模型。字段范围、默认预算和结果详情以生成定义为准。

`TaskRecord` 包含任务 ID、owner、status/stage、时间、原请求、`ResearchResult`、错误及取消标记。结果分开保存模型回答、来源列表、警告、执行计数和 Skill 哈希。来源使用稳定笔记 ID，不把 MCP 临时 `note_ref` 或访问 token 当成公开结果。

## 历史文件如何处理

`contracts/openapi.json`、既有手写 JSON Schema、状态样例与 `contracts/modules.json` 仍是研究草案。空模块登记表不是当前运行时的允许列表，也不意味着查询包没有实现；原七模块候选继续保存在 `docs/proposals`。

这些文件不驱动已实现路由，不应该据其字段调用当前 API。骨架检查只检查历史文件及引用一致性，不能替代实际请求/响应测试。逐项有真实消费者时再迁移或归档，避免为了填满目录而增加功能。

## 继续保留的原则

- 认证身份和资源归属由服务端决定；终端页面不接触 MCP Cookie 和模型密钥。
- 任务状态与资料需要保存；关闭网页不丢任务，取消和中断有明确结果。
- 外部调用受预算约束；幂等提交和原子认领用于避免同一任务重复执行，不宣称跨系统恰好一次。
- 原始来源、模型推断与官方事实分开表达。引用存在检查不代替内容核验。
- 新接口按实际调用需求形成，不固定业务模块数量。
