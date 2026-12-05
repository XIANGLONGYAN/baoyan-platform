import json
import asyncio
from copy import deepcopy
from uuid import uuid4
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI, APIRouter
from baoyan.modules.information_search.workflow_api import install
from baoyan.modules.information_search.api import Source, SearchResponse, SearchBlock


class Fixture:
    def __init__(self):
        self.calls=[];self.searches=[];self.ask=False;self.bad_quote=False;self.empty=False;self.two=False
        self.bodies=5
        self.cache_sufficient=False
    async def model(self,stage,data,choice,schema):
        self.calls.append((stage,deepcopy(data)))
        if stage=='interpret':
            patch={}
            if not data['scope_state']['goals']:
                patch={'goals.g1.content':{'value':'interview','status':'explicit','source':'turn:'+data['turn_id']}}
                if self.two:patch['goals.g2.content']={'value':'application','status':'explicit','source':'turn:'+data['turn_id']}
            questions=[]
            if self.ask and not data['confirmation_events']:
                questions=[{'field':'goals.g1.time_range','question':'希望哪个时间范围？','options':['近两年'],'can_skip':True},
                           {'field':'term.bg','question':'BG的含义是什么？','options':[],'can_skip':True}]
            return dict(action='ask_user' if questions else 'ready',scope_patch=patch,questions=questions)
        if stage=='queries':
            return dict(queries=[dict(goal_id=g['goal_id'],platform=p,query='public interview') for g in data['goals'] for p in data['available_platforms']])
        if stage=='assess':
            result=[]
            for d in data['documents_with_paragraph_ids']:
                quote=d['paragraphs'][0]['text']
                result.append(dict(doc_id=d['doc_id'],goal_id=data['goal']['goal_id'],decision='keep',
                    hard_match={k:'match' for k in ('school','department','stage','time','content')},time_basis='event',time_value='2026-11-20',
                    evidence=[dict(evidence_id=d['doc_id']+'-e1',paragraph_id=d['paragraphs'][0]['paragraph_id'],quote='FAKE' if self.bad_quote else quote)],
                    contributions=[dict(text='Evidence-based material',evidence_ids=[d['doc_id']+'-e1'])],source_type='personal_experience',coverage='partial'))
                result[-1]['satisfies_goal']=self.cache_sufficient
            return dict(items=result)
        if stage=='compose':
            d=data['approved_materials'][0]
            return dict(answer_blocks=[dict(goal_id=d['goal_id'],text='Supported answer',citations=[dict(doc_id=d['doc_id'],evidence_id=d['evidence'][0]['evidence_id'])])])
        raise AssertionError(stage)
    async def execute(self,payload,owner,**kwargs):
        self.searches.append((owner,payload.query,payload.sources))
        p=payload.sources[0]
        sources=[Source(platform=p,title=f'material {i}',url=f'https://cs.tju.edu.cn/post/{i}' if p=='official' else f'https://example.org/{p}/{i}',read_status='readable',
            excerpt='index-only preview',read_text='' if self.empty else f'2026-11-20 interview report {i}\nUseful first-hand information.') for i in range(self.bodies)]
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=sources,blocked_sources=[],points=[])])


def setup(tmp_path,fixture):
    owner=['alice'];app=FastAPI();router=APIRouter(prefix='/w')
    runtime=install(router,tmp_path/'workflow.sqlite',lambda:owner[0],fixture.execute,runner=fixture.model)
    app.include_router(router)
    return owner,app,runtime


def body(task=None,version=0,question='interview'):
    return dict(task_id=task or str(uuid4()),turn_id=str(uuid4()),expected_scope_version=version,question=question,model_choice='deepseek-flash')


@pytest.mark.asyncio
async def test_progress_visible_before_slow_source_returns(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.two = True
    wechat_calls = 0
    started, release = asyncio.Event(), asyncio.Event()
    normal_execute = fixture.execute

    async def gated_execute(payload, owner, **kwargs):
        nonlocal wechat_calls
        if payload.sources == ['wechat']:
            wechat_calls += 1
            if wechat_calls == 2:
                started.set()
                await release.wait()
        return await normal_execute(payload, owner, **kwargs)

    fixture.execute = gated_execute
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        request = body()
        url = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
        task = asyncio.create_task(client.post('/w/workflow/turns', json=request))
        try:
            await asyncio.wait_for(started.wait(), 5)
            async with asyncio.timeout(5):
                while True:
                    view = (await client.get(url)).json()
                    if view['platform_status'].get('official') == 'completed':
                        break
                    await asyncio.sleep(.01)
            assert view['state'] == 'searching'
            assert view['platform_status']['wechat'] == 'searching'
        finally:
            release.set()
            response = await task
        assert response.json()['platform_status']['wechat'] == 'completed'


@pytest.mark.asyncio
async def test_readable_and_blocked_results_from_one_source_show_partial(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal_execute = fixture.execute

    async def mixed_execute(payload, owner, **kwargs):
        response = await normal_execute(payload, owner, **kwargs)
        for block in response.blocks:
            block.blocked_sources.append(payload.sources[0])
        return response

    fixture.execute = mixed_execute
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body())).json()
    assert result['cards'] and set(result['platform_status'].values()) == {'partial'}


@pytest.mark.asyncio
async def test_four_stages_real_route_isolation_pagination_and_reference(tmp_path):
    f=Fixture();f.two=True
    owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();r=await c.post('/w/workflow/turns',json=request)
        assert r.status_code==200,r.text
        result=r.json();assert result['state']=='completed',runtime.store.turn('alice',request['task_id'],request['turn_id'])
        assert {stage for stage,_ in f.calls}=={'interpret','queries','assess','compose'}
        assert len(result['cards'])==10 and result['has_more']
        assert len(f.searches)==8
        count=len(f.calls)
        assert (await c.post('/w/workflow/turns',json=request)).json()==result
        assert len(f.calls)==count
        path=f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
        next_page=(await c.get(path+'?offset=10')).json()
        assert len(next_page['cards'])==10 and not {x['doc_id'] for x in next_page['cards']} & {x['doc_id'] for x in result['cards']}
        assert len(f.searches)==8
        ref=body(request['task_id'],1,'第二篇报名条件是什么')
        ref.update(displayed_turn_id=request['turn_id'],displayed_doc_ids=[x['doc_id'] for x in next_page['cards']])
        assert (await c.post('/w/workflow/turns',json=ref)).json()['state']=='completed'
        assert len(f.searches)==8
        owner[0]='bob'
        assert (await c.get(path)).status_code==404
        assert (await c.post(path+'/confirm',json={'confirmations':[dict(field='term.bg',value='private')]})).status_code==404


@pytest.mark.asyncio
async def test_confirm_skip_time_task_only_and_term_owner_memory(tmp_path):
    f=Fixture();f.ask=True
    owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        first=body(question='bg interview')
        response=(await c.post('/w/workflow/turns',json=first)).json()
        assert response['state']=='awaiting_user' and not f.searches
        path=f"/w/workflow/tasks/{first['task_id']}/turns/{first['turn_id']}/confirm"
        confirm=dict(confirmations=[dict(field='goals.g1.time_range',value='近两年'),dict(field='term.bg',value='applicant background',remember_term='bg')])
        result=(await c.post(path,json=confirm)).json();assert result['state']=='completed'
        assert runtime.store.scope('alice',first['task_id'])[1]['goals'][0]['time_range']['value']=='近两年'
        assert runtime.store.memories('alice','bg')[0]['meaning']=='applicant background'
        assert runtime.store.memories('bob','bg')==[]
        fresh=body(question='new bg interview')
        result=(await c.post('/w/workflow/turns',json=fresh)).json()
        assert result['state']=='awaiting_user'
        latest=[d for s,d in f.calls if s=='interpret'][-1]
        assert latest['scope_state']['goals']==[]
        assert all('time' not in m for m in latest['term_memories'])
        skip_path=f"/w/workflow/tasks/{fresh['task_id']}/turns/{fresh['turn_id']}/confirm"
        result=(await c.post(skip_path,json={'confirmations':[dict(field='goals.g1.time_range',skipped=True),dict(field='term.bg',skipped=True)]})).json()
        assert result['state']=='completed'
        assert runtime.store.scope('alice',fresh['task_id'])[1]['goals'][0]['time_range']['status']=='skipped'


@pytest.mark.asyncio
@pytest.mark.parametrize('mode',['empty','bad_quote','retired'])
async def test_no_excerpt_recommendation_fabricated_quote_or_retired_search(tmp_path,mode):
    f=Fixture();f.empty=mode=='empty';f.bad_quote=mode=='bad_quote'
    _,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body(question='只查QQ群内部消息' if mode=='retired' else 'interview')
        response=await c.post('/w/workflow/turns',json=request)
        if mode=='retired':
            assert response.status_code==422 and not f.calls and not f.searches
        else:
            result=response.json();assert result['cards']==[]
            assert result['state']==('completed' if mode=='empty' else 'failed')


@pytest.mark.asyncio
async def test_scope_versions_and_idempotency_fail_closed(tmp_path):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();assert (await c.post('/w/workflow/turns',json=request)).json()['state']=='completed'
        assert (await c.post('/w/workflow/turns',json={**request,'question':'changed'})).status_code==409
        assert (await c.post('/w/workflow/turns',json=body(request['task_id'],0))).status_code==409


@pytest.mark.asyncio
async def test_default_entry_uses_own_preferences_and_sufficient_cache_without_network(tmp_path):
    f=Fixture();f.cache_sufficient=True
    owner=['alice'];cached_calls=[]
    source=Source(platform='official',title='already read',url='https://cs.tju.edu.cn/post/1',read_status='readable',
                  read_text='2026-11-20 interview report with actual useful body')
    def cached(payload,identity):
        cached_calls.append(identity)
        return SimpleNamespace(cached=[SimpleNamespace(source=source,user_supplied_text=False)] if identity=='alice' else [])
    app=FastAPI();router=APIRouter(prefix='/w')
    runtime=install(router,tmp_path/'private.sqlite',lambda:owner[0],f.execute,runner=f.model,cached_plan=cached,
        preference_reader=lambda identity:{'schools':['Alice university']} if identity=='alice' else {'schools':[]})
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        a=(await c.post('/w/workflow/turns',json=body())).json()
        assert a['state']=='completed' and a['cards'] and not f.searches
        assert [d['preference_candidates'] for s,d in f.calls if s=='interpret']==[{'schools':['Alice university']}]
        assert not any(stage=='queries' for stage,_ in f.calls)
        owner[0]='bob';f.calls.clear()
        b=(await c.post('/w/workflow/turns',json=body())).json()
        assert b['state']=='completed' and f.searches
        assert all(identity=='bob' for identity,_,_ in f.searches)
        assert [d['preference_candidates'] for s,d in f.calls if s=='interpret']==[{'schools':[]}]
        assert cached_calls==['alice','bob']


@pytest.mark.asyncio
async def test_save_approved_body_uses_private_archive_without_rereading_platform(tmp_path,monkeypatch):
    from baoyan.modules.xiaohongshu.library.store import LibraryStore
    from baoyan.modules.xiaohongshu.library import organization
    library=LibraryStore(tmp_path/'library.sqlite');library.init()
    f=Fixture();owner=['alice'];app=FastAPI();router=APIRouter(prefix='/w')
    runtime=install(router,tmp_path/'workflow.sqlite',lambda:owner[0],f.execute,runner=f.model,library=library)
    app.include_router(router)
    monkeypatch.setattr(organization,'read_public_link',lambda *args: (_ for _ in ()).throw(AssertionError('Must not reread platform')))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();view=(await c.post('/w/workflow/turns',json=request)).json()
        card=next(card for card in view['cards'] if card['platform']=='official')
        path=f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}/cards/{card['doc_id']}"
        saved=await c.post(path)
        assert saved.status_code==200,saved.text
        assert saved.json()['snapshot']['text']==card['read_text']
        assert LibraryStore(library.path).get('alice',saved.json()['id']).snapshot.text==card['read_text']
        owner[0]='bob';assert (await c.post(path)).status_code==404


@pytest.mark.asyncio
async def test_healthy_empty_search_gets_one_equivalent_expansion(tmp_path):
    f=Fixture();original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='queries':
            for q in result['queries']:q['query']='expanded' if data['previous_queries'] else 'initial'
        return result
    f.model=model
    async def empty(payload,owner,**kwargs):
        f.searches.append((owner,payload.query,payload.sources))
        return SearchResponse(blocks=[SearchBlock(status='no_evidence',sources=[],blocked_sources=[],points=[])])
    f.execute=empty
    _,app,_=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and not result['cards']
    assert len(f.searches)==8 and {q for _,q,_ in f.searches}=={'initial','expanded'}


def test_cancelled_claim_cannot_commit_scope_or_memories(tmp_path):
    from baoyan.modules.information_search.workflow_store import WorkflowStore
    from baoyan.modules.information_search.workflow_models import TurnRequest
    from fastapi import HTTPException
    store=WorkflowStore(tmp_path/'cancel.sqlite');payload=TurnRequest(**body())
    row,_=store.start('alice',payload)
    store.cancel('alice',payload.task_id,payload.turn_id)
    with pytest.raises(HTTPException):
        store.commit_confirmed_scope('alice',payload.task_id,payload.turn_id,row['claim'],0,{'goals':[]},[dict(remember_term='bg',value='private',context='admission',id='confirmed')])
    assert store.scope('alice',payload.task_id)[0]==0 and not store.memories('alice','bg')


def test_interrupted_turn_expires_but_waiting_confirmation_does_not(tmp_path):
    from baoyan.modules.information_search.workflow_store import WorkflowStore
    from baoyan.modules.information_search.workflow_models import TurnRequest
    store=WorkflowStore(tmp_path/'interrupted.sqlite');payload=TurnRequest(**body())
    row,_=store.start('alice',payload)
    with store.db() as db:db.execute('UPDATE search_turns SET started=0')
    assert store.turn('alice',payload.task_id,payload.turn_id)['state']=='failed'
    retry=TurnRequest(**body(str(payload.task_id)))
    row,_=store.start('alice',retry)
    store.write('alice',retry.task_id,retry.turn_id,row['claim'],'awaiting_user',{})
    with store.db() as db:db.execute('UPDATE search_turns SET started=0')
    assert store.turn('alice',retry.task_id,retry.turn_id)['state']=='awaiting_user'


@pytest.mark.asyncio
async def test_directory_links_are_read_only_from_received_official_evidence(tmp_path):
    f=Fixture();original=f.model;url='https://cs.tju.edu.cn/notice/detail.html'
    async def model(stage,data,choice,schema):
        if stage=='queries' and data['previous_queries']:
            assert url in data['verified_directory_links']
            return dict(queries=[],follow_link_candidates=[url])
        result=await original(stage,data,choice,schema)
        if stage=='queries':result['queries']=[dict(goal_id='g1',platform='official',query='directory')]
        return result
    async def execute(payload,owner,**kwargs):
        f.searches.append((owner,payload.query,payload.sources))
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='Directory' if payload.query=='directory' else 'Article',url='https://cs.tju.edu.cn/directory.html' if payload.query=='directory' else url,read_status='readable',read_text='interview directory '+url if payload.query=='directory' else 'interview body with detailed evidence')],blocked_sources=[],points=[])])
    f.model=model;f.execute=execute
    _,app,_=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and [q for _,q,_ in f.searches]==['directory',url]


@pytest.mark.asyncio
async def test_one_source_timeout_keeps_other_bodies_and_verified_invitation(tmp_path):
    from baoyan.modules.information_search.api import Invitation
    f=Fixture();f.bodies=1;f.cache_sufficient=True;original=f.execute
    async def execute(payload,owner,**kwargs):
        if payload.sources==['wechat']:raise TimeoutError('controlled individual timeout')
        result=await original(payload,owner,**kwargs)
        if payload.sources==['official']:
            result.blocks[0].sources[0].invitation=Invitation(kind='notice',id='verified-official',label='天津大学',school='天津大学',department='计算机学院',source_url='https://cs.tju.edu.cn/',status='verified')
        return result
    f.execute=execute;_,app,_=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and result['platform_status']['wechat']=='unavailable'
    assert any(c['platform']=='official' and c.get('invitation') and c['invitation']['id']=='verified-official' for c in result['cards'])


@pytest.mark.asyncio
@pytest.mark.parametrize('unknown',[False,True])
async def test_model_selects_paragraph_server_fills_verbatim_quote(tmp_path,unknown):
    f=Fixture();f.cache_sufficient=True;original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='assess':
            for a in result['items']:
                a['evidence'][0]['quote']=''
                if unknown:a['evidence'][0]['paragraph_id']='not-an-original-paragraph'
        return result
    f.model=model;_,app,runtime=setup(tmp_path,f);request=body()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=request)).json()
    assert result['state']==('failed' if unknown else 'completed')
    if not unknown:
        import json
        data=json.loads(runtime.store.turn('alice',request['task_id'],request['turn_id'])['data'])
        assert all(a['evidence'][0]['quote'].startswith('2026-11-20 interview report') for a in data['assessments'])


@pytest.mark.asyncio
@pytest.mark.parametrize('url',['https://cs.tju.edu.cn/'+('long-cms-path/'*8)+'article.html','https://cs.tju.edu.cn/news/18.html'])
async def test_provided_official_url_preserves_long_path_and_excludes_sentence_punctuation(tmp_path,url):
    f=Fixture();f.cache_sufficient=True;_,app,_=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=body(question='只看官网，读'+url+'。'))).json()
    assert result['state']=='completed' and [q for _,q,_ in f.searches]==[url]


@pytest.mark.asyncio
async def test_composer_does_not_receive_source_failure_diagnostics(tmp_path):
    f=Fixture();f.two=True
    execute=f.execute;model=f.model
    async def partial(payload,owner,**kwargs):
        if payload.sources==['wechat']:raise TimeoutError('WECHAT_PROVIDER_UNAVAILABLE')
        return await execute(payload,owner,**kwargs)
    async def capture(stage,data,choice,schema):
        if stage=='compose':assert data.get('platform_status',{})=={}
        return await model(stage,data,choice,schema)
    f.execute=partial;f.model=capture
    owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();response=await c.post('/w/workflow/turns',json=request)
        assert response.json()['state']=='completed'
        data=json.loads(runtime.store.turn('alice',request['task_id'],request['turn_id'])['data'])
        assert data['platform_status']['wechat']=='unavailable'
        assert response.json()['answer_blocks']

@pytest.mark.parametrize(('label','expected'),[
    ('学校官网',['official']),('都可以',['official','wechat','xiaohongshu','zhihu']),
    ('官网、微信公众号、小红书、知乎',['official','wechat','xiaohongshu','zhihu']),
    ('仅查知乎',['zhihu']),
])
def test_platform_confirmation_preserves_user_source_scope(label,expected):
    from baoyan.modules.information_search.workflow_models import Value
    from baoyan.modules.information_search.workflow_runtime import apply_patch
    field='goals.g1.platforms'
    value=Value(value=label,status='confirmed',source='confirmation:c')
    confirmation=dict(id='c',field=field,skipped=False,value=label)
    scope=apply_patch({'goals':[]},{field:value},'t',[confirmation],{})
    assert set(scope['goals'][0]['platforms']['value'])==set(expected)
