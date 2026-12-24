"""Authenticated browser application; internal service-token API is a separate entrypoint."""

from __future__ import annotations

import argparse
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
import hashlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.routing import compile_path
from fastapi.responses import FileResponse, JSONResponse, Response

from baoyan.accounts import Accounts, AccountSettings
from baoyan.modules.xiaohongshu.api import create_router
from baoyan.paths import PROJECT_ROOT
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import MAX_ACTIVE_PER_OWNER, MAX_ACTIVE_TOTAL, TaskStore
from baoyan.modules.xiaohongshu.library.store import LibraryStore
from baoyan.modules.xiaohongshu.library.api import create_router as create_library_router
from baoyan.modules.message_sources.api import create_router as create_message_router
from baoyan.modules.information_search.api import create_router as create_information_search_router
from baoyan.modules.message_sources.inbox import prepare as prepare_messages
from baoyan.modules.daily_checkin.api import create_router as create_checkin_router
from baoyan.modules.daily_checkin.store import CheckinStore
from baoyan.modules.profile_intake.api import create_router as create_profile_router
from baoyan.modules.profile_intake.store import ProfileStore
from baoyan.modules.mentor_matching.api import create_router as create_mentor_router
from baoyan.modules.mentor_matching.library.api import create_router as create_mentor_library_router
from baoyan.modules.mentor_matching.library.repository import Library as MentorLibrary
from baoyan.modules.mentor_matching.library.recommendations import Recommendations as MentorRecommendations
from baoyan.modules.materials.api import create_router as create_materials_router
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.revision.store import RevisionStore
from baoyan.modules.materials.revision.api import create_router as create_revision_router
from baoyan.modules.reading.store import ReadingStore
from baoyan.modules.reading.api import create_router as create_reading_router
from baoyan.modules.applications.subscription import create_router as create_subscription_router
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.official_notices.api import create_router as create_notice_router
from baoyan.modules.applications.api import create_router as create_applications_router
from baoyan.modules.interview.store import InterviewStore
from baoyan.modules.interview.api import create_router as create_interview_router
from baoyan.modules.mentor_matching.discovery import DiscoveryStore
from baoyan.modules.mentor_matching.intents.store import IntentStore
from baoyan.modules.mentor_matching.intents.api import create_router as create_intent_router
from baoyan.modules.mentor_matching.discovery_api import create_router as create_discovery_router
from baoyan.modules.mentor_matching.outreach.store import OutreachStore
from baoyan.modules.mentor_matching.outreach.api import create_router as create_outreach_router
from baoyan.modules.materials.documents import MAX_UPLOAD
from baoyan.modules.materials.file_library import MAX_IMAGE_INPUT

MAX_BODY_BYTES = 65_536
# JSON may encode one non-BMP character as a 12-byte surrogate pair.
# Leave room for 40k characters plus the link, excerpt, title and JSON structure.
# Up to 2000 UUID strings, their JSON separators and one destination UUID.
LIBRARY_MOVE_BODY_BYTES = 96 * 1024
LIBRARY_TEXT_BODY_BYTES = 576 * 1024
LIBRARY_ITEM_BODY_PATH = compile_path("/web-api/information-library/items/{identifier:uuid}/body")[0]
PROFILE_BODY_BYTES = 650_000
PROFILE_PATHS = {"/web-api/profile-intake/confirm", "/web-api/profile-intake/draft", "/web-api/profile-intake/validate"}
DEFAULT_DEV_ORIGIN = "http://127.0.0.1:5173"
SAFE_HEADERS = {"content-type", "idempotency-key", "x-workspace-client", "x-workspace-user"}
PREFLIGHT_METHODS = ("GET", "POST", "PATCH")
# Cross-origin PUT is allowed only on these routes (the structured resume save).
PREFLIGHT_PUT_PATHS = (compile_path("/web-api/materials/resume/{identifier:uuid}")[0],
    compile_path("/web-api/profile-intake/basic")[0], compile_path("/web-api/profile-intake/records/{identifier:uuid}")[0])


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
        if (parsed.scheme not in {"http", "https"} or not host
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment):
            return None
        return parsed.scheme, host.lower(), parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}},
                        headers={"Cache-Control": "no-store", **(headers or {})})


def declared_query(request):
    """Query names come from actual OpenAPI, including lazily included routers."""
    query = list(request.query_params.multi_items())
    if not query: return True
    contracts = getattr(request.app.state, 'declared_queries', None)
    if contracts is None:
        contracts = []
        for path, operations in request.app.openapi().get('paths', {}).items():
            regex = compile_path(path)[0]
            for method, operation in operations.items():
                if not isinstance(operation, dict): continue
                parameters = {p['name']: p.get('schema', {}) for p in operation.get('parameters', []) if p.get('in') == 'query'}
                contracts.append((regex, method.upper(), parameters))
        request.app.state.declared_queries = contracts
    for regex, method, parameters in contracts:
        if method != request.method or not regex.fullmatch(request.scope['path']): continue
        names = [name for name, _ in query]
        return all(name in parameters and (names.count(name) == 1 or parameters[name].get('type') == 'array') for name in names)
    return False


def _rate_limit_peer(request: Request, peer: str) -> str:
    """Visitor address for rate limits only; never use it for identity or access.

    The local reverse proxy appends the address it accepted, so only the last entry
    counts, and only when the socket peer is that proxy. Anything else in the header
    can be written by the visitor.
    """
    if _loopback(peer):
        forwarded = request.headers.getlist("x-forwarded-for")
        try:
            peer = str(ipaddress.ip_address(forwarded[-1].rsplit(",", 1)[-1].strip()))
        except (IndexError, ValueError):
            return peer
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One household or host usually controls a whole /64.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return peer


class AuthRateLimiter:
    """Bounded per-process abuse protection for the single-process pilot server.

    Each visitor address has its own budget, sized for a campus network that shares
    one address; normalized email limits still apply separately.
    """
    PEER_LIMIT = 300

    def __init__(self):
        self.events: dict[str, deque] = defaultdict(deque)

    def allow(self, peer: str, path: str, body: bytes, content_type: str) -> bool:
        now, window = time.monotonic(), 300
        for key in list(self.events):
            if not self.events[key] or self.events[key][-1] <= now - window:
                del self.events[key]
        keys = [(f"peer:{peer}", self.PEER_LIMIT)]
        if path.rsplit("/", 1)[-1] in {"login", "register", "forgot-password", "request-verify-token"}:
            try:
                if content_type == "application/x-www-form-urlencoded":
                    values = parse_qs(body.decode("utf-8"))
                    email = values.get("username", [""])[-1]
                else:
                    value = json.loads(body)
                    email = value.get("email", "") if isinstance(value, dict) else ""
                if isinstance(email, str) and email:
                    digest = hashlib.sha256(email.strip().casefold().encode()).hexdigest()
                    keys.append((f"account:{path}:{digest}", 10))
            except (UnicodeError, ValueError):
                pass
        if len(self.events) > 5000:
            return False
        for key, limit in keys:
            queue = self.events[key]
            while queue and queue[0] <= now - window:
                queue.popleft()
            if len(queue) >= limit:
                return False
        for key, _ in keys:
            self.events[key].append(now)
        return True


class BrowserBoundary:
    """Validate browser origins, bound request bodies, and never cache private responses."""
    def __init__(self, app, *, public_origin: str, dev_origin: str | None, development: bool):
        self.app = app
        self.public = _origin(public_origin)
        self.dev = _origin(dev_origin) if dev_origin else None
        self.development = development
        self.limiter = AuthRateLimiter()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope, receive=receive)
        peer = request.client.host if request.client else ""
        host_headers = request.headers.getlist("host")
        # TLS may terminate at a reverse proxy. Match authority to configured URL,
        # not request/forwarded headers; only the configured HTTPS origin can write.
        current = _origin(f"{self.public[0]}://{host_headers[0]}") if len(host_headers) == 1 else None
        if current != self.public or (self.development and not _loopback(peer)):
            return await _error(403, "HOST_REJECTED", "请从配置的工作台地址打开。")(scope, receive, send)
        api = scope["path"].startswith("/web-api/")
        origins = request.headers.getlist("origin")
        origin = _origin(origins[0]) if len(origins) == 1 else None
        cors = {}
        body = b""
        if api:
            # Every route that carries a whole student profile takes what the questionnaire may save, so a
            # 个人资料 section save after a long questionnaire is not refused.
            body_limit = PROFILE_BODY_BYTES if scope["path"].startswith((
                "/web-api/profile-intake/original/", "/web-api/profile-intake/assist/", "/web-api/profile-intake/records/", "/web-api/mentor-matching/"
            )) or scope["path"] in PROFILE_PATHS else MAX_BODY_BYTES
            # Bounded personal fields can exceed 64KiB (including JSON Unicode escapes).
            # 2MiB covers their combined schema maxima; other endpoints keep existing limits.
            if request.method in {'POST', 'PATCH'} and (scope['path'] in {'/web-api/mentor-intents', '/web-api/mentor-intents/reorder'} or re.fullmatch(r'/web-api/mentor-intents/[0-9a-fA-F-]{36}', scope['path'])):
                body_limit = 2 * 1024 * 1024
            if scope['path'] == '/web-api/materials/files' and request.method == 'POST':
                body_limit = MAX_IMAGE_INPUT + 65536
            elif scope['path'] == '/web-api/materials/forms/upload' and request.method == 'POST':
                body_limit = 5 * 1024 * 1024 + 65536
            elif scope['path'].startswith('/web-api/materials/forms/'):
                body_limit = 256 * 1024
            elif scope['path'].startswith(('/web-api/materials/documents', '/web-api/materials/resume', '/web-api/applications/projects')):
                body_limit = 256 * 1024
            elif scope['path'] == '/web-api/information-messages/imports/text' and request.method == 'POST':
                # PR40 accepts 50k Unicode characters; allow their UTF-8 bytes
                # here without widening any existing business endpoint.
                body_limit = 256 * 1024
            elif ((request.method == "POST" and scope["path"] == "/web-api/information-library/links")
                  or (request.method == "PATCH" and LIBRARY_ITEM_BODY_PATH.fullmatch(scope["path"]))):
                body_limit = LIBRARY_TEXT_BODY_BYTES
            elif request.method == "POST" and scope["path"] == "/web-api/information-library/move":
                body_limit = LIBRARY_MOVE_BODY_BYTES
            if (origins and (origin is None or origin not in (self.public, self.dev))) or len(origins) > 1:
                return await _error(403, "ORIGIN_REJECTED", "页面来源不受支持。")(scope, receive, send)
            if request.headers.get("sec-fetch-site") not in {None, "same-origin", "same-site", "none"}:
                return await _error(403, "ORIGIN_REJECTED", "页面来源不受支持。")(scope, receive, send)
            if origin:
                cors = {"Access-Control-Allow-Origin": origins[0], "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
            if request.method == "OPTIONS":
                requested_headers = {v.strip().lower() for v in request.headers.get("access-control-request-headers", "").split(",") if v.strip()}
                methods = PREFLIGHT_METHODS + (("PUT",) if any(path.fullmatch(scope["path"]) for path in PREFLIGHT_PUT_PATHS) else ())
                allowed_headers = SAFE_HEADERS
                if (self.development and origin and origin == self.dev and scope["path"] == "/web-api/xhs/connection/status"
                        and request.headers.get("access-control-request-method") == "POST"):
                    allowed_headers = SAFE_HEADERS | {"x-workspace-local-refresh"}
                if (not origin or request.headers.get("access-control-request-method") not in methods
                    or "x-workspace-client" not in requested_headers or not requested_headers <= allowed_headers):
                    return await _error(403, "PREFLIGHT_REJECTED", "页面请求不受支持。")(scope, receive, send)
                return await Response(status_code=204, headers={**cors, "Cache-Control": "no-store",
                    "Access-Control-Allow-Methods": ", ".join(methods),
                    "Access-Control-Allow-Headers": ", ".join(sorted(allowed_headers))})(scope, receive, send)
            if request.headers.getlist("x-workspace-client") != ["web"]:
                return await _error(403, "BROWSER_HEADER_REQUIRED", "请使用工作台页面访问。")(scope, receive, send)
            if request.method not in {"GET", "HEAD"} and origin is None:
                return await _error(403, "ORIGIN_REQUIRED", "页面操作需要有效的来源。")(scope, receive, send)
            lengths = request.headers.getlist("content-length")
            if lengths:
                try:
                    size = int(lengths[0])
                except ValueError:
                    size = -1
                if len(lengths) != 1 or size < 0:
                    return await _error(400, "INVALID_BODY", "请求格式无效。")(scope, receive, send)
                if size > body_limit:
                    return await _error(413, "BODY_TOO_LARGE", "请求内容过长。")(scope, receive, send)
            chunks = bytearray()
            async for chunk in request.stream():
                if len(chunks) + len(chunk) > body_limit:
                    return await _error(413, "BODY_TOO_LARGE", "请求内容过长。")(scope, receive, send)
                chunks.extend(chunk)
            body = bytes(chunks)
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            allowed_types = {"application/x-www-form-urlencoded"} if scope["path"] == "/web-api/auth/login" else {"application/json"}
            # Bounded personal fields can exceed 64KiB (including JSON Unicode escapes).
            # 2MiB covers their combined schema maxima; other endpoints keep existing limits.
            if request.method in {'POST', 'PATCH'} and (scope['path'] in {'/web-api/mentor-intents', '/web-api/mentor-intents/reorder'} or re.fullmatch(r'/web-api/mentor-intents/[0-9a-fA-F-]{36}', scope['path'])):
                body_limit = 2 * 1024 * 1024
            if scope['path'] in ('/web-api/materials/files', '/web-api/materials/forms/upload') and request.method == 'POST':
                allowed_types = {'multipart/form-data'}
            if body and content_type not in allowed_types:
                return await _error(415, "INVALID_CONTENT_TYPE", "请求格式不受支持。")(scope, receive, send)
            if scope["path"] == "/web-api/auth/login":
                try:
                    fields = parse_qs(body.decode("utf-8"), keep_blank_values=True)
                    if any(len(values) != 1 for values in fields.values()):
                        raise ValueError("duplicate form fields")
                except (ValueError, UnicodeError):
                    return await _error(400, "INVALID_BODY", "登录表单格式无效。")(scope, receive, send)
            if not declared_query(request):
                return await _error(422, "INVALID_QUERY", "查询参数不受支持。")(scope, receive, send)
            if scope["path"].startswith("/web-api/auth/") and request.method == "POST":
                if not self.limiter.allow(_rate_limit_peer(request, peer), scope["path"], body, content_type):
                    return await _error(429, "RATE_LIMITED", "操作较频繁，请稍后再试。", {"Retry-After": "300"})(scope, receive, send)
        consumed, started = False, False

        async def replay_body():
            nonlocal consumed
            if api and not consumed:
                consumed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def guarded_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = list(message.get("headers", []))
                extra = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin", **cors}
                if api:
                    extra["Cache-Control"] = "no-store"
                if not self.development:
                    extra["Strict-Transport-Security"] = "max-age=31536000"
                replaced = {k.lower().encode() for k in extra}
                headers = [(k, v) for k, v in headers if k.lower() not in replaced]
                headers.extend((k.lower().encode(), v.encode()) for k, v in extra.items())
                message = {**message, "headers": headers}
            await send(message)
        try:
            await self.app(scope, replay_body, guarded_send)
        except Exception:
            if started:
                raise
            await _error(500, "INTERNAL_ERROR", "服务处理失败，请稍后重试。")(scope, receive, guarded_send)


def create_web_app(
    settings: Settings | None = None,
    *,
    account_settings: AccountSettings | None = None,
    store: TaskStore | None = None,
    enqueue: Callable[[str], object] | None = None,
    discovery_enqueue: Callable[[str], object] | None = None,
    interview_enqueue: Callable[[str], object] | None = None,
    notice_enqueue: Callable[[str], object] | None = None,
    reading_enqueue: Callable[[str], object] | None = None,
    outreach_enqueue: Callable[[str], object] | None = None,
    network_enqueue: Callable[[str], object] | None = None,
    revision_enqueue: Callable[[str], object] | None = None,
    mentor_library_enqueue: Callable[[str], object] | None = None,
    frontend_dir: Path | None = None,
    dev_origin: str | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    account_settings = account_settings or AccountSettings.from_env()
    development = account_settings.environment == "development"
    if (not development and os.environ.get("MODEL_PROVIDER", "").strip().lower() == "codex"
            and account_settings.registration_mode != "closed"):
        raise ValueError("Codex整理引擎仅用于关闭注册的可信团队内测。")
    allowed_dev = _origin(dev_origin) if dev_origin else None
    if dev_origin and (not development or allowed_dev is None or not _loopback(allowed_dev[1])):
        raise ValueError("开发页面地址必须是完整的本机 HTTP 或 HTTPS origin，仅开发模式可用。")
    if _origin(account_settings.public_origin) is None:
        raise ValueError("工作台地址配置无效。")
    store = store or TaskStore(settings.database)
    if enqueue is None:
        from baoyan.modules.xiaohongshu.queue import build_queue
        _, enqueue = build_queue(settings)
    if discovery_enqueue is None:
        def discovery_enqueue(identifier):
            from baoyan.modules.xiaohongshu.queue import build_queue
            queue, _ = build_queue(settings)
            queue.discovery_enqueue(identifier)
    if interview_enqueue is None:
        def interview_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.interview_enqueue(identifier)
    if notice_enqueue is None:
        def notice_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.notice_enqueue(identifier)
    if reading_enqueue is None:
        def reading_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.reading_enqueue(identifier)
    if outreach_enqueue is None:
        def outreach_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.outreach_enqueue(identifier)
    if network_enqueue is None:
        def network_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.collaboration_enqueue(identifier)
    if revision_enqueue is None:
        def revision_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.revision_enqueue(identifier)
    if mentor_library_enqueue is None:
        def mentor_library_enqueue(identifier):
            from baoyan.jobs import build_queue
            queue, _ = build_queue(settings)
            queue.mentor_library_enqueue(identifier)
    mentor_recommendations = MentorRecommendations(settings.data_dir / 'mentor-recommendations.sqlite3')
    revisions = RevisionStore(settings.data_dir / 'material-revisions.sqlite3')
    outreach = OutreachStore(settings.data_dir / 'mentor-outreach.sqlite3')
    intents = IntentStore(settings.data_dir / 'mentor-intents.sqlite3')
    reading = ReadingStore(settings.data_dir / 'reading')
    notices = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
    applications = ApplicationStore(settings.data_dir / 'applications.sqlite3')
    interviews = InterviewStore(settings.data_dir / 'interview.sqlite3')
    discoveries = DiscoveryStore(settings.data_dir / 'mentor-discovery.sqlite3')
    library = LibraryStore(settings.data_dir / 'information-library.sqlite3')
    message_path = Path(os.environ.get('BAOYAN_MESSAGE_DB') or settings.data_dir / 'message-sources.sqlite3')
    accounts = Accounts(account_settings)
    profiles = ProfileStore(settings.data_dir / "profile-intake.sqlite3")
    materials = MaterialStore(settings.data_dir / 'materials')

    @asynccontextmanager
    async def lifespan(app):
        await accounts.init()
        try:
            mentor_recommendations.init()
            profiles.init()
            materials.init()
            discoveries.init()
            interviews.init()
            applications.init()
            notices.init()
            reading.init()
            outreach.init()
            intents.init()
            revisions.init()
            library.init()
            prepare_messages(message_path)
            # Keyword subscriptions and their triggers exist before the first
            # request or scheduler tick on a fresh or legacy database.
            from baoyan.modules.message_sources.scheduled import connect as connect_keywords
            with connect_keywords(message_path):
                pass
            yield
        finally:
            await accounts.close()

    app = FastAPI(title="保研工作台 API", version="0.2.0", lifespan=lifespan)
    app.state.store = store
    app.state.accounts = accounts
    profiles.file_lookup = materials.file
    app.state.profiles = profiles
    app.state.materials = materials
    app.state.discoveries = discoveries
    app.state.interviews = interviews
    app.state.applications = applications
    app.state.notices = notices
    app.state.reading = reading
    app.state.outreach = outreach
    app.state.intents = intents
    app.state.revisions = revisions
    app.state.information_library = library
    app.state.message_path = message_path
    app.add_middleware(BrowserBoundary, public_origin=account_settings.public_origin,
                       dev_origin=dev_origin, development=development)
    app.include_router(accounts.router)

    async def owner(user=Depends(accounts.current_user)) -> str:
        return str(user.id)

    from baoyan.modules.information_search.xhs_queue import read_queued_xhs_link, search_queued_xhs

    async def queued_xhs_link(identity, url, *, disconnected):
        return await read_queued_xhs_link(store, enqueue, identity, url, disconnected=disconnected)

    app.include_router(create_library_router(
        library, store, notices, owner, materials, message_path,
        xhs_link_reader=queued_xhs_link if settings.collection_enabled else None,
    ))
    follow_path = settings.data_dir / 'information-follows.sqlite3'
    app.include_router(create_message_router(message_path, owner, follow_path=follow_path))
    from baoyan.modules.message_sources.scheduled import create_router as scheduled_router, resume_after_login
    app.include_router(scheduled_router(notices, message_path, owner,
                                        collection_enabled=settings.collection_enabled))
    from baoyan.modules.message_sources.latest import create_router as latest_router
    app.include_router(latest_router(notices, follow_path, message_path, owner))

    async def queued_xhs(identity, query):
        return await search_queued_xhs(store, enqueue, identity, query)

    async def recoverable_xhs(identity, query):
        return await search_queued_xhs(store, enqueue, identity, query, retain_login_recovery=True)

    app.include_router(create_information_search_router(
        message_path, discoveries, owner, xhs_search=queued_xhs, recoverable_xhs_search=recoverable_xhs,
        collection_enabled=settings.collection_enabled,
        follow_path=follow_path, source_stores=(store, notices, library),
    ))
    app.include_router(create_checkin_router(CheckinStore(settings.data_dir / 'daily-checkin.sqlite3'), owner))
    app.include_router(create_profile_router(profiles, owner))
    app.include_router(create_materials_router(materials, profiles, owner, applications))
    app.include_router(create_revision_router(revisions, materials, profiles, owner, revision_enqueue))
    app.include_router(create_reading_router(reading, materials, store, owner, reading_enqueue))
    app.include_router(create_notice_router(notices, profiles, applications, owner, notice_enqueue, accounts.current_user))
    app.include_router(create_subscription_router(applications, owner, lambda: accounts.secret))
    app.include_router(create_applications_router(applications, profiles, materials, owner))
    app.include_router(create_interview_router(interviews, profiles, materials, owner, interview_enqueue, applications))
    app.include_router(create_discovery_router(discoveries, profiles, owner, discovery_enqueue, accounts.current_user))
    app.include_router(create_outreach_router(outreach, discoveries, profiles, materials, applications, owner, outreach_enqueue, intents=intents))
    app.include_router(create_mentor_router(profiles, owner, internal_secret=lambda: accounts.secret))
    mentor_library = MentorLibrary(Path(os.environ.get("MENTOR_LIBRARY_DIR") or settings.data_dir / "mentor-library"))
    app.include_router(create_intent_router(intents, discoveries, outreach, materials, applications, owner, outreach_enqueue, library=mentor_library, network_enqueue=network_enqueue))
    app.include_router(create_mentor_library_router(mentor_library, owner, accounts.current_user, profiles, mentor_recommendations, mentor_library_enqueue))
    def resume_xhs_watches(identity, *, window_closed=False):
        try:
            resume_after_login(message_path, identity, window_closed=window_closed)
        except (sqlite3.Error, OSError):
            # The login itself succeeded. A later status check can try again.
            logging.getLogger(__name__).warning('Could not queue the missed personal keyword scan')

    app.state.resume_xhs_watches = lambda identity: resume_xhs_watches(identity, window_closed=True)
    app.include_router(create_router(store, enqueue, owner, prefix="/web-api/xhs",
                                     on_personal_login=resume_xhs_watches,
                                     commit_guard=accounts.session_commit_guard,
                                     max_active_per_owner=MAX_ACTIVE_PER_OWNER, max_active_total=MAX_ACTIVE_TOTAL,
                                     collection_enabled=settings.collection_enabled))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, exc):
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(error["loc"]), "type": error["type"], "msg": error["msg"]}
            for error in exc.errors()
        ]})

    @app.get("/health", tags=["service"])
    def health():
        try:
            revision = json.loads((PROJECT_ROOT / "release.json").read_text())["revision"]
            if not re.fullmatch(r"[0-9a-f]{40}", revision):
                revision = "development"
        except (OSError, ValueError, KeyError, TypeError):
            revision = "development"
        return {"status": "ok", "version": "0.2.0", "scope": "api_process_only", "revision": revision}

    frontend = (frontend_dir or PROJECT_ROOT / "frontend/dist").resolve()

    def spa():
        index = (frontend / "index.html").resolve()
        if not index.is_relative_to(frontend) or not index.is_file():
            return _error(503, "FRONTEND_NOT_BUILT", "网页尚未构建，请在 frontend 目录运行 npm run build。")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    @app.get("/workspace", include_in_schema=False)
    @app.get("/research", include_in_schema=False)
    @app.get("/research/messages", include_in_schema=False)
    @app.get("/research/unified", include_in_schema=False)
    @app.get("/files/materials/{material_id:uuid}", include_in_schema=False)
    @app.get("/files", include_in_schema=False)
    @app.get("/profile", include_in_schema=False)
    @app.get("/application-profile", include_in_schema=False)
    @app.get("/mentor-library", include_in_schema=False)
    @app.get("/mentor-library/matching", include_in_schema=False)
    @app.get("/mentor-library/mentors/{mentor_id}", include_in_schema=False)
    @app.get("/mentor-matching", include_in_schema=False)
    @app.get("/materials", include_in_schema=False)
    @app.get("/materials/templates", include_in_schema=False)
    @app.get("/applications", include_in_schema=False)
    @app.get("/calendar", include_in_schema=False)
    @app.get("/notices", include_in_schema=False)
    @app.get("/reading", include_in_schema=False)
    @app.get("/interview", include_in_schema=False)
    @app.get("/interview/video", include_in_schema=False)
    @app.get("/resume-review", include_in_schema=False)
    @app.get("/mentor-intents", include_in_schema=False)
    @app.get("/mentor-outreach", include_in_schema=False)
    @app.get("/mentor-discovery", include_in_schema=False)
    @app.get("/login", include_in_schema=False)
    @app.get("/register", include_in_schema=False)
    @app.get("/verify-email", include_in_schema=False)
    @app.get("/forgot-password", include_in_schema=False)
    @app.get("/reset-password", include_in_schema=False)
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
        return FileResponse(target)

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        target = (frontend / "favicon.svg").resolve()
        if not target.is_relative_to(frontend) or not target.is_file():
            return _error(404, "NOT_FOUND", "文件不存在。")
        return FileResponse(target, media_type="image/svg+xml")

    return app


def main():
    parser = argparse.ArgumentParser(description="保研工作台网页服务；后台任务需另启 worker")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="启动有账号与资料存储的工作台")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=18080)
    serve.add_argument("--frontend-dir", type=Path)
    serve.add_argument("--dev-origin", help="仅开发模式允许的 Vite origin；默认 http://127.0.0.1:5173")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port 需在 1 至 65535 之间")
    try:
        account_settings = AccountSettings.from_env()
        if account_settings.environment == "development" and not _loopback(args.host):
            raise ValueError("开发模式只允许监听本机。")
        dev_origin = args.dev_origin or (DEFAULT_DEV_ORIGIN if account_settings.environment == "development" else None)
        app = create_web_app(account_settings=account_settings, frontend_dir=args.frontend_dir, dev_origin=dev_origin)
    except ValueError:
        parser.error("工作台配置无效，请检查账号、邮件及页面地址配置。")
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
