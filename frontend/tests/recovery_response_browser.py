"""Incomplete reads, retries and account changes with all network requests intercepted."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

dist = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1]/'dist'))
origin = 'http://localhost:5173'
sid = '00000000-0000-4000-8000-000000000001'
prefs = dict(interests=[], majors=[], schools=[], stages=[])
entry = dict(session_id=sid, round=0, query='示例问题', search_query='面试', model_choice='configured',
             sources=[], leads=[], blocked_sources=[], recovery_tasks=[], exhausted=False, pending_count=0,
             preference_key=json.dumps(prefs, separators=(',',':')))


def run(browser, width, case):
    with browser.new_context(service_workers='block', viewport=dict(width=width, height=980)) as ctx:
        page = ctx.new_page()
        page.set_default_timeout(4000)
        page.add_init_script("localStorage.setItem('digest-setup:alice', 'done')")
        calls, held = [], []
        owner = 'alice'
        broken = True

        def serve(route):
            req = route.request
            if not req.url.startswith(origin+'/'):
                return route.abort()
            path = urlsplit(req.url).path
            key = path.split('/')[-1]
            calls.append(key)
            if path.endswith('/auth/me'):
                data = dict(id=owner, email='x@example.org', is_verified=True, is_active=True)
            elif path.endswith('/xhs/capabilities'):
                data = dict(model_options=['configured'], default_model='configured')
            elif key == 'experience-preferences':
                data = prefs
            elif '/experience-sessions/' in path:
                data = {} if broken and case=='session' else dict(rounds=[entry] if owner=='alice' else [])
            elif key == 'experience-prepare':
                data = dict(memory=dict(term_meanings={}, time_ranges={}, institutions={}))
            elif key == 'experience-round':
                assert req.headers.get('x-workspace-user')=='alice'
                body=req.post_data_json
                data=dict(entry, session_id=body['session_id'], query=body['query'], round=body['round'])
                if body['round']==1:
                    held.append((route,data))
                    return
            elif key in ('items','sources') and '/information-library/' in path:
                data = {} if broken and case==key else dict(items=[],total=0)
            elif key=='latest':
                data = {} if broken and case=='feed' else dict(items=[],version='v1')
            elif key=='wechat-accounts':
                data = {} if broken and case=='accounts' else [dict(id='f',target='a',label='样例公众号')]
            elif key=='follows':
                data = dict(accounts=[], follows=[dict(id='f',enabled=True,platform='wechat',target='a',
                                                        evidence=[],label='样例公众号')])
            elif '/web-api/' in path:
                data=[]
            else:
                return route.fulfill(path=dist/(path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        def click(label):
            page.get_by_role('button',name=label,exact=True).click()

        ctx.route('**/*',serve)
        if case in ('items','sources'):
            page.goto(origin+'/research?scope=private')
            page.locator('#experience-question').fill('面试')
            expect(page.get_by_text('部分资料未能读取，请重试。')).to_be_visible()
            expect(page.get_by_text('没有匹配的已存资料',exact=False)).to_have_count(0)
            broken=False
            click('重试搜索')
            expect(page.get_by_text('没有匹配的已存资料',exact=False)).to_be_visible()
            click('重新搜索')
            expect(page.get_by_role('button',name='重新搜索')).to_be_enabled()
            assert calls.count('items')==calls.count('sources')==3
        elif case in ('feed','accounts'):
            page.goto(origin+'/research/messages?digest=messages')
            if case=='feed':
                expect(page.get_by_text('消息读取失败，请刷新消息。')).to_be_visible()
                expect(page.get_by_text('还没有收到公众号或关键词推送。')).to_have_count(0)
                broken=False
                click('刷新消息')
                expect(page.get_by_text('还没有收到公众号或关键词推送。')).to_be_visible()
            else:
                click('添加公众号')
                panel=page.get_by_role('dialog',name='添加公众号')
                expect(panel.get_by_text('公众号列表读取失败。',exact=False)).to_be_visible()
                expect(panel.get_by_text('还没有关注的公众号。')).to_have_count(0)
                broken=False
                panel.get_by_role('button',name='重试',exact=True).click()
                expect(panel.get_by_text('样例公众号',exact=True)).to_be_visible()
        else:
            page.goto(origin+'/research?session='+sid)
            question=page.locator('#experience-question')
            if case=='session':
                expect(page.get_by_text('搜索记录读取失败。',exact=False)).to_be_visible()
                broken=False
                click('重新读取记录')
            expect(question).to_have_value('示例问题')
            more=page.get_by_role('button',name='继续寻找更多',exact=True)
            expect(more).to_be_enabled()
            more.evaluate('b=>{b.click();b.click()}')
            expect(page.get_by_role('progressbar')).to_be_visible()
            expect(question).to_be_disabled()
            assert calls.count('experience-round')==1 and len(held)==1
            route,data=held[0]
            if case=='switch':
                owner='bob'
                page.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'baoyan.auth-change'}))")
                expect(question).to_have_value('')
                route.fulfill(json=data)
                page.wait_for_timeout(200)
                expect(question).to_have_value('')
                expect(page.get_by_text('第 2 轮',exact=False)).to_have_count(0)
            else:
                route.fulfill(json=data)
                expect(page.get_by_text('第 2 轮',exact=False)).to_be_visible()
                question.fill('新的问题')
                click('开始搜索')
                expect(page.get_by_text('第 1 轮',exact=False)).to_be_visible()
                expect(question).to_have_value('新的问题')
                assert calls.count('experience-round')==2
        assert 'Unexpected Application Error' not in page.locator('body').inner_text()


if __name__=='__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'),
                                headless=True) as browser:
            failures=[]
            for width in (1366,375):
                for case in ('feed','accounts','sources','items','session','switch'):
                    try:
                        run(browser,width,case)
                        print('PASS',width,case,flush=True)
                    except Exception as exc:
                        import traceback
                        failures.append((width,case,traceback.extract_tb(exc.__traceback__)[1].lineno,str(exc)[:220]))
                        print('FAIL',*failures[-1],flush=True)
            assert not failures, failures
