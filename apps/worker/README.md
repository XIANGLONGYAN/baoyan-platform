# 小红书任务 worker

实际代码在 [`backend/src/baoyan/modules/xiaohongshu/worker.py`](../../backend/src/baoyan/modules/xiaohongshu/worker.py)，本目录只保留进程说明。复用 Huey `SqliteHuey` 的持久队列与消费者，没有自建调度器。任务请求、状态和来源另存 SQLite 任务库。

从仓库根目录在独立终端运行：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
```

API 和 worker 必须使用相同的 `XHS_APP_DATA_DIR`（默认 `var/xhs-app`）和模型/MCP 配置。底层 MCP 服务及小红书扫码登录需要另外准备，详见[模块 README](../../backend/src/baoyan/modules/xiaohongshu/README.md)。

当前边界：

- 一份小红书登录状态、一个 worker、一次一个任务，使用 macOS/Linux 文件锁防止同一目录重复启动。
- 从队列取得任务后，数据库原子认领 `queued → running`；重复队列消息不重复执行已经运行或结束的任务。
- 在任务总时限内运行查询流程，检查持久取消请求，保留已经保存的来源。
- 重启时把旧 `running` 任务标记 `interrupted`（已请求取消则为 `cancelled`），不自动重放外部调用；仍为 `queued` 的任务重新加入队列。
- 当前不是分步骤断点续跑，没有自动重试外部采集，没有定时订阅，没有多机租约或账号池。不要绕过本入口另启消费者。

关闭 API 请求或调用脚本不等于停止后台任务；取消通过业务 API 提交。worker 停止后，历史快照仍在数据库中，后续可通过 API 查询。
