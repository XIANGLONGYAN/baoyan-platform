"""Product-facing API; does not expose the MCP endpoint or account credentials."""

import asyncio
from contextlib import nullcontext
import base64
from collections.abc import Callable
import hmac
import os
import secrets
import time
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.concurrency import run_in_threadpool

from baoyan.modules.xiaohongshu.connector.client import ConnectorError
from baoyan.modules.xiaohongshu.connector.model import ModelConfigurationError, ModelSettings
from .schemas import ConnectionStatus, LoginDemoQr, ResearchRequest, TaskRecord, WorkspaceCapabilities
from .sessions import owner_client, personal_sessions, session_request
from .settings import Settings
from .store import login_issue, MAX_ACTIVE_PER_OWNER, MAX_ACTIVE_TOTAL, IdempotencyConflict, TaskCapacityExceeded, TaskStore


def _qr_allowed(owner: str, request: Request) -> bool:
    if personal_sessions():
        return True
    local = {"127.0.0.1", "localhost", "::1"}
    endpoint = os.environ.get("XHS_RECOVERY_DEMO_MCP_URL")
    if not endpoint or endpoint != os.environ.get("XHS_MCP_URL"):
        return False
    try:
        target = urlsplit(endpoint)
        isolated = target.scheme == "http" and target.hostname in local and (
            target.port is not None and 1024 < target.port != 18060
        )
    except ValueError:
        return False
    return bool(isolated and request.url.hostname in local and request.client
        and request.client.host in local and owner == os.environ.get("XHS_RECOVERY_DEMO_OWNER_ID"))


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

    app.include_router(create_router(store, enqueue, operator, prefix="/api/xhs",
                                     max_active_per_owner=MAX_ACTIVE_PER_OWNER, max_active_total=MAX_ACTIVE_TOTAL,
                                     collection_enabled=settings.collection_enabled))
    return app


def create_router(
    store: TaskStore,
    enqueue: Callable[[str], object],
    operator: Callable,
    *,
    prefix: str,
    max_active_per_owner: int | None = None,
    max_active_total: int | None = None,
    commit_guard=None,
    on_personal_login: Callable[[str], object] | None = None,
    collection_enabled: bool = True,
) -> APIRouter:
    """Share business routes while each application supplies its own identity boundary."""
    router = APIRouter(prefix=prefix)
    qr_lock = asyncio.Lock()
    recent_qr: tuple[tuple[str, str | None], LoginDemoQr] | None = None

    def require_personal_session():
        if not collection_enabled or not personal_sessions() or commit_guard is None:
            raise HTTPException(503, detail={"code": "PERSONAL_SESSIONS_UNAVAILABLE",
                "message": "工作台尚未启用个人小红书连接。"})

    def verify_session(request, owner, *, logged_in=False):
        with commit_guard(request, owner):
            if logged_in and on_personal_login is not None:
                on_personal_login(owner)

    async def personal_qr(request, owner, replace_qr):
        try:
            async with session_request(owner, "qr", replace_qr=replace_qr) as payload:
                if payload.get("qr_unavailable") == "stale":
                    raise HTTPException(503, detail={"code": "LOGIN_QR_STALE",
                        "message": "小红书暂未返回新的有效二维码，请稍后点击重新获取。"})
                qr = LoginDemoQr.model_validate(payload)
        except ConnectorError:
            raise HTTPException(503, detail={"code": "LOGIN_QR_UNAVAILABLE",
                "message": "暂时无法取得小红书登录二维码。请稍后重试。"}) from None

        if commit_guard is not None:
            await run_in_threadpool(verify_session, request, owner)
        return qr

    async def probe_login(owner, *, corroborate_logout=False, local_root=None):
        lease = await run_in_threadpool(store.begin_probe, owner)
        if not lease:
            raise HTTPException(429, detail={"code": "LOGIN_PROBE_BUSY", "message": "已有登录检查正在进行，请稍后重试。"},
                                headers={"Retry-After": "8"})
        try:
            async with asyncio.timeout(12):
                if local_root:
                    from ..information_search.diandian import local_profile_status
                    return {'status': await local_profile_status(local_root, str(owner))}
                async with owner_client(owner, probe=True) as client:
                    login = await client.check_login()
                    if corroborate_logout and client.corroborate_logout and login["status"] == "not_logged_in":
                        login = {"status": "unknown"}
        except (ConnectorError, TimeoutError, OSError, ValueError):
            raise HTTPException(503, detail={"code": "LOGIN_CHECK_UNAVAILABLE",
                "message": "暂时无法检查采集账号的登录状态。"}) from None
        finally:
            await run_in_threadpool(store.end_probe, lease)
        return login

    @router.post("/connection/status", response_model=ConnectionStatus, tags=["service"])
    async def connection_status(request: Request, response: Response, owner: Annotated[str, Depends(operator)]):
        local_root = None
        if collection_enabled and commit_guard is not None and os.environ.get('BAOYAN_LOCAL_DIANDIAN_OWNER'):
            from ..information_search.diandian import local_profile_root
            local_root = local_profile_root(owner)
        if not local_root:
            require_personal_session()
        response.headers["Cache-Control"] = "no-store"
        if local_root and request.headers.get('X-Workspace-Local-Refresh') != '1':
            # Opening a panel or polling must never start a browser.
            login = {'status': 'unknown'}
        else:
            login = await probe_login(owner, corroborate_logout=True, local_root=local_root)
        await run_in_threadpool(verify_session, request, owner, logged_in=login['status'] == 'logged_in')
        return ConnectionStatus(status=login["status"])

    @router.post("/connection/qr", response_model=LoginDemoQr, tags=["service"])
    async def connection_qr(request: Request, response: Response, owner: Annotated[str, Depends(operator)],
                            replace_qr: str | None = Query(None, max_length=64)):
        require_personal_session()
        response.headers["Cache-Control"] = "no-store"
        return await personal_qr(request, owner, replace_qr)

    @router.get("/capabilities", response_model=WorkspaceCapabilities, tags=["service"])
    def capabilities(_owner: Annotated[str, Depends(operator)]):
        # Configuration presence is not a provider, MCP or worker health check.
        available = []
        for choice in ("deepseek-flash", "gpt-6.2-sol", "configured"):
            try:
                settings = ModelSettings.for_choice(choice)
            except ModelConfigurationError:
                continue
            if choice == "configured" and settings.model == "deepseek-flash" and "deepseek-flash" in available:
                continue
            available.append(choice)
        default = next((choice for choice in ("deepseek-flash", "configured") if choice in available), None)
        return WorkspaceCapabilities(model_configured=bool(available), model_options=available,
                                     default_model=default, collection_enabled=collection_enabled)

    @router.post("/tasks", response_model=TaskRecord, status_code=202, tags=["tasks"])
    def submit(
        request: ResearchRequest,
        response: Response,
        owner: Annotated[str, Depends(operator)],
        idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None,
    ):
        if not collection_enabled:
            raise HTTPException(503, detail={"code": "COLLECTION_DISABLED",
                "message": "小红书采集服务尚未启用，请等待管理员接通服务。"})
        if request.needs_model:
            try:
                ModelSettings.for_choice(request.model_choice)
            except ModelConfigurationError:
                raise HTTPException(503, detail={"code": "MODEL_NOT_CONFIGURED",
                    "message": "智能整理暂未启用，请联系管理员配置整理引擎。"}) from None
        try:
            record, created = store.create(request, owner, idempotency_key,
                max_active_per_owner=max_active_per_owner, max_active_total=max_active_total)
        except IdempotencyConflict:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT",
                "message": "同一个Idempotency-Key已用于不同请求。"}) from None
        except TaskCapacityExceeded:
            raise HTTPException(429, detail={"code": "TASK_LIMIT_REACHED",
                "message": "等待中的任务较多，请等已有任务完成后重试。"},
                headers={"Retry-After": "30"}) from None
        if created:
            try:
                enqueue(record.id)
            except Exception:
                from .schemas import Issue
                store.finish(record.id, "failed", record.result,
                             Issue(code="QUEUE_UNAVAILABLE", message="任务未能加入执行队列，请检查服务。"))
                raise HTTPException(503, detail={"code": "QUEUE_UNAVAILABLE", "task_id": record.id,
                    "message": "任务未能加入执行队列，请检查服务。"}) from None
        response.headers["Location"] = f"{prefix}/tasks/{record.id}"
        response.headers["Idempotency-Replayed"] = str(not created).lower()
        return record

    @router.get("/tasks", response_model=list[TaskRecord], tags=["tasks"])
    def history(owner: Annotated[str, Depends(operator)], limit: Annotated[int, Query(ge=1, le=100)] = 20):
        return store.list(owner, limit)

    @router.get("/tasks/{task_id}", response_model=TaskRecord, tags=["tasks"])
    def status(task_id: str, request: Request, owner: Annotated[str, Depends(operator)]):
        record, eligible, used = store.login_retry_state(task_id, owner)
        if record is None:
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        can_retry = collection_enabled and eligible
        return record.model_copy(update={
            "login_retry_available": can_retry,
            "login_retry_exhausted": bool(used and login_issue(record)),
            "login_demo_qr_available": bool(can_retry and login_issue(record) == "LOGIN_REQUIRED"
                and _qr_allowed(owner, request)),
        })

    @router.post("/tasks/{task_id}/demo-login-qr", response_model=LoginDemoQr, tags=["tasks"])
    async def demo_login_qr(task_id: str, request: Request, response: Response,
                            owner: Annotated[str, Depends(operator)], replace_qr: str | None = Query(None, max_length=64)):
        nonlocal recent_qr
        response.headers["Cache-Control"] = "no-store"
        if not collection_enabled or not _qr_allowed(owner, request):
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        record, eligible, _ = await run_in_threadpool(store.login_retry_state, task_id, owner)
        if not eligible or login_issue(record) != "LOGIN_REQUIRED":
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        if personal_sessions():
            return await personal_qr(request, owner, replace_qr)
        async with qr_lock:
            record, eligible, _ = await run_in_threadpool(store.login_retry_state, task_id, owner)
            if not eligible or login_issue(record) != "LOGIN_REQUIRED":
                raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
            key = (owner, os.environ.get("XHS_RECOVERY_DEMO_MCP_URL"))
            if (recent_qr and recent_qr[0] == key and recent_qr[1].expires_at > time.time()
                    and recent_qr[1].qr_id != replace_qr):
                return recent_qr[1]
            recent_qr = None
            try:
                async with asyncio.timeout(25):
                    async with owner_client(owner) as client:
                        image = await client.login_qr_image()
            except (ConnectorError, TimeoutError, OSError, ValueError):
                raise HTTPException(503, detail={"code": "LOGIN_QR_UNAVAILABLE",
                    "message": "暂时无法取得小红书登录二维码。请稍后重试。"}) from None
            if image is None:
                return LoginDemoQr()
            qr = LoginDemoQr(qr_id=secrets.token_hex(16), image=base64.b64encode(image).decode("ascii"), expires_at=int(time.time()) + 230)
            recent_qr = (key, qr)
            return qr

    @router.post("/tasks/{task_id}/retry-login", response_model=TaskRecord, status_code=202, tags=["tasks"])
    async def retry_login(task_id: str, request: Request, owner: Annotated[str, Depends(operator)]):
        nonlocal recent_qr
        record, eligible, used = await run_in_threadpool(store.login_retry_state, task_id, owner)
        if record is None:
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        if used:
            return record
        if not collection_enabled or not eligible:
            raise HTTPException(409, detail={"code": "LOGIN_RETRY_NOT_AVAILABLE",
                "message": "此任务当前无法在登录恢复后重试。"})
        login = await probe_login(owner)
        if login["status"] != "logged_in":
            current, _, used = await run_in_threadpool(store.login_retry_state, task_id, owner)
            if used:
                return current
            if login["status"] != "not_logged_in":
                raise HTTPException(503, detail={"code": "LOGIN_CHECK_UNAVAILABLE",
                    "message": "暂时无法确认登录状态，请稍后再检查。"})
            raise HTTPException(409, detail={"code": "LOGIN_NOT_READY",
                "message": "采集账号尚未恢复登录。请稍后再确认。"})
        def commit():
            nonlocal recent_qr
            with commit_guard(request, owner) if commit_guard else nullcontext():
                try:
                    updated, started = store.retry_after_login(
                        task_id, owner,
                        max_active_per_owner=max_active_per_owner, max_active_total=max_active_total,
                    )
                except TaskCapacityExceeded:
                    raise HTTPException(429, detail={"code": "TASK_LIMIT_REACHED",
                        "message": "等待中的任务较多，请等已有任务完成后重试。"}, headers={"Retry-After": "30"}) from None
                if updated is None:
                    raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
                if started:
                    try:
                        enqueue(updated.id)
                        recent_qr = None
                    except Exception:
                        store.rollback_login_retry(updated.id)
                        raise HTTPException(503, detail={"code": "QUEUE_UNAVAILABLE",
                            "message": "任务未能加入执行队列，请稍后重试。"}) from None
                return store.get(task_id, owner)

        return await run_in_threadpool(commit)

    @router.post("/tasks/{task_id}/cancel", response_model=TaskRecord, tags=["tasks"])
    def cancel(task_id: str, owner: Annotated[str, Depends(operator)]):
        record = store.request_cancel(task_id, owner)
        if record is None:
            raise HTTPException(404, detail={"code": "TASK_NOT_FOUND"})
        return record

    return router
