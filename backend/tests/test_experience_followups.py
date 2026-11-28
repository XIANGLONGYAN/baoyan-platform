from contextlib import asynccontextmanager
from types import SimpleNamespace
import json

import httpx
import pytest
from fastapi import APIRouter, FastAPI, HTTPException

from baoyan.modules.information_search import experience_sessions as sessions
from baoyan.modules.information_search.api import Source, SearchBlock, SearchResponse


@pytest.mark.asyncio
async def test_followups_persist_scope_bypass_old_pool_and_are_private(tmp_path, monkeypatch):
    owner = ['alice']
    calls = []
    async def terms(query, model, previous, preferences=None, followup=''):
        calls.append((query, [row.get('followup','') for row in previous], followup))
        schools = sessions.requested_schools(query, previous, followup)
        return ' '.join(schools) + ' 预推免 面试 ' + followup
    async def execute(payload, identity, **kwargs):
        platform = payload.sources[0]
        return SearchResponse(blocks=[SearchBlock(status='evidence', blocked_sources=[], points=[], sources=[
            Source(platform=platform, title=school+'面试经验', url=f'https://example.org/{platform}/{school}/{i}', read_status='readable')
            for school in ('南开大学','天津大学') for i in range(4)
        ])])
    monkeypatch.setattr(sessions,'search_terms',terms)
    app=FastAPI(); router=APIRouter()
    sessions.install(router,tmp_path/'rounds.sqlite',lambda:owner[0],execute)
    app.include_router(router)
    body={'session_id':'00000000-0000-4000-8000-000000000001','query':'南开大学化学学院预推免面试经验'}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        first=(await client.post('/experience-round',json=body)).json()
        assert first['pending_count']>0
        assert all('南开大学' in s['title'] for s in first['sources'])
        second=await client.post('/experience-round',json={**body,'round':1,'followup':'只看近两年'})
        assert second.status_code==200
        assert len(calls)==2  # Changed criteria cannot just drain the old pool.
        third=await client.post('/experience-round',json={**body,'round':2,'followup':'只看英语面试'})
        assert third.status_code==200
        assert calls[-1][1]==['','只看近两年']
        fourth=await client.post('/experience-round',json={**body,'round':3,'followup':'换成天津大学'})
        assert fourth.status_code==200
        assert fourth.json()['school_scope']==['天津大学']
        assert all('天津大学' in s['title'] for s in fourth.json()['sources'])
        assert (await client.post('/experience-round',json={**body,'round':3,'followup':'换成天津大学'})).json()==fourth.json()
        assert (await client.post('/experience-round',json={**body,'round':3,'followup':'其他追问'})).status_code==409
        restored=(await client.get('/experience-sessions/'+body['session_id'])).json()['rounds']
        assert [row['followup'] for row in restored]==['','只看近两年','只看英语面试','换成天津大学']
        owner[0]='bob'
        assert (await client.get('/experience-sessions/'+body['session_id'])).status_code==404
        assert (await client.post('/experience-round',json={**body,'round':4,'followup':'继续'})).status_code==409


@pytest.mark.asyncio
async def test_query_model_gets_user_history_and_rejects_wrong_school(monkeypatch):
    from baoyan.modules.xiaohongshu.connector import model
    captured=[]
    @asynccontextmanager
    async def client(*args,**kwargs): yield None
    async def run(content,**kwargs):
        captured.append(json.loads(content))
        return SimpleNamespace(answer='天津大学 化工 面试')
    monkeypatch.setattr(model,'create_model_client',client)
    monkeypatch.setattr(model,'run_model',run)
    monkeypatch.setattr(model.ModelSettings,'for_choice',lambda _:SimpleNamespace(model='test',thinking_mode=None,uses_responses=False))
    previous=[{'search_query':'南开大学 预推免','followup':'只看近两年'}]
    with pytest.raises(HTTPException) as error:
        await sessions.search_terms('南开大学化学学院预推免面试','configured',previous,{'schools':['天津大学']},followup='只看英语面试')
    assert error.value.detail['code']=='EXPERIENCE_QUERY_SCHOOL_MISMATCH'
    assert captured[0]['followups']==['只看近两年']
    assert captured[0]['current_followup']=='只看英语面试'
    assert captured[0]['preferences']['schools']==[]
    assert len(captured[0]['current_date'])==10


def test_school_cancellation_and_change():
    assert sessions.requested_schools('南开大学面试',[{'followup':'不限学校'}])==[]
    assert sessions.requested_schools('南开大学面试',[{'followup':'不限学校'}],'只看天津大学')==['天津大学']


def test_relative_years_do_not_invent_absolute_boundaries():
    assert sessions.preserve_relative_time('南开大学 面试 2024 2025',['南开大学面试','只看近两年'])=='南开大学 面试 近两年'
    assert sessions.preserve_relative_time('南开大学 2025',['只看近两年','只看2025年'])=='南开大学 2025'
    assert sessions.preserve_relative_time('南开大学 面试',['只看近两年','不限年份'])=='南开大学 面试'
