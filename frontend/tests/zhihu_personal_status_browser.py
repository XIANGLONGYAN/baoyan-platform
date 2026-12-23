"""Verify the user-confirmed Zhihu login state with controlled API responses."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
LOGIN = 'https://www.zhihu.com/signin'


def check(browser, width):
    owner = 'alice'
    statuses = {'alice': 'unknown', 'bob': 'unknown'}
    updates = []
    fail_next = False

    with browser.new_context(viewport={'width': width, 'height': 900}, service_workers='block') as context:
        page = context.new_page()
        page.set_default_timeout(3500)

        def serve(route):
            nonlocal owner, fail_next
            if route.request.url == LOGIN:
                return route.fulfill(content_type='text/html', body='<p>Zhihu login fixture</p>')
            url = urlsplit(route.request.url)
            if url.netloc != 'localhost:5173':
                return route.abort()
            path = url.path.removeprefix('/web-api')
            if not url.path.startswith('/web-api/'):
                file = DIST / path.lstrip('/')
                return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
            if path == '/auth/me':
                if not owner:
                    return route.fulfill(status=401, json={'detail': {'code': 'SESSION_EXPIRED'}})
                data = dict(id=owner, email=owner + '@example.test', is_verified=True)
            elif path == '/information-search/platform-capabilities':
                data = dict(zhihu_search_configured=True, xhs_collection_enabled=True)
            elif path == '/information-search/zhihu-personal-status':
                if route.request.method == 'PUT':
                    if fail_next:
                        fail_next = False
                        return route.fulfill(status=500, json={'detail': {'code': 'SAVE_FAILED'}})
                    payload = route.request.post_data_json
                    updates.append((owner, payload['status']))
                    statuses[owner] = payload['status']
                current = statuses[owner]
                data = dict(status=current, confirmed=current != 'unknown',
                            updated_at=1.0 if current != 'unknown' else None)
            elif path == '/xhs/connection/status':
                data = dict(status='not_logged_in')
            elif path == '/information-search/follows':
                data = dict(follows=[], accounts=[])
            elif path == '/information-search/workflow/tasks/one/turns/initial':
                data = dict(task_id='one', turn_id='initial', scope_version=1, state='completed',
                            questions=[], cards=[], answer_blocks=[], platform_status={}, has_more=False,
                            recovery_tasks=[])
            else:
                data = []
            route.fulfill(json=data)

        context.route('**/*', serve)
        page.goto(SITE + '/research?task=one&turn=initial')

        def open_panel():
            page.get_by_role('button', name='平台连接', exact=True).click()
            dialog = page.get_by_role('dialog', name='平台连接')
            section = dialog.locator('section').filter(has=page.get_by_role('heading', name='知乎', exact=True))
            return dialog, section

        dialog, section = open_panel()
        expect(section.get_by_text('尚未确认知乎登录状态')).to_be_visible()
        login = section.get_by_role('link', name='登录知乎', exact=True)
        expect(login).to_have_attribute('href', LOGIN)
        expect(login).to_have_attribute('target', '_blank')
        expect(section.get_by_role('dialog', name='确认知乎登录状态')).to_have_count(0)

        with page.expect_popup() as opened:
            login.click()
        expect(opened.value).to_have_url(LOGIN)
        opened.value.close()
        confirm = section.get_by_role('dialog', name='确认知乎登录状态')
        expect(confirm.get_by_text('请确认你在知乎官网的登录状态', exact=True)).to_be_visible()
        expect(confirm.get_by_role('link', name='重新打开知乎官网', exact=True)).to_have_attribute('href', LOGIN)
        expect(confirm.get_by_role('button', name='已登录', exact=True)).to_be_visible()
        expect(confirm.get_by_role('button', name='未登录', exact=True)).to_be_visible()

        with page.expect_response(lambda r: r.url.endswith('/information-search/zhihu-personal-status') and r.request.method == 'PUT'):
            confirm.get_by_role('button', name='已登录', exact=True).click()
        expect(section.get_by_text('本人已登录', exact=True)).to_be_visible()
        expect(section.get_by_text('本人确认', exact=True)).to_be_visible()
        expect(section.get_by_role('dialog', name='确认知乎登录状态')).to_have_count(0)
        assert updates == [('alice', 'logged_in')]

        page.reload()
        dialog, section = open_panel()
        expect(section.get_by_text('本人已登录', exact=True)).to_be_visible()

        login = section.get_by_role('link', name='登录知乎', exact=True)
        with page.expect_popup() as opened:
            login.click()
        opened.value.close()
        confirm = section.get_by_role('dialog', name='确认知乎登录状态')
        fail_next = True
        with page.expect_response(lambda r: r.url.endswith('/information-search/zhihu-personal-status') and r.request.method == 'PUT'):
            confirm.get_by_role('button', name='未登录', exact=True).click()
        expect(confirm.get_by_role('alert')).to_contain_text('保存失败')
        expect(section.get_by_text('本人已登录', exact=True)).to_be_visible()
        expect(confirm).to_be_visible()
        with page.expect_response(lambda r: r.url.endswith('/information-search/zhihu-personal-status') and r.request.method == 'PUT'):
            confirm.get_by_role('button', name='未登录', exact=True).click()
        expect(section.get_by_text('本人未登录', exact=True)).to_be_visible()
        assert updates == [('alice', 'logged_in'), ('alice', 'not_logged_in')]

        owner = 'bob'
        page.reload()
        dialog, section = open_panel()
        expect(section.get_by_text('尚未确认知乎登录状态')).to_be_visible()
        owner = 'alice'
        page.reload()
        dialog, section = open_panel()
        expect(section.get_by_text('本人未登录', exact=True)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


if __name__ == '__main__':
    import traceback
    failures = []
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True) as browser:
            for width in (1366, 375):
                try:
                    check(browser, width)
                    print('PASS', width, flush=True)
                except Exception as exc:
                    failures.append((width, traceback.format_exc()))
                    print('FAIL', width, str(exc).splitlines()[0][:160], flush=True)
    assert not failures, failures
