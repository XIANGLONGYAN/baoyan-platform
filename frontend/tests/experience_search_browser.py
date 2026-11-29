"""Built UI against real round routes/SQLite; provider results are fixed samples."""
import json,hashlib
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, APIRouter, HTTPException
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from baoyan.modules.information_search import experience_sessions as sessions
from baoyan.modules.information_search import institution_check
from baoyan.modules.information_search.api import SearchResponse, SearchBlock, Source
from baoyan.modules.information_search.experience import create_experience_router,database,preferences_for

ROOT=Path(__file__).resolve().parents[2]
PROOF=ROOT/'var'/'experience-proof'
PROOF.mkdir(parents=True,exist_ok=True)
owner=['browser-fixture']
model_calls=[]; source_calls=[]; routed_calls=[]
async def terms(query,choice,previous,preferences=None,followup=""):
    model_calls.append(query)
    if query.startswith('只看知乎'): return '招生经验'
    if query=='失败B': raise HTTPException(503,detail={'code':'MODEL_NOT_CONFIGURED'})
    return query+str(len(previous))
async def execute(payload,owner,**kwargs):
    p=payload.sources[0]
    source_calls.append(payload.query)
    routed_calls.append(p)
    if '来源边界' in payload.query or '无匹配资料核验' in payload.query:
        links = []
        if '来源边界' in payload.query and p == 'wechat':
            links = [
                Source(platform=p, title='可点公众号文章', url='https://mp.weixin.qq.com/s/visible',
                       read_status='verification_required'),
                Source(platform=p, title='缺少有效链接的资料', url='', read_status='unavailable'),
            ]
        return SearchResponse(blocks=[SearchBlock(status='source_blocked', blocked_sources=[p],
            unavailable_reasons={p:'verification_required'}, points=[], sources=links)])
    challenge='验证' in payload.query
    return SearchResponse(blocks=[SearchBlock(status='evidence',blocked_sources=[],points=[],sources=[Source(platform=p,title=p+' 面试 '+payload.query+str(i),url=('https://www.xiaohongshu.com/explore/'+hashlib.md5((payload.query+str(i)).encode()).hexdigest()[:24]+'?xsec_token=synthetic-reference&xsec_source=pc_search' if p=='xiaohongshu' else 'https://example.org/'+p+'/'+payload.query+str(i)),read_status='verification_required' if challenge else 'readable') for i in range(6 if challenge else 1)])])
async def no_clarification(question, model): return None
institution_check.clarify_institution_expression=no_clarification
async def institution(question, model):
    return institution_check.InstitutionCandidate(key=institution_check.institution_expression(question),school="示例大学",department="计算机学院",source_url="https://example.edu.cn/department",evidence="示例大学计算机学院",read_method="fixture")
institution_check.resolve_institution=institution
sessions.search_terms=terms
app=FastAPI(); router=APIRouter(prefix='/web-api/information-search')
preference_path=PROOF/'preferences.sqlite'
def read_preferences(owner):
    with database(preference_path) as db: return preferences_for(db,owner).model_dump()
router.include_router(create_experience_router(preference_path,lambda:owner[0],None,None,None))
sessions.install(router,PROOF/'rounds.sqlite',lambda:owner[0],execute,preference_reader=read_preferences);app.include_router(router)
with TestClient(app) as client, sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=__import__('os').environ.get('BAOYAN_CHROMIUM_EXECUTABLE'))
    for width in (1440,375):
        page=browser.new_page(viewport={'width':width,'height':1000})
        pending_preparation=[]
        hold_preparation=False
        hold_round=False
        pending_round=[]
        hold_library=False
        pending_assets=[]
        def serve(route):
            path=urlsplit(route.request.url).path
            if hold_library and path.startswith('/assets/LibraryPage-'):
                pending_assets.append(route)
                return
            if hold_round and path.endswith('/experience-round'):
                pending_round.append(route)
                return
            if hold_preparation and path.endswith('/experience-prepare'):
                pending_preparation.append(route)
                return
            if path.startswith('/web-api/information-search/'):
                response=client.request(route.request.method,path,content=route.request.post_data,headers={'content-type':'application/json'})
                return route.fulfill(status=response.status_code,json=response.json())
            if path.endswith('/auth/me'): data={'id':owner[0],'email':'demo@example.org','is_verified':True,'is_active':True}
            elif path.endswith('/xhs/capabilities'): data={'collection_enabled':True,'model_configured':True,'default_model':'deepseek-flash','model_options':['deepseek-flash','gpt-6.2-sol']}
            elif path.endswith('/xhs/tasks'):
                data = [dict(id=f'history-{i}', request={'question': f'历史调研{i}'},
                             status='succeeded', created_at='2026-11-28T01:00:00Z') for i in range(5)]
            elif path.startswith('/web-api/'): data=[]
            else:
                file=ROOT/'frontend'/'dist'/(path.lstrip('/') if path.startswith('/assets/') else 'index.html')
                return route.fulfill(path=file)
            route.fulfill(json=data)
        page.route('**/*',serve)
        page.goto('http://127.0.0.1:5173/research?session=00000000-0000-4000-8000-000000000001')
        heading = page.locator('.xhs-page-heading')
        expect(heading.get_by_role('heading',name='经验搜集',exact=True)).to_be_visible()
        expect(heading.get_by_role('link',name='返回首页',exact=True)).to_have_attribute('href','/')
        expect(heading.get_by_role('link')).to_have_count(1)
        expect(heading.get_by_text('把经验找出来，把出处留下来。')).to_have_count(0)
        tabs = page.get_by_role('navigation',name='信息搜集内的功能',exact=True)
        expect(tabs.get_by_role('link',name='收藏夹',exact=True)).to_have_attribute('href','/research/library')
        expect(tabs.get_by_role('link',name='消息速递',exact=True)).to_have_attribute('href','/research/messages')
        history = page.locator('.xhs-history')
        expect(history.locator('summary')).to_have_text('调研记录')
        assert history.evaluate('(element) => !element.open')
        assert page.locator('.xhs-workspace').evaluate(
            '(element) => getComputedStyle(element).gridTemplateColumns.split(" ").length === 1')
        history.locator('summary').click()
        expect(history.get_by_role('link')).to_have_count(3)
        history.get_by_role('button', name='查看更多记录').click()
        expect(history.get_by_role('link')).to_have_count(5)
        expect(history.get_by_role('link', name='历史调研4', exact=False)).to_have_attribute('href', '/research/history-4')
        history.locator('summary').click()
        page.get_by_label('你想了解什么？').fill('厦门大学面试')
        assert page.get_by_label('搜索范围').count()==0
        expect(page.get_by_label('调研模型')).to_be_enabled()
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_be_visible()
        xhs_card=page.locator('.wechat-result').filter(has=page.get_by_text('小红书',exact=True)).first
        xhs_card.locator('h4 button').click()
        dialog=page.get_by_role('dialog')
        external=dialog.get_by_role('link',name='打开小红书原文')
        href=external.get_attribute('href')
        assert 'xsec_token=synthetic-reference' in href and 'xsec_source=pc_search' in href
        page.keyboard.press('Escape')

        from urllib.parse import parse_qs
        original_session=parse_qs(urlsplit(page.url).query)['session'][0]
        assert set(parse_qs(urlsplit(page.url).query)) == {'session'}
        page.get_by_role('button',name='我想追问',exact=True).click()
        page.get_by_label('追问内容').fill('再找一些')
        page.get_by_role('button',name='发送追问',exact=True).click()
        expect(page.get_by_role('heading',name='第 2 轮 · 已读取正文 4 篇')).to_be_visible()
        assert parse_qs(urlsplit(page.url).query)['session'][0]==original_session
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_have_count(0)
        page.reload()
        expect(page.get_by_role('heading',name='第 2 轮 · 已读取正文 4 篇')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.screenshot(path=str(PROOF/f'{width}-experience.png'),full_page=True)
        hold_preparation=True
        page.get_by_label('你想了解什么？').fill('延迟的新问题')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_text('正在准备新搜索：延迟的新问题',exact=True)).to_be_visible()
        expect(page.locator('.experience-round')).to_have_count(0)
        expect(page.locator('.wechat-result')).to_have_count(0)
        expect(page.get_by_label('你想了解什么？')).to_have_value('延迟的新问题')
        assert pending_preparation
        hold_preparation=False
        route=pending_preparation.pop()
        response=client.post('/web-api/information-search/experience-prepare',json=route.request.post_data_json)
        route.fulfill(status=response.status_code,json=response.json())
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_be_visible()
        page.get_by_label('你想了解什么？').fill('失败B')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_role('alert')).to_have_text('搜索未完成，请重试。')
        page.get_by_label('你想了解什么？').fill('来源边界')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        links = page.get_by_role('region',name='搜索线索')
        links.get_by_role('button',name='可点公众号文章',exact=True).click()
        dialog = page.get_by_role('dialog')
        expect(dialog.get_by_role('link',name='打开平台原文')).to_have_attribute('href','https://mp.weixin.qq.com/s/visible')
        expect(dialog.get_by_text('原文需要平台验证')).to_have_count(0)
        expect(page.get_by_text('缺少有效链接的资料')).to_have_count(0)
        page.keyboard.press('Escape')
        page.get_by_label('你想了解什么？').fill('无匹配资料核验')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_text('暂无相关资料。',exact=True)).to_be_visible()
        expect(page.get_by_role('region',name='搜索线索')).to_have_count(0)
        page.get_by_label('你想了解什么？').fill('验证')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 0 篇')).to_be_visible()
        assert parse_qs(urlsplit(page.url).query)['session'][0]!=original_session
        before=(len(model_calls),len(source_calls))
        page.get_by_role('button',name='查看更多结果',exact=True).click()
        expect(page.get_by_role('heading',name='第 2 轮 · 已读取正文 0 篇')).to_be_visible()
        page.get_by_role('button',name='查看更多结果',exact=True).click()
        expect(page.get_by_role('heading',name='第 3 轮 · 已读取正文 0 篇')).to_be_visible()
        expect(page.get_by_role('button',name='继续寻找更多')).to_be_disabled()
        assert page.locator('.wechat-result').count()==4
        assert (len(model_calls),len(source_calls))==before
        page.screenshot(path=str(PROOF/f'{width}-challenge-exhausted.png'),full_page=True)
        page.get_by_label('你想了解什么？').fill('预推免面经')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        memory=client.get('/web-api/information-search/experience-search-memory').json()
        if not memory['term_meanings']:
            expect(page.get_by_role('heading',name='你说的“面经”，是指面试经验吗？')).to_be_visible()
            page.get_by_role('button',name='确认并继续',exact=True).click()
            expect(page.get_by_role('heading',name='这次预推免面试经验，想看多长时间范围？')).to_be_visible()
            page.get_by_label('近两年',exact=True).check()
            page.get_by_role('button',name='确认并搜索',exact=True).click()
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_be_visible()
        memory=client.get('/web-api/information-search/experience-search-memory').json()
        assert memory['term_meanings']['面经']=='面试经验'
        assert memory['time_ranges']['预推免:面试经验']=='近两年'
        page.get_by_label('你想了解什么？').fill('示例大学计算机学院面试')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        if not memory['institutions']:
            expect(page.get_by_role('heading',name='你想查的是官网中的这个院系吗？')).to_be_visible()
            expect(page.get_by_role('link',name='查看官方依据')).to_have_attribute('href','https://example.edu.cn/department')
            page.get_by_role('button',name='确认并搜索',exact=True).click()
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_be_visible()
        assert client.get('/web-api/information-search/experience-search-memory').json()['institutions']
        page.screenshot(path=str(PROOF/f'{width}-clarifications.png'),full_page=True)
        before = len(routed_calls)
        page.get_by_label('你想了解什么？').fill('只看知乎 招生经验')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 1 篇')).to_be_visible()
        assert routed_calls[before:] == ['zhihu']
        page.get_by_label('你想了解什么？').fill('只查QQ群里的内部消息')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        expect(page.get_by_role('alert')).to_be_visible()
        assert routed_calls[before:] == ['zhihu']
        page.goto('http://127.0.0.1:5173/research?session=00000000-0000-4000-8000-000000000001')
        hold_round=True
        page.get_by_label('你想了解什么？').fill('迟到响应隔离')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        page.wait_for_timeout(500)
        assert pending_round
        hold_library=True
        tabs.get_by_role('link',name='收藏夹',exact=True).click()
        expect(page).to_have_url('http://127.0.0.1:5173/research/library')
        for _ in range(100):
            if pending_assets: break
            page.wait_for_timeout(50)
        assert pending_assets, 'The destination module must still be waiting when the old round finishes'
        hold_round=False
        route=pending_round.pop()
        response=client.post('/web-api/information-search/experience-round',json=route.request.post_data_json)
        route.fulfill(status=response.status_code,json=response.json())
        page.wait_for_timeout(500)
        expect(page).to_have_url('http://127.0.0.1:5173/research/library')
        hold_library=False
        for asset in pending_assets:
            asset.fulfill(path=ROOT/'frontend'/'dist'/urlsplit(asset.request.url).path.lstrip('/'))
        pending_assets.clear()
        page.goto('http://127.0.0.1:5173/research?q=厦门大学面试&session='+original_session+'&model=deepseek-flash')
        expect(page.get_by_label('你想了解什么？')).to_have_value('厦门大学面试')
        hold_round=True
        page.get_by_label('你想了解什么？').fill('同页迟到响应')
        page.get_by_role('button',name='开始搜索',exact=True).click()
        page.wait_for_timeout(500)
        assert pending_round
        assert pending_round[0].request.post_data_json['query']=='同页迟到响应'
        expect(page).to_have_url('http://127.0.0.1:5173/research?session='+pending_round[0].request.post_data_json['session_id'])
        page.locator('nav.section-tabs a[href="/research"]').click()
        expect(page).to_have_url('http://127.0.0.1:5173/research')
        hold_round=False
        route=pending_round.pop()
        response=client.post('/web-api/information-search/experience-round',json=route.request.post_data_json)
        route.fulfill(status=response.status_code,json=response.json())
        page.wait_for_timeout(500)
        expect(page).to_have_url('http://127.0.0.1:5173/research')
        expect(page.get_by_label('你想了解什么？')).to_have_value('')
        page.go_back()
        expect(page.get_by_label('你想了解什么？')).to_have_value('同页迟到响应')
        expect(page.get_by_role('heading',name='第 1 轮 · 已读取正文 4 篇')).to_be_visible()
        page.go_forward()
        expect(page).to_have_url('http://127.0.0.1:5173/research')
        expect(page.get_by_label('你想了解什么？')).to_have_value('')
        owner[0]='other-browser-owner'
        page.goto('http://127.0.0.1:5173/research?session='+original_session+'&q=不应显示他人问题&model=deepseek-flash')
        expect(page.get_by_label('你想了解什么？')).to_have_value('')
        page.wait_for_timeout(400)
        assert set(parse_qs(urlsplit(page.url).query)) == {'session'}
        expect(page.get_by_label('你想了解什么？')).to_have_value('')
        owner[0]='browser-fixture'
        page.goto('http://127.0.0.1:5173/research?session='+original_session+'&q=不可信旧参数')
        expect(page.get_by_label('你想了解什么？')).to_have_value('厦门大学面试')
        assert set(parse_qs(urlsplit(page.url).query)) == {'session'}
        page.goto('http://127.0.0.1:5173/research?q=独立示例预填')
        expect(page.get_by_label('你想了解什么？')).to_have_value('独立示例预填')
        page.close()
        print(width,'PASS')
    browser.close()
