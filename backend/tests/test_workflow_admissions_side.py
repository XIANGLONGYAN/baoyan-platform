"""Offline: the same term '推免预审' can refer to two different applications."""
import httpx
import pytest

from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.information_search.workflow_model import unrelated_nomination_notice
from test_search_workflow import Fixture, body, setup
from test_workflow_fallback_followup import goal, replay


FIRST = '示例大学管理学院推免预审报名和面试通知'
FOLLOW = '哪类同学可以报名？给出官网原文。'
OUT = '示例大学管理学院2027年优秀本科毕业生推免生推荐工作细则'
RANK = '推免预审网上报名。院系按遴选总成绩在推荐名额范围内确定本院系拟推荐名单。'
PUBLIC = '示例大学管理学院2027届本科推免生拟推荐名单公示'
ADMIT = '管理学院推免生招生预选拔工作通知'
ELIGIBLE = '全国各高校应届本科毕业生均可申请，录取前须获得所在学校推免资格。'


def test_undergraduate_ranking_rules_are_not_incoming_material_requirements():
    title = '2027 年推荐免试硕士研究生工作实施细则'
    text = '推荐优秀应届本科毕业生。按综合成绩分配推荐名额。'
    incoming = goal('示例大学', '', content='接收推免生报名材料')
    assert unrelated_nomination_notice(title, text, '需要哪些报名材料？', incoming)
    assert not unrelated_nomination_notice(title, text, '本校推免生推荐要交哪些报名材料？', incoming)
    assert not unrelated_nomination_notice(title, text + '另附接收推免生办法。', FOLLOW, incoming)
    assert not unrelated_nomination_notice(title, '学校下达推荐名额。', FOLLOW, incoming)
    assert not unrelated_nomination_notice(title, text, FOLLOW, goal('示例大学', '', content='推免报名材料'))


@pytest.mark.parametrize('question', [
    '本院本科生推免生推荐工作面试如何参加？',
    '本科推荐资格和接收推免面试的报名条件有什么区别？',
    '本校推免预审报名流程',
    '对比推免生推荐和招生预选拔面试',
    '院内遴选也有面试吗？',
    '那统考面试呢？',
])
def test_keep_local_compared_and_ambiguous_questions(question):
    assert not unrelated_nomination_notice(OUT, RANK, question, goal('示例大学', '', content='推免'))


@pytest.mark.parametrize('title,text', [
    (ADMIT, ELIGIBLE), ('接收推免生推荐资格要求', RANK),
    ('本科', PUBLIC + '。' + ADMIT), ('本科', '本科课程安排'),
    (OUT, '仅有一个标题'), ('推免报名', '须取得推免资格。'),
])
def test_keep_incoming_mixed_and_insufficient_signals(title, text):
    assert not unrelated_nomination_notice(title, text, FIRST, {})


@pytest.mark.parametrize('title', [
    '【优才夏令营】示例大学管理学院2026年研究生优才夏令营报名通知',
    '【研究生夏令营】2026级研究生夏令营宣传及活动通知',
])
def test_camp_only_notice_cannot_supply_pre_admission_interview_requirements(title):
    question = '示例大学管理学院2026年推免面试需要准备哪些材料？'
    text = '参加夏令营的直博申请人另交研究计划和推荐信。'
    scope = goal('示例大学', '', content='推免面试材料')
    assert unrelated_nomination_notice(title, text, question, scope)
    assert unrelated_nomination_notice(title, text, '其中哪些是官网明确要求的？', scope)
    assert not unrelated_nomination_notice(title, text, '比较夏令营和推免面试材料', scope)
    assert not unrelated_nomination_notice(title + '及预推免面试安排', text, question, scope)
    assert not unrelated_nomination_notice(title, text, '夏令营面试需要准备哪些材料？', scope)


def test_interview_year_applies_to_explicit_and_inherited_intake():
    scope = goal('示例大学', '', content='推免面试材料')
    scope['time_range'] = dict(value='2026年', status='explicit')
    title = '管理学院2027年接收推荐免试研究生预推免办法'
    assert unrelated_nomination_notice(title, '', '2026年推免面试要准备哪些材料？', scope)
    assert unrelated_nomination_notice(title, '', '其中哪些是官网明确要求的？', scope)
    assert not unrelated_nomination_notice(title, '', '换到2027年推免面试', scope)
    assert not unrelated_nomination_notice(title, '', '比较2026年与2027年推免面试', scope)
    assert not unrelated_nomination_notice('管理学院2026年预推免办法', '2025年9月公布', FIRST, scope)


def notice(title, text, key):
    return dict(title=title, read_text=text, url='https://example.edu.cn/' + key,
                platform='official', read_status='readable')


@pytest.mark.asyncio
async def test_recovery_refines_then_retries_original_without_showing_internal_list():
    async def assess(*args):
        return []
    queries, data = await replay(FIRST, FOLLOW, [goal('示例大学', '', department='管理学院',
        content='推免预审报名和面试通知')], first_pages=[notice(OUT, RANK, 'rules'), notice('本科', PUBLIC, 'list')],
        pages=[notice(ADMIT, ELIGIBLE, 'admit')], assess=assess)
    assert '招生' in queries[0][0] and '预选拔' in queries[0][0]
    assert queries[1] == (FIRST, True)
    assert [card['title'] for card in data['cards']] == [ADMIT]


@pytest.mark.asyncio
async def test_application_followup_does_not_reinterpret_nomination_as_admission(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    assessed = []
    original = fixture.model

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            fields = dict(content='报名条件') if data['scope_state']['goals'] else dict(
                school='示例大学', department='管理学院', content='推免预审报名和面试通知', stage='保研', platforms=['official'])
            return dict(action='ready', scope_patch={
                'goals.g1.' + key: dict(value=value, status='explicit', source='turn:' + data['turn_id'])
                for key, value in fields.items()})
        if stage == 'assess':
            assessed.extend(d['title'] for d in data['documents_with_paragraph_ids'])
        return await original(stage, data, choice, schema)

    async def execute(payload, owner, **kwargs):
        sources = [Source(**row, excerpt=row['read_text']) for row in (
            notice(OUT, RANK, 'rules'), notice('本科', PUBLIC, 'list'), notice(ADMIT, ELIGIBLE, 'admit'))]
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=sources, blocked_sources=[], points=[])])

    fixture.execute, fixture.model = execute, model
    _, app, _ = setup(tmp_path, fixture)
    first = body(question=FIRST)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        for request in (first, body(first['task_id'], 1, FOLLOW)):
            assessed.clear()
            result = (await client.post('/w/workflow/turns', json=request)).json()
            assert result['state'] == 'completed'
            assert assessed and set(assessed) == {ADMIT}
            assert [c['title'] for c in result['cards']] == [ADMIT]
            assert result['answer_blocks'][0]['citations'][0]['url'].endswith('/admit')


@pytest.mark.parametrize('question', [FOLLOW, '报名条件有哪些？', '哪些学生有资格申请？'])
def test_keep_original_event_and_provenance_for_a_bare_eligibility_question(question):
    from baoyan.modules.information_search.workflow_runtime import retain_application_topic
    previous = goal('示例大学', '', department='管理学院', content='推免预审报名和面试通知')
    previous['content']['source'] = 'turn:first'
    current = goal('示例大学', '', department='管理学院', content='报名条件')
    retain_application_topic(dict(goals=[current]), {'g1': previous}, question)
    assert current['content'] == previous['content']


@pytest.mark.parametrize('question,department,status', [
    ('本院本科推免推荐资格如何申请？', '管理学院', 'explicit'),
    ('改查统考报名条件是什么？', '管理学院', 'explicit'),
    (FOLLOW, '材料学院', 'explicit'),
    (FOLLOW, '管理学院', 'confirmed'),
])
def test_do_not_overwrite_a_changed_goal_or_confirmed_response(question, department, status):
    from baoyan.modules.information_search.workflow_runtime import retain_application_topic
    previous = goal('示例大学', '', department='管理学院', content='推免预审报名和面试通知')
    current = goal('示例大学', '', department=department, content='报名条件')
    current['content']['status'] = status
    retain_application_topic(dict(goals=[current]), {'g1': previous}, question)
    assert current['content']['value'] == '报名条件'
