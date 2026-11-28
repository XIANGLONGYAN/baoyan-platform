import httpx
import pytest
from fastapi import APIRouter,FastAPI
from baoyan.modules.information_search import search_memory,experience_sessions
from baoyan.modules.information_search.api import SearchResponse


@pytest.mark.asyncio
async def test_confirmed_memory_survives_reopen_and_is_isolated(tmp_path):
    path=tmp_path/'memory.sqlite';owner=['alice']
    app=FastAPI();router=APIRouter();search_memory.install(router,path,lambda:owner[0]);app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.get('/experience-search-memory')).json()=={'term_meanings':{},'time_ranges':{},'institutions':{}}
        assert (await client.post('/experience-search-memory',json={'kind':'term','key':'面经','value':'面试经验'})).status_code==200
        response=await client.post('/experience-search-memory',json={'kind':'time_range','key':'预推免:面试经验','value':'近五年'})
        assert response.json()['time_ranges']=={'预推免:面试经验':'近五年'}
        assert search_memory.read_memory(path,'alice').term_meanings=={'面经':'面试经验'}
        owner[0]='bob'
        assert (await client.get('/experience-search-memory')).json()=={'term_meanings':{},'time_ranges':{},'institutions':{}}


@pytest.mark.asyncio
async def test_institution_lookup_requires_user_confirmation_and_owner_bound_evidence(tmp_path,monkeypatch):
    owner=['alice'];calls=[]
    async def resolve(question,choice):
        calls.append(question)
        return search_memory.InstitutionCandidate(key='中科大的化学学院',school='中国科学技术大学',department='化学与材料科学学院',source_url='https://scms.ustc.edu.cn/',evidence='中国科学技术大学；化学与材料科学学院',read_method='browser')
    monkeypatch.setattr(search_memory,'resolve_institution',resolve)
    app=FastAPI();router=APIRouter();search_memory.install(router,tmp_path/'memory.sqlite',lambda:owner[0]);app.include_router(router)
    body={'question':'中科大的化学学院夏令营的bg要求是啥'}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/experience-prepare',json=body)
        assert response.json()['institution']['department']=='化学与材料科学学院'
        assert response.json()['memory']['institutions']=={}
        confirmation={'kind':'institution','key':'中科大的化学学院','value':'中国科学技术大学 化学与材料科学学院'}
        owner[0]='bob'
        assert (await client.post('/experience-search-memory',json=confirmation)).status_code==422
        owner[0]='alice'
        assert (await client.post('/experience-search-memory',json={**confirmation,'value':'天津大学 化工学院'})).status_code==422
        saved=(await client.post('/experience-search-memory',json=confirmation)).json()
        assert saved['institutions']['中科大的化学学院'].startswith('中国科学技术大学')
        assert (await client.post('/experience-prepare',json=body)).json()['institution_needed'] is False
        assert len(calls)==1
        await client.post('/experience-search-memory',json={'kind':'term','key':'bg','value':'申请背景'})
        memory=(await client.get('/experience-search-memory')).json()
        assert search_memory.apply_memory(body['question'],memory)=='中国科学技术大学 化学与材料科学学院夏令营的申请背景要求是啥'
        assert search_memory.apply_memory('BG bgx',memory)=='申请背景 bgx'


@pytest.mark.asyncio
async def test_official_lookup_failure_is_not_a_confirmed_candidate(tmp_path,monkeypatch):
    async def unavailable(*args):raise TimeoutError()
    monkeypatch.setattr(search_memory,'resolve_institution',unavailable)
    app=FastAPI();router=APIRouter();search_memory.install(router,tmp_path/'memory.sqlite',lambda:'alice');app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/experience-prepare',json={'question':'中科大的化学学院夏令营bg'})
        assert response.json()['lookup_error']=='OFFICIAL_LOOKUP_UNAVAILABLE'
        assert response.json()['memory']['institutions']=={}
        assert (await client.post('/experience-search-memory',json={'kind':'time_range','key':'全部检索','value':'近五年'})).status_code==422


def test_memory_does_not_override_explicit_time_or_spread_to_other_tasks():
    memory={'term_meanings':{'面经':'面试经验'},'time_ranges':{'预推免:面试经验':'近五年'}}
    assert search_memory.apply_memory('厦门大学预推免面经',memory,default_time=True)=='厦门大学预推免面试经验 近五年'
    assert search_memory.apply_memory('南开大学预推免面经 近两年',memory,default_time=True)=='南开大学预推免面试经验 近两年'
    assert search_memory.apply_memory('南开大学预推免面经 不限年份',memory,default_time=True)=='南开大学预推免面试经验 不限年份'
    assert search_memory.apply_memory('南开大学招生通知',memory,default_time=True)=='南开大学招生通知'


@pytest.mark.asyncio
async def test_search_uses_confirmations_and_pins_memory_per_task(tmp_path,monkeypatch):
    captured=[]
    async def terms(query,*args,**kwargs):captured.append(query);return query
    async def execute(*args,**kwargs):return SearchResponse(blocks=[])
    monkeypatch.setattr(experience_sessions,'search_terms',terms)
    app=FastAPI();router=APIRouter();experience_sessions.install(router,tmp_path/'rounds.sqlite',lambda:'alice',execute);app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        for kind,key,value in [('term','面经','面试经验'),('time_range','预推免:面试经验','近两年')]:
            assert (await client.post('/experience-search-memory',json=dict(kind=kind,key=key,value=value))).status_code==200
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'厦门大学预推免面经'}
        assert (await client.post('/experience-round',json=body)).status_code==200
        assert captured[-1]=='厦门大学预推免面试经验 近两年'
        await client.post('/experience-search-memory',json=dict(kind='time_range',key='预推免:面试经验',value='近五年'))
        assert (await client.post('/experience-round',json={**body,'round':1,'followup':'继续找'})).status_code==200
        assert captured[-1].endswith('近两年')
        assert (await client.post('/experience-round',json={**body,'session_id':'00000000-0000-4000-8000-000000000002'})).status_code==200
        assert captured[-1].endswith('近五年')

@pytest.mark.asyncio
async def test_unclear_institution_stops_before_official_lookup_and_search(tmp_path,monkeypatch):
    calls=[]
    async def clarify(question,choice):
        calls.append(question)
        return '你说的“花园”具体指哪个院系？是化学相关院系，还是其他意思？'
    async def forbidden(*args):
        raise AssertionError('Unconfirmed intent must not search official pages')
    monkeypatch.setattr(search_memory,'clarify_institution_expression',clarify)
    monkeypatch.setattr(search_memory,'resolve_institution',forbidden)
    app=FastAPI();router=APIRouter();search_memory.install(router,tmp_path/'memory.sqlite',lambda:'alice');app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/experience-prepare',json={'question':'南科大花园的夏令营要求bg是啥'})
        data=response.json()
        assert response.status_code==200
        assert '花园' in data['clarification']
        assert data['institution'] is None
        assert data['memory']['institutions']=={}
        assert calls==['南科大花园的夏令营要求bg是啥']

@pytest.mark.asyncio
async def test_intent_check_failure_blocks_preparation(tmp_path,monkeypatch):
    async def unavailable(*args):raise TimeoutError()
    monkeypatch.setattr(search_memory,'clarify_institution_expression',unavailable)
    app=FastAPI();router=APIRouter();search_memory.install(router,tmp_path/'memory.sqlite',lambda:'alice');app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        data=(await client.post('/experience-prepare',json={'question':'南科大花园夏令营'})).json()
        assert data['lookup_error']=='INTENT_CHECK_UNAVAILABLE'
        assert data['institution'] is None
