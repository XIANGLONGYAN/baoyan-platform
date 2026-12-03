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
   nonlocal_placeholder = None
   path=route.request.url.split('/web-api')[-1].split('?')[0]
   if path.startswith('/applications/'):
    r=client.request(route.request.method,'/web-api'+path,json=route.request.post_data_json if route.request.method=='POST' else None,headers={'x-workspace-user':'alice'});route.fulfill(status=r.status_code,body=r.text,content_type='application/json');return
   data=[]
   if path=='/auth/me':data={'id':'11111111-1111-4111-8111-111111111111','email':'demo@example.com','display_name':'演示账号','is_verified':True}
   elif path=='/information-messages/latest':
    data={'day':'2026-12-03','version':'sample','items':[{'title':'示例公告','source':'示例来源','url':'https://example.edu/notice','received':'2026-12-03T12:00:00+08:00'}]}
   elif path=='/information-messages/latest/summary':data={'text':'示例来源发布了一条公告。'}
   elif path=='/notices/records':data={'items':[],'total':0}
   elif path=='/profile-intake':data={'revisions':[]}
   elif path=='/notices/capabilities':data={'ready':False,'publish':False}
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
   elif path=='/information-search/follows':data={'accounts':[],'follows':[]}
   elif path=='/notices/platform':data={'items':[],'total':0,'unread':0}
   elif 'feed' in path:data={'items':[],'unread':0}
   elif path=='/information-search/follows':data={'accounts':[],'follows':[]}
   route.fulfill(json=data)
  page.route('**/web-api/**',handle)
  page.goto(f'http://127.0.0.1:{server.server_port}/research/messages');page.wait_for_timeout(1500)
  page.wait_for_timeout(800)
  assert not page.get_by_text('Unexpected Application Error!',exact=True).count()
  assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'horizontal overflow'
  page.screenshot(path=str(OUT/f'{width}-visual-stream.png'),full_page=True)
  group=page.get_by_role('region',name='公众号动态')
  assert group.get_by_role('link',name='示例公告').is_visible()
  assert not page.get_by_text('添加公众号与来源推荐',exact=True).count()
  page.get_by_role('button',name='＋ 管理关注',exact=True).click()
  dialog=page.locator('dialog[open]');dialog.wait_for()
  assert dialog.evaluate('(el)=>el.scrollWidth<=el.clientWidth+1'), 'dialog overflow'
  page.screenshot(path=str(OUT/f'{width}-visual-management.png'),full_page=True)
  dialog.get_by_role('button',name='暂时跳过',exact=True).click()
  page.get_by_role('button',name='学校与学院公告',exact=True).click()
  page.wait_for_timeout(700)
  assert not page.get_by_text('Unexpected Application Error!',exact=True).count()
  assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'official horizontal overflow'
  assert page.get_by_role('region',name='最新消息').get_by_role('link',name='示例公告').is_visible()
  assert not page.get_by_text('管理院校与学院关注',exact=True).count()
  page.screenshot(path=str(OUT/f'{width}-visual-official.png'),full_page=True)
  context.close()
  print(width,'VISUAL_PASS',flush=True)
 browser.close()
print('BROWSER_PASS')
server.shutdown()
