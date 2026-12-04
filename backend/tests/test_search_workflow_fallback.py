from uuid import uuid4

import pytest

from baoyan.modules.information_search.workflow_fallback import supplement
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow


@pytest.mark.asyncio
async def test_official_fallback_uses_first_owner_question_and_verified_body(tmp_path):
    runtime = Workflow(tmp_path/'rounds.sqlite', None)
    original = '  中南大学  材料学院找做机器学习的导师，有没有海外经历？  '
    task = uuid4()
    def turn(question):
        return TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=0, question=question)
    first, _ = runtime.store.start('alice',turn(original))
    runtime.store.cancel('alice',task,first['id'])
    runtime.store.start('bob',turn('其他用户的问题'))
    request = turn('也看看就业去向')
    row, _ = runtime.store.start('alice',request)
    def field(value):
        return dict(value=value,status='explicit')
    goal = dict(goal_id='g1',school=field('中南大学'),department=field('材料学院'),direction=field('机器学习，海外经历'),content=field('导师'))
    calls = []
    async def lookup(owner, query, original_query):
        calls.append((owner,query,original_query))
        return [] if not original_query else [
            dict(platform='official',title='中南大学导师',url='https://mse.csu.edu.cn/info/123/123.htm',read_text='研究方向涉及机器学习。',read_status='readable'),
            dict(platform='official',title='索引',url='https://mse.csu.edu.cn/info/321/321.htm',read_text='',read_status='readable')]
    async def model(stage, data, choice, schema):
        assert choice == 'deepseek-flash'
        item = data['approved_materials'][0]
        return dict(answer_blocks=[dict(goal_id='g1',text='导师从事机器学习研究。',citations=[dict(doc_id=item['doc_id'],evidence_id=item['evidence'][0]['evidence_id'])])])
    runtime.fallback_search=lookup
    runtime.runner=model
    data={'selected_platforms':['official','wechat','zhihu','xiaohongshu']}
    stages=[]
    assert await supplement(runtime,'alice',row,request,{'goals':[goal]},data,stages.append,'SEARCH_MODEL_RESPONSE_INVALID')
    assert calls == [('alice','中南大学 材料学院 机器学习 导师',False),('alice',original,True)]
    assert stages == ['searching','searching']
    assert len(data['cards'])==1 and '机器学习' in data['cards'][0]['summary']
    assert data['answer_blocks'][0]['citations'][0]['url']==data['cards'][0]['url']
    assert not await supplement(runtime,'alice',row,request,{'goals':[goal]},{'selected_platforms':['wechat']},stages.append)

@pytest.mark.asyncio
async def test_refined_sufficient_stops_before_original_even_with_displayed_cards(tmp_path):
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_models import Contribution, Evidence
    runtime = Workflow(tmp_path/'turn.sqlite',None)
    request = TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0, question='天津大学化工学院导师',
                          displayed_doc_ids=['previous-card'],displayed_turn_id=uuid4())
    row,_ = runtime.store.start('viewer',request)
    goal = dict(goal_id='g1',school=dict(status='explicit',value='天津大学'))
    async def search(owner,query,original_query):
        assert not original_query
        return [dict(title='天津大学教师研究方向',url='https://chem.tju.edu.cn/info/123.htm',platform='official',
                     read_text='从事化学工程研究。',read_status='readable')]
    async def assess(request,goal,docs,budget):
        return [(docs[0], SimpleNamespace(satisfies_goal=True,
                  evidence=[Evidence(evidence_id='read1',paragraph_id='p1',quote='化学工程')],
                  contributions=[Contribution(text='从事化学工程研究。',evidence_ids=['read1'])]))]
    async def model(*args):
        return {'answer_blocks':[]}
    runtime.fallback_search=search;runtime._assess_documents=assess;runtime.runner=model
    data={'selected_platforms':['official']}
    stages=[]
    assert await supplement(runtime,'viewer',row,request,{'goals':[goal]},data,stages.append)
    assert stages==['searching'] and data['platform_status']['official']=='completed'


def test_quoted_passages_skip_directory_and_keep_research_and_overseas_facts():
    from baoyan.modules.information_search.workflow_fallback import quoted_passages
    from baoyan.modules.information_search.workflow_runtime import paragraphs
    body = '教授\n[研究领域](/faculty/list/index.htm)\nRESEARCH INTERESTS 研究方向\n材料设计、制备与第一性原理计算。\n英国剑桥大学访问学者，长期合作研究。'
    excerpts=quoted_passages(paragraphs(body),{})
    assert '材料设计、制备与第一性原理计算。' in excerpts.values()
    assert any('英国剑桥大学访问学者' in e for e in excerpts.values())
    assert all('/list/' not in e and e in body for e in excerpts.values())

@pytest.mark.asyncio
async def test_official_supplement_retains_prior_wechat_and_zhihu_evidence(tmp_path):
    runtime=Workflow(tmp_path/'history.sqlite',None)
    request=TurnRequest(task_id=uuid4(),turn_id=uuid4(),expected_scope_version=0,question='示例大学申请材料')
    row,_=runtime.store.start('viewer',request)
    goal={'goal_id':'g1','school':{'value':'示例大学','status':'explicit'},'content':{'value':'申请材料','status':'explicit'}}
    url='https://example.edu.cn/apply/1'
    async def search(*args,**kwargs):
        return [dict(platform='official',url=url,title='申请通知',read_status='readable',read_text='申请人需提交成绩单和一页个人陈述。')]
    async def assess(*args,**kwargs):return []
    async def runner(stage,data,choice,schema):
        m=data['approved_materials'][0]
        return dict(answer_blocks=[dict(goal_id='g1',text='需提交个人陈述。',citations=[dict(doc_id=m['doc_id'],evidence_id=m['evidence'][0]['evidence_id'])])])
    runtime.fallback_search=search;runtime._assess_documents=assess;runtime.runner=runner
    prior=[dict(doc_id=p,url='https://example.org/'+p,goal_id='g1',platform=p) for p in ['wechat','zhihu']]
    data={'selected_platforms':['official','wechat','zhihu'],'cards':prior,'documents':prior,
          'answer_blocks':[dict(goal_id='g1',text='既有两份正文',citations=[dict(doc_id=r['doc_id'],evidence_id='e1',url=r['url']) for r in prior])]}
    assert await supplement(runtime,'viewer',row,request,{'goals':[goal]},data,lambda stage:None,'SEARCH_MODEL_RESPONSE_INVALID')
    assert {v['platform'] for v in data['cards']}=={'official','wechat','zhihu'}
    assert {v['platform'] for v in data['documents']}=={'official','wechat','zhihu'}
    assert {c['url'] for b in data['answer_blocks'] for c in b['citations']}=={url,*(r['url'] for r in prior)}

def test_funded_project_grounding_survives_broad_research_heading():
    from baoyan.modules.information_search.workflow_fallback import quoted_passages
    from baoyan.modules.information_search.workflow_runtime import paragraphs
    body='研究方向\n团队关注能源材料。\n教学项目：主持本科教学培训。\n项目：基于机器学习的固体界面建模，国家自然科学基金面上项目，主持。'
    goal={'content':{'value':'推荐实际使用机器学习研究界面的教师','status':'explicit'}}
    quotes=quoted_passages(paragraphs(body),goal)
    assert any('机器学习的固体界面建模' in q for q in quotes.values())

@pytest.mark.asyncio
async def test_empty_initial_search_retries_official_source_through_turn_route(tmp_path):
    import httpx
    from test_search_workflow import Fixture, body, setup

    fixture = Fixture()
    fixture.empty = True
    ordinary_model = fixture.model

    async def scoped_model(stage, payload, choice, schema):
        result = await ordinary_model(stage, payload, choice, schema)
        if stage == 'interpret':
            result['scope_patch']['goals.g1.school'] = {
                'value': '天津大学', 'status': 'explicit', 'source': 'turn:' + payload['turn_id']
            }
        return result

    fixture.model = scoped_model
    _, app, runtime = setup(tmp_path, fixture)
    calls = []
    question = '天津大学 面试经验'
    url = 'https://cs.tju.edu.cn/info/123.htm'

    async def official(owner, query, original_query):
        calls.append((owner, query, original_query))
        if not original_query:
            return []
        return [dict(platform='official', title='天津大学面试安排', url=url,
                     read_status='readable', read_text='学院本次面试包含个人陈述和综合问答。')]

    runtime.fallback_search = official
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        turn = body(question=question)
        response = await client.post('/w/workflow/turns', json=turn)
        view = response.json()
        assert view['state'] == 'completed', view
        assert calls == [('alice', '天津大学', False), ('alice', question, True)]
        assert view['cards'][0]['url'] == view['answer_blocks'][0]['citations'][0]['url'] == url
        stored = await client.get(f"/w/workflow/tasks/{turn['task_id']}/turns/{turn['turn_id']}")
        assert stored.json()['answer_blocks'] == view['answer_blocks']
