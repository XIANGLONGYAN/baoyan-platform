"""Local browser entrypoint; browser requests never receive operator credentials.

This bridge is for a single operator on the same computer. It is not user login
or a multi-user deployment boundary. Existing bearer-authenticated API routes
remain available to scripts, and the worker remains a separate process.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import ipaddress
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx2
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.paths import PROJECT_ROOT
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore

MAX_BODY_BYTES = 65_536
DEFAULT_DEV_ORIGIN = "http://127.0.0.1:5173"
TASK_PATH = re.compile(r"tasks/[A-Za-z0-9_-]{1,128}(?:/cancel)?\Z")
SAFE_HEADERS = {"content-type", "idempotency-key", "x-workspace-client"}


def _loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _origin(value: str) -> tuple[str, str, int] | None:
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if (
            parsed.scheme not in {"http", "https"} or not host
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment
            or not _loopback(host)
        ):
            return None
        return parsed.scheme, host.lower(), parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}},
                        headers={"Cache-Control": "no-store"})


def create_web_app(
    settings: Settings | None = None,
    *,
    store: TaskStore | None = None,
    enqueue: Callable[[str], object] | None = None,
    frontend_dir: Path | None = None,
    dev_origin: str | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    allowed_dev = _origin(dev_origin) if dev_origin else None
    if dev_origin and allowed_dev is None:
        raise ValueError("开发页面地址必须是完整的本机 HTTP 或 HTTPS origin，不包含路径。")
    app = create_app(settings, store=store, enqueue=enqueue)
    frontend = (frontend_dir or PROJECT_ROOT / "frontend/dist").resolve()

    @app.api_route("/web-api/xhs/{path:path}", methods=["GET", "POST", "OPTIONS"], include_in_schema=False)
    async def bridge(request: Request, path: str):
        # Check the socket peer and Host independently; forwarded headers are not trusted.
        peer = request.client.host if request.client else ""
        host_headers = request.headers.getlist("host")
        current_origin = _origin(f"{request.scope.get('scheme', '')}://{host_headers[0]}") if len(host_headers) == 1 else None
        if not _loopback(peer) or current_origin is None:
            return _error(403, "LOCAL_BROWSER_ONLY", "此工作台仅供本机访问。")
        origins = request.headers.getlist("origin")
        origin = _origin(origins[0]) if len(origins) == 1 else None
        if (origins and (origin is None or origin not in (current_origin, allowed_dev))) or len(origins) > 1:
            return _error(403, "ORIGIN_REJECTED", "页面来源不受支持，请从本机工作台打开。")
        if request.headers.get("sec-fetch-site") not in {None, "same-origin", "same-site", "none"}:
            return _error(403, "ORIGIN_REJECTED", "页面来源不受支持，请从本机工作台打开。")

        expected = {"GET", "POST"} if path == "tasks" else {"GET"} if path == "capabilities" else None
        if expected is None and TASK_PATH.fullmatch(path):
            expected = {"POST"} if path.endswith("/cancel") else {"GET"}
        if expected is None:
            return _error(404, "NOT_FOUND", "接口不存在。")
        cors = {}
        if origins:
            cors = {"Access-Control-Allow-Origin": origins[0], "Vary": "Origin"}
        if request.method == "OPTIONS":
            requested_headers = {part.strip().lower() for part in request.headers.get("access-control-request-headers", "").split(",") if part.strip()}
            if (origin is None or request.headers.get("access-control-request-method") not in expected
                or "x-workspace-client" not in requested_headers or not requested_headers <= SAFE_HEADERS):
                return _error(403, "PREFLIGHT_REJECTED", "页面请求不受支持。")
            return Response(status_code=204, headers={**cors,
                "Access-Control-Allow-Methods": ", ".join(sorted(expected)),
                "Access-Control-Allow-Headers": ", ".join(sorted(SAFE_HEADERS)),
                "Cache-Control": "no-store"})
        if request.headers.getlist("x-workspace-client") != ["web"]:
            return _error(403, "BROWSER_HEADER_REQUIRED", "请使用工作台页面访问。")
        if request.method not in expected:
            return _error(405, "METHOD_NOT_ALLOWED", "此接口不支持该操作。")
        if request.method == "POST" and origin is None:
            return _error(403, "ORIGIN_REQUIRED", "页面操作需要有效的来源。")

        lengths = request.headers.getlist("content-length")
        if lengths:
            try:
                size = int(lengths[0])
            except ValueError:
                size = -1
            if len(lengths) != 1 or size < 0:
                return _error(400, "INVALID_BODY", "请求格式无效。")
            if size > MAX_BODY_BYTES:
                return _error(413, "BODY_TOO_LARGE", "请求内容过长。")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return _error(413, "BODY_TOO_LARGE", "请求内容过长。")
            body.extend(chunk)
        if body and request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return _error(415, "JSON_REQUIRED", "请使用 JSON 请求格式。")
        query = list(request.query_params.multi_items())
        if query and not (path == "tasks" and request.method == "GET" and all(key == "limit" for key, _ in query)):
            return _error(422, "INVALID_QUERY", "查询参数不受支持。")
        headers = {"Authorization": f"Bearer {settings.api_key}"}
        if body:
            headers["Content-Type"] = "application/json"
        if "idempotency-key" in request.headers:
            headers["Idempotency-Key"] = request.headers["idempotency-key"]
        try:
            # In-process dispatch preserves the existing API's validation and ownership checks.
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://127.0.0.1", trust_env=False,
            ) as client:
                response = await client.request(request.method, f"/api/xhs/{path}",
                                                params=query, headers=headers, content=bytes(body))
        except Exception:
            return _error(503, "SERVICE_UNAVAILABLE", "服务暂时不可用，请稍后重试。")
        if response.status_code == 500:
            return _error(500, "INTERNAL_ERROR", "服务处理失败，请检查本机服务。")
        result_headers = {**cors, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        for name in ("content-type", "idempotency-replayed"):
            if name in response.headers:
                result_headers[name] = response.headers[name]
        location = response.headers.get("location", "")
        if location.startswith("/api/xhs/tasks/"):
            result_headers["Location"] = location.replace("/api/xhs/", "/web-api/xhs/", 1)
        return Response(content=response.content, status_code=response.status_code, headers=result_headers)

    def spa():
        index = (frontend / "index.html").resolve()
        if not index.is_relative_to(frontend) or not index.is_file():
            return _error(503, "FRONTEND_NOT_BUILT", "网页尚未构建，请在 frontend 目录运行 npm run build。")
        return FileResponse(index, headers={"Cache-Control": "no-cache", "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"})

    @app.get("/", include_in_schema=False)
    @app.get("/research", include_in_schema=False)
    def index():
        return spa()

    @app.get("/research/{task_id}", include_in_schema=False)
    def task_page(task_id: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id):
            return _error(404, "NOT_FOUND", "页面不存在。")
        return spa()

    @app.get("/assets/{asset_path:path}", include_in_schema=False)
    def asset(asset_path: str):
        assets = (frontend / "assets").resolve()
        target = (assets / asset_path).resolve()
        if not assets.is_relative_to(frontend) or not target.is_relative_to(assets) or not target.is_file():
            return _error(404, "NOT_FOUND", "文件不存在。")
        return FileResponse(target, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        target = (frontend / "favicon.svg").resolve()
        if not target.is_relative_to(frontend) or not target.is_file():
            return _error(404, "NOT_FOUND", "文件不存在。")
        return FileResponse(target, media_type="image/svg+xml", headers={"X-Content-Type-Options": "nosniff"})

    return app


def main():
    parser = argparse.ArgumentParser(description="保研工作台本机网页服务；后台任务需另启 worker")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="启动工作台和现有任务 API")
    serve.add_argument("--host", choices=["127.0.0.1", "localhost", "::1"], default="127.0.0.1")
    serve.add_argument("--port", type=int, default=18080)
    serve.add_argument("--frontend-dir", type=Path)
    serve.add_argument("--dev-origin", default=DEFAULT_DEV_ORIGIN)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port 需在 1 至 65535 之间")
    try:
        app = create_web_app(frontend_dir=args.frontend_dir, dev_origin=args.dev_origin)
    except ValueError:
        parser.error("本机服务配置无效，请检查配置和开发页面地址。")
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
