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
    taskid='a'*32;calls=[];qr_urls=[]
    result=dict(session_id='00000000-0000-4000-8000-000000000001',round=0,query='面试',search_query='面试',model_choice='configured',sources=[],leads=[],blocked_sources=['xiaohongshu'],recovery_tasks=[taskid] if mode in ('recover','skip','refresh') else [],exhausted=True,pending_count=0)
    def serve(route):
     path=urlsplit(route.request.url).path;calls.append(path)
     if path.endswith('/auth/me'): data=dict(id='alice',email='a@example.com',is_verified=True)
     elif path.endswith('/xhs/capabilities'):data=dict(model_options=['configured'],default_model='configured')
     elif path.endswith('/experience-preferences'):data=dict(interests=[],schools=[],majors=[],stages=[])
     elif '/experience-sessions/' in path:data={'rounds':[]}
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
    page.locator('textarea').first.fill('面试')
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
    page.close();print(width,mode,'passed')
