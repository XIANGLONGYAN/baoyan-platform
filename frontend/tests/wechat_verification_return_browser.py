"""Built UI + FastAPI + scheduled worker, synthetic identity and offline article transport."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import latest, wechat_search as ws
from baoyan.web_sources import WebError

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', str(ROOT / 'frontend/dist')))
SITE = 'http://localhost:5173'
NAME = '保研人'
SEED, A, B = ['https://mp.weixin.qq.com/s/' + slug for slug in ('seed', 'a', 'b')]


def verify(browser, width, tmp, *, retry_only=False):
    draft = 'baoyan.wechat.pending.fixture'
    public = 'https://mp.weixin.qq.com/s?__biz=fixture01&mid=1&idx=1&sn=abc&chksm=def'
    shared = public + '&scene=123&pass_ticket=discard'

    request_name = '化工青年集结地'
    near = 'https://mp.weixin.qq.com/s/near'
    precise = 'https://mp.weixin.qq.com/s?__biz=fixture03&mid=12&idx=1&sn=orig&chksm=check'
    uncached = 'https://mp.weixin.qq.com/s/uncached'
    supplied = {
        near: ('化工·青年集结地', 'fixture02', '11'),
        precise: (request_name, 'fixture03', '12'),
        uncached: ('未收录测试号', 'fixture04', '13'),
    }
    if retry_only:
        supplied[uncached] = ('测试号', 'fixture04', '13')
        supplied[shared] = supplied[public] = ('测试号', 'fixture01', '1')
    owner = 'fixture'
    race = False
    allowed = set()
    log = Counter()
    enqueued = []
    lookups = []
    fail_return = False
    start = int(time.time())
    store = Store(tmp / f'case-{width}.sqlite3')

    scanning = False

    async def search(_self, query):
        if query.startswith(request_name):
            return [dict(title='近似名称', url=near)]
        if query.startswith('未收录测试号'):
            return []
        if query.startswith('测试号'):
            return [dict(title='测试文章', url=shared)]
        # The name index in this fixture only has the seed article. The
        # scheduled scan gets two newer posts, independent of query wording.
        by_name = not scanning
        return [dict(title='示例', url=url) for url in ([SEED] if by_name else [SEED, A, B])]

    def read(url, **options):
        log[url] += 1
        if url not in allowed:
            raise WebError('VERIFICATION_REQUIRED')
        if url in supplied:
            name, identity, mid = supplied[url]
            return dict(title='示例文章', text='公开文章', publisher=name, publisher_alias='',
                        publisher_id=identity, article_key=(identity, mid, '1'), published_at=start - 30)
        return dict(title='测试文章', text='公开文章', publisher=NAME, publisher_alias='', publisher_id='fixture01',
                    article_key=('fixture01', {SEED: '1', A: '2', B: '3'}[url], '1'),
                    published_at=start - 60 if url == SEED else start)

    def tick(verification=None):
        nonlocal scanning
        scanning = True
        try:
            assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda u: u == owner,
                                         clock=lambda: int(time.time()) + 120, verification=verification, wechat_only=True)
        finally:
            scanning = False

    def enqueue(user, identifier, token):
        assert user == owner and token not in enqueued
        enqueued.append(token)
        tick((user, identifier, token))

    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: owner, verification_enqueue=enqueue))
    app.include_router(latest.create_router(None, store.path, tmp / 'digest.sqlite3', lambda: owner))
    client = TestClient(app)
    with (browser.new_context(viewport={'width': width, 'height': 940}) as context,
          ThreadPoolExecutor(max_workers=1) as pool,
          patch.dict(os.environ, BAOYAN_WECHAT_SELECTED_IDS='[]', BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS='{}',
                     BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES='{}'),
          patch.object(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test')),
          patch.object(follow_api, 'university_article_links', return_value={}),
          patch.object(ws.NativeWeb, 'search', search), patch.object(ws.wechat, 'read_article', read),
          patch.object(follow_api, 'read_article', side_effect=read if retry_only else AssertionError('lost receipt'))):

        def serve(route):
            nonlocal race, fail_return
            request = route.request
            if request.url in (SEED, A, B) or request.url in supplied:
                # The reader's page is visible even if the independent collector is challenged.
                return route.fulfill(content_type='text/plain', body='readable fixture')
            if not request.url.startswith(SITE + '/'):
                return route.abort()
            path = urlsplit(request.url).path
            if not path.startswith('/web-api/'):
                file = DIST / path.lstrip('/')
                return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
            if path.endswith('/auth/logout'):
                return route.fulfill(status=204, body='')
            if path.endswith('/auth/me'):
                return route.fulfill(json=dict(id=owner, email='example@example.org', is_active=True, is_verified=True))
            if path.endswith('/platform-capabilities'):
                return route.fulfill(json=dict(zhihu_search_configured=True, xhs_collection_enabled=False))
            if path.endswith('/following/feed'):
                return route.fulfill(json=dict(items=[], unread=0))
            if path == '/web-api/information-messages/latest':
                result = pool.submit(client.get, request.url.removeprefix(SITE)).result(timeout=15)
                return route.fulfill(status=result.status_code, json=result.json())
            if path == '/web-api/notices/following':
                return route.fulfill(json=dict(targets=[], running=False, enabled=False))
            if not path.startswith('/web-api/information-search/'):
                return route.fulfill(status=404, json={})
            if request.method == 'POST':
                if request.headers.get('x-workspace-user') != owner:
                    return route.fulfill(status=409, json={'detail': {'code': 'SESSION_CHANGED'}})
            if retry_only and path.endswith('/wechat-article-follows') and request.post_data_json['url'] == shared:
                # The account was matched earlier, but its saving receipt expired.
                with store.database() as db:
                    db.execute('UPDATE wechat_publisher_lookup_receipts SET expires=0 WHERE owner=?', (owner,))
                allowed.discard(shared)
            if path.endswith('/wechat-account-lookup'):
                lookups.append(request.post_data_json['query'])
                if retry_only and lookups[-1] == request_name:
                    return route.fulfill(status=503, json={'detail': {'code': 'MODEL_INSUFFICIENT_BALANCE'}})
                if fail_return and lookups[-1] == SEED:
                    fail_return = False
                    return route.fulfill(status=503, json={'detail': {'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'}})
            if race and path.endswith('/resume-verification'):
                # A second tab finishes a recheck just before this request arrives.
                race = False
                duplicate = pool.submit(client.post, path.removeprefix('/web-api/information-search'),
                                        json=request.post_data_json).result(timeout=15)
                assert duplicate.status_code == 204
            response = pool.submit(client.request, request.method, path.removeprefix('/web-api/information-search'),
                                   json=request.post_data_json if request.post_data else None).result(timeout=15)
            return route.fulfill(status=response.status_code, content_type='application/json', body=response.content)

        context.route('**/*', serve)
        page = context.new_page()
        # Chromium normally emulates constant focus in Playwright. Disable that
        # emulation so real popup focus/blur events drive the return path.
        session = context.new_cdp_session(page)
        # Keep the digest mounted behind the connection dialog on small screens.
        page.goto(SITE + ('/research/messages?digest=messages' if width == 375 else '/research'))
        feed = page.locator('.digest-latest')
        if width == 375:
            expect(feed.get_by_text('还没有收到公众号或关键词推送。')).to_be_visible()
        session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
        page.get_by_role('button', name='平台连接', exact=True).click()
        dialog = page.get_by_role('dialog', name='平台连接')
        dialog.get_by_role('button', name='管理公众号关注').click()
        field = dialog.get_by_placeholder('输入完整公众号名称')
        submit = dialog.get_by_role('button', name='搜索并关注')
        link = dialog.get_by_role('link', name='打开微信原文', exact=True)

        def open_original(url):
            expect(link).to_have_attribute('href', url)
            expect(link).to_have_attribute('target', '_blank')
            with context.expect_page() as popup:
                link.click()
            expect(popup.value.get_by_text('readable fixture')).to_be_visible()
            popup.value.bring_to_front()
            assert not page.evaluate('document.hasFocus()')
            return popup.value

        def back(other):
            other.close()
            page.bring_to_front()
            assert page.evaluate('document.hasFocus()')

        # A short school link has no publisher identifier. Returning from
        # verification must repeat the name lookup, never trust the link alone.
        school = '西安交通大学'
        school_url = 'https://mp.weixin.qq.com/s/campus'
        supplied[school_url] = (school, 'fixture09', '19')
        with (patch.dict(os.environ, BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS='{"fixture09":"https://www.example.edu.cn/"}'),
              patch.object(ws, 'SCHOOL_COLUMNS', {'fixture09': (school, 'https://www.example.edu.cn/', '.campus')}),
              patch.object(follow_api, 'SCHOOL_COLUMNS', ws.SCHOOL_COLUMNS),
              patch.object(ws, 'download', lambda url, *a, **kw: (url, 'text/html',
                           f'<div class="campus"><a href="{school_url}">推文</a></div>'))):
            field.fill('西安交大')
            submit.click()
            expect(link).to_have_attribute('href', school_url)
            stored = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', draft)
            assert stored['retryByName'] and not store.list(owner)
            if width == 375:
                page.reload()
                session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
                page.get_by_role('button', name='平台连接', exact=True).click()
                dialog.get_by_role('button', name='管理公众号关注').click()
                expect(field).to_have_value('西安交大')
            if output := os.environ.get('WECHAT_VERIFY_SHOTS'):
                link.scroll_into_view_if_needed()
                dialog.screenshot(path=Path(output) / f'wechat-{width}-verify.png')
            other = open_original(school_url)
            allowed.add(school_url)
            back(other)
            expect(dialog.get_by_role('heading', name=school, exact=True)).to_be_visible()
            assert lookups == ['西安交大', '西安交大'] and not store.list(owner)
            assert not page.evaluate('key => sessionStorage.getItem(key)', draft)
            if output:
                dialog.screenshot(path=Path(output) / f'wechat-{width}-checked.png')
            field.fill('')
            assert log.pop(school_url) == 2
            supplied.pop(school_url)
            allowed.remove(school_url)
            lookups.clear()
            print(f'{width}px OK. school challenge returned to original name and required selection.', flush=True)

        if retry_only:
            # A user may come back to an old window without reloading the tab.
            field.fill(NAME)
            submit.click()
            other = open_original(SEED)
            allowed.add(SEED)
            page.evaluate('''() => {
                window.realNow = Date.now;
                Date.now = () => window.realNow() + 650000;
            }''')
            back(other)
            expect(dialog.get_by_text('本次查找已超时，请重新搜索公众号。', exact=True)).to_be_visible()
            assert lookups == [NAME] and not store.list(owner)
            assert not page.evaluate('key => sessionStorage.getItem(key)', draft)
            page.evaluate('() => { Date.now = window.realNow; }')

            # A sanitized challenge is the same public article. The retry
            # must keep its publisher pin, without copying private share fields.
            allowed.add(shared)
            field.fill('测试号')
            submit.click()
            expect(link).to_have_attribute('href', public)
            stored = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', draft)
            assert stored['url'] == public and stored['publisher'] == 'fixture01' and 'discard' not in str(stored)
            back(open_original(public))
            expect(dialog.get_by_role('alert')).to_contain_text('仍未读到原文')
            dialog.get_by_text('换一篇同号原文核验', exact=True).click()
            alternate = dialog.get_by_placeholder('微信文章链接')
            confirm = dialog.get_by_role('button', name='核验同名公众号并关注')
            alternate.fill(uncached)
            confirm.click()
            expect(link).to_have_attribute('href', uncached)
            switched = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', draft)
            assert switched == {**stored, 'url': uncached}
            allowed.add(uncached)
            back(open_original(uncached))
            expect(dialog.get_by_text('未核实为同名公众号，未添加关注。', exact=True)).to_be_visible()
            assert not store.list(owner)
            assert page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', draft) == switched
            allowed.add(public)
            alternate.fill(public)
            confirm.click()
            expect(dialog.get_by_text('「测试号」已关注，持续更新中。', exact=True)).to_be_visible()
            assert lookups == [NAME, '测试号', public, uncached, uncached, public]
            assert log[shared] == 2 and log[public] == 2
            assert len(store.list(owner)) == 1 and not page.evaluate('key => sessionStorage.getItem(key)', draft)
            # Without a name index, an owner may still offer an original.
            # A fresh verification bound to that public link survives reload.
            field.fill(request_name)
            submit.click()
            expect(dialog.get_by_text('用公众号原文核验', exact=True)).to_be_visible()
            alternate.fill(precise + '&pass_ticket=discard')
            confirm.click()
            expect(link).to_have_attribute('href', precise)
            assert len(store.list(owner)) == 1
            page.reload()
            session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
            page.get_by_role('button', name='平台连接', exact=True).click()
            dialog.get_by_role('button', name='管理公众号关注').click()
            expect(field).to_have_value(request_name)
            allowed.add(precise)
            back(open_original(precise))
            expect(dialog.get_by_text(f'「{request_name}」已关注，持续更新中。', exact=True)).to_be_visible()
            assert lookups[-3:] == [request_name, precise, precise]
            assert len(store.list(owner)) == 2 and not store.list('another-owner')
            print('Expiry, sanitized retry, duplicate name, no-index recovery and reload passed.', flush=True)
            return
        field.fill(NAME)
        submit.click()
        other = open_original(SEED)
        # Change the controlled field while the workbench is still in the background.
        field.evaluate("""field => {
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, '另一个名称');
            field.dispatchEvent(new Event('input', {bubbles:true}));
        }""")
        back(other)
        expect(link).to_have_count(0)
        field.fill(NAME)
        submit.click()
        expect(link).to_be_visible()
        assert lookups == [NAME, NAME]
        page.reload()
        session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
        page.get_by_role('button', name='平台连接', exact=True).click()
        dialog.get_by_role('button', name='管理公众号关注').click()
        expect(field).to_have_value(NAME)
        expect(link).to_have_attribute('href', SEED)
        assert lookups == [NAME, NAME]
        back(open_original(SEED))
        expect(dialog.get_by_role('alert')).to_contain_text('工作台仍未读到原文。你能在浏览器阅读就无需再验证。')
        assert not store.list(owner) and lookups == [NAME, NAME, SEED]
        prior = page.evaluate('key => sessionStorage.getItem(key)', draft)
        fail_return = True
        back(open_original(SEED))
        expect(dialog.get_by_role('alert')).to_contain_text('读取中断，可重试这篇原文。')
        expect(link).to_have_attribute('href', SEED)
        assert prior and page.evaluate('key => sessionStorage.getItem(key)', draft) == prior
        assert not store.list(owner) and lookups == [NAME, NAME, SEED, SEED]
        allowed.add(SEED)
        back(open_original(SEED))
        expect(dialog.get_by_text(f'「{NAME}」已关注，持续更新中。', exact=True)).to_be_visible(timeout=3000)
        expect(dialog.get_by_role('heading', name='已关注公众号（1）', exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading', name=NAME, exact=True)).to_have_count(1)
        expect(link).to_have_count(0)
        assert lookups == [NAME, NAME, SEED, SEED, SEED]
        assert page.evaluate('key => sessionStorage.getItem(key)', draft) is None
        assert len(store.list(owner)) == 1 and not store.list('another-owner')
        with store.database() as db:
            db.execute("""UPDATE follows SET criteria=json_set(criteria,'$.follow_started_at', ?)""", (start - 30,))
        pool.submit(tick).result(timeout=15)
        dialog.get_by_role('button', name='管理公众号关注').click()
        dialog.get_by_role('button', name='管理公众号关注').click()
        back(open_original(A))
        expect(dialog.get_by_text('工作台仍未读到原文。你能在浏览器阅读就无需再验证。', exact=True)).to_be_visible()
        assert len(enqueued) == 1 and log[A] == 2 and not log[B], (len(enqueued),log[A],log[B])
        race = True
        back(open_original(A))
        expect(dialog.get_by_text('查新状态已变化，已重新获取关注列表。', exact=True)).to_be_visible()
        assert not race and len(enqueued) == 2 and log[A] == 3 and not log[B]
        allowed.add(A)
        back(open_original(A))
        expect(dialog.get_by_text('下一篇原文暂未读到。', exact=True)).to_be_visible()
        assert len(enqueued) == 3 and log[A] == 4 and log[B] == 1
        # A direct lookup can read B once. A second request would be challenged.
        allowed.add(B)
        field.fill(B)
        submit.click()
        expect(dialog.get_by_text('微信发布者已核验', exact=True)).to_be_visible()
        check = dialog.get_by_role('link', name='打开原文核对', exact=True)
        expect(check).to_have_attribute('href', B)
        expect(link).to_have_attribute('href', B)
        expect(dialog.get_by_text('测试文章', exact=True)).to_have_count(0)
        allowed.remove(B)
        dialog.get_by_role('button', name='继续本次查新').click()
        expect(link).to_have_count(0)
        field.fill('另一个名称')
        expect(dialog.get_by_text('本次查新已完成。', exact=True)).to_be_visible()
        inbox = pool.submit(client.get, '/wechat-inbox').result().json()
        assert {row['url'] for row in inbox} == {A, B} and len(inbox) == 2
        assert len(enqueued) == 4 and not store.list(owner)[0]['verification']
        assert not store.list('another-owner') and log == {SEED: 4, A: 4, B: 2}
        assert not dialog.get_by_text('测试文章', exact=True).count()
        if width == 375:
            # No page reload, focus event or manual refresh after the last recheck.
            expect(feed.locator('a[href="' + A + '"]')).to_have_count(1, timeout=5000)
            expect(feed.locator('a[href="' + B + '"]')).to_have_count(1, timeout=5000)
            expect(feed.locator('a[href="' + SEED + '"]')).to_have_count(0)
            expect(page.get_by_text('1 个关注来源', exact=True)).to_have_count(1)
        # The account already has an inbox and a completed first check. A name
        # lookup while paused must not silently opt it back into recurring checks.
        identifier = store.list(owner)[0]['id']
        dialog.get_by_role('button', name='暂停持续更新', exact=True).click()
        enable = dialog.get_by_role('button', name='启用持续更新', exact=True)
        expect(enable).to_be_visible()
        field.fill(NAME)
        submit.click()
        expect(dialog.get_by_text(f'「{NAME}」已关注，已暂停更新。', exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading', name=NAME, exact=True)).to_have_count(1)
        expect(dialog.get_by_role('heading', name='已关注公众号（1）', exact=True)).to_be_visible()
        expect(enable).to_be_enabled()
        saved, = store.list(owner)
        assert saved['id'] == identifier and not saved['enabled'] and not saved['recurring_enabled']
        assert log[SEED] == 5 and len(enqueued) == 4
        enable.click()
        expect(dialog.get_by_text(f'「{NAME}」已关注，持续更新中。', exact=True)).to_be_visible()
        assert store.list(owner)[0]['recurring_enabled']
        assert len(pool.submit(client.get, '/wechat-inbox').result().json()) == 2
        # Change accounts while a name lookup is waiting in another tab.
        allowed.remove(SEED)
        field.fill(NAME)
        submit.click()
        other = open_original(SEED)
        assert page.evaluate('key => sessionStorage.getItem(key)', draft)
        allowed.add(SEED)
        owner = 'another-owner'
        back(other)
        expect(dialog).to_have_count(0)
        page.get_by_role('button', name='平台连接', exact=True).click()
        expect(dialog.get_by_text('已关注公众号来源 0 个')).to_be_visible()
        assert not store.list(owner) and log[SEED] == 6
        assert page.evaluate('key => sessionStorage.getItem(key)', draft) is None
        allowed.clear()
        dialog.get_by_role('button', name='管理公众号关注').click()
        expect(field).to_have_value('')
        field.fill('测试号')
        submit.click()
        expect(link).to_be_visible()
        draft = 'baoyan.wechat.pending.another-owner'
        stored = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', draft)
        assert stored['url'] == public
        assert 'discard' not in str(stored)
        page.reload()
        session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
        page.get_by_role('button', name='平台连接', exact=True).click()
        dialog.get_by_role('button', name='管理公众号关注').click()
        expect(link).to_have_attribute('href', public)
        page.evaluate('key => sessionStorage.setItem(key, JSON.stringify({...JSON.parse(sessionStorage.getItem(key)), expires:1}))', draft)
        page.reload()
        session.send('Emulation.setFocusEmulationEnabled', {'enabled': False})
        page.get_by_role('button', name='平台连接', exact=True).click()
        dialog.get_by_role('button', name='管理公众号关注').click()
        expect(field).to_have_value('')
        expect(link).to_have_count(0)
        assert not page.evaluate('key => sessionStorage.getItem(key)', draft)

        # Distinct names must never silently match, even after verification.
        field.fill(request_name)
        submit.click()
        expect(link).to_have_attribute('href', near)
        allowed.add(near)
        back(open_original(near))
        expect(dialog.get_by_text('未核实为同名公众号，未添加关注。', exact=True)).to_be_visible()
        assert lookups[-2:] == [request_name, near] and not store.list(owner)
        field.fill('未收录测试号')
        submit.click()
        expect(dialog.get_by_text('未添加关注，暂未找到可核实的账号。', exact=False)).to_be_visible()
        assert not store.list(owner)
        # A verified alternate must have the exact name and retain public parameters.
        field.fill(request_name)
        submit.click()
        expect(dialog.get_by_role('button', name='关注该公众号')).to_be_visible()
        expect(check).to_have_attribute('href', near)
        expect(dialog.get_by_text('示例文章', exact=True)).to_have_count(0)
        assert not store.list(owner)
        dialog.get_by_text('换一篇同号原文核验', exact=True).click()
        allowed.add(precise)
        dialog.get_by_placeholder('微信文章链接').fill(precise + '&scene=123&pass_ticket=discard')
        dialog.get_by_role('button', name='核验同名公众号并关注').click()
        expect(dialog.get_by_text(f'「{request_name}」已关注，持续更新中。', exact=True)).to_be_visible()
        expect(check).to_have_count(0)
        expect(dialog.get_by_role('heading', name=request_name, exact=True)).to_have_count(1)
        assert lookups[-1] == precise and len(store.list(owner)) == 1
        assert store.list(owner)[0]['recurring_enabled']
        dialog.get_by_text('批量关注', exact=True).click()
        dialog.get_by_label('公众号名称列表').fill(NAME + '\n' + request_name + '\n' + NAME)
        dialog.get_by_role('button', name='核对公众号').click()
        batch = dialog.get_by_label('公众号导入结果')
        expect(batch).to_contain_text('待确认')
        expect(batch.get_by_role('button', name='重试核对')).to_be_visible()
        assert not dialog.get_by_role('button', name='一键关注', exact=False).count()
        dialog.get_by_role('button', name='重试核对').click()
        expect(batch).to_contain_text('仍未读到原文')
        assert lookups[-1] == SEED and len(store.list(owner)) == 1
        fail_return = True
        dialog.get_by_role('button', name='重试核对').click()
        expect(batch).to_contain_text('读取中断，可重试这篇原文。')
        expect(batch.get_by_role('link', name='打开微信原文')).to_have_attribute('href', SEED)
        assert lookups[-1] == SEED and len(store.list(owner)) == 1
        allowed.add(SEED)
        back(open_original(SEED))
        expect(dialog.get_by_role('button', name='一键关注 1 个')).to_be_visible()
        assert lookups[-2:] == [SEED, SEED] and len(store.list(owner)) == 1
        dialog.get_by_role('button', name='一键关注 1 个').click()
        expect(batch.get_by_role('listitem').filter(has_text=NAME)).to_contain_text('已关注，持续更新中')
        expect(batch.get_by_role('listitem').filter(has_text=request_name)).to_contain_text('未找到唯一同名账号')
        expect(batch.get_by_role('button', name='重试核对')).to_have_count(0)
        expect(dialog.get_by_text('已关注公众号来源 2 个')).to_be_visible()
        assert {r['label'] for r in store.list(owner)} == {NAME, request_name}
        assert all(r['recurring_enabled'] for r in store.list(owner))
        page.reload()
        page.get_by_role('button', name='平台连接', exact=True).click()
        dialog.get_by_role('button', name='管理公众号关注').click()
        expect(dialog.get_by_role('heading', name='已关注公众号（2）', exact=True)).to_be_visible()
        expect(dialog.get_by_role('button', name='移除', exact=True)).to_have_count(2)
        expect(dialog.get_by_text('公开文章', exact=True)).to_have_count(0)
        for label in (NAME, request_name):
            expect(dialog.get_by_role('heading', name=label, exact=True)).to_be_visible()
        print(f'{width}px OK. guarded names, missing account, public params, batch retry and list reload.', flush=True)
        field.fill('测试号')
        submit.click()
        expect(link).to_be_visible()
        assert page.evaluate('key => sessionStorage.getItem(key)', draft)
        # Close the reading instructions before the platform dialog.
        hint = dialog.get_by_role('dialog', name='微信原文读取说明')
        expect(hint).to_be_visible()
        page.keyboard.press('Escape')
        expect(hint).not_to_be_visible()
        page.keyboard.press('Escape')
        expect(dialog).not_to_be_visible()
        page.locator('.account-chip').click(timeout=5000)
        page.get_by_role('button', name='退出登录', exact=True).click(timeout=5000)
        page.wait_for_url('**/login?**', timeout=5000)
        assert not page.evaluate('key => sessionStorage.getItem(key)', draft)
        print(f'{width}px OK. reload, exact retry, changed input, stale token, 2 deliveries, owner switch, expiry, logout.', flush=True)


if __name__ == '__main__':
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            verify(browser, 1024, Path(tmp), retry_only=True)
            for width in (1440, 375):
                verify(browser, width, Path(tmp))
