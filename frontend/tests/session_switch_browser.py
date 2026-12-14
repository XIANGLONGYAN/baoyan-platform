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
from uuid import uuid4

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

# Allow lazy modules and account reads to settle on shared development and CI hosts.
expect.set_options(timeout=20000)

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = Path(os.getenv("BAOYAN_UI_PROOF_ROOT", str(ROOT/"var"))) / "session-switch-proof"
DRAFT = "甲同学尚未保存的姓名草稿"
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
# Hold the next file hash until the test releases it, so the account can change while a resume is being prepared.
HOLD_HASH = """(() => {
  const digest = SubtleCrypto.prototype.digest;
  window.__hashHeld = 0;
  SubtleCrypto.prototype.digest = function (...args) {
    if (!window.__holdHash) return digest.apply(this, args);
    window.__hashHeld++;
    return new Promise((resolve, reject) => { window.__releaseHash = () => digest.apply(this, args).then(resolve, reject); });
  };
})();"""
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


def stored(account):
    """Everything this test could write for one account: account profile, confirmed revisions and the latest content."""
    client = account["client"]
    status = client.get("/web-api/profile-intake", headers=test_web.HEADERS).json()
    latest = status["latest"]
    return (client.get("/web-api/account/profile", headers=test_web.HEADERS).json(),
            [r["profile_revision"] for r in status["revisions"]],
            latest["profile_revision"], latest["profile_hash"], latest["student_profile"])


def materials(account):
    client = account["client"]
    files = client.get("/web-api/materials/files", headers=test_web.HEADERS).json()
    current = client.get("/web-api/materials/current-resume", headers=test_web.HEADERS).json()
    return sorted((f["id"], f["filename"], f["current_resume"]) for f in files), current and current["id"]


def shown(page):
    return page.evaluate("""() => [document.body.innerText,
        ...[...document.querySelectorAll('input, textarea, select')].map(field => field.value)].join('\\n')""")


def verify(context, origin, gate, first, second, recheck):
    """recheck: 'pending' keeps /auth/me unanswered while saving; 'failed' answers it with 500 first."""
    page = context.pages[0] if context.pages else context.new_page()
    other = context.new_page()
    assert other.goto(origin + "/login").ok and other.evaluate(LOGIN, [first["email"], test_web.PASSWORD]) == 204
    page.bring_to_front()
    page.goto(origin + "/profile")
    chip = page.locator(".account-chip")
    expect(chip).to_have_attribute("aria-label", f"账号：{first['name']}")
    expect(page.locator(".pb-head")).to_contain_text(first["school"])
    page.get_by_role("button", name="编辑基本情况").click()
    basic = page.get_by_role("dialog", name="基本情况", exact=True)
    name_field = basic.get_by_label("姓名", exact=True)
    expect(name_field).to_have_value(first["name"])
    name_field.fill(DRAFT)
    expect(name_field).to_have_value(DRAFT)

    # Another tab signs in as the second account; its notification to this tab fails.
    assert other.evaluate(LOGIN, [second["email"], test_web.PASSWORD]) == 204
    assert other.evaluate(NOTIFY) == "failed"
    before = stored(second), stored(first)
    gate.arm("hold" if recheck == "pending" else "fail")
    try:
        if recheck == "pending":
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert gate.arrived.wait(10)
        else:
            with page.expect_response(lambda r: r.url.endswith("/web-api/auth/me")) as checked:
                page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert checked.value.status == 500
        # The old account's 基本情况 form is still on screen and can be submitted.
        expect(page.locator("#main-content")).to_be_visible()
        expect(chip).to_have_attribute("aria-label", f"账号：{first['name']}")
        expect(name_field).to_have_value(DRAFT)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=PROOF / f"{page.viewport_size['width']}-{recheck}-before-save.png")
        with page.expect_response(lambda r: r.url.endswith("/web-api/profile-intake/basic") and r.request.method == "PUT") as saved:
            basic.get_by_role("button", name="保存", exact=True).click()
        assert saved.value.request.headers.get("x-workspace-user") == first["id"]
        assert saved.value.status == 409 and saved.value.json()["detail"]["code"] == "SESSION_CHANGED"
        assert (stored(second), stored(first)) == before

        # The page drops the old account and remounts under the one the server confirms.
        expect(chip).to_have_attribute("aria-label", f"账号：{second['name']}", timeout=10000)
        expect(page.get_by_role("heading", level=1)).to_have_text("个人画像")
        expect(page.locator(".pb-head")).to_contain_text(second["name"])
        expect(page.locator(".pb-head")).to_contain_text(second["school"])
        expect(page.locator(".pb-head")).to_contain_text(second["major"])
        leaked = (DRAFT, first["name"], first["school"], first["major"], first["email"])
        assert not any(text in shown(page) for text in leaked)
        # A form opened now starts from the second account's stored values, not the old draft.
        page.get_by_role("button", name="编辑基本情况").click()
        expect(basic.get_by_label("姓名", exact=True)).to_have_value(second["name"])
        assert not any(text in shown(page) for text in leaked)
        assert page.evaluate("window.__authChanges") == 0
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=PROOF / f"{page.viewport_size['width']}-{recheck}-after-save.png")
        basic.get_by_role("button", name="取消", exact=True).click()
    finally:
        gate.release.set()
    assert (stored(second), stored(first)) == before
    other.close()
    return dict(recheck=recheck, save_status=saved.value.status, both_accounts_unchanged=True, remounted_as_second=True)


def verify_folder_upload(context, origin, first, second):
    """A delayed upload from the unified page stays pinned to its original account."""
    page, other = context.pages[0], context.new_page()
    assert other.goto(origin + '/login').ok and other.evaluate(LOGIN, [first['email'], test_web.PASSWORD]) == 204
    page.goto(origin + '/materials')
    expect(page.locator('.account-chip')).to_have_attribute('aria-label', f"账号：{first['name']}")
    before = materials(second), materials(first)
    held = []
    def hold(route):
        if route.request.method == 'POST': held.append(route)
        else: route.continue_()
    page.route('**/web-api/materials/files', hold)
    page.get_by_label('上传材料文件').set_input_files({'name': 'private.txt', 'mimeType': 'text/plain', 'buffer': b'private account file'})
    for _ in range(100):
        if held: break
        page.wait_for_timeout(50)
    assert held and held[0].request.headers['x-workspace-user'] == first['id']
    assert other.evaluate(LOGIN, [second['email'], test_web.PASSWORD]) == 204
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator('.account-chip')).to_have_attribute('aria-label', f"账号：{second['name']}")
    for route in held:
        try: route.continue_()
        except Exception: pass  # The identity boundary may already have aborted the fetch.
    page.unroute('**/web-api/materials/files', hold)
    page.wait_for_timeout(500)
    assert (materials(second), materials(first)) == before
    assert 'private.txt' not in shown(page)
    other.close()
    return dict(resume_path='files', upload_pinned_to_original_owner=True, both_accounts_unchanged=True)


def verify_resume(context, origin, first, second, path):
    """A resume chosen by the first account must not reach the second when this tab switches while the file is hashed."""
    if path == "files": return verify_folder_upload(context, origin, first, second)
    page = context.pages[0]
    other = context.new_page()
    assert other.goto(origin + "/login").ok and other.evaluate(LOGIN, [first["email"], test_web.PASSWORD]) == 204
    page.bring_to_front()
    page.goto(origin + {"profile": "/profile", "files": "/files", "questionnaire": "/application-profile"}[path])
    if path == "files":
        page.get_by_role("link", name="简历", exact=True).click()
    chip = page.locator(".account-chip")
    expect(chip).to_have_attribute("aria-label", f"账号：{first['name']}")
    before = materials(second), materials(first)
    private = {"name": f"{first['name']}的私人简历.txt", "mimeType": "text/plain", "buffer": f"{first['name']}的私人简历内容".encode()}
    page.evaluate("window.__holdHash = true; window.__hashHeld = 0")
    if path in ("profile", "files"):
        resume = page.locator(".pb-current-resume" if path == "profile" else ".pb-resume")
        expect(resume).to_contain_text(first["resume"])
        with page.expect_file_chooser() as chooser:
            resume.get_by_role("button", name="替换", exact=True).click()
        chooser.value.set_files(private)
    else:
        frame = page.locator("iframe.original-questionnaire-frame").element_handle().content_frame()
        frame.wait_for_function("() => typeof window.__workspaceCall === 'function'")
        # The account's existing resume is reused by default; explicitly replace it for this delayed upload.
        with page.expect_file_chooser() as chooser:
            frame.get_by_role("button", name="替换", exact=True).click()
        chooser.value.set_files(private)
    page.wait_for_function("window.__hashHeld > 0")

    # Another tab signs in as the second account, and this tab learns it before the hash finishes.
    assert other.evaluate(LOGIN, [second["email"], test_web.PASSWORD]) == 204
    with page.expect_response(lambda r: r.url.endswith("/web-api/auth/me")) as checked:
        page.evaluate("window.dispatchEvent(new Event('focus'))")
    assert checked.value.status == 200
    expect(chip).to_have_attribute("aria-label", f"账号：{second['name']}", timeout=10000)
    writes = []
    page.on("request", lambda r: writes.append((r.method, r.url)) if "/web-api/materials/" in r.url and r.method != "GET" else None)
    page.evaluate("window.__holdHash = false; window.__releaseHash()")
    page.wait_for_timeout(2000)
    assert not writes, writes
    assert (materials(second), materials(first)) == before
    if path in ("profile", "files"):
        expect(page.locator(".pb-current-resume" if path == "profile" else ".pb-resume")).to_contain_text(second["resume"])
    assert not any(text in shown(page) for text in (private["name"], first["name"], first["resume"], first["email"]))
    page.screenshot(path=PROOF / f"{page.viewport_size['width']}-resume-{path}-after-switch.png")
    other.close()
    return dict(resume_path=path, writes_after_switch=len(writes), both_accounts_unchanged=True)


def verify_ppt(context, origin, gate, first, second):
    """PPT saves sent by a stale tab use its original identity and cannot edit either account."""
    page, other = context.pages[0], context.new_page()
    assert other.goto(origin + "/login").ok and other.evaluate(LOGIN, [first["email"], test_web.PASSWORD]) == 204
    created = first["client"].post("/web-api/materials/ppt", headers=test_web.HEADERS,
                                   json={"request_id": str(uuid4()), "title": "甲同学的私人演示稿"})
    assert created.status_code == 201, created.text
    document = created.json()
    page.bring_to_front()
    page.goto(origin + "/materials?document=" + document["id"])
    expect(page.locator(".account-chip")).to_have_attribute("aria-label", f"账号：{first['name']}")
    page.get_by_role("button", name="手动修改", exact=True).click()
    page.wait_for_load_state("networkidle")
    # A temporarily unavailable preview lets the debounced save be the first stale write.
    page.route("**/web-api/materials/ppt/render", lambda route: route.abort())
    assert other.evaluate(LOGIN, [second["email"], test_web.PASSWORD]) == 204
    assert other.evaluate(NOTIFY) == "failed"
    before = tuple(account["client"].get("/web-api/materials/documents", headers=test_web.HEADERS).json() for account in (first, second))
    gate.arm("hold")
    try:
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        assert gate.arrived.wait(10)
        with page.expect_response(lambda response: response.url.endswith("/web-api/materials/ppt/" + document["id"]) and response.request.method == "PUT") as saved:
            page.get_by_label("标题", exact=True).fill("甲同学未保存的私人幻灯片")
        assert saved.value.status == 409 and saved.value.json()["detail"]["code"] == "SESSION_CHANGED"
        assert saved.value.request.headers["x-workspace-user"] == first["id"]
        expect(page.locator(".account-chip")).to_have_attribute("aria-label", f"账号：{second['name']}", timeout=10000)
        assert not any(text in shown(page) for text in ("甲同学的私人演示稿", "甲同学未保存的私人幻灯片"))
        assert page.evaluate("Object.keys(sessionStorage).filter(key => key.startsWith('baoyan.ppt-draft.') || key.startsWith('baoyan.material-draft.')).length") == 0
        after = tuple(account["client"].get("/web-api/materials/documents", headers=test_web.HEADERS).json() for account in (first, second))
        assert before == after
        assert first["client"].get("/web-api/materials/documents/" + document["id"], headers=test_web.HEADERS).json() == document
        page.screenshot(path=PROOF / "ppt-after-switch.png")
    finally:
        gate.release.set()
        page.unroute("**/web-api/materials/ppt/render")
        other.close()
    return dict(ppt_save_status=saved.value.status, both_accounts_unchanged=True, old_draft_cleared=True)


def verify_smart(context, origin, gate, first, second):
    """A text editor keeps the starting identity and removes its restored draft after switching."""
    page, other = context.pages[0], context.new_page()
    assert other.goto(origin + "/login").ok and other.evaluate(LOGIN, [first["email"], test_web.PASSWORD]) == 204
    created = first["client"].post("/web-api/materials/documents", headers=test_web.HEADERS,
        json={"kind":"custom", "title":"甲同学的私人文字材料", "body":"甲同学的已保存正文"})
    assert created.status_code == 201
    document = created.json()
    page.bring_to_front()
    page.goto(origin + "/materials?document=" + document["id"])
    expect(page.locator(".account-chip")).to_have_attribute("aria-label", f"账号：{first['name']}")
    page.get_by_role("button",name="手动修改",exact=True).click()
    page.get_by_label("正文", exact=True).fill("甲同学未保存的私人正文")
    page.reload()
    page.get_by_role("button",name="手动修改",exact=True).click()
    expect(page.get_by_label("正文",exact=True)).to_have_value("甲同学未保存的私人正文")
    expect(page.get_by_label("保存状态")).to_have_text("已保存")
    document = first["client"].get("/web-api/materials/documents/"+document["id"],headers=test_web.HEADERS).json()
    assert other.evaluate(LOGIN, [second["email"], test_web.PASSWORD]) == 204
    assert other.evaluate(NOTIFY) == "failed"
    before = tuple(account["client"].get("/web-api/materials/documents", headers=test_web.HEADERS).json() for account in (first,second))
    gate.arm("hold")
    try:
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        assert gate.arrived.wait(10)
        with page.expect_response(lambda r:r.url.endswith("/web-api/materials/documents/"+document["id"]) and r.request.method=="PATCH") as saved:
            page.get_by_label("正文",exact=True).fill("甲同学未保存的私人正文，再次编辑")
        assert saved.value.status==409 and saved.value.json()["detail"]["code"]=="SESSION_CHANGED"
        assert saved.value.request.headers["x-workspace-user"]==first["id"]
        expect(page.locator(".account-chip")).to_have_attribute("aria-label",f"账号：{second['name']}",timeout=10000)
        assert not any(text in shown(page) for text in ("甲同学的私人文字材料","甲同学未保存的私人正文"))
        assert page.evaluate("Object.keys(sessionStorage).filter(key=>key.startsWith('baoyan.material-draft.')).length")==0
        after=tuple(account["client"].get("/web-api/materials/documents",headers=test_web.HEADERS).json() for account in (first,second))
        assert before==after
        assert first["client"].get("/web-api/materials/documents/"+document["id"],headers=test_web.HEADERS).json()==document
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=PROOF/f"smart-{page.viewport_size['width']}-after-switch.png")
    finally:
        gate.release.set();other.close()
    return dict(smart_save_status=saved.value.status,both_accounts_unchanged=True,restored_draft_cleared=True)


def main():
    expect.set_options(timeout=30000)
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
                for _ in range(2400):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with (httpx.Client(base_url=origin, trust_env=False, timeout=120, limits=httpx.Limits(max_keepalive_connections=0)) as one, httpx.Client(base_url=origin, trust_env=False, timeout=120, limits=httpx.Limits(max_keepalive_connections=0)) as two,
                      sync_playwright() as pw):
                    browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                                 chromium_sandbox=sys.platform.startswith("linux"))
                    for width in (1440, 390):
                        # Fresh synthetic accounts per viewport stay below the real login budget.
                        accounts = []
                        for client, email, name, prefix in [(one, f"first-{width}@example.org", "甲同学", "甲同学"),
                                                            (two, f"second-{width}@example.org", "乙同学", "乙同学")]:
                            user = test_web.signup(client, root/"accounts", email)
                            assert client.patch("/web-api/account/profile", headers=test_web.HEADERS,
                                                json={"display_name": name}).status_code == 200
                            account = dict(client=client, id=user["id"], email=email, name=name,
                                           school=f"{prefix}的已保存院校", major=f"{prefix}的已保存专业")
                            # A confirmed 个人资料 the 基本情况 tile shows and edits.
                            assert client.post("/web-api/profile-intake/confirm", headers=test_web.HEADERS, json=dict(
                                student_profile={"background": {"school": account["school"], "major": account["major"]}},
                                expected_revision=0, request_id=str(uuid4()), confirmed=True, data_processing_consent=True,
                                allow_incomplete=True, contact={"name": name, "phone": "", "email": ""})).status_code == 200
                            account["resume"] = f"{prefix}的已保存简历.txt"
                            assert client.post("/web-api/materials/files", headers=test_web.HEADERS, data={"current_resume": "true"},
                                               files={"file": (account["resume"], f"{prefix}的简历内容".encode(), "text/plain")}).status_code == 201
                            accounts.append(account)
                        with browser.new_context(viewport={"width": width, "height": 940}) as context:
                            context.set_default_navigation_timeout(120000)
                            context.add_init_script(BLOCK_NOTIFICATION)
                            context.add_init_script(HOLD_HASH)
                            for recheck in ("pending", "failed"):
                                report["checks"].append(verify(context, origin, gate, *accounts, recheck))
                            for path in ("profile", "files", "questionnaire"):
                                report["checks"].append(verify_resume(context, origin, *accounts, path))
                            report["checks"].append(verify_ppt(context, origin, gate, *accounts))
                            report["checks"].append(verify_smart(context, origin, gate, *accounts))

                    browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=30)
                assert not worker.is_alive()
                # Release reference cycles holding SQLite handles before Windows removes the fixture.
                gc.collect()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    commits = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, text=True).split()
    report = dict(checkout=commits[0], parents=commits[1:], checks=[], status="failed",
                  scope="Built application, real accounts and 个人资料 API with SQLite; /auth/me is held or failed once by the test.")
    try:
        main()
        report["status"] = "passed"
    finally:
        (PROOF/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(report, flush=True)
