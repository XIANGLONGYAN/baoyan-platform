"""Exercise source invitations in the production UI with two authenticated accounts."""
import asyncio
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
from baoyan.modules.information_search import api, official
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = ROOT / "var/source-invite-proof"
URL = "https://me.sjtu.edu.cn/YanJS/mainnotice/7524.html"
TITLE = "示例夏令营通知"
PUBLISHER = "示例保研资讯"


async def official_read(url):
    assert url == URL
    return {"url": URL, "title": TITLE, "text": "上海交通大学机械与动力工程学院夏令营报名通知。请查看申请要求。"}, "official_reader"


async def wechat_search(_query):
    return WeChatResults(items=[
        WeChatHit(title=TITLE, url="https://mp.weixin.qq.com/s/invitefixture",
                  publisher=PUBLISHER, follow_account="biz:fixture01", bucket="selected",
                  read_status="readable", excerpt="夏令营通知"),
        WeChatHit(title="未核验的夏令营线索", url="https://mp.weixin.qq.com/s/unknownfixture",
                  read_status="readable", excerpt="夏令营线索"),
    ])


def use_account(context, client):
    context.clear_cookies()
    context.add_cookies([dict(name=c.name, value=c.value, domain="127.0.0.1", path="/")
                         for c in client.cookies.jar])


class ConfirmationGate:
    """Hold one successful HTTP response after the actual handler has committed."""
    def __init__(self, app):
        self.app = app
        self.armed = threading.Event()
        self.committed = threading.Event()
        self.release = threading.Event()
        self.finished = threading.Event()

    def arm(self):
        self.committed.clear()
        self.release.clear()
        self.finished.clear()
        self.armed.set()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].endswith("/confirm") or not self.armed.is_set():
            return await self.app(scope, receive, send)
        self.armed.clear()

        async def delayed(message):
            if message["type"] == "http.response.start":
                assert message["status"] == 204
                self.committed.set()
                assert await asyncio.to_thread(self.release.wait, 30)
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                self.finished.set()

        await self.app(scope, receive, delayed)


def verify(browser, width, origin, primary, other, gate):
    def subscriptions(client):
        return (client.get("/web-api/notices/following",headers=test_web.HEADERS).json()["targets"],
                client.get("/web-api/information-search/follows",headers=test_web.HEADERS).json()["follows"])

    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        page = context.new_page()
        page.goto(origin + "/research/unified")
        confirms = []
        page.on("request", lambda r: confirms.append(r.url) if r.url.endswith("/confirm") else None)

        def search(term, channel):
            page.locator("textarea").first.fill(term)
            page.locator("select").first.select_option(channel)
            submit = page.get_by_role("button", name="开始跨来源检索")
            with page.expect_response(lambda r: r.url.endswith("/topic-plan")) as planned:
                submit.click()
            assert planned.value.status == 200
            expect(submit).to_be_enabled(timeout=20000)

        def button(label):
            return page.get_by_role("button", name=label, exact=True).first

        search(URL, "official")
        button("跟踪该院系公告").click()
        expect(button("确认加入公告跟踪")).to_be_visible()
        button("跳过").click()
        page.reload()
        assert subscriptions(primary) == ([], []) and not confirms
        search(URL, "official")
        button("跟踪该院系公告").click()
        use_account(context, other)
        with page.expect_response(lambda r: r.url.endswith("/confirm")) as refused:
            button("确认加入公告跟踪").click()
        assert refused.value.status == 404
        assert subscriptions(other) == subscriptions(primary) == ([], [])
        use_account(context, primary)
        page.reload()
        search(URL, "official")
        button("跟踪该院系公告").click()
        gate.arm()
        button("确认加入公告跟踪").click()
        assert gate.committed.wait(10)
        try:
            assert len(subscriptions(primary)[0]) == 1 and subscriptions(other) == ([], [])
            # Another tab changes the shared session. The mounted page must adopt its new owner.
            use_account(context, other)
            with page.expect_response(lambda r: r.url.endswith("/auth/me")) as switched:
                page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert switched.value.json()["email"] == f"other-{width}@example.org"
            search(URL, "official")
            expect(button("跟踪该院系公告")).to_be_visible()
        finally:
            gate.release.set()
        assert gate.finished.wait(10)
        expect(page.get_by_role("link", name="已关注 · 查看公告跟踪")).to_have_count(0)
        expect(button("跟踪该院系公告")).to_be_visible()
        assert subscriptions(other) == ([], [])
        page.screenshot(path=PROOF/f"inflight-switch-{width}.png")
        use_account(context, primary)
        page.reload()
        search(URL, "official")
        page.get_by_role("link", name="已关注 · 查看公告跟踪").first.click()
        expect(page).to_have_url(origin + "/notices#following-title")
        section = page.get_by_role("region", name="关注高校与学院")
        expect(section.get_by_label("高校", exact=True)).to_have_count(1)
        expect(section.get_by_label("高校", exact=True)).to_have_value("上海交通大学")
        expect(section.get_by_label("学院", exact=True)).to_have_count(1)
        expect(section.get_by_label("学院", exact=True)).to_have_value("机械与动力工程学院")
        section.get_by_role("checkbox", name="启用后台每日检查").uncheck()
        with page.expect_response(lambda r: r.url.endswith("/notices/following") and r.request.method == "PUT") as saved:
            section.get_by_role("button", name="保存关注设置").click()
        assert saved.value.status == 200
        page.reload()
        expect(section.get_by_label("学院", exact=True)).to_have_count(1)
        expect(section.get_by_label("学院", exact=True)).to_have_value("机械与动力工程学院")
        expect(section.get_by_role("checkbox", name="启用后台每日检查")).not_to_be_checked()
        section.screenshot(path=PROOF/f"notice-{width}.png")

        page.goto(origin + "/research/unified")
        search("夏令营", "wechat")
        expect(page.get_by_text("跟踪来源待核", exact=True).first).to_be_visible()
        button("关注该来源").click()
        expect(button("确认关注该来源")).to_be_visible()
        assert subscriptions(primary)[1] == []
        page.screenshot(path=PROOF/f"invite-{width}.png")
        button("确认关注该来源").click()
        page.get_by_role("link", name="已关注 · 查看来源关注").first.click()
        expect(page).to_have_url(origin+"/research/messages#source-follows")
        follow = page.locator("#source-follows")
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_be_visible()
        page.reload()
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_be_visible()
        follow.screenshot(path=PROOF/f"following-{width}.png")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        notices, follows = subscriptions(primary)
        assert len(confirms)==3 and len(notices)==len(follows)==1
        assert follows[0]["label"]==PUBLISHER and follows[0]["enabled"]
        assert subscriptions(other)==([],[])
        return dict(width=width, verified_unit=notices[0]["department"], follow_id=follows[0]["id"],
                    publisher=PUBLISHER, switch_status=refused.value.status, in_flight_owner_isolated=True, confirmation_requests=len(confirms))


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root/"data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root/"accounts", public_origin=origin),
                             frontend_dir=ROOT/"frontend/dist", enqueue=lambda _: None, notice_enqueue=lambda _: None)
        gate = ConfirmationGate(app)
        server = uvicorn.Server(uvicorn.Config(gate,log_level="warning",access_log=False))
        worker = threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
        with (patch.object(official, "read_candidate", official_read), patch.object(api, "search_wechat", wechat_search),
              patch.dict(os.environ, {"BAOYAN_WECHAT_SELECTED_IDS":'["fixture01"]'}),
              patch.object(test_web, "HEADERS", {"Origin":origin,"X-Workspace-Client":"web"})):
            worker.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                                 chromium_sandbox=sys.platform.startswith("linux"))
                    for width in (1440,375):
                        with httpx.Client(base_url=origin,trust_env=False) as primary, httpx.Client(base_url=origin,trust_env=False) as other:
                            for label,client in [("primary",primary),("other",other)]:
                                test_web.signup(client,root/"accounts",f"{label}-{width}@example.org")
                            report["viewports"].append(verify(browser,width,origin,primary,other,gate))
                    browser.close()
            finally:
                server.should_exit=True
                worker.join(timeout=10)


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    commits=subprocess.check_output(["git","rev-list","--parents","-n","1","HEAD"],cwd=ROOT,text=True).split()
    report=dict(checkout=commits[0],parents=commits[1:],viewports=[],status="failed",
                scope="Built application, authenticated API and SQLite; external content uses synthetic fixtures.")
    try:
        main()
        report["status"]="passed"
    finally:
        (PROOF/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(report,flush=True)
