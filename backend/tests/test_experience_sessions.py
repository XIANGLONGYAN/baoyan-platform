import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import APIRouter, FastAPI

from baoyan.modules.information_search import experience_sessions as sessions
from baoyan.modules.information_search.api import Source, SearchResponse, SearchBlock


@pytest.mark.asyncio
async def test_rounds_are_persistent_private_idempotent_and_distinct(tmp_path, monkeypatch):
    owner = ['alice']
    calls = []
    async def terms(query, model, previous, preferences=None):
        return query + str(len(previous))
    async def execute(payload, identity, **kwargs):
        if kwargs.get('xhs_handler'):
            return await recovered_response(payload, identity, kwargs['xhs_handler'])
        calls.append((identity,payload.query,payload.sources))
        source = payload.sources[0]
        urls = [f'https://example.org/{source}/old',f'https://example.org/{source}/{payload.query}']
        return SearchResponse(blocks=[SearchBlock(status='evidence', blocked_sources=[],points=[],sources=[Source(platform=source,title='经验',url=url,read_status='readable') for url in urls])])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app = FastAPI(); router=APIRouter()
    sessions.install(router,tmp_path/'rounds.sqlite',lambda:owner[0],execute)
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'面试','model_choice':'configured'}
        first=await client.post('/experience-round',json=body)
        assert first.status_code==200
        assert len(first.json()['sources'])==8
        assert (await client.post('/experience-round',json=body)).json()==first.json()
        assert len(calls)==4
        second=await client.post('/experience-round',json={**body,'round':1})
        assert second.status_code==200
        assert len(second.json()['sources'])==4
        assert not {s['url'] for s in first.json()['sources']} & {s['url'] for s in second.json()['sources']}
        assert len((await client.get('/experience-sessions/'+body['session_id'])).json()['rounds'])==2
        assert (await client.post('/experience-round',json={**body,'query':'不同','round':2})).status_code==409
        owner[0]='bob'
        assert (await client.get('/experience-sessions/'+body['session_id'])).status_code==404
        assert (await client.post('/experience-round',json={**body,'round':1})).status_code==409


@pytest.mark.asyncio
async def test_concurrent_round_is_claimed_once_and_failure_is_retryable(tmp_path, monkeypatch):
    entered=asyncio.Event(); release=asyncio.Event(); count=[]
    async def terms(*args):
        count.append(1); entered.set(); await release.wait(); return '面试'
    async def execute(*args, **kwargs):
        return SearchResponse(blocks=[])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app=FastAPI(); router=APIRouter()
    sessions.install(router,tmp_path/'rounds.sqlite',lambda:'alice',execute); app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'面试'}
        first=asyncio.create_task(client.post('/experience-round',json=body))
        await entered.wait()
        assert (await client.post('/experience-round',json=body)).status_code==409
        release.set()
        assert (await first).status_code==200
        assert len(count)==1


@pytest.mark.asyncio
async def test_challenge_candidates_are_not_evidence_and_cached_pages_cost_no_search(tmp_path,monkeypatch):
    calls=[]; model_calls=[]
    async def terms(*args): model_calls.append(1); return '面试'
    async def execute(payload, owner, **kwargs):
        if kwargs.get('xhs_handler'):
            return await recovered_response(payload, owner, kwargs['xhs_handler'])
        p=payload.sources[0]; calls.append(p)
        return SearchResponse(blocks=[SearchBlock(status='source_blocked',blocked_sources=[p],points=[],sources=[Source(platform=p,title='验证',url=f'https://example.org/{p}/{i}',read_status='verification_required') for i in range(6)])])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app=FastAPI(); router=APIRouter(); sessions.install(router,tmp_path/'rounds.sqlite',lambda:'alice',execute);app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'面试'}
        results=[(await client.post('/experience-round',json={**body,'round':i})).json() for i in range(4)]
        assert [len(r['sources']) for r in results]==[0,0,0,0]
        assert [len(r['leads']) for r in results]==[10,10,4,0]
        assert [r['exhausted'] for r in results]==[False,False,True,True]
        assert len({s['url'] for r in results for s in r['leads']})==24
        assert len(calls)==4 and len(model_calls)==1
        restored=(await client.get('/experience-sessions/'+body['session_id'])).json()
        assert len(restored['rounds'])==4
        assert len(calls)==4 and len(model_calls)==1


@pytest.mark.asyncio
async def test_verified_cache_is_consumed_before_any_model_or_channel(tmp_path,monkeypatch):
    calls=[]
    async def forbidden(*args,**kwargs): calls.append(1); raise AssertionError('cache paging called a provider')
    def plan(*args):
        return SimpleNamespace(cached=[SimpleNamespace(user_supplied_text=False,source=Source(platform='official',title='可信正文',url=f'https://example.org/{i}',read_status='readable')) for i in range(24)])
    monkeypatch.setattr(sessions,'search_terms',forbidden)
    app=FastAPI(); router=APIRouter();sessions.install(router,tmp_path/'rounds.sqlite',lambda:'alice',forbidden,plan);app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'面试'}
        results=[(await client.post('/experience-round',json={**body,'round':i})).json() for i in range(3)]
        assert [len(r['sources']) for r in results]==[10,10,4]
        assert all(not r['leads'] for r in results)
        assert not calls
        restored=(await client.get('/experience-sessions/'+body['session_id'])).json()
        assert len(restored['rounds'])==3
        assert not calls


@pytest.mark.asyncio
async def test_preferences_use_existing_owner_table_and_invalidate_session(tmp_path,monkeypatch):
    from baoyan.modules.information_search.experience import create_experience_router,database,preferences_for
    owner=['alice']; captured=[]; path=tmp_path/'experience.sqlite'
    def read(identity):
        with database(path) as db: return preferences_for(db,identity).model_dump()
    async def terms(query,choice,previous,preferences):
        captured.append((query,preferences));return query
    async def execute(*args,**kwargs): return SearchResponse(blocks=[])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app=FastAPI();router=APIRouter()
    router.include_router(create_experience_router(path,lambda:owner[0],tmp_path/'message.sqlite',None,None,None))
    sessions.install(router,tmp_path/'rounds.sqlite',lambda:owner[0],execute,preference_reader=read);app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.patch('/experience-preferences',json={'schools':['厦门大学'],'interests':['面试']})).status_code==200
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'武汉大学面试'}
        first=await client.post('/experience-round',json=body)
        assert first.status_code==200
        assert captured==[('武汉大学面试',{'schools':['厦门大学'],'majors':[],'stages':[],'interests':['面试']})]
        await client.patch('/experience-preferences',json={'schools':['天津大学']})
        assert (await client.post('/experience-round',json=body)).status_code==409
        owner[0]='bob'
        assert (await client.get('/experience-preferences')).json()['schools']==[]
        assert (await client.post('/experience-round',json=body)).status_code==200
        assert captured[-1][1]['schools']==[]


@pytest.mark.asyncio
async def test_login_recovery_is_saved_per_owner_and_round(tmp_path, monkeypatch):
    from baoyan.modules.xiaohongshu.store import TaskStore
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord
    store=TaskStore(tmp_path/'tasks.sqlite3')
    task,_=store.create(ResearchRequest(mode='collect',keywords=['面试']), 'alice')
    owner=['alice']
    async def terms(*args): return '面试'
    async def execute(payload, identity, **kwargs):
        if kwargs.get('xhs_handler'):
            return await recovered_response(payload, identity, kwargs['xhs_handler'])
        platform=payload.sources[0]
        return SearchResponse(blocks=[SearchBlock(status='source_blocked', blocked_sources=[platform],
            points=[], sources=[], xhs_recovery_task_id=task.id if platform=='xiaohongshu' else None)])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app=FastAPI();router=APIRouter()
    sessions.install(router,tmp_path/'rounds.sqlite',lambda:owner[0],execute,tasks=store)
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        body={'session_id':'00000000-0000-4000-8000-000000000001','query':'面试'}
        result=(await client.post('/experience-round',json=body)).json()
        assert result['recovery_tasks']==[task.id]
        request={k:body[k] for k in ('session_id',)}
        request.update(round=0,task_id=task.id)
        owner[0]='bob'
        assert (await client.post('/experience-recover',json=request)).status_code==404
        owner[0]='alice'
        assert (await client.post('/experience-recover',json=request)).status_code==409
        store.claim(task.id)
        store.finish(task.id,'succeeded',ResearchResult(sources=[SourceRecord(note_id='a'*24,title='面试',source_url='https://www.xiaohongshu.com/explore/'+'a'*24,text='面试正文',detail_read=True,fetched_at='2026-11-25T00:00:00Z')]))
        import sqlite3,json
        with sqlite3.connect(tmp_path/'rounds.sqlite') as db:
            value=json.loads(db.execute("SELECT result FROM experience_rounds").fetchone()[0])
            value['sources']=[{'platform':'official','title':'other source','url':'https://example.com/official','excerpt':'other','read_status':'readable'}]
            value['leads']=[{'platform':'xiaohongshu','title':'old clue','url':'https://www.xiaohongshu.com/explore/'+'a'*24,'excerpt':'','read_status':'search_only'}]
            db.execute("UPDATE experience_rounds SET result=?", (json.dumps(value),))
        response=await client.post('/experience-recover',json=request)
        assert response.status_code==200, response.text
        assert response.json()['recovery_tasks']==[]
        assert 'xiaohongshu' not in response.json()['blocked_sources']
        assert not response.json()['exhausted']
        assert (await client.post('/experience-recover',json=request)).json()==response.json()
        assert len(response.json()['sources'])==2
        assert response.json()['sources'][0]['title']=='other source'
        assert response.json()['leads']==[]
        persisted=await client.get('/experience-sessions/'+body['session_id'])
        assert len(persisted.json()['rounds'][0]['sources'])==2

@pytest.mark.asyncio
async def test_remaining_candidates_do_not_inherit_login_recovery(tmp_path, monkeypatch):
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord
    from baoyan.modules.xiaohongshu.store import TaskStore

    tasks = TaskStore(tmp_path / 'tasks.sqlite3')
    task, _ = tasks.create(ResearchRequest(mode='collect', keywords=['面试']), 'alice')
    calls = []

    async def terms(*args):
        return '面试'

    async def execute(payload, owner, **kwargs):
        if kwargs.get('xhs_handler'):
            return await recovered_response(payload, owner, kwargs['xhs_handler'])
        platform = payload.sources[0]
        calls.append(platform)
        if platform == 'xiaohongshu':
            block = SearchBlock(status='source_blocked', blocked_sources=[platform], points=[],
                                sources=[], xhs_recovery_task_id=task.id)
        else:
            sources = [Source(platform=platform, title='面试', read_status='readable',
                              url=f'https://example.org/{platform}/{index}') for index in range(6)]
            block = SearchBlock(status='evidence', blocked_sources=[], points=[], sources=sources)
        return SearchResponse(blocks=[block])

    monkeypatch.setattr(sessions, 'search_terms', terms)
    app = FastAPI()
    router = APIRouter()
    sessions.install(router, tmp_path / 'rounds.sqlite', lambda: 'alice', execute, tasks=tasks)
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        session = '00000000-0000-4000-8000-000000000001'
        body = {'session_id': session, 'query': '面试'}
        first = (await client.post('/experience-round', json=body)).json()
        second = (await client.post('/experience-round', json={**body, 'round': 1})).json()
        assert [len(first['sources']), len(second['sources'])] == [10, 8]
        assert first['recovery_tasks'] == [task.id]
        assert second['recovery_tasks'] == []
        assert len(calls) == len(set(calls)) == 4

        note = 'a' * 24
        url = 'https://www.xiaohongshu.com/explore/' + note
        tasks.claim(task.id)
        tasks.finish(task.id, 'succeeded', ResearchResult(sources=[SourceRecord(
            note_id=note, source_url=url, title='面试', text='面试正文', detail_read=True,
            fetched_at='2026-11-25T00:00:00Z')]))
        request = {'session_id': session, 'task_id': task.id}
        assert (await client.post('/experience-recover', json={**request, 'round': 1})).status_code == 404
        for _ in range(2):
            assert (await client.post('/experience-recover', json={**request, 'round': 0})).status_code == 200
        rounds = (await client.get('/experience-sessions/' + session)).json()['rounds']
        assert rounds[0]['sources'][:-1] == first['sources']
        assert rounds[0]['sources'][-1]['url'] == url
        assert rounds[1] == second
        assert len(calls) == 4

@pytest.mark.asyncio
async def test_rounds_and_preparation_honor_the_users_source_scope(tmp_path, monkeypatch):
    from uuid import uuid4
    from baoyan.modules.information_search import search_memory

    calls, model_calls, cached_calls, official_calls = [], [], [], []
    async def rewrite(*args, **kwargs):
        model_calls.append(1)
        return '天津大学夏令营面经'

    async def execute(payload, owner, **kwargs):
        if kwargs.get('xhs_handler'):
            return await recovered_response(payload, owner, kwargs['xhs_handler'])
        calls.extend(payload.sources)
        return SearchResponse(blocks=[])

    def cached(payload, owner):
        cached_calls.append(payload.sources)
        return SimpleNamespace(cached=[])

    async def official(*args):
        official_calls.append(args)
        raise AssertionError('Explicitly restricted query must not start an official lookup.')

    async def clear(*args):
        return None

    monkeypatch.setattr(sessions, 'search_terms', rewrite)
    monkeypatch.setattr(search_memory, 'resolve_institution', official)
    monkeypatch.setattr(search_memory, 'clarify_institution_expression', clear)
    app = FastAPI()
    router = APIRouter()
    sessions.install(router, tmp_path/'rounds.sqlite', lambda: 'alice', execute, cached_plan=cached)
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        default = {'session_id': str(uuid4()), 'query': '天津大学夏令营'}
        assert (await client.post('/experience-round', json=default)).status_code == 200
        assert calls == ['official', 'wechat', 'xiaohongshu', 'zhihu']
        assert cached_calls[-1] == calls
        calls.clear()
        restricted = {'session_id': str(uuid4()), 'query': '只看知乎天津大学化工学院夏令营'}
        assert sessions.requested_schools(restricted['query'], []) == ['天津大学']
        assert sessions.requested_schools('明年天津大学夏令营', []) == ['天津大学']
        assert (await client.post('/experience-prepare', json={'question': restricted['query']})).status_code == 200
        assert (await client.post('/experience-round', json=restricted)).status_code == 200
        assert calls == cached_calls[-1] == ['zhihu']
        assert not official_calls
        calls.clear()
        assert (await client.post('/experience-round', json={**restricted, 'round': 1,
            'followup': '只看微信公众号 继续找'})).status_code == 200
        assert calls == ['wechat']
        calls.clear()
        assert (await client.post('/experience-round', json={**restricted, 'round': 2,
            'followup': '更多'})).status_code == 200
        assert calls == ['wechat']
        calls.clear()
        steps = len(model_calls)
        private = {'session_id': str(uuid4()), 'query': '只查QQ群里的内部消息'}
        assert (await client.post('/experience-prepare', json={'question': private['query']})).status_code == 422
        assert (await client.post('/experience-round', json=private)).status_code == 422
        assert not calls and len(model_calls) == steps
        assert sessions.experience_platforms('核对 https://mp.weixin.qq.com/s/synthetic') == (
            'official', 'wechat', 'xiaohongshu', 'zhihu')

def test_parallel_first_requests_migrate_the_legacy_rounds_database_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    import sqlite3
    from uuid import uuid4
    from fastapi.testclient import TestClient

    path = tmp_path/'legacy.sqlite'
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE experience_rounds(
            owner TEXT, session TEXT, round INTEGER, query TEXT, model TEXT, state TEXT, started REAL,
            result TEXT, PRIMARY KEY(owner,session,round))""")

    app = FastAPI()
    router = APIRouter()
    sessions.install(router, path, lambda: 'alice', None)
    app.include_router(router)

    def progress(_):
        with TestClient(app) as client:
            return client.get(f'/experience-progress/{uuid4()}/0').status_code

    with ThreadPoolExecutor(max_workers=8) as executor:
        assert list(executor.map(progress, range(16))) == [200] * 16
    with closing(sqlite3.connect(path)) as db:
        assert [row[1] for row in db.execute('PRAGMA table_info(experience_rounds)')].count('claim') == 1
    path.unlink()


async def recovered_response(payload, owner, handler):
    records = await handler(owner, payload.query)
    return SearchResponse(blocks=[SearchBlock(status='evidence', blocked_sources=[], points=[], sources=[
        Source(platform='xiaohongshu', title=r['title'], url=r['url'], read_status=r['read_status'],
               excerpt=r.get('excerpt'), read_text=r.get('match_text')) for r in records])])
