"""A short field-only preference can narrow a general list; mixed conditions stay intact."""
import pytest

from test_workflow_source_recovery import ORIGINAL, request, setup

INITIAL = '中南大学 材料学院 导师推荐'
FOCUS = '希望是 AI for Science 相关方向'
GENERIC = '主要从事材料成型过程与性能调控研究。'
AI = '主要从事基于机器学习的高温合金材料设计。'


def profile(name, body):
    return {**ORIGINAL, 'url': 'https://faculty.csu.edu.cn/sample' + str(ord(name[-1])) + '/zh_CN/index.htm',
            'title': name, 'read_text': body, 'excerpt': body}


@pytest.mark.asyncio
@pytest.mark.parametrize('focus', [FOCUS, '希望找 AI4S 方向的导师'])
async def test_direction_uses_original_department_and_persists_for_more(tmp_path, focus):
    runtime, _ = setup(tmp_path)
    queries = []

    async def direct(owner, query, **kwargs):
        queries.append(query)
        if len(queries) == 1:
            return [profile('王甲', GENERIC)]
        return [profile('张丙', GENERIC), profile('李乙', AI), profile('刘丁', AI)][:len(queries)]

    runtime.fallback_search = direct
    first = await runtime.start('student', request(INITIAL))
    second = await runtime.start('student', request(focus, first))
    more = await runtime.start('student', request('再找一些', second))
    assert [c.title for c in second.cards] == ['李乙']
    assert [c.title for c in more.cards] == ['刘丁']
    assert len(queries) == 3 and all('中南大学' in q and '材料学院' in q and focus in q for q in queries[1:])


@pytest.mark.asyncio
@pytest.mark.parametrize(('initial', 'follow'), [
    (INITIAL, FOCUS + '，2027年招生名额'), (INITIAL, FOCUS + '，导师评价如何'),
    (INITIAL, FOCUS + '，按就业排名'), (INITIAL, FOCUS + '，报名材料有哪些'),
    (INITIAL, FOCUS + '，改成浙江大学的呢？'), (INITIAL, FOCUS + '，只看李乙老师'),
    (INITIAL.replace('推荐', '2027年招生'), FOCUS), (INITIAL.replace('导师推荐', '李乙导师推荐'), FOCUS),
    (INITIAL.replace('导师推荐', '电化学导师推荐'), FOCUS),
])
async def test_do_not_discard_an_existing_or_new_constraint(tmp_path, initial, follow):
    runtime, calls = setup(tmp_path, rows=[profile('王甲', GENERIC)])
    first = await runtime.start('student', request(initial))
    assert first.cards
    result = await runtime.start('student', request(follow, first))
    assert not result.cards and calls.count('direct') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('wrong', ['机器学习辅助材料学课程教学改革已经启动。', '高强度合金设计与制备。'])
async def test_an_ai_preference_must_not_relabel_old_or_teaching_material(tmp_path, wrong):
    rows = [profile('王甲', GENERIC)]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(INITIAL))
    rows[:] = [profile('李乙', wrong)]
    result = await runtime.start('student', request(FOCUS, first))
    assert not result.cards and len(runtime.store.completed('student', first.task_id)) == 1
