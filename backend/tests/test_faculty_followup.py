"""A mixed faculty follow-up must retain the explicitly selected, displayed person."""

import json

import pytest

from baoyan.modules.information_search import faculty_followup as follow, official
from test_workflow_source_recovery import request, setup

QUESTION = '厦门大学 能源学院 AI for Science相关导师推荐'
MORE = '王小甲老师怎么样？补充一些AI for Science相关的老师'
RESEARCH = ('本课题组主要从事人工智能辅助新能源材料与催化过程设计的研究：\n'
            '算法与方法学：第一性原理计算、机器学习与材料优化\n应用方向：电池材料与计算化学模型优化')


def profile(name, number, body=RESEARCH):
    return dict(platform='official', title=name + '-厦门大学能源学院',
                url=f'https://energy.xmu.edu.cn/info/777/{number}.htm', read_status='readable',
                read_text=body, retrieval_method='official_reader')


A, B, C = profile('王小甲', 111), profile('周乙', 222), profile('刘丙', 333)


@pytest.mark.asyncio
async def test_select_one_then_add_new_people_without_recounting_old_profiles(tmp_path):
    runtime, _ = setup(tmp_path, rows=[A, B])
    before = await runtime.start('student', request(QUESTION))

    async def again(owner, query, **kwargs):
        assert query == QUESTION
        assert official.WORKFLOW_SEEN_URLS.get() == {B['url']}
        assert follow.PREFERRED.get() == follow.Selected('王小甲', A['url'], True)
        return [C, B, A, profile('王小甲', 444), profile('周乙', 454)]

    runtime.fallback_search = again
    after = await runtime.start('student', request(MORE, before))
    assert [c.url for c in after.cards] == [A['url'], C['url']]
    assert after.cards[0].summary == RESEARCH
    assert not after.answer_blocks and after.state == 'completed'
    assert not follow.PREFERRED.get() and not official.WORKFLOW_SEEN_URLS.get()
    assert runtime.store.completed('student', before.task_id)[-1]['raw_question'] == MORE


@pytest.mark.asyncio
async def test_user_specified_only_one_then_asks_for_detail(tmp_path):
    runtime, _ = setup(tmp_path, rows=[A, B, C])
    before = await runtime.start('student', request(QUESTION))
    one = await runtime.start('student', request('王小甲老师呢？', before))
    assert [c.url for c in one.cards] == [A['url']]
    detail = await runtime.start('student', request('给我详细的研究方向。', one))
    assert [c.url for c in detail.cards] == [A['url']]
    assert '算法与方法学' in detail.cards[0].summary


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['王小甲老师怎么样？改为清华大学的老师', '王小甲老师怎么样？补充一些2027招生信息',
                                     '王小甲老师怎么样？补充几位海外青年导师', '王小甲老师怎么样？补充一些生物相关的老师',
                                     '王小甲老师组里就业前景如何？', '王小甲老师怎么样？只看知乎', '李丁老师怎么样？'])
async def test_must_not_guess_changed_scope_or_unseen_people(tmp_path, question):
    runtime, _ = setup(tmp_path, rows=[A, B])
    before = await runtime.start('student', request(QUESTION))
    after = await runtime.start('student', request(question, before))
    assert not after.cards


@pytest.mark.asyncio
@pytest.mark.parametrize('rows', [[A, profile('王小甲', 551)], [A, B]])
async def test_ambiguous_or_not_displayed(tmp_path, rows):
    runtime, calls = setup(tmp_path, rows=rows)
    before = await runtime.start('student', request(QUESTION))
    req = request(MORE, before)
    if rows[1] == B:
        req.displayed_doc_ids = [before.cards[1].doc_id]
    after = await runtime.start('student', req)
    assert not after.cards and calls.count('direct') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('changed', [
    profile('另一人', 111), profile('王小甲', 523), profile('王小甲', 111, '公开招聘人工智能与机器学习研究人员'),
    profile('王小甲', 111, '本学院开设人工智能讲座课程，欢迎学习和报名。'), {**A, 'read_status': 'unavailable'}
])
async def test_dropped_or_replaced_source_cannot_be_hidden_by_supplemental_results(tmp_path, changed):
    runtime, _ = setup(tmp_path, rows=[A, B])
    before = await runtime.start('student', request(QUESTION))

    async def reread(*args, **kwargs):
        return [C, changed]

    runtime.fallback_search = reread
    after = await runtime.start('student', request(MORE, before))
    assert not after.cards and after.state == 'failed'
    assert len(runtime.store.completed('student', before.task_id)) == 1


def test_ranking_never_invents_an_address():
    candidate = ('王小甲', A['url'])
    other = ('周乙', B['url'])
    token = follow.PREFERRED.set(follow.Selected(*candidate, True))
    try:
        assert follow.prioritize([other], tuple) == []
        assert follow.prioritize([other, candidate], tuple) == [candidate, other]
        assert follow.prioritize([other, candidate, ('王小甲', C['url'])], tuple) == []
    finally:
        follow.PREFERRED.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize('query,expected', [(MORE, []), ('给我详细的研究方向。', [B['url']])])
async def test_omitted_page_uses_only_the_last_displayed_profiles(tmp_path, query, expected):
    runtime, _ = setup(tmp_path, rows=[A, B])
    before = await runtime.start('student', request(QUESTION))
    # Simulate a page change followed by a client that does not send page IDs.
    data = runtime.store.completed('student', before.task_id)[-1]
    data['displayed_doc_ids'] = [before.cards[1].doc_id]
    with runtime.store.db() as db:
        db.execute('UPDATE search_turns SET data=? WHERE owner=? AND task=? AND id=?',
                   (json.dumps(data), 'student', str(before.task_id), str(before.turn_id)))
    after = await runtime.start('student', request(query, before))
    assert [c.url for c in after.cards] == expected


def test_two_open_pages_do_not_accept_ids_from_unseen_pages():
    turn = dict(displayed_doc_ids=['B'], exposed_doc_ids=['A', 'B'])
    assert follow.visible_documents(turn, []) == {'B'}
    assert follow.visible_documents(turn, ['A']) == {'A'}
    assert not follow.visible_documents(turn, ['A', 'C'])
    assert not follow.visible_documents({}, ['A'])
    assert not follow.visible_documents({}, [])
