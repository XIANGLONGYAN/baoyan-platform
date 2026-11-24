"""A page confirmed for one account must not save into another account signed in from a second tab."""
import asyncio
import gc
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = ROOT / "var/session-switch-proof"
DRAFT = "甲同学尚未保存的私人简介"
# The other tab's sign-in cannot reach this tab (e.g. storage is blocked or full).
BLOCK_NOTIFICATION = """(() => {
  const setItem = Storage.prototype.setItem;
  Storage.prototype.setItem = function (key, value) {
    if (this === window.localStorage && key === 'baoyan.auth-change') throw new DOMException('blocked', 'QuotaExceededError');
    return setItem.call(this, key, value);
  };
  window.__authChanges = 0;
  addEventListener('storage', event => { if (event.key === 'baoyan.auth-change') window.__authChanges++; });
})();"""
LOGIN = """async ([email, password]) => (await fetch('/web-api/auth/login', {
  method: 'POST', credentials: 'same-origin', headers: {'X-Workspace-Client': 'web'},
  body: new URLSearchParams({username: email, password}),
})).status"""
NOTIFY = """() => { try { localStorage.setItem('baoyan.auth-change', crypto.randomUUID()); return 'sent'; } catch { return 'failed'; } }"""


class MeGate:
    """Hold or fail the next /auth/me check, so the test can act while this tab still shows the old account."""
    def __init__(self, app):
        self.app = app
        self.mode = None
        self.arrived = threading.Event()
        self.release = threading.Event()

    def arm(self, mode):
        self.arrived.clear()
        self.release.clear()
        self.mode = mode

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/web-api/auth/me" or self.mode is None:
            return await self.app(scope, receive, send)
        mode, self.mode = self.mode, None
        self.arrived.set()
        if mode == "hold":
            # By the time this is released the page has abandoned the check; answer without the app.
            await asyncio.to_thread(self.release.wait, 30)
        await send({"type": "http.response.start", "status": 500 if mode == "fail" else 503,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"detail":"UNAVAILABLE"}'})


def profile(client):
    return client.get("/web-api/account/profile", headers=test_web.HEADERS).json()


def verify(context, origin, gate, first, second, recheck):
    """recheck: 'pending' keeps /auth/me unanswered while saving; 'failed' answers it with 500 first."""
    page = context.pages[0] if context.pages else context.new_page()
    other = context.new_page()
    assert other.goto(origin + "/login").ok and other.evaluate(LOGIN, [first["email"], test_web.PASSWORD]) == 204
    page.bring_to_front()
    page.goto(origin + "/profile")
    chip = page.locator(".account-chip")
    expect(chip).to_have_attribute("aria-label", f"个人资料：{first['name']}")
    bio = page.locator("#profile-bio")
    expect(bio).to_have_value(first["bio"])
    bio.fill(DRAFT)
    expect(page.get_by_text("有尚未保存的修改")).to_be_visible()

    # Another tab signs in as the second account; its notification to this tab fails.
    assert other.evaluate(LOGIN, [second["email"], test_web.PASSWORD]) == 204
    assert other.evaluate(NOTIFY) == "failed"
    before = profile(second["client"]), profile(first["client"])
    gate.arm("hold" if recheck == "pending" else "fail")
    try:
        if recheck == "pending":
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert gate.arrived.wait(10)
        else:
            with page.expect_response(lambda r: r.url.endswith("/web-api/auth/me")) as checked:
                page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert checked.value.status == 500
        # The old account's form is still on screen and can be submitted.
        expect(page.locator("#main-content")).to_be_visible()
        expect(chip).to_have_attribute("aria-label", f"个人资料：{first['name']}")
        expect(bio).to_have_value(DRAFT)
        page.screenshot(path=PROOF / f"{recheck}-before-save.png")
        with page.expect_response(lambda r: r.url.endswith("/web-api/account/profile") and r.request.method == "PATCH") as saved:
            page.get_by_role("button", name="保存个人资料").click()
        assert saved.value.request.headers.get("x-workspace-user") == first["id"]
        assert saved.value.status == 409 and saved.value.json()["detail"]["code"] == "SESSION_CHANGED"
        assert (profile(second["client"]), profile(first["client"])) == before

        # The page drops the old account and remounts under the one the server confirms.
        expect(chip).to_have_attribute("aria-label", f"个人资料：{second['name']}", timeout=10000)
        expect(bio).to_have_value(second["bio"])
        expect(page.locator("#profile-name")).to_have_value(second["name"])
        visible = page.evaluate("""() => [document.body.innerText,
            ...[...document.querySelectorAll('input, textarea')].map(field => field.value)].join('\\n')""")
        assert not any(text in visible for text in (DRAFT, first["name"], first["bio"], first["email"]))
        assert page.evaluate("window.__authChanges") == 0
        page.screenshot(path=PROOF / f"{recheck}-after-save.png")
    finally:
        gate.release.set()
    assert (profile(second["client"]), profile(first["client"])) == before
    other.close()
    return dict(recheck=recheck, save_status=saved.value.status, second_unchanged=True, remounted_as_second=True)


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root/"data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root/"accounts", public_origin=origin),
                             frontend_dir=ROOT/"frontend/dist", enqueue=lambda _: None, notice_enqueue=lambda _: None)
        gate = MeGate(app)
        server = uvicorn.Server(uvicorn.Config(gate, log_level="warning", access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with patch.object(test_web, "HEADERS", {"Origin": origin, "X-Workspace-Client": "web"}):
            worker.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with (httpx.Client(base_url=origin, trust_env=False) as one, httpx.Client(base_url=origin, trust_env=False) as two,
                      sync_playwright() as pw):
                    accounts = []
                    for client, email, name, bio in [(one, "first@example.org", "甲同学", "甲同学的已保存简介"),
                                                     (two, "second@example.org", "乙同学", "乙同学的已保存简介")]:
                        user = test_web.signup(client, root/"accounts", email)
                        assert client.patch("/web-api/account/profile", headers=test_web.HEADERS,
                                            json={"display_name": name, "bio": bio}).status_code == 200
                        accounts.append(dict(client=client, id=user["id"], email=email, name=name, bio=bio))
                    browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                                 chromium_sandbox=sys.platform.startswith("linux"))
                    with browser.new_context(viewport={"width": 1440, "height": 940}) as context:
                        context.add_init_script(BLOCK_NOTIFICATION)
                        for recheck in ("pending", "failed"):
                            report["checks"].append(verify(context, origin, gate, *accounts, recheck))
                    browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive()
                # Release reference cycles holding SQLite handles before Windows removes the fixture.
                gc.collect()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    commits = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, text=True).split()
    report = dict(checkout=commits[0], parents=commits[1:], checks=[], status="failed",
                  scope="Built application, real accounts API and SQLite; /auth/me is held or failed once by the test.")
    try:
        main()
        report["status"] = "passed"
    finally:
        (PROOF/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(report, flush=True)
