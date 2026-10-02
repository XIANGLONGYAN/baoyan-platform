# backend

后台业务边界仍开放。目前已实现第一个独立连接器：[小红书MCP接入](src/baoyan/connectors/xiaohongshu/README.md)。它提供通用读取工具和API模型调用示例；网页、业务API、数据库和保研工作流仍待开发。

从仓库根目录安装和测试：

```bash
uv sync --project backend --extra model --frozen
uv run --project backend --extra model --frozen pytest
```

依赖在pyproject.toml中声明，并以uv.lock锁定。其他src/baoyan分层继续作为占位提案，不由其存在固定业务模块或通用运行平台。
