"""A stale or same-name subscription must not redirect a user to another verification link."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
LABEL = '同名测试号'


def verify(browser, width, *, disappears):
    accounts = [dict(id=name, label=LABEL, target='biz:' + name) for name in ('other', 'chosen')]
    follows = [
        dict(id=a['id'], label=LABEL, platform='wechat', enabled=False, error='VERIFICATION_REQUIRED',
             evidence=[], verification=dict(url='https://mp.weixin.qq.com/s/' + a['id'],
                                            token=a['id'], rechecking=False))
        for a in accounts
    ]
    opening = False
    unexpected = []

    def serve(route):
        request = route.request
        path = urlsplit(request.url).path
        if not request.url.startswith(SITE + '/') or (
            path.startswith('/web-api/information-search/') and request.method != 'GET'
        ):
            unexpected.append(path)
            return route.abort()
        if not path.startswith('/web-api/'):
            file = DIST / path.lstrip('/')
            return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
        if path.endswith('/auth/me'):
            return route.fulfill(json=dict(id='test', email='test@example.invalid', is_active=True, is_verified=True))
        if path.endswith('/wechat-accounts'):
            return route.fulfill(json=accounts)
        if path.endswith('/information-search/follows'):
            # Opening the dialog refetches the list after the user clicked a cached row.
            rows = follows[:1] if opening and disappears else follows
            return route.fulfill(json=dict(accounts=[], follows=rows))
        if path.endswith(('/wechat-articles', '/wechat-inbox', '/wechat-suggestions', '/xhs/tasks')):
            return route.fulfill(json=[])
        return route.fulfill(json=dict(items=[], total=0, unread=0, subscriptions=[], targets=[]))

    with browser.new_context(viewport={'width': width, 'height': 800}, service_workers='block') as context:
        context.route('**/*', serve)
        page = context.new_page()
        page.goto(SITE + '/research/messages?digest=messages&tools=wechat')
        opener = page.locator('#wechat-follow-chosen').get_by_role('button', name='查看查新状态')
        expect(opener).to_be_visible()
        opener.focus()
        opening = True
        page.keyboard.press('Enter')
        dialog = page.get_by_role('dialog', name='管理定时关注')
        expect(dialog).to_be_visible()
        originals = dialog.get_by_role('link', name='打开微信原文')
        if disappears:
            expect(originals).to_have_count(1)
            expect(originals).to_have_attribute('href', follows[0]['verification']['url'])
            # Check after the updated list has painted, not during the opening frame.
            page.evaluate('() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
            expect(dialog.get_by_role('button', name='关闭', exact=True)).to_be_focused()
        else:
            expect(originals).to_have_count(2)
            chosen = dialog.locator('a[href="' + follows[1]['verification']['url'] + '"]')
            expect(chosen).to_be_focused()
            expect(chosen).to_be_in_viewport()
            page.keyboard.press('Escape')
            expect(opener).to_be_focused()
        assert not unexpected


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for width in (1440, 375):
                for disappears in (False, True):
                    verify(browser, width, disappears=disappears)
                    print(f'{width}px disappears={disappears} OK', flush=True)
