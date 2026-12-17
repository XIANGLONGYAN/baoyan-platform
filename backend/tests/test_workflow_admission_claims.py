"""Ordinary search, follow-up, and official fallback must agree on admissions evidence."""
from uuid import uuid4

import httpx
import pytest

from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.information_search.workflow_fallback import quoted_passages, refined, supplement
from baoyan.modules.information_search.workflow_model import filter_admission_text
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow
from test_search_workflow import Fixture, body, setup


def goal(track):
    return dict(goal_id='g1', school=dict(value='示例大学', status='explicit'),
                stage=dict(value=track, status='explicit'),
                content=dict(value=track + '复试考核方式', status='explicit'))


@pytest.mark.asyncio
async def test_nomination_scores_do_not_enter_interview_assessment():
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_model import unrelated_nomination_notice
    title = '关于做好2025年推荐优秀应届本科毕业生免试攻读研究生工作的通知'
    text = '推免生遴选综合评价体系。科研成果赋分，必要时组织答辩。'
    question = '其中英语考核和科研项目追问一般有哪些形式？'
    track = goal('推免')
    doc = dict(platform='official', title=title, body=text)
    result = await Workflow._assess_documents(None, SimpleNamespace(question=question), track, [doc], None)
    assert result == []
    assert not unrelated_nomination_notice(title, text, '校内推免资格如何审核？', track)
    assert not unrelated_nomination_notice('接收推荐优秀本科毕业生免试复试方案', text, question, track)
    assert not unrelated_nomination_notice(title, text, '那统考面试呢？', track)


@pytest.mark.parametrize('claim', [
    '有考生提到，英语考核一般包括英文自我介绍。',
    '参加该环节的同学回忆，老师多围绕项目背景提问。',
    '面试中有朗读和翻译。',
    '老师会追问“为什么选择这种表征手段”。',
])
def test_selection_notice_is_not_an_interview_report(claim):
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_model import _admission_answer

    block = SimpleNamespace(text=claim, goal_id='g1',
                            citations=[SimpleNamespace(doc_id='d1', evidence_id='e1')])
    doc = dict(doc_id='d1', goal_id='g1', platform='official', title='本科生推荐免试遴选通知',
               evidence=[dict(evidence_id='e1', quote='科研成果仅限本科期间发表的论文。'),
                         dict(evidence_id='e2', quote=claim)])
    data = dict(question='英语考核和科研项目追问有哪些形式？', goals=[goal('推免')],
                approved_materials=[doc])
    assert not _admission_answer(block, data)
    doc['evidence'][0]['quote'] = claim
    assert _admission_answer(block, data) == claim


@pytest.mark.asyncio
@pytest.mark.parametrize('platform', ['official', 'wechat', 'zhihu'])
@pytest.mark.parametrize('mixed_claim', [False, True])
async def test_unrelated_scores_do_not_reach_cards_or_composition(tmp_path, platform, mixed_claim):
    fixture = Fixture()
    model = fixture.model
    fact = '周教授的研究方向是新能源材料。'
    score = '复试分数线为350分。'
    seen = []

    async def search(payload, owner, **kwargs):
        if payload.sources != [platform]:
            return SearchResponse(blocks=[])
        source = Source(platform=platform, title='示例大学统考复试安排',
                        url='https://example.edu.cn/basic', read_status='readable',
                        read_text=score + '\n' + fact, excerpt=score)
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], blocked_sources=[], points=[])])

    async def runner(stage, data, choice, schema):
        result = await model(stage, data, choice, schema)
        if stage == 'assess':
            doc = data['documents_with_paragraph_ids'][0]
            item = result['items'][0]
            item['evidence'].append(dict(evidence_id='e2', paragraph_id=doc['paragraphs'][1]['paragraph_id'], quote=''))
            if mixed_claim:
                item['contributions'] = [dict(text=score + fact, evidence_ids=['e2'])]
            else:
                item['contributions'][0]['text'] = score
                item['contributions'].append(dict(text=fact, evidence_ids=['e2']))
            item['satisfies_goal'] = True
        if stage == 'compose':
            seen.extend(data['approved_materials'])
            result['answer_blocks'][0]['text'] = fact + score
        return result

    fixture.model = runner
    fixture.execute = search
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        response = await client.post('/w/workflow/turns', json=body(question='示例大学推免复试和导师方向'))
        view = response.json()
        assert view['state'] == 'completed', view
        assert seen and all(m['contributions'] == [dict(text=fact, evidence_ids=['e2'])] for m in seen)
        assert all([e['quote'] for e in m['evidence']] == [fact] for m in seen)
        assert [card['summary'] for card in view['cards']] == [fact]
        assert score in view['cards'][0]['read_text']
        assert [b['text'] for b in view['answer_blocks']] == [fact]


@pytest.mark.parametrize('question,prior,expected', [
    ('那统考呢？', '推免', '统考'),
    ('刚才问的是统考，现在换成推免', '统考', '推免'),
    ('不要保研了，改查考研复试', '保研', '统考'),
    ('那博士申请呢？', '推免', '博士招生'),
    ('再具体说说', '推免', '推免'),
    ('比较推免和统考', '推免', '推免'),
])
def test_explicit_switch_wins_without_breaking_generic_or_multi_goal_questions(question, prior, expected):
    for title in ('统考', '推免', '博士招生'):
        line = '英语考核占20%。'
        evidence = [(title + '复试通知', line)]
        assert filter_admission_text(line, question, goal(prior), evidence) == (line if title == expected else '')


@pytest.mark.parametrize('text', [
    '复试总分为300分。', '复试线为350。', '英语60分，政治60分。', '要求不低于350分。',
    '初试成绩占60%，复试成绩占40%。',
])
def test_actual_score_needs_the_correct_notice(text):
    assert not filter_admission_text(text, '推免复试', {}, [('统考复试通知', text)])
    assert filter_admission_text(text, '推免复试', {}, [('推免复试通知', text)]) == text


def test_mentor_profile_remains_available_in_the_recommendation_track():
    current = goal('推免')
    current['content']['value'] = '新能源材料方向导师'
    line = '周教授的研究方向为新能源材料，曾赴海外访学。'
    assert quoted_passages([dict(paragraph_id='p1', text=line)], current) == {'p1': line}
    assert filter_admission_text(line, '还有别的导师吗？', current) == line
    assert '导师' in refined(current, '保研选导师')


@pytest.mark.parametrize('policy', [
    '签了即视为正式录取。', '签署双选表后直接录取。', '各方向分组考核、组内淘汰。', '实行末位淘汰制。',
])
def test_selection_rules_require_a_same_track_official_passage(policy):
    question = '推免面试有哪些环节？'
    assert not filter_admission_text(policy, question, {})
    assert not filter_admission_text(policy, question, {}, [('统考复试办法', policy)])
    assert filter_admission_text(policy, question, {}, [('推免复试办法', policy)]) == policy


@pytest.mark.parametrize('marks', ['""', '“”', '「」', '『』'])
@pytest.mark.parametrize('brackets', ['()', '（）'])
def test_quoted_stop_does_not_leak_half_a_discarded_policy(marks, brackets):
    policy = f'官方要求{brackets[0]}通知原文：{marks[0]}学院要求成绩占90%。{marks[1]}{brackets[1]}是准备项目演示。'
    experience = '另有材料提到有考生被问及答辩录像。'
    assert filter_admission_text(policy + experience, '推免面试', {}) == experience
    assert filter_admission_text(policy, '推免面试', {}) == ''


@pytest.mark.asyncio
async def test_removed_claim_cannot_keep_another_documents_citation_in_merge():
    from baoyan.modules.information_search import workflow_model as model
    from baoyan.modules.information_search.workflow_models import Composition

    refs = [dict(doc_id=did, evidence_id='e1') for did in ('a', 'b')]
    fact = '有考生被问及答辩录像。'
    calls = []

    async def runner(stage, data, choice, schema):
        calls.append(data.get('previous_response_error'))
        if len(calls) == 1:
            return dict(answer_blocks=[dict(goal_id='g1', text='学院要求成绩占90%。' + fact, citations=refs)])
        return dict(answer_blocks=[dict(goal_id='g1', text=fact, citations=refs[1:])])

    doc = dict(doc_id='b', goal_id='g1', platform='zhihu', evidence=[
        dict(evidence_id='e1', quote='我参加推免面试时，考官问到了答辩录像。')])
    result = await model.call('compose', dict(question='推免面试', approved_materials=[doc], existing_cited_answers=[]),
                              'deepseek-flash', Composition, model.Budget(), runner)
    assert len(calls) == 2 and 'Separate sources' in calls[1]
    assert result.answer_blocks[0].text == fact
    assert [c.doc_id for c in result.answer_blocks[0].citations] == ['b']


def test_keep_first_hand_detail_before_unverified_outcomes_and_remove_boilerplate():
    detail = '有考生提到面试结束后第二天出成绩并公布录取分数线，过线后联系导师签署双选表'
    story = '有同学提到，项目追问涉及分工、结果和实验依据。'
    text = (detail + '，签了即视为正式录取；各方向可能单独分组考核、组内淘汰。' + story
            + '这些属于通用方法，并非材料学院的专门规定。')
    assert filter_admission_text(text, '推免复试有哪些环节？', {}) == detail + '。' + story
    assert not filter_admission_text('有考生提到，签了即视为正式录取。', '推免复试', {})


def test_keep_presentation_examples_without_adopting_an_unsupported_language_requirement():
    detail = '参加该环节的同学回忆，PPT一般包含个人简介、科研经历和研究生规划'
    text = detail + '，其中科研实践经历须用英文书写并用英语介绍。'
    assert filter_admission_text(text, '推免复试', {}) == detail + '。'
    story = '有考生提到面试结束后第二天出成绩'
    outcome = '，过线后需自行联系导师签署双选表，签了即视为正式录取。'
    assert filter_admission_text(story + outcome, '推免复试', {}) == story + '。'


def test_summer_camp_is_separate_when_request_is_only_for_recommendation():
    camp = '参加材料学院夏令营的同学回忆，面试包含3分钟英语自我介绍和三个英语问答。'
    story = '有考生提到，英语测试时被要求介绍本科院校。'
    current = goal('推免')
    current['content']['value'] = '推免和夏令营复试'
    assert filter_admission_text(story + camp, '只介绍推免复试', current) == story
    assert filter_admission_text(story + camp, '推免复试和夏令营呢？', current) == story + camp
    assert filter_admission_text(story + camp, '再举个例子', current) == story + camp
    assert '夏令营' not in refined(current, '只看推免复试')


@pytest.mark.asyncio
@pytest.mark.parametrize('question,inherited', [
    ('那推免复试呢？', '统考'),
    ('之前问的统考，现在换成推免。', '统考'),
    ('不要统考了，推免呢？', '统考'),
    ('再多找一些', '推免'),
])
async def test_actual_fallback_uses_stage_snippet_without_promoting_it_to_evidence(tmp_path, question, inherited):
    runtime = Workflow(tmp_path / 'notice.sqlite', None)
    task = uuid4()
    first, _ = runtime.store.start('viewer', TurnRequest(task_id=task, turn_id=uuid4(),
                                    expected_scope_version=0, question='示例大学统考复试'))
    runtime.store.cancel('viewer', task, first['id'])
    request = TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=0, question=question)
    row, _ = runtime.store.start('viewer', request)
    queries = []
    safe = '我院推免复试第一批双向选择各专业分数要求详见附表。'
    text = '\n'.join(['各博士研究生招生专业均可接收直接攻读博士学位研究生。',
                      '我院统考复试英语成绩占复试总成绩的40%。', '推免复试成绩低于60分的考生不予录取。', safe])
    async def search(owner, query, original_query):
        queries.append(query)
        return [dict(platform='official', url='https://example.edu.cn/' + str(original_query),
                     read_status='readable', read_text=text, title='统考复试安排' if original_query else '推免复试安排')]
    async def fail_assessment(*_):
        raise TimeoutError
    runtime.fallback_search = search
    runtime.runner = fail_assessment
    data = {'selected_platforms': ['official']}
    assert await supplement(runtime, 'viewer', row, request, {'goals': [goal(inherited)]}, data, lambda _: None)
    assert len(queries) == 2 and all('推免' in q and '统考' not in q for q in queries)
    assert [card['summary'] for card in data['cards']] == [safe, '']
    assert not data['answer_blocks'] and not data.get('synthesis_materials')
    assert all(card['read_text'] == text for card in data['cards'])
