import asyncio
import json
import sqlite3
from contextlib import closing

import httpx
import pytest
from baoyan.modules.information_search import prompt_iteration as iteration
from baoyan.modules.information_search.workflow_store import WorkflowStore
from test_search_workflow import Fixture,body,setup


def test_aggregate_private_free_read_only_and_unknown_enum(tmp_path):
    path=tmp_path/'workflow.sqlite';store=WorkflowStore(path)
    with store.db() as db:
        for i,state in enumerate(('completed','failed','PRIVATE_USER_WORDS')):
            db.execute('INSERT INTO search_turns VALUES(?,?,?,?,?,?,?,?,?)',('private@example.com','task',str(i),'fp','SECRET_CONTEXT',state,'claim',0,'{"private":"USER_TERM"}'))
    before=path.read_bytes()
    counts=iteration.aggregate(path)
    assert counts['users']==1 and counts['turns']==3 and counts['states']['other']==1
    assert not any(s in json.dumps(counts) for s in ('private@example.com','SECRET_CONTEXT','USER_TERM','PRIVATE_USER_WORDS'))
    assert path.read_bytes()==before
    with pytest.raises(ValueError):iteration.candidate('queries','rule','base',{**counts,'raw':'secret'})


@pytest.mark.asyncio
async def test_candidate_paired_same_cases_no_auto_release_or_prompt_mutation(tmp_path):
    store=WorkflowStore(tmp_path/'workflow.sqlite')
    with store.db():pass
    calls=[]
    async def runner(stage,prompt,data):
        calls.append((stage,prompt,data))
        if stage=='proposal':return {'instruction':'保留明确学校原词','rationale':'generic only'}
        return {'queries':[{'goal_id':'g1','platform':'official','query':'天津大学 报名'}]}
    baseline='shared baseline'
    proposal=await iteration.propose('queries',baseline,iteration.aggregate(store.path),runner)
    cases=[{'id':'explicit_school','origin':'synthetic','input':{'available_platforms':['official'],'goals':[{'goal_id':'g1'}]},'required_terms':['天津大学']}]
    report=await iteration.compare(proposal,baseline,cases,runner,iteration.query_checks)
    assert report['release_state']=='candidate_only' and report['publication']=='team_review_required'
    assert calls[1][2]==calls[2][2] and all(report['cases'][0]['candidate']['checks'].values())
    assert set(calls[0][2])=={'stage','baseline','aggregate'}
    with pytest.raises(ValueError):await iteration.compare(proposal,'changed',cases,runner,iteration.query_checks)
    with pytest.raises(ValueError):await iteration.compare(proposal,baseline,[{**cases[0],'origin':'private'}],runner,iteration.query_checks)


@pytest.mark.asyncio
async def test_workflow_consumes_only_owner_feedback_on_wechat_planning(tmp_path):
    fixture=Fixture();owner,app,runtime=setup(tmp_path,fixture)
    reads=[]
    def feedback(identity):
        reads.append(identity)
        return {'version':2,'prefer':['报名延期'],'reduce':[]} if identity=='alice' else {}
    runtime.feedback_reader=feedback
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.post('/w/workflow/turns',json=body())).json()['state']=='completed'
        plans=[data for stage,data in fixture.calls if stage=='queries']
        assert plans[0]['personal_wechat_feedback']['prefer']==['报名延期']
        assert all('personal_wechat_feedback' not in data for stage,data in fixture.calls if stage!='queries')
        owner[0]='bob';fixture.calls.clear()
        assert (await client.post('/w/workflow/turns',json=body())).json()['state']=='completed'
        assert all(data['personal_wechat_feedback']=={} for stage,data in fixture.calls if stage=='queries')
    assert set(reads)=={'alice','bob'}


def test_committed_profile_replacement_and_owner_isolation(tmp_path):
    from baoyan.modules.information_search.wechat_preferences import PersonalStore,read_profile
    store=PersonalStore(tmp_path/'follows.sqlite')
    assert read_profile(store,'alice')=={}
    with store.database() as db:
        db.execute('INSERT INTO wechat_profiles(owner,version,profile) VALUES(?,?,?)',('alice',1,json.dumps({'prefer':['报名延期'],'reduce':['回顾']})))
    assert read_profile(store,'alice')['prefer']==['报名延期']
    assert read_profile(store,'bob')=={}
    with store.database() as db:
        db.execute('UPDATE wechat_profiles SET version=2,profile=? WHERE owner=?',(json.dumps({'prefer':['面试准备']}),'alice'))
    assert read_profile(store,'alice')=={'version':2,'prefer':['面试准备'],'reduce':[]}


@pytest.mark.asyncio
async def test_no_learning_or_feedback_read_if_private_cache_sufficient(tmp_path):
    from baoyan.modules.information_search.api import Source
    from types import SimpleNamespace
    f=Fixture();f.cache_sufficient=True
    owner,app,runtime=setup(tmp_path,f)
    def forbidden(*args):raise AssertionError('Cache hit must not invoke feedback learning/planning')
    runtime.feedback_reader=forbidden
    runtime.cached_plan=lambda *args:SimpleNamespace(cached=[SimpleNamespace(user_supplied_text=False,source=Source(platform='wechat',title='private verified',url='https://mp.weixin.qq.com/s/known',read_status='readable',read_text='2026-11-20 interview evidence'))])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and not f.searches
    assert not any(stage=='queries' for stage,_ in f.calls)



@pytest.mark.asyncio
async def test_official_only_never_reads_wechat_feedback(tmp_path):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            result['scope_patch']['goals.g1.platforms']={'value':['official'],'status':'explicit','source':'turn:'+data['turn_id']}
        return result
    runtime.runner=model
    def forbidden(*args):raise AssertionError('Official-only task must not read personal WeChat feedback')
    runtime.feedback_reader=forbidden
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.post('/w/workflow/turns',json=body(question='只看官网'))).json()['state']=='completed'
    assert all(sources==['official'] for _,_,sources in f.searches)
    assert all(not data['personal_wechat_feedback'] for stage,data in f.calls if stage=='queries')
