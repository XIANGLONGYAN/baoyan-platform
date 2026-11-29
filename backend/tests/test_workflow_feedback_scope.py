"""A learned topic cannot change the user's explicit retrieval scope."""
import httpx
import pytest
from test_search_workflow import Fixture,setup,body


@pytest.mark.asyncio
@pytest.mark.parametrize('query',['天津大学 2026 面试 活动回顾','清华大学 2026 面试','天津大学 2025 面试','天津大学 2026 报名'])
async def test_conflicting_feedback_query_never_reaches_adapter(tmp_path,query):
    f=Fixture();original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            for field,value in dict(school='天津大学',content='interview',time_range='2026',exclusions=['活动回顾'],platforms=['wechat']).items():
                result['scope_patch']['goals.g1.'+field]={'value':value,'status':'explicit','source':data['source_turn_ref']}
        if stage=='queries':result={'queries':[{'goal_id':'g1','platform':'wechat','query':query,'post_filters':['天津大学','2026','面试','排除活动回顾']}]}
        return result
    f.model=model;owner,app,runtime=setup(tmp_path,f)
    runtime.feedback_reader=lambda owner:{'version':1,'prefer':['活动回顾','清华大学','2025','报名'],'reduce':['面试']}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body(question='只看微信天津大学2026面试，不看活动回顾'))
    assert not f.searches, f.searches
    assert response.json()['state']=='failed'


@pytest.mark.asyncio
async def test_valid_query_reaches_adapter_and_owner_isolation_remains(tmp_path):
    f=Fixture();original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            for field,value in dict(school='天津大学',content='interview',time_range='2026',exclusions='活动回顾',platforms=['wechat']).items():
                result['scope_patch']['goals.g1.'+field]={'value':value,'status':'explicit','source':data['source_turn_ref']}
        if stage=='queries':result={'queries':[{'goal_id':'g1','platform':'wechat','query':'天津大学 ２０２６ 面试'}]}
        return result
    f.model=model;owner,app,runtime=setup(tmp_path,f);read=[]
    runtime.feedback_reader=lambda identity:read.append(identity) or ({'version':1,'prefer':['面试准备'],'reduce':[]} if identity=='alice' else {})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='completed'
    assert f.searches and all(sources==['wechat'] for _,_,sources in f.searches)
    assert all(query=='天津大学 ２０２６ 面试' for _,query,_ in f.searches)


@pytest.mark.asyncio
async def test_feedback_conflict_can_only_execute_after_scope_repair(tmp_path):
    f=Fixture();original=f.model;plans=[]
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            for field,value in dict(school='天津大学',content='interview',time_range='2026年',exclusions='不看活动回顾',platforms=['wechat']).items():
                result['scope_patch']['goals.g1.'+field]={'value':value,'status':'explicit','source':data['source_turn_ref']}
        if stage=='queries':
            plans.append(data)
            result={'queries':[{'goal_id':'g1','platform':'wechat','query':'天津大学 2026 面试'+(' 活动回顾' if len(plans)==1 else '')}]}
        return result
    f.model=model;owner,app,runtime=setup(tmp_path,f)
    runtime.feedback_reader=lambda identity:{'version':1,'prefer':['活动回顾'],'reduce':['面试']}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='completed' and len(plans)>=2
    assert f.searches and all(query=='天津大学 2026 面试' for _,query,_ in f.searches)
    assert 'previous_response_error' in plans[1]


def test_extra_university_and_relative_time_cannot_change_scope():
    from baoyan.modules.information_search.workflow_scope import validate_feedback_query
    from baoyan.modules.information_search.workflow_models import Query
    goal={'school':{'value':'天津大学','status':'confirmed'},'time_range':{'value':'近两年','status':'explicit'}}
    validate_feedback_query(Query(goal_id='g1',platform='wechat',query='天津大学 近2年'),goal)
    with pytest.raises(ValueError):validate_feedback_query(Query(goal_id='g1',platform='wechat',query='天津大学 清华大学 近2年'),goal)
    with pytest.raises(ValueError):validate_feedback_query(Query(goal_id='g1',platform='wechat',query='天津大学 2025'),goal)


@pytest.mark.asyncio
async def test_long_negative_prefix_rejected_at_actual_adapter_boundary(tmp_path):
    f=Fixture();original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            for field,value in dict(content='interview',exclusions='不要看活动回顾',platforms=['wechat']).items():
                result['scope_patch']['goals.g1.'+field]={'value':value,'status':'explicit','source':data['source_turn_ref']}
        if stage=='queries':result={'queries':[{'goal_id':'g1','platform':'wechat','query':'面试 活动回顾'}]}
        return result
    f.model=model;_,app,runtime=setup(tmp_path,f);runtime.feedback_reader=lambda owner:{'version':1,'prefer':['活动回顾']}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert result['state']=='failed' and f.searches==[]


def test_exact_institution_with_university_affiliation_is_allowed():
    from baoyan.modules.information_search.workflow_scope import validate_feedback_query
    from baoyan.modules.information_search.workflow_models import Query
    goal={'school':{'value':'北京大学医学部','status':'explicit'}}
    validate_feedback_query(Query(goal_id='g1',platform='wechat',query='北京大学医学部 面试'),goal)


@pytest.mark.asyncio
@pytest.mark.parametrize('excluded,query',[('interview','天津大学 面试'),('面试','天津大学 interview')])
async def test_excluded_known_equivalent_never_reaches_adapter(tmp_path,excluded,query):
    f=Fixture();original=f.model
    async def model(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':
            result['scope_patch'].pop('goals.g1.content',None)
            for field,value in dict(school='天津大学',exclusions=excluded,platforms=['wechat']).items():
                result['scope_patch']['goals.g1.'+field]={'value':value,'status':'explicit','source':data['source_turn_ref']}
        if stage=='queries':result={'queries':[{'goal_id':'g1','platform':'wechat','query':query}]}
        return result
    f.model=model;_,app,runtime=setup(tmp_path,f);runtime.feedback_reader=lambda owner:{'version':1,'prefer':['interview']}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
    assert f.searches==[] and result['state']=='failed'
