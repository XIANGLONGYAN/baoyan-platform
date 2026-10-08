"""Product-facing API; does not expose the MCP endpoint or account credentials."""

from collections.abc import Callable
import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from baoyan.modules.xiaohongshu.connector.model import ModelConfigurationError, ModelSettings
from .schemas import ResearchRequest, TaskRecord, WorkspaceCapabilities
from .settings import Settings
from .store import IdempotencyConflict, TaskStore


def create_app(
    settings: Settings | None = None,
    *,
    store: TaskStore | None = None,
    enqueue: Callable[[str], object] | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = store or TaskStore(settings.database)
    if enqueue is None:
        from .queue import build_queue
        _, enqueue = build_queue(settings)
    app = FastAPI(
        title="保研小红书查询 API", version="0.1.0",
        description="单账号内部验证版。任务在独立 worker 执行；API 不提供小红书登录凭据。",
    )
    app.state.store = store
    bearer = HTTPBearer(auto_error=False)

    def operator(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
        if credentials is None or not hmac.compare_digest(
            credentials.credentials.encode(), settings.api_key.encode()
        ):
            raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "请提供本机API访问令牌。"},
                                headers={"WWW-Authenticate": "Bearer"})
        return settings.owner_id

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, exc):
        # Pydantic normally includes the submitted input in errors; keep it private.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(error["loc"]), "type": error["type"], "msg": error["msg"]}
            for error in exc.errors()
        ]})

    @app.get("/health", tags=["service"])
    def health():
        return {"status": "ok", "version": "0.1.0", "scope": "api_process_only"}

    @app.get("/api/xhs/capabilities", response_model=WorkspaceCapabilities, tags=["service"])
    def capabilities(_owner: Annotated[str, Depends(operator)]):
        # Configuration presence is not a provider, MCP or worker health check.
        try:
            ModelSettings.from_env()
        except ModelConfigurationError:
            return WorkspaceCapabilities(model_configured=False)
        return WorkspaceCapabilities(model_configured=True)

    @app.post("/api/xhs/tasks", response_model=TaskRecord, status_code=202, tags=["tasks"])
    def submit(
        request: ResearchRequest,
        response: Response,
        owner: Annotated[str, Depends(operator)],
        idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None,
    ):
        if request.needs_model:
            try:
                ModelSettings.from_env()
            except ModelConfigurationError:
                raise HTTPException(503, detail={"code": "MODEL_NOT_CONFIGURED",
                    "message": "请在服务端配置有效的MODEL_API_BASE、MODEL_NAME和MODEL_API_KEY。"}) from None
        try:
            record, created = store.create(request, owner, idempotency_key)
        except IdempotencyConflict:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT",
                "message": "同一个Idempotency-Key已用于不同请求。"}) from None
        if created:
            try:
                enqueue(record.id)
            except Exception:
                from .schemas import Issue
                store.finish(record.id, "failed", record.result,
                             Issue(code="QUEUE_UNAVAILABLE", message="任务未能加入执行队列，请检查服务。"))
                raise HTTPException(503, detail={"code": "QUEUE_UNAVAILABLE", "task_id": record.id,
                    "message": "任务未能加入执行队列，请检查服务。"}) from None
        response.headers["Location"] = f"/api/xhs/tasks/{record.id}"
        response.headers["Idempotency-Replayed"] = str(not created).lower()
        return record

    @app.get("/api/xhs/tasks", response_model=list[TaskRecord], tags=["tasks"])
    def history(owner: Annotated[str, Depends(operator)], limit: Annotated[int, Query(ge=1, le=100)] = 20):
        return store.list(owner, limit)

    @app.get("/api/xhs/tasks/{task_id}", response_model=TaskRecord, tags=["tasks"])
    def status(task_id: str, owner: Annotated[str, Depends(operator)]):
        record = store.get(task_id, owner)
        if record is None:
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        return record

    @app.post("/api/xhs/tasks/{task_id}/cancel", response_model=TaskRecord, tags=["tasks"])
    def cancel(task_id: str, owner: Annotated[str, Depends(operator)]):
        record = store.request_cancel(task_id, owner)
        if record is None:
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        return record

    return app
