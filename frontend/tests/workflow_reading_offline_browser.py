"""A disconnected consent click must never be replayed later on a different search."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

SITE = 'http://localhost:5173'
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
URL = 'https://www.zhihu.com/question/123/answer/456'


def run(browser, case):
    with browser.new_context(service_workers='block') as ctx:
        page = ctx.new_page()
        page.set_default_timeout(4000)
        calls, errors = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        first = dict(state='completed', initial_question='甲题', task_id='task', turn_id='a',
                     scope_version=1, cards=[], answer_blocks=[], questions=[], platform_status={'zhihu': 'partial'},
                     platform_reasons={}, recovery_tasks=[], has_more=False, can_continue=True,
                     zhihu_candidates=[dict(title='待补读原文', url=URL)])
        item = dict(id='fixture', revision=1, kind='zhihu', active=True, url=URL, snapshot_sha256='abcd',
                    snapshot=dict(text='模拟原文', warnings=['个人浏览器读取的正文']))

        def route(r):
            req = r.request
            if not req.url.startswith(SITE + '/'):
                return r.abort()
            path = urlsplit(req.url).path
            key = path.split('/')[-1]
            if path.endswith('/auth/me'):
                out = dict(id='alice', email='a@example.org', is_active=True, is_verified=True)
            elif path.endswith('/xhs/capabilities'):
                out = dict(model_options=['configured'], default_model='configured')
            elif key == 'a':
                out = first
            elif key == 'b':
                out = dict(first, task_id='other', turn_id='b', initial_question='乙题', zhihu_candidates=[])
            elif key in ('reading', 'links'):
                calls.append(key)
                out = dict(text='演示文字', quotes=[]) if key == 'reading' else item
            elif key == 'fixture':
                out = item
            elif path.startswith('/web-api/'):
                out = []
            else:
                return r.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            return r.fulfill(json=out)

        ctx.route('**/*', route)
        page.goto(SITE + '/research?task=task&turn=a')
        save = page.get_by_role('button', name='收藏待补读')
        ask = page.get_by_role('button', name='用模型补充回答')
        expect(save).to_be_visible()
        if case != 'save':
            save.click()
            expect(ask).to_be_visible()
        before = [] if case == 'save' else ['links']
        assert calls == before
        ctx.set_offline(True)
        page.wait_for_function('!navigator.onLine')
        (save if case == 'save' else ask).click()
        expect(page.get_by_text('提交时未联网，内容未发送。联网后请重新提交。')).to_be_visible()
        if case != 'retry':
            page.evaluate("""history.pushState({}, '', '/research?task=other&turn=b');
                             dispatchEvent(new PopStateEvent('popstate'))""")
            expect(save).to_have_count(0)
            expect(ask).to_have_count(0)
        ctx.set_offline(False)
        page.wait_for_function('navigator.onLine')
        if case != 'retry':
            expect(page.locator('#workflow-question')).to_have_value('乙题')
        page.wait_for_timeout(350)
        assert calls == before
        if case == 'retry':
            ask.click()
            expect(page.get_by_text('我的收藏 · 补充回答')).to_be_visible()
            assert calls == ['links', 'reading']
        assert not errors, errors


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True) as browser:
            for case in ('save', 'supplement', 'retry'):
                run(browser, case)
                print('PASS', case, flush=True)
