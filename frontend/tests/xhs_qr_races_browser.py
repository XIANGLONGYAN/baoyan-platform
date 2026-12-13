"""Synthetic, intercepted browser checks for QR lifetime and overlapping login actions."""
import os
import json
from pathlib import Path
import time
from email.utils import formatdate
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='


def check(browser, width, case):
    with browser.new_context(viewport={'width': width, 'height': 900}, service_workers='block') as context:
        page = context.new_page()
        page.set_default_timeout(4000)
        statuses, qrs, held, retries, recovered = [], [], [], [], []
        turn_path = '/information-search/workflow/tasks/test/turns/initial'
        login_path = '/xhs/tasks/' + 'b' * 32
        task = dict(id='b'*32, status='failed', request={'mode':'collect','keywords':['导师评价']},
                    result={}, error={'code':'LOGIN_REQUIRED'},created_at='2026-11-24T00:00:00Z',
                    login_retry_available=True, login_demo_qr_available=True, login_retry_exhausted=False)
        view = dict(task_id='test',turn_id='initial',scope_version=1,state='completed',questions=[],
                    cards=[],answer_blocks=[],platform_status={},has_more=False,can_continue=False,
                    recovery_tasks=[task['id']])

        owner = 'alice'
        checks = []
        def serve(route):
            url = urlsplit(route.request.url)
            if url.netloc != 'localhost:5173':
                return route.abort()
            path = url.path.removeprefix('/web-api')
            if not url.path.startswith('/web-api/'):
                asset = DIST / path.lstrip('/')
                return route.fulfill(path=asset if asset.is_file() else DIST/'index.html')
            if path == '/auth/me':
                data = dict(id=owner,email='a@example.test',is_verified=True)
            elif path == '/xhs/capabilities':
                data = dict(model_options=['deepseek-flash'],default_model='deepseek-flash')
            elif path == '/information-search/platform-capabilities':
                data = dict(zhihu_search_configured=False,xhs_collection_enabled=True)
            elif path == '/information-search/follows':
                data = dict(follows=[],accounts=[])
            elif path == '/xhs/connection/status':
                statuses.append(time.monotonic())
                if case in ('prior-status', 'personal-expiry') and len(statuses)==1:
                    held.append(route)
                    return
                data = dict(status='logged_in' if case in ('prior-status', 'personal-expiry') else 'not_logged_in')
            elif path == turn_path:
                if case in ('restore-stopped','restore-ready','restore-network') and not held:
                    held.append(route)
                    return
                if route.request.method=='DELETE':
                    view.update(state='cancelled')
                    return route.fulfill(status=204)
                if owner != 'alice':
                    return route.fulfill(status=404, json={'detail': 'missing'})
                data = view
            elif path == turn_path + '/recover':
                recovered.append(path)
                data = {**view,'recovery_tasks':[]}
            elif path == login_path:
                checks.append(route.request.headers.get('x-workspace-user'))
                if case in ('stale-check','stale-refresh') and len(checks)==2:
                    held.append(route)
                    return
                data = task
            elif path in (login_path+'/demo-login-qr','/xhs/connection/qr'):
                qrs.append(url.query)
                if case in ('late-open','switch-late') and len(qrs)==1:
                    held.append(route)
                    return
                if case in ('prior-status', 'already-signed'):
                    return route.fulfill(json=dict(qr_id=None,image=None,expires_at=None))
                # Never alter the workstation clock. Compare a server clock either
                # ten minutes ahead or behind with the client clock.
                now = int(time.time()) + (600 if case=='stale' else -600 if 'skew' in case else 0)
                stale = case=='stale' or (case in ('stale-check','stale-refresh') and len(qrs)==1)
                data = dict(qr_id='new' if url.query else 'first', image=PNG,
                            expires_at=now + (-3 if stale else 5 if case.endswith('-expiry') else 60))
                return route.fulfill(json=data, headers={'Date':formatdate(now,usegmt=True)})
            elif path == login_path + '/retry-login':
                retries.append(time.monotonic())
                if case == 'busy' and len(retries)==1:
                    return route.fulfill(status=429,json={'detail':{'code':'LOGIN_PROBE_BUSY'}})
                if case == 'confirm-expiry':
                    held.append(route)
                    return
                if case in ('busy', 'already-signed'):
                    data = dict(status='succeeded')
                else:
                    return route.fulfill(status=409,json={'detail':{'code':'LOGIN_NOT_READY'}})
            else:
                data = []
            route.fulfill(json=data)

        page.route('**/*',serve)
        if case in ('stopped','restore-stopped','stopping','stopped-qr','restore-ready','restore-network'):
            if case!='stopped-qr':
                task.update(status='succeeded', error=None)
            if case in ('restore-stopped','restore-ready','restore-network'):
                page.add_init_script('sessionStorage.setItem("baoyan.workflow-search.alice",'+
                                     json.dumps(json.dumps(
                                         dict(question='合成问题',current=view,display=view,offset=0,saved={})))+')')
            if case not in ('restore-ready','restore-network'):
                view.update(state='reading' if case=='stopping' else 'cancelled')
            page.goto(SITE+'/research?task=test&turn=initial')
            if case=='stopping':
                page.get_by_role('button',name='取消本次搜索').click()
            if case in ('restore-stopped','restore-ready','restore-network'):
                page.wait_for_timeout(500)
                assert not checks and not qrs and not recovered
                if case=='restore-network':
                    held[0].abort()
                    retry = page.get_by_role('button',name='重新读取结果')
                    expect(retry).to_be_visible()
                    assert not checks and not recovered
                    with page.expect_request('**/recover'):
                        retry.click()
                    page.wait_for_timeout(200)
                    assert len(recovered)==1 and not qrs, (len(recovered),len(qrs))
                    return
                if case=='restore-ready':
                    with page.expect_request('**/recover'):
                        held[0].fulfill(json=view)
                    page.wait_for_timeout(300)
                    assert len(recovered)==1 and not qrs
                    return
                held[0].fulfill(json=view)
            expect(page.get_by_text('本轮搜索已取消。',exact=False)).to_be_visible()
            page.wait_for_timeout(280)
            assert not checks and not qrs and not recovered, (len(checks), len(qrs), len(recovered))
            return
        if case.startswith('personal') or case=='prior-status':
            view['recovery_tasks']=[]
            page.goto(SITE+'/research?task=test&turn=initial')
            page.get_by_role('button',name='平台连接',exact=True).click()
            dialog = page.get_by_role('dialog',name='平台连接')
            dialog.get_by_role('button',name='获取小红书二维码').click()
            if case=='personal-expiry':
                expect(dialog.get_by_text('当前二维码已失效。')).to_be_visible(timeout=9000)
                assert len(statuses)==1 and len(held)==1
                held.pop().fulfill(json=dict(status='not_logged_in'))
                expect(dialog.get_by_text('本人已登录',exact=True)).to_be_visible(timeout=3000)
                assert len(statuses)==2 and len(qrs)==1
            elif case=='prior-status':
                page.wait_for_timeout(150)
                expect(dialog.get_by_text('正在获取小红书登录二维码…')).to_have_count(0)
                assert len(qrs)==1 and len(held)==1
                held[0].fulfill(json=dict(status='not_logged_in'))
                expect(dialog.get_by_text('本人已登录',exact=True)).to_be_visible(timeout=2500)
                assert len(statuses)==2
            else:
                expect(dialog.get_by_role('img',name='小红书登录二维码')).to_be_visible(timeout=2300)
        elif case=='task-skew':
            page.goto(SITE+'/research/'+task['id'])
            expect(page.locator('dialog[open] img')).to_be_visible(timeout=2500)
        else:
            page.goto(SITE+'/research?task=test&turn=initial')
            dialog=page.get_by_role('dialog',name='连接小红书')
            refresh=dialog.get_by_role('button',name='刷新二维码')
            leave=dialog.get_by_role('button',name='先看其他来源')
            if case=='switch-late':
                expect(dialog.get_by_text('正在获取小红书登录二维码…')).to_be_visible()
                owner='bob'
                with page.expect_response('**/auth/me'):
                    page.evaluate("window.dispatchEvent(new Event('baoyan:session-changed'))")
                expect(dialog).not_to_be_visible()
                held.pop().fulfill(json=dict(qr_id='alice',image=PNG,expires_at=int(time.time())+60))
                page.wait_for_timeout(300)
                expect(dialog).not_to_be_visible()
                assert checks==['alice'] and qrs==[''] and not retries and not recovered
                return
            if case in ('stale-check','stale-refresh'):
                expect(dialog.get_by_text('二维码已过期。')).to_be_visible()
                with page.expect_request('**'+login_path):
                    dialog.get_by_role('button',name='检查授权并继续').click()
                if case=='stale-refresh':
                    refresh.click()
                    expect(dialog.get_by_role('img')).to_be_visible()
                else:
                    leave.click()
                held.pop().fulfill(json=task)
                page.wait_for_timeout(400)
                assert not retries and not recovered, (retries, recovered)
                if case=='stale-refresh':
                    assert qrs==['','replace_qr=first']
                    expect(dialog.get_by_role('img')).to_be_visible()
                else:
                    expect(dialog).not_to_be_visible()
                return
            if case in ('offline-close','offline-retry'):
                expect(dialog.get_by_role('img')).to_be_visible()
                context.set_offline(True)
                page.wait_for_function('()=>!navigator.onLine')
                refresh.click()
                if case=='offline-close':
                    leave.click()
                else:
                    expect(dialog.get_by_text('当前离线，操作未提交。请联网后重试。')).to_be_visible()
                context.set_offline(False)
                page.wait_for_timeout(400)
                assert not retries and not recovered and qrs==[''],qrs
                if case=='offline-retry':
                    refresh.click()
                    expect(dialog.get_by_role('img')).to_be_visible()
                    assert qrs==['','replace_qr=first']
                return
            if case in ('already-signed','confirm-expiry'):
                if case=='confirm-expiry':
                    expect(dialog.get_by_text('二维码已过期。')).to_be_visible(timeout=9000)
                    assert len(retries)==1 and len(held)==1
                    held.pop().fulfill(json=dict(status='succeeded'))
                for _ in range(30):
                    if recovered:
                        break
                    page.wait_for_timeout(100)
                expect(dialog).not_to_be_visible()
                assert len(retries)==1 and len(recovered)==1 and len(qrs)==1
                return
            expect(dialog).to_be_visible()
            if case=='late-open':
                expect(dialog.get_by_text('正在获取小红书登录二维码…')).to_be_visible()
                dialog.get_by_role('button',name='先看其他来源').click()
                page.get_by_role('button',name='连接小红书并继续搜索').click()
                expect(dialog.get_by_role('img')).to_be_visible()
                held[0].fulfill(json=dict(qr_id='discarded',image=PNG,expires_at=int(time.time())+60))
                page.wait_for_timeout(120)
                dialog.get_by_role('button',name='刷新二维码').click()
                expect(dialog.get_by_role('img')).to_be_visible()
                assert qrs==['','','replace_qr=first'],qrs
                return
            if case=='stale':
                expect(dialog.get_by_text('二维码已过期。')).to_be_visible(timeout=1500)
                expect(dialog.get_by_role('img')).to_have_count(0)
                assert not retries
            else:
                expect(dialog.get_by_role('img')).to_be_visible(timeout=2500)
            if case=='reopen':
                dialog.get_by_role('button',name='先看其他来源').click()
                page.get_by_role('button',name='连接小红书并继续搜索').click()
                expect(dialog.get_by_role('img')).to_be_visible()
                assert qrs == ['', ''], qrs
                dialog.get_by_role('button',name='刷新二维码').click()
                expect(dialog.get_by_role('img')).to_be_visible()
                assert qrs == ['', '', 'replace_qr=first'], qrs
                dialog.get_by_role('button',name='先看其他来源').click()
                page.wait_for_timeout(3300)
                assert not retries
            if case=='busy':
                expect(dialog).not_to_be_visible(timeout=14700)
                assert len(retries)==2 and len(recovered)==1 and len(qrs)==1
                assert retries[1]-retries[0]>=7.5


if __name__=='__main__':
    with sync_playwright() as pw:
        failures=[]
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True) as browser:
            for width in (1366,375):
                for case in os.getenv('QR_CASES','skew stale task-skew personal-skew reopen prior-status busy late-open already-signed personal-expiry confirm-expiry switch-late stale-check stale-refresh offline-close offline-retry stopped restore-stopped stopping stopped-qr restore-ready restore-network').split():
                    try:
                        check(browser,width,case)
                        print('PASS', width, case, flush=True)
                    except Exception as exc:
                        import traceback
                        failures.append((width,case,traceback.extract_tb(exc.__traceback__)[1].lineno,str(exc).splitlines()[0][:150]))
                        print('FAIL', *failures[-1], flush=True)
        assert not failures, failures
