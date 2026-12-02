"""Exercise source invitations in the production UI with two authenticated accounts."""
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
from unittest.mock import AsyncMock, patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search import api
from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search import wechat_preferences as preferences
from baoyan.modules.message_sources import api as message_api
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = ROOT / "var/wechat-invite-proof"
TITLE = "示例夏令营通知"
PUBLISHER = "示例保研资讯"


def historical_articles():
    result = WeChatResults(items=[
        WeChatHit(title=TITLE, url="https://mp.weixin.qq.com/s/invitefixture",
                  publisher=PUBLISHER, follow_account="biz:fixture01", bucket="selected",
                  read_status="readable", excerpt="夏令营通知"),
        WeChatHit(title="院系夏令营", url="https://mp.weixin.qq.com/s/campusfixture",
                  publisher="上海交大机动学院", follow_account="SJTUME-PG", bucket="university",
                  read_status="readable", excerpt="夏令营通知"),
        WeChatHit(title="未核验的夏令营线索", url="https://mp.weixin.qq.com/s/unknownfixture",
                  read_status="readable", excerpt="夏令营线索"),
    ])
    result.items[0]._publisher_id = 'fixture01'
    result.items[0]._article_key = ('fixture01', '1', '1')
    return result


async def wechat_search(_query):
    return historical_articles()


async def account_lookup(_query, **_kwargs):
    hit = (await wechat_search(_query)).items[0]
    return WeChatResults(items=[hit])


def article_fixture(_url, **_kwargs):
    return dict(publisher_id='fixture01', publisher_alias='', publisher=PUBLISHER,
                title=TITLE, url='https://mp.weixin.qq.com/s/invitefixture',
                article_key=('fixture01', '1', '1'), text='夏令营通知')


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


def verify(browser, width, origin, primary, other, gate, store):
    def subscriptions(client):
        return (client.get("/web-api/notices/following",headers=test_web.HEADERS).json()["targets"],
                client.get("/web-api/information-search/follows",headers=test_web.HEADERS).json()["follows"])

    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        page = context.new_page()
        page.goto(origin + "/research/unified?source=")
        expect(page).to_have_url(origin + "/research?source=")
        tabs = page.locator("nav.section-tabs")
        expect(tabs.get_by_role("link", name="经验搜集", exact=True)).to_have_count(1)
        expect(page.locator('nav a[href="/research/unified"]')).to_have_count(0)
        confirms = []
        page.on("request", lambda r: confirms.append(r.url) if r.url.endswith("/confirm") else None)

        def search(term, channel):
            page.locator("textarea").first.fill(term)
            page.get_by_label("检索来源").select_option(channel)
            submit = page.get_by_role("button", name="开始搜索")
            with page.expect_response(lambda r: r.url.endswith("/topic-plan")) as planned:
                submit.click()
            assert planned.value.status == 200
            expect(submit).to_be_enabled(timeout=20000)

        def button(label):
            return page.get_by_role("button", name=label, exact=True).first

        search("夏令营", "wechat")
        expect(page.get_by_text("跟踪来源待核", exact=True)).to_have_count(0)
        unverified = page.locator('.wechat-result').filter(has=page.get_by_role('heading', name='未核验的夏令营线索', exact=True))
        expect(unverified).to_be_visible()
        expect(unverified.get_by_role('button', name='关注该来源', exact=True)).to_have_count(0)
        button("关注该来源").click()
        expect(button("确认关注该来源")).to_be_visible()
        button("跳过").click()
        page.reload()
        assert subscriptions(primary) == ([], []) and not confirms
        search("夏令营", "wechat")
        button("关注该来源").click()
        use_account(context, other)
        with page.expect_response(lambda r: r.url.endswith("/confirm")) as refused:
            button("确认关注该来源").click()
        # The page still names the first account, so the server refuses before reaching the follow.
        assert refused.value.status == 409 and refused.value.json()["detail"]["code"] == "SESSION_CHANGED"
        assert subscriptions(other) == subscriptions(primary) == ([], [])
        use_account(context, primary)
        page.reload()
        search("夏令营", "wechat")
        button("关注该来源").click()
        gate.arm()
        button("确认关注该来源").click()
        assert gate.committed.wait(10)
        try:
            assert len(subscriptions(primary)[1]) == 1 and subscriptions(other) == ([], [])
            # Another tab changes the shared session. The mounted page must adopt its new owner.
            use_account(context, other)
            with page.expect_response(lambda r: r.url.endswith("/auth/me")) as switched:
                page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert switched.value.json()["email"] == f"other-{width}@example.org"
            search("夏令营", "wechat")
            expect(button("关注该来源")).to_be_visible()
        finally:
            gate.release.set()
        assert gate.finished.wait(10)
        expect(page.get_by_role("link", name="已关注 · 查看来源关注")).to_have_count(0)
        expect(button("关注该来源")).to_be_visible()
        assert subscriptions(other) == ([], [])
        page.screenshot(path=PROOF/f"inflight-switch-{width}.png")
        use_account(context, primary)
        page.reload()
        search("夏令营", "wechat")
        page.get_by_role("link", name="已关注 · 查看来源关注").first.click()
        expect(page).to_have_url(origin+"/research/messages#source-follows")
        follow = page.get_by_role("dialog", name="管理定时关注")
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_be_visible()
        page.reload()
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_be_visible()
        follow.screenshot(path=PROOF/f"following-{width}.png")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        notices, follows = subscriptions(primary)
        assert len(confirms)==2 and not notices and len(follows)==1
        assert follows[0]["label"]==PUBLISHER and not follows[0]["enabled"] and follows[0]["updates_available"]
        assert subscriptions(other)==([],[])
        expect(follow.get_by_text("微信公众号 · 未启用")).to_be_visible()
        row = page.locator("#wechat-follow-" + follows[0]["id"])
        expect(row).to_contain_text("未启用")
        follow.get_by_role("button", name="关闭").click()
        expect(row.get_by_role("button", name="启用", exact=True)).to_be_visible()
        row.get_by_role("button", name="启用", exact=True).click()
        page.get_by_role("button", name="管理定时关注", exact=True).click()
        expect(follow.get_by_role("button", name="暂停", exact=True)).to_be_visible()
        enabled, = subscriptions(primary)[1]
        assert enabled["id"] == follows[0]["id"] and enabled["enabled"] and enabled["due"]
        due = enabled["due"]
        claim = store.claim(now=due)
        assert claim["id"] == enabled["id"]
        store.finish(claim, [], "VERIFICATION_REQUIRED", now=due)
        assert subscriptions(primary)[1][0]["error"] == "VERIFICATION_REQUIRED"
        page.reload()
        for surface in (row, follow):
            expect(surface).not_to_contain_text("VERIFICATION_REQUIRED")
            expect(surface).not_to_contain_text("上次检查")
            expect(surface).not_to_contain_text("平台要求验证原文或访问权限")
        follow.get_by_role("button", name="暂停", exact=True).click()
        expect(follow).to_contain_text("已暂停")
        follow.get_by_role("button", name="恢复", exact=True).click()
        resumed, = subscriptions(primary)[1]
        claim = store.claim(now=resumed["due"])
        store.finish(claim, [(json.dumps('/s/invitefixture'), TITLE, 'https://mp.weixin.qq.com/s/invitefixture', '夏令营')], None, now=resumed["due"])
        page.reload()
        expect(row).to_contain_text("首次核验已完成")
        expect(follow).to_contain_text("首次核验已完成")
        expect(follow.get_by_role("button", name="恢复", exact=True)).to_have_count(0)
        assert store.claim(now=2**32) is None
        follow.get_by_role("button", name="启用持续更新", exact=True).click()
        expect(follow.get_by_text("持续更新已启用", exact=False)).to_be_visible()
        batch = store.claim_daily_wechat(now=2**32)
        assert batch and batch['follows'][0]['id'] == follows[0]['id']
        store.defer_daily_wechat(batch)
        follow.get_by_role("button", name="暂停持续更新", exact=True).click()
        expect(follow.get_by_text("首次核验已完成", exact=False)).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        follow.get_by_role("button", name="移除").click()
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_have_count(0)
        page.reload()
        assert not subscriptions(primary)[1]
        page.goto(origin + "/research/unified?source=")
        search("夏令营", "wechat")
        expect(button("关注该来源")).to_be_visible()
        button("跟踪该院系公告").click()
        button("确认加入公告跟踪").click()
        page.get_by_role("link", name="已关注 · 查看公告跟踪").first.click()
        expect(page).to_have_url(origin + "/notices#following-title")
        section = page.get_by_role("region", name="关注高校与学院")
        expect(section.get_by_label("学院", exact=True)).to_have_count(1)
        expect(section.get_by_label("学院", exact=True)).to_have_value("机械与动力工程学院")
        section.screenshot(path=PROOF/f"campus-{width}.png")
        assert len(subscriptions(primary)[0]) == 1 and subscriptions(other) == ([], [])
        return dict(width=width, campus_destination='notices', follow_id=follows[0]["id"],
                    publisher=PUBLISHER, switch_status=refused.value.status, in_flight_owner_isolated=True, confirmation_requests=len(confirms))


def verify_feedback(browser, width, origin, primary, other, store):
    # Existing reading history, not a replacement for the retired message-page search.
    # Every recommendation decision, follow, rating and read below still uses the UI.
    for client in (primary, other):
        identity = client.get('/web-api/auth/me', headers=test_web.HEADERS)
        identity.raise_for_status()
        owner = identity.json()['id']
        with preferences.PersonalStore(store.path).database() as db:
            hits = historical_articles().items
            preferences.remember_articles(db, owner, hits)
            preferences.remember_hits(db, owner, hits, '与既有阅读历史相关')
    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        context.route("https://mp.weixin.qq.com/**", lambda route: route.fulfill(body="fixture"))
        page = context.new_page()
        url = origin + "/research/messages?digest=messages"
        page.goto(url)
        panel = page.get_by_role("dialog", name="选择你想关注的来源")
        manager = panel.get_by_role("heading", name=PUBLISHER, exact=True)
        personal = page.get_by_role("region", name="公众号动态")
        invitation = panel.get_by_role("heading", name=f"需要关注「{PUBLISHER}」吗？")
        invitation_card = panel.get_by_role("article").filter(
            has=page.get_by_role("heading", name=f"需要关注「{PUBLISHER}」吗？", exact=True))

        def close_manager():
            if panel.is_visible():
                panel.get_by_role("button", name="暂时跳过", exact=True).click()

        def open_manager():
            page.get_by_role("button", name="＋ 管理关注", exact=True).click()

        def open_recommendations():
            if not panel.is_visible():
                open_manager()

        def lookup():
            if not panel.is_visible():
                open_manager()
            panel.get_by_label("公众号名称、文章标题或原文链接", exact=True).fill(PUBLISHER)
            with page.expect_response(lambda r: r.url.endswith('/wechat-account-lookup')) as found:
                panel.get_by_role("button", name="搜索公众号", exact=True).click()
            assert found.value.status == 200

        open_recommendations()
        expect(invitation).to_be_visible()
        invitation_card.get_by_role("button", name="暂不关注").click()
        expect(invitation).to_have_count(0)
        page.reload()
        open_recommendations()
        expect(invitation).to_have_count(0)
        lookup()
        add = panel.get_by_role("button", name="关注该公众号", exact=True)
        add.click()
        expect(manager).to_be_visible()
        expect(panel.get_by_role("button", name="已保存到工作台", exact=True)).to_be_disabled()
        close_manager()
        account = personal.locator("section").filter(has=page.get_by_role("heading", name=f"{PUBLISHER} · 1 篇未读"))
        expect(account).to_be_visible()
        open_manager()
        page.once("dialog", lambda d: d.accept())
        panel.get_by_role("article").filter(has=page.get_by_role("heading", name=PUBLISHER, exact=True)).get_by_role("button", name="移除").click()
        expect(manager).to_have_count(0)
        close_manager()
        expect(account).to_have_count(0)
        lookup()
        expect(add).to_be_enabled()
        add.click()
        expect(panel.get_by_role("button", name="已保存到工作台", exact=True)).to_be_disabled()
        close_manager()
        expect(account).to_be_visible()
        article = personal.locator("section article").filter(has_text=TITLE)
        helpful = article.get_by_role("button", name="很有帮助")
        less = article.get_by_role("button", name="不想看到此类")
        helpful.click()
        expect(helpful).to_have_attribute("aria-pressed", "true")
        less.click()
        expect(less).to_have_attribute("aria-pressed", "true")
        expect(helpful).to_have_attribute("aria-pressed", "false")
        with page.expect_popup() as opened:
            article.get_by_role("link", name=TITLE).click()
        opened.value.close()
        zero = personal.get_by_role("heading", name=f"{PUBLISHER} · 0 篇未读")
        expect(zero).to_be_visible()
        page.reload()
        close_manager()
        expect(zero).to_be_visible()
        expect(less).to_have_attribute("aria-pressed", "true")
        personal.screenshot(path=PROOF/f"feedback-owner-{width}.png")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        use_account(context, other)
        with page.expect_response(lambda r: r.url.endswith('/auth/me')) as switched:
            page.evaluate("window.dispatchEvent(new Event('focus'))")
        assert switched.value.json()['email'] == f'other-{width}@example.org'
        close_manager()
        expect(manager).to_have_count(0)
        expect(personal.get_by_text("暂无公众号动态，可在顶部「管理关注」添加公众号。")).to_be_visible()
        open_recommendations()
        expect(invitation).to_be_visible()
        invitation_card.get_by_role("button", name="关注公众号", exact=True).click()
        expect(panel).not_to_be_visible()
        expect(account).to_be_visible()
        expect(less).to_have_attribute("aria-pressed", "false")
        expect(helpful).to_have_attribute("aria-pressed", "false")
        personal.screenshot(path=PROOF/f"feedback-peer-{width}.png")
        use_account(context, primary)
        with page.expect_response(lambda r: r.url.endswith('/auth/me')) as switched:
            page.evaluate("window.dispatchEvent(new Event('focus'))")
        assert switched.value.json()['email'] == f'primary-{width}@example.org'
        close_manager()
        expect(zero).to_be_visible()
        expect(less).to_have_attribute("aria-pressed", "true")


def verify_shared_read(browser, width, origin, primary, other, store):
    titles = ["双入口甲", "双入口乙"]
    for client in (primary, other):
        response = client.post("/web-api/information-search/follows", headers=test_web.HEADERS,
                               json={"platform": "wechat", "account": "tju_yz"})
        response.raise_for_status()
        follow_id = response.json()["id"]
        with store.database() as db:
            owner, label = db.execute("SELECT owner,label FROM follows WHERE id=?", (follow_id,)).fetchone()
            for index, title in enumerate(titles):
                path = f"/s/readfixture{index}"
                key, url = json.dumps(path), "https://mp.weixin.qq.com" + path
                db.execute("INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)",
                           (follow_id, key, title, url, "摘要", 1))
                db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                              VALUES(?,?,?,?,?,?,?)""", (owner, key, label, title, url, "摘要", 1))

    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        context.route("https://mp.weixin.qq.com/**", lambda route: route.fulfill(body="fixture"))
        page = context.new_page()
        page.goto(origin + "/research/messages")
        personal = page.get_by_role("region", name="公众号动态")
        def heading(count):
            return personal.get_by_role("heading", name=f"{label} · {count} 篇未读")
        def inbox_row(title):
            return page.locator("li").filter(has=page.get_by_role("heading", name=title, exact=True))

        expect(heading(2)).to_be_visible()
        inbox_row(titles[0]).get_by_role("button", name="标记已读").click()
        expect(heading(1)).to_be_visible(timeout=3000)
        with page.expect_popup() as opened:
            personal.get_by_role("link", name=titles[1], exact=True).click()
        expect(inbox_row(titles[1]).get_by_role("button", name="已读", exact=True)).to_be_disabled(timeout=3000)
        expect(heading(0)).to_be_visible()
        opened.value.close()
        use_account(context, other)
        with page.expect_response(lambda r: r.url.endswith('/auth/me')):
            page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(heading(2)).to_be_visible()
        for title in titles:
            expect(inbox_row(title).get_by_role("button", name="标记已读")).to_be_enabled()


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root/"data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root/"accounts", public_origin=origin),
                             frontend_dir=ROOT/"frontend/dist", enqueue=lambda _: None, notice_enqueue=lambda _: None)
        gate = ConfirmationGate(app)
        server = uvicorn.Server(uvicorn.Config(gate,log_level="warning",access_log=False,timeout_graceful_shutdown=3))
        worker = threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
        with (patch.object(api, "search_wechat", wechat_search),
              patch.object(message_api, "search_wechat", wechat_search),
              patch.object(follow_api, "search_wechat", account_lookup),
              patch.object(follow_api, "read_article", article_fixture),
              patch.object(preferences, "json_completion", AsyncMock(return_value=(preferences.Profile(), {}, None))),
              patch.dict(os.environ, {"BAOYAN_WECHAT_SELECTED_IDS":'["fixture01"]', "MODEL_API_KEY":"fixture"}),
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
                            journey = verify(browser,width,origin,primary,other,gate,Store(root/"data/information-follows.sqlite3"))
                            verify_feedback(browser,width,origin,primary,other,Store(root/"data/information-follows.sqlite3"))
                            verify_shared_read(browser, width, origin, primary, other,
                                               Store(root/"data"/"information-follows.sqlite3"))
                            report["viewports"].append(dict(journey, feedback_and_follow_sync=True,
                                                           shared_read_both_directions=True, peer_still_unread=True))
                    browser.close()
            finally:
                server.should_exit=True
                worker.join(timeout=10)
                assert not worker.is_alive()
                # Release reference cycles holding SQLite handles before Windows removes the fixture.
                gc.collect()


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
