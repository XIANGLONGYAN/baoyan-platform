# 微信与 QQ 消息订阅

在 backend 目录执行 `uv sync --frozen --extra message-sources`。两个入口共用 BAOYAN_MESSAGE_DB 指向的私有 SQLite 文件，以及 BAOYAN_QQ_GROUPS 中按用户配置的群 openid 列表，例如 `{"demo":["sandbox-group"]}`。目录须存在且仅服务账号可访问。

- MCP 客户端以 stdio 启动 `uv run --no-sync python -m baoyan.modules.message_sources.server`，由可信宿主为每个账号单独设置 BAOYAN_MESSAGE_USER。调用 list_sources 后用 set_subscription 选择来源和关键词。微信支持提交公众号文章链接或用户转入的文本。文章返回截止时间相关原句，供用户核对。
- QQ 接收端用 `uv run --no-sync uvicorn baoyan.modules.message_sources.qq:app` 启动。设置 BAOYAN_QQ_APP_ID 和 BAOYAN_QQ_SECRET，在 QQ 开放平台配置转发到 /qq/events 的 HTTPS 回调并订阅 GROUP_AT_MESSAGE_CREATE。使用机器人已加入的获准测试群。
- 匹配后立即写入收件箱。管理员后续可用 list_alerts(after_id) 增量读取并展示提醒。订阅关键词采取全部命中，同一用户、来源、事件只产生一次提醒。微信来源的文章与手动导入仅匹配提交者。

运行测试：`uv run --extra message-sources pytest tests/test_message_sources.py`。上线前用平台沙箱与真实文章核验。
