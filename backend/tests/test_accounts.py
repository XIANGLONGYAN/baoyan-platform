"""Behavioral tests exercise the real library, SQLite and private outbox."""
import asyncio
from dataclasses import replace
from email import policy
from email.parser import BytesParser
import os
from pathlib import Path
import re
import stat
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
import httpx
import pytest
from sqlalchemy import select, update, text

from baoyan.accounts import Accounts, AccountSettings, User
from baoyan.accounts import mail

PASSWORD = "Good password 123!"


@pytest.fixture
async def account_app(tmp_path):
    accounts = Accounts(AccountSettings(data_dir=tmp_path / "accounts"))
    app = FastAPI(lifespan=accounts.lifespan)
    app.include_router(accounts.router)
    async with accounts.lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            yield accounts, app, client


def mail_token(accounts, email, kind="verify-email"):
    for path in sorted(accounts.settings.outbox.glob("*.eml"), key=lambda item: item.stat().st_mtime_ns, reverse=True):
        message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        if message["To"] == email:
            url = re.search(r"https?://\S+", message.get_content()).group(0)
            if urlsplit(url).path == "/" + kind:
                assert not urlsplit(url).query
                return parse_qs(urlsplit(url).fragment)["token"][0]
    raise AssertionError("Expected mail not found")


async def register(client, email="person@example.com", **overrides):
    return await client.post("/web-api/auth/register", json={"email": email, "password": PASSWORD, "display_name": "同学", **overrides})


async def verified_login(accounts, client, email="person@example.com"):
    response = await register(client, email)
    assert response.status_code == 201, response.text
    token = mail_token(accounts, email)
    assert (await client.post("/web-api/auth/verify", json={"token": token})).status_code == 200
    response = await client.post("/web-api/auth/login", data={"username": email, "password": PASSWORD})
    assert response.status_code == 204, response.text
    return response


@pytest.mark.asyncio
async def test_registration_verification_login_logout_revokes_server_session(account_app):
    accounts, app, client = account_app
    response = await register(client, "Person@EXAMPLE.com")
    assert response.status_code == 201
    assert set(response.json()) == {"id", "email", "display_name", "is_verified"}
    assert response.json()["email"] == "person@example.com"
    assert not response.json()["is_verified"]
    assert "token" not in response.text
    assert (await client.get("/web-api/auth/me")).status_code == 401
    response = await client.post("/web-api/auth/login", data={"username": " PERSON@example.com ", "password": PASSWORD})
    assert response.json()["detail"] == "LOGIN_USER_NOT_VERIFIED"
    token = mail_token(accounts, "person@example.com")
    assert (await client.post("/web-api/auth/verify", json={"token": token})).status_code == 200
    assert (await client.post("/web-api/auth/verify", json={"token": token})).status_code == 400
    response = await client.post("/web-api/auth/login", data={"username": "Person@example.com", "password": PASSWORD})
    assert response.status_code == 204
    assert "HttpOnly" in response.headers["set-cookie"] and "SameSite=lax" in response.headers["set-cookie"]
    assert "Path=/web-api" in response.headers["set-cookie"]
    cookie = client.cookies.get("baoyan_session")
    assert (await client.get("/web-api/auth/me")).status_code == 200
    assert (await client.post("/web-api/auth/logout")).status_code == 204
    assert (await client.get("/web-api/auth/me", headers={"cookie": f"baoyan_session={cookie}"})).status_code == 401
    async with accounts.sessions() as session:
        user = (await session.execute(select(User))).scalar_one()
        assert user.hashed_password.startswith("$argon2id$")
        assert PASSWORD not in user.hashed_password


@pytest.mark.asyncio
async def test_profile_isolation_and_restart(account_app):
    accounts, app, alice = account_app
    await verified_login(accounts, alice, "alice@example.com")
    alice_id = (await alice.get("/web-api/auth/me")).json()["id"]
    cookie = alice.cookies.get("baoyan_session")
    response = await alice.patch("/web-api/account/profile", json={"display_name": " 小林 ", "major": " 社会学 ", "university": "某大学", "graduation_year": 2027, "target_direction": "社会研究", "bio": "资料由本人填写"})
    assert response.status_code == 200
    assert response.json()["major"] == "社会学"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as bob:
        await verified_login(accounts, bob, "bob@example.com")
        assert (await bob.get("/web-api/account/profile")).json()["major"] == ""
        assert (await bob.get(f"/web-api/account/profile/{alice_id}")).status_code == 404
        assert (await bob.patch("/web-api/account/profile", json={"id": alice_id})).status_code == 422
    await accounts.close()
    restarted = Accounts(accounts.settings)
    second_app = FastAPI(lifespan=restarted.lifespan)
    second_app.include_router(restarted.router)
    async with restarted.lifespan(second_app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=second_app), base_url="http://localhost", headers={"cookie": f"baoyan_session={cookie}"}) as client:
            assert (await client.get("/web-api/account/profile")).json()["major"] == "社会学"
            assert (await client.get("/web-api/auth/me")).json()["display_name"] == "小林"


@pytest.mark.asyncio
async def test_reset_single_use_revokes_all_sessions(account_app):
    accounts, app, client = account_app
    await verified_login(accounts, client)
    cookies = [client.cookies.get("baoyan_session")]
    await client.post("/web-api/auth/login", data={"username": "person@example.com", "password": PASSWORD})
    cookies.append(client.cookies.get("baoyan_session"))
    assert (await client.post("/web-api/auth/forgot-password", json={"email": "Person@EXAMPLE.com"})).status_code == 202
    token = mail_token(accounts, "person@example.com", "reset-password")
    new_password = "Different good password!"
    response = await client.post("/web-api/auth/reset-password", json={"token": token, "password": new_password})
    assert response.status_code == 200, response.text
    for cookie in cookies:
        assert (await client.get("/web-api/auth/me", headers={"cookie": f"baoyan_session={cookie}"})).status_code == 401
    assert (await client.post("/web-api/auth/reset-password", json={"token": token, "password": PASSWORD})).status_code == 400
    assert (await client.post("/web-api/auth/login", data={"username": "person@example.com", "password": PASSWORD})).status_code == 400
    assert (await client.post("/web-api/auth/login", data={"username": "person@example.com", "password": new_password})).status_code == 204


@pytest.mark.asyncio
async def test_untrusted_privileges_invalid_tokens_and_password_limits(account_app):
    accounts, app, client = account_app
    for field in ["is_superuser", "is_active", "is_verified", "id"]:
        assert (await register(client, **{field: True})).status_code == 422
    for password in ["short", "a" * 129]:
        assert (await register(client, password=password)).status_code == 422
    for path, body in [("verify", {"token": "bad"}), ("reset-password", {"token": "bad", "password": PASSWORD})]:
        assert (await client.post("/web-api/auth/" + path, json=body)).status_code == 400
    await verified_login(accounts, client)
    for payload in [{"email": "other@example.com"}, {"password": PASSWORD}, {"is_superuser": True}, {"display_name": " "}, {"display_name": None}, {"bio": "a" * 2001}, {"graduation_year": 1999}, {"graduation_year": True}]:
        assert (await client.patch("/web-api/account/profile", json=payload)).status_code == 422
    assert (await client.patch("/web-api/account/profile", json={"graduation_year": None})).status_code == 200
    assert (await register(client, "PERSON@example.com")).status_code == 400


@pytest.mark.asyncio
async def test_reset_bad_password_does_not_consume_token(account_app):
    accounts, app, client = account_app
    await verified_login(accounts, client)
    await client.post("/web-api/auth/forgot-password", json={"email": "person@example.com"})
    token = mail_token(accounts, "person@example.com", "reset-password")
    response = await client.post("/web-api/auth/reset-password", json={"token": token, "password": "short"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "RESET_PASSWORD_INVALID_PASSWORD"
    assert (await client.post("/web-api/auth/reset-password", json={"token": token, "password": "A stronger password"})).status_code == 200


@pytest.mark.asyncio
async def test_inactive_user_rejected(account_app):
    accounts, app, client = account_app
    await verified_login(accounts, client)
    async with accounts.sessions() as session:
        await session.execute(update(User).values(is_active=False))
        await session.commit()
    assert (await client.get("/web-api/auth/me")).status_code == 401
    assert (await client.post("/web-api/auth/login", data={"username": "person@example.com", "password": PASSWORD})).status_code == 400


@pytest.mark.asyncio
async def test_private_files_and_generic_mail_errors(account_app, monkeypatch, caplog):
    accounts, app, client = account_app
    await register(client)
    for path in [accounts.settings.database, accounts.settings.data_dir / "secret", *accounts.settings.outbox.glob("*.eml")]:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for path in [accounts.settings.data_dir, accounts.settings.outbox]:
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    def fail(*args):
        raise OSError("do not expose person@example.com or secret-token")
    monkeypatch.setattr(mail, "_send", fail)
    for path in ["request-verify-token", "forgot-password"]:
        known = await client.post("/web-api/auth/" + path, json={"email": "person@example.com"})
        unknown = await client.post("/web-api/auth/" + path, json={"email": "missing@example.com"})
        assert known.status_code == unknown.status_code == 202
        assert known.content == unknown.content
    assert "person@example.com" not in caplog.text and "secret-token" not in caplog.text


@pytest.mark.asyncio
async def test_invite_registration(tmp_path):
    accounts = Accounts(AccountSettings(data_dir=tmp_path, registration_mode="invite", invite_code="test-invite"))
    app = FastAPI(lifespan=accounts.lifespan)
    app.include_router(accounts.router)
    async with accounts.lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            assert (await client.get("/web-api/auth/config")).json() == {"registration_mode": "invite", "email_delivery": "local"}
            assert (await register(client)).json()["detail"] == "INVITE_CODE_INVALID"
            assert (await register(client, invite_code="wrong")).status_code == 400
            assert (await register(client, invite_code="test-invite")).status_code == 201


def test_production_configuration_requires_secure_mail(tmp_path):
    values = dict(data_dir=tmp_path, environment="production", public_origin="https://app.example.com", registration_mode="invite", invite_code="private-invite-code", secret="a" * 48, mail_backend="smtp", smtp_host="smtp.example.com", smtp_username="test", smtp_password="private", smtp_from="workbench@example.com")
    valid = AccountSettings(**values)
    public = AccountSettings(**{**values, "registration_mode": "open", "invite_code": None})
    assert public.registration_mode == "open"
    for override in [dict(secret=None), dict(mail_backend="local"), dict(registration_mode="open", mail_backend="disabled"), dict(invite_code="short"), dict(public_origin="http://app.example.com"), dict(public_origin="https://localhost"), dict(smtp_security="plain"), dict(smtp_username=None), dict(public_origin="https://example.com:99999"), dict(public_origin="https://@example.com")]:
        with pytest.raises(ValueError):
            AccountSettings(**{**values, **override})
    account = Accounts(valid)
    transport = account.users.authenticator.backends[0].transport
    assert transport.cookie_secure and transport.cookie_httponly
    assert "private-invite-code" not in repr(valid) and "smtp_password=" not in repr(valid) and "secret=" not in repr(valid)


@pytest.mark.asyncio
async def test_expired_session_and_unknown_schema_rejected(account_app, tmp_path):
    accounts, app, client = account_app
    await verified_login(accounts, client)
    async with accounts.sessions() as session:
        await session.execute(text("UPDATE accesstoken SET created_at='2000-01-01 00:00:00'"))
        await session.commit()
    assert (await client.get("/web-api/auth/me")).status_code == 401
    await accounts.close()
    import sqlite3
    with sqlite3.connect(accounts.settings.database) as database:
        database.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError, match="版本"):
        await accounts.init()


@pytest.mark.asyncio
async def test_symlink_private_files_rejected(tmp_path):
    target = tmp_path / "target"
    target.write_text("do not change")
    data = tmp_path / "accounts"
    data.mkdir()
    (data / "accounts.sqlite3").symlink_to(target)
    accounts = Accounts(AccountSettings(data_dir=data))
    with pytest.raises(ValueError, match="符号链接"):
        await accounts.init()
    assert target.read_text() == "do not change"
    await accounts.close()


@pytest.mark.asyncio
async def test_concurrent_reset_has_one_winner(account_app):
    accounts, app, client = account_app
    await verified_login(accounts, client)
    await client.post("/web-api/auth/forgot-password", json={"email": "person@example.com"})
    token = mail_token(accounts, "person@example.com", "reset-password")
    responses = await asyncio.gather(*[
        client.post("/web-api/auth/reset-password", json={"token": token, "password": f"Replacement password {index}"})
        for index in range(2)
    ])
    assert sorted(response.status_code for response in responses) == [200, 400]


@pytest.mark.asyncio
async def test_reset_rejects_inflight_login_with_stale_password(account_app):
    from baoyan.accounts import AccessToken, UserDatabase
    from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
    accounts, app, client = account_app
    await verified_login(accounts, client)
    # Preserve exactly the snapshot a login authenticated before a concurrent reset.
    async with accounts.sessions() as before:
        stale = (await before.execute(select(User))).scalar_one()
        old_hash = stale.hashed_password
        await client.post("/web-api/auth/forgot-password", json={"email": "person@example.com"})
        token = mail_token(accounts, "person@example.com", "reset-password")
        await client.post("/web-api/auth/reset-password", json={"token": token, "password": "Changed password after login"})
        assert stale.hashed_password == old_hash
        strategy_factory = accounts.users.authenticator.backends[0].get_strategy
        strategy = strategy_factory(SQLAlchemyAccessTokenDatabase(before, AccessToken))
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as error:
            await strategy.write_token(stale)
        assert error.value.status_code == 400
    async with accounts.sessions() as after:
        assert not (await after.execute(select(AccessToken))).all()


@pytest.mark.asyncio
async def test_tokens_expire_and_cannot_cross_purpose(account_app):
    import jwt
    accounts, app, client = account_app
    await register(client)
    verification = mail_token(accounts, "person@example.com")
    assert (await client.post("/web-api/auth/reset-password", json={"token": verification, "password": PASSWORD})).status_code == 400
    payload = jwt.decode(verification, options={"verify_signature": False})
    payload["exp"] = 1
    expired = jwt.encode(payload, accounts.secret, algorithm="HS256")
    assert (await client.post("/web-api/auth/verify", json={"token": expired})).status_code == 400
    assert (await client.post("/web-api/auth/verify", json={"token": verification})).status_code == 200
