"""An index quote may support a lead, never a claim in the synthesized answer."""
import httpx
import pytest

from baoyan.modules.information_search.api import SearchResponse, Source, build_block
from baoyan.modules.information_search.zhihu_body import interview_excerpt
from test_search_workflow import Fixture, body, setup
from test_zhihu_experience import FLAG, ITEMS, SECOND, forbidden, source


ASK = '示例大学计算机学院2025年推免面试会考什么？'
FOLLOW = '有没有考生对英语提问和机试的具体回忆？'
QUOTE = '2025年我参加了示例大学计算机学院推免面试，老师让我用英语介绍自己的毕业设计。'
GOAL = dict(school='示例大学', department='计算机学院', time_range='2025年', stage='推免', content='面试经历')


@pytest.mark.asyncio
@pytest.mark.parametrize('query,preview,top', [
    ('西安交通大学 推免', '西安交大今年的推免安排', 2),
    ('西安交通大学 推免', '西安交通大学今年的推免安排', 2),
    ('西安交通大学 推免', '上海交大推免', 1),
    ('推免', '西安交通大学推免', 1),
    ('北京大学 推免', '东北大学推免', 1),
])
async def test_school_leads_before_generic_zhihu_results(monkeypatch, query, preview, top):
    from baoyan.modules.information_search import api

    async def search(*args):
        return [dict(url=f'https://zhuanlan.zhihu.com/p/{i}', title='推免经验',
                     excerpt=text, read_status='excerpt_only')
                for i, text in enumerate(['补考算挂科吗', preview], 1)]

    monkeypatch.setattr(api, 'zhihu_sources', search)
    block = await build_block('owner', None, query, None, ['zhihu'], result_limit=1)
    assert [s.url for s in block.sources] == [f'https://zhuanlan.zhihu.com/p/{top}']
    assert not block.points


@pytest.mark.parametrize('school,title,preview,keep', [
    ('西安交通大学', '放弃清华录取，圆梦浙大材料！', '', False),
    ('西安交通大学', '浙江大学材料学院保研经验', '', False),
    ('西安交通大学', '圆梦浙大材料！', '西安交大面试和浙大类似', True),
    ('西安交通大学', '西交和浙大材料面试对比', '', True),
    ('西安交通大学', '从西交利物浦大学到浙江大学', '', False),
    ('上海交通大学', '上交和浙大材料面试对比', '', True),
    ('上海交通大学', '浙江大学面试', '必须上交申请表', False),
    ('西安交大', '从浙江大学到西安交通大学', '', True),
    ('西安交通大学', '面试准备清单', '', True),
    ('西安交通大学', '东北大学材料面试', '', False),
    ('北京大学', '东北大学材料面试', '', False),
    ('北京大学', '北大和东北大学保研比较', '', True),
    ('西安交通大学', '哪些大学会问英文面试题', '', True),
    ('西安交通大学', '普通大学如何准备推免', '', True),
    ('西安交通大学', '东北大学和西安交大面试比较', '', True),
    ('西安交通大学', '她考上交通大学的经历', '', True),
    ('西安交通大学', '武大郎的面试日记', '', True),
    ('浙江大学', '圆梦浙大材料！', '', True),
    ('', '圆梦浙大材料！', '', True),
])
@pytest.mark.parametrize('status', ['explicit', 'official_verified'])
def test_school_specific_zhihu_candidates(school, title, preview, keep, status):
    from baoyan.modules.information_search.zhihu_body import remember_candidate

    goal = dict(goal_id='g1', school=dict(status=status, value=school))
    hit = Source(platform='zhihu', title=title, url=SECOND, read_status='excerpt_only', excerpt=preview)
    data = {}
    remember_candidate(data, hit, '推免面试怎么准备？', goal)
    assert bool(data.get('zhihu_candidates')) is keep
    assert bool(data.get('candidate_goals')) is keep


def excerpt(text, url=SECOND, title='计算机保研经历'):
    hit = Source(platform='zhihu', title=title, url=url, read_status='excerpt_only', excerpt=text)
    return interview_excerpt(hit, FOLLOW, {k: dict(value=v, status='explicit') for k, v in GOAL.items()})


@pytest.mark.parametrize('text', [
    '', QUOTE[:-1], '我被要求用英语回答一个问题。', QUOTE.replace('2025年', ''),
    QUOTE.replace('2025年','2022年'), QUOTE.replace('示例大学', '其他大学'),
    QUOTE.replace('计算机学院', '数学学院'), QUOTE.replace('推免', '统考'),
    QUOTE.replace('示例大学计算机学院', '示例大学计算机学院和其他大学'),
    '2025年示例大学计算机学院推免面试经历，考生一般会被问英语。',
    '2025年我参加了示例大学计算机学院推免面试，英语环节很难。',
    QUOTE.replace('推免', '夏令营'), QUOTE.replace('英语', '中文'),
    '2025年示例大学计算机学院推免面试办法明确要求英语口试。',
    QUOTE[:-1] + '，英语成绩占总成绩30%。', QUOTE[:-1] + '，参考 https://example.org/。',
    QUOTE[:-1] + '，我的微信号是abcde888。', QUOTE[:-1] + '，请见截图。',
])
def test_unverified_index_is_not_a_concrete_recollection(text):
    assert not excerpt(text)


def test_only_literal_passage_from_a_specific_answer_or_column():
    assert excerpt('个人背景。' + QUOTE + '备考建议很多') == QUOTE
    assert not excerpt(QUOTE, title=QUOTE)
    assert not excerpt(QUOTE, url='https://www.zhihu.com/question/12345')
    assert not excerpt(QUOTE, url='https://example.org/p/100')
    exam = QUOTE.replace('老师让我用英语介绍自己的毕业设计', '机试让我实现二分查找')
    assert excerpt(exam) == exam


@pytest.mark.asyncio
async def test_only_content_text_reaches_current_lead_not_model_or_another_user(tmp_path, monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    fixture = Fixture()
    original = fixture.model
    items = [dict(ITEMS[1], ContentText=QUOTE), dict(ITEMS[0], Title=QUOTE, ContentText='')]

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            fields = {} if data['scope_state']['goals'] else dict(GOAL, platforms=['zhihu'])
            return dict(action='ready', scope_patch={
                'goals.g1.' + key: dict(value=value, status='explicit', source='turn:' + data['turn_id'])
                for key, value in fields.items()})
        assert stage not in ('assess', 'compose')
        return await original(stage, data, choice, schema)

    async def execute(payload, owner, **kwargs):
        block = await build_block(owner, None, payload.query, None, payload.sources,
                                  zhihu_searcher=source(forbidden, items))
        return SearchResponse(blocks=[block])

    fixture.execute, fixture.model = execute, model
    owner, app, _ = setup(tmp_path, fixture)
    first = body(question=ASK)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        for request in (first, body(first['task_id'], 1, FOLLOW)):
            result = (await client.post('/w/workflow/turns', json=request)).json()
            assert result['state'] == 'completed'
            assert not result['cards'] and not result['answer_blocks']
            candidates = result['zhihu_candidates']
            assert candidates[0]['url'] == SECOND
            assert candidates[0]['index_excerpt'] == QUOTE
            assert candidates[0]['read_status'] == 'excerpt_only'
            assert 'index_excerpt' not in candidates[1]
            path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
            assert (await client.get(path)).json()['zhihu_candidates'] == candidates
        owner[0] = 'other'
        assert (await client.get(path)).status_code == 404


@pytest.mark.asyncio
async def test_interview_turn_recovers_from_unrelated_titles(tmp_path, monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    fixture = Fixture()
    query = '西安交通大学 材料学院 推免 面试经验'
    calls = []

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            fields = dict(school='西安交通大学', department='材料学院', stage='推免',
                          content='面试经验', platforms=['zhihu'])
            return dict(action='ready', scope_patch={
                'goals.g1.' + key: dict(value=value, status='explicit', source='turn:' + data['turn_id'])
                for key, value in fields.items()})
        assert stage == 'queries'
        return dict(queries=[dict(goal_id='g1', platform='zhihu', query=query)])

    class Search:
        async def search(self, text):
            calls.append(text)
            item = (dict(ITEMS[0], Title='浙江大学保研面试经验') if text == query else
                    dict(ITEMS[1], Title='西安交通大学材料学院保研面试经验'))
            return await source(forbidden, [item]).search(text)

        select_excerpts = staticmethod(forbidden)

    async def execute(payload, owner, **kwargs):
        block = await build_block(owner, None, payload.query, None, payload.sources, zhihu_searcher=Search())
        return SearchResponse(blocks=[block])

    fixture.execute, fixture.model = execute, model
    _, app, _ = setup(tmp_path, fixture)
    request = body(question='西安交通大学材料学院推免面试经验有哪些？')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=request)).json()
    assert calls == [query, '西安交大 材料 保研 面试']
    assert result['state'] == 'completed'
    assert not result['cards'] and not result['answer_blocks']
    candidate, = result['zhihu_candidates']
    assert candidate['url'] == SECOND and candidate['read_status'] == 'excerpt_only'


def test_retry_can_add_a_real_quote_to_a_title_only_candidate_for_the_same_goal():
    from baoyan.modules.information_search.zhihu_body import remember_candidate
    data = {}
    goal = {k: dict(value=v, status='explicit') for k, v in GOAL.items()}
    hit = Source(platform='zhihu', title='经验分享', url=SECOND, read_status='excerpt_only', excerpt='')
    remember_candidate(data, hit, FOLLOW, dict(goal, goal_id='g1'))
    hit.excerpt = QUOTE
    remember_candidate(data, hit, FOLLOW, dict(goal, goal_id='g2'))
    assert 'index_excerpt' not in data['zhihu_candidates'][0]
    remember_candidate(data, hit, FOLLOW, dict(goal, goal_id='g1'))
    assert len(data['zhihu_candidates']) == 1
    assert data['zhihu_candidates'][0]['index_excerpt'] == QUOTE


@pytest.mark.parametrize('question,title,preview,keep', [
    (ASK, '示例大学材料考研(820有机方向)27考情分析', '', False),
    (FOLLOW, '计算机学院统考复试回忆', '', False),
    (ASK, '示例大学计算机学院2023年推荐免试研究生招生简章', '', False),
    (ASK, '示例大学博士招生面试流程', '', False),
    (ASK, '推免与统考面试异同', '', True),
    (ASK, '考研面试经历', QUOTE, True),
    (ASK, '计算机学院面试经验', '', True),
    ('改为查统考面试', '计算机学院统考复试回忆', '', True),
    ('改为查统考面试', '示例大学保研面试经验', '', False),
    ('比较历年推免面试', '示例大学计算机学院2023年推荐免试研究生招生简章', '', True),
    ('比较推免和考研面试', '示例大学考研复试', '', True),
    ('保研夏令营面试', '夏令营面试回忆', '', True),
    (ASK, '夏令营面试经验', '', True),
    (ASK, '2023年推免面试经验', '', True),
    (ASK, '课题组 2027 级推免研究生招募令', '实验室简介', False),
    (ASK, '2027级推免招募令', '含复试考核内容', True),
    (ASK + '也要招募信息', '推免招募公告', '', True),
    (ASK + '跨年对比', '推免招募令', '', True),
    (ASK, '2022年保研夏令营面试经验', '', True),
    (ASK, '考研面试回忆（不含推免）', '', False),
    (ASK, '保研面试经验（不含考研）', '', True),
    (ASK + '不要夏令营', '夏令营面试回忆', '', False),
    (ASK, '夏令营报名通知', '', False),
    (ASK, '2025年接收推免生通知', '', True),
    (ASK, '2023年统考招生简章', '不涉及推免', False),
    ('改为看保研面试', '考研面试回忆', '', False),
])
def test_unread_lead_matches_current_admission_request(question, title, preview, keep):
    from baoyan.modules.information_search.zhihu_body import remember_candidate
    goal = {k: dict(value=v, status='explicit') for k, v in GOAL.items()}
    hit = Source(platform='zhihu', title=title, url=SECOND, read_status='excerpt_only', excerpt=preview)
    data = {}
    remember_candidate(data, hit, question, dict(goal, goal_id='g1'))
    assert bool(data.get('zhihu_candidates')) is keep
    assert bool(data.get('candidate_goals')) is keep
