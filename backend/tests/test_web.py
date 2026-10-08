"""Offline behavior checks for the local-browser credential boundary."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.web import MAX_BODY_BYTES, create_web_app

KEY = "synthetic-server-key-not-for-browser-output"
ORIGIN = "http://127.0.0.1:18080"
HEADERS = {"X-Workspace-Client": "web", "Origin": ORIGIN}
COLLECT = {"mode": "collect", "keywords": ["合成面经"]}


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
    app = create_web_app(settings, store=store, enqueue=queued.append,
                         frontend_dir=frontend, dev_origin="http://127.0.0.1:5173")
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as client:
        yield client, store, queued, frontend


def test_browser_can_create_read_list_cancel_without_key(web):
    client, store, queued, _ = web
    response = client.post("/web-api/xhs/tasks", json=COLLECT, headers=HEADERS)
    assert response.status_code == 202
    task = response.json()
    assert queued == [task["id"]] and store.get(task["id"]).status == "queued"
    assert response.headers["location"] == f'/web-api/xhs/tasks/{task["id"]}'
    assert KEY not in response.text and KEY not in str(response.headers)
    assert client.get(response.headers["location"], headers=HEADERS).json() == task
    assert client.get("/web-api/xhs/tasks?limit=1", headers=HEADERS).json() == [task]
    cancel = client.post(response.headers["location"] + "/cancel", headers=HEADERS)
    assert cancel.json()["status"] == "cancelled"
    assert cancel.headers["cache-control"] == "no-store"


def test_browser_idempotency_and_user_validation_preserved(web):
    client, _, queued, _ = web
    headers = {**HEADERS, "Idempotency-Key": "synthetic-double-click"}
    first = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers)
    second = client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers)
    assert second.json()["id"] == first.json()["id"]
    assert second.headers["idempotency-replayed"] == "true" and len(queued) == 1
    invalid = client.post("/web-api/xhs/tasks", json={**COLLECT, "extra": "private-input"}, headers=HEADERS)
    assert invalid.status_code == 422 and "private-input" not in invalid.text


def test_existing_api_still_requires_bearer_and_input_authorization_is_ignored(web):
    client, _, _, _ = web
    for path in ("/api/xhs/tasks", "/api/xhs/capabilities"):
        assert client.get(path, headers=HEADERS).status_code == 401
        assert client.get(path, headers={"Authorization": f"Bearer {KEY}"}).status_code == 200
    response = client.get("/web-api/xhs/capabilities", headers={**HEADERS, "Authorization": "Bearer invalid"})
    assert response.status_code == 200
    assert response.json() == {"model_configured": False, "scope": "configuration_only"}


@pytest.mark.parametrize("headers", [
    {"Origin": ORIGIN},
    {**HEADERS, "X-Workspace-Client": "other"},
    {**HEADERS, "Origin": "https://attacker.example"},
    {**HEADERS, "Origin": "null"},
    {**HEADERS, "Origin": "http://127.0.0.1:5174"},
    {**HEADERS, "Origin": "http://localhost:5173"},
    {**HEADERS, "Host": "attacker.example"},
    {**HEADERS, "Host": "127.0.0.1.attacker.example"},
    {**HEADERS, "Host": "localhost@attacker.example"},
    {**HEADERS, "Host": "localhost:999999"},
    {**HEADERS, "Sec-Fetch-Site": "cross-site"},
])
def test_browser_rejects_wrong_origin_host_or_marker(web, headers):
    client, _, queued, _ = web
    assert client.post("/web-api/xhs/tasks", headers=headers, json=COLLECT).status_code == 403
    assert queued == []


def test_post_requires_origin_but_get_can_use_same_origin_fetch_metadata(web):
    client, _, _, _ = web
    headers = {"X-Workspace-Client": "web", "Sec-Fetch-Site": "same-origin"}
    assert client.get("/web-api/xhs/tasks", headers=headers).status_code == 200
    assert client.post("/web-api/xhs/tasks", json=COLLECT, headers=headers).status_code == 403


def test_remote_peer_is_rejected_even_with_forged_forwarding_headers(web):
    client, _, queued, _ = web
    with TestClient(client.app, base_url=ORIGIN, client=("192.0.2.42", 12345)) as remote:
        response = remote.post("/web-api/xhs/tasks", json=COLLECT,
            headers={**HEADERS, "X-Forwarded-For": "127.0.0.1", "Forwarded": "for=127.0.0.1"})
    assert response.status_code == 403 and not queued


def test_development_origin_is_explicitly_allowed_and_preflight_is_bounded(web):
    client, _, _, _ = web
    headers = {**HEADERS, "Origin": "http://127.0.0.1:5173"}
    response = client.get("/web-api/xhs/tasks", headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == headers["Origin"]
    preflight = {"Origin": headers["Origin"], "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "content-type, x-workspace-client"}
    accepted = client.options("/web-api/xhs/tasks", headers=preflight)
    assert accepted.status_code == 204
    assert "*" not in str(accepted.headers)
    assert "access-control-allow-credentials" not in accepted.headers
    for override in ({"Origin": "https://attacker.example"},
                     {"Access-Control-Request-Headers": "authorization"},
                     {"Access-Control-Request-Method": "DELETE"}):
        assert client.options("/web-api/xhs/tasks", headers={**preflight, **override}).status_code == 403


@pytest.mark.parametrize("path", ["login", "get_login_qrcode", "../health", "tasks/a/read", "capabilities/other"])
def test_bridge_does_not_proxy_arbitrary_paths(web, path):
    client, _, _, _ = web
    response = client.get(f"/web-api/xhs/{path}", headers=HEADERS)
    assert response.status_code == 404


def test_body_is_bounded_for_content_length_and_streamed_requests(web):
    client, _, queued, _ = web
    headers = {**HEADERS, "Content-Type": "application/json"}
    assert client.post("/web-api/xhs/tasks", headers=headers, content=b"x" * (MAX_BODY_BYTES + 1)).status_code == 413
    response = client.post("/web-api/xhs/tasks", headers=headers, content=iter([b"x" * 40000, b"y" * 40000]))
    assert response.status_code == 413 and not queued
    assert client.post("/web-api/xhs/tasks", headers=HEADERS, data={"mode": "collect"}).status_code == 415


def test_malformed_model_config_reports_false_without_exposing_values(web, monkeypatch):
    client, _, queued, _ = web
    monkeypatch.setenv("MODEL_API_BASE", "https://private-user:private-pass@model.example/v1")
    monkeypatch.setenv("MODEL_NAME", "private-model-name")
    monkeypatch.setenv("MODEL_API_KEY", "private-model-secret")
    response = client.get("/web-api/xhs/capabilities", headers=HEADERS)
    assert response.json() == {"model_configured": False, "scope": "configuration_only"}
    assert "private" not in response.text and not queued
    monkeypatch.setenv("MODEL_API_BASE", "https://model.example/v1")
    response = client.get("/web-api/xhs/capabilities", headers=HEADERS)
    assert response.json() == {"model_configured": True, "scope": "configuration_only"}
    assert "private" not in response.text and not queued


def test_protected_capabilities_are_described_by_api_schema(web):
    client, _, _, _ = web
    schema = client.get("/openapi.json").json()
    capability = schema["paths"]["/api/xhs/capabilities"]["get"]
    assert capability["security"]
    assert capability["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("WorkspaceCapabilities")
    assert not any(path.startswith("/web-api/") for path in schema["paths"])


def test_spa_routes_and_assets_do_not_swallow_unknown_api_or_static_paths(web, tmp_path):
    client, _, _, frontend = web
    for route in ("/", "/research", "/research/synthetic-task-id"):
        response = client.get(route)
        assert response.status_code == 200 and "synthetic workspace" in response.text
    assert client.get("/assets/app.js").text == "const synthetic = true;"
    for route in ("/api/unknown", "/web-api/unknown", "/assets/missing.js", "/unknown", "/.env", "/research/a/b"):
        response = client.get(route)
        assert response.status_code == 404 and "synthetic workspace" not in response.text
    outside = tmp_path / "private.txt"
    outside.write_text("private file must not be served")
    (frontend / "assets/leak.txt").symlink_to(outside)
    for route in ("/assets/leak.txt", "/assets/%2e%2e/index.html", "/assets/%2e%2e/%2e%2e/private.txt"):
        response = client.get(route)
        assert response.status_code == 404 and "private file" not in response.text


def test_missing_build_is_actionable_and_bridge_still_works(web):
    client, _, _, frontend = web
    (frontend / "index.html").unlink()
    response = client.get("/")
    assert response.status_code == 503 and "npm run build" in response.text
    assert KEY not in response.text
    assert client.get("/web-api/xhs/tasks", headers=HEADERS).status_code == 200


def test_internal_errors_never_echo_exception_text(web, monkeypatch):
    client, store, _, _ = web
    def broken(*_args):
        raise RuntimeError("synthetic-secret-in-exception")
    monkeypatch.setattr(store, "list", broken)
    response = client.get("/web-api/xhs/tasks", headers=HEADERS)
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "INTERNAL_ERROR"
    assert "synthetic-secret" not in response.text


@pytest.mark.parametrize("origin", ["https://remote.example", "http://localhost:5173/path", "not-an-origin"])
def test_invalid_development_origin_fails_without_exposing_it(tmp_path, origin):
    with pytest.raises(ValueError, match="开发页面地址"):
        create_web_app(Settings(tmp_path, KEY), enqueue=lambda _id: None, dev_origin=origin)
