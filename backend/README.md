# backend

后端当前实现一个小红书模块，工具接入、完整流程与Skill集中在同一目录：

- [模块内部的 MCP 连接器](src/baoyan/modules/xiaohongshu/connector/README.md)：登录检查、搜索、正文读取和模型工具调用桥接。
- [小红书查询模块 v0.1](src/baoyan/modules/xiaohongshu/README.md)：研究 Skill、共用查询流程、业务 API、Huey 后台队列、SQLite 任务快照、取消与执行预算。

模块为单操作者内部验证版。API 和 worker 是共用 Python 包的两个进程，实际代码位于 `src/baoyan/modules/xiaohongshu`；底层 MCP 是第三个独立进程。暂时没有完整网页、多用户登录、持续订阅或其他保研流程。

从仓库根目录安装和测试：

```bash
uv sync --project backend --extra api --extra model --frozen
uv run --project backend --extra api --extra model --frozen pytest
```

依赖在 `pyproject.toml` 中声明，以 `uv.lock` 锁定。`api` 安装 FastAPI、Uvicorn 和 Huey；`model` 安装模型 SDK。纯连接器仍可独立使用。完整启动、登录和配置步骤见查询模块 README；两个业务进程都需要加载同一份本机 `.env`。

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api init
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api serve
```

在另一个终端运行：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
```

业务 API 默认 `http://127.0.0.1:18080`，交互文档 `/docs`；任务接口需本机 Bearer 令牌。模型未配置时只能使用无总结的明确关键词 `collect` 模式。默认私有目录为 `var/xhs-app`，与原有 `var/xhs-mcp` 登录状态分开。

实际接口的唯一来源是查询模块 Pydantic 模型及 FastAPI 路由。修改接口后从仓库根目录导出：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api export-openapi --output contracts/generated/xhs-openapi.json
```

其他分层占位目录不定义必须实现的公共平台或业务模块。已保存来源、持久任务状态与未来学生长期记忆仍是不同责任，按真实需求演进。
