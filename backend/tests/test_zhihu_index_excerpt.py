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
