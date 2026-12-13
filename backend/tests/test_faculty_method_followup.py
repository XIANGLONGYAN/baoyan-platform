"""A method-only follow-up gets a fresh, in-scope university profile, not the preceding roster."""
import pytest

from baoyan.modules.information_search import faculty_intersection, official
from test_faculty_intersection import campus, html, HOST, LINE, PROFILE, ROLE, SECTION, UNIT
from test_workflow_source_recovery import setup, request

QUESTION = '浙江大学 ' + UNIT + '导师推荐'
FOLLOW = '有机器学习相关方向的吗？'
ROSTER = dict(platform='official', title='校内导师及信息一览表', url='https://pi.zju.edu.cn/test/page.psp',
              read_status='readable', read_text='导师所在专业学院：化学工程与生物工程学院；培养研究方向：电子化学品制造',
              retrieval_method='official_reader')


async def start(tmp_path, initial=QUESTION):
    runtime, _ = setup(tmp_path, rows=[ROSTER])
    first = await runtime.start('student', request(initial))
    assert first.state == 'completed' and len(first.cards) == 1
    runtime.fallback_search = official.search_official_fallback
    return runtime, first


@pytest.mark.asyncio
@pytest.mark.parametrize('question', [FOLLOW, '有没有做机器学习的导师？', '有哪些机器学习相关的老师？'])
async def test_fresh_method_lookup_and_details(campus, tmp_path, question):
    runtime, first = await start(tmp_path)
    result = await runtime.start('student', request(question, first))
    assert [(card.title, card.url) for card in result.cards] == [('张晓明', HOST + PROFILE)]
    card = result.cards[0]
    assert LINE in card.summary and card.summary in card.read_text and '电子化学品' not in card.read_text
    assert result.platform_status == {'official': 'partial'} and not result.answer_blocks
    detail = await runtime.start('student', request('给我详细的研究方向。', result))
    assert [c.summary for c in detail.cards] == [card.summary]
    assert campus[1] == [faculty_intersection._DIRECTORY, HOST+SECTION, HOST+PROFILE] * 2
    more = await runtime.start('student', request('再找一些', detail))
    assert not more.cards and campus[1].count(HOST+PROFILE) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('question', [
    '不要机器学习相关方向的', '有机器学习相关方向的年轻导师吗？', '王明老师有机器学习相关方向的吗？',
    '上海交通大学有机器学习相关方向的吗？', '材料学院有机器学习相关方向的吗？', '机器学习课程有哪些？', '机器学习相关方向的报名条件是什么？', '有没有不做机器学习的老师？',
    '有机器学习相关方向的吗？再说一下2027年招生要求', '有深度学习相关方向的吗？', '机票多少钱？',
])
async def test_do_not_lose_a_constraint(campus, tmp_path, question):
    runtime, first = await start(tmp_path)
    result = await runtime.start('student', request(question, first))
    assert not result.cards and not campus[1]


@pytest.mark.asyncio
@pytest.mark.parametrize('old,bad', [
    (ROLE, ROLE.replace(UNIT, '材料学院')), (ROLE, ROLE.replace('担任', '曾担任')),
    ('<h1>张晓明', '<h1>王老师'), (LINE, '机器学习讲座：发展机器学习辅助催化剂设计'),
    (LINE, '不做机器学习辅助催化剂设计'), (LINE, '人工智能辅助设计化合物'),
])
async def test_wrong_or_unverified_profile_cannot_reuse_roster(campus, tmp_path, old, bad):
    runtime, first = await start(tmp_path)
    campus[0][HOST+PROFILE] = campus[0][HOST+PROFILE].replace(old, bad)
    later = await runtime.start('student', request(FOLLOW, first))
    assert HOST+PROFILE in campus[1] and not later.cards


@pytest.mark.asyncio
async def test_named_or_prior_specific_topic_cannot_become_a_general_recommendation(campus, tmp_path):
    runtime, first = await start(tmp_path)
    result = await runtime.start('student', request('有没有用机器学习做催化剂设计的老师？', first))
    assert len(result.cards)==1
    campus[1].clear()
    next_turn = await runtime.start('student', request(FOLLOW, result))
    assert not next_turn.cards and not campus[1]


@pytest.mark.asyncio
async def test_do_not_trust_a_different_teacher_or_generic_search_hit(tmp_path):
    runtime, first = await start(tmp_path)
    text = ROLE + '\n研究方向：\n' + LINE
    page = dict(ROSTER, url=HOST + PROFILE, title='张晓明', read_text=text)

    async def mixed(owner, query, **kw):
        return [
            dict(page, url='https://other.zju.edu.cn' + PROFILE),
            dict(page, title='王晓明'),
            dict(page, url=HOST + '/c', read_text=text.replace(UNIT, '材料学院')),
            dict(page, url=HOST + '/d', read_text=text.replace(LINE, '其他团队机器学习辅助设计催化剂')),
        ]

    runtime.fallback_search = mixed
    result = await runtime.start('student', request(FOLLOW, first))
    assert not result.cards and result.platform_reasons['official'] == 'no_matching_direction'


@pytest.mark.asyncio
async def test_verify_short_name_each_time_and_do_not_fall_back_to_other_rosters(campus, tmp_path):
    from baoyan.modules.information_search.official_direct import _INTROS

    intro = _INTROS[('浙江大学', '化工学院')]
    docs, seen, _ = campus
    docs[intro] = html('学院简介', f'<p>浙江大学{UNIT}（简称“化工学院”）。' + '学院的教学与科研信息。' * 10 + '</p>')
    runtime, first = await start(tmp_path, '浙江大学 化工学院导师推荐')
    one = await runtime.start('student', request(FOLLOW, first))
    assert [c.url for c in one.cards] == [HOST+PROFILE]
    two = await runtime.start('student', request(FOLLOW, one))
    assert [c.url for c in two.cards] == [HOST+PROFILE]
    assert seen == [intro, faculty_intersection._DIRECTORY, HOST+SECTION, HOST+PROFILE] * 2
    docs[intro] = docs[intro].replace('简称', '原简称')
    three = await runtime.start('student', request(FOLLOW, two))
    assert not three.cards and seen[-1] == intro and seen.count(HOST+PROFILE) == 2
