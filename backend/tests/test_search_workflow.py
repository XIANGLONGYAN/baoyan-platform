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
    f=Fixture();f.cache_sufficient=True
    normal=f.model

    async def no_planning(stage,data,choice,schema):
        assert stage not in ('interpret', 'queries'), 'A request to read one official link can go straight to reading'
        if stage in ('assess', 'compose'):
            assert url in data['question']
        return await normal(stage,data,choice,schema)

    f.model=no_planning
    _,app,_=setup(tmp_path,f)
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


@pytest.mark.asyncio
@pytest.mark.parametrize('legacy',[False,True])
async def test_goal_scoped_vocabulary_clarification_can_be_answered(tmp_path,legacy):
    fixture=Fixture()
    base=fixture.model
    async def model(stage, data, choice, schema):
        answer=await base(stage,data,choice,schema)
        if stage=='interpret' and not data['confirmation_events']:
            answer.update(action='ask_user',questions=[dict(field='goals.g1.term.AI for Science',
                question='关注哪些应用？',options=[],can_skip=False)])
        return answer
    fixture.model=model
    _,app,runtime=setup(tmp_path,fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        request=body()
        view=(await client.post('/w/workflow/turns',json=request)).json()
        assert [q['field'] for q in view['questions']]==['term.AI for Science']
        field='term.AI for Science'
        if legacy:
            field='goals.g1.term.AI for Science'
            with runtime.store.db() as db:
                row=db.execute('SELECT data FROM search_turns WHERE id=?',(request['turn_id'],)).fetchone()
                data=json.loads(row['data'])
                data['questions'][0]['field']=field
                db.execute('UPDATE search_turns SET data=? WHERE id=?',(json.dumps(data),request['turn_id']))
        path=f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}/confirm"
        view=(await client.post(path,json={'confirmations':[dict(field=field,value='科学计算')] })).json()
        assert view['state']=='completed'


@pytest.mark.asyncio
@pytest.mark.parametrize('question,expected', [
    ('华南理工大学材料学院2026年推免复试怎么安排？', '材料学院'),
    ('华南理工大学2026年推免复试怎么安排？', ''),
])
async def test_skipped_department_cannot_prompt_again_on_model_recheck(tmp_path, question, expected):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model
    field = 'goals.g1.department'

    async def interpret(stage, data, choice, schema):
        result = await normal(stage, data, choice, schema)
        if stage == 'interpret':
            source = 'turn:' + data['turn_id']
            result['scope_patch']['goals.g1.school'] = dict(value='华南理工大学', status='explicit', source=source)
            if data['confirmation_events']:
                result['scope_patch'][field] = dict(value='旧学院', status='needs_recheck', source=source)
            else:
                result.update(action='ask_user', questions=[dict(field=field, question='确认院系？', can_skip=True)])
        return result

    fixture.model = interpret
    _, app, _ = setup(tmp_path, fixture)
    req = body(question=question)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['state'] == 'awaiting_user'
        result = (await client.post(f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}/confirm",
                                    json={'confirmations': [dict(field=field, skipped=True)]})).json()
    assert result['state'] == 'completed' and fixture.searches
    planned = next(data for stage, data in fixture.calls if stage == 'queries')
    assert (planned['goals'][0]['department']['value'] or '') == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix,required,expected', [
    ('不限学院，不限年份。', False, []),
    ('院系不限，年份不限。', False, []),
    ('不限学院。', False, ['time_range']),
    ('不限学院，不限年份。', True, ['department']),
    ('并非不限学院，年份不限。', False, ['department']),
    ('院系不限于数学学院。', False, ['department', 'time_range']),
])
async def test_first_search_does_not_ask_for_explicitly_open_fields(tmp_path, suffix, required, expected):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model

    async def interpret(stage, data, choice, schema):
        result = await normal(stage, data, choice, schema)
        if stage == 'interpret':
            source = 'turn:' + data['turn_id']
            result['scope_patch'] = {
                'goals.g1.school': dict(value='同济大学', status='explicit', source=source),
                'goals.g1.content': dict(value='夏令营报名', status='explicit', source=source),
                'goals.g1.platforms': dict(value=['official'], status='explicit', source=source),
            }
            result.update(action='ask_user', questions=[
                dict(field='goals.g1.department', question='哪个学院？', can_skip=not required),
                dict(field='goals.g1.time_range', question='哪年？', can_skip=True)])
        return result

    fixture.model = interpret
    _, app, _ = setup(tmp_path, fixture)
    req = body(question='同济大学夏令营如何报名参加？' + suffix)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=req)).raise_for_status().json()
    assert result['state'] == ('awaiting_user' if expected else 'completed')
    assert [q['field'].split('.')[-1] for q in result['questions']] == expected
    if not expected:
        planned = next(data for stage, data in fixture.calls if stage == 'queries')['goals'][0]
        assert all(planned[k]['status'] == 'unrestricted' for k in ('department', 'time_range'))


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix,required,source,ready', [
    ('只看小红书，直接搜索。', False, '', True),
    ('请直接搜索', False, '', True),
    ('不要直接搜索', False, '', False),
    ('对比其他学院，直接搜索', False, '', False),
    ('直接搜索', True, '', False),
    ('直接搜索', False, 'https://www.xjtu.edu.cn/', True),
    ('直接搜索', False, 'verified', False),
    ('直接搜索', False, 'other_school', True),
])
async def test_direct_search_keeps_literal_department(tmp_path, suffix, required, source, ready):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model
    field = 'goals.g1.department'

    async def interpret(stage, data, choice, schema):
        result = await normal(stage, data, choice, schema)
        if stage == 'interpret':
            for key, value in [('goals.g1.school', '西安交通大学'), (field, '材料学院')]:
                result['scope_patch'][key] = dict(value=value, status='explicit', source='turn:' + data['turn_id'])
            result.update(action='ask_user', questions=[dict(field=field, question='确认学院全称？',
                          can_skip=not required, options=['材料科学与工程学院'], source_url=source)])
            if source in ('verified', 'other_school'):
                result.update(action='verify_official', questions=[],
                              official_checks=[dict(field=field, expression='西安交通大学材料学院')])
        return result

    fixture.model = interpret
    _, app, runtime = setup(tmp_path, fixture)

    async def verify(expression, choice):
        if source == 'other_school':
            return dict(school='上海交通大学', department='材料科学与工程学院', source_url='https://www.sjtu.edu.cn/')
        return dict(school='西安交通大学', department='材料科学与工程学院', source_url='https://www.xjtu.edu.cn/')

    runtime.verify = verify
    req = body(question='仅搜索小红书，西安交通大学材料学院2026年推免复试的面试经验有哪些？不限制方向，' + suffix)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=req)).json()
    assert result['state'] == ('completed' if ready else 'awaiting_user')
    if ready:
        planned = next(data for stage, data in fixture.calls if stage == 'queries')
        assert planned['goals'][0]['department']['value'] == '材料学院'


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix,expected', [('直接搜索。', 'completed'), ('', 'awaiting_user')])
async def test_followup_direct_department(tmp_path, suffix, expected):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model
    first = body()

    async def interpret(stage, data, choice, schema):
        result = await normal(stage, data, choice, schema)
        if stage == 'interpret' and data['turn_id'] != first['turn_id']:
            field = 'goals.g1.department'
            for key, value in [('goals.g1.school', '西安交通大学'), (field, '材料学院')]:
                result['scope_patch'][key] = dict(value=value, status='explicit', source='turn:' + data['turn_id'])
            result.update(action='verify_official', questions=[],
                          official_checks=[dict(field=field, expression='西安交通大学材料学院')])
        return result

    async def unverified(expression, choice):
        return None

    fixture.model = interpret
    _, app, runtime = setup(tmp_path, fixture)
    runtime.verify = unverified
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.post('/w/workflow/turns', json=first)).json()['state'] == 'completed'
        follow = body(first['task_id'], 1, '换成2026年，西安交通大学材料学院推免复试考核内容是什么？' + suffix)
        assert (await client.post('/w/workflow/turns', json=follow)).json()['state'] == expected


@pytest.mark.asyncio
async def test_skipping_optional_questions_keeps_original_department_and_starts_search(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model

    async def interpret(stage, data, choice, schema):
        result = await normal(stage, data, choice, schema)
        if stage == 'interpret':
            if not data['confirmation_events']:
                result['scope_patch']['goals.g1.school'] = dict(
                    value='中山大学', status='explicit', source='turn:' + data['turn_id'],
                )
                field = 'goals.g1.department'
            else:
                field = 'term.AI for Science'
            result.update(action='ask_user', questions=[
                dict(field=field, question='需要进一步补充吗？', options=[], can_skip=True),
            ])
        return result

    fixture.model = interpret
    _, app, _ = setup(tmp_path, fixture)
    req = body(question='中山大学 材料学院AI for Science相关导师推荐')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['state'] == 'awaiting_user'
        result = (await client.post(f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}/confirm",
                                   json={'confirmations': [dict(field='goals.g1.department', skipped=True)]})).json()
    assert result['state'] == 'completed' and fixture.searches
    planned = next(data for stage, data in fixture.calls if stage == 'queries')
    assert planned['goals'][0]['department']['value'] == '材料学院'
    assert planned['goals'][0]['direction']['value'] == 'AI for Science'


@pytest.mark.asyncio
async def test_invalid_official_check_recovers_a_grounded_mentor_query(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal = fixture.model

    async def malformed_check(stage, data, choice, schema):
        if stage == 'interpret':
            return {'action': 'verify_official', 'official_checks': [
                {'field': 'goals.g1.school', 'expression': '中山大学材料学院'},
            ]}
        return await normal(stage, data, choice, schema)

    fixture.model = malformed_check
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(
            question='中山大学 材料学院AI for Science相关导师推荐'))).json()
    assert result['state'] == 'completed'
    assert fixture.searches == [('alice', '中山大学 材料学院 AI for Science 导师', ['official'])]


@pytest.mark.asyncio
@pytest.mark.parametrize(('question','expected_query'),[
    ('厦门大学能源学院有哪些做 AI for Science 的导师？备注 student@example.com','厦门大学 能源学院 AI for Science 导师'),
    ('只看官网，读 https://cs.tju.edu.cn/news/18.html。','https://cs.tju.edu.cn/news/18.html'),
    ('只查知乎：清华大学推免待录取何时确认？',None),
    ('找一些申请建议',None),
])
async def test_invalid_first_interpretation_attempts_only_a_bounded_allowed_official_query(tmp_path,question,expected_query):
    f=Fixture();f.cache_sufficient=True
    normal=f.model

    async def invalid_interpretation(stage,data,choice,schema):
        if stage=='interpret':
            return {'action':'invalid'}
        assert stage!='queries'
        return await normal(stage,data,choice,schema)

    f.model=invalid_interpretation
    _,app,_=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body(question=question))).json()
    if expected_query is None:
        assert result['state']=='failed' and not f.searches
    else:
        assert result['state']=='completed' and result['cards']
        assert f.searches==[('alice',expected_query,['official'])]


@pytest.mark.asyncio
@pytest.mark.parametrize('recovers', [True, False])
async def test_invalid_composition_citations_retry_and_preserve_checked_cards(tmp_path, recovers):
    fixture = Fixture()
    fixture.cache_sufficient = True
    original = fixture.model
    composition_attempts = []

    async def runner(stage, data, choice, schema):
        result = await original(stage, data, choice, schema)
        if stage == 'compose':
            composition_attempts.append(data.get('previous_response_error'))
            if len(composition_attempts) == 1 or not recovers:
                result['answer_blocks'][0]['citations'][0]['evidence_id'] = 'invented-citation'
        return result

    fixture.model = runner
    _, app, _ = setup(tmp_path, fixture)
    request = body(question='只看官网，查面试安排')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        view = (await client.post('/w/workflow/turns', json=request)).json()
        assert view['state'] == 'completed'
        assert view['cards'] and view['can_continue']
        assert view['answer_blocks']
        if not recovers:
            assert all(block['text'] == 'Evidence-based material' for block in view['answer_blocks'])
        assert all(cite['evidence_id'] != 'invented-citation'
                   for block in view['answer_blocks'] for cite in block['citations'])
        assert (await client.get(path)).json() == view
    assert composition_attempts[:2] == [None, 'Cite only a provided evidence_id, doc_id and goal_id combination.']


@pytest.mark.asyncio
async def test_malformed_expansion_plan_keeps_material_already_checked(tmp_path):
    fixture = Fixture()
    original = fixture.model
    attempts = []

    async def runner(stage, data, choice, schema):
        if stage == 'queries':
            attempts.append(stage)
            if len(attempts) > 1:
                return {'queries': 'invalid expansion response'}
        return await original(stage, data, choice, schema)

    fixture.model = runner
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        view = (await client.post('/w/workflow/turns', json=body(question='只看官网，查面试安排'))).json()
    assert len(attempts) == 3
    assert view['state'] == 'completed' and view['cards'] and view['answer_blocks']


@pytest.mark.asyncio
@pytest.mark.parametrize('instruction', ['不查知乎', '不要看知乎', '只查官网和知乎，不看知乎'])
async def test_followup_excluding_one_source_preserves_previous_subset(tmp_path, instruction):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, app, _ = setup(tmp_path, fixture)
    first = body(question='只看官网和知乎，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert initial['state'] == 'completed'
        assert set(initial['platform_status']) == {'official', 'zhihu'}
        fixture.searches.clear()
        second = body(task=first['task_id'], version=initial['scope_version'], question='补充一些题型，'+instruction)
        result = (await client.post('/w/workflow/turns', json=second)).json()
        assert result['state'] == 'completed'
        assert [target for _, _, targets in fixture.searches for target in targets] == ['official'] or not fixture.searches
        assert result['cards'] and all(card['platform'] == 'official' for card in result['cards'])


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['哪些有官网原文依据？', '其中哪些是官网明确要求的？'])
async def test_official_evidence_followup_does_not_repeat_social_search(tmp_path, question):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, app, _ = setup(tmp_path, fixture)
    first = body(question='只看官网和知乎，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert set(initial['platform_status']) == {'official', 'zhihu'}
        fixture.searches.clear()
        fixture.calls.clear()
        second = body(task=first['task_id'], version=initial['scope_version'], question=question)
        result = (await client.post('/w/workflow/turns', json=second)).json()
        assert result['state'] == 'completed'
        assert all(stage != 'interpret' for stage, _ in fixture.calls)
        assert set(result['platform_status']) == {'official'}
        assert all(set(targets) == {'official'} for _, _, targets in fixture.searches)
        assert result['cards'] and all(card['platform'] == 'official' for card in result['cards'])


@pytest.mark.asyncio
async def test_invalid_first_interpretation_keeps_explicit_four_source_request(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    original = fixture.model

    async def invalid_interpretation(stage, data, choice, schema):
        if stage == 'interpret':
            return {'action': 'invalid'}
        assert stage != 'queries'
        return await original(stage, data, choice, schema)

    fixture.model = invalid_interpretation
    _, app, _ = setup(tmp_path, fixture)
    question = '厦门大学能源学院有哪些计算材料导师？请结合官网、公众号、知乎和小红书，备注 student@example.com'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question=question))).json()
    assert result['state'] == 'completed'
    assert {tuple(platforms) for _, _, platforms in fixture.searches} == {
        ('official',), ('wechat',), ('zhihu',), ('xiaohongshu',),
    }
    assert {query for _, query, _ in fixture.searches} == {'厦门大学 能源学院 导师'}


@pytest.mark.asyncio
async def test_page_read_does_not_overwrite_concurrent_recovery_snapshot(tmp_path, monkeypatch):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, app, runtime = setup(tmp_path, fixture)
    request = body(question='只看官网，查面试安排')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=request)).json()
        assert len(initial['cards']) > 1
        original_view = runtime.view
        changed = False

        def concurrent_recovery(row, offset=0):
            nonlocal changed
            if not changed:
                changed = True
                current = json.loads(row['data'])
                current['platform_status']['official'] = 'partial'
                with runtime.store.db() as db:
                    db.execute("UPDATE search_turns SET data=?, claim='recovered' WHERE id=?",
                               (json.dumps(current), row['id']))
            return original_view(row, offset)

        monkeypatch.setattr(runtime, 'view', concurrent_recovery)
        view = (await client.get(path + '?offset=1')).json()
        assert view['platform_status']['official'] == 'partial'
        state = runtime.store.turn('alice', request['task_id'], request['turn_id'])
        assert state['claim'] == 'recovered'
        assert json.loads(state['data'])['platform_status']['official'] == 'partial'


@pytest.mark.asyncio
async def test_invalid_first_plan_still_runs_explicit_source_queries(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    original = fixture.model

    async def invalid_plan(stage, data, choice, schema):
        return {'queries': None} if stage == 'queries' else await original(stage, data, choice, schema)

    fixture.model = invalid_plan
    _, app, _ = setup(tmp_path, fixture)
    request = body(question='天津大学智能与计算学部夏令营面试，结合官网、公众号、知乎和小红书。')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=request)).json()
    assert result['state'] == 'completed'
    assert set(result['platform_status']) == {'official', 'wechat', 'zhihu', 'xiaohongshu'}
    assert all('天津大学' in query and '面试' in query for _, query, _ in fixture.searches)


@pytest.mark.asyncio
async def test_more_search_survives_malformed_followup_interpretation(tmp_path):
    fixture = Fixture()
    original = fixture.model
    first = body(question='只看官网，查面试安排')

    async def recover_more(stage, data, choice, schema):
        if stage == 'interpret' and data['question'] == '再找一些':
            return {'action': 'invalid'}
        if stage == 'queries' and data['original_question'] == '再找一些':
            return {'queries': [dict(goal_id='g1', platform='official', query='interview more')]}
        return await original(stage, data, choice, schema)

    fixture.model = recover_more
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        fixture.searches.clear()
        again = body(task=first['task_id'], version=initial['scope_version'], question='再找一些')
        view = (await client.post('/w/workflow/turns', json=again)).json()
    assert view['state'] == 'completed'
    assert fixture.searches == [('alice', 'interview more', ['official'])]


@pytest.mark.asyncio
async def test_same_topic_explicit_source_followup_survives_invalid_interpretation(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    original = fixture.model

    composed_questions = []

    async def runner(stage, data, choice, schema):
        if stage == 'interpret' and data['question'].startswith('继续上一轮'):
            return {'action': 'invalid'}
        if stage == 'compose':
            composed_questions.append(data['question'])
        return await original(stage, data, choice, schema)

    fixture.model = runner
    _, app, _ = setup(tmp_path, fixture)
    first = body(question='只看官网和知乎，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert initial['state'] == 'completed'
        second = body(task=first['task_id'], version=initial['scope_version'],
                      question='继续上一轮，只查官网，有哪些面试题型？')
        view = (await client.post('/w/workflow/turns', json=second)).json()
    assert view['state'] == 'completed'
    assert view['cards'] and {c['platform'] for c in view['cards']} == {'official'}
    assert first['question'] == composed_questions[0] and second['question'] == composed_questions[-1]


@pytest.mark.asyncio
async def test_followup_does_not_reuse_old_browser_warning_index_snapshot(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    blocked_url = 'https://cs.tju.edu.cn/old-browser'
    clean_url = 'https://cs.tju.edu.cn/guide'

    async def seeded_search(payload, owner, **kwargs):
        matches = [
            Source(platform='official', title='招生 - 您当前使用浏览器版本过于老旧', url=blocked_url,
                   read_status='readable', read_text='历史写入的网页索引正文。', retrieval_method='official_index'),
            Source(platform='official', title='招生安排', url=clean_url, read_status='readable',
                   read_text='夏令营招生安排。', retrieval_method='official_index'),
        ]
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=matches, blocked_sources=[], points=[])])

    fixture.execute = seeded_search
    _, app, _ = setup(tmp_path, fixture)
    first = body(question='只看官网，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert {c['url'] for c in initial['cards']} == {blocked_url, clean_url}
        second = body(task=first['task_id'], version=initial['scope_version'], question='继续上一轮，只看官网，补充安排。')
        view = (await client.post('/w/workflow/turns', json=second)).json()
    assert view['state'] == 'completed'
    assert [card['url'] for card in view['cards']] == [clean_url]
    assert all(cite['url'] == clean_url for block in view['answer_blocks'] for cite in block['citations'])


@pytest.mark.asyncio
async def test_explicit_official_document_keeps_other_requested_sources(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, app, _ = setup(tmp_path, fixture)
    official_link = 'https://cs.tju.edu.cn/notices/18.htm'
    request = body(question=f'读取官网 {official_link}，同时搜索微信公众号、知乎和小红书的相关经验。')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        view = (await client.post('/w/workflow/turns', json=request)).json()
    assert view['state'] == 'completed'
    assert set(view['platform_status']) == {'official', 'wechat', 'zhihu', 'xiaohongshu'}
    assert ('alice', official_link, ['official']) in fixture.searches
    assert all(official_link not in query for _, query, platforms in fixture.searches if platforms != ['official'])


@pytest.mark.asyncio
async def test_filter_displayed_people_never_swaps_in_another_professor(tmp_path):
    fixture = Fixture()
    _, app, runtime = setup(tmp_path, fixture)
    first = body(question='只看官网，找做材料的导师')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        shown = initial['cards'][0]
        searches = list(fixture.searches)
        assert len(initial['cards']) > 1
        second = body(task=first['task_id'],version=initial['scope_version'],
                      question='这些老师中有做机器学习辅助材料设计的吗？')
        second.update(displayed_turn_id=first['turn_id'],displayed_doc_ids=[shown['doc_id']])
        result = (await client.post('/w/workflow/turns',json=second)).json()
        assert result['state']=='completed'
        assert [c['doc_id'] for c in result['cards']] == [shown['doc_id']]
        assert fixture.searches == searches
        third = body(task=first['task_id'],version=result['scope_version'],
                     question='除了这些老师以外，再找其他相关导师')
        third.update(displayed_turn_id=second['turn_id'],displayed_doc_ids=[shown['doc_id']])
        expanded = (await client.post('/w/workflow/turns',json=third)).json()
        assert expanded['state']=='completed'
        assert len(fixture.searches) > len(searches)


@pytest.mark.asyncio
async def test_followup_deduplicates_same_snapshot_across_historical_ids(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, app, runtime = setup(tmp_path, fixture)
    first = body(question='只看官网，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        prior = runtime.store.turn('alice', first['task_id'], first['turn_id'])
        data = json.loads(prior['data'])
        duplicate = {**data['documents'][0], 'doc_id': 'old-snapshot-from-other-reader'}
        data['documents'].append(duplicate)
        with runtime.store.db() as db:
            db.execute('UPDATE search_turns SET data=? WHERE id=?', (json.dumps(data), first['turn_id']))
        second = body(task=first['task_id'], version=initial['scope_version'], question='继续上一轮，只看官网，核对题型')
        view = (await client.post('/w/workflow/turns', json=second)).json()
    assert view['state'] == 'completed'
    assert len(view['cards']) == len({card['url'] for card in view['cards']}) == len(initial['cards'])


@pytest.mark.asyncio
async def test_zhihu_unread_leads_only_are_partial_after_reopening(tmp_path):
    fixture = Fixture()

    async def retrieve(payload, owner, **kwargs):
        sources = []
        if payload.sources == ['zhihu']:
            sources.append(Source(platform='zhihu', title='面试经历', url='https://zhuanlan.zhihu.com/p/123',
                                  read_status='excerpt_only', excerpt='尚未读取正文'))
        return SearchResponse(blocks=[SearchBlock(status='no_evidence', sources=sources,
                                                  blocked_sources=[], points=[])])

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    request = body(question='只查知乎，面试经验有哪些？')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=request)).json()
        assert (await client.get(path)).json() == result
    assert result['zhihu_candidates'] and not result['cards']
    assert result['platform_status']['zhihu'] == 'partial'


@pytest.mark.asyncio
async def test_distinct_channel_reasons_survive_a_partial_search(tmp_path):
    fixture = Fixture()
    normal = fixture.execute

    async def execute(payload, owner, **kwargs):
        platform = payload.sources[0]
        reasons = {'wechat': 'verification_required', 'official': 'connection_failed', 'zhihu': 'rate_limited'}
        if platform not in reasons:
            return await normal(payload, owner, **kwargs)
        sources = []
        if platform == 'zhihu':
            sources = [Source(platform='zhihu', title='可点候选', url='https://www.zhihu.com/question/123/answer/456',
                              read_status='excerpt_only', excerpt='尚未读取正文')]
        return SearchResponse(blocks=[SearchBlock(status='no_evidence', sources=sources,
            blocked_sources=[platform], points=[], unavailable_reasons={platform: reasons[platform]})])

    fixture.execute = execute
    _, app, _ = setup(tmp_path, fixture)
    request = body(question='结合官网、公众号、知乎和小红书查面试经验。')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=request)).json()
        assert (await client.get(path)).json() == result
    assert result['platform_reasons'] == {'wechat': 'verification_required', 'official': 'connection_failed', 'zhihu': 'rate_limited'}
    assert result['platform_status']['zhihu'] == 'partial'
    assert result['zhihu_candidates'] and all(card['platform'] != 'zhihu' for card in result['cards'])
    summary = next(data for stage, data in fixture.calls if stage == 'compose')
    assert '已检索到知乎候选链接' in summary['coverage_summary']['instructions']
    assert '可点候选' not in str(summary['approved_materials'])


@pytest.mark.asyncio
async def test_checked_followup_sources_are_visible_while_fresh_plan_is_pending(tmp_path):
    fixture = Fixture()
    ordinary = fixture.model
    planning = asyncio.Event()
    release = asyncio.Event()
    question = '继续上一轮，只看官网，核对可用材料。'

    async def runner(stage, data, choice, schema):
        if stage == 'interpret':
            assert data['question'] != question, 'An exact follow-up can reuse the confirmed scope'
        if stage == 'queries' and data['original_question'] == question:
            planning.set()
            await release.wait()
        return await ordinary(stage, data, choice, schema)

    fixture.model = runner
    _, app, _ = setup(tmp_path, fixture)
    first = body(question='只看官网，查面试安排')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        request = body(task=first['task_id'], version=initial['scope_version'], question=question)
        path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
        pending = asyncio.create_task(client.post('/w/workflow/turns', json=request))
        try:
            await asyncio.wait_for(planning.wait(), 3)
            active = (await client.get(path)).json()
            assert not pending.done() and active['state'] == 'planning'
            assert active['platform_status']['official'] == 'reused'
            assert active['checked_source_links'] and not active['cards'] and not active['answer_blocks']
            assert all(link['url'].startswith('https://cs.tju.edu.cn/') for link in active['checked_source_links'])
        finally:
            release.set()
        final = (await pending).json()
    assert final['state'] == 'completed' and final['cards'] and not final['checked_source_links']


@pytest.mark.parametrize(('question', 'allowed'), [
    ('继续上一轮，只看官网，核对可用材料。', True),
    ('继续上一轮，只看官网，官网明确写的是计算化学还是计算材料？', True),
    ('再找一些', True),
    ('继续上一轮，只看官网，核对浙江大学招生条件。', False),
    ('继续上一轮，只看官网，核对2027年安排。', False),
    ('继续上一轮，只看官网，核对 https://cs.tju.edu.cn/info/123.html 。', False),
    ('只看官网，核对清华推免。', False),
])
def test_fast_followup_preserves_scope_change_requests(question, allowed):
    from baoyan.modules.information_search.workflow_runtime import can_reuse_followup_scope
    assert can_reuse_followup_scope(question) is allowed


@pytest.mark.asyncio
async def test_exact_followup_keeps_previous_checked_links_if_assessment_fails(tmp_path):
    fixture = Fixture()
    runner = fixture.model
    first = body(question='只看官网，查面试安排')
    question = '继续上一轮，只看官网，核对往年原词。'
    assessing = asyncio.Event()
    release = asyncio.Event()

    async def broken_assessment(stage, data, choice, schema):
        if stage == 'assess' and data['question'] == question:
            assessing.set()
            await release.wait()
            return {'items': None}
        return await runner(stage, data, choice, schema)

    fixture.model = broken_assessment
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        request = body(task=first['task_id'], version=initial['scope_version'], question=question)
        path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
        ongoing = asyncio.create_task(client.post('/w/workflow/turns', json=request))
        try:
            await asyncio.wait_for(assessing.wait(), 3)
            view = (await client.get(path)).json()
            assert view['state'] == 'reading' and view['checked_source_links']
            assert not view['cards'] and not view['answer_blocks']
        finally:
            release.set()
        failed = (await ongoing).json()
    assert failed['state'] == 'failed' and failed['checked_source_links'] == view['checked_source_links']
    assert not failed['cards'] and not failed['answer_blocks']


@pytest.mark.asyncio
async def test_followup_reads_new_explicit_official_url_before_using_history(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    urls = (
        'https://scms.ustc.edu.cn/2026/0908/c2377a752586/page.htm',
        'https://yz.ustc.edu.cn/static/upload/article/ueditor/0a9b64666dca4753b8b1799aadd2d946.pdf',
    )
    reads = []

    async def fetch(payload, owner, **kwargs):
        reads.append(payload.query)
        text = '对应链接中已读取的正文。'
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[
            Source(platform='official', title='院校材料', url=payload.query, read_status='readable',
                   read_text=text, excerpt=text),
        ], blocked_sources=[], points=[])])

    fixture.execute = fetch
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        first = body(question=f'只查官网，阅读 {urls[0]} 。')
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert [card['url'] for card in initial['cards']] == [urls[0]]
        ask = body(task=first['task_id'], version=initial['scope_version'],
                   question=f'继续上一轮，只查官网，改读这条原文 {urls[1]} 。')
        follow = (await client.post('/w/workflow/turns', json=ask)).json()
    assert follow['state'] == 'completed'
    assert reads == list(urls)
    assert [card['url'] for card in follow['cards']] == [urls[1]]
    assert {cite['url'] for block in follow['answer_blocks'] for cite in block['citations']} == {urls[1]}

@pytest.mark.asyncio
async def test_search_reads_explicit_official_and_wechat_originals(tmp_path, monkeypatch):
    from baoyan.modules.information_search import api, diandian_turn
    from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults

    official = 'https://hic.zju.edu.cn/2024/0919/c85892a3017779/page.htm'
    wechat = ('https://mp.weixin.qq.com/s?__biz=MjM5Nzk5ODEwNA%3D%3D'
              '&mid=2649457605&idx=2&sn=3036dae321d88481de519101824cd7ff')
    text = '浙江大学研究方向与研究团队的公开资料，有完整正文可供引用。'
    calls = []

    async def read_official(owner, query):
        calls.append(('official', query))
        return [dict(url=query, title='导师主页', read_status='readable', read_text=text, match_text=text)]

    async def read_wechat(query, *, direct_urls=()):
        calls.append(('wechat', query))
        assert direct_urls == (wechat,)
        hit = WeChatHit(url=wechat, title='团队报道', read_status='readable')
        hit._read_text = text
        return WeChatResults(items=[hit])

    async def fetch(payload, owner, **kwargs):
        block = await api.build_block(owner, None, payload.query, None, platforms=payload.sources)
        return SearchResponse(blocks=[block])

    monkeypatch.setattr(api, 'official_sources', read_official)
    monkeypatch.setattr(api, 'search_wechat', read_wechat)
    fixture = Fixture()
    fixture.execute = fetch
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        query = f'请结合院校官网 {official} 和微信公众号原文 {wechat} 。'
        result = (await client.post('/w/workflow/turns', json=body(question=query))).json()
        assert set(calls) == {('official', official), ('wechat', wechat)}
        assert len(calls) == 2
        assert result['state'] == 'completed'
        assert {c['url'] for c in result['cards']} == {official, wechat}
        assert result['platform_status'] == {'official': 'completed', 'wechat': 'completed'}

        async def absent_session(*args, **kwargs):
            return {'status': 'unavailable', 'reason': 'DIANDIAN_LOGIN_REQUIRED'}

        monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
        monkeypatch.setattr(diandian_turn, 'query_for_workflow', absent_session)
        calls.clear()
        mixed = (await client.post('/w/workflow/turns', json=body(question=query + '同时查找小红书。'))).json()
        assert mixed['state'] == 'completed'
        assert set(calls) == {('official', official), ('wechat', wechat)}
        assert {c['url'] for c in mixed['cards']} == {official, wechat}
        assert mixed['platform_status']['xiaohongshu'] == 'unavailable'
        assert mixed['platform_reasons']['xiaohongshu'] == 'DIANDIAN_LOGIN_REQUIRED'
        assert mixed['diandian_available'] is False
        assert mixed['diandian_reports'][0]['status'] == 'unavailable'

        calls.clear()
        query = f'只查院校官网 {official} ，排除微信公众号 {wechat} 。'
        excluded = (await client.post('/w/workflow/turns', json=body(question=query))).json()
        assert calls == [('official', official)]
        assert [c['url'] for c in excluded['cards']] == [official]

@pytest.mark.asyncio
@pytest.mark.parametrize('recover_individual', [False, True])
async def test_explicit_originals_survive_invalid_assessment(tmp_path, monkeypatch, recover_individual):
    from baoyan.modules.information_search import diandian_turn

    official = 'https://hic.zju.edu.cn/2024/0919/c85892a3017779/page.htm'
    wechat = 'https://mp.weixin.qq.com/s/h1ezkmkHiN1WY2IbiDYRzg'
    other_teacher = 'https://person.zju.edu.cn/pjpan/636183.html'
    originals = {
        official: ('official', '于浩然导师主页', '于浩然的研究方向与团队介绍。'),
        wechat: ('wechat', '浙大团队报道', '于浩然团队的公开研究内容。'),
    }
    fallback_queries = []
    zhihu_queries = []
    fixture = Fixture()
    fixture.cache_sufficient = True

    async def retrieve(payload, owner, **kwargs):
        if payload.sources == ['zhihu']:
            zhihu_queries.append(payload.query)
        if payload.query not in originals:
            return SearchResponse(blocks=[SearchBlock(status='no_evidence',sources=[],blocked_sources=[],points=[])])
        platform, title, text = originals[payload.query]
        return SearchResponse(blocks=[SearchBlock(status='evidence',blocked_sources=[],points=[],sources=[
            Source(platform=platform,title=title,url=payload.query,read_status='readable',read_text=text),
        ])])

    async def fallback(owner, query, **kwargs):
        fallback_queries.append(query)
        return [dict(platform='official',url=other_teacher,title='潘鹏举主页',
                     read_status='readable',read_text='另一位导师。')]

    async def diandian(*args, **kwargs):
        return {'status':'unavailable','reason':'DIANDIAN_LOGIN_REQUIRED'}

    async def runner(stage, data, choice, schema):
        if stage == 'queries':
            return {'queries': []}
        if stage == 'assess' and (not recover_individual or len(data['documents_with_paragraph_ids']) > 1):
            return {'items': []}
        result = await fixture.model(stage,data,choice,schema)
        if stage == 'interpret':
            for key, value in {'school': '浙江大学', 'content': ['于浩然老师的研究方向'],
                               'platforms': ['official', 'wechat', 'zhihu', 'xiaohongshu']}.items():
                result['scope_patch']['goals.g1.' + key] = {
                    'value': value, 'status': 'explicit', 'source': 'turn:' + data['turn_id'],
                }
        return result

    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    monkeypatch.setattr(diandian_turn, 'query_for_workflow', diandian)
    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.fallback_search = fallback
    runtime.runner = runner
    request = body(question=f'浙江大学化学工程与生物工程学院的于浩然老师研究方向？'
                            f'请结合院校官网 {official} 、微信公众号 {wechat} 、知乎和小红书。')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns',json=request)).json()
        reopened = (await client.get(path)).json()

    assert result['state'] == 'completed'
    assert not fallback_queries
    assert zhihu_queries == ['浙江大学 于浩然 导师']
    assert {card['url'] for card in result['cards']} == set(originals)
    assert result['cards'] == reopened['cards']
    assert result['answer_blocks'] == reopened['answer_blocks']
    assert result['platform_status']['zhihu'] == 'completed'
    assert result['platform_reasons']['xiaohongshu'] == 'DIANDIAN_LOGIN_REQUIRED'
    if recover_individual:
        assert {cite['url'] for answer in result['answer_blocks'] for cite in answer['citations']} == set(originals)
    else:
        assert not result['answer_blocks']
        assert all(not card['summary'] and card['read_text'] for card in result['cards'])


@pytest.mark.asyncio
@pytest.mark.parametrize('second_page', ['verified', 'affiliation_unverified', 'combined'])
async def test_followup_preserves_both_requested_school_pages_and_only_supported_facts(tmp_path, second_page):
    fixture = Fixture()
    pages = {
        'https://pi.zju.edu.cn/a/page.psp': '甲老师从事人工智能辅助催化研究。',
        'https://hic.zju.edu.cn/b/page.htm': '乙老师从事电化学研究。',
    }
    first, second = pages
    visited = []

    async def retrieve(payload, owner, **kwargs):
        visited.append(payload.query)
        if payload.query not in pages:
            return SearchResponse(blocks=[SearchBlock(status='no_evidence', sources=[], points=[], blocked_sources=[])])
        source = Source(platform='official', title=pages[payload.query][:3], url=payload.query,
                        read_status='readable', read_text=pages[payload.query])
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], points=[], blocked_sources=[])])

    async def runner(stage, data, choice, schema):
        output = await fixture.model(stage, data, choice, schema)
        if stage == 'interpret':
            output['scope_patch']['goals.g1.platforms'] = dict(
                value=['official'], status='explicit', source='turn:' + data['turn_id'])
        if stage == 'assess':
            for item in output['items']:
                text = item['evidence'][0]['quote']
                item['contributions'][0]['text'] = text
                if text == pages[second] and second_page == 'affiliation_unverified':
                    item.update(decision='need_verification', contributions=[], hard_match={'department': 'unknown'})
        if stage == 'compose':
            # A partial initial answer must not erase the second approved original.
            materials = data['approved_materials']
            if 'existing_cited_answers' not in data or second_page != 'combined':
                materials = [next(m for m in materials if m['title'] == pages[first][:3])]
            output = {'answer_blocks': [dict(
                goal_id='g1', text=''.join(m['contributions'][0]['text'] for m in materials),
                citations=[dict(doc_id=m['doc_id'], evidence_id=m['evidence'][0]['evidence_id']) for m in materials])]}
        return output

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        start = body(question='浙江大学化工学院导师')
        previous = (await client.post('/w/workflow/turns', json=start)).json()
        request = body(start['task_id'], previous['scope_version'],
                       f'先打开学校原文 {first} 和 {second} ，核对学院及各自研究方向。')
        result = (await client.post('/w/workflow/turns', json=request)).json()
        path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
        reopened = (await client.get(path)).json()
    assert result['state'] == 'completed'
    assert visited.count(first) == visited.count(second) == 1
    assert {card['url']: card['read_text'] for card in result['cards']} == pages
    assert result['cards'] == reopened['cards']
    assert result['answer_blocks'] == reopened['answer_blocks']
    wanted = {first} if second_page == 'affiliation_unverified' else set(pages)
    assert {c['url'] for b in result['answer_blocks'] for c in b['citations']} == wanted
    text = ''.join(b['text'] for b in result['answer_blocks'])
    assert all((claim in text) == (url in wanted) for url, claim in pages.items())
    if second_page == 'combined':
        assert len(result['answer_blocks']) == 1


@pytest.mark.asyncio
async def test_named_followup_skips_unrelated_sufficient_cached_profile(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    calls = []

    async def retrieve(payload, owner, **kwargs):
        calls.append(payload.query)
        sources = [
            Source(platform='official', title=name, url=f'https://example.edu.cn/{index}',
                   read_status='readable', read_text=f'{name}教授的研究方向')
            for index, name in enumerate(['张明', '李亮'][:len(calls)])]
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=sources, points=[], blocked_sources=[])])

    async def runner(stage, data, choice, schema):
        output = await fixture.model(stage,data,choice,schema)
        if stage == 'interpret':
            for key, value in [('platforms', ['official']), ('content', data['question'])]:
                output['scope_patch']['goals.g1.'+key] = dict(
                    value=value, status='explicit', source='turn:' + data['turn_id'])
        return output

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        start = body(question='张明老师的研究方向')
        initial = (await client.post('/w/workflow/turns',json=start)).json()
        assert [card['title'] for card in initial['cards']] == ['张明']
        followup = body(start['task_id'],initial['scope_version'],'李亮老师怎么样？')
        result = (await client.post('/w/workflow/turns',json=followup)).json()
    assert len(calls) == 2
    assert [card['title'] for card in result['cards']] == ['李亮']
    assert [c['label'] for b in result['answer_blocks'] for c in b['citations']] == ['李亮']


@pytest.mark.asyncio
@pytest.mark.parametrize('interpreted_direction', ['AI for Science', 'AI + 电化学'])
async def test_cross_field_followup_requests_fresh_official_evidence(tmp_path, interpreted_direction):
    from baoyan.modules.information_search.official import FACULTY_SCOPE
    fixture = Fixture()
    fixture.cache_sufficient = True
    calls = []
    async def retrieve(payload, owner, **kwargs):
        calls.append((payload.query, FACULTY_SCOPE.get()))
        field = '电化学' if '电化学' in payload.query else '光伏'
        source = Source(platform='official', title=field+'教师主页', url=f'https://example.edu.cn/{len(calls)}',
                        read_status='readable', read_text='人工智能用于'+field+'研究。')
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], points=[], blocked_sources=[])])

    async def runner(stage, data, choice, schema):
        output = await fixture.model(stage, data, choice, schema)
        if stage == 'interpret':
            subject = interpreted_direction if data['mode'] == 'followup' else 'AI for Science'
            for key, value in [('platforms',['official']),('school','中山大学'),('department','材料学院'),('direction',subject)]:
                output['scope_patch']['goals.g1.'+key] = dict(
                    value=value, status='explicit', source='turn:' + data['turn_id'])
        if stage == 'queries':
            output['queries'][0]['query'] = '中山大学 材料学院 AI 导师'
        return output

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        initial = body(question='中山大学 材料学院AI for Science相关导师推荐')
        first = (await client.post('/w/workflow/turns',json=initial)).json()
        assert first['cards'][0]['title'] == '光伏教师主页'
        followup = body(initial['task_id'], first['scope_version'],
                        '有没有 AI + 电化学相关的导师？优先给出中山大学材料学院教师个人主页和相关研究实例。')
        second = (await client.post('/w/workflow/turns',json=followup)).json()
    assert len(calls) == 2 and '电化学' in calls[1][0]
    assert calls[1][1][:3] == ('中山大学','材料学院','AI + 电化学')
    assert second['platform_status']['official'] == 'completed'
    assert [c['title'] for c in second['cards']] == ['电化学教师主页']
