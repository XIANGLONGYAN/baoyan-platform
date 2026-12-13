"""Fresh isolated browser. Hold /auth/me while a different tab changes the session."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
PATH = '/web-api/information-search/workflow/tasks/task/turns/first'
SECRET = '仅供原账号查看的合成结果'


def verify(browser, mode):
    context = browser.new_context(service_workers='block')
    page = context.new_page()
    checks, requests, unconfirmed, errors = [], [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    owner = 'alice'
    hold = True

    def user():
        return dict(id=owner, email=owner+'@example.org', is_verified=True, is_active=True)

    def serve(route):
        req = route.request
        assert req.url.startswith(SITE + '/')
        path = urlsplit(req.url).path
        if path == '/other-tab':
            return route.fulfill(content_type='text/html', body='<html></html>')
        if path.endswith('/auth/me'):
            if hold:
                checks.append(route)
                return
            return route.fulfill(json=user())
        if path.startswith('/web-api/auth/'):
            return route.fulfill(json={})
        if path.startswith('/web-api/'):
            entry = (path, req.headers.get('x-workspace-user'))
            requests.append(entry)
            if checks:
                unconfirmed.append(entry)
                return route.fulfill(status=403, json={})
            if path == PATH:
                if owner != 'alice':
                    return route.fulfill(status=404, json={})
                return route.fulfill(json=dict(state='completed', task_id='task', turn_id='first', scope_version=1,
                                               cards=[], questions=[], platform_status={}, recovery_tasks=[],
                                               has_more=False, can_continue=True,
                                               answer_blocks=[dict(text=SECRET, citations=[])]))
            if path.endswith('/xhs/capabilities'):
                return route.fulfill(json=dict(collection_enabled=True, model_configured=True,
                                               default_model='deepseek-flash', model_options=['deepseek-flash']))
            return route.fulfill(json=[])
        return route.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))

    def waiting():
        for _ in range(100):
            if checks:
                break
            page.wait_for_timeout(50)
        assert checks
        page.wait_for_timeout(650)
        assert not unconfirmed, unconfirmed
        assert SECRET not in page.locator('body').text_content()

    def release(status=200):
        nonlocal hold
        hold = False
        while checks:
            checks.pop().fulfill(status=status, json=user() if status == 200 else {})

    try:
        context.route('**/*', serve)
        page.goto(SITE + '/research?task=task&turn=first')
        waiting()
        release()
        expect(page.get_by_text(SECRET, exact=True)).to_be_visible()
        assert (PATH, 'alice') in requests
        page.evaluate("sessionStorage.setItem('baoyan.test-draft','private-draft')")
        other = context.new_page()
        other.goto(SITE + '/other-tab')
        if mode != 'same':
            owner = 'bob'
        hold = True
        other.evaluate("localStorage.setItem('baoyan.auth-change', crypto.randomUUID())")
        waiting()
        assert page.evaluate("sessionStorage.getItem('baoyan.test-draft')") is None
        requests.clear()
        if mode == 'expired':
            release(401)
            page.wait_for_url('**/login?*')
            assert SECRET not in page.locator('body').text_content()
            assert not requests
            return
        if mode == 'retry':
            release(503)
            expect(page.get_by_role('alert')).to_be_visible()
            page.wait_for_timeout(500)
            assert not requests and SECRET not in page.locator('body').text_content()
            page.get_by_role('button', name='重新连接').click()
        else:
            release()
        page.wait_for_function("owner=>sessionStorage.getItem('baoyan.draft-owner')===owner", arg=owner)
        for _ in range(80):
            if (PATH, owner) in requests:
                break
            page.wait_for_timeout(50)
        assert (PATH, owner) in requests
        assert all(account == owner for _, account in requests), requests
        if owner == 'alice':
            expect(page.get_by_text(SECRET, exact=True)).to_be_visible()
        else:
            assert SECRET not in page.locator('body').text_content()
        assert not errors, errors
    finally:
        while checks:
            checks.pop().abort()
        context.unroute_all(behavior='ignoreErrors')
        context.close()


if __name__ == '__main__':
    with sync_playwright() as pw, pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
        for mode in ('same', 'switch', 'retry', 'expired'):
            verify(browser, mode)
            print(mode, 'PASS no private requests before identity confirmation', flush=True)
