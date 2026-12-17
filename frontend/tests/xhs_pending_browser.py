"""Intercept all requests. No real accounts, login windows, or paid searches."""
from pathlib import Path
from email.utils import formatdate
import time
from urllib.parse import urlsplit
import os

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1]/'dist'))
ORIGIN = 'http://localhost:5173'
AUTH = '/web-api/local-preview/diandian/authorize'
PATH = '/web-api/information-search/workflow/tasks/task/turns/turn'


def run(browser, width, case):
    with browser.new_context(viewport=dict(width=width, height=920), service_workers='block') as ctx:
        page = ctx.new_page()
        page.set_default_timeout(2400)
        page.clock.install()
        receipt = dict(goal_id='g', question='当前问题', status='unavailable', authorization_url=AUTH,
                       reason='DIANDIAN_LOGIN_REQUIRED', answer='', references=[])
        view = dict(state='completed', initial_question='示例大学', scope_version=1, task_id='task',
                    turn_id='turn', cards=[], questions=[], platform_status={'xiaohongshu':'unavailable'},
                    xhs_search_mode='diandian', answer_blocks=[dict(text='原有官网信息', citations=[])],
                    diandian_reports=[receipt])
        local = case not in ('expired-session', 'late-qr', 'stale-qr')
        caps = dict(xhs_local_login=local, xhs_collection_enabled=True, xhs_window_open=False,
                    xhs_window_confirmed=False)
        login = dict(status='logged_in' if case == 'expired-session' else 'not_logged_in')
        events = []
        owner = ['alice']
        other = PATH.replace('/turns/turn','/turns/other')
        def serve(route):
            req = route.request
            if not req.url.startswith(ORIGIN+'/'):
                return route.abort()
            path = urlsplit(req.url).path
            if path.endswith('/auth/me'):
                data = dict(id=owner[0], email='sample@example.org', is_verified=True, is_active=True)
            elif path.endswith('/xhs/capabilities'):
                data = dict(collection_enabled=True, model_configured=True, default_model='deepseek-flash',
                            model_options=['deepseek-flash'])
            elif path in (PATH,other):
                data = view if path == PATH else {**view, 'turn_id':'other'}
            elif path.endswith('/platform-capabilities'):
                events.append('probe')
                if ((case=='bridge-error' and events.count('probe')==2)
                        or (case=='bridge-initial' and events.count('probe')==1)):
                    return route.fulfill(status=503,json={})
                data = caps
            elif path.endswith('/xhs/connection/qr'):
                events.append('qr')
                now = int(time.time())
                png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='
                return route.fulfill(json=dict(qr_id='sample', image=png, expires_at=now + 5),
                                     headers={'Date':formatdate(now,usegmt=True)})
            elif path.endswith('/xhs/connection/status'):
                if case == 'window-only':
                    return route.fulfill(status=503,json={'detail':{'code':'LOGIN_CHECK_UNAVAILABLE'}})
                events.append('status')
                if case == 'return-error' and events.count('status') == 1:
                    return route.fulfill(status=503, json={})
                data = login
            elif path == AUTH:
                assert req.method == 'POST' and req.headers['x-workspace-user'] == owner[0]
                events.append('opened')
                caps['xhs_window_open'] = True
                data = dict(status='opened')
            elif path == PATH + '/diandian/retry':
                events.append('retry')
                assert req.method == 'POST' and req.headers['x-workspace-user'] == owner[0]
                receipt.update(status='ready', reason='', answer='上游回答不可原样输出',
                               references=[dict(url='https://example.org/source', title='原文')])
                view.update(answer_blocks=[dict(text='综合官网和小红书的回答', citations=[
                    dict(label='原文', doc_id='doc1', evidence_id='e1', url='https://example.org/source')
                ])])
                data = view
            elif path.startswith('/web-api/'):
                data = []
            else:
                return route.fulfill(path=DIST/(path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        def tick(seconds):
            for _ in range(seconds):
                page.clock.run_for(1000)
                page.wait_for_timeout(55)

        ctx.route('**/*', serve)
        page.goto(ORIGIN+'/research?task=task&turn=turn')
        button = page.get_by_role('button', name='登录小红书', exact=True)
        trigger = page.get_by_role('button', name='平台连接', exact=True)
        panel = page.get_by_role('dialog', name='平台连接')
        confirmed = panel.get_by_text('本人已登录', exact=True)
        negative = panel.get_by_text('本人未登录', exact=True)
        expect(button).to_be_visible()
        try:
            if case == 'window-only':
                trigger.click()
                expect(panel.get_by_role('button',name='打开小红书登录窗口')).to_be_visible()
                expect(panel.get_by_role('button',name='获取小红书二维码')).to_have_count(0)
                caps.update(xhs_window_open=True,xhs_window_confirmed=True)
                panel.get_by_role('button',name='刷新登录状态').first.click()
                expect(confirmed).to_be_visible()
                assert 'qr' not in events
                return
            if case in ('return-quick', 'return-error'):
                def return_to_tab():
                    page.evaluate("""() => {
                        for (const state of ['hidden', 'visible']) {
                            Object.defineProperty(document, 'visibilityState', {value:state, configurable:true});
                            document.dispatchEvent(new Event('visibilitychange', {bubbles:true}));
                        }
                    }""")

                trigger.click()
                failed = panel.get_by_text('暂时无法确认本人登录状态。', exact=True)
                expect(failed if case == 'return-error' else negative).to_be_visible()
                login['status'] = 'logged_in'
                if case == 'return-error':
                    return_to_tab()
                    tick(1)
                    assert events.count('status') == 1
                    expect(failed).to_be_visible()
                    tick(8)
                return_to_tab()
                expect(confirmed).to_be_visible(timeout=1800)
                assert events.count('status') == 2 and 'qr' not in events
                return
            if case.startswith('bridge-'):
                caps.update(xhs_window_open=True, xhs_window_confirmed=True)
                trigger.click()
                if case=='bridge-initial':
                    expect(panel.get_by_text('本人登录状态待确认',exact=True)).to_be_visible()
                    tick(13)
                    expect(confirmed).to_be_visible(timeout=900)
                    assert events.count('probe')==2
                    return
                expect(confirmed).to_be_visible()
                if case=='bridge-offline':
                    ctx.set_offline(True)
                    page.wait_for_function('!navigator.onLine')
                elif case!='bridge-error':
                    caps.update(xhs_window_confirmed=False)
                tick(6)
                expect(confirmed).not_to_be_visible(timeout=900)
                caps.update(xhs_window_confirmed=True)
                if case in ('bridge-error','bridge-offline'):
                    expect(panel.get_by_text('本人登录状态待确认', exact=True)).to_be_visible(timeout=900)
                if case=='bridge-offline':
                    ctx.set_offline(False)
                    page.wait_for_function('navigator.onLine')
                    tick(7)
                elif case=='bridge-refresh':
                    panel.get_by_role('button',name='刷新登录状态').click()
                else:
                    tick(13)
                expect(confirmed).to_be_visible(timeout=900)
                assert 3 <= events.count('probe') <= 5 and 'opened' not in events and 'qr' not in events
                assert '点点' not in panel.inner_text()
                return
            if case in ('late-qr', 'stale-qr'):
                trigger.click()
                expect(negative).to_be_visible()
                panel.get_by_role('button',name='获取小红书二维码').click()
                expect(panel.get_by_role('img')).to_be_visible()
                tick(6)
                expect(panel.get_by_role('img')).not_to_be_visible()
                if case == 'late-qr':
                    login.update(status='logged_in')
                    tick(9)
                    expect(confirmed).to_be_visible(timeout=700)
                else:
                    tick(18)
                    before = len(events)
                    tick(10)
                    assert before == len(events)
                assert events.count('qr') == 1 and events.count('status') <= 5
                return
            if case == 'expired-session':
                trigger.click()
                expect(confirmed).to_be_visible()
                login.update(status='not_logged_in')
                tick(20)
                expect(negative).to_be_visible(timeout=700)
                assert 2 <= events.count('status') <= 4
                return
            if case == 'reopen-dialog':
                trigger.click()
                panel.get_by_role('button', name='打开小红书登录窗口').click()
                expect(panel.get_by_text('等待本人确认…')).to_be_visible()
                panel.get_by_role('button', name='关闭',exact=True).click()
                trigger.click()
                expect(negative).to_be_visible()
                tick(2)
                caps.update(xhs_window_confirmed=True)
                tick(8)
                expect(confirmed).to_be_visible(timeout=700)
                assert events.count('opened') == 1 and 'retry' not in events
                return
            button.click()
            expect(page.get_by_text('确认后将自动继续本轮搜索。')).to_be_visible()
            if case == 'hidden':
                page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true})")
                caps.update(xhs_window_confirmed=True)
                tick(8)
                assert events == ['opened']
                page.evaluate("delete document.hidden")
                tick(4)
                expect(page.get_by_text('综合官网和小红书的回答')).to_be_visible()
                assert events.count('retry') == events.count('probe') == 1
                return
            if case == 'other-user':
                owner[0] = 'bob'
            if case == 'late':
                page.clock.fast_forward(121000)
                page.wait_for_timeout(100)
            if case == 'other-turn':
                page.goto(ORIGIN+'/research?task=task&turn=other')
            else:
                page.reload()
            expect(button).to_be_visible()
            tick(2)
            assert not events.count('retry')
            caps.update(xhs_window_confirmed=True)
            tick(6)
            if case in ('late', 'other-user', 'other-turn'):
                assert 'probe' not in events
                assert not events.count('retry')
                return
            expect(page.get_by_text('已确认登录，点击继续搜索。')).to_be_visible(timeout=700)
            assert 'retry' not in events
            page.get_by_role('button', name='已登录，继续搜索').click()
            expect(page.get_by_text('综合官网和小红书的回答')).to_be_visible(timeout=1200)
            assert events.count('retry') == events.count('opened') == 1
        finally:
            print(width, case, events, flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'),
                                headless=True) as browser:
            errors = []
            for width in map(int, os.environ.get('CHECK_WIDTHS', '1366 375').split()):
                for case in os.environ.get('CHECK_CASES', 'window-only return-quick return-error reopen-dialog expired-session reload other-user other-turn late late-qr stale-qr hidden bridge-auto bridge-refresh bridge-error bridge-offline bridge-initial').split():
                    try:
                        run(browser, width, case)
                    except Exception as exc:
                        errors.append((case, str(exc).splitlines()[:3]))
            assert not errors, errors
