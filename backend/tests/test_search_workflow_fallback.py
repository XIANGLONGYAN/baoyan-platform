from uuid import uuid4

import pytest

from baoyan.modules.information_search.workflow_fallback import supplement
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow


@pytest.mark.asyncio
@pytest.mark.parametrize('reject', ['refined', 'original', 'both', 'timeout', 'network'])
async def test_discarded_pages_stay_readable_but_cannot_enter_synthesis(tmp_path, reject):
    from test_search_workflow import Fixture
    fixture = Fixture()
    runtime = Workflow(tmp_path / 'fallback.sqlite', None)
    request = TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0,
                          question='示例大学申请材料')
    row, _ = runtime.store.start('viewer', request)
    goal = {'goal_id': 'g1', 'school': {'value': '示例大学', 'status': 'explicit'}}
    composed, assessed = [], []

    async def search(owner, query, original_query):
        name = 'original' if original_query else 'refined'
        return [dict(platform='official', url='https://example.edu.cn/'+name,
                     title=name, read_status='readable', read_text=name+' 申请材料原文。')]

    async def runner(stage, data, choice, schema):
        if stage == 'assess':
            title = data['documents_with_paragraph_ids'][0]['title']
            assessed.append(title)
            if reject == 'timeout':
                raise TimeoutError
            if reject == 'network':
                from httpx2 import ConnectError
                raise ConnectError('offline fixture')
            result = await fixture.model(stage, data, choice, schema)
            if reject in (title, 'both'):
                result['items'][0]['hard_match']['school'] = 'conflict'
            return result
        composed.extend(m['title'] for m in data['approved_materials'])
        return await fixture.model(stage, data, choice, schema)

    runtime.fallback_search, runtime.runner = search, runner
    data = {'selected_platforms': ['official']}
    assert await supplement(runtime, 'viewer', row, request, {'goals': [goal]}, data, lambda _: None)
    assert [card['title'] for card in data['cards']] == ['refined', 'original']
    expected = [] if reject in ('both','timeout','network') else ['refined' if reject=='original' else 'original']
    assert composed == expected
    assert {m['title'] for m in data.get('synthesis_materials', {}).values()} == set(expected)
    assert bool(data['answer_blocks']) == bool(expected)
    if expected:
        assert data['answer_blocks'][0]['citations'][0]['url'] == 'https://example.edu.cn/'+expected[0]
    assert set(assessed) == {'refined', 'original'}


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
        if stage == 'assess':
            from test_search_workflow import Fixture
            fixture = Fixture()
            fixture.cache_sufficient = True
            result = await fixture.model(stage, data, choice, schema)
            result['items'][0]['contributions'][0]['text'] = '导师从事机器学习研究。'
            return result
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
    explicit = turn('先打开 https://mse.csu.edu.cn/no-a 和 https://mse.csu.edu.cn/no-b ，核对原文的研究方向。')
    assert not await supplement(runtime,'alice',row,explicit,{'goals':[goal]},{'selected_platforms':['official']},stages.append)
    assert len(calls) == 2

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
    assert data['answer_blocks'][0]['text'] == '从事化学工程研究。'
    assert data['answer_blocks'][0]['citations'][0]['evidence_id'] == 'read1'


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
    async def runner(stage,data,choice,schema):
        if stage == 'assess':
            from test_search_workflow import Fixture
            return await Fixture().model(stage,data,choice,schema)
        m=data['approved_materials'][0]
        return dict(answer_blocks=[dict(goal_id='g1',text='需提交个人陈述。',citations=[dict(doc_id=m['doc_id'],evidence_id=m['evidence'][0]['evidence_id'])])])
    runtime.fallback_search=search;runtime.runner=runner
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
@pytest.mark.parametrize('with_social', [False, True])
async def test_empty_initial_search_retries_official_source_through_turn_route(tmp_path, monkeypatch, with_social):
    import httpx
    from test_search_workflow import Fixture, body, setup

    fixture = Fixture()
    fixture.empty = True
    ordinary_model = fixture.model
    social_url = 'https://www.xiaohongshu.com/explore/example'
    if with_social:
        from baoyan.modules.information_search import diandian_turn
        async def social(*args, **kwargs):
            return dict(status='ready',answer='有同学提及科研项目。',references=[
                {'url':social_url, 'title':'面试经历','read_status':'source_link'}])
        monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
        monkeypatch.setattr(diandian_turn, 'query_for_workflow', social)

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
        assert calls == [('alice', '天津大学 面试', False), ('alice', question, True)]
        assert view['cards'][0]['url'] == view['answer_blocks'][0]['citations'][0]['url'] == url
        if with_social:
            assert {c['url'] for block in view['answer_blocks'] for c in block['citations']} == {social_url,url}
        stored = await client.get(f"/w/workflow/tasks/{turn['task_id']}/turns/{turn['turn_id']}")
        assert stored.json()['answer_blocks'] == view['answer_blocks']


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['keep','timeout','conflict'])
async def test_second_chance_does_not_convert_exam_scores_to_recommendation_rules(tmp_path,decision):
    from test_search_workflow import Fixture
    fixture=Fixture()
    runtime=Workflow(tmp_path/'admission.sqlite',None)
    request=TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0, question='示例大学推免复试如何考核？')
    row,_=runtime.store.start('sample',request)
    goal=dict(goal_id='g1',school=dict(value='示例大学',status='explicit'),
              stage=dict(value='推免',status='explicit'),content=dict(value='推免复试考核方式',status='explicit'))
    async def search(owner,query,original_query):
        return [dict(platform='official',url='https://example.edu.cn/'+str(original_query),
                     title='示例大学统考复试规定'+str(original_query), read_status='readable',
                     read_text='统考复试英语占20%，笔试与面试成绩分别占40%。不涉及推免复试。')]
    async def runner(stage,data,choice,schema):
        if decision=='timeout' and stage=='assess':
            raise TimeoutError
        result=await fixture.model(stage,data,choice,schema)
        if stage=='assess':
            item=result['items'][0]
            if decision=='conflict':
                item['hard_match']['stage']='conflict'
            item['satisfies_goal']=True
            item['contributions'][0]['text']='推免复试成绩构成为英语20%、笔试40%、面试40%。'
        return result
    runtime.fallback_search=search
    runtime.runner=runner
    data={'selected_platforms':['official']}
    await supplement(runtime,'sample',row,request,{'goals':[goal]},data,lambda _:None)
    assert len(data['cards'])==2
    assert all('20%' in c['read_text'] and not c['summary'] for c in data['cards'])
    assert not data['answer_blocks'] and not data.get('synthesis_materials')
    assert data['platform_status']['official']=='partial'


def test_notice_snippet_prioritizes_admission_stage_instead_of_mentor_bio():
    from baoyan.modules.information_search.workflow_fallback import quoted_passages
    parts = [
        {'paragraph_id':'p1','text':'各博士研究生招生专业均可接收直接攻读博士学位研究生。'},
        {'paragraph_id':'p2','text':'报名号（后五位） 姓名 复试成绩 录取代码 录取专业 录取研究方向'},
        {'paragraph_id':'p3','text':'我院推免复试第一批双向选择各专业分数要求详见附表。'},
    ]
    goal={'content':{'value':'推免复试常见环节和考核方式','status':'explicit'}}
    assert quoted_passages(parts,goal)=={'p3':parts[2]['text']}
    assert not quoted_passages(parts[:2],goal)


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['统考', '博士', '其他学院', '无正文', '正确'])
async def test_interview_column_requires_exact_readable_notice(monkeypatch, kind):
    from baoyan.modules.information_search import workflow_fallback as fallback
    from baoyan.modules.information_search.workflow_model import Budget

    goal = {'school': {'value': '北京大学'}, 'department': {'value': '计算机学院'}}
    title = '北京大学计算机学院2026年推荐免试研究生复试安排'
    if kind in ('统考', '博士'):
        title = title.replace('推荐免试', kind)
    if kind == '其他学院':
        title = title.replace('计算机学院', '数学学院')
    source = dict(platform='official', read_status='readable', title=title,
                  url='https://cs.pku.edu.cn/info/1051/example.htm',
                  read_text='' if kind == '无正文' else '复试方式为现场复试')
    monkeypatch.setattr(fallback, '_notice_plan', lambda *args: 'requested')
    result = await fallback._current_plan([source], goal, '2026年推免复试', Budget())
    assert result == (None if kind == '正确' else 'requested')


def test_interview_column_selects_matching_notice(monkeypatch):
    from baoyan.modules.information_search.workflow_fallback import _notice_plan, _INTERVIEW_COLUMNS
    from baoyan.modules.official_notices import reader

    column = _INTERVIEW_COLUMNS['北京大学', '计算机学院']
    title = '北京大学计算机学院2026年推荐免试研究生复试安排'
    listing = (f'<a href="/old">{title.replace("2026", "2025")}</a>'
               f'<a href="/other">{title.replace("推荐免试", "统考")}</a>'
               f'<a href="https://www.pku.edu.cn/other">{title}</a>'
               f'<a href="/correct">2025.09.12{title}</a>')
    monkeypatch.setattr(reader, 'download', lambda url, *a, **kw: (url, 'text/html', listing))
    monkeypatch.setattr(reader, 'direct_read', lambda url, *a, **kw: dict(
        url=url, title=title, text=title + '现场复试', text_truncated=False))
    assert _notice_plan(column, '北京大学', '计算机学院', '2026')['url'] == 'https://cs.pku.edu.cn/correct'
    assert _notice_plan(column, '北京大学', '计算机学院', '2027') is None


@pytest.mark.parametrize('suffix', ['', '，只看直博', '，只看专项', '，对比2025年', '，化学学院'])
def test_school_policy_query_retains_original_retry(suffix):
    from baoyan.modules.information_search.workflow_fallback import _web_queries
    goal = {'school': {'value': '南京大学', 'status': 'explicit'}}
    question = '南京大学2026年接收推荐免试研究生有哪些申请条件' + suffix
    first, second = _web_queries(goal, question, question)
    assert (first == '南京大学 2026 接收推免生 办法 研究生招生网') == (not suffix)
    assert second == question


@pytest.mark.parametrize('question,year', [
    ('只查官网，合成大学接收推免生要什么条件？', ''),
    ('合成大学2027年接收推免生需要满足什么条件？只查官网。', ' 2027'),
    ('只看官网，合成大学 2026 接收推荐免试研究生需具备哪些条件？', ' 2026'),
    ('合成大学接收推免需要符合哪些条件', ''),
])
def test_conversational_eligibility_keeps_user_question_and_intake(question, year):
    from baoyan.modules.information_search.workflow_fallback import _web_queries, school_policy_query
    goal = dict(school=dict(value='合成大学'), stage=dict(value='推免'))
    prefix = '合成大学' + year
    assert _web_queries(goal, question, question) == (prefix + ' 接收推免生 办法 研究生招生网', question)
    assert school_policy_query(dict(goal, stage=dict(value='推免（接收推免生）')), question).startswith(prefix)
    assert _web_queries(goal, '报名材料呢？', question)[0] == prefix + ' 接收推免生 报名材料'
    for field, value in [('department', '计算机学院'), ('direction', '化学'), ('focus', '外语'),
                         ('exclusions', '直博'), ('stage', '统考')]:
        assert not school_policy_query(dict(goal, **{field: dict(value=value)}), question)
    for extra in ['只要专项', '，不看博士', '与某大学对比', '化学专业', '，只看外语要求']:
        assert not school_policy_query(goal, question + extra)
    if year:
        assert not school_policy_query(dict(goal, time_range=dict(value='2028年')), question)


@pytest.mark.parametrize('question,year', [
    ('只查官网，合成大学2027年接收推免生的报名要交什么材料？', ' 2027'),
    ('合成大学 2026 推荐免试研究生需要提交哪些申请材料？只看官网。', ' 2026'),
    ('只看官网，合成大学推免报名要交哪些材料？', ''),
    ('合成大学接收推免申请材料呢？', ''),
])
def test_spoken_campus_material_question_preserves_year_and_raw_retry(question, year):
    from baoyan.modules.information_search.workflow_fallback import _web_queries, school_policy_query
    goal = dict(school=dict(value='合成大学'), stage=dict(value='保研'))
    expected = f'合成大学{year} 接收推免生 报名材料'
    assert _web_queries(goal, question, question) == (expected, question)
    for key, value in [('department', '物理学院'), ('direction', '软件'), ('focus', '英语'),
                       ('exclusions', '直博'), ('stage', '统考'), ('time_range', '近三年')]:
        assert not school_policy_query(dict(goal, **{key: dict(value=value)}), question)
    if year:
        assert not school_policy_query(dict(goal, time_range=dict(value='2028年')), question)
    else:
        assert school_policy_query(dict(goal, time_range=dict(value='2028年')), question) == (
            '合成大学 2028 接收推免生 报名材料')


@pytest.mark.parametrize('school', ['华中科技大学', '南开大学', '合成大学'])
def test_policy_material_retry_preserves_current_question(school):
    from baoyan.modules.information_search.workflow_fallback import _web_queries
    goal = dict(school=dict(value=school), time_range=dict(value='2026年'), focus=dict(value=f'仅查看{school}官网'))
    initial = school + '2026年接收推荐免试研究生有哪些申请条件？'
    follow = '只看官网，报名要交哪些材料？直接搜索。'
    first, second = _web_queries(goal, follow, initial)
    assert first == f'{school} 2026 接收推免生 报名材料'
    assert _web_queries(dict(goal, focus=dict(value='报名材料')), follow, initial) == (first, second)
    assert second == f'{school} 2026 推免 {follow}'
    for change in [dict(time_range=dict(value='2027')), dict(department=dict(value='机械学院')),
                   dict(focus=dict(value='英语成绩')), dict(exclusions=dict(value='直博'))]:
        assert _web_queries(dict(goal, **change), follow, initial) != (first, second)


@pytest.mark.parametrize('follow', ['报名截止时间呢？只看官网，直接搜索。', '报名什么时候截止？', '只看官网，申请截止日期是哪天？'])
def test_deadline_followup_does_not_repeat_eligibility(follow):
    from baoyan.modules.information_search.workflow_fallback import _web_queries
    goal = dict(school=dict(value='合成大学'), time_range=dict(value='2026年'))
    initial = '合成大学2026年推免申请条件有哪些？'
    primary, retry = _web_queries(goal, follow, initial)
    assert primary == '合成大学 2026 接收推免生 报名截止时间'
    assert _web_queries(dict(goal, focus=dict(value='报名截止时间')), follow, initial) == (primary, retry)
    assert retry == f'合成大学 2026 推免 {follow}'
    for other in ('只看直博，' + follow, '换成2027年，' + follow, '夏令营' + follow):
        assert _web_queries(goal, other, initial)[0] != primary


@pytest.mark.parametrize('follow,topic', [('报名材料呢？', '报名材料'), ('报名什么时候截止？', '报名截止时间')])
def test_undated_admission_followup_preserves_topic_without_guessing_intake(follow, topic):
    from baoyan.modules.information_search.workflow_fallback import _web_queries
    goal = dict(school=dict(value='合成大学'), stage=dict(value='推免'))
    initial = '只查官网，合成大学推免申请条件，直接搜索。'
    assert _web_queries(goal, initial, initial) == ('合成大学 接收推免生 办法 研究生招生网', initial)
    pair = f'合成大学 接收推免生 {topic}', f'合成大学 推免 {follow}'
    assert _web_queries(goal, follow, initial) == pair
    for specific in ['今年推免', '预推免', '材料学院推免', '专项推免', '近三年推免']:
        assert _web_queries(goal, follow, initial.replace('推免', specific)) != pair


def test_exam_recovery_uses_year_without_unrestricted_direction():
    from baoyan.modules.information_search.workflow_fallback import refined

    goal = {key: {'value': value, 'status': 'explicit'} for key, value in (
        ('school', '北京大学'), ('department', '计算机学院'), ('time_range', '2026年'),
        ('direction', '不限'), ('content', '推免复试考核内容和面试经验'))}
    query = refined(goal, '北京大学计算机学院2026年推免复试考核内容有哪些？方向不限')
    assert '2026年' in query and '不限' not in query
    goal['time_range'] = {'status': 'missing', 'value': None}
    assert '2026年' in refined(goal, '北京大学计算机学院2026年推免复试考核内容有哪些？方向不限')
    goal['time_range'] = {'status': 'unrestricted', 'value': None}
    assert '2026年' not in refined(goal, '2026年推免复试，年份不限')
    goal['direction']['value'] = '计算机视觉'
    for request in ('2026届推免复试', '比较2025年和2026年推免复试'):
        query = refined(goal, request)
        assert '计算机视觉' in query and '2026年' not in query


def test_refined_policy_recovery_retains_year_and_admission_context():
    from baoyan.modules.information_search.workflow_fallback import refined

    goal = {
        'school': {'value': '清华大学', 'status': 'explicit'},
        'content': {'value': '待录取确认要求', 'status': 'explicit'},
        'time_range': {'value': '2027届', 'status': 'explicit'},
    }
    query = refined(goal)
    assert query.split() == ['清华大学', '待录取', '确认', '2027届']
    assert refined({'school': goal['school']}, '清华大学2027届推免系统何时确认？') == '清华大学 2027届 推免 确认'


@pytest.mark.asyncio
async def test_fallback_preserves_named_mentor_and_omits_unrelated_professor(tmp_path):
    runtime = Workflow(tmp_path / 'rounds.sqlite', None)
    request = TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0,
                          question='浙江大学于浩然老师及其研究团队的研究方向是什么？')
    row, _ = runtime.store.start('viewer', request)
    goal = {
        'goal_id': 'g1',
        'school': {'status': 'explicit', 'value': '浙江大学'},
        'content': {'status': 'explicit', 'value': ['于浩然老师及其研究团队的研究方向']},
    }
    relevant_url = 'https://example.edu.cn/faculty/2'

    async def search(owner, query, original_query):
        assert '于浩然' in query
        return [
            dict(platform='official', url='https://example.edu.cn/faculty/1', title='其他教授的个人主页',
                 read_status='readable', read_text='该教授的研究方向为高分子材料。'),
            dict(platform='official', url=relevant_url, title='课题组介绍', read_status='readable',
                 read_text='其他教授从事光电子研究。\n于浩然老师团队研究多相传递过程。'),
        ]

    async def assess(*args):
        return []

    async def compose(stage, data, choice, schema):
        pytest.fail('unassessed originals cannot be sent as approved materials')

    runtime.fallback_search = search
    runtime._assess_documents = assess
    runtime.runner = compose
    data = {'selected_platforms': ['official']}
    assert await supplement(runtime, 'viewer', row, request, {'goals': [goal]}, data, lambda _: None)
    assert [card['url'] for card in data['cards']] == [relevant_url]
    assert '于浩然' in data['cards'][0]['summary']
    assert data['answer_blocks'] == []  # No validated claim was returned by the assessor.


@pytest.mark.parametrize('question', ['这位老师怎么样？', '还有哪些老师？', '年轻老师如何？',
                                      '陆盈盈老师和张三老师比较', '陆盈盈老师怎么样？补充一些相关导师'])
def test_generic_or_multi_mentor_question_not_locked_to_one_person(question):
    from baoyan.modules.information_search.workflow_fallback import named_mentor
    assert not named_mentor({'content': {'value': '导师推荐'}}, question)


@pytest.mark.asyncio
async def test_named_followup_replaces_stale_original_in_web_fallback(tmp_path):
    runtime = Workflow(tmp_path/'rounds.sqlite', None)
    task = uuid4()
    first, _ = runtime.store.start('alice', TurnRequest(task_id=task,turn_id=uuid4(),expected_scope_version=0,
                                                         question='浙江大学甲老师的研究方向'))
    runtime.store.cancel('alice',task,first['id'])
    request = TurnRequest(task_id=task,turn_id=uuid4(),expected_scope_version=0,question='陆盈盈老师怎么样？')
    row, _ = runtime.store.start('alice', request)
    goal = {'goal_id': 'g1', 'school': {'value': '浙江大学'}, 'content': {'value': '导师推荐'}}
    queries = []
    async def lookup(owner, query, original_query):
        queries.append(query)
        return [dict(platform='official',title='其他教授的个人主页',url='https://example.edu.cn/1',
                     read_text='甲老师研究机器学习。',read_status='readable')] if not original_query else [
            dict(platform='official',title='陆盈盈个人主页',url='https://example.edu.cn/2',
                 read_text='陆盈盈教授研究电化学。',read_status='readable')]
    async def compose(*args):
        return dict(answer_blocks=[])
    runtime.fallback_search = lookup
    runtime.runner = compose
    data = {'selected_platforms':['official']}
    assert await supplement(runtime,'alice',row,request,{'goals':[goal]},data,lambda _: None)
    assert len(queries) == 2
    assert all('浙江大学' in query and '陆盈盈' in query and '甲老师' not in query for query in queries)
    assert [card['title'] for card in data['cards']] == ['陆盈盈个人主页']
