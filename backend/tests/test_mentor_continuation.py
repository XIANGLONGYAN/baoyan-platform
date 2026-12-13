"""Offline tests for short Chinese research filters and their continuation."""
import httpx
import pytest

from baoyan.modules.information_search import workflow_model as model
from baoyan.modules.information_search.official import FACULTY_SCOPE, joint_direction
from baoyan.modules.information_search.workflow_models import AnswerBlock, Assessments
from test_search_workflow import Fixture, SearchBlock, SearchResponse, Source, body, setup


@pytest.mark.parametrize('question', [
    '有没有 AI 加电化学相关的？给出导师姓名和个人主页。',
    '有没有AI加电化学相关的', '有没有 AI 加 电化学的老师？', 'AI＋电化学方向',
])
def test_chinese_cross_field(question):
    assert joint_direction(question) == ('AI', '电化学')


@pytest.mark.parametrize('question', [
    'AI加速分子模拟', 'AI加持的电化学', 'AI加速材料发现相关导师', 'AI加油站',
    '机器学习加强学习效果', 'AI加工方法的老师', 'AI加入课题组', 'GPA加多少分',
])
def test_plain_chinese_verb_is_not_a_cross_field(question):
    assert not joint_direction(question)


@pytest.mark.asyncio
@pytest.mark.parametrize('connector', ['加', '+'])
async def test_more_keeps_latest_filter_and_never_recycles_older_rejected_docs(tmp_path, connector):
    fixture = Fixture()
    fixture.cache_sufficient = True
    calls = []

    async def retrieve(payload, owner, **kwargs):
        calls.append((payload.query, FACULTY_SCOPE.get()))
        query = '电化学' if '电化学' in payload.query else '光伏'
        docs = [Source(platform='official', title=query+str(len(calls)), url=f'https://example.edu.cn/{len(calls)}',
                       read_status='readable', read_text='人工智能用于'+query+'研究。')]
        if len(calls) == 1:
            docs.append(Source(platform='official', title='旧光伏资料', url='https://example.edu.cn/rejected',
                               read_status='readable', read_text='人工智能用于光伏研究。'))
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=docs, points=[], blocked_sources=[])])

    async def runner(stage, data, choice, schema):
        output = await fixture.model(stage, data, choice, schema)
        if stage == 'interpret' and data['mode'] == 'new':
            for key, value in [('platforms',['official']),('school','示例大学'),('department','材料学院'),
                               ('content','导师推荐'),('direction','AI for Science')]:
                output['scope_patch']['goals.g1.'+key] = dict(
                    value=value, status='explicit', source='turn:' + data['turn_id'])
        if stage == 'queries':
            # A broad or repeated query must not remove the explicit latest instruction.
            output['queries'][0]['query'] = '示例大学 材料学院 AI 导师'
        if stage == 'assess' and data['question'].startswith('示例大学'):
            for item, doc in zip(output['items'], data['documents_with_paragraph_ids']):
                if doc['title'] == '旧光伏资料':
                    item.update(decision='discard', contributions=[], satisfies_goal=False)
        return output

    fixture.execute = retrieve
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        first = body(question='示例大学材料学院 AI for Science相关导师推荐')
        initial = (await client.post('/w/workflow/turns', json=first)).json()
        assert [c['title'] for c in initial['cards']] == ['光伏1']
        second = body(first['task_id'], initial['scope_version'], '有没有 AI '+connector+'电化学相关的？')
        narrowed = (await client.post('/w/workflow/turns', json=second)).json()
        assert [c['title'] for c in narrowed['cards']] == ['电化学2']
        third = body(first['task_id'], narrowed['scope_version'], '再找一些')
        more = (await client.post('/w/workflow/turns', json=third)).json()
    assert [c['title'] for c in more['cards']] == ['电化学3']
    assert calls[2][1][:3] == ('示例大学', '材料学院', 'AI + 电化学')
    assert calls[2][0] != calls[1][0] and '电化学' in calls[2][0]
    assert not any('旧光伏资料' in str(d) for stage, d in fixture.calls
                   if stage == 'assess' and d['question'] == '再找一些')


QUESTION = '这些老师中有做机器学习辅助材料设计的吗？'


@pytest.mark.parametrize('method', ['人工智能', 'AI', '机器学习', 'machine learning', '深度学习', '神经网络'])
@pytest.mark.asyncio
async def test_ml_requires_cited_method_not_just_generic_ai(method):
    question = QUESTION
    quote = f'林老师将{method}用于电池材料设计。'
    doc = dict(doc_id='d', platform='official', title='林老师',
               paragraphs=[dict(paragraph_id='p', text=quote)])
    data = dict(question=question, goal={'goal_id':'g1'}, documents_with_paragraph_ids=[doc])
    fixture = Fixture()
    result = Assessments.model_validate(await fixture.model('assess', data, '', None))
    assessment = result.items[0]
    claim = f'林老师将{method}用于电池材料设计，属于机器学习辅助材料设计的范围。'
    assessment.contributions[0].text = claim
    assessment.satisfies_goal = True
    model._filter_assessment_claims(result, data)
    block = AnswerBlock(goal_id='g1', text=claim, citations=[dict(doc_id='d', evidence_id='d-e1')])
    approved = dict(doc_id='d', goal_id='g1', platform='official', evidence=[dict(evidence_id='d-e1',quote=quote)])
    answer = model._admission_answer(block, dict(question=question, goals=[data['goal']], approved_materials=[approved]))
    if method in ('人工智能', 'AI'):
        assert not assessment.satisfies_goal
        assert '属于机器学习' not in assessment.contributions[0].text + answer
        assert method in answer and '未' in answer and '机器学习' in answer
    else:
        assert assessment.satisfies_goal
        assert assessment.contributions[0].text == answer == claim
