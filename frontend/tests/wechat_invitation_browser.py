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
from baoyan.modules.information_search import api, follow_api
from baoyan.modules.information_search import wechat_preferences as preferences
from baoyan.modules.message_sources import api as message_api
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = Path(os.environ.get("BAOYAN_WECHAT_INVITE_PROOF", ROOT / "var/wechat-invite-proof"))
TITLE = "示例夏令营通知"
PUBLISHER = "示例保研资讯"


async def wechat_search(_query):
    return WeChatResults(items=[
        WeChatHit(title=TITLE, url="https://mp.weixin.qq.com/s/invitefixture",
                  publisher=PUBLISHER, follow_account="biz:fixture01", bucket="selected",
                  read_status="readable", excerpt="夏令营通知"),
        WeChatHit(title="院系夏令营", url="https://mp.weixin.qq.com/s/campusfixture",
                  publisher="上海交大机动学院", follow_account="SJTUME-PG", bucket="university",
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


def verify(browser, width, origin, primary, other, gate, store):
    def subscriptions(client):
        return (client.get("/web-api/notices/following",headers=test_web.HEADERS).json()["targets"],
                client.get("/web-api/information-search/follows",headers=test_web.HEADERS).json()["follows"])

    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        context.route("https://mp.weixin.qq.com/**", lambda route: route.fulfill(body="fixture"))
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
        card = follow.locator('article').filter(has_text=PUBLISHER)
        card.get_by_text("推送主题 · 全部文章", exact=True).click()
        card.get_by_role("textbox").fill("储能，电极")
        card.get_by_role("button", name="保存主题").click()
        expect(card.get_by_text("推送主题 · 储能、电极", exact=True)).to_be_visible()
        card.get_by_text("设置此公众号的推送时间", exact=True).click()
        card.get_by_label("此公众号的时刻（北京时间）").fill("20:15")
        card.get_by_label("检查间隔").select_option("720")
        card.get_by_role("button", name="保存此公众号设置").click()
        expect(card.get_by_text("已保存此公众号设置。")).to_be_visible()
        card.screenshot(path=PROOF/f"publisher-settings-{width}.png")
        page.reload()
        expect(follow.get_by_role("heading", name=PUBLISHER)).to_be_visible()
        expect(card.get_by_text("推送主题 · 储能、电极", exact=True)).to_be_visible()
        card.get_by_text("设置此公众号的推送时间", exact=True).click()
        expect(card.get_by_label("检查间隔")).to_have_value("720")
        expect(card.get_by_label("此公众号的时刻（北京时间）")).to_have_value("20:15")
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
        if width == 1440:
            claim['verification_url'] = 'https://mp.weixin.qq.com/s/invitefixture'
        store.finish(claim, [], "VERIFICATION_REQUIRED", now=due, pause=True)
        assert subscriptions(primary)[1][0]["error"] == "VERIFICATION_REQUIRED"
        page.reload()
        expect(follow).to_be_visible()
        follow.get_by_role("button", name="关闭").click()
        expect(row).to_contain_text("暂未读到微信原文")
        expect(row.get_by_role("button", name="恢复", exact=True)).to_have_count(0)
        row.get_by_role("button", name="查看查新状态").click()
        expect(follow).to_be_visible()
        assert subscriptions(primary)[1][0]["error"] == "VERIFICATION_REQUIRED"
        for surface in (row, follow):
            expect(surface).not_to_contain_text("VERIFICATION_REQUIRED")
            expect(surface).not_to_contain_text("上次检查")
            expect(surface).not_to_contain_text("平台要求验证原文或访问权限")
        link = follow.get_by_role("link", name="打开微信原文")
        if width == 1440:
            expect(link).to_have_attribute("href", claim['verification_url'])
            expect(follow.get_by_text("工作台暂未读到原文，打开后返回即可重试。", exact=False)).to_be_visible()
        else:
            expect(link).to_have_count(0)
            expect(follow.get_by_text("暂未获取原文链接，稍后可重新查新。", exact=False)).to_be_visible()
        follow.screenshot(path=PROOF/f"verification-{width}.png")
        with page.expect_response(lambda r: r.url.endswith('/resume-verification') and r.status == 204):
            if width == 1440:
                with page.expect_popup() as original:
                    link.click()
                expect(original.value).to_have_url(claim['verification_url'])
                page.evaluate("window.dispatchEvent(new Event('blur'))")
                original.value.close()
                page.bring_to_front()
                page.evaluate("window.dispatchEvent(new Event('focus'))")
            else:
                follow.get_by_role("button", name="继续本次查新").click()
        expect(follow.get_by_text("已安排重新查新", exact=False)).to_be_visible()
        resumed, = subscriptions(primary)[1]
        claim = store.claim(now=resumed["due"])
        if width == 1440:
            claim["verification_url"] = claim["verification_retry_url"]
            store.finish(claim, [], "VERIFICATION_REQUIRED", now=resumed["due"], pause=True)
            expect(link).to_be_visible()
            retry = follow.get_by_role("button", name="继续本次查新")
            expect(retry).to_be_visible(timeout=8000)
            with page.expect_response(lambda r: r.url.endswith('/resume-verification') and r.status == 204):
                retry.click()
            expect(follow.get_by_text("已安排重新查新", exact=False)).to_be_visible()
            resumed, = subscriptions(primary)[1]
            claim = store.claim(now=resumed["due"])
        store.finish(claim, [], "FOLLOW_TEMPORARILY_UNAVAILABLE", now=resumed["due"])
        # A failed retry clears the pending marker even if there was no URL.
        expect(follow.get_by_text("本次查新：暂时无法读取来源。下次查新", exact=False)).to_be_visible(timeout=8000)
        expect(follow.get_by_text("已安排重新查新", exact=False)).to_have_count(0)
        expect(follow.get_by_role("button", name="继续本次查新")).to_have_count(0)
        expect(link).to_have_count(0)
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
        assert store.claim(now=2**32)["id"] == follows[0]["id"]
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


def verify_feedback(browser, width, origin, primary, other):
    with browser.new_context(viewport={"width": width, "height": 940}) as context:
        use_account(context, primary)
        context.route("https://mp.weixin.qq.com/**", lambda route: route.fulfill(body="fixture"))
        page = context.new_page()
        url = origin + "/research/messages#source-follows"
        page.goto(url)
        panel = page.get_by_role("dialog", name="管理定时关注")
        manager = panel.get_by_role("heading", name=PUBLISHER, exact=True)
        personal = page.get_by_role("region", name="公众号动态")
        invitation = personal.get_by_role("heading", name=f"需要关注「{PUBLISHER}」吗？")

        def close_manager():
            if panel.is_visible():
                panel.get_by_role("button", name="关闭").click()

        def open_manager():
            page.get_by_role("button", name="管理定时关注", exact=True).click()

        def expand(label):
            summary = personal.get_by_text(label, exact=True)
            if not summary.evaluate("(element) => element.parentElement.open"):
                summary.click()

        def search():
            close_manager()
            expand("查找公众号文章")
            personal.get_by_label("检索关键词", exact=True).fill(PUBLISHER)
            with page.expect_response(lambda r: r.url.endswith("/wechat/search")) as found:
                personal.get_by_role("button", name="搜索公众号文章").click()
            assert found.value.status == 200
            expand("添加公众号与来源推荐")

        def lookup():
            expand("添加公众号与来源推荐")
            personal.get_by_label("还想关注哪个公众号？").fill(PUBLISHER)
            personal.get_by_role("button", name="查找公众号").click()

        expect(panel).to_be_visible()
        search()
        expect(invitation).to_be_visible()
        personal.get_by_role("button", name="暂不关注").click()
        expect(invitation).to_have_count(0)
        page.reload()
        expect(panel).to_be_visible()
        search()
        expect(invitation).to_have_count(0)
        lookup()
        add = personal.get_by_role("button", name="关注", exact=True)
        add.click()
        open_manager()
        expect(manager).to_be_visible()
        close_manager()
        account = personal.locator("section").filter(has=page.get_by_role("heading", name=f"{PUBLISHER} · 1 篇未读"))
        expect(account).to_be_visible()
        expect(personal.get_by_role("button", name="已关注", exact=True)).to_be_disabled()
        open_manager()
        page.once("dialog", lambda d: d.accept())
        panel.get_by_role("article").filter(has=page.get_by_role("heading", name=PUBLISHER, exact=True)).get_by_role("button", name="移除").click()
        expect(manager).to_have_count(0)
        close_manager()
        expect(account).to_have_count(0)
        expect(add).to_be_enabled()
        add.click()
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
        expect(panel).to_be_visible()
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
        expect(personal.get_by_text("暂无公众号动态。")).to_be_visible()
        search()
        expect(invitation).to_be_visible()
        personal.get_by_role("button", name="关注公众号", exact=True).click()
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
        digest = page.locator(".digest-latest")
        for title in titles:
            expect(digest.get_by_role("link",name=title,exact=True)).to_be_visible()
        page.get_by_role("button",name="＋ 管理关注").click()
        page.get_by_role("link",name="消息记录与导入").click()
        expect(page.get_by_role("dialog", name="选择你想关注的来源")).to_be_hidden()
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


def verify_name_resume(browser, width, origin, primary, other):
    """After verification retry the exact original; never auto-follow another name or stale result."""
    name = '核验示例号'
    original = ('https://mp.weixin.qq.com/s/example_article' if width == 1440 else
                'https://mp.weixin.qq.com/s?__biz=retryfixture&mid=12&idx=1&sn=sample')
    endpoint = '**/wechat-account-lookup'
    requests = []
    writes = []
    responses = []

    async def lookup(query, *, direct_urls=(), lookup_priority=None):
        if not direct_urls:
            return WeChatResults(items=[WeChatHit(title=TITLE, url=original, read_status='verification_required')])
        assert tuple(direct_urls) == (original,)
        hit = WeChatHit(title=TITLE, url=original, publisher=name, read_status='readable', excerpt='示例')
        hit._publisher_id = 'retryfixture'
        hit._article_key = ('retryfixture', '12', '1')
        return WeChatResults(items=[hit])

    def matching(client):
        result = client.get('/web-api/information-search/follows', headers=test_web.HEADERS)
        return [row for row in result.json()['follows'] if row['label'] == name]

    with patch.object(follow_api, 'search_wechat', lookup), browser.new_context(
            viewport={'width': width, 'height': 940}) as context:
        use_account(context, primary)
        page = context.new_page()
        page.on('request', lambda r: requests.append(r.post_data_json) if r.url.endswith('/wechat-account-lookup')
                else writes.append(r.post_data_json) if r.url.endswith('/wechat-article-follows') else None)
        page.goto(origin + '/research/messages')
        panel = page.get_by_role('dialog', name='平台连接')
        field = panel.get_by_placeholder('输入完整公众号名称')
        submit = panel.get_by_role('button', name='搜索并关注', exact=True)
        retry = panel.get_by_role('button', name='重试关注', exact=True)
        link = panel.get_by_role('link', name='打开微信原文', exact=True)

        def open_panel():
            page.get_by_role('button', name='平台连接', exact=True).click()
            panel.get_by_role('button', name='管理公众号关注').click()
            expect(field).to_be_visible()

        def challenge(term):
            field.fill(term)
            submit.click()
            expect(retry).to_be_visible()
            expect(link).to_have_attribute('href', original)

        open_panel()
        for unsafe in ('https://mp.weixin.qq.com.evil.invalid/s/example', 'https://mp.weixin.qq.com/s?url=fake',
                       'https://mp.weixin.qq.com/s?__biz=retryfixture&mid=12&idx=1&idx=2'):
            page.route(endpoint, lambda route: route.fulfill(status=422, json={
                'detail': {'code': 'VERIFICATION_REQUIRED', 'verification_url': unsafe}}), times=1)
            field.fill(name)
            submit.click()
            expect(panel.get_by_text('暂未获取原文链接', exact=False)).to_be_visible()
            expect(link).to_have_count(0)
            expect(retry).to_have_count(0)
            field.fill('')
        challenge('其他示例号')
        retry.click()
        expect(panel.get_by_text('未核实为同名公众号，未添加关注。', exact=True)).to_be_visible()
        expect(panel.get_by_role('heading', name=name, exact=True)).to_have_count(0)
        expect(panel.get_by_role('button', name='关注并自动接收更新', exact=True)).to_have_count(0)
        assert not writes
        # Hold a successful, matching response until the input or active user has changed.
        for switch in (False, True):
            challenge(name)
            def hold(route):
                responses.append((route, route.fetch()))
            page.route(endpoint, hold, times=1)
            retry.click()
            expect(panel.get_by_text('正在处理公众号…', exact=True)).to_be_visible()
            for _ in range(100):
                if responses:
                    break
                page.wait_for_timeout(20)
            route, response = responses.pop()
            assert response.status == 200
            if switch:
                use_account(context, other)
                with page.expect_response(lambda r: r.url.endswith('/auth/me')):
                    page.evaluate("window.dispatchEvent(new Event('focus'))")
                expect(panel).to_have_count(0)
            else:
                field.fill('另一个名称')
                expect(retry).to_have_count(0)
            route.fulfill(response=response)
            if switch:
                use_account(context, primary)
                page.reload()
                open_panel()
        assert not writes and not matching(primary) and not matching(other)
        challenge(name)
        retry.click()
        expect(panel.get_by_text(f'「{name}」已关注，持续更新中。', exact=True)).to_be_visible()
        expect(panel.get_by_role('heading', name=name, exact=True)).to_have_count(1)
        assert requests[-2:] == [{'query': name, 'mode': 'account'}, {'query': original, 'mode': 'account', 'original_name': name}]
        assert len(writes) == 1 and writes[0]['url'] == original
        saved, = matching(primary)
        assert saved['recurring_enabled'] and not matching(other)
        panel.screenshot(path=PROOF / f'name-verification-{width}.png')
        # The two viewport journeys share one real worker queue.
        removed = primary.delete('/web-api/information-search/follows/' + saved['id'], headers=test_web.HEADERS)
        assert removed.is_success and not matching(primary)


def verify_pasted_article_resume(browser, width, origin, primary):
    """A pasted article link is retried as a link, never sent as an account name."""
    url = ('https://mp.weixin.qq.com/s/pastedfixture' if width == 1440 else
           'https://mp.weixin.qq.com/s?__biz=pastedfixture&mid=34&idx=1&sn=' + 'a' * 80)
    if width == 375:
        assert len(url) > 96
    else:
        assert len(url) <= 96
    name = '粘贴示例号'
    requests = []
    writes = []
    reads = []

    async def lookup(query, *, direct_urls=(), lookup_priority=None):
        assert tuple(direct_urls) == (url,)
        reads.append(direct_urls)
        if len(reads) == 1:
            return WeChatResults(items=[WeChatHit(title=TITLE, url=url, read_status='verification_required')])
        hit = WeChatHit(title=TITLE, url=url, publisher=name, read_status='readable', excerpt='示例')
        hit._publisher_id = 'pastedfixture'
        hit._article_key = ('pastedfixture', '34', '1')
        return WeChatResults(items=[hit])

    with patch.object(follow_api, 'search_wechat', lookup), browser.new_context(
            viewport={'width': width, 'height': 940}) as context:
        use_account(context, primary)
        page = context.new_page()
        page.on('request', lambda r: requests.append(r.post_data_json) if r.url.endswith('/wechat-account-lookup')
                else writes.append(r.post_data_json) if r.url.endswith('/wechat-article-follows') else None)
        page.goto(origin + '/research/messages')
        panel = page.get_by_role('dialog', name='平台连接')
        field = panel.get_by_placeholder('输入完整公众号名称')
        submit = panel.get_by_role('button', name='搜索并关注', exact=True)
        retry = panel.get_by_role('button', name='重试关注', exact=True)
        page.get_by_role('button', name='平台连接', exact=True).click()
        panel.get_by_role('button', name='管理公众号关注').click()
        expect(field).to_be_visible()
        field.fill(url)
        submit.click()
        expect(retry).to_be_visible()
        retry.click()
        expect(panel.get_by_role('heading', name=name, exact=True)).to_be_visible()
        assert requests == [{'query': url, 'mode': 'account'}, {'query': url, 'mode': 'account'}]
        assert not writes
        panel.get_by_role('button', name='关注该公众号', exact=True).click()
        expect(panel.get_by_text(f'「{name}」已关注，持续更新中。', exact=True)).to_be_visible()
        assert len(writes) == 1 and writes[0]['url'] == url
        result = primary.get('/web-api/information-search/follows', headers=test_web.HEADERS)
        saved = [row for row in result.json()['follows'] if row['label'] == name]
        assert len(saved) == 1
        removed = primary.delete('/web-api/information-search/follows/' + saved[0]['id'], headers=test_web.HEADERS)
        assert removed.is_success


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root/"data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root/"accounts", public_origin=origin),
                             frontend_dir=Path(os.environ.get('BAOYAN_TEST_FRONTEND_DIST', ROOT/"frontend/dist")),
                             enqueue=lambda _: None, notice_enqueue=lambda _: None)
        gate = ConfirmationGate(app)
        server = uvicorn.Server(uvicorn.Config(gate,log_level="warning",access_log=False,timeout_graceful_shutdown=3))
        worker = threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
        with (patch.object(api, "search_wechat", wechat_search),
              patch.object(message_api, "search_wechat", wechat_search),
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
                            verify_feedback(browser,width,origin,primary,other)
                            verify_shared_read(browser, width, origin, primary, other,
                                               Store(root/"data"/"information-follows.sqlite3"))
                            verify_name_resume(browser, width, origin, primary, other)
                            verify_pasted_article_resume(browser, width, origin, primary)
                            report["viewports"].append(dict(journey, feedback_and_follow_sync=True,
                                                           shared_read_both_directions=True, peer_still_unread=True,
                                                           exact_original_retry=True, stale_lookup_ignored=True,
                                                           pasted_article_retry=True))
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
