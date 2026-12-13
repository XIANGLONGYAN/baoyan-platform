"""The direct-read recovery path keeps the people and direction of the preceding turn."""

from uuid import UUID

import pytest

from baoyan.modules.information_search.official_passages import literal_summary, displayable_excerpt
from test_workflow_source_recovery import request, setup

INTRO = '本课题组聚焦智慧能源化学，依托人工智能方法开展研究：'
DETAILS = '算法与方法学：1. 机器学习算法；2. 智能体。\n应用方向包括但不限于: 1. 生物质；2. 多相催化。'
SPECIFIC = '本课题组开展人工智能辅助电化学建模研究。'
SCHOOL = '厦门大学 能源学院 '
NAMED = SCHOOL + '张晓明老师的研究方向是什么？'


def teacher(name, path, text):
    title = name + '-厦门大学能源学院'
    return dict(platform='official', title=title, read_status='readable', retrieval_method='official_reader',
                url='https://energy.xmu.edu.cn/info/1111/' + str(path) + '.htm',
                read_text=title + '\n' + text)


def excerpt(body, name='张晓明', truncated=False):
    source = dict(teacher(name, 1200, body), text_truncated=truncated)
    return literal_summary(source, NAMED, NAMED, INTRO, displayable_excerpt)


def test_named_profile_completes_only_the_adjacent_original():
    text = INTRO + '\n' + DETAILS
    assert excerpt(text) == text
    assert excerpt(text, truncated=True) == INTRO
    assert excerpt(text, name='郑晓明') == INTRO
    assert excerpt(INTRO + '\n另一位导师：\n' + DETAILS) == INTRO
    assert excerpt(INTRO + '\n' + DETAILS.replace('智能体', '联系方式 a@example.org')) == INTRO
    assert excerpt(INTRO + '\n' + DETAILS + '\n' + INTRO) == INTRO


@pytest.mark.asyncio
async def test_cannot_change_person_via_an_unrelated_profile(tmp_path):
    rows = [teacher('张晓明', 1111, INTRO + '\n' + DETAILS), teacher('郑晓明', 2222, SPECIFIC)]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(NAMED))
    assert len(first.cards) == 1 and '张晓明' in first.cards[0].title and DETAILS in first.cards[0].summary
    for changed in ('改成上海交通大学导师', '换成郑晓明老师的研究方向', '改为浙江大学材料学院的老师', '郑晓明老师的材料方向呢？'):
        result = await runtime.start('student', request(changed, first))
        assert not result.cards


@pytest.mark.asyncio
async def test_detail_then_more_keeps_newest_intersection_excluding_aliases_and_wrong_areas(tmp_path):
    rows = [teacher('张晓明', 1111, INTRO + '\n' + DETAILS)]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(SCHOOL + 'AI for Science相关导师推荐'))
    rows.append(teacher('郑晓明', 2222, SPECIFIC))
    focused = await runtime.start('student', request('有没有 AI+电化学相关的？', first))
    assert len(focused.cards) == 1 and focused.cards[0].title.startswith('郑晓明')
    rows += [teacher('郑晓明', 3333, SPECIFIC), teacher('黄晓明', 4444, INTRO), teacher('吴晓明', 5555, SPECIFIC)]
    details = await runtime.start('student', request('给我详细的研究方向。', focused))
    assert [card.url for card in details.cards] == [rows[1]['url']]
    rows.append(teacher('吴晓明', 6666, SPECIFIC))
    more = await runtime.start('student', request('再找一些', details))
    assert [card.url for card in more.cards] == [rows[4]['url']]


@pytest.mark.asyncio
async def test_details_for_displayed_subset_cannot_expand_to_other_people(tmp_path):
    rows = [teacher('张晓明', 1111, INTRO), teacher('郑晓明', 2222, SPECIFIC)]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(SCHOOL + 'AI for Science相关导师推荐'))
    assert len(first.cards) == 2
    ask = request('详细的研究方向', first).model_copy(update={
        'displayed_turn_id': UUID(str(first.turn_id)), 'displayed_doc_ids': [first.cards[1].doc_id],
    })
    details = await runtime.start('student', ask)
    assert [card.url for card in details.cards] == [rows[1]['url']]
