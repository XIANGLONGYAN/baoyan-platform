"""Offline checks for cookie authentication, browser boundary and task ownership."""

from contextlib import closing
from email import policy
from email.parser import BytesParser
from pathlib import Path
import hashlib
import json
import re
import sqlite3
from urllib.parse import unquote

from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
import pytest

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.web import MAX_BODY_BYTES, create_web_app

KEY = "synthetic-server-key-not-for-browser-output"
ORIGIN = "http://127.0.0.1:18080"
HEADERS = {"X-Workspace-Client": "web", "Origin": ORIGIN}
COLLECT = {"mode": "collect", "keywords": ["合成面经"]}
PASSWORD = "synthetic-account-password"


def signup(client, directory, email="first@example.com"):
    response = client.post("/web-api/auth/register", headers=HEADERS,
                           json={"email": email, "password": PASSWORD, "display_name": "合成测试用户"})
    assert response.status_code == 201, response.text
    client.post("/web-api/auth/request-verify-token", headers=HEADERS, json={"email": email})
    messages = sorted((directory / "outbox").glob("*.eml"), key=lambda p: p.stat().st_mtime_ns)
    message = next(message for path in reversed(messages)
                   if (message := BytesParser(policy=policy.default).parsebytes(path.read_bytes()))["To"] == email)
    content = message.get_body(preferencelist=("plain",)).get_content()
    token = unquote(re.search(r"#token=([^\s<>]+)", content).group(1))
    assert client.post("/web-api/auth/verify", headers=HEADERS, json={"token": token}).status_code == 200
    assert client.post("/web-api/auth/login", headers=HEADERS,
                       data={"username": email, "password": PASSWORD}).status_code == 204
    return client.get("/web-api/auth/me", headers=HEADERS).json()


@pytest.fixture
def web(tmp_path, monkeypatch):
    for name in ("MODEL_API_BASE", "MODEL_API_KEY", "MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(tmp_path / "data", KEY)
    store = TaskStore(settings.database)
    queued = []
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<html>synthetic workspace</html>")
    (frontend / "assets").mkdir()
    (frontend / "assets/app.js").write_text("const synthetic = true;")
    account_dir = tmp_path / "accounts"
    app = create_web_app(settings, account_settings=AccountSettings(data_dir=account_dir, public_origin=ORIGIN),
                         store=store, enqueue=queued.append, frontend_dir=frontend,
                         dev_origin="http://127.0.0.1:5173")
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as client:
        user = signup(client, account_dir)
        yield client, store, queued, frontend, account_dir, user


def test_browser_create_read_list_cancel_with_real_identity(web):
    client, store, queued, _, _, user = web
    response = client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS)
    assert response.status_code == 202
    task = response.json()
    assert task["owner_id"] == user["id"]
    assert queued == [task["id"]] and store.get(task["id"]).status == "queued"
    assert response.headers["location"] == f'/web-api/xhs/tasks/{task["id"]}'
    assert KEY not in response.text and KEY not in str(response.headers)
    assert client.get(response.headers["location"], headers=HEADERS).json() == task
    assert client.get("/web-api/xhs/tasks?limit=1", headers=HEADERS).json() == [task]
    cancel = client.post(response.headers["location"] + "/cancel", headers=HEADERS)
    assert cancel.json()["status"] == "cancelled"
    assert cancel.headers["cache-control"] == "no-store"


def test_browser_idempotency_and_input_validation(web):
    client, _, queued, *_ = web
    headers = {**HEADERS, "Idempotency-Key": "synthetic-double-click"}
    first = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers)
    second = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers)
    assert second.json()["id"] == first.json()["id"]
    assert second.headers["idempotency-replayed"] == "true" and len(queued) == 1
    invalid = client.post("/web-api/xhs/tasks", json={**COLLECT, "owner_id": "private-input"}, headers=HEADERS)
    assert invalid.status_code == 422 and "private-input" not in invalid.text


@pytest.mark.parametrize("stored_model_null", [False, True], ids=["pre-selector", "transitional-null"])
def test_browser_replays_persisted_old_request_without_enqueuing(web, stored_model_null):
    client, store, queued, _, _, user = web
    headers = {**HEADERS, "Idempotency-Key": "historical-request"}
    historical_request = {
        **COLLECT,
        "discipline": None,
        "limits": {"max_model_rounds": 6, "max_notes": 5, "max_searches": 3,
                   "max_tool_calls": 12, "timeout_seconds": 300},
        "phase": None,
        "question": None,
        "school": None,
        "summarize": False,
    }
    if stored_model_null:
        historical_request["model_choice"] = None
    request_json = json.dumps(historical_request, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    original_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
    task_id = "a" * 32
    created = "2026-11-01T00:00:00+00:00"
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute(
            """INSERT INTO research_tasks (
                id, owner_id, status, stage, created_at, updated_at,
                request_json, request_hash, result_json, idempotency_key
            ) VALUES (?, ?, 'queued', 'queued', ?, ?, ?, ?, ?, ?)""",
            (task_id, user["id"], created, created, request_json, original_hash,
             ResearchResult().model_dump_json(), headers["Idempotency-Key"]),
        )

    for payload in (COLLECT, {**COLLECT, "model_choice": None}):
        replay = client.post("/web-api/xhs/tasks", json=payload, headers=headers)
        assert replay.status_code == 202, replay.text
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["id"] == task_id
    for changed in ({**COLLECT, "keywords": ["另一项合成查询"]}, {**COLLECT, "model_choice": "configured"}):
        conflict = client.post("/web-api/xhs/tasks", json=changed, headers=headers)
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert queued == []
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT request_json, request_hash FROM research_tasks").fetchall() == [(request_json, original_hash)]


def test_browser_idempotency_distinguishes_explicit_models(web):
    client, _, queued, *_ = web
    headers = {**HEADERS, "Idempotency-Key": "explicit-model"}
    payload = {**COLLECT, "model_choice": "deepseek-flash"}
    first = client.post("/web-api/xhs/tasks", json=payload, headers=headers)
    assert first.status_code == 202
    replay = client.post("/web-api/xhs/tasks", json=payload, headers=headers)
    assert replay.status_code == 202 and replay.headers["Idempotency-Replayed"] == "true"
    assert first.json() == replay.json()
    for model_choice in ("gpt-6.2-sol", None):
        conflict = client.post("/web-api/xhs/tasks", json={**payload, "model_choice": model_choice}, headers=headers)
        assert conflict.status_code == 409
    assert queued == [first.json()["id"]]


def test_two_users_cannot_list_read_cancel_each_others_tasks(web):
    client, store, _, _, account_dir, user = web
    headers = {**HEADERS, "Idempotency-Key": "same-across-users"}
    first = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers).json()
    client.post("/web-api/auth/logout", headers=HEADERS)
    other = signup(client, account_dir, "second@example.com")
    assert other["id"] != user["id"]
    assert client.get("/web-api/xhs/tasks", headers=HEADERS).json() == []
    location = f'/web-api/xhs/tasks/{first["id"]}'
    for method, url in (("GET", location), ("POST", location + "/cancel")):
        response = client.request(method, url, headers={**HEADERS, "X-User-Id": user["id"]})
        assert response.status_code == 404
    second = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers).json()
    assert second["id"] != first["id"] and second["owner_id"] == other["id"]
    assert store.get(first["id"]).status == "queued"


def test_page_confirmed_for_one_account_cannot_act_for_the_next(web):
    client, _, queued, _, account_dir, first = web
    # Another tab signs in as a second account; this page still names the first one.
    second = signup(client, account_dir, "second@example.com")
    profile = client.get("/web-api/account/profile", headers=HEADERS).json()
    stale = {**HEADERS, "X-Workspace-User": first["id"]}
    refused = [
        client.patch("/web-api/account/profile", headers=stale, json={"display_name": "旧页面", "bio": "旧页面的草稿"}),
        client.post("/web-api/xhs/tasks", headers={**stale, "Idempotency-Key": "stale-page"}, json=COLLECT),
        client.get("/web-api/xhs/tasks", headers=stale),
        client.get("/web-api/account/profile",
                   headers=[*HEADERS.items(), ("X-Workspace-User", second["id"]), ("X-Workspace-User", first["id"])]),
    ]
    for response in refused:
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "SESSION_CHANGED"
    assert client.get("/web-api/account/profile", headers=HEADERS).json() == profile
    assert client.get("/web-api/xhs/tasks", headers=HEADERS).json() == [] and queued == []
    # The page can always learn who is signed in now.
    assert client.get("/web-api/auth/me", headers=stale).json()["id"] == second["id"]

    current = {**HEADERS, "X-Workspace-User": second["id"]}
    saved = client.patch("/web-api/account/profile", headers=current, json={"bio": "第二个账号的简介"})
    assert saved.status_code == 200 and saved.json()["bio"] == "第二个账号的简介"
    task = client.post("/web-api/xhs/tasks", headers={**current, "Idempotency-Key": "current-page"}, json=COLLECT)
    assert task.status_code == 202 and task.json()["owner_id"] == second["id"]
    # Clients that do not name an account keep working as before.
    assert client.patch("/web-api/account/profile", headers=HEADERS, json={"major": "合成专业"}).status_code == 200
    assert [item["id"] for item in client.get("/web-api/xhs/tasks", headers=HEADERS).json()] == [task.json()["id"]]


def test_every_signed_in_route_checks_the_expected_account(web):
    client, *_ = web
    accounts = client.app.state.accounts

    def calls(dependant):
        yield dependant.call
        for child in dependant.dependencies:
            yield from calls(child)

    checked, unchecked = [], []
    for context in iter_route_contexts(client.app.routes):
        found = set(calls(context.route.dependant)) if hasattr(context.route, "dependant") else set()
        if accounts.current_user in found:
            checked.append(context.path)
        elif accounts.session_user in found:
            unchecked.append(context.path)
    # Only /auth/me answers for whoever holds the cookie, so a tab can always learn its real identity.
    assert unchecked == ["/web-api/auth/me"]
    assert len(checked) > 100 and "/web-api/account/profile" in checked


def test_legacy_internal_tasks_remain_private(web):
    client, store, *_ = web
    old, _ = store.create(ResearchRequest(**COLLECT), "internal")
    assert client.get("/web-api/xhs/tasks", headers=HEADERS).json() == []
    assert client.get(f"/web-api/xhs/tasks/{old.id}", headers=HEADERS).status_code == 404


def test_public_app_has_no_internal_api_and_auth_is_required(web):
    client, _, _, _, _, _ = web
    for path in ("/api/xhs/tasks", "/api/xhs/capabilities"):
        assert client.get(path, headers={"Authorization": f"Bearer {KEY}"}).status_code == 404
    client.cookies.clear()
    for path in ("/web-api/xhs/tasks", "/web-api/xhs/capabilities", "/web-api/auth/me", "/web-api/account/profile"):
        response = client.get(path, headers={**HEADERS, "Authorization": f"Bearer {KEY}"})
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"
    assert client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS).status_code == 401


@pytest.mark.parametrize("headers", [
    {"Origin": ORIGIN}, {**HEADERS, "X-Workspace-Client": "other"},
    {**HEADERS, "Origin": "https://attacker.example"}, {**HEADERS, "Origin": "null"},
    {**HEADERS, "Origin": "http://127.0.0.1:5174"}, {**HEADERS, "Origin": "http://localhost:5173"},
    {**HEADERS, "Host": "attacker.example"}, {**HEADERS, "Host": "127.0.0.1.attacker.example"},
    {**HEADERS, "Host": "localhost@attacker.example"}, {**HEADERS, "Host": "localhost:999999"},
    {**HEADERS, "Sec-Fetch-Site": "cross-site"},
])
def test_browser_rejects_wrong_origin_host_or_marker(web, headers):
    client, _, queued, *_ = web
    assert client.post("/web-api/xhs/tasks", headers=headers, json=COLLECT).status_code == 403
    assert client.post("/web-api/auth/logout", headers=headers).status_code == 403
    assert client.patch("/web-api/account/profile", headers=headers, json={"display_name": "cross-site"}).status_code == 403
    assert queued == []


def test_post_requires_origin_but_same_origin_get_can_omit_it(web):
    client, *_ = web
    headers = {"X-Workspace-Client": "web", "Sec-Fetch-Site": "same-origin"}
    assert client.get("/web-api/xhs/tasks", headers=headers).status_code == 200
    assert client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers).status_code == 403
    assert client.post("/web-api/auth/logout", headers=headers).status_code == 403


def test_development_remote_peer_rejected_even_with_forwarded_headers(web):
    client, _, queued, *_ = web
    with TestClient(client.app, base_url=ORIGIN, client=("192.0.2.42", 12345)) as remote:
        response = remote.get("/web-api/auth/config", headers={**HEADERS, "X-Forwarded-For": "127.0.0.1"})
    assert response.status_code == 403 and not queued


def test_development_origin_is_explicitly_allowed_and_preflight_is_bounded(web):
    client, *_ = web
    headers = {**HEADERS, "Origin": "http://127.0.0.1:5173"}
    response = client.get("/web-api/xhs/tasks", headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == headers["Origin"]
    preflight = {"Origin": headers["Origin"], "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "content-type, x-workspace-client, x-workspace-user"}
    accepted = client.options("/web-api/xhs/tasks", headers=preflight)
    assert accepted.status_code == 204 and "*" not in str(accepted.headers)
    assert accepted.headers["access-control-allow-credentials"] == "true"
    for override in ({"Origin": "https://attacker.example"}, {"Access-Control-Request-Headers": "authorization"},
                     {"Access-Control-Request-Method": "DELETE"}):
        assert client.options("/web-api/xhs/tasks", headers={**preflight, **override}).status_code == 403


@pytest.mark.parametrize("path", ["login", "get_login_qrcode", "../health", "tasks/a/read", "capabilities/other"])
def test_arbitrary_xhs_paths_not_mounted(web, path):
    client, *_ = web
    assert client.get(f"/web-api/xhs/{path}", headers=HEADERS).status_code == 404


def test_body_is_bounded_for_declared_and_streamed_requests(web):
    client, _, queued, *_ = web
    headers = {**HEADERS, "Content-Type": "application/json"}
    assert client.post("/web-api/xhs/tasks", headers=headers, content=b"x" * (MAX_BODY_BYTES + 1)).status_code == 413
    response = client.post("/web-api/xhs/tasks", headers=headers, content=iter([b"x" * 40000, b"y" * 40000]))
    assert response.status_code == 413 and not queued
    assert client.post("/web-api/xhs/tasks", headers=HEADERS, data={"mode": "collect"}).status_code == 415
    assert client.post("/web-api/auth/register", headers=headers, content=b"x" * (MAX_BODY_BYTES + 1)).status_code == 413


@pytest.mark.parametrize('character', ['a', '中', '😀'])
def test_large_legal_favorite_payload_crosses_browser_boundary(web, tmp_path, character):
    from uuid import uuid4
    client, *_ = web
    payload = {'request_id': str(uuid4()), 'manual': {'name': 'Test', 'school': 'Example'},
               'preferences': {'personal_info': {'research': character * 10000,
                    'custom_fields': {str(i): character * 4000 for i in range(30)}}}}
    body = json.dumps(payload, ensure_ascii=True).encode('utf-8')
    assert len(body) > 65536
    headers = {**HEADERS, 'Content-Type': 'application/json'}
    response = client.post('/web-api/mentor-intents', headers=headers, content=body)
    assert response.status_code == 201, response.text
    saved = response.json()
    update = json.dumps({'request_id': str(uuid4()), 'expected_revision': saved['revision'],
                         'preferences': saved['preferences']}, ensure_ascii=True).encode('utf-8')
    assert client.patch('/web-api/mentor-intents/' + saved['id'], headers=headers, content=update).status_code == 200
    assert client.patch('/web-api/mentor-intents/' + saved['id'], headers=headers,
                        content=b'x' * (2 * 1024 * 1024 + 1)).status_code == 413


def test_malformed_model_config_reports_false_without_exposing_values(web, monkeypatch):
    client, _, queued, *_ = web
    for name in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "XHS_OPENAI_ENABLED", "MODEL_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODEL_API_BASE", "https://private-user:private-pass@model.example/v1")
    monkeypatch.setenv("MODEL_NAME", "private-model-name")
    monkeypatch.setenv("MODEL_API_KEY", "private-model-secret")
    response = client.get("/web-api/xhs/capabilities", headers=HEADERS)
    assert response.json() == {"model_configured": False, "collection_enabled": True, "scope": "configuration_only",
                               "model_options": [], "default_model": None}
    assert "private" not in response.text and not queued
    monkeypatch.setenv("MODEL_API_BASE", "https://model.example/v1")
    assert client.get("/web-api/xhs/capabilities", headers=HEADERS).json()["model_configured"] is True


def test_web_openapi_describes_cookie_authenticated_business_routes(web):
    client, *_ = web
    schema = client.get("/openapi.json").json()
    capability = schema["paths"]["/web-api/xhs/capabilities"]["get"]
    assert capability["security"]
    assert "/web-api/auth/register" in schema["paths"]
    assert not any(path.startswith("/api/xhs/") for path in schema["paths"])


def test_spa_routes_assets_and_private_files(web, tmp_path):
    client, _, _, frontend, *_ = web
    pages = ("/", "/research", "/research/synthetic-task-id", "/research/library", "/research/messages", "/research/unified",
             "/profile", "/files", "/application-profile", "/materials", "/resume-review", "/mentor-discovery",
             "/mentor-matching", "/mentor-intents", "/mentor-outreach", "/notices", "/reading",
             "/interview", "/interview/video", "/applications", "/calendar", "/workspace")
    for route in pages + ("/login", "/register", "/verify-email", "/forgot-password", "/reset-password"):
        response = client.get(route)
        assert response.status_code == 200 and "synthetic workspace" in response.text
    assert client.get("/assets/app.js").text == "const synthetic = true;"
    for route in ("/api/unknown", "/web-api/unknown", "/assets/missing.js", "/unknown", "/.env", "/research/a/b", "/var/accounts/outbox"):
        response = client.get(route, headers=HEADERS)
        assert response.status_code == 404 and "synthetic workspace" not in response.text
    outside = tmp_path / "private.txt"
    outside.write_text("private file must not be served")
    (frontend / "assets/leak.txt").symlink_to(outside)
    for route in ("/assets/leak.txt", "/assets/%2e%2e/index.html", "/assets/%2e%2e/%2e%2e/private.txt"):
        response = client.get(route)
        assert response.status_code == 404 and "private file" not in response.text


def test_missing_build_is_actionable(web):
    client, _, _, frontend, *_ = web
    (frontend / "index.html").unlink()
    response = client.get("/")
    assert response.status_code == 503 and "npm run build" in response.text
    assert KEY not in response.text
    assert client.get("/web-api/xhs/tasks", headers=HEADERS).status_code == 200


def test_internal_errors_never_echo_exception_text(web, monkeypatch):
    client, store, *_ = web
    def broken(*_args):
        raise RuntimeError("synthetic-secret-in-exception")
    monkeypatch.setattr(store, "list", broken)
    response = client.get("/web-api/xhs/tasks", headers=HEADERS)
    assert response.status_code == 500 and response.json()["detail"]["code"] == "INTERNAL_ERROR"
    assert "synthetic-secret" not in response.text


@pytest.mark.parametrize("origin", ["https://remote.example", "http://localhost:5173/path", "not-an-origin"])
def test_invalid_development_origin_fails_without_exposing_it(tmp_path, origin):
    with pytest.raises(ValueError, match="开发页面地址"):
        create_web_app(Settings(tmp_path, KEY), account_settings=AccountSettings(tmp_path / "accounts"),
                       enqueue=lambda _id: None, dev_origin=origin)


def test_active_task_limit_preserves_idempotency_and_cancel_releases_slot(web):
    client, _, queued, *_ = web
    first = client.post("/web-api/xhs/tasks", json=COLLECT, headers={**HEADERS, "Idempotency-Key": "first"})
    client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS)
    replay = client.post("/web-api/xhs/tasks", json=COLLECT, headers={**HEADERS, "Idempotency-Key": "first"})
    assert replay.status_code == 202 and replay.headers["idempotency-replayed"] == "true"
    blocked = client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS)
    assert blocked.status_code == 429 and blocked.json()["detail"]["code"] == "TASK_LIMIT_REACHED"
    assert len(queued) == 2
    client.post(first.headers["location"] + "/cancel", headers=HEADERS)
    assert client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS).status_code == 202


def test_global_queue_limit_is_enforced(web):
    client, store, queued, *_ = web
    for i in range(20):
        store.create(ResearchRequest(**COLLECT), f"another-user-{i}")
    assert client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS).status_code == 429
    assert not queued


def test_auth_rate_limited_without_reflecting_email(web):
    client, *_ = web
    for _ in range(10):
        client.post("/web-api/auth/forgot-password", headers=HEADERS, json={"email": "absent@example.com"})
    response = client.post("/web-api/auth/forgot-password", headers=HEADERS, json={"email": "ABSENT@example.com"})
    assert response.status_code == 429 and "absent" not in response.text.lower()
    assert response.headers["retry-after"] == "300"

def test_logged_out_session_cannot_steer_search(web):
    from uuid import uuid4
    client, *_ = web
    url = f"/web-api/information-search/workflow/tasks/{uuid4()}/turns/{uuid4()}/steer"
    payload = {"turn_id": str(uuid4()), "question": "只看学校官网"}
    assert client.post(url, json=payload, headers=HEADERS).status_code == 404
    assert client.post("/web-api/auth/logout", headers=HEADERS).is_success
    assert client.post(url, json=payload, headers=HEADERS).status_code == 401


def test_startup_creates_keyword_tables_and_preserves_existing_messages(tmp_path, monkeypatch):
    from baoyan.modules.message_sources import inbox

    for name in ("MODEL_API_BASE", "MODEL_API_KEY", "MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(tmp_path / "data", KEY)
    message_db = settings.data_dir / "message-sources.sqlite3"
    settings.data_dir.mkdir(parents=True)
    with inbox.database(message_db) as db:
        db.execute("INSERT INTO subscriptions VALUES ('alice','wechat','[\"夏令营\"]')")
        db.execute("INSERT INTO alerts(owner,source,event,content) VALUES ('alice','wechat','old','旧消息')")
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<html></html>")
    app = create_web_app(settings, account_settings=AccountSettings(data_dir=tmp_path / "accounts", public_origin=ORIGIN),
                         store=TaskStore(settings.database), enqueue=[].append, frontend_dir=frontend,
                         dev_origin="http://127.0.0.1:5173")
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)):
        with closing(sqlite3.connect(message_db)) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','trigger')")}
            assert {"keyword_watches", "keyword_zhihu_starts", "clear_zhihu_start"} <= names
            assert db.execute("SELECT content FROM alerts WHERE event='old'").fetchone() == ("旧消息",)
            assert db.execute("SELECT keywords FROM subscriptions WHERE owner='alice'").fetchone() == ('["夏令营"]',)
