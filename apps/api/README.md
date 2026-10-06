# API 进程

小红书查询 v0.1 已采用 FastAPI；实际代码在 [`backend/src/baoyan/modules/xiaohongshu/api.py`](../../backend/src/baoyan/modules/xiaohongshu/api.py)，本目录只保留进程说明。

API 负责 Bearer 鉴权、提交任务、读取历史/进度/结果和请求取消。耗时工作交给独立 Huey worker，关闭网页不取消任务。当前仅有单操作者 `internal`，使用者共享本机小红书账号与任务历史，尚无多用户登录。

从仓库根目录运行：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api init
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api serve
```

默认 `127.0.0.1:18080`；交互文档在 `/docs`，接口为 `/api/xhs/tasks`、`/api/xhs/tasks/{id}` 和取消子路径。使用 `XHS_API_KEY`，或在其留空时自动生成 `var/xhs-app/api_token`。初始化命令仅输出路径，不输出密钥。

`/health` 只说明 API 进程可响应；不能替代 worker、模型和小红书登录检查。当前进度通过轮询任务快照取得，尚未实现 SSE、WebSocket 或正式网页。

完整配置、请求示例和运行边界见[模块 README](../../backend/src/baoyan/modules/xiaohongshu/README.md)。实际接口由代码生成到 `contracts/generated/xhs-openapi.json`，旧手写 `contracts/openapi.json` 不是本服务定义。
