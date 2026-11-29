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
    proposal=iteration.candidate('queries','保留明确学校原词',baseline,iteration.aggregate(store.path))
    cases=[{'id':'explicit_school','origin':'synthetic','input':{'available_platforms':['official'],'goals':[{'goal_id':'g1'}]},'required_terms':['天津大学']}]
    report=await iteration.compare(proposal,baseline,cases,runner,iteration.query_checks)
    assert report['release_state']=='candidate_only' and report['publication']=='team_review_required'
    assert calls[0][2]==calls[1][2] and all(report['cases'][0]['candidate']['checks'].values())
    assert not hasattr(iteration,'propose')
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
        assert any(data['personal_wechat_feedback'].get('prefer')==['报名延期'] for data in plans)
        assert all(data['available_platforms']==['wechat'] for data in plans if data['personal_wechat_feedback'])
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


@pytest.mark.asyncio
async def test_mixed_planning_cannot_leak_personal_terms_to_other_sources(tmp_path):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='queries' and data['personal_wechat_feedback']:
            for query in result['queries']:query['query']+=' 本人反馈词'
        return result
    runtime.runner=model
    runtime.feedback_reader=lambda owner:{'version':1,'prefer':['本人反馈词'],'reduce':[]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.post('/w/workflow/turns',json=body())).json()['state']=='completed'
    assert any('本人反馈词' in query for _,query,sources in f.searches if sources==['wechat'])
    assert all('本人反馈词' not in query for _,query,sources in f.searches if sources!=['wechat'])
    for stage,data in f.calls:
        if stage=='queries' and data['available_platforms']!=['wechat']:
            assert not data['personal_wechat_feedback']
            assert not any('本人反馈词' in q['query'] for q in data['previous_queries'])


def test_invalid_optional_profile_degrades_without_breaking_search(tmp_path):
    from baoyan.modules.information_search.wechat_preferences import PersonalStore,read_profile
    store=PersonalStore(tmp_path/'follows.sqlite')
    with store.database() as db:
        db.execute('INSERT INTO wechat_profiles(owner,version,profile) VALUES(?,?,?)',('alice',1,'broken JSON'))
    assert read_profile(store,'alice')=={}


def test_candidate_checks_reject_excluded_terms_wrong_route_and_untrusted_url():
    case={'input':{'available_platforms':['wechat'],'goals':[{'goal_id':'g1','platforms':{'value':['wechat']}}]},'forbidden_positive_terms':['报名延期']}
    result=iteration.query_checks(case,{'queries':[{'goal_id':'g1','platform':'wechat','query':'天津大学 报名延期'}]})
    assert not result['exclusions']
    result=iteration.query_checks(case,{'queries':[{'goal_id':'g1','platform':'official','query':'天津大学','source_url':'https://untrusted.example'}]})
    assert not result['source_constraints'] and not result['trusted_links']


@pytest.mark.asyncio
async def test_offline_comparison_uses_production_call_schema_and_prompt_wrapper(monkeypatch):
    from baoyan.modules.information_search import workflow_model
    calls=[]
    async def model(stage,data,choice,schema,*,prompt_override=None):
        calls.append((stage,choice,schema.__name__,prompt_override))
        return {'queries':[{'goal_id':'g1','platform':'official','query':'public query'}]}
    monkeypatch.setattr(workflow_model,'model_json',model)
    output=await iteration.production_run('queries','candidate instruction',{},'deepseek-flash')
    assert output['queries'] and calls==[('queries','deepseek-flash','QueryPlan','candidate instruction')]


def test_single_owner_default_cli_never_generates_shared_candidate(tmp_path,monkeypatch):
    import sys
    store=WorkflowStore(tmp_path/'workflow.sqlite')
    with store.db() as db:
        db.execute('INSERT INTO search_turns VALUES(?,?,?,?,?,?,?,?,?)',('alice','t','r','fp','{}','completed','claim',0,'{}'))
    async def forbidden(*args,**kwargs):raise AssertionError('Usage must not trigger global model calls')
    monkeypatch.setattr(iteration,'production_run',forbidden)
    output=tmp_path/'report'
    monkeypatch.setattr(sys,'argv',['prompt_iteration',str(store.path),str(output)])
    iteration.main()
    assert json.loads((output/'aggregate.json').read_text())['users']==1
    assert [p.name for p in output.iterdir()]==['aggregate.json']


@pytest.mark.asyncio
async def test_optional_wechat_planning_failure_preserves_other_source_results(tmp_path):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    original=f.model
    async def model(stage,data,choice,schema):
        if stage=='queries' and data['personal_wechat_feedback']:raise ValueError('controlled optional plan failure')
        return await original(stage,data,choice,schema)
    runtime.runner=model;runtime.feedback_reader=lambda owner:{'version':1,'prefer':['报名'],'reduce':[]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and result['cards']
    assert any(sources==['official'] for _,_,sources in f.searches)
    assert not any(sources==['wechat'] for _,_,sources in f.searches)


@pytest.mark.asyncio
@pytest.mark.parametrize('bad_output',['official_query','official_link','source_url','duplicate_query'])
async def test_private_group_cannot_influence_official_links_or_abort_healthy_plans(tmp_path,bad_output):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='queries' and data['personal_wechat_feedback']:
            assert data['available_platforms']==['wechat'] and data['verified_directory_links']==[]
            if bad_output=='official_query':result['queries'][0]['platform']='official'
            elif bad_output=='official_link':result['follow_link_candidates']=['https://cs.tju.edu.cn/private-feedback-influenced']
            elif bad_output=='source_url':result['queries'][0]['source_url']='https://cs.tju.edu.cn/private-feedback-influenced'
            else:result['queries'].append(dict(result['queries'][0]))
        return result
    runtime.runner=model;runtime.feedback_reader=lambda owner:{'version':1,'prefer':['personal term'],'reduce':[]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and result['cards']
    assert any(sources==['official'] for _,_,sources in f.searches)
    assert not any('private-feedback-influenced' in query for _,query,_ in f.searches)


def test_offline_check_rejects_nonofficial_url_and_repeated_keyword_pair():
    case={'input':{'available_platforms':['wechat'],'goals':[{'goal_id':'g1'}],'verified_directory_links':['https://cs.tju.edu.cn/post']}}
    assert not iteration.query_checks(case,{'queries':[{'goal_id':'g1','platform':'wechat','query':'topic','source_url':'https://cs.tju.edu.cn/post'}]})['trusted_links']
    assert not iteration.query_checks(case,{'queries':[{'goal_id':'g1','platform':'wechat','query':'topic'},{'goal_id':'g1','platform':'wechat','query':'same topic'}]})['unique_plans']


def test_explicit_feedback_aggregate_counts_only_final_choice_and_no_private_words(tmp_path):
    from baoyan.modules.information_search.wechat_preferences import PersonalStore,rate
    store=PersonalStore(tmp_path/'follows.sqlite')
    with store.database() as db:
        for owner,key,title in [('alice','private-key-a','PRIVATE_ARTICLE_A'),('bob','private-key-b','PRIVATE_ARTICLE_B')]:
            db.execute('INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found) VALUES(?,?,?,?,?,?,?,?)',(owner,key,'biz:private','private-label',title,'https://private.example','PRIVATE_BODY',0))
        ids=[row[0] for row in db.execute('SELECT id FROM personal_wechat_articles ORDER BY id')]
    assert rate(store,'alice',ids[0],'helpful')
    assert rate(store,'alice',ids[0],'less')
    assert rate(store,'bob',ids[1],'neutral')
    assert not rate(store,'bob',ids[0],'helpful')
    before=store.path.read_bytes();result=iteration.aggregate_feedback(store.path)
    assert result['users']==2 and result['rated_articles']==2
    assert result['ratings']==dict(helpful=0,neutral=1,less=1,other=0)
    assert store.path.read_bytes()==before
    assert not any(word in json.dumps(result) for word in ['alice','bob','PRIVATE','private-key','private.example'])
    assert iteration.aggregate_feedback(tmp_path/'absent.sqlite')['availability']=='unavailable'
    workflow=WorkflowStore(tmp_path/'workflow.sqlite')
    with workflow.db():pass
    proposal=iteration.candidate('queries','Team general rule','baseline',iteration.aggregate(workflow.path,store.path))
    assert proposal['aggregate']['explicit_feedback']==result
    assert proposal['signal_basis']=={'primary':'explicit_feedback','states_and_usage':'diagnostic_only','automatic_signal_selection':False}
