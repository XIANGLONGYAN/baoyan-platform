import json, threading, time
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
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
  empty=False; article_reads=[]
  context=browser.new_context(viewport={'width':width,'height':1000});page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def handle(route):
   path=route.request.url.split('/web-api')[-1].split('?')[0]
   if path.startswith('/applications/'):
    r=client.request(route.request.method,'/web-api'+path,json=route.request.post_data_json if route.request.method=='POST' else None,headers={'x-workspace-user':'alice'});route.fulfill(status=r.status_code,body=r.text,content_type='application/json');return
   data=[]
   if path=='/auth/me':data={'id':'11111111-1111-4111-8111-111111111111','email':'demo@example.com','display_name':'演示账号','is_verified':True}
   elif path=='/auth/config':data={'registration_open':False}
   elif path=='/notices/following':data={'targets':[],'enabled':False,'revision':0,'entry_year':2027,'running':False}
   elif path=='/notices/following/feed':data={'items':[],'unread':0}
   elif path=='/information-search/wechat-accounts':data=[] if empty else [{'id':'1','target':'biz:demo','label':'示例学院（受控来源样例）'}]
   elif path=='/information-search/wechat-account-search':data=[{'target':'biz:new','label':'新公众号','reason':'示例','title':'示例文章','url':'https://mp.weixin.qq.com/s/new'}]
   elif path=='/information-search/wechat-articles':
    article_reads.append(1)
    data=[{'id':1,'target':'biz:demo','label':'示例学院','title':'2027年夏令营报名通知','url':'https://mp.weixin.qq.com/s/digest-e2e-'+str(width),'excerpt':'示例：招生报名机会，请核对原文。','found':1795500000,'is_read':False,'rating':None},{'id':2,'target':'biz:demo','label':'示例学院','title':'校园活动回顾','url':'https://mp.weixin.qq.com/s/news','excerpt':'普通资讯','found':1795500000,'is_read':False,'rating':None}]
   elif path=='/information-messages/sources':data={'subscriptions':[],'sources':[],'available':[]}
   elif path=='/information-messages/alerts':data={'items':[],'total':0,'offset':0,'limit':20}
   elif path=='/notices/platform':data={'items':[],'total':0,'unread':0}
   elif 'feed' in path:data={'items':[],'unread':0}
   elif path=='/information-search/follows':data={'accounts':[],'follows':[]}
   route.fulfill(json=data)
  page.route('**/web-api/**',handle)
  page.goto(f'http://127.0.0.1:{server.server_port}/research/messages');page.wait_for_timeout(1500)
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
  for i in range(3):
   dialog.get_by_label('高校',exact=True).nth(i).fill('学校'+str(i))
   dialog.get_by_label('学院',exact=True).nth(i).fill('学院'+str(i))
  dialog.get_by_role('searchbox',name='还想关注哪个公众号？').fill('新公众号')
  dialog.get_by_role('button',name='查找公众号',exact=True).click()
  dialog.get_by_role('button',name='关注',exact=True).click()
  assert dialog.is_visible()
  assert dialog.get_by_label('高校',exact=True).first.input_value()=='学校0'
  page.screenshot(path=str(OUT/f'{width}-mixed-setup.png'),full_page=True)
  dialog.get_by_role('button',name='完成选择',exact=True).click()
  context.close()
 browser.close()
print('BROWSER_PASS')
server.shutdown()
