"""Offline pagination checks against the built workbench. No real account or search."""
from pathlib import Path
import os
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import expect, sync_playwright

DIST = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
ORIGIN = 'http://localhost:5173'
ROOT = '/web-api/information-search/workflow'


def result(n):
    return dict(doc_id=f'd{n}',goal_id='g',title=f'资料{n}号',summary='摘要',platform='official',
                url=f'https://sample.example.org/record/{n}',retrieval_method='official_reader')


def run(browser, width, case):
    with browser.new_context(viewport=dict(width=width,height=940), service_workers='block') as ctx:
        page = ctx.new_page()
        page.set_default_timeout(2800)
        posted, held, requests, errors = [], [], [], []
        page.on('pageerror', lambda error:errors.append(str(error)))
        initial = dict(state='completed', initial_question='示例大学',scope_version=1,task_id='task',
                       turn_id='original',cards=[result(i) for i in range(1,11)],questions=[],
                       answer_blocks=[],platform_status={},recovery_tasks=[],has_more=True,can_continue=True)
        records = {'original':initial}
        owner = ['alice']

        def serve(route):
            req=route.request
            url=urlsplit(req.url)
            if not req.url.startswith(ORIGIN+'/'):
                return route.abort()
            p=url.path
            if p.endswith('/auth/me'):
                data = dict(id=owner[0],email='sample@example.org',is_verified=True,is_active=True)
            elif p.endswith('/xhs/capabilities'):
                data=dict(collection_enabled=True, model_configured=True,
                          default_model='deepseek-flash',model_options=['deepseek-flash'])
            elif p==ROOT+'/turns':
                posted.append(req.post_data_json)
                key=posted[-1]['turn_id']
                data=records[key]=dict(initial,task_id=posted[-1]['task_id'],turn_id=key,
                    scope_version=len(posted)+1,cards=[],has_more=False)
                if len(posted)>1 or case=='late':
                    data.update(answer_blocks=[dict(text='新结果',citations=[])])
                elif case=='failed':
                    data.update(state='failed')
                elif case=='cancelled':
                    data.update(state='cancelled')
            elif p.startswith(ROOT+'/tasks/'):
                key=p.split('/')[-1]
                if owner[0]!='alice':
                    return route.fulfill(status=404,json={})
                assert req.headers.get('x-workspace-user')=='alice'
                offset=int(parse_qs(url.query).get('offset',['0'])[0])
                data=records[key]
                if key=='original':
                    requests.append(offset)
                    if offset==10:
                        data=dict(initial,cards=[result(11)],has_more=False)
                        if case=='offline' and requests.count(10)==1:
                            return route.abort()
                        if case in ('late','switch','repeat') and requests.count(10)==1:
                            held.append((route,data))
                            return
            elif p.startswith('/web-api/'):
                data=[]
            else:
                return route.fulfill(path=DIST/(p.lstrip('/') if p.startswith('/assets/') else 'index.html'))
            route.fulfill(json=data)

        ctx.route('**/*', serve)
        page.goto(ORIGIN+'/research?task=task&turn=original')
        more=page.get_by_role('button',name='查看更多结果',exact=True)
        first=page.locator('article h3').filter(has_text='资料1号')
        last=page.locator('article h3').filter(has_text='资料11号')
        expect(first).to_be_visible(timeout=3200)
        if case in ('empty','failed','cancelled'):
            page.get_by_role('button',name='我想追问').click()
            page.get_by_label('追问内容').fill('其中谁研究光催化？')
            page.get_by_role('button',name='发送追问').click()
            expect(page.get_by_text('上轮结果',exact=False).first).to_be_visible(timeout=3200)
            expect(page.get_by_role('progressbar')).to_have_count(0)
        current_url=page.url
        if case in ('late','switch','repeat'):
            with page.expect_request('**/original?offset=10'):
                more.evaluate('b=>{b.click();b.click()}')
            page.wait_for_timeout(150)
            assert requests.count(10)==1 and len(held)==1, requests
            route,data=held[0]
            if case=='late':
                page.get_by_label('你想了解什么？').fill('新学校')
                page.get_by_role('button',name='开始搜索',exact=True).click()
                expect(page.get_by_text('新结果')).to_be_visible()
            elif case=='switch':
                owner[0]='bob'
                page.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'baoyan.auth-change'}))")
                expect(first).to_have_count(0)
            route.fulfill(json=data)
            page.wait_for_timeout(200)
            if case!='repeat':
                expect(last).to_have_count(0)
                if case=='late':
                    expect(page.get_by_text('新结果')).to_be_visible()
                assert not errors, errors
                return
        else:
            more.click()
            if case=='offline':
                expect(first).to_be_visible()
                expect(page.get_by_text('未能翻页，请重试。')).to_be_visible(timeout=1500)
                more.click()
        expect(last).to_be_visible(timeout=2100)
        assert page.url==current_url and requests.count(10)==(2 if case=='offline' else 1), requests
        expect(page.get_by_role('button',name='上一页',exact=True)).to_be_enabled()
        if case in ('empty','failed','cancelled'):
            page.get_by_label('追问内容').fill('第一位研究什么？')
            page.get_by_role('button',name='发送追问').click()
            expect(page.get_by_text('新结果')).to_be_visible()
            assert posted[1]['task_id']=='task' and posted[1]['expected_scope_version']==2
            assert posted[1]['displayed_turn_id']=='original' and posted[1]['displayed_doc_ids']==['d11']
        else:
            page.get_by_role('button',name='上一页',exact=True).click()
            expect(first).to_be_visible()
            expect(page.get_by_text('未能翻页，请重试。')).to_have_count(0)
            assert requests.count(0)==2 and not posted, requests
        assert not errors,errors


if __name__=='__main__':
    with sync_playwright() as pw:
        failures=[]
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True) as browser:
            for width in map(int,os.environ.get('PAGE_WIDTHS','1366 375').split()):
                for case in os.environ.get('PAGE_CASES','empty failed cancelled offline repeat late switch').split():
                    try:
                        run(browser,width,case)
                        print('PASS',width,case,flush=True)
                    except Exception as exc:
                        import traceback
                        failures.append((width,case,traceback.extract_tb(exc.__traceback__)[1].lineno,str(exc)[:160]))
                        print('FAIL',*failures[-1],flush=True)
        assert not failures,failures
