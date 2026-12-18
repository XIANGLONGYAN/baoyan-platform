import asyncio
import json

import httpx
import httpx2
import pytest

from baoyan.modules.information_search.api import SearchResponse, build_block, zhihu_sources
from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError
from baoyan.modules.zhihu.experience import routing_scope

FLAG = 'BAOYAN_ZHIHU_EXPERIENCE_ZHIDA'
QUESTION = '计算机保研面试会问什么？'
FIRST = 'https://www.zhihu.com/question/1/answer/10?utm_medium=openapi_platform'
SECOND = 'https://zhuanlan.zhihu.com/p/23'
QUOTE = '面试时首先要求用英文介绍项目'
ITEMS = [
    dict(ContentType='Answer', ContentID='10', Title='面试经历', Url=FIRST, ContentText='夏令营面试准备材料'),
    dict(ContentType='Article', ContentID='23', Title='保研面试真题', Url=SECOND, ContentText=QUOTE+'，随后有追问。'),
]


def source(direct, items=ITEMS):
    async def handler(request):
        assert request.url.host == 'developer.zhihu.com'
        if request.url.path == '/api/v1/quota':
            return httpx2.Response(200, json={'Code': 0, 'Data': [{'APIID': 'zhihu_search', 'RemainingQuota': 3}]})
        if request.url.path == '/api/v1/content/zhihu_search':
            return httpx2.Response(200, json={'Code': 0, 'Data': {'Items': items}})
        assert request.method == 'POST' and request.url.path == '/v1/chat/completions'
        assert request.headers['Authorization'] == 'Bearer test-token'
        return await direct(json.loads(request.content))
    return ZhihuSearch('test-token', transport=httpx2.MockTransport(handler))


async def forbidden(_):
    pytest.fail('Unexpected paid call')


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['recover', 'partial', 'disabled', 'restricted', 'denied', 'cancel',
                                  'different', 'same', 'private', 'timeout', 'filtered', 'bad_budget',
                                  'direction', 'exclusions'])
async def test_off_topic_interview_retry(monkeypatch, mode):
    from baoyan.modules.information_search.zhihu_body import interview_retry
    from dataclasses import replace

    monkeypatch.setenv(FLAG, '0' if mode == 'disabled' else '1')
    if mode == 'bad_budget':
        monkeypatch.setenv('BAOYAN_ZHIHU_EXPERIENCE_SECONDS', 'wrong')
    question = '西安交通大学材料学院2026年推免复试的考核内容和面试经验有哪些？'
    if mode == 'restricted':
        question += '仅限2026年'
    fields = {'school': '西安交通大学', 'department': '材料学院'}
    goal = {k: dict(value=v, status='explicit') for k, v in fields.items()}
    if mode == 'private':
        goal['department']['status'] = 'missing'
    if mode in ('direction', 'exclusions'):
        goal[mode] = dict(value='高分子', status='explicit')
    retry = interview_retry(question, goal)
    query = '西安交通大学 材料学院 推免 面试经验'
    short = '西安交大 材料 保研 面试'
    if mode == 'different':
        query = '浙江大学 材料学院 推免 面试经验'
    if mode == 'same':
        query = short
    sample, other = await source(forbidden).search(query)
    good = replace(sample, title='西安交通大学材料学院保研面试经验', excerpt='面经')
    wrong = replace(other, title='浙江大学材料面试经验', excerpt='保研经验')
    calls = []

    class Searcher:
        async def search(self, term):
            calls.append(term)
            if len(calls) == 1:
                return [wrong, good] if mode == 'partial' else [wrong]
            if mode == 'denied':
                raise ZhihuSearchError('ZHIHU_FREE_QUOTA_UNAVAILABLE')
            if mode == 'cancel':
                raise asyncio.CancelledError
            if mode == 'timeout':
                raise TimeoutError
            return [wrong] if mode == 'filtered' else [good, wrong]

        select_excerpts = staticmethod(forbidden)

    with routing_scope(question, [], interview_retry=retry):
        if mode in ('denied', 'cancel', 'timeout'):
            with pytest.raises({'denied': ZhihuSearchError, 'cancel': asyncio.CancelledError,
                                'timeout': TimeoutError}[mode]):
                await zhihu_sources(Searcher(), query)
        else:
            results = await zhihu_sources(Searcher(), query)
            if mode in ('recover', 'filtered'):
                assert [item['title'] for item in results] == ([good.title] if mode == 'recover' else [])
    assert calls == ([query, short] if mode in ('recover', 'denied', 'cancel', 'timeout', 'filtered') else [query])


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['guide', 'wrong_track', 'no_better', 'timeout', 'denied', 'unavailable', 'specific', 'no_scope'])
async def test_generic_lead_does_not_prevent_scoped_interview_search(monkeypatch, mode):
    from dataclasses import replace
    from baoyan.modules.information_search.zhihu_body import interview_retry

    monkeypatch.setenv(FLAG, '1')
    question = '西安交通大学材料学院2026年推免复试的考核内容和面试经验有哪些？'
    goal = dict(school=dict(value='西安交通大学', status='explicit'),
                department=dict(value='材料学院', status='explicit'))
    query = '西安交通大学 材料学院 2026年 推免复试 考核内容 面试经验'
    guide, article = await source(forbidden).search(query)
    guide = replace(guide, title='预推免考核这样准备', excerpt='面试前的准备方法')
    if mode == 'wrong_track':
        guide = replace(guide, title='西安交通大学材料复试考情分析，复试线预测', excerpt='')
    if mode == 'no_scope':
        query = '推免经验'
    article = replace(article, title='西安交通大学材料学院保研真题', excerpt='复试面试经验')
    calls = []

    class Search:
        async def search(self, term):
            calls.append(term)
            if len(calls) == 1:
                return [article] if mode == 'specific' else [guide]
            if mode == 'timeout':
                raise TimeoutError
            if mode == 'denied':
                raise ZhihuSearchError('ZHIHU_FREE_QUOTA_UNAVAILABLE')
            if mode == 'unavailable':
                raise ZhihuSearchError('ZHIHU_HTTP_503')
            return [guide] if mode == 'no_better' else [guide, article]

        select_excerpts = staticmethod(forbidden)

    with routing_scope(question, [], interview_retry=interview_retry(question, goal)):
        hits = await zhihu_sources(Search(), query)
    assert calls == ([query] if mode in ('specific', 'no_scope') else [query, '西安交大 材料 保研 面试'])
    assert [h['url'] for h in hits] == ([FIRST] if mode in ('no_better', 'timeout', 'denied', 'unavailable', 'no_scope') else [SECOND])


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['one', 'empty', 'denied', 'cancel'])
async def test_zero_candidate_workflow_tries_one_short_search_without_paid_ranking(monkeypatch, mode):
    monkeypatch.setenv(FLAG, '1')
    query = '华南理工大学 材料学院 2026年 推免 复试会问什么？'
    calls = []

    class Searcher:
        async def search(self, term):
            calls.append(term)
            if len(calls) == 1 or mode == 'empty':
                return []
            if mode == 'denied':
                raise ZhihuSearchError('ZHIHU_FREE_QUOTA_UNAVAILABLE')
            if mode == 'cancel':
                raise asyncio.CancelledError
            return await source(forbidden).search(term)

        select_excerpts = staticmethod(forbidden)

    with routing_scope(query, []):
        if mode == 'cancel':
            with pytest.raises(asyncio.CancelledError):
                await zhihu_sources(Searcher(), query)
        elif mode == 'denied':
            with pytest.raises(ZhihuSearchError, match='ZHIHU_FREE_QUOTA_UNAVAILABLE'):
                await zhihu_sources(Searcher(), query)
        else:
            result = await zhihu_sources(Searcher(), query)
            assert len(result) == (2 if mode == 'one' else 0)
    assert calls == [query, '华南理工大学 材料学院 2026年 推免 复试 面经']


@pytest.mark.asyncio
@pytest.mark.parametrize('query,enabled', [
    ('面试会问什么？', True), ('华工 材料 面经', True), ('华工 材料复试会问什么？', False),
    ('只看官网，华工材料复试会问什么？', True), ('华工材料复试截止时间', True),
    ('华工 材料 复试会问什么？不要用直答', True),
])
async def test_short_search_does_not_widen_other_requests(monkeypatch, query, enabled):
    monkeypatch.setenv(FLAG, '1' if enabled else '0')
    calls = []

    async def empty(term):
        calls.append(term)
        return []

    searcher = source(forbidden)
    monkeypatch.setattr(searcher, 'search', empty)
    with routing_scope(query, []):
        assert not await zhihu_sources(searcher, query)
    assert calls == [query]


@pytest.mark.asyncio
@pytest.mark.parametrize('query,clause', [
    ('今年报名截止哪天？另帮我汇总往届同学申请延期的经历。', '另帮我汇总往届同学申请延期的经历'),
    ('请找学生对带组节奏的反馈，再查导师研究方向。', '请找学生对带组节奏的反馈'),
])
async def test_mixed_prompt_ranks_only_experience(monkeypatch, query, clause):
    monkeypatch.setenv(FLAG, '1')
    sent = []
    async def rank(payload):
        sent.append(json.loads(payload['messages'][0]['content'].split('\n', 1)[1])['question'])
        return httpx2.Response(200, json={'choices': [{'message': {'content': '[]'}}]})
    await zhihu_sources(source(rank), query)
    assert sent == [clause]
    with routing_scope(query, []):
        await zhihu_sources(source(forbidden), '导师招生名额')


@pytest.mark.asyncio
async def test_followup_workflow_uses_only_completed_own_task_and_short_keywords(tmp_path, monkeypatch):
    from test_search_workflow import Fixture, body, setup

    monkeypatch.setenv(FLAG, '1')
    fixture = Fixture()
    original = fixture.model
    async def model(stage, data, choice, schema):
        if stage == 'queries' and data['original_question'] == '再找一些':
            return dict(queries=[dict(goal_id='g1', platform='zhihu', query='more interviews')])
        return await original(stage, data, choice, schema)
    fixture.model = model
    ranked = []
    async def rank(payload):
        ranked.append(json.loads(payload['messages'][0]['content'].split('\n', 1)[1])['question'])
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps([dict(id=2, quote=QUOTE)])}}]})
    async def execute(payload, owner, **_):
        fixture.searches.append((owner, payload.query, payload.sources))
        block = await build_block(owner, None, payload.query, None, payload.sources, zhihu_searcher=source(rank))
        return SearchResponse(blocks=[block])
    fixture.execute = execute
    owner, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        async def send(request):
            fixture.searches.clear()
            ranked.clear()
            result = (await client.post('/w/workflow/turns', json=request)).json()
            assert result['state'] == 'completed'
            term = 'more interviews' if request['question'] == '再找一些' else 'public interview'
            assert fixture.searches == [(owner[0], term, ['zhihu'])]
            return result
        first = body(question='只查知乎，比较不同考生的面试亲历。')
        initial = await send(first)
        assert ranked == ['public interview']
        second = body(first['task_id'], initial['scope_version'], '继续补几个例子')
        again = await send(second)
        assert ranked == ['public interview']
        assert again['zhihu_candidates'][0]['url'] == SECOND
        assert not again['cards']
        await send(body(first['task_id'], again['scope_version'], '再找一些'))
        assert ranked == ['more interviews']
        await send(body(question='只查知乎，继续补几个例子'))
        assert ranked == []
        owner[0] = 'bob'
        await send(body(question='只查知乎，继续补几个例子'))
        assert ranked == []


@pytest.mark.asyncio
async def test_followup_does_not_inherit_other_search_or_stale_context(monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    async def blocked(history, request):
        with routing_scope(request, [{'raw_question': q} for q in history]):
            await asyncio.sleep(0)
            await zhihu_sources(source(forbidden), QUESTION)
    await asyncio.gather(
        blocked(['曾问过面试经验', '只看招生公告'], '再找一些'),
        blocked(['不要用直答搜面试经验'], '继续补几个例子'),
        blocked(['禁止调用知乎直答查面试经验'], '继续找一些面试经历'),
        blocked(['面试准备经验'], '只基于前面的面经比较'),
        blocked(['保研面经'], '请将手头材料压缩成三句面试经验'),
        blocked(['不同学校保研面试经验'], '只整理前面几条面经'),
        blocked(['不同学校保研面试经验'], '再找几份招生简章'),
    )
    with pytest.raises(asyncio.CancelledError):
        with routing_scope('比较不同考生面试经历', []):
            raise asyncio.CancelledError
    await zhihu_sources(source(forbidden), '再找一些')


@pytest.mark.asyncio
@pytest.mark.parametrize('query', [
    QUESTION, '保研面经', '导师评价', '清华大学材料学院课题组氛围', '实验室口碑',
    '找双非跨保计算机的经历', '不同背景的学生保研失利后的亲身经历',
])
async def test_only_original_excerpt_and_attribution_survive(monkeypatch, query):
    monkeypatch.setenv(FLAG, '1')
    calls = []
    async def rank(payload):
        calls.append(payload)
        assert payload['model'] == 'zhida-agent'
        assert payload['stream'] is False
        context = json.loads(payload['messages'][0]['content'].split('\n', 1)[1])
        assert context['question'] == query
        assert len(context['sources']) == 2
        reply = [
            dict(id=True, quote='夏令营面试准备材料'),
            dict(id=1, quote='明年面试录取率超过百分之九十'),
            dict(id=100, quote=QUOTE),
            dict(id=2, quote=QUOTE, url='https://www.zhihu.com/question/999'),
            dict(id=2, quote=QUOTE),
        ]
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps(reply)}}]})
    duplicate = {**ITEMS[0], 'ContentID': '11', 'Url': FIRST.split('?')[0]}
    result = await zhihu_sources(source(rank, [*ITEMS, duplicate]), query)
    assert len(calls) == 1
    assert [hit['url'] for hit in result] == [SECOND, FIRST]
    assert [hit['excerpt'] for hit in result] == [QUOTE, ITEMS[0]['ContentText']]
    assert all(hit['read_status'] == 'excerpt_only' and 'read_text' not in hit for hit in result)


@pytest.mark.asyncio
@pytest.mark.parametrize('query', [
    '推免报名时间', '浙江大学导师推荐', '帮我润色夏令营经验', '夏令营面经和截止时间',
    '不要用直答查面试经验', '只给面经链接', '今天天气怎么样', '科研方向',
    '不使用直答检索面经', '导师研究方向和实验室口碑', '只整理我给你的面经',
])
async def test_no_optional_call_for_general_or_restricted_query(monkeypatch, query):
    monkeypatch.setenv(FLAG, '1')
    assert len(await zhihu_sources(source(forbidden), query)) == 2


@pytest.mark.asyncio
async def test_opt_in_and_no_charge_for_missing_candidates(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    assert len(await zhihu_sources(source(forbidden), QUESTION)) == 2
    monkeypatch.setenv(FLAG, '1')
    fake = {**ITEMS[0], 'Url': 'https://www.zhihu.com@elsewhere.test/question/1/answer/10'}
    assert await zhihu_sources(source(forbidden, [fake]), QUESTION) == []
    assert len(await zhihu_sources(source(forbidden, ITEMS[:1]), QUESTION)) == 1
    monkeypatch.setenv('BAOYAN_ZHIHU_EXPERIENCE_SECONDS', 'unbounded')
    assert len(await zhihu_sources(source(forbidden), QUESTION)) == 2
    with pytest.raises(ZhihuSearchError, match='ZHIHU_NOT_CONFIGURED'):
        await zhihu_sources(None, QUESTION)


@pytest.mark.asyncio
@pytest.mark.parametrize('request_text', [
    '机械学院推免面试会追问哪些项目细节？', '保研面试都问了哪些科研问题？',
    '夏令营联系导师有哪些经验？', '联系老师有什么心得？',
])
async def test_only_requested_experience_can_choose_a_literal_passage(monkeypatch, request_text):
    monkeypatch.setenv(FLAG, '1')
    question = '面试时老师问了我为什么选这套实验方案。'
    contact = '夏令营之前我先联系导师，邮件中附了简历。'
    candidates = [ITEMS[0], {**ITEMS[1], 'ContentText': contact + question}]
    selected = 2 if '面试' in request_text else 1
    calls = []

    async def rank(payload):
        context = json.loads(payload['messages'][0]['content'].split('\n', 1)[1])
        assert context['sources'][1]['passages'][selected - 1] == (question if selected == 2 else contact)
        assert '历史隐私' not in str(context)
        calls.append(1)
        chosen = [dict(id=2, passage=True), dict(id=2, passage=-1), dict(id=2, passage=99),
                  dict(id=2, passage=selected), dict(id=2, passage=1)]
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps(chosen)}}]})

    with routing_scope(request_text, [{'raw_question': '历史隐私'}]):
        result = await zhihu_sources(source(rank, candidates), '保研申请经验')
    assert calls == [1]
    assert [row['url'] for row in result] == [SECOND, FIRST]
    assert result[0]['excerpt'] == (question if selected == 2 else contact)
    assert result[0]['read_status'] == 'excerpt_only'


@pytest.mark.asyncio
@pytest.mark.parametrize('generic', [
    '预推免的面试一般会问的问题有什么？', '面试的时候老师会问什么？',
    '求助，老师一般会追问哪些科研问题？', '复试会问哪些专业问题',
])
async def test_generic_interview_questions_skip_ranking(monkeypatch, generic):
    monkeypatch.setenv(FLAG, '1')
    rows = [ITEMS[0], {**ITEMS[1], 'ContentText': generic}]
    with routing_scope(QUESTION, []):
        results = await zhihu_sources(source(forbidden, rows), '计算机 保研面试')
    assert [r['url'] for r in results] == [FIRST, SECOND]


@pytest.mark.asyncio
async def test_reported_interview_question_outranks_generic_question(monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    generic = '面试的时候老师会问什么？'
    actual = '面试时老师问我，为什么选择这个实验方案？'
    rows = [{**ITEMS[0], 'ContentText': generic}, {**ITEMS[1], 'ContentText': actual}]

    async def rank(payload):
        choices = [dict(id=1, passage=1), dict(id=2, passage=1)]
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps(choices)}}]})

    with routing_scope(QUESTION, []):
        results = await zhihu_sources(source(rank, rows), '计算机 保研面试')
    assert [(s['url'], s['excerpt']) for s in results] == [(SECOND, actual), (FIRST, generic)]


@pytest.mark.asyncio
async def test_project_followup_not_satisfied_by_contact_or_a_generic_guide(monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    text = '我给导师发了邮件并联系了师兄。研究生面试指南也列出讲清课题后，必被深挖方法、踩坑过程与下一步计划。'
    candidates = [ITEMS[0], {**ITEMS[1], 'ContentText': text}]
    with routing_scope('保研面试会追问哪些项目细节？', []):
        # Neither source contains a concrete interview question. Skip the paid operation.
        assert [s['url'] for s in await zhihu_sources(source(forbidden, candidates), '保研面试项目')] == [FIRST, SECOND]

    async def rank(payload):
        other = [dict(id=2, passage=1), dict(id=2, passage=2)]
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps(other)}}]})

    candidates[0] = {**ITEMS[0], 'ContentText': '老师追问了我做项目时怎么控制实验误差。'}
    with routing_scope('面试会追问哪些项目细节？', []):
        results = await zhihu_sources(source(rank, candidates), '计算机 保研')
    assert [s['url'] for s in results] == [FIRST, SECOND]
    assert results[1]['excerpt'] == text


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['不用查，保研面试会追问哪些项目细节？', '只看官网，面试会追问什么？',
                                  '今天联系导师的时间合适吗？', '联系导师邮件怎么写？', '申请条件和面试规则是什么？'])
async def test_new_intents_skip_ordinary_tasks(monkeypatch, text):
    monkeypatch.setenv(FLAG, '1')
    with routing_scope(text, []):
        assert len(await zhihu_sources(source(forbidden), '面试追问 经验')) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('text,off_topic,on_topic', [
    ('怎么提前了解课题组氛围？', '周末一起逛公园找大鹅！', '我先问了几位师兄师姐，了解到组会每两周一次。'),
    ('联系导师有哪些经验？', '联系导师很重要，以下三个要点家长务必记牢！', '我先给导师发了邮件，附上简历和成绩单。'),
])
async def test_experience_focus_rejects_in_context_but_irrelevant_paragraphs(monkeypatch, text, off_topic, on_topic):
    monkeypatch.setenv(FLAG, '1')
    rows = [{**ITEMS[0], 'ContentText': off_topic}, {**ITEMS[1], 'ContentText': on_topic + off_topic}]
    async def rank(payload):
        selected = [dict(id=1, passage=1), dict(id=2, passage=1)]
        return httpx2.Response(200, json={'choices': [{'message': {'content': json.dumps(selected)}}]})
    with routing_scope(text, []):
        results = await zhihu_sources(source(rank, rows), '保研经验')
    assert results[0]['url'] == SECOND and results[0]['excerpt'] == on_topic
    assert results[1]['url'] == FIRST and results[1]['excerpt'] == off_topic


@pytest.mark.asyncio
@pytest.mark.parametrize('initial,irrelevant,relevant', [
    ('提前了解课题组氛围有什么经验？', '打卡新开的公园，风景很好！', '每周两次组会，师兄会先帮忙看汇报。'),
    ('保研面试怎么追问科研项目？', '联系导师邮件需要附上简历。', '复试时老师问我这个项目的训练集来自哪里。'),
    ('夏令营联系导师有哪些经验？', '联系导师的以下要点家长务必记牢。', '我在夏令营前给导师发了邮件。'),
])
async def test_short_followup_keeps_focus_without_sending_prior_text(monkeypatch, initial, irrelevant, relevant):
    monkeypatch.setenv(FLAG, '1')
    rows = [{**ITEMS[0], 'ContentText': irrelevant}, {**ITEMS[1], 'ContentText': relevant}]
    calls = []

    async def rank(payload):
        content = payload['messages'][0]['content']
        assert initial not in content
        calls.append(json.loads(content.split('\n', 1)[1])['question'])
        return httpx2.Response(200, json={'choices': [{'message': {
            'content': '[{"id":1,"passage":1},{"id":2,"passage":1}]'}}]})

    history = [{'raw_question': q} for q in (initial, '再找一些')]
    with routing_scope('继续补几个例子', history):
        results = await zhihu_sources(source(rank, rows), '本校学生经历')
        await zhihu_sources(source(forbidden, [rows[0], {**rows[1], 'ContentText': irrelevant}]), '本校学生经历')
    assert calls == ['本校学生经历']
    assert [s['url'] for s in results] == [SECOND, FIRST]


def test_retry_after_default_and_http_date(monkeypatch):
    from baoyan.modules.zhihu import connector
    monkeypatch.setattr(connector.time, 'time', lambda: 1445412471)
    assert connector._retry_seconds('Wed, 21 Oct 2015 07:28:00 GMT') == 9
    assert connector._retry_seconds('Wed, 21 Oct 2015 07:27:00 GMT') == 0
    assert connector._retry_seconds('') == 60
    assert connector._retry_seconds('bad value') == 60
    assert connector._retry_seconds('0') == 0


@pytest.mark.asyncio
async def test_rank_rate_limit_cools_down_only_optional_request(monkeypatch):
    from baoyan.modules.zhihu import connector
    monkeypatch.setenv(FLAG, '1')
    now = 10000
    monkeypatch.setattr(connector, 'monotonic', lambda: now)
    calls = []

    async def rate_limit(_):
        calls.append(now)
        if len(calls) == 1:
            return httpx2.Response(429, headers={'Retry-After': '90'})
        return httpx2.Response(200, json={'choices': [{'message': {'content': '[{"id":2,"passage":1}]'}}]})

    searcher = source(rate_limit)
    for now in (10000, 10005, 10063):
        assert [h['url'] for h in await zhihu_sources(searcher, QUESTION)] == [FIRST, SECOND]
    now = 10091
    assert [h['url'] for h in await zhihu_sources(searcher, QUESTION)] == [SECOND, FIRST]
    assert calls == [10000, 10091]


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['timeout', 'redirect', 'malformed', 'limit', 'cancel'])
async def test_direct_call_preserves_search_or_propagates_user_cancellation(monkeypatch, mode):
    monkeypatch.setenv(FLAG, '1')
    monkeypatch.setenv('BAOYAN_ZHIHU_EXPERIENCE_SECONDS', '1')
    calls = []
    async def fail(_):
        calls.append(True)
        if mode == 'timeout':
            await asyncio.sleep(30)
        if mode == 'cancel':
            raise asyncio.CancelledError
        if mode == 'redirect':
            return httpx2.Response(302, headers={'Location': 'https://elsewhere.test/'})
        if mode == 'limit':
            return httpx2.Response(429)
        return httpx2.Response(200, json={'choices': [{'message': {'content': 'not JSON'}}]})
    if mode == 'cancel':
        with pytest.raises(asyncio.CancelledError):
            await zhihu_sources(source(fail), QUESTION)
    else:
        async with asyncio.timeout(3):
            result = await zhihu_sources(source(fail), QUESTION)
        assert [hit['url'] for hit in result] == [FIRST, SECOND]
    assert len(calls) == 1


@pytest.mark.parametrize('suffix', ['', '，仅限2026年', '，只看英语面试'])
def test_zhihu_only_keeps_academic_constraints(suffix):
    from baoyan.modules.information_search.zhihu_body import interview_retry
    goal = {key: dict(value=value, status='explicit') for key, value in
            [('school', '南京大学'), ('department', '化学化工学院')]}
    question = '只查知乎，南京大学化学化工学院保研面试都问过哪些专业问题？不限年份，直接搜索。'
    retry = interview_retry(question + suffix, goal)
    from baoyan.modules.zhihu.experience import _requested_focus
    assert _requested_focus(question, [])
    if suffix:
        assert retry is None
    else:
        assert retry('南京大学化学化工学院 保研面试 专业问题', [])[0] == '南京大学 化学化工 保研 面试 专业问题'
