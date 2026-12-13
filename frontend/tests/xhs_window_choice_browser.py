"""Offline interactions for choosing a login method and leaving a pending window request."""
from pathlib import Path
import os
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

SITE = 'http://localhost:5173'
AUTH = '/web-api/local-preview/diandian/authorize'
PATH = '/web-api/information-search/workflow/tasks/task/turns/turn'
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='


def run(browser, width, case):
    with browser.new_context(service_workers='block', viewport={'width': width, 'height': 950}) as ctx:
        page = ctx.new_page()
        page.set_default_timeout(3400)
        events, errors = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        owner = 'alice'
        other = PATH.replace('/turns/turn', '/turns/other')
        receipt = dict(goal_id='g', question='当前问题', status='unavailable', authorization_url=AUTH,
                       reason='DIANDIAN_LOGIN_REQUIRED', answer='', references=[])
        view = dict(state='completed', initial_question='示例大学', scope_version=1, task_id='task',
                    turn_id='turn', cards=[], questions=[], platform_status={'xiaohongshu': 'unavailable'},
                    xhs_search_mode='diandian', answer_blocks=[dict(text='原有官网信息', citations=[])],
                    diandian_reports=[receipt], recovery_tasks=[])
        caps = dict(xhs_local_login=True, xhs_collection_enabled=True, xhs_window_open=False,
                    xhs_window_confirmed=case in ('closed', 'independent'))

        def serve(route):
            req = route.request
            if not req.url.startswith(SITE + '/'):
                return route.abort()
            path = urlsplit(req.url).path
            if path.endswith('/auth/me'):
                data = dict(id=owner, email='sample@example.org', is_verified=True, is_active=True)
            elif path.endswith('/xhs/capabilities'):
                data = dict(collection_enabled=True, model_configured=True,
                            default_model='deepseek-flash', model_options=['deepseek-flash'])
            elif path in (PATH, other):
                data = view if path == PATH else dict(view, turn_id='other', initial_question='另一问题', diandian_reports=[])
            elif path.endswith('/platform-capabilities'):
                data = caps
            elif path.endswith('/xhs/connection/status'):
                events.append('personal')
                data = dict(status='logged_in' if case == 'independent' else 'not_logged_in')
            elif path.endswith('/xhs/connection/qr'):
                events.append('qr')
                data = dict(qr_id='sample', image=PNG, expires_at=4102444800)
            elif path == AUTH:
                events.append('opened')
                caps['xhs_window_open'] = True
                data = dict(status='opened')
            elif path.startswith('/web-api/'):
                data = []
            else:
                return route.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        ctx.route('**/*', serve)
        page.goto(SITE + '/research?task=task&turn=turn')
        login = page.get_by_role('button', name='登录小红书', exact=True)
        expect(login).to_be_visible()
        panel = page.get_by_role('dialog', name='平台连接')
        window = panel.get_by_role('button', name='打开小红书登录窗口', exact=True)
        qr = panel.get_by_role('button', name='获取小红书二维码', exact=True)
        trigger = page.get_by_role('button', name='平台连接', exact=True)
        if case != 'task':
            trigger.click()
            expect(panel.get_by_role('heading', name='小红书', exact=True)).to_have_count(1)
            expect(panel.get_by_text('本人已登录' if case == 'independent' else '本人未登录', exact=True)).to_be_visible()
            assert 'personal' in events
        if case == 'independent':
            expect(window).to_have_count(0)
            expect(qr).to_have_count(0)
        elif case == 'choose-window':
            window.click()
            expect(panel.get_by_text('等待本人确认…')).to_be_visible()
            expect(qr).to_have_count(0)
            expect(panel.get_by_role('button', name='刷新登录状态')).to_have_count(0)
            expect(window).to_be_disabled()
            assert events.count('opened') == 1 and 'qr' not in events
        elif case == 'choose-qr':
            expect(window).to_be_visible()
            qr.click()
            expect(panel.get_by_role('img', name='小红书登录二维码')).to_be_visible()
            expect(window).to_have_count(0)
            assert events.count('qr') == 1 and 'opened' not in events
        elif case == 'closed':
            expect(panel.get_by_text('本人已登录', exact=True)).to_have_count(0)
            expect(qr).to_be_enabled()
        else:
            if case != 'task':
                expect(window).to_be_enabled()
            ctx.set_offline(True)
            page.wait_for_function('!navigator.onLine')
            (login if case == 'task' else window).click()
            expect(page.get_by_text('登录窗口未能打开。')).to_be_visible()
            if case == 'panel':
                panel.get_by_role('button', name='关闭', exact=True).click()
            elif case == 'account':
                owner = 'bob'
                page.evaluate("dispatchEvent(new Event('baoyan:session-changed'))")
                expect(panel).to_have_count(0)
            else:
                page.evaluate("""history.pushState({}, '', '/research?task=task&turn=other');
                                 dispatchEvent(new PopStateEvent('popstate'))""")
                expect(login).to_have_count(0)
            ctx.set_offline(False)
            page.wait_for_function('navigator.onLine')
            page.wait_for_timeout(360)
            assert 'opened' not in events
            assert not page.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('baoyan.xhs-pending.'))")
        assert not errors, errors
        assert '点点' not in page.locator('body').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True) as browser:
            for width in (1366, 375):
                for case in ('panel', 'task', 'account', 'closed', 'independent', 'choose-window', 'choose-qr'):
                    run(browser, width, case)
                    print('PASS', width, case, flush=True)
