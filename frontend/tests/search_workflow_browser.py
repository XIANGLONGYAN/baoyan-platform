import os,sys,json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit,parse_qs
from fastapi import FastAPI,APIRouter
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend/tests'))
from test_search_workflow import Fixture
from baoyan.modules.information_search.api import Invitation
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.invites import Invitations
from baoyan.modules.official_notices import following
from baoyan.modules.information_search.experience import create_experience_router
from baoyan.modules.information_search.workflow_api import install
from baoyan.modules.xiaohongshu.library.store import LibraryStore
from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.official_notices.store import NoticeStore
proof=ROOT/'var/workflow-proof';proof.mkdir(parents=True,exist_ok=True)
with TemporaryDirectory() as temporary:
 base=Path(temporary);owner=['alice'];f=Fixture();f.cache_sufficient=True
 library=LibraryStore(base/'library.sqlite');library.init()
 notices=NoticeStore(base/'notices.sqlite');notices.init()
 invites=Invitations(Store(base/'follows.sqlite'),notices)
 original_execute=f.execute
 async def execute(payload,identity,**kwargs):
  if payload.sources==['wechat']:raise RuntimeError('WECHAT_PROVIDER_UNAVAILABLE')
  result=await original_execute(payload,identity,**kwargs)
  if payload.sources==['official']:
   for source in result.blocks[0].sources:source.invitation=Invitation(kind='notice',label='天津大学计算机学院',school='天津大学',department='计算机学院',source_url='https://cs.tju.edu.cn/')
   invites.prepare(identity,result.blocks[0].sources)
  return result
 app=FastAPI();router=APIRouter(prefix='/web-api/information-search')
 router.include_router(invites.router(lambda:owner[0]))
 router.include_router(create_experience_router(base/'preferences.sqlite',lambda:owner[0],None,None,None))
 runtime=install(router,base/'workflow.sqlite',lambda:owner[0],execute,runner=f.model,library=library)
 app.include_router(router);app.include_router(create_router(library,TaskStore(base/'tasks.sqlite'),NoticeStore(base/'notices.sqlite'),lambda:owner[0]))
 with TestClient(app) as client,sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'))
  for width in (1440,375):
   owner[0]='alice';page=browser.new_page(viewport=dict(width=width,height=1000))
   hold_page=hold_post=hold_cancel=fail_post=False;pending=[];posted=[]
   def serve(route):
    parsed=urlsplit(route.request.url);path=parsed.path
    if fail_post and path.endswith('/workflow/turns') and route.request.method=='POST':
     return route.fulfill(status=503,json={'detail':'TEST_UNAVAILABLE'})
    if path.startswith('/web-api/information-search/') or path.startswith('/web-api/information-library/'):
     response=client.request(route.request.method,path+('?' + parsed.query if parsed.query else ''),content=route.request.post_data,headers={'content-type':'application/json'})
     if path.endswith('/workflow/turns') and route.request.method=='POST':posted.append(route.request.post_data_json)
     if (hold_page and parsed.query.startswith('offset=')) or (hold_post and path.endswith('/workflow/turns') and route.request.method=='POST') or (hold_cancel and '/workflow/' in path and route.request.method=='DELETE'):
      pending.append((route,response));return
     return route.fulfill(status=response.status_code,body=response.content,content_type='application/json')
    if path.endswith('/auth/me'):data=dict(id=owner[0],email=owner[0]+'@example.org',is_verified=True,is_active=True)
    elif path.endswith('/xhs/capabilities'):data=dict(collection_enabled=True,model_configured=True,default_model='deepseek-flash',model_options=['deepseek-flash'])
    elif path.startswith('/web-api/'):data=[]
    else:return route.fulfill(path=ROOT/'frontend/dist'/(path.lstrip('/') if path.startswith('/assets/') else 'index.html'))
    route.fulfill(json=data)
   page.route('**/*',serve);page.goto('http://localhost:5173/research')
   if page.get_by_role('button',name='知道了',exact=True).count():page.get_by_role('button',name='知道了',exact=True).click()
   page.locator('details.experience-preferences summary').click()
   fields=page.locator('.experience-preference-fields input')
   expect(fields).to_have_count(4)
   boxes=[fields.nth(i).bounding_box() for i in range(4)]
   assert abs(boxes[0]['y']-boxes[1]['y'])<2
   if width==1440:assert abs(boxes[0]['y']-boxes[3]['y'])<2
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   page.screenshot(path=str(proof/f'{width}-preferences.png'),full_page=True)
   page.get_by_label('你想了解什么？').fill('interview private question');page.get_by_role('button',name='开始搜索',exact=True).click()
   region=page.get_by_role('region',name='已核对的搜索结果');expect(region.locator('article')).to_have_count(10)
   assert 'q=' not in page.url
   ids=parse_qs(urlsplit(page.url).query)
   persisted=client.get('/web-api/information-search/workflow/tasks/'+ids['task'][0]+'/turns/'+ids['turn'][0]).json()
   assert persisted['platform_status']['wechat']=='unavailable'
   expect(page.get_by_text('微信公众号暂时无法读取',exact=False)).to_have_count(0)
   expect(page.get_by_text('其他来源结果继续保留',exact=False)).to_have_count(0)
   expect(page.get_by_text('WECHAT_PROVIDER_UNAVAILABLE',exact=False)).to_have_count(0)
   page.screenshot(path=str(proof/f'{width}-default-results.png'),full_page=True)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   original_url=page.url;before=len(f.searches)
   # Completed-task polling must preserve the restored page instead of loading page zero.
   region.get_by_role('button',name='查看更多结果',exact=True).click()
   expect(region.locator('article')).to_have_count(5)
   second_page=region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')
   page.evaluate("history.pushState({},'', '/mentor-library');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region).to_have_count(0)
   page.evaluate("history.pushState({},'', '/research');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region.locator('article')).to_have_count(5)
   page.wait_for_timeout(300)
   assert region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==second_page
   assert len(f.searches)==before
   (proof/f'{width}-pagination.json').write_text(json.dumps(dict(pagination_restored=True,searches_unchanged=True)),encoding='utf-8')
   # An explicit new deep link can still load page zero.
   page.goto(original_url+'&q=interview');expect(region.locator('article')).to_have_count(10)
   page.get_by_label('你想了解什么？').fill('interview private question')

   if not following.read(notices,'alice')['targets']:
    region.get_by_role('button',name='跟踪该院系公告',exact=True).first.click()
    region.get_by_role('button',name='确认加入公告跟踪',exact=True).first.click()
   expect(region.get_by_role('link',name='已关注 · 查看公告跟踪').first).to_be_visible()
   assert len(following.read(notices,'alice')['targets'])==1
   official=region.locator('article').filter(has_text='院校官网').first
   expect(official.get_by_role('link',name='查看原文',exact=True)).to_have_attribute('href',official.locator('h3 a').get_attribute('href'))
   expect(official.get_by_role('link',name='查看原文',exact=True)).to_have_attribute('target','_blank')
   links=region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')
   page.evaluate("history.pushState({},'', '/mentor-library');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region).to_have_count(0)
   page.evaluate("history.pushState({},'', '/research');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region.locator('article')).to_have_count(10)
   assert region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==links
   expect(page.get_by_label('你想了解什么？')).to_have_value('interview private question')
   assert len(f.searches)==before
   region.locator('article').filter(has_text='院校官网').first.get_by_role('button',name='收藏',exact=True).click();saved=region.get_by_role('link',name='查看已收藏资料').first
   expect(saved).to_be_visible();saved.click();expect(page.locator('.information-detail').get_by_text('2026-11-20 interview report',exact=False).first).to_be_visible()
   assert len(f.searches)==before;page.screenshot(path=str(proof/f'{width}-saved.png'),full_page=True)
   # Same-component navigation: late page two cannot replace the new task's page one.
   page.goto(original_url);expect(region.locator('article')).to_have_count(10)
   hold_page=True;region.get_by_role('button',name='查看更多结果',exact=True).click();page.wait_for_timeout(100);assert pending
   page.get_by_label('你想了解什么？').fill('new task after deferred page')
   page.get_by_role('button',name='开始搜索',exact=True).click()
   expect(page.get_by_role('button',name='我想追问',exact=True)).to_be_enabled()
   new_url=page.url;new_links=region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')
   hold_page=False
   for route,response in pending:route.fulfill(status=response.status_code,body=response.content,content_type='application/json')
   pending.clear();page.wait_for_timeout(100)
   assert page.url==new_url and region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==new_links
   # A failed replacement keeps the previous results, including after route navigation.
   fail_post=True
   page.get_by_label('你想了解什么？').fill('replacement fails')
   page.get_by_role('button',name='开始搜索',exact=True).click()
   expect(page.get_by_role('alert').last).to_contain_text('搜索未完成')
   assert region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==new_links
   page.evaluate("history.pushState({},'', '/mentor-library');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region).to_have_count(0)
   page.evaluate("history.pushState({},'', '/research');dispatchEvent(new PopStateEvent('popstate'));")
   expect(region.locator('article')).to_have_count(10)
   assert region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==new_links
   fail_post=False
   expect(page.get_by_role('button',name='开始搜索',exact=True)).to_be_enabled()
   # Hold both old POST and cancel responses, navigate in-document to the completed task.
   hold_post=True;page.get_by_label('你想了解什么？').fill('cancel delayed task')
   page.get_by_role('button',name='开始搜索',exact=True).click();page.wait_for_timeout(100);assert pending
   expect(page.get_by_role('progressbar',name='资料检索进度')).to_be_visible()
   assert region.locator('h3 a').evaluate_all('(links)=>links.map(link=>link.href)')==new_links
   page.screenshot(path=str(proof/f'{width}-progress.png'),full_page=True)
   hold_cancel=True;page.get_by_role('button',name='取消本次搜索',exact=True).click();page.wait_for_timeout(100);assert len(pending)==2
   page.evaluate("url=>{history.pushState({},'',url);dispatchEvent(new PopStateEvent('popstate'));}",new_url)
   page.wait_for_timeout(100);hold_post=hold_cancel=False
   for route,response in reversed(pending):route.fulfill(status=response.status_code,body=response.content,content_type='application/json')
   pending.clear();page.wait_for_timeout(100)
   assert page.url==new_url
   page.get_by_role('button',name='我想追问',exact=True).click()
   page.get_by_label('追问内容').fill('followup after old cancellation')
   page.get_by_role('button',name='发送追问',exact=True).click()
   expect(page.get_by_role('button',name='开始搜索',exact=True)).to_be_enabled()
   from urllib.parse import parse_qs
   assert posted[-1]['task_id']==parse_qs(urlsplit(new_url).query)['task'][0]
   (proof/f'{width}-races.json').write_text(json.dumps(dict(pagination_late_response_ignored=True,cancel_late_response_keeps_current_task=True,followup_sent_to_current_task=True)),encoding='utf-8')
   page.goto(original_url)
   expect(region.locator('article').first).to_be_visible()
   previous_title=region.locator('article h3').first.inner_text()
   held,steering=[],[]
   active={}
   def steer_route(route):
    method=route.request.method
    if method=='POST' and route.request.url.endswith('/steer'):
     steering.append(route);return
    if method=='POST' and route.request.url.endswith('/turns'):
     req=route.request.post_data_json
     active.update(persisted,task_id=req['task_id'],turn_id=req['turn_id'],state='searching',cards=[],answer_blocks=[],questions=[])
     held.append(route);return
    if method=='GET' and active and active['turn_id'] in route.request.url:
     route.fulfill(json=active);return
    route.fallback()
   page.route('**/workflow/**',steer_route)
   page.get_by_label('你想了解什么？').fill('original with in-flight change')
   page.get_by_role('button',name='开始搜索',exact=True).click()
   field=page.get_by_role('textbox',name='补充搜索要求',exact=True)
   field.fill('只看学院官网')
   send=page.get_by_role('button',name='发送引导')
   send.evaluate('(b)=>{b.click();b.click()}')
   expect(page.get_by_role('button',name='正在发送…')).to_be_disabled()
   assert len(steering)==1
   old=dict(active);first=steering.pop()
   active.update(turn_id=first.request.post_data_json['turn_id'])
   first.fulfill(json=active)
   expect(page.get_by_text('已发送引导：只看学院官网')).to_be_visible()
   expect(region.locator('article h3').first).to_have_text(previous_title)
   held.pop().fulfill(json={**old,'state':'cancelled'})
   field.fill('限材料方向')
   page.get_by_role('button',name='发送引导').click()
   expect(page.get_by_role('button',name='正在发送…')).to_be_disabled()
   second=steering.pop();assert active['turn_id'] in second.request.url
   active.update(turn_id=second.request.post_data_json['turn_id'])
   second.fulfill(json=active)
   expect(page.get_by_text('已发送引导：限材料方向')).to_be_visible()
   assert active['turn_id'] in page.url
   expect(region.locator('article h3').first).to_have_text(previous_title)
   page.get_by_role('form',name='补充搜索要求').screenshot(path=str(proof/f'{width}-guidance.png'))
   page.unroute('**/workflow/**',steer_route)
   owner[0]='bob';page.goto(original_url+'&q=alice-secret');expect(page.get_by_label('你想了解什么？')).to_have_value('')
   expect(page.get_by_role('region',name='已核对的搜索结果')).to_have_count(0)
   # A retrieved Diandian answer can be the only evidence in a turn.
   view=dict(persisted,task_id=ids['task'][0],turn_id=ids['turn'][0],cards=[],answer_blocks=[],
             xhs_search_mode='diandian',platform_status={'xiaohongshu':'unavailable'})
   report=dict(goal_id='g1',question='材料导师推荐',status='unavailable',reason='DIANDIAN_LOGIN_REQUIRED',
               authorization_url='/web-api/test/authorize',answer='',references=[])
   view['diandian_reports']=[report]
   retried=[]
   def diandian_route(route):
    if route.request.method=='POST':
     assert route.request.url.endswith('/diandian/retry')
     retried.append(True)
     report.update(status='ready',reason=None,answer='材料计算研究',references=[dict(title='来源原文',url='https://example.org/source',read_status='source_link')])
     view.update(platform_status={'xiaohongshu':'completed'})
    route.fulfill(json=view)
   page.route('**/workflow/tasks/**',diandian_route)
   for reason,message in [('DIANDIAN_NOT_CONFIGURED','当前工作台尚未启用点点连接。'),('DIANDIAN_BROWSER_UNAVAILABLE','点点浏览器暂时不可用，本轮未取得回答。')]:
    report['reason']=reason
    page.goto(original_url)
    expect(page.get_by_text(message,exact=True)).to_be_visible()
    expect(page.get_by_text('本次没有找到符合要求的可读资料。')).to_have_count(0)
    expect(page.get_by_role('button',name='登录点点')).to_have_count(0)
   report['reason']='DIANDIAN_LOGIN_REQUIRED'
   report['authorization_url']=None
   page.goto(original_url)
   expect(page.get_by_text('当前工作台未提供点点登录入口。')).to_be_visible()
   expect(page.get_by_role('button',name='重试本轮',exact=True)).to_be_visible()
   expect(page.get_by_role('button',name='登录点点')).to_have_count(0)
   if width==1440:
    page.get_by_role('region',name='小红书点点连接').screenshot(path=str(proof/'diandian-login-entry.png'))
   report['authorization_url']='/web-api/test/authorize'
   page.goto(original_url)
   expect(page.get_by_role('button',name='登录点点')).to_be_visible()
   expect(page.get_by_text('本次没有找到符合要求的可读资料。')).to_have_count(0)
   page.get_by_role('button',name='已登录，继续搜索').click()
   expect(page.get_by_text('材料计算研究',exact=True)).to_be_visible()
   source=page.get_by_role('navigation',name='本轮原文').get_by_role('link',name='来源原文')
   expect(source).to_have_attribute('href','https://example.org/source')
   expect(page.get_by_text('本次没有找到符合要求的可读资料。')).to_have_count(0)
   page.reload()
   expect(source).to_be_visible()
   assert len(retried)==1
   view['answer_blocks']=[dict(goal_id='g1',text='综合后的导师方向',citations=[dict(doc_id='d',evidence_id='e',url='https://example.org/source',label='来源原文')])]
   page.reload()
   expect(page.get_by_text('综合后的导师方向',exact=True)).to_be_visible()
   expect(page.get_by_text('材料计算研究',exact=True)).to_have_count(0)
   expect(page.get_by_text('查看点点回答',exact=True)).to_have_count(0)
   expect(page.get_by_role('heading',name='小红书点点')).to_have_count(0)
   expect(source).to_have_attribute('href','https://example.org/source')
   expect(page.get_by_role('region',name='已核对的搜索结果').locator('a[href="https://example.org/source"]')).to_have_count(1)
   view['answer_blocks']=[]
   report.update(status='unavailable',reason='DIANDIAN_ACCOUNT_RESTRICTED',answer='',references=[])
   page.reload()
   expect(page.get_by_text('点点提示当前账号受限（300011）。请稍后重试本轮。')).to_be_visible()
   expect(page.get_by_role('button',name='登录点点')).to_have_count(0)
   expect(page.get_by_role('button',name='重试本轮',exact=True)).to_be_visible()
   assert len(retried)==1
   view['state']='searching'
   report['reason']='DIANDIAN_LOGIN_REQUIRED'
   page.reload()
   expect(page.get_by_role('progressbar')).to_be_visible()
   page.get_by_role('button',name='已登录，继续搜索').click()
   expect(page.get_by_role('button',name='已记录，将在本轮继续')).to_be_disabled()
   assert len(retried)==1
   view['state']='completed'
   expect(page.get_by_text('材料计算研究',exact=True)).to_be_visible(timeout=8000)
   assert len(retried)==2
   page.unroute('**/workflow/tasks/**',diandian_route)
   view.update(state='awaiting_user',questions=[{'field':'goals.g1.content','question':'希望了解哪方面？','options':['研究方向','招生要求'],'can_skip':True}],platform_status={},diandian_reports=[])
   held_confirm=[]
   def progress_route(route):
    if route.request.url.endswith('/confirm'):
     held_confirm.append(route)
    else:route.fulfill(json=view)
   page.route('**/workflow/tasks/**',progress_route)
   page.reload()
   option=page.get_by_role('button',name='招生要求',exact=True)
   option.click()
   expect(option).to_have_attribute('aria-pressed','true')
   expect(page.get_by_role('button',name='研究方向',exact=True)).to_have_attribute('aria-pressed','false')
   selected_color=page.evaluate('() => { const probe = document.createElement("span"); probe.style.backgroundColor = "var(--accent-soft)"; document.body.append(probe); const color = getComputedStyle(probe).backgroundColor; probe.remove(); return color; }')
   expect(option).to_have_css('background-color',selected_color)
   page.get_by_role('dialog').screenshot(path=str(proof/f'{width}-selected.png'))
   page.get_by_role('button',name='确认并搜索').click()
   view.update(state='searching',questions=[],platform_status={'official':'completed','wechat':'searching','xiaohongshu':'searching','zhihu':'partial'})
   progress=page.get_by_role('list',name='各来源进度')
   expect(progress).to_be_visible(timeout=8000)
   assert held_confirm and progress.get_by_role('listitem').count()==4
   expect(progress.get_by_text('院校官网 · 已检索')).to_be_visible()
   expect(progress.get_by_text('微信公众号 · 正在检索')).to_be_visible()
   progress.screenshot(path=str(proof/f'{width}-sources.png'))
   view.update(state='completed')
   held_confirm[0].fulfill(json=view)
   expect(progress).to_have_count(0)
   page.unroute('**/workflow/tasks/**',progress_route)

   from workflow_repeat_search import check_retries
   check_retries(page,'http://localhost:5173/research')
   page.close();print(width,'PASS')
  browser.close()
