"""Closed team access uses the real library reset flow, never SMTP or signup."""
from pathlib import Path
import stat
import os
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import func, select

from baoyan.accounts import AccountSettings, User
from baoyan.accounts.cli import issue_setup_link
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ORIGIN = "https://team.example.com"
HEADERS = {"Origin": ORIGIN, "X-Workspace-Client": "web"}
PASSWORD = "Synthetic team member password"


def closed_settings(directory):
    return AccountSettings(data_dir=directory, environment="production", public_origin=ORIGIN,
        registration_mode="closed", mail_backend="disabled", secret="synthetic-signing-secret-for-tests-only-123456")


def token_from(result):
    path = Path(result["link_file"])
    if os.name == 'posix': assert stat.S_IMODE(path.stat().st_mode) == 0o600
    parsed = urlsplit(path.read_text().strip())
    assert parsed.scheme == "https" and parsed.path == "/reset-password" and not parsed.query
    assert result["expires_in_seconds"] == 3600
    return parse_qs(parsed.fragment)["token"][0]


@pytest.mark.asyncio
async def test_closed_production_operator_setup_login_and_reset(tmp_path, monkeypatch):
    def forbidden_mail(*args):
        raise AssertionError("Closed team mode must not send mail")

    monkeypatch.setattr("baoyan.accounts.mail._send", forbidden_mail)
    settings = closed_settings(tmp_path / "accounts")
    app = create_web_app(Settings(tmp_path / "tasks", "synthetic-internal-key-at-least-32-chars"),
                         account_settings=settings, enqueue=lambda _: None)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=HEADERS) as client:
            assert (await client.get("/web-api/auth/config")).json() == {
                "registration_mode": "closed", "email_delivery": "disabled"}
            registration = await client.post("/web-api/auth/register", json={
                "email": "outsider@example.com", "password": PASSWORD, "display_name": "外部用户"})
            assert registration.status_code == 403
            assert registration.json()["detail"] == "REGISTRATION_CLOSED"
            accounts = app.state.accounts
            async with accounts.sessions() as session:
                assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 0

            created = await issue_setup_link(settings, "TeamMember@EXAMPLE.com", display_name="内测同学")
            assert "token" not in created and "password" not in created
            token = token_from(created)
            assert (await client.post("/web-api/auth/login", data={
                "username": "teammember@example.com", "password": PASSWORD})).status_code == 400
            assert (await client.post("/web-api/auth/reset-password", json={"token": token, "password": PASSWORD})).status_code == 200
            login = await client.post("/web-api/auth/login", data={"username": "teammember@example.com", "password": PASSWORD})
            assert login.status_code == 204 and "Secure" in login.headers["set-cookie"]
            assert (await client.get("/web-api/auth/me")).json()["is_verified"] is True
            assert (await client.patch("/web-api/account/profile", json={"major": "新闻传播"})).status_code == 200
            assert (await client.post("/web-api/auth/reset-password", json={"token": token, "password": "Replayed synthetic password"})).status_code == 400
            with pytest.raises(ValueError, match="已存在"):
                await issue_setup_link(settings, "teammember@example.com", display_name="重复开通")

            # HTTP mail requests remain generic and cannot expose an operator link.
            assert (await client.post("/web-api/auth/forgot-password", json={"email": "teammember@example.com"})).status_code == 202
            assert not settings.outbox.exists()
            replacement = await issue_setup_link(settings, "teammember@example.com")
            reset_token = token_from(replacement)
            assert (await client.post("/web-api/auth/reset-password", json={
                "token": reset_token, "password": "Replacement synthetic password"})).status_code == 200
            assert (await client.get("/web-api/auth/me")).status_code == 401
            assert (await client.post("/web-api/auth/login", data={
                "username": "teammember@example.com", "password": "Replacement synthetic password"})).status_code == 204
            assert (await client.get("/web-api/account/profile")).json()["major"] == "新闻传播"


@pytest.mark.parametrize("mode", ["open", "invite"])
def test_disabled_mail_requires_closed_registration(tmp_path, mode):
    with pytest.raises(ValueError, match="关闭公众注册"):
        AccountSettings(data_dir=tmp_path, registration_mode=mode, invite_code="synthetic-code", mail_backend="disabled")


@pytest.mark.asyncio
async def test_unknown_operator_reset_does_not_create_a_user(tmp_path):
    settings = closed_settings(tmp_path / "accounts")
    with pytest.raises(ValueError, match="未找到"):
        await issue_setup_link(settings, "missing@example.com")
    assert not list((settings.data_dir / "operator-links").glob("*.txt"))
