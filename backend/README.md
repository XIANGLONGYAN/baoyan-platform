# backend

后端以 Python 包组织，在一个仓库内维护公共账号能力与业务模块：

- `src/baoyan/accounts/`：复用 FastAPI Users 的注册、验证、密码、Cookie 数据库会话；保存个人资料，提供当前用户依赖。
- `src/baoyan/web.py`：网页应用入口，装配账号和小红书路由，检查 Host/Origin、请求大小和登录限流；不公开服务令牌接口。
- [小红书模块](src/baoyan/modules/xiaohongshu/README.md)：连接器、完整流程、Skill、API、Huey 队列、任务存储和 worker。

账号库默认 `var/accounts/accounts.sqlite3`，任务/队列为 `var/xhs-app/`，小红书登录状态为 `var/xhs-mcp/`。这些目录都不提交 Git。网页、后台 worker 和 MCP 是独立进程；初版仍采用单机持久磁盘。用户数据隔离在 API 检查，后台 worker 通过可信内部调用按任务编号执行。

从仓库根目录安装和测试：

```bash
uv sync --project backend --extra api --extra model --frozen
uv run --project backend --extra api --extra model --frozen pytest
```

依赖由 `pyproject.toml` 声明、`uv.lock` 锁定。网页启动：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-web serve
```

该入口默认 `http://127.0.0.1:18080`，前端需预先构建。开发模式的邮箱验证/重置链接写入私有本地邮件；生产模式使用固定HTTPS和显式密钥；closed内测可停用邮件，由管理员开通账号，invite注册需SMTP和邀请码，详见[账号与部署指南](../docs/accounts-and-deployment.md)。账号工厂构造不写文件，应用 lifespan 初始化数据库；初版 schema v1，未知数据库版本拒绝自动覆盖。

实际查询还需要独立后台进程与 MCP：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
```

详细启动见[前端 README](../frontend/README.md)。采集启用但没有worker的任务会等待；缺少模型时仅允许无总结的关键词采集。2026-11-03香港MCP与关键词采集HTTPS闭环通过，11月4日接入用户提供的DeepSeek API、升级采集器至v2.7.0，真实关键词总结与自主调研均通过，见模块说明。

原本的单操作者脚本 API 仍可独立启动，与网页共用任务库：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api serve --port 18082
```

该入口仍通过私有 Bearer 令牌访问 `internal` 身份的任务，只用于本机脚本。它不代表注册用户，不能作为公网反向代理目标；网页任务不会出现在此身份的列表中。

后端请求/响应模型及真实路由是接口唯一来源。在 `frontend/` 运行 `npm run api:generate` 更新各模块使用的生成类型，再执行 `npm run api:check`。独立小红书 schema 仍可通过 `baoyan-xhs-api export-openapi --output var/generated/xhs-openapi.json` 导出。

当前实现不含文档上传、导师推荐、定时订阅、付费套餐或管理界面；这些能力随实际需求接入，不因历史占位目录而必须实现。
