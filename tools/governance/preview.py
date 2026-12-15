"""Serve a disposable, loopback-only workbench, or capture a reviewable PR gallery."""
from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
import getpass
import html
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
PAGES = (
    ("/", "首页", ".campus-cover"),
    ("/workspace", "工作台", ".workspace-inbox"),
    ("/profile", "我的资料", ".pb-identity"),
    ("/mentor-discovery", "匹配比较", ".discovery-form"),
    ("/research", "经验搜集", "h1"),
    ("/interview", "面试准备", "h1"),
    ("/applications", "申请进度", "h1"),
)
USERS = ("alpha@example.com", "beta@example.com")


def build(root, origin, password):
    from fastapi_users.password import PasswordHelper
    from baoyan.accounts import AccountSettings, User
    from baoyan.modules.xiaohongshu.settings import Settings
    from baoyan.web import create_web_app

    app = create_web_app(
        Settings(root / "data", secrets.token_urlsafe(32), collection_enabled=False),
        account_settings=AccountSettings(root / "accounts", public_origin=origin,
                                         registration_mode="closed", mail_backend="disabled"),
        frontend_dir=ROOT / "frontend/dist",
    )
    lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def with_examples(instance):
        async with lifespan(instance):
            async with instance.state.accounts.sessions() as session:
                for index, email in enumerate(USERS, 1):
                    session.add(User(id=uuid4(), email=email, display_name=f"示例同学 {index}",
                                     hashed_password=PasswordHelper().hash(password),
                                     is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            yield

    app.router.lifespan_context = with_examples
    return app


def isolate(root, port):
    # This runs in a standalone process. Never reuse the operator's application settings.
    for key in list(os.environ):
        if key.startswith(("BAOYAN_", "XHS_", "ACCOUNT_", "MENTOR_", "MODEL_", "DEEPSEEK_",
                           "OPENAI_", "WECHAT_", "YANLUAI_", "ZHIHU_")) and key != "BAOYAN_CHROMIUM_EXECUTABLE":
            del os.environ[key]
    os.environ.update(XHS_APP_DATA_DIR=str(root / "data"), BAOYAN_MESSAGE_DB=str(root / "messages.sqlite3"),
                      MENTOR_LIBRARY_DIR=str(root / "mentor-library"), PROFILE_AI_ENABLED="0")

    def guard(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple):
            host, target_port = args[1][:2]
            if target_port != port or not ipaddress.ip_address(host).is_loopback:
                raise PermissionError("External integrations are disabled in this preview")

    sys.addaudithook(guard)


def capture(origin, password, folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    header = {"Origin": origin, "X-Workspace-Client": "web"}
    shots = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                     chromium_sandbox=sys.platform.startswith("linux"))
        for width, height in ((1440, 900), (390, 844)):
            ctx = browser.new_context(locale="zh-CN", viewport={"width": width, "height": height},
                                      reduced_motion="reduce")
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/")
                      else route.abort())
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def login(email):
                response = ctx.request.post(origin + "/web-api/auth/login", headers=header,
                                            form={"username": email, "password": password})
                assert response.status == 204
                return ctx.request.get(origin + "/web-api/auth/me", headers=header).json()["id"]

            owner = login(USERS[0])
            for index, (path, label, selector) in enumerate(PAGES):
                page.goto(origin + path, wait_until="domcontentloaded")
                page.locator(selector).first.wait_for()
                page.evaluate("document.fonts.ready")
                page.evaluate("Promise.all([...document.images].filter(i=>i.loading!=='lazy').map(i=>i.decode()))")
                assert page.url.split("?")[0] == origin + path and not errors, (path, errors)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), path
                filename = f"{index}-{width}.jpg"
                page.screenshot(path=folder / filename, quality=88, animations="disabled")
                shots.append((index, width, label, filename))

            # Exercise a real write, persistence across requests, and account isolation.
            auth = {**header, "X-Workspace-User": owner}
            checkin = origin + "/web-api/daily-checkin"
            assert ctx.request.post(checkin, headers=auth).json()["card"]
            assert ctx.request.get(checkin + "/today", headers=auth).json()["card"]
            assert ctx.request.post(origin + "/web-api/auth/logout", headers=header).ok
            other = login(USERS[1])
            assert owner != other
            assert ctx.request.get(checkin + "/today", headers={**header, "X-Workspace-User": other}).json()["card"] is None
            ctx.close()
        browser.close()
    blocks = "".join(f'<figure><figcaption>{html.escape(label)} · {width}px</figcaption>'
                     f'<a href="{file}"><img loading="lazy" src="{file}" alt="{label}"></a></figure>'
                     for _, width, label, file in sorted(shots, key=lambda row: (row[0], -row[1])))
    (folder / "index.html").write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>研路 AI · 本次构建</title><style>body{font:16px system-ui;color:#203d34;background:#faf9f4;'
        'max-width:1500px;margin:auto;padding:2vw}main{display:grid;grid-template-columns:3.46fr 1fr;gap:2vw}'
        'figure{margin:0}figcaption{margin:.6em 0}img{width:100%;border:1px solid #ccc}code{overflow-wrap:anywhere}'
        '@media(max-width:750px){main{grid-template-columns:1fr}}</style><h1>研路 AI · 页面验收</h1>'
        f'<p>合成账号 · 本地 API 与临时数据库 · 外部服务关闭</p><code>{revision}</code><main>{blocks}</main></html>',
        encoding="utf8",
    )
    print(f"Verified {len(shots)} views and two isolated accounts at {revision}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("Build frontend first")
    if not 0 <= args.port <= 65535:
        parser.error("Invalid port")
    password = secrets.token_urlsafe(20) if args.capture else getpass.getpass("为本次合成账号设置临时密码（至少 12 位） ")
    if len(password) < 12:
        parser.error("Use at least 12 characters")
    with tempfile.TemporaryDirectory(prefix="yanlu-preview-") as temp, socket.socket() as listener:
        listener.bind(("127.0.0.1", args.port))
        port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        root = Path(temp)
        isolate(root, port)
        import uvicorn

        app = build(root, origin, password)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        if not args.capture:
            print(f"独立测试站 {origin} · 合成账号 {' / '.join(USERS)} · 停止后清空数据")
            server.run(sockets=[listener])
            return
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            until = time.monotonic() + 45
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("Preview startup failed")
                time.sleep(.05)
            capture(origin, password, args.capture)
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            if thread.is_alive():
                raise RuntimeError("Preview shutdown failed")


if __name__ == "__main__":
    main()
