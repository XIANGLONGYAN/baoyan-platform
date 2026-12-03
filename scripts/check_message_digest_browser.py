import json, threading, time, re
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.applications.api import create_router
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'var/message-digest-evidence';OUT.mkdir(parents=True,exist_ok=True)
database_dir = TemporaryDirectory()
store=ApplicationStore(Path(database_dir.name)/'applications.sqlite');store.init()
app=FastAPI();app.include_router(create_router(store,None,None,lambda x_workspace_user=Header(default='alice'):x_workspace_user));client=TestClient(app)
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'frontend/dist'),**kwargs)
 def do_GET(self):
  if not (ROOT/'frontend/dist'/self.path.lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE"),headless=True)
 for width in (1440,375):
  empty=False; article_reads=[]; lookup_requests=[]; saved_accounts=[]
  school_state={'targets':[],'enabled':False,'revision':0,'entry_year':2027,'running':False}
  context=browser.new_context(viewport={'width':width,'height':1000});page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def handle(route):
   path=route.request.url.split('/web-api')[-1].split('?')[0]
   if path.startswith('/applications/'):
    r=client.request(route.request.method,'/web-api'+path,json=route.request.post_data_json if route.request.method=='POST' else None,headers={'x-workspace-user':'alice'});route.fulfill(status=r.status_code,body=r.text,content_type='application/json');return
   data=[]
   if path=='/auth/me':data={'id':'11111111-1111-4111-8111-111111111111','email':'demo@example.com','display_name':'演示账号','is_verified':True}
   elif path=='/auth/config':data={'registration_open':False}
   elif path=='/notices/following':
    if route.request.method=='PUT':school_state.update(route.request.post_data_json);school_state['revision']+=1
    data=school_state
   elif path=='/notices/following/feed':data={'items':[],'unread':0}
   elif path=='/information-search/wechat-accounts':data=[] if empty else [{'id':'1','target':'biz:demo','label':'示例学院（受控来源样例）'}]
   elif path=='/information-search/wechat-provider/status':data={'configured':False,'article_title_scope':'provider_library'}
   elif path=='/information-search/wechat-account-lookup':
    lookup_requests.append(route.request.post_data_json)
    data=[{'publisher_id':'MTIzNDU2Nzg=','label':'新公众号','title':'示例文章','url':'https://mp.weixin.qq.com/s/new','official_evidence_url':None}]
   elif path=='/information-search/wechat-article-follows':
    saved_accounts.append(route.request.post_data_json);data={'id':'2'}
   elif path=='/information-search/wechat-articles':
    article_reads.append(1)
    data=[{'id':1,'target':'biz:demo','label':'示例学院','title':'2027年夏令营报名通知','url':'https://mp.weixin.qq.com/s/digest-e2e-'+str(width),'excerpt':'示例：招生报名机会，请核对原文。','found':1795500000,'is_read':False,'rating':None},{'id':2,'target':'biz:demo','label':'示例学院','title':'校园活动回顾','url':'https://mp.weixin.qq.com/s/news','excerpt':'普通资讯','found':1795500000,'is_read':False,'rating':None}]
   elif path=='/information-messages/latest':data={'items':[],'day':'2026-12-03','version':'fixture'}
   elif path=='/information-messages/sources':data={'subscriptions':[],'sources':[],'available':[]}
   elif path=='/information-messages/alerts':data={'items':[],'total':0,'offset':0,'limit':20}
   elif path=='/notices/platform':data={'items':[],'total':0,'unread':0}
   elif 'feed' in path:data={'items':[],'unread':0}
   elif path=='/information-search/follows':data={'accounts':[],'follows':[]}
   route.fulfill(json=data)
  page.route('**/web-api/**',handle)
  page.goto(f'http://127.0.0.1:{server.server_port}/research/messages?digest=messages&tools=wechat');page.wait_for_timeout(1500)
  print(width,errors)
  page.wait_for_timeout(15500)
  assert len(article_reads)>=2, 'articles did not refresh while page stayed open'
  page.screenshot(path=str(OUT/f'{width}-page.png'),full_page=True)
  assert not page.get_by_role('dialog').count() or not page.get_by_role('dialog').is_visible(),'existing account forced setup'
  assert page.get_by_role('button',name='加入申请',exact=True).count()==1
  page.get_by_role('button',name='加入申请',exact=True).first.click()
  page.locator('dialog[open]').get_by_label('学校',exact=True).fill('天津大学')
  page.locator('dialog[open]').get_by_label('学院',exact=True).fill('示例学院')
  page.locator('dialog[open]').get_by_role('checkbox',name='我已核对原文').check()
  page.screenshot(path=str(OUT/f'{width}-confirm.png'),full_page=True)
  page.locator('dialog[open]').get_by_role('button',name='确认加入申请',exact=True).click();page.get_by_text('已保存到本人申请工作台。').wait_for()
  page.screenshot(path=str(OUT/f'{width}-saved.png'),full_page=True)
  assert not errors,errors
  page.locator('dialog[open]').get_by_role('button',name='关闭').click()
  page.reload();page.get_by_role('button',name='加入申请',exact=True).first.click()
  page.locator('dialog[open]').get_by_label('学校',exact=True).fill('天津大学')
  page.locator('dialog[open]').get_by_role('checkbox',name='我已核对原文').check()
  page.locator('dialog[open]').get_by_role('button',name='确认加入申请',exact=True).click()
  page.get_by_text('已保存到本人申请工作台。').wait_for()
  with store.db() as db:
   assert db.execute('SELECT COUNT(*) FROM application_projects WHERE owner=? AND body LIKE ?',('alice','%digest-e2e-'+str(width)+'%')).fetchone()[0]==1
  context.close()
  empty=True
  context=browser.new_context(viewport={'width':width,'height':1000});page=context.new_page();page.route('**/web-api/**',handle)
  page.goto(f'http://127.0.0.1:{server.server_port}/research/messages')
  page.locator('dialog[open]').get_by_text('选择你想关注的来源',exact=True).wait_for()
  page.screenshot(path=str(OUT/f'{width}-setup.png'),full_page=True)
  page.get_by_role('button',name='暂时跳过',exact=True).click()
  page.reload();page.wait_for_timeout(500)
  assert page.locator('dialog[open]').count()==0
  page.get_by_role('button',name='＋ 管理关注',exact=True).click()
  page.locator('dialog[open]').get_by_text('选择你想关注的来源',exact=True).wait_for()
  dialog=page.locator('dialog[open]')
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(1)
  college=dialog.get_by_label('学院（可选）',exact=True).first
  college.fill('只有学院')
  expect(dialog.get_by_role('button',name='保存关注设置',exact=True)).to_be_disabled()
  dialog.get_by_role('button',name='完成选择',exact=True).click()
  expect(dialog.get_by_text('请填写高校，或暂时跳过。',exact=True)).to_be_visible()
  college.fill('')
  dialog.get_by_label('高校',exact=True).first.fill('单校测试大学')
  expect(dialog.get_by_role('button',name='查找官网来源',exact=True)).to_be_enabled()
  dialog.get_by_role('button',name='完成选择',exact=True).click()
  expect(dialog).not_to_be_visible()
  assert school_state['targets']==[{'school':'单校测试大学','department':'','source_url':''}]
  page.reload();page.get_by_role('button',name='＋ 管理关注',exact=True).click()
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(1)
  expect(dialog.get_by_label('高校',exact=True).first).to_have_value('单校测试大学')
  expect(dialog.get_by_label('学院（可选）',exact=True).first).to_have_value('')
  expect(dialog.locator('.notice-following-progress strong')).to_have_text('单校测试大学')
  page.screenshot(path=str(OUT/f'{width}-single-school.png'),full_page=True)
  for i in range(3):
   if i:dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True).click()
   dialog.get_by_label('高校',exact=True).nth(i).fill('学校'+str(i))
   dialog.get_by_label('学院（可选）',exact=True).nth(i).fill('学院'+str(i))
  account_input=dialog.get_by_label('公众号名称、文章标题或原文链接',exact=True)
  for mode,query in [('account','新公众号'),('article','示例文章标题'),('article','https://mp.weixin.qq.com/s/new')]:
   dialog.get_by_role('combobox',name=re.compile('^查找方式')).select_option(mode)
   account_input.fill(query)
   dialog.get_by_role('button',name='搜索公众号',exact=True).click()
   expect(dialog.get_by_role('heading',name='新公众号',exact=True)).to_be_visible()
   assert lookup_requests[-1]=={'query':query,'mode':mode}
  dialog.get_by_role('button',name='关注并自动接收更新',exact=True).click()
  expect(dialog.get_by_role('button',name='已保存到工作台',exact=True)).to_be_disabled()
  assert saved_accounts[-1]=={'url':'https://mp.weixin.qq.com/s/new','enable_on_create':True,'expected_publisher_id':'MTIzNDU2Nzg='}
  expect(dialog.get_by_text('公众号已保存到本人工作台。新关注将每日北京时间12:00自动检查并推送新发现的文章；已有关注保持原设置。微信内关注仍需在微信中完成。',exact=True)).to_be_visible()
  assert dialog.is_visible()
  assert dialog.get_by_label('高校',exact=True).first.input_value()=='学校0'
  page.screenshot(path=str(OUT/f'{width}-mixed-setup.png'),full_page=True)
  dialog.get_by_role('button',name='完成选择',exact=True).click()
  expect(dialog).not_to_be_visible()
  assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
  assert not errors,errors
  page.reload();page.get_by_role('button',name='＋ 管理关注',exact=True).click()
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(3)
  for i in range(3):
   expect(dialog.get_by_label('高校',exact=True).nth(i)).to_have_value('学校'+str(i))
   expect(dialog.get_by_label('学院（可选）',exact=True).nth(i)).to_have_value('学院'+str(i))
  for i in range(3,7):
   dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True).click()
   dialog.get_by_label('高校',exact=True).nth(i).fill('学校'+str(i))
  expect(dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True)).to_be_disabled()
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(7)
  dialog.get_by_role('button',name='移除',exact=True).last.click()
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(6)
  dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True).click()
  dialog.get_by_label('高校',exact=True).last.fill('学校6')
  dialog.get_by_role('button',name='完成选择',exact=True).click()
  expect(dialog).not_to_be_visible()
  page.reload();page.get_by_role('button',name='＋ 管理关注',exact=True).click()
  expect(dialog.get_by_label('高校',exact=True)).to_have_count(7)
  expect(dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True)).to_be_disabled()
  assert len(school_state['targets'])==7
  assert school_state['targets'][0]['department']=='学院0' and school_state['targets'][6]['department']==''
  page.screenshot(path=str(OUT/f'{width}-seven-schools.png'),full_page=True)
  context.close()
 browser.close()
print('BROWSER_PASS')
server.shutdown()
