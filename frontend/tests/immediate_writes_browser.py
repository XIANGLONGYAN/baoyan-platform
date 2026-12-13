"""Local generated fixture. Requests are fulfilled in the test; never connects to a server."""
from pathlib import Path
from urllib.parse import urlsplit
import os

from playwright.sync_api import expect, sync_playwright

SITE = 'http://localhost:5173'
DIST = Path(os.environ.get('WORKFLOW_TEST_DIST',Path(__file__).resolve().parents[1]/'dist'))
TASK = '/web-api/information-search/workflow/tasks/'
SEARCH = '/research?task=task&turn=a'
MESSAGES = '/research/messages?digest=messages&tools=wechat'


TARGETS = {
    'book': ('POST', TASK+'task/turns/a/cards/d1'),
    'cross': ('POST', TASK+'task/turns/a/cards/d1'),
    'remove': ('DELETE', '/web-api/information-search/follows/acct'),
    'pause': ('PATCH', '/web-api/information-search/follows/acct'),
    'unfollow': ('DELETE', '/web-api/information-search/follows/acct'),
    'mark': ('POST', '/web-api/information-search/wechat-inbox/7/read'),
    'article': ('POST', '/web-api/information-search/wechat-articles/art/read'),
    'stop': ('DELETE', '/web-api/information-messages/subscriptions'),
    'save': ('PUT', '/web-api/information-messages/subscriptions'),
}


def run(browser, case, width, leave):
    with browser.new_context(service_workers='block', viewport={'width': width, 'height': 832}) as ctx:
        page = ctx.new_page()
        page.set_default_timeout(2300)
        calls = []
        errors = []
        page.on('pageerror',lambda err:errors.append(str(err)))
        page.on('dialog', lambda dialog: dialog.accept())
        owner = 'alice'

        def serve(route):
            req=route.request
            if not req.url.startswith(SITE+'/'):
                return route.abort()
            p=urlsplit(req.url).path
            key=p.split('/')[-1]
            if not p.startswith('/web-api/'):
                return route.fulfill(path=DIST/(p.lstrip('/') if p.startswith('/assets/') else 'index.html'))
            if req.method!='GET':
                if p not in ('/web-api/notices/following/check','/web-api/xhs/connection/status'):
                    calls.append((req.method,p,req.headers.get('x-workspace-user')))
                data={'id':'saved'}
            elif p.endswith('/auth/me'):
                data=dict(id=owner,email='a@example.org',is_verified=True,is_active=True)
            elif p.endswith('/xhs/capabilities'):
                data=dict(model_options=['configured'],default_model='configured')
            elif p.startswith(TASK):
                card=dict(doc_id='d1',title='结果'+key,url='https://example.org/'+key,summary='原文',platform='official',goal_id='g1')
                data=dict(state='completed',initial_question='大学材料学院',scope_version=1,task_id=p.split('/')[-3],turn_id=key,cards=[card],
                          platform_status={'official':'complete'},recovery_tasks=[],questions=[],answer_blocks=[],has_more=False,can_continue=True)
            elif key=='wechat-accounts':
                data=[dict(id='acct',target='biz:fixture',label='合成公众号')]
            elif key=='follows':
                data=dict(accounts=[],follows=[dict(id='acct',enabled=True,platform='wechat',label='合成公众号',evidence=[],recurring_enabled=True,recurring_available=True,updates_available=True)])
            elif key=='wechat-inbox':
                data=[dict(id=7,title='合成消息',label='合成公众号',found=1234567,is_read=False,url='https://mp.weixin.qq.com/s/test',excerpt='原文')]
            elif key=='wechat-articles':
                data=[dict(id='art',target='biz:fixture',title='测试文章',url='https://mp.weixin.qq.com/s/test',excerpt='合成',is_read=False)]
            elif key=='following':
                data=dict(targets=[])
            elif key=='sources':
                data=dict(subscriptions=[dict(source='wechat',keywords=['推免'])],sources=[])
            elif key in ('alerts','feed','platform','zhihu-inbox'):
                data=dict(items=[],total=0)
            else:
                data=[]
            route.fulfill(json=data)
        ctx.route('**/*',serve)

        def button(name):
            return page.get_by_role('button',name=name,exact=True)

        def nav(path):
            page.evaluate("path=>{history.pushState({},'',path);dispatchEvent(new PopStateEvent('popstate'));}",path)

        start=SEARCH if case in ('book','remove','pause','cross') else MESSAGES
        page.goto(SITE+start)
        if case in ('remove','pause'):
            button('平台连接').click()
            button('管理公众号关注').click()
        if case in ('stop','save'):
            button('导入微信消息').click()
            button('收件关键词').click()
        click = page.get_by_role('link', name='测试文章') if case=='article' else button(dict(
            stop='停止此来源提醒',save='保存订阅',book='收藏',remove='移除',pause='暂停持续更新',cross='收藏',mark='标记已读',unfollow='解除关注',
        )[case])
        expect(click).to_be_visible()
        if case == 'article':
            # The click still fires the React read handler. Do not open an external tab.
            click.evaluate("a=>a.addEventListener('click',event=>event.preventDefault())")
        ctx.set_offline(True)
        page.wait_for_function('()=>!navigator.onLine')
        click.click()
        error=page.get_by_role('alert').filter(has_text='当前离线，操作未提交')
        expect(error).to_be_visible()
        assert not calls
        if leave:
            if case in ('remove','pause','stop','save'):
                page.keyboard.press('Escape')
            if case=='cross':
                owner='bob'
                page.evaluate("window.dispatchEvent(new Event('baoyan:session-changed'))")
            else:
                nav('/research?task=second&turn=b')
        ctx.set_offline(False)
        page.wait_for_function('()=>navigator.onLine')
        if leave and case!='cross':
            expect(page.locator('article h3')).to_have_text('结果b')
        elif case=='cross':
            expect(page.get_by_role('button', name='平台连接', exact=True)).to_be_visible()
        page.wait_for_timeout(280)
        assert not calls, calls
        if not leave:
            with page.expect_request(lambda req: (req.method, urlsplit(req.url).path)==TARGETS[case]):
                click.click()
            expect(error).to_have_count(0)
            if case=='book':
                expect(page.get_by_role('link',name='查看已收藏资料')).to_be_visible()
            page.wait_for_timeout(170)
            assert calls==[(*TARGETS[case],'alice')], calls
        else:
            expect(error).to_have_count(0)
            expect(page.get_by_role('link',name='查看已收藏资料')).to_have_count(0)
        assert not errors, errors


if __name__=='__main__':
    with sync_playwright() as pw:
        failures=[]
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True) as browser:
            for leave,width in ((True,1366),(False,375)):
                for case in TARGETS:
                    if case=='cross' and not leave:
                        continue
                    try:
                        run(browser,case,width,leave)
                        print('PASS',width,case,'leave' if leave else 'retry',flush=True)
                    except Exception as exc:
                        import traceback
                        failures.append((case,width,traceback.extract_tb(exc.__traceback__)[1].lineno,str(exc)[:250]))
                        print('FAIL',failures[-1],flush=True)
        assert not failures, failures
