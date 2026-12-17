"""Delayed list and interrupted save with synthetic, same-name WeChat publishers."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
NAME = '青年材料社'
PUBLIC = 'https://mp.weixin.qq.com/s/example'
OTHER = PUBLIC + '-other'
RIGHT = PUBLIC + '-right'
SHARED = PUBLIC + '?pass_ticket=discard&scene=123'
DRAFT = 'baoyan.wechat.pending.alice'


def run(browser, width, case):
    with browser.new_context(service_workers='block', viewport={'width': width, 'height': 940}) as ctx:
        page = ctx.new_page()
        page.set_default_timeout(4200)
        owner = 'alice'
        held, lookups, writes, errors = [], [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        stored = False
        account = dict(id='only', target='biz:issuerA', label=NAME)
        follow = dict(id='only', platform='wechat', enabled=True, recurring_enabled=True, recurring_available=True,
                      updates_available=True, label=NAME, evidence=[dict(title='内部文章题目', excerpt='内部摘要')])

        if case == 'paused':
            follow.update(enabled=False, recurring_enabled=False, last_checked=1700000100)
            stored = True

        def serve(route):
            nonlocal stored
            req = route.request
            if not req.url.startswith(SITE + '/'):
                return route.abort()
            path = urlsplit(req.url).path
            if path.endswith('/auth/me'):
                data = dict(id=owner, email='mock@example.org', is_verified=True, is_active=True)
            elif path.endswith('/xhs/capabilities'):
                data = dict(model_options=['configured'], default_model='configured')
            elif path.endswith('/wechat-accounts'):
                if case == 'slow' and not stored:
                    held.append(route)
                    return
                data = [account] if stored else []
            elif path.endswith('/follows'):
                data = dict(follows=[follow] if stored else [], accounts=[])
            elif path.endswith('/wechat-account-lookup'):
                query = req.post_data_json['query']
                lookups.append(query)
                if case == 'changed_column' and len(lookups) <= 2:
                    return route.fulfill(status=422, json=dict(detail=dict(
                        code='VERIFICATION_REQUIRED', verification_lookup_url=PUBLIC if len(lookups) == 1 else OTHER)))
                if query == NAME and case in ('blocked', 'timeout', 'noindex'):
                    reason = {'blocked':'VERIFICATION_REQUIRED', 'timeout':'FOLLOW_TEMPORARILY_UNAVAILABLE',
                              'noindex':'MODEL_NOT_CONFIGURED'}[case]
                    return route.fulfill(status=422 if case=='blocked' else 503, json={'detail':{'code':reason}})
                publisher = 'issuerB' if case in ('changed', 'batch_changed') and query in (PUBLIC, OTHER) else 'issuerA'
                data = [dict(label=NAME, title='内部文章题目', publisher_id=publisher,
                             url=SHARED if query == NAME else query)]
                if case in ('offline_choice', 'incomplete'):
                    data.append(dict(label=NAME, title='候选文章', publisher_id='issuerB', url=OTHER))
                    if case == 'incomplete':
                        del data[-1]['publisher_id']
            elif path.endswith('/wechat-article-follows'):
                writes.append(req.post_data_json)
                if case == 'switch':
                    held.append(route)
                    return
                if case == 'denied':
                    return route.fulfill(status=422, json=dict(detail=dict(code='FOLLOW_TARGET_INVALID')))
                if case not in ('slow', 'paused', 'timeout', 'noindex', 'blocked', 'changed_column') and len(writes) == 1:
                    return route.fulfill(status=422, json=dict(detail=dict(
                        code='VERIFICATION_REQUIRED', verification_url=SHARED)))
                stored = True
                if case in ('response_lost', 'different_publisher'):
                    if case == 'different_publisher':
                        account['target'] = 'biz:issuerB'
                    return route.abort()
                if case == 'refresh_while_saving':
                    follow.update(enabled=False, recurring_enabled=False, last_checked=1700000100)
                    held.append(route)
                    return
                data = dict(id='only')
            elif path.startswith('/web-api/'):
                data = []
            else:
                return route.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        dialog = page.get_by_role('dialog', name='平台连接')
        field = dialog.get_by_placeholder('输入完整公众号名称')
        retry = dialog.get_by_role('button', name='重试关注')
        draft = lambda: page.evaluate('key=>JSON.parse(sessionStorage.getItem(key))', DRAFT)

        def open_panel():
            page.get_by_role('button', name='平台连接', exact=True).click()
            dialog.get_by_role('button', name='管理公众号关注').click()
            expect(field).to_be_visible()

        ctx.route('**/*', serve)
        page.goto(SITE + '/research')
        open_panel()
        if case.startswith('offline_'):
            field.fill(NAME)
            action = dialog.get_by_role('button', name='搜索并关注')
            if case == 'offline_choice':
                action.click()
                action = dialog.get_by_role('button', name='关注该公众号').first
                expect(action).to_be_visible()
                expect(dialog.get_by_role('link', name='打开原文核对').first).to_have_attribute('href', PUBLIC)
                assert 'discard' not in dialog.inner_html()
            elif case == 'offline_batch':
                dialog.get_by_text('批量关注', exact=True).click()
                dialog.get_by_label('公众号名称列表').fill(NAME)
                dialog.get_by_role('button', name='核对公众号').click()
                action = dialog.get_by_role('button', name='一键关注 1 个')
                expect(action).to_be_visible()
            ctx.set_offline(True)
            page.wait_for_function('()=>!navigator.onLine')
            action.click()
            expect(dialog.get_by_role('alert')).to_contain_text('当前离线，操作未提交')
            page.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            ctx.set_offline(False)
            page.wait_for_function('()=>navigator.onLine')
            page.wait_for_timeout(350)
            assert lookups == ([] if case=='offline_lookup' else [NAME]) and not writes and not draft() and not errors
            return
        if case == 'changed_column':
            field.fill(NAME)
            dialog.get_by_role('button', name='搜索并关注').click()
            expect(dialog.get_by_role('link', name='打开微信原文')).to_have_attribute('href', PUBLIC)
            retry.click()
            expect(dialog.get_by_role('alert')).to_contain_text('最新文章已变更')
            expect(dialog.get_by_role('link', name='打开微信原文')).to_have_count(0)
            assert lookups == [NAME, NAME] and not writes and draft()['url'] == PUBLIC
            dialog.get_by_role('button', name='重新按名称查找并关注').click()
            expect(dialog.get_by_text(f'「{NAME}」已关注，持续更新中。')).to_be_visible()
            assert lookups == [NAME, NAME, NAME] and len(writes) == 1 and not draft() and not errors
            return
        if case in ('blocked', 'timeout', 'noindex', 'incomplete'):
            field.fill(NAME)
            dialog.get_by_role('button', name='搜索并关注').click()
            expect(dialog.get_by_role('alert')).to_contain_text('关注未完成')
            expect(dialog.get_by_role('link', name='打开微信原文')).to_have_count(0)
            expect(dialog.get_by_role('button', name='关注该公众号')).to_have_count(0)
            alternate = dialog.get_by_placeholder('微信文章链接')
            expect(alternate).to_be_visible()
            assert not writes and not draft()
            if case != 'incomplete':
                alternate.fill(PUBLIC)
                dialog.get_by_role('button', name='核验同名公众号并关注').click()
                expect(dialog.get_by_text(f'「{NAME}」已关注，持续更新中。')).to_be_visible()
                assert lookups == [NAME, PUBLIC] and len(writes) == 1
                assert writes[0] == {'expected_publisher_id':'issuerA', 'url':PUBLIC,
                                     'enable_on_create':True, 'recurring_on_create':True}
            assert not errors
            return
        if case in ('batch', 'batch_changed'):
            dialog.get_by_text('批量关注', exact=True).click()
            dialog.get_by_label('公众号名称列表').fill(NAME)
            dialog.get_by_role('button', name='核对公众号').click()
            batch = dialog.get_by_label('公众号导入结果')
            save = dialog.get_by_role('button', name='一键关注 1 个')
            save.click()
            expect(batch.get_by_role('link', name='打开微信原文')).to_have_attribute('href', PUBLIC)
            expect(save).to_have_count(0)
            assert len(writes) == 1 and not draft()
            batch.get_by_role('button', name='重试核对').click()
            if case == 'batch_changed':
                expect(batch).to_contain_text('未核实为同名公众号，未添加关注。')
                expect(save).to_have_count(0)
                assert len(writes) == 1
            else:
                expect(save).to_be_visible()
                assert len(writes) == 1
                save.click()
                expect(batch).to_contain_text('已关注，持续更新中')
                assert len(writes) == 2 and writes[-1]['url'] == PUBLIC
                assert writes[-1]['expected_publisher_id'] == 'issuerA'
            assert lookups == [NAME, PUBLIC] and not draft() and not errors
            return
        field.fill(NAME)
        with page.expect_request('**/wechat-article-follows'):
            dialog.get_by_role('button', name='搜索并关注').click()
        if case == 'slow':
            expect(dialog.get_by_role('heading', name='已关注公众号（1）')).to_be_visible()
            assert len(held) == 1
            held.pop().fulfill(json=[])
            page.wait_for_timeout(100)
        elif case == 'paused':
            expect(dialog.get_by_text(f'「{NAME}」已关注，已暂停更新。')).to_be_visible()
            expect(dialog.get_by_role('button', name='启用持续更新')).to_be_visible()
            assert len(writes) == 1 and '持续更新中' not in dialog.inner_text()
        elif case == 'denied':
            expect(dialog.get_by_role('alert')).to_contain_text('关注未成功')
            expect(retry).to_have_count(0)
            assert not draft()
        elif case == 'switch':
            owner = 'bob'
            page.evaluate("window.dispatchEvent(new Event('baoyan:session-changed'))")
            expect(dialog).to_have_count(0)
            held.pop().fulfill(status=422, json=dict(detail=dict(code='VERIFICATION_REQUIRED', verification_url=SHARED)))
            open_panel()
            expect(field).to_have_value('')
            expect(retry).to_have_count(0)
            assert not page.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('baoyan.wechat.pending.'))")
        else:
            expect(dialog.get_by_role('alert')).to_contain_text('工作台暂未读到微信原文')
            assert draft()['url'] == PUBLIC and 'discard' not in str(draft())
            expect(dialog.get_by_role('link', name='打开微信原文', exact=True)).to_have_attribute('href', PUBLIC)
            assert draft()['publisher'] == 'issuerA'
            page.reload()
            open_panel()
            expect(field).to_have_value(NAME)
            expect(dialog.get_by_role('link', name='打开微信原文')).to_have_attribute('href', PUBLIC)
            assert len(writes) == 1
            retry.click()
            if case in ('response_lost', 'different_publisher', 'refresh_while_saving'):
                if case == 'refresh_while_saving':
                    for _ in range(80):
                        if held:
                            break
                        page.wait_for_timeout(25)
                    assert stored and held
                else:
                    expect(dialog.get_by_role('heading', name='已关注公众号（1）')).to_be_visible()
                    if case == 'response_lost':
                        expect(dialog.get_by_text(f'「{NAME}」已关注，持续更新中。')).to_be_visible()
                        expect(dialog.get_by_role('alert')).to_have_count(0)
                        assert not draft()
                    else:
                        expect(dialog.get_by_role('alert')).to_contain_text('关注结果待确认')
                page.reload()
                open_panel()
                expect(dialog.get_by_role('heading', name=NAME, exact=True)).to_be_visible()
                if case == 'different_publisher':
                    assert draft()['publisher'] == 'issuerA'
                    expect(retry).to_be_visible()
                else:
                    expect(retry).to_have_count(0)
                    assert not draft()
                    if case == 'refresh_while_saving':
                        expect(dialog.get_by_text(f'「{NAME}」已关注，已暂停更新。')).to_be_visible()
                assert len(writes) == 2 and not errors
                return
            if case == 'changed':
                expect(dialog.get_by_text('未核实为同名公众号，未添加关注。')).to_be_visible()
                assert len(writes) == 1
            else:
                expect(dialog.get_by_text('已关注公众号来源 1 个')).to_be_visible()
                assert len(writes) == 2 and writes[-1]['expected_publisher_id'] == 'issuerA'
            assert lookups == [NAME, PUBLIC] and not draft()
            if case == 'changed':
                # Clearing a stale stored task must not release the publisher
                # pin for another article submitted in this same form.
                dialog.get_by_text('换一篇同号原文核验', exact=True).click()
                alternate = dialog.get_by_placeholder('微信文章链接')
                confirm = dialog.get_by_role('button', name='核验同名公众号并关注')
                alternate.fill(OTHER)
                with page.expect_response('**/wechat-account-lookup'):
                    confirm.click()
                expect(dialog.get_by_text('未核实为同名公众号，未添加关注。')).to_be_visible()
                assert lookups == [NAME, PUBLIC, OTHER] and len(writes) == 1 and not draft()
                alternate.fill(RIGHT)
                confirm.click()
                expect(dialog.get_by_text('已关注公众号来源 1 个')).to_be_visible()
                assert lookups == [NAME, PUBLIC, OTHER, RIGHT] and len(writes) == 2 and not draft()
                assert writes[-1]['expected_publisher_id'] == 'issuerA' and writes[-1]['url'] == RIGHT
        if case in ('slow', 'return'):
            expect(dialog.get_by_text('已关注公众号来源 1 个')).to_be_visible()
            expect(dialog.get_by_role('heading', name='已关注公众号（1）')).to_be_visible()
            expect(dialog.get_by_role('heading', name=NAME, exact=True)).to_have_count(1)
            expect(dialog.get_by_text('还没有关注的公众号。')).to_have_count(0)
        assert not errors, errors
        assert '内部文章题目' not in dialog.inner_text() and '内部摘要' not in dialog.inner_text()


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True) as browser:
            for width in (1366, 375):
                for case in ('slow', 'return', 'changed', 'switch', 'denied', 'batch', 'batch_changed',
                             'offline_lookup', 'offline_choice', 'offline_batch', 'timeout', 'blocked', 'noindex',
                             'incomplete', 'paused', 'changed_column', 'response_lost', 'different_publisher',
                             'refresh_while_saving'):
                    run(browser, width, case)
                    print('PASS', width, case, flush=True)
