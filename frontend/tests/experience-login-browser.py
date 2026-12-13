from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ORIGIN='http://localhost:5173'
DIST=Path(__file__).resolve().parents[1]/'dist'
PNG='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='
with sync_playwright() as p:
 with p.chromium.launch(executable_path=__import__('os').environ.get('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
  for width in (1440,375):
   for mode in ('recover','skip','refresh','timeout','verification'):
    page=browser.new_page(viewport={'width':width,'height':900})
    page.add_init_script("""{
      const replace=history.replaceState.bind(history);
      window.sessionUpdates=[];
      history.replaceState=(state,title,url)=>{
        if(url) {
          const session=new URL(url,location.href).searchParams.get('session');
          if(session)window.sessionUpdates.push(session);
        }
        return replace(state,title,url);
      };
    }""")
    late_restore=[]
    taskid='a'*32;calls=[];qr_urls=[]
    result=dict(session_id='00000000-0000-4000-8000-000000000001',round=0,query='面试',search_query='面试',model_choice='configured',sources=[],leads=[],blocked_sources=['xiaohongshu'],recovery_tasks=[taskid] if mode in ('recover','skip','refresh') else [],exhausted=True,pending_count=0)
    def serve(route):
     path=urlsplit(route.request.url).path;calls.append(path)
     if path.endswith('/auth/me'): data=dict(id='alice',email='a@example.com',is_verified=True)
     elif path.endswith('/xhs/capabilities'):data=dict(model_options=['configured'],default_model='configured')
     elif path.endswith('/experience-preferences'):data=dict(interests=[],schools=[],majors=[],stages=[])
     elif '/experience-sessions/' in path:
      if mode=='skip' and path.endswith('00000000-0000-4000-8000-000000000001'):
       late_restore.append(route)
       return
      data={'rounds':[]}
     elif path.endswith('/experience-prepare'): data=dict(memory=dict(term_meanings={},time_ranges={},institutions={}))
     elif path.endswith('/experience-round'):
      body=route.request.post_data_json
      result.update(session_id=body['session_id'],query=body['query']);data=result
     elif path.endswith('/demo-login-qr'):
      qr_urls.append(route.request.url)
      if mode=='refresh' and len(qr_urls)==2:
       return route.fulfill(status=503,json={'detail':{'code':'LOGIN_QR_UNAVAILABLE'}})
      data=dict(qr_id='old' if len(qr_urls)==1 else 'new',image=PNG,expires_at=9999999999)
     elif path.endswith('/retry-login'):data=dict(status='succeeded')
     elif path.endswith('/tasks/'+taskid):data=dict(status='failed',login_demo_qr_available=True,login_retry_available=True)
     elif path.endswith('/experience-recover'):
      result.update(recovery_tasks=[],sources=[dict(platform='official',title='恢复正文结果',url='https://example.com/test',excerpt='面试',read_status='readable')]);data=result
     elif '/web-api/' in path:data=[] if path.endswith(('/tasks','/folders')) else {}
     else:
      file=DIST/path.lstrip('/')
      return route.fulfill(path=file if file.is_file() else DIST/'index.html')
     route.fulfill(json=data)
    page.route(ORIGIN+'/**',serve);page.goto(ORIGIN+'/research?session=00000000-0000-4000-8000-000000000001')
    if mode=='skip':
     for _ in range(100):
      if late_restore:break
      page.wait_for_timeout(40)
     assert late_restore
    page.locator('textarea').first.fill('面试')
    if mode=='skip':
     with page.expect_event('requestfinished',predicate=lambda req:'/experience-sessions/' in req.url):
      late_restore.pop().fulfill(json={'rounds':[dict(result,query='旧问题')]})
     page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))')
     expect(page.locator('textarea').first).to_have_value('面试')
    page.get_by_role('button',name='开始搜索',exact=True).click()
    if mode in ('recover','skip','refresh'):
     dialog=page.get_by_role('dialog');expect(dialog).to_be_visible()
     if mode=='refresh':
      expect(dialog.locator('img')).to_be_visible()
      dialog.get_by_role('button',name='刷新二维码').click()
      expect(dialog.locator('img')).to_have_count(0)
      expect(dialog.get_by_role('button',name='刷新二维码')).to_be_enabled()
      dialog.get_by_role('button',name='刷新二维码').click()
      expect(dialog.locator('img')).to_be_visible()
      assert 'replace_qr=old' in qr_urls[1] and 'replace_qr=old' in qr_urls[2]
      dialog.get_by_role('button',name='先看其他来源').click()
     elif mode=='skip':
      dialog.get_by_role('button',name='先看其他来源').click()
      expect(dialog).not_to_be_visible()
     else:
      expect(page.get_by_text('恢复正文结果',exact=True)).to_be_visible(timeout=20000)
      assert any(x.endswith('/experience-recover') for x in calls)
    else:
     expect(page.get_by_text('第 1 轮 · 已读取正文 0 篇',exact=True)).to_be_visible()
     assert not any(x.endswith('/demo-login-qr') for x in calls)
    assert result['query']=='面试'
    assert page.evaluate('window.sessionUpdates')==[result['session_id']]
    page.close();print(width,mode,'passed')

def verify_workflow_recovery(browser, width, mode):
    page = browser.new_page(viewport={'width': width, 'height': 900})
    page.add_init_script("localStorage.setItem('digest-setup:alice', 'done')")
    task, turn, source_task = 'workflow-task', 'workflow-turn', 'b' * 32
    workflow_path = f'/information-search/workflow/tasks/{task}/turns/{turn}'
    login_path = '/xhs/tasks/' + source_task
    retry_requests, recovered = [], []
    qr_requests = []
    task_checks = []
    held_status = []
    other = dict(doc_id='official-1', goal_id='g1', platform='official', title='官网已核对资料',
                 url='https://cs.tju.edu.cn/notice', summary='其他来源的公开资料', read_text='已有官网正文')
    resumed = dict(doc_id='xhs-1', goal_id='g1', platform='xiaohongshu', title='恢复后的正文',
                   url='https://www.xiaohongshu.com/explore/demo', summary='授权后结果', read_text='原任务补回正文')
    view = dict(task_id=task, turn_id=turn, scope_version=1, state='completed', questions=[],
                cards=[other] if mode in ('offline', 'active', 'poll-verify', 'poll-error') else [], answer_blocks=[],
                platform_status={}, has_more=False, can_continue=False, recovery_tasks=[source_task])
    queued_status = []
    verification = mode in ('verification-failed', 'verification-partial')
    incomplete = mode in ('poll-verify', 'poll-error')

    def expect_source_links(card, timeout=5000):
        title, url = card['title'], card['url']
        sources = page.get_by_role('navigation', name='本轮原文')
        cards = page.locator('.experience-card-grid')
        for section in (sources, cards):
            link = section.get_by_role('link', name=title, exact=True)
            expect(link).to_be_visible(timeout=timeout)
            expect(link).to_have_attribute('href', url)
            expect(link).to_have_attribute('target', '_blank')

    def serve(route):
        path = urlsplit(route.request.url).path
        if path.endswith('/auth/me'):
            data = dict(id='alice', email='a@example.com', is_verified=True)
        elif path.endswith('/xhs/capabilities'):
            data = dict(model_options=['deepseek-flash'], default_model='deepseek-flash')
        elif path.endswith('/experience-preferences'):
            data = dict(interests=[], schools=[], majors=[], stages=[])
        elif path.endswith(workflow_path + '/recover'):
            recovered.append(route.request.post_data_json['task_id'])
            view.update(recovery_tasks=[], cards=[other, resumed])
            data = view
        elif path.endswith(workflow_path):
            data = view
        elif path.endswith(login_path + '/demo-login-qr'):
            qr_requests.append(route.request.url)
            if mode in ('active', 'eligibility', 'slow-status') or incomplete or (mode == 'blank' and len(qr_requests) == 2):
                data = dict(qr_id='real-code', image=PNG, expires_at=__import__('time').time() + 40)
            elif mode == 'expired':
                data = dict(qr_id='stale-code', image=PNG, expires_at=1)
            elif mode == 'broken':
                data = dict(qr_id='bad-code', image='not-a-png', expires_at=__import__('time').time() + 40)
            else:
                data = dict(qr_id=None, image=None, expires_at=None)
        elif path.endswith(login_path + '/retry-login'):
            assert route.request.method == 'POST' and route.request.headers['x-workspace-user'] == 'alice'
            retry_requests.append(path)
            if mode == 'slow-status':
                return route.fulfill(status=503, json={'detail': {'code': 'LOGIN_CHECK_UNAVAILABLE'}})
            if mode == 'active' or incomplete:
                data = dict(status='queued')
            else:
                return route.fulfill(status=409, json={'detail': {'code': 'LOGIN_NOT_READY'}})
        elif path.endswith(login_path):
            task_checks.append(path)
            if mode == 'slow-status' and len(task_checks) == 2:
                held_status.append(route)
                return
            if mode == 'ready':
                data = dict(status='succeeded', login_demo_qr_available=False, login_retry_available=False)
            elif mode == 'partial-error':
                data = dict(status='partial', error=dict(code='UPSTREAM_TIMEOUT'),
                            login_demo_qr_available=False, login_retry_available=False)
            elif verification:
                issue = dict(code='VERIFICATION_REQUIRED')
                data = (dict(status='failed', error=issue) if mode == 'verification-failed' else
                        dict(status='partial', result=dict(warnings=[dict(code='LOGIN_REQUIRED'), issue])))
                data.update(login_demo_qr_available=False, login_retry_available=True)
            elif incomplete and retry_requests:
                data = dict(status='partial', login_demo_qr_available=False, login_retry_available=False)
                if mode == 'poll-verify':
                    data['result'] = dict(warnings=[dict(code='VERIFICATION_REQUIRED')])
                else:
                    data['error'] = dict(code='UPSTREAM_TIMEOUT')
            elif mode == 'active' and retry_requests:
                queued_status.append(path)
                data = dict(status='running' if len(queued_status) == 1 else 'succeeded')
            else:
                can_issue = mode != 'offline' and (mode != 'eligibility' or len(task_checks) > 1)
                data = dict(status='failed', error=dict(code='LOGIN_REQUIRED'), login_demo_qr_available=can_issue,
                            login_retry_available=True)
        elif '/web-api/' in path:
            data = []
        else:
            file = DIST / path.lstrip('/')
            return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
        route.fulfill(json=data)

    try:
        page.route(ORIGIN + '/**', serve)
        page.goto(ORIGIN + f'/research?task={task}&turn={turn}')
        if mode not in ('offline', 'eligibility', 'ready', 'partial-error') and not verification:
            dialog = page.get_by_role('dialog')
            expect(dialog).to_be_visible()
        if mode in ('blank', 'expired', 'broken'):
            expect(dialog.get_by_role('img')).to_have_count(0)
            expect(dialog.get_by_text('请用小红书 App', exact=False)).to_have_count(0)
            expect(dialog.get_by_role('button', name='刷新二维码')).to_be_enabled()
            expect(page.get_by_text('本次没有找到符合要求的可读资料。', exact=True)).to_have_count(0)
            # A fully empty challenge may mean another tab signed in. Only
            # the owner-bound retry may confirm it. Invalid images never probe.
            not_ready = dialog.get_by_text('暂未检测到可用登录', exact=False)
            if mode == 'blank':
                expect(not_ready).to_be_visible()
            else:
                message = '二维码已过期。' if mode == 'expired' else '暂未取得可用二维码。'
                expect(dialog.get_by_text(message, exact=True)).to_be_visible()
            automatic = 1 if mode == 'blank' else 0
            assert len(qr_requests) == 1 and len(retry_requests) == automatic and not recovered
            check = dialog.get_by_role('button', name='检查授权并继续')
            with page.expect_response(lambda r: urlsplit(r.url).path.endswith(login_path + '/retry-login')):
                check.click()
            expect(not_ready).to_be_visible()
            expect(check).to_be_enabled()
            assert len(retry_requests) == automatic + 1 and len(qr_requests) == 1 and not recovered
            if mode == 'blank':
                dialog.get_by_role('button', name='刷新二维码').click()
                expect(dialog.get_by_role('img', name='小红书官方登录二维码')).to_be_visible()
                expect(dialog.get_by_text('请用小红书 App', exact=False)).to_be_visible()
                assert len(qr_requests) == 2 and len(retry_requests) == 2 and not recovered
        elif mode == 'eligibility':
            button = page.get_by_role('button', name='检查授权并继续')
            expect(button).to_be_visible()
            assert len(task_checks) == 1 and not qr_requests and not retry_requests
            start_url = page.url
            button.click()
            dialog = page.get_by_role('dialog')
            expect(dialog.get_by_role('img', name='小红书官方登录二维码')).to_be_visible()
            expect(dialog.get_by_text('请用小红书 App', exact=False)).to_be_visible()
            assert len(task_checks) == 2 and len(qr_requests) == 1 and not retry_requests
            assert page.url == start_url
        elif mode == 'ready':
            expect_source_links(resumed)
            assert recovered == [source_task] and not qr_requests and not retry_requests
        elif mode == 'partial-error':
            button = page.get_by_role('button', name='重新检查登录状态')
            expect(button).to_be_visible()
            with page.expect_response(lambda response: urlsplit(response.url).path.endswith(login_path)):
                button.click()
            expect(button).to_be_enabled()
            assert len(task_checks) == 2 and not recovered and not qr_requests and not retry_requests
        elif verification:
            expect(page.get_by_text('请完成小红书的安全验证后再检查登录状态。')).to_be_visible()
            expect(page.get_by_role('dialog')).to_have_count(0)
            page.get_by_role('button', name='检查授权并继续').click()
            expect(page.get_by_text('尚未确认验证完成', exact=False)).to_be_visible()
            assert len(retry_requests) == 1 and not qr_requests and not recovered
        elif mode == 'offline':
            button = page.get_by_role('button', name='检查授权并继续')
            expect(button).to_be_visible()
            expect(page.get_by_text('请联系管理员', exact=False)).to_have_count(0)
            expect_source_links(other)
            button.click()
            expect(page.get_by_text('暂未检测到可用登录', exact=False)).to_be_visible()
            expect(button).to_be_enabled()
            assert len(retry_requests) == 1 and not qr_requests and not recovered
        elif mode == 'slow-status':
            expect(dialog.get_by_text('暂时无法继续本次搜索，请稍后再检查。')).to_be_visible()
            assert len(retry_requests) == 1
            with page.expect_request(lambda req: urlsplit(req.url).path.endswith(login_path)):
                dialog.get_by_role('button', name='检查授权并继续').click()
            page.wait_for_timeout(3400)
            assert len(held_status) == 1 and len(retry_requests) == 1
            with page.expect_response(lambda response: urlsplit(response.url).path.endswith(login_path + '/retry-login')):
                held_status.pop().fulfill(json=dict(status='failed', error=dict(code='LOGIN_REQUIRED'),
                                                    login_demo_qr_available=True, login_retry_available=True))
            assert len(retry_requests) == 2 and not recovered
        elif incomplete:
            expect(dialog.get_by_role('img', name='小红书官方登录二维码')).to_be_visible()
            expect(dialog.get_by_text('授权已确认，正在继续本次搜索。', exact=True)).to_be_visible()
            expect(dialog.get_by_text('本次小红书读取未完成。', exact=True)).to_be_visible()
            expect(dialog.get_by_role('img')).to_have_count(0)
            expect(dialog.get_by_text('请用小红书 App', exact=False)).to_have_count(0)
            if mode == 'poll-verify':
                expect(dialog.get_by_text('请完成小红书的安全验证后再检查登录状态。')).to_be_visible()
            assert len(retry_requests) == 1 and not recovered
            dialog.get_by_role('button', name='先看其他来源').click()
            expect_source_links(other)
        else:
            expect(dialog.get_by_role('img', name='小红书官方登录二维码')).to_be_visible()
            expect(dialog.get_by_text('请用小红书 App', exact=False)).to_be_visible()
            expect(dialog.get_by_text('授权已确认，正在继续本次搜索。', exact=True)).to_be_visible()
            dialog.get_by_role('button', name='先看其他来源').click()
            expect(page.get_by_role('dialog')).not_to_be_visible()
            expect_source_links(other)
            expect(page.get_by_text('本次没有找到符合要求的可读资料。', exact=True)).to_have_count(0)
            expect_source_links(resumed, timeout=12000)
            assert len(retry_requests) == 1 and recovered == [source_task]
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        page.close()


with sync_playwright() as playwright:
    with playwright.chromium.launch(executable_path=__import__('os').environ.get('BAOYAN_CHROMIUM_EXECUTABLE')) as chromium:
        for viewport in (1440, 375):
            for scenario in ('blank', 'expired', 'broken', 'offline', 'verification-failed', 'verification-partial', 'active', 'ready', 'eligibility', 'partial-error', 'poll-verify', 'poll-error', 'slow-status'):
                verify_workflow_recovery(chromium, viewport, scenario)
                print(viewport, 'workflow', scenario, 'passed')
