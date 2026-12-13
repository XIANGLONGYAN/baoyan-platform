"""A service outage must not turn an index, old answer or navigation into a new fact."""
import asyncio
from uuid import uuid4

import httpx2
import pytest
from fastapi import HTTPException

from baoyan.modules.information_search import official
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow

sdk = pytest.importorskip('openai')
QUESTION = '南京大学计算机学院2027推免报名和考核通知'
TEXT = ('南京大学计算机学院2027年接收推荐免试研究生工作实施细则\n'
        '请于8月10日前登录学校报名系统完成网上报名。\n'
        '收到复试通知的考生，应于9月15日前提交材料，以寄出时的邮戳为准。')
ORIGINAL = dict(platform='official', title=TEXT.splitlines()[0], url='https://cs.nju.edu.cn/test/detail.htm',
                read_status='readable', read_text=TEXT, retrieval_method='official_reader')


def provider_error(status=402):
    response = httpx2.Response(status, request=httpx2.Request('POST', 'https://service.invalid/test'))
    return sdk.APIStatusError('upstream-private', response=response, body={'error': {'message': 'private-billing'}})


def request(question=QUESTION, previous=None):
    return TurnRequest(task_id=previous.task_id if previous else uuid4(), turn_id=uuid4(),
                       expected_scope_version=previous.scope_version if previous else 0, question=question)


def setup(tmp_path, status=402, rows=None):
    calls = []
    async def runner(stage, *args):
        calls.append(stage)
        raise provider_error(status)

    async def direct(owner, query, *, original_query):
        assert owner == 'student' and original_query
        assert official.WORKFLOW_DIRECT_ONLY.get() and official.WORKFLOW_READ_ALL.get()
        calls.append('direct')
        return rows if rows is not None else [ORIGINAL, ORIGINAL]

    runtime = Workflow(tmp_path / 'book.db', None, runner=runner)
    runtime.fallback_search = direct
    return runtime, calls


@pytest.mark.asyncio
async def test_first_outage_then_followup_retains_real_original_and_no_invented_answer(tmp_path):
    runtime, calls = setup(tmp_path)
    original = request()
    first = await runtime.start('student', original)
    assert calls == ['interpret', 'direct']
    assert first.state == 'completed' and first.scope_version == 1 and first.can_continue
    assert first.platform_status == {'official': 'partial'}
    assert first.platform_reasons == {'model': 'quota_unavailable'}
    assert not first.answer_blocks and len(first.cards) == 1
    assert first.cards[0].read_text == TEXT and first.cards[0].url == ORIGINAL['url']
    assert first.cards[0].summary == TEXT.splitlines()[1]
    assert await runtime.start('student', original) == first
    assert calls == ['interpret', 'direct']
    assert not official.WORKFLOW_DIRECT_ONLY.get() and not official.WORKFLOW_READ_ALL.get()
    with pytest.raises(HTTPException) as err:
        runtime.store.turn('other', first.task_id, first.turn_id)
    assert err.value.status_code == 404
    followup = await runtime.start('student', request('材料寄送的截止日期是什么？', first))
    assert followup.state == 'completed' and followup.cards[0].summary == TEXT.splitlines()[2]
    assert calls == ['interpret', 'direct', 'interpret', 'direct']
    assert not runtime.store.scope('student', first.task_id)[1]['goals'][0]['platforms']['value']
    for result in [first, followup]:
        persisted = runtime.store.turn('student', result.task_id, result.turn_id)
        assert 'private' not in result.model_dump_json() and 'private' not in persisted['data']


@pytest.mark.asyncio
@pytest.mark.parametrize('question', [
    '只看小红书，南京大学计算机学院推免消息', '南京大学计算机学院推免，排除官网',
    '无需院校官网，' + QUESTION, '不需要官网，' + QUESTION, '官网不看，' + QUESTION,
    '南京大学计算机学院与浙江大学计算机学院推免比较', '有人知道吗？',
    QUESTION + ' 我叫王小明，电话 13900000000', QUESTION + '，另外看看2026',
])
async def test_unsuitable_outage_query_does_not_trigger_unrelated_search(tmp_path, question):
    runtime, calls = setup(tmp_path)
    result = await runtime.start('student', request(question))
    assert result.state == 'failed' and result.platform_reasons == {'model': 'quota_unavailable'}
    assert not result.cards and calls == ['interpret']


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [
    {'platform': 'wechat'}, {'read_status': 'excerpt_only'}, {'retrieval_method': 'official_index'},
    {'url': 'https://cs.csu.edu.cn/info/test.htm'}, {'url': 'https://cs.nju.edu.cn/1/list.psp'},
    {'title': '拟录取名单'}, {'read_text': ''},
])
async def test_outage_never_admits_index_other_school_or_wrong_page(tmp_path, change):
    runtime, calls = setup(tmp_path, rows=[{**ORIGINAL, **change}])
    result = await runtime.start('student', request())
    assert calls == ['interpret', 'direct']
    assert result.state == 'failed' and not result.answer_blocks and not result.cards
    assert runtime.store.scope('student', result.task_id)[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [400, 401, 403, 422])
async def test_bad_config_or_bad_data_is_not_a_search_quota_event(tmp_path, status):
    runtime, calls = setup(tmp_path, status)
    result = await runtime.start('student', request())
    assert calls == ['interpret'] and result.state == 'failed'
    assert result.platform_reasons.get('model') != 'quota_unavailable'


@pytest.mark.asyncio
async def test_cancel_during_lookup_never_stores_material_or_changes_scope(tmp_path):
    runtime, _ = setup(tmp_path)
    req = request()
    async def cancel(*args, **kwargs):
        runtime.store.cancel('student', req.task_id, req.turn_id)
        return [ORIGINAL]
    runtime.fallback_search = cancel
    result = await runtime.start('student', req)
    assert result.state == 'cancelled' and not result.cards
    assert runtime.store.scope('student', req.task_id)[0] == 0
    assert not official.WORKFLOW_DIRECT_ONLY.get()


@pytest.mark.asyncio
async def test_cancel_stops_additional_reads_while_the_first_is_pending(tmp_path):
    runtime, calls = setup(tmp_path)
    req = request()
    async def pending(*args, **kwargs):
        runtime.store.cancel('student', req.task_id, req.turn_id)
        await asyncio.sleep(.45)
        calls.append('additional read')
        return [ORIGINAL]
    runtime.fallback_search = pending
    result = await runtime.start('student', req)
    assert result.state == 'cancelled' and calls == ['interpret']
    assert not official.WORKFLOW_DIRECT_ONLY.get()


@pytest.mark.parametrize('follow', ['只看考研报名条件', '统考报名要求呢', '去年报名时间呢'])
@pytest.mark.asyncio
async def test_conflicting_year_or_track_never_repeats_the_first_notice(tmp_path, follow):
    runtime, calls = setup(tmp_path)
    first = await runtime.start('student', request())
    result = await runtime.start('student', request(follow, first))
    assert result.state == 'failed' and not result.cards and calls.count('direct') == 1


@pytest.mark.asyncio
async def test_repeat_without_additional_sources_keeps_previous_cards(tmp_path):
    runtime, calls = setup(tmp_path)
    first = await runtime.start('student', request())
    again = await runtime.start('student', request('再找一些', first))
    assert again.state == 'failed' and not again.cards
    assert again.platform_reasons['official'] == 'no_additional_originals'
    assert [turn['cards'][0]['url'] for turn in runtime.store.completed('student', first.task_id)] == [ORIGINAL['url']]
    assert calls.count('direct') == 2


@pytest.mark.asyncio
async def test_recovery_respects_latest_intake_on_material_followup(tmp_path):
    initial = '南京大学计算机学院研究生招生通知'
    first = {**ORIGINAL, 'title': '计算机学院2027年硕士招生专业调整公告',
             'read_text': '2027年硕士招生专业即将调整，具体调整安排见下表。'}
    stale = {**ORIGINAL, 'title': '2026年硕士招生复试录取方案', 'url': ORIGINAL['url'] + '?stale',
             'read_text': '2026年复试资格审核申请材料清单\n1.报名申请表\n2.身份证件'}
    runtime, _ = setup(tmp_path, rows=[stale, first])
    first_turn = await runtime.start('student', request(initial))
    assert [c.title for c in first_turn.cards] == [first['title']]
    assert len(runtime.store.completed('student', first_turn.task_id)[0]['documents']) == 1
    again = await runtime.start('student', request('申请材料有哪些？', first_turn))
    assert not again.cards and again.platform_reasons['official'] == 'no_application_checklist'
    assert len(runtime.store.completed('student', first_turn.task_id)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('follow', ['报名材料有哪些？', '申请人需要准备哪些材料？', '申请材料清单'])
async def test_generic_notice_then_materials_drops_plan_without_checklist(tmp_path, follow):
    from test_admission_segments import CHECKLIST
    initial = '南京大学计算机学院研究生招生通知'
    plan = {**ORIGINAL, 'title': '计算机学院2027年博士研究生招生计划（增量计划）',
            'read_text': '2027年博士研究生招生计划（增量计划），计划招生3人。'}
    notice = {**ORIGINAL, 'title': '2027年接收推荐免试研究生预报名通知', 'url': ORIGINAL['url'] + '?tm',
              'read_text': '一、申请条件\n1.申请者应为应届本科毕业生。\n二、申请程序\n（二）申请材料\n' + CHECKLIST}
    runtime, _ = setup(tmp_path, rows=[plan, notice])
    first = await runtime.start('student', request(initial))
    assert len(first.cards) == 2
    result = await runtime.start('student', request(follow, first))
    assert [(c.title, c.summary) for c in result.cards] == [(notice['title'], CHECKLIST)]
    docs = runtime.store.completed('student', first.task_id)[-1]['documents']
    assert [doc['url'] for doc in docs] == [notice['url']]


@pytest.mark.asyncio
async def test_late_model_failure_keeps_approved_sources_without_starting_a_new_search(tmp_path):
    from test_search_workflow import Fixture
    fixture = Fixture()
    async def model(stage, *args):
        if stage == 'compose':
            raise provider_error()
        return await fixture.model(stage, *args)
    runtime = Workflow(tmp_path / 'book.db', fixture.execute, runner=model)
    response = await runtime.start('student', request('只查官网，推免面试'))
    assert response.state == 'completed' and response.cards and not response.answer_blocks
    assert response.platform_reasons['model'] == 'quota_unavailable'
    assert all(c.read_text and c.summary for c in response.cards)


@pytest.mark.asyncio
async def test_official_only_is_preserved_when_model_is_not_available(tmp_path):
    runtime, calls = setup(tmp_path)
    result = await runtime.start('student', request('只查官网，' + QUESTION))
    assert calls == ['interpret', 'direct'] and result.state == 'completed'
    scope = runtime.store.scope('student', result.task_id)[1]
    assert scope['goals'][0]['platforms']['value'] == ['official']


@pytest.mark.asyncio
async def test_more_does_not_recount_a_previous_url_during_model_outage(tmp_path):
    runtime, _ = setup(tmp_path)
    first = await runtime.start('student', request())
    extra = {**ORIGINAL, 'url': 'https://cs.nju.edu.cn/test/other.htm'}

    async def again(owner, query, **kwargs):
        assert query == QUESTION
        assert official.WORKFLOW_SEEN_URLS.get() == {ORIGINAL['url']}
        return [ORIGINAL, {**ORIGINAL, 'url': ORIGINAL['url'] + '?utm_source=tracking'}, extra]

    runtime.fallback_search = again
    more = await runtime.start('student', request('再找一些', first))
    assert not official.WORKFLOW_SEEN_URLS.get()
    assert [c.url for c in more.cards] == [extra['url']] and not more.answer_blocks


@pytest.mark.asyncio
async def test_model_outage_during_assessment_preserves_only_the_requested_read_original(tmp_path):
    from baoyan.modules.information_search.api import SearchResponse, SearchBlock, Source

    calls = []
    async def run(stage, *args):
        calls.append(stage)
        raise provider_error()

    async def search(payload, owner, **kwargs):
        calls.append(payload.query)
        sources = [Source(platform='official', title='原文', url=url, read_status='readable', read_text=TEXT)
                   for url in (ORIGINAL['url'], 'https://cs.nju.edu.cn/other.htm')]
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=sources, blocked_sources=[], points=[])])

    runtime = Workflow(tmp_path / 'original.db', search, runner=run)
    result = await runtime.start('student', request(ORIGINAL['url']))
    assert calls == [ORIGINAL['url'], 'assess']
    assert result.state == 'completed' and not result.answer_blocks
    assert [c.url for c in result.cards] == [ORIGINAL['url']]
    assert result.cards[0].read_text == TEXT and not result.cards[0].summary
    data = runtime.store.completed('student', result.task_id)[0]
    assert not data.get('synthesis_materials') and 'read_documents_for_links' not in data
    assert [d['url'] for d in data['documents']] == [ORIGINAL['url']]


@pytest.mark.parametrize('question,body,expected', [
    ('推免报名通知', '1.8月19日至9月1日，申请人可登录某大学推免生管理系统（[https://example.edu.cn/](https://example.edu.cn/)），'
     '填写有关信息、提交预报名申请并上传附件材料，上传附件材料后表示报名申请成功。\n系统中可报名专业如有变化以当年目录为准。',
     '8月19日至9月1日，申请人可登录某大学推免生管理系统'),
    ('推免报名时间', '8月8日至9月2日，考生须登录报名系统(https://example.edu.cn/)，提交报名申请。', '8月8日至9月2日，考生须登录报名系统'),
    ('推免报名时间', '8月8日，考生须登录报名系统（https://example.edu.cn/），提交报名申请。', ''),
    ('推免报名时间', '8月8日至9月2日，考生须登录报名系统（https://example.edu.cn/），确认拟录取。', ''),
    ('推免报名时间', '8月8日至9月2日，考生须登录报名系统（https://example.edu.cn/），提交报名申请，仅限直博生。', ''),
    ('推免报名和考核通知', '申请人须报名后下载打印表格，审核盖章。\n申请人于 8 月 3 日至 8 月 12 日间登录报名系统，网址为：https://example.edu.cn',
     '申请人于 8 月 3 日至 8 月 12 日间登录报名系统'),
    ('报名截止时间', '报名时间\n2026年9月5日10:00-9月6日16:00\n报名以收到短信为准。', '报名时间\n2026年9月5日10:00-9月6日16:00'),
    ('只看官网，南京大学计算机学院2027推免', '申请人于 2026 年 8 月 3 日至 2026 年 8 月 12 日间登录报名系统，网址为：https://example.edu.cn',
     '申请人于 2026 年 8 月 3 日至 2026 年 8 月 12 日间登录报名系统'),
    ('推免面试会追问哪些项目细节？', '二、申请条件\n（一）报考我院推免生应符合以下基本条件：\n'
     '面试时间为二十分钟，包括申请人自述和交流。', '面试时间为二十分钟，包括申请人自述和交流。'),
    ('研究生招生通知有哪些？', '二、申请条件\n1.申请者应为应届本科毕业生。\n2.申请者应符合以下条件：', ''),
    ('哪类同学可以报名？', '申请人须报名后下载打印表格，审核盖章。\n报名条件\n1.全国各高等学校2027年应届本科毕业生。', '报名条件\n1.全国各高等学校2027年应届本科毕业生。'),
    ('材料学院 AI for Science 相关导师', '[师资情况](/faculty/staff)\n研究方向\n第一性原理计算，磁性拓扑材料，机器学习，新能源材料',
     '研究方向\n第一性原理计算，磁性拓扑材料，机器学习，新能源材料'),
    ('材料学院 AI for Science 相关导师', '2017.07-2018.02，某学院副研究员\n研究方向\n第一性原理计算、机器学习和新能源材料\n学术兼职\n某学会委员',
     '研究方向\n第一性原理计算、机器学习和新能源材料'),
    ('机器学习导师', '[研究方向](/faculty)\n邮箱 test@example.edu.cn 机器学习\n手机13900000000，机器学习', ''),
    ('推免申请材料和提交截止时间', TEXT, TEXT.splitlines()[-1]),
    ('推免报名时间', '本校考研统考报名时间为9月3日至9月4日。\n推免报名时间为8月1日至8月3日。', '推免报名时间为8月1日至8月3日。'),
    ('推免报名时间', '统考报名时间为9月3日至9月4日。', ''),
    ('推免报名时间', '统考\n一、报名安排\n报名时间为9月3日至9月4日。\n推免\n推免报名时间为8月1日至8月3日。', '推免报名时间为8月1日至8月3日。'),
    ('推免报名时间', '统考\n一、报名安排\n报名时间为9月3日至9月4日。\n推免\n暂未公布。', ''),
    ('推免报名时间', '统考\n一、报名安排\n报名时间为9月3日至9月4日。\n推免\n报名时间为8月1日至8月3日。', '报名时间为8月1日至8月3日。'),
    ('如何报名', '本年度报名的同学请添加微信号 abc123456\n报名的同学请联系 QQ 87654321', ''),
    ('报考条件', '（1）应届硕士毕业生须在博士入学前取得\n国家承认的硕士学位证书。', '（1）应届硕士毕业生须在博士入学前取得\n国家承认的硕士学位证书。'),
])
def test_unavailable_summary_remains_a_relevant_literal_source_passage(question, body, expected):
    from baoyan.modules.information_search.workflow_source_recovery import _excerpt

    value = _excerpt(dict(read_text=body, excerpt=body.splitlines()[0]), question)
    assert value == expected and value in body


@pytest.mark.asyncio
async def test_nomination_is_not_a_receiving_notice_during_outage(tmp_path):
    row = {**ORIGINAL, 'title': '南京大学计算机学院推免生遴选报名通知',
           'read_text': '本院推免资格及推免生推荐报名条件。'}
    runtime, _ = setup(tmp_path, rows=[row])
    result = await runtime.start('student', request('南京大学计算机学院2027年接收推免报名通知'))
    assert not result.cards and not result.answer_blocks
