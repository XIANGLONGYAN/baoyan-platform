"""No-network replay of narrowed mentor questions after all primary sources fail."""
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search.workflow_fallback import supplement
from baoyan.modules.information_search.workflow_models import Contribution, Evidence


def goal(school, direction, *, identifier='g1', department='', content='', focus=''):
    values = dict(school=school, department=department, direction=direction, content=content, focus=focus)
    return dict(goal_id=identifier, **{k: {'value': v, 'status': 'explicit'} for k, v in values.items()})


@pytest.mark.parametrize('direction,focus', [
    ('接收推荐免试研究生申请条件', ''), ('', '报名需提交的申请材料'), ('推免生的申请资格', '申请材料'),
])
def test_planner_slot_variants_retain_admission_year(direction, focus):
    from baoyan.modules.information_search.workflow_fallback import _web_queries
    initial = '只查官网，合成大学2026年接收推荐免试研究生有哪些申请条件？直接搜索。'
    follow = '只看官网，报名要交哪些材料？直接搜索。'
    target = goal('合成大学', direction, focus=focus)
    first, second = _web_queries(target, follow, initial)
    assert first == '合成大学 2026 接收推免生 报名材料' and '2026' in second
    for specific in ['计算机', '材料化学', '专项申请材料', '推免生申请条件，限本专业']:
        assert _web_queries(goal('合成大学', specific), follow, initial)[0] != first
        assert _web_queries(goal('合成大学', '', focus=specific), follow, initial)[0] != first


async def replay(initial, question, goals, *, pages=(), assess=None, first_pages=()):
    queries = []

    async def search(owner, query, original_query):
        queries.append((query, original_query))
        return first_pages if len(queries)==1 else pages

    async def empty_composition(*args):
        return {'answer_blocks': []}

    runtime = SimpleNamespace(
        store=SimpleNamespace(initial_question=lambda *_: initial),
        fallback_search=search, _assess_documents=assess, runner=empty_composition,
    )
    data = {'selected_platforms': ['official']}
    assert await supplement(runtime, 'fixture', {'task': 'fixture'}, SimpleNamespace(question=question),
                            {'goals': goals}, data, lambda stage: None)
    return queries, data


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['match','wrong-school','wrong-year','wrong-stage','unread','specific-only'])
async def test_school_plan_is_a_link_not_department_evidence(case):
    question = '合成大学 材料学院 2027年推免复试考什么？'
    if case=='specific-only':
        question += '只看学院公告'
    original = dict(title='材料学院2027年推免复试成绩及双选通知',
                    read_status='readable',platform='official',url='https://ms.synthetic.edu.cn/score',
                    read_text='材料学院推免复试成绩已公布，考生可查看成绩并参加双选。')
    central = dict(original, title='关于公布各院（系）2027年研究生招生预推免接收工作复试方案的通知',
                   url='https://yz.synthetic.edu.cn/plan',read_text='请查看各院系复试方案。')
    if case=='wrong-school':
        central['url']='https://yz.elsewhere.edu.cn/plan'
    if case=='wrong-year':
        central['title']=central['title'].replace('2027','2025')
    if case=='wrong-stage':
        central['title']=central['title'].replace('预推免','统考')
    if case=='unread':
        central['read_status']='excerpt_only'
    async def assess(*args,**kwargs):
        return []
    queries, data = await replay(question,question,[goal('合成大学','',department='材料学院',content='推免复试考核环节')],
                                 first_pages=[original],pages=[central],assess=assess)
    assert len(queries)==2
    assert ('各院系' in queries[1][0]) == (case!='specific-only')
    assert [link['url'] for link in data.get('school_plan_links',[])] == ([central['url']] if case=='match' else [])
    assert not data['answer_blocks']
    if case!='specific-only':
        assert [c['url'] for c in data['cards']] == [original['url']]


@pytest.mark.asyncio
async def test_directory_search_keeps_only_relevant_department_plan_for_assessment():
    question = '合成大学 材料学院 2027年推免复试考什么？'
    score = dict(platform='official', read_status='readable', title='材料学院2027年推免复试成绩',
                 url='https://ms.synthetic.edu.cn/score', read_text='推免复试成绩已公布。')
    overview = dict(score, title='各院系2027年预推免复试方案', url='https://yz.synthetic.edu.cn/index')
    plan = dict(score, title='合成大学材料学院2027年推免复试实施细则',
                url='https://ms.synthetic.edu.cn/plan', read_text='推免复试考核包括英语口语。')
    invalid = [
        dict(plan, title=plan['title'].replace('材料学院', '新材料学院')),
        dict(plan, title=plan['title'].replace('2027', '2026')),
        dict(plan, title=plan['title'].replace('推免', '统考和推免')),
        dict(plan, read_status='excerpt_only'),
        dict(plan, retrieval_method='official_index'),
    ]
    pages = [overview, dict(plan, url='https://ms.elsewhere.edu.cn/plan'),
             *[dict(p, url=plan['url'] + str(i)) for i,p in enumerate(invalid)], plan]
    assessed = []

    async def assess(request, goal, docs, budget):
        assessed.extend(doc['url'] for doc in docs)
        if docs[0]['url'] == score['url']:
            return []
        evidence = Evidence(evidence_id='e1', paragraph_id='p1', quote=plan['read_text'])
        claim = Contribution(text=plan['read_text'], evidence_ids=['e1'])
        return [(docs[0], SimpleNamespace(evidence=[evidence], contributions=[claim], satisfies_goal=True))]

    queries, data = await replay(question, question, [goal('合成大学', '', department='材料学院',
                                content='推免复试考核环节')], first_pages=[score], pages=pages, assess=assess)
    assert len(queries) == 2
    assert assessed == [score['url'], plan['url']]
    assert [link['url'] for link in data['school_plan_links']] == [overview['url']]
    assert data['answer_blocks'][0]['citations'][0]['url'] == plan['url']


@pytest.mark.asyncio
@pytest.mark.parametrize(('direction', 'content'), [
    ('AI for Science + AI+电化学', ''),
    ('AI for Science（AI+电化学方向）', '查找上海交通大学 AI+电化学相关导师'),
    ('AI for Science', ''),
])
async def test_both_fallback_attempts_keep_the_current_intersection(direction, content):
    question = '有没有AI+电化学相关的？'
    queries, _ = await replay('上海交通大学 AI for Science相关导师', question,
                              [goal('上海交通大学', direction, content=content)])
    assert queries == [('上海交通大学 AI+电化学 导师', False), ('上海交通大学 导师 ' + question, True)]


@pytest.mark.asyncio
@pytest.mark.parametrize(('direction', 'focus'), [
    ('机器学习辅助材料设计', ''), ('AI for Science', '机器学习辅助材料设计'),
])
async def test_non_symbolic_followup_keeps_the_confirmed_department_and_focus(direction, focus):
    question = '这些老师中有做机器学习辅助材料设计的吗？'
    queries, _ = await replay('中山大学 材料学院AI for Science相关导师推荐', question,
                              [goal('中山大学', direction, department='材料学院', focus=focus)])
    assert [original for _, original in queries] == [False, True]
    assert all(all(term in query for term in ('中山大学', '材料学院', '导师', '机器学习辅助材料设计'))
               for query, _ in queries)
    assert question in queries[1][0]


@pytest.mark.asyncio
async def test_multi_goal_refinements_do_not_copy_a_different_schools_direction():
    initial = '甲大学和乙大学的导师'
    goals = [goal('甲大学', 'AI+电化学'), goal('乙大学', 'AI+力学', identifier='g2')]
    queries, _ = await replay(initial, '甲大学看AI+电化学，乙大学看AI+力学', goals)
    assert queries[:2] == [('甲大学 AI+电化学 导师', False), ('乙大学 AI+力学 导师', False)]
    assert queries[2:] == [('甲大学 导师 AI+电化学', True), ('乙大学 导师 AI+力学', True)]


@pytest.mark.asyncio
async def test_initial_multi_goal_search_still_uses_shared_original_question_once():
    question = '比较甲大学 AI+电化学导师和乙大学 AI+力学导师'
    goals = [goal('甲大学', 'AI+电化学'), goal('乙大学', 'AI+力学', identifier='g2')]
    queries, _ = await replay(question, question, goals)
    assert queries[2:] == [(question, True)]


def page(name, body):
    return dict(title=name + '教授个人主页', url='https://synthetic.edu.cn/' + name,
                platform='official', read_status='readable', read_text=body)


@pytest.mark.asyncio
@pytest.mark.parametrize('timeout', [True, False])
async def test_unsupportable_broad_profile_is_hidden_without_removing_directly_relevant_evidence(timeout):
    unrelated = page('张甲', '这位教授用 AI for Science 研究天体物理与星系演化。')
    related = page('李乙', '这位教授长期使用机器学习研究电化学反应界面的原子结构。')

    async def assess(*args):
        if timeout:
            raise TimeoutError
        return []

    _, data = await replay('上海交通大学 AI for Science相关导师', '有没有AI+电化学相关的？',
                           [goal('上海交通大学', 'AI for Science')], pages=[unrelated, related], assess=assess)
    assert [card['url'] for card in data['cards']] == [related['url']]
    assert [doc['url'] for doc in data['documents']] == [related['url']]
    assert not data['answer_blocks'] and not data.get('synthesis_materials')


@pytest.mark.asyncio
async def test_followup_named_teacher_keeps_the_requested_profile_without_asserting_a_match():
    profile = page('陆甲乙', '陆甲乙教授的研究内容涉及可充电金属电池和电极界面材料。')

    async def assess(*args):
        return []

    queries, data = await replay('示例大学 AI+电化学导师', '陆甲乙老师怎么样？',
                                 [goal('示例大学', 'AI+电化学', content='导师推荐')],
                                 pages=[profile], assess=assess)
    assert all('陆甲乙' in query for query, _ in queries)
    assert [card['url'] for card in data['cards']] == [profile['url']]
    assert not data['answer_blocks']


@pytest.mark.asyncio
async def test_assessed_specialist_vocabulary_can_support_the_intersection():
    related = page('赵丙', '赵丙教授用神经网络预测锂离子电池充放电曲线，提出新的电极反应模型。')

    async def assess(request, goal, docs, budget):
        evidence = Evidence(evidence_id='e1', paragraph_id='p1', quote=related['read_text'])
        contribution = Contribution(text='研究神经网络对电池充放电曲线的预测。', evidence_ids=['e1'])
        return [(docs[0], SimpleNamespace(evidence=[evidence], contributions=[contribution], satisfies_goal=True))]

    _, data = await replay('上海交通大学 AI for Science相关导师', '有没有AI+电化学相关的？',
                           [goal('上海交通大学', 'AI for Science')], pages=[related], assess=assess)
    assert [card['url'] for card in data['cards']] == [related['url']]
    assert data['answer_blocks'][0]['citations'][0]['url'] == related['url']
