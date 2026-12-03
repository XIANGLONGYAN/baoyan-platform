"""Browser regression using actual follow routers and durable SQLite; external search is a fixture."""
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from fastapi import FastAPI,Header
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.official_notices.following import create_router as notice_router,read
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_preferences import PersonalStore
from baoyan.modules.information_search.follow_api import create_router as follow_router
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'var/message-digest-evidence';OUT.mkdir(exist_ok=True,parents=True)
database_dir = TemporaryDirectory()
notices=NoticeStore(Path(database_dir.name)/'draft-notices.sqlite');notices.init();follows=Store(Path(database_dir.name)/'draft-follows.sqlite')
def owner(x_workspace_user=Header()):return x_workspace_user
app=FastAPI();app.include_router(notice_router(notices,owner,lambda *a:None),prefix='/web-api/notices');app.include_router(follow_router(follows,None,owner),prefix='/web-api/information-search');client=TestClient(app)
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**kw):super().__init__(*a,directory=str(ROOT/'frontend/dist'),**kw)
 def do_GET(self):
  if not (ROOT/'frontend/dist'/self.path.lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE"),headless=True)
 for width in (1440,375):
  for mode in ('first','plus'):
   who=f'{mode}-{width}'
   with notices.db() as db:db.execute('DELETE FROM notice_follows WHERE owner=?',(who,))
   with PersonalStore(follows.path).database() as db:
    db.execute('DELETE FROM follows WHERE owner=?',(who,))
    db.execute("INSERT OR REPLACE INTO wechat_suggestions VALUES(?,?,?,?,?,?,0)",(who,'tju_yz','天津大学研究生招生','https://mp.weixin.qq.com/s/demo','文章','受控推荐'))
   context=browser.new_context(viewport={'width':width,'height':1000});page=context.new_page()
   if mode=='plus':page.add_init_script(f"localStorage.setItem('digest-setup:{who}','done')")
   def handle(route):
    path=route.request.url.split('/web-api')[-1].split('?')[0]
    if path=='/notices/following' or path in ('/information-search/wechat-accounts','/information-search/wechat-suggestions/confirm'):
     r=client.request(route.request.method,'/web-api'+path,json=route.request.post_data_json if route.request.method in ('POST','PUT') else None,headers={'x-workspace-user':who});route.fulfill(status=r.status_code,body=r.text,content_type='application/json');return
    data=[]
    if path=='/auth/me':data={'id':who,'email':'demo@example.com','display_name':'演示账号','is_verified':True}
    elif path=='/information-messages/latest':data={'items':[],'day':'2026-12-03','version':'fixture'}
    elif path=='/auth/config':data={'registration_open':False}
    elif path=='/information-search/wechat-suggestions':data=[{'target':'tju_yz','label':'天津大学研究生招生','reason':'示例','title':'示例文章','url':'https://mp.weixin.qq.com/s/demo'}]
    elif path=='/information-search/follows':data={'accounts':[],'follows':[]}
    elif path=='/information-messages/sources':data={'subscriptions':[],'available':[]}
    elif path in ('/information-messages/alerts','/notices/platform') or 'feed' in path:data={'items':[],'unread':0,'total':0}
    route.fulfill(json=data)
   page.route('**/web-api/**',handle);page.goto(f'http://127.0.0.1:{server.server_port}/research/messages')
   if mode=='plus':page.get_by_role('button',name='＋ 管理关注',exact=True).click()
   dialog=page.locator('dialog[open]');dialog.wait_for()
   for i in range(3):
    if i:dialog.get_by_role('button',name='+ 添加关注学校学院',exact=True).click()
    dialog.get_by_label('高校',exact=True).nth(i).fill('学校'+str(i))
    dialog.get_by_label('学院（可选）',exact=True).nth(i).fill('学院'+str(i))
   assert dialog.get_by_text('尚未保存', exact=True).is_visible()
   dialog.get_by_role('button',name='关注公众号',exact=True).click()
   page.wait_for_timeout(700)
   assert dialog.is_visible(),'account refetch closed setup'
   assert dialog.get_by_label('高校',exact=True).first.input_value()=='学校0'
   dialog.get_by_role('button',name='完成选择',exact=True).click()
   page.wait_for_timeout(500);assert page.locator('dialog[open]').count()==0
   # Reopen SQLite through fresh store objects, independent of browser/cache.
   fresh=read(NoticeStore(notices.path),who)
   assert len(fresh['targets'])==3 and fresh['targets'][0]['school']=='学校0',fresh
   assert len(Store(follows.path).list(who))==1
   page.reload();page.get_by_role('button',name='＋ 管理关注',exact=True).click()
   dialog=page.locator('dialog[open]');dialog.wait_for()
   assert dialog.get_by_label('高校',exact=True).first.input_value()=='学校0'
   page.screenshot(path=str(OUT/f'{width}-{mode}-persisted-setup.png'),full_page=True)
   context.close()
   print(width,mode,'PERSISTED_PASS',flush=True)
 browser.close()
server.shutdown()
