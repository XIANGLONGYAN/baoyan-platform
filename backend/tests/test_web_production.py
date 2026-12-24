"""Production-origin boundary with real accounts and entirely synthetic email delivery."""
from urllib.parse import urlencode

from fastapi.testclient import TestClient
import pytest

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.web import create_web_app

ORIGIN = "https://app.example.com"
HEADERS = {"Origin": ORIGIN, "X-Workspace-Client": "web"}
PASSWORD = "Synthetic production test password"
EMAIL = "synthetic-user@example.com"
INVITE = "synthetic-invite-for-tests-only"
INTERNAL_KEY = "synthetic-internal-service-api-key"
COLLECT = {"mode": "collect", "keywords": ["合成测试资料"]}


def production_settings(directory):
    return AccountSettings(
        data_dir=directory, environment="production", public_origin=ORIGIN,
        registration_mode="invite", invite_code=INVITE,
        secret="synthetic-test-signing-secret-at-least-32-bytes",
        mail_backend="smtp", smtp_host="smtp.example.com", smtp_port=465,
        smtp_username="synthetic-test-user", smtp_password="synthetic-test-password",
        smtp_from="synthetic-sender@example.com", smtp_security="ssl",
    )


def test_codex_engine_requires_closed_team_registration_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "codex")
    with pytest.raises(ValueError, match="可信团队内测"):
        create_web_app(Settings(tmp_path / "tasks", INTERNAL_KEY),
                       account_settings=production_settings(tmp_path / "accounts"), enqueue=lambda _: None)


@pytest.fixture
def production_web(tmp_path, monkeypatch):
    deliveries = {}

    async def capture_synthetic_token(settings, email, token, kind):
        # Replace the mail boundary, never contact SMTP or read real credentials.
        assert settings.environment == "production" and settings.mail_backend == "smtp"
        deliveries[(email, kind)] = token

    monkeypatch.setattr("baoyan.accounts.deliver", capture_synthetic_token)
    settings = Settings(tmp_path / "tasks", INTERNAL_KEY)
    store = TaskStore(settings.database)
    queued = []
    app = create_web_app(settings, account_settings=production_settings(tmp_path / "accounts"),
                         store=store, enqueue=queued.append)
    with TestClient(app, base_url=ORIGIN, client=("198.51.100.27", 48210)) as client:
        yield client, deliveries, store, queued


def signup_and_login(client, deliveries):
    registered = client.post("/web-api/auth/register", headers=HEADERS, json={
        "email": EMAIL, "password": PASSWORD, "display_name": "线上合成测试用户", "invite_code": INVITE,
    })
    assert registered.status_code == 201, registered.text
    assert not registered.json()["is_verified"]
    token = deliveries[(EMAIL, "verify")]
    assert token not in registered.text
    verified = client.post("/web-api/auth/verify", headers=HEADERS, json={"token": token})
    assert verified.status_code == 200, verified.text
    assert verified.json()["is_verified"]
    login = client.post("/web-api/auth/login", headers=HEADERS, data={"username": EMAIL, "password": PASSWORD})
    assert login.status_code == 204, login.text
    return verified.json(), login


def test_remote_production_signup_login_secure_cookie_and_owned_task(production_web):
    client, deliveries, store, queued = production_web
    user, login = signup_and_login(client, deliveries)
    cookie = login.headers["set-cookie"]
    for attribute in ("Secure", "HttpOnly", "SameSite=lax", "Path=/web-api"):
        assert attribute in cookie
    assert login.headers["cache-control"] == "no-store"
    assert login.headers["strict-transport-security"] == "max-age=31536000"
    assert client.get("/web-api/auth/me", headers=HEADERS).json()["id"] == user["id"]
    task = client.post("/web-api/xhs/tasks", headers=HEADERS, json=COLLECT)
    assert task.status_code == 202, task.text
    assert task.json()["owner_id"] == user["id"]
    assert store.get(task.json()["id"]).owner_id == user["id"]
    assert queued == [task.json()["id"]]
    assert INTERNAL_KEY not in task.text


@pytest.mark.parametrize("override", [
    {"Origin": "http://app.example.com"},
    {"Origin": "http://127.0.0.1:5173"},
    {"Host": "attacker.example"},
    {"Origin": "https://attacker.example", "X-Forwarded-Host": "app.example.com", "X-Forwarded-Proto": "https"},
    {"Host": "attacker.example", "X-Forwarded-Host": "app.example.com", "X-Forwarded-Proto": "https", "X-Forwarded-For": "127.0.0.1"},
    {"Origin": "http://app.example.com", "Forwarded": "for=127.0.0.1;proto=https;host=app.example.com"},
])
def test_production_rejects_wrong_origins_hosts_and_forwarded_spoof(production_web, override):
    client, deliveries, store, queued = production_web
    signup_and_login(client, deliveries)
    headers = {**HEADERS, **override}
    assert client.post("/web-api/xhs/tasks", headers=headers, json=COLLECT).status_code == 403
    assert client.patch("/web-api/account/profile", headers=headers, json={"display_name": "不应写入"}).status_code == 403
    assert client.post("/web-api/auth/logout", headers=headers).status_code == 403
    assert not queued
    assert client.get("/web-api/account/profile", headers=HEADERS).json()["display_name"] == "线上合成测试用户"


def test_production_internal_bearer_routes_absent_and_cannot_replace_cookie(production_web):
    client, deliveries, _, _ = production_web
    signup_and_login(client, deliveries)
    bearer = {**HEADERS, "Authorization": f"Bearer {INTERNAL_KEY}"}
    for path in ("/api/xhs/tasks", "/api/xhs/capabilities"):
        assert client.get(path, headers=bearer).status_code == 404
    client.cookies.clear()
    assert client.get("/web-api/xhs/tasks", headers=bearer).status_code == 401
    assert client.post("/web-api/xhs/tasks", headers=bearer, json=COLLECT).status_code == 401


def test_production_refuses_any_explicit_development_origin(tmp_path):
    with pytest.raises(ValueError, match="开发页面地址"):
        create_web_app(Settings(tmp_path / "tasks", INTERNAL_KEY),
                       account_settings=production_settings(tmp_path / "accounts"),
                       enqueue=lambda _task: None, dev_origin="http://127.0.0.1:5173")


@pytest.mark.parametrize("duplicate", ["username", "password"])
def test_duplicate_login_fields_rejected_before_authentication(production_web, duplicate):
    client, deliveries, _, _ = production_web
    signup_and_login(client, deliveries)
    client.cookies.clear()
    fields = [("username", EMAIL), ("password", PASSWORD),
              (duplicate, EMAIL if duplicate == "username" else PASSWORD)]
    response = client.post("/web-api/auth/login", headers={**HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
                           content=urlencode(fields))
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_BODY"
    assert "set-cookie" not in response.headers
    assert PASSWORD not in response.text and EMAIL not in response.text
    assert client.get("/web-api/auth/me", headers=HEADERS).status_code == 401


def reset_request(client, number, forwarded):
    return client.post("/web-api/auth/forgot-password", json={"email": f"absent-{number}@example.com"},
                       headers={**HEADERS, "X-Forwarded-For": forwarded}).status_code


@pytest.fixture
def limited_app(tmp_path, monkeypatch):
    monkeypatch.setattr("baoyan.web.AuthRateLimiter.PEER_LIMIT", 3)
    settings = Settings(tmp_path / "tasks", INTERNAL_KEY)
    return create_web_app(settings, account_settings=production_settings(tmp_path / "accounts"),
                          store=TaskStore(settings.database), enqueue=lambda _: None)


def test_visitors_behind_the_local_proxy_have_separate_auth_budgets(limited_app):
    with TestClient(limited_app, base_url=ORIGIN, client=("127.0.0.1", 48210)) as client:
        assert [reset_request(client, n, "203.0.113.5") for n in range(4)] == [202, 202, 202, 429]
        # A visitor-supplied prefix does not create a new budget; the proxy's own entry decides.
        assert reset_request(client, 5, "192.0.2.77, 203.0.113.5") == 429
        assert reset_request(client, 6, "203.0.113.6") == 202
        # Addresses in one IPv6 /64 share a budget.
        assert [reset_request(client, 10 + n, f"2001:db8::{n + 1}") for n in range(4)] == [202, 202, 202, 429]
        assert reset_request(client, 20, "2001:db8:0:1::1") == 202


def test_forwarded_address_is_ignored_without_the_local_proxy(limited_app):
    with TestClient(limited_app, base_url=ORIGIN, client=("198.51.100.27", 48210)) as client:
        assert [reset_request(client, n, f"203.0.113.{n}") for n in range(4)] == [202, 202, 202, 429]


def test_malformed_forwarded_address_uses_the_shared_proxy_budget(limited_app):
    with TestClient(limited_app, base_url=ORIGIN, client=("127.0.0.1", 48210)) as client:
        assert [reset_request(client, n, value) for n, value in enumerate(("unknown", "", "a, b", "x"))] == [202, 202, 202, 429]
