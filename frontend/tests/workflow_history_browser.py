"""Offline Chromium checks for history, composition, and explicit submission after disconnect."""
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import os
from playwright.sync_api import sync_playwright, expect

SITE = 'http://localhost:5173'
ROOT = '/web-api/information-search/workflow'
DIST = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))


def run(browser, width, case):
    with browser.new_context(service_workers='block', viewport={'width': width, 'height': 760}) as ctx:
        page = ctx.new_page()
        page.set_default_timeout(4000)
        errors, posts, reads = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        owner = 'alice'
        card = dict(doc_id='d1', title='甲校官网结果', url='https://example.org/1', summary='原文', platform='official')
        base = dict(state='completed', initial_question='甲大学材料学院导师推荐', scope_version=1,
                    task_id='task', turn_id='a', cards=[card], platform_reasons={'model': 'quota_unavailable'},
                    platform_status={'official': 'partial'}, recovery_tasks=[], questions=[], answer_blocks=[],
                    has_more=True, can_continue=True)
        views = {'a': base, 'b': dict(base, initial_question='乙大学推免', task_id='newtask', turn_id='b',
                                    state='failed', cards=[], has_more=False)}
        if case == 'confirm':
            views['a'] = dict(base, state='awaiting_user', cards=[], questions=[dict(
                field='goals.g1.focus', question='请确认方向', options=['材料'], can_skip=False)])
        if case == 'guide':
            views['a'] = dict(base, state='searching', cards=[])

        def serve(route):
            req = route.request
            if not req.url.startswith(SITE + '/'):
                return route.abort()
            path = urlsplit(req.url).path
            if path.endswith('/auth/me'):
                data = dict(id=owner, email=owner + '@example.org', is_verified=True, is_active=True)
            elif path.endswith('/xhs/capabilities'):
                data = dict(model_options=['configured'], default_model='configured')
            elif path.startswith(ROOT) and req.method == 'POST':
                post = req.post_data_json
                posts.append(post)
                key = post.get('turn_id', 'a')
                views[key] = data = dict(base, turn_id=key, task_id=post.get('task_id', 'task'), cards=[],
                                         has_more=False, scope_version=2)
            elif path.startswith(ROOT + '/tasks/'):
                key = path.split('/')[-1]
                reads.append(key)
                if case == 'history' and key == 'b' and reads.count('b') == 1:
                    return route.abort()
                if key not in views:
                    return route.fulfill(status=404, json={})
                data = views[key]
                if parse_qs(urlsplit(req.url).query).get('offset') == ['10']:
                    data = dict(base, cards=[dict(card, title='第二页资料', doc_id='d11')], has_more=False)
            elif path.startswith('/web-api/'):
                data = []
            else:
                return route.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        ctx.route('**/*', serve)
        page.goto(SITE + '/research?task=task&turn=a')
        button = lambda label: page.get_by_role('button', name=label, exact=True)
        draft = page.get_by_label('追问内容')
        title = page.locator('article h3')
        if case in ('confirm', 'guide'):
            draft = page.get_by_role('textbox', name='请确认方向' if case == 'confirm' else '补充搜索要求', exact=True)
        else:
            expect(title).to_have_text('甲校官网结果')
            expect(page.get_by_text('已找到原文，暂时无法生成总结。')).to_be_visible()
            button('我想追问').click()
        draft.fill('哪位研究电化学')
        if case in ('history', 'other'):
            page.evaluate("""history.pushState({}, '', '/research?task=newtask&turn=b');
                              dispatchEvent(new PopStateEvent('popstate'))""")
            if case == 'history':
                expect(button('重新读取结果')).to_be_visible()
                expect(title).to_have_count(0)
                expect(button('我想追问')).to_be_disabled()
                button('重新读取结果').click()
            expect(page.locator('#workflow-question')).to_have_value('乙大学推免')
            expect(title).to_have_count(0)
            expect(draft).to_have_count(0)
            expect(button('我想追问')).to_be_disabled()
            assert not posts and reads.count('b') == (2 if case == 'history' else 1)
        elif case in ('reload', 'owner', 'next'):
            button('查看更多结果').click()
            expect(title).to_have_text('第二页资料')
            if case == 'owner':
                owner = 'bob'
                views['a'] = dict(base, cards=[dict(card, title='另一账号')])
                page.evaluate("window.dispatchEvent(new Event('baoyan:session-changed'))")
                expect(title).to_have_text('另一账号')
                button('我想追问').click()
                expect(draft).to_have_value('')
            else:
                page.reload()
                expect(title).to_have_text('第二页资料')
                expect(draft).to_have_value('哪位研究电化学')
                if case == 'next':
                    button('发送追问').click()
                    expect(page.get_by_text('本轮没有新增资料，以下是上轮结果。')).to_be_visible()
                    expect(title).to_have_text('第二页资料')
                    button('上一页').click()
                    expect(title).to_have_text('甲校官网结果')
                    assert len(posts) == 1 and posts[0]['displayed_doc_ids'] == ['d11']
        else:
            if case == 'guide':
                page.reload()
                expect(draft).to_have_value('哪位研究电化学')
            submit = button({'confirm': '确认并搜索', 'guide': '发送引导', 'more': '再找一些'}.get(case, '发送追问'))
            ctx.set_offline(True)
            page.wait_for_function('!navigator.onLine')
            submit.click()
            expect(page.get_by_text('提交时未联网，内容未发送。联网后请重新提交。')).to_be_visible()
            expect(draft).to_have_value('哪位研究电化学')
            ctx.set_offline(False)
            page.wait_for_function('navigator.onLine')
            page.wait_for_timeout(350)
            assert not posts, posts
            expect(draft).to_have_value('哪位研究电化学')
            with page.expect_request(lambda r: r.method == 'POST' and ROOT in r.url):
                submit.click()
            assert len(posts) == 1
        assert not errors, errors
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


if __name__ == '__main__':
    with sync_playwright() as pw:
        failures = []
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True) as browser:
            for width in (1366, 375):
                for case in ('history', 'other', 'reload', 'owner', 'next', 'offline', 'confirm', 'guide', 'more'):
                    try:
                        run(browser, width, case)
                        print('PASS', width, case, flush=True)
                    except Exception as exc:
                        import traceback
                        failures.append((width, case, traceback.extract_tb(exc.__traceback__)[1].lineno, str(exc)[:250]))
                        print('FAIL', *failures[-1], flush=True)
        assert not failures, failures
