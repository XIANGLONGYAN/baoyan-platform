"""Initial checklists should not include a later-stage procedure from a second notice."""

import pytest

from baoyan.modules.information_search.official_passages import wrong_material_stage
from test_workflow_source_recovery import ORIGINAL, request, setup

ASK = '南京大学计算机学院博士研究生招生简章'
GUIDE = '南京大学计算机学院2027年博士研究生招生简章'
RULES = '南京大学计算机学院2027年博士研究生招生实施办法'
CHECKLIST = ('申请材料清单：\n1.报名登记表。\n2.未录取考生可沿用前次申请材料。\n'
             '3.申请人应如实注明是否参加复试。')
LATER = '考生可申请改报志愿，二次申请须提交申请材料，经材料审核后再参加综合考核。'


def row(title, text, suffix):
    return {**ORIGINAL, 'url': ORIGINAL['url'] + suffix, 'title': title, 'read_text': text}


@pytest.mark.asyncio
@pytest.mark.parametrize('follow', ['需要准备哪些材料？', '申请材料清单', '申请材料和报名时间是什么？'])
async def test_keep_primary_and_remove_only_unrelated_source(tmp_path, follow):
    rows = [row(GUIDE, '一、报名程序\n' + CHECKLIST, '?main'), row(RULES, '六、录取\n' + LATER, '?later')]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request(ASK))
    assert len(first.cards) == 2
    result = await runtime.start('student', request(follow, first))
    assert len(result.cards) == 1 and CHECKLIST in result.cards[0].summary
    stored = runtime.store.completed('student', result.task_id)[-1]
    assert [doc['url'] for doc in stored['documents']] == [rows[0]['url']]
    assert stored['displayed_doc_ids'] == [result.cards[0].doc_id]


@pytest.mark.parametrize('stage, text', [
    ('二次申请', LATER),
    ('第二批报名', '第二批报名需要提交材料清单，并在规定时间内提交申请材料。'),
    ('复试', '考生应在复试报到时提交材料清单中要求的纸质材料。'),
    ('录取', '录取后须提交材料，经学院审核后办理入学手续。'),
    ('调剂', '仅在申请时提交材料，经审批后自行办理手续。'),
])
def test_keep_explicit_followup_and_context_but_not_implicit_later_stage(stage, text):
    card = dict(title=RULES, read_text=f'一、报名\n在线提交报名表。\n二、{stage}\n{text}', summary=text)
    assert wrong_material_stage(card, ASK + ' 需要准备哪些材料？')
    assert not wrong_material_stage(card, ASK + f' {stage}需要哪些材料？')
    assert not wrong_material_stage(card, f'{stage}通知 需要准备哪些材料？')


@pytest.mark.parametrize('heading', ['录取', '复试', '面试安排', '调剂', '二次申请'])
def test_identical_heading_only_applies_within_the_current_section(heading):
    text = f'三、{heading}\n申请材料清单：\n1.登记表。\n2.学生证。\n四、报名条件\n{CHECKLIST}'
    later = dict(title=RULES, read_text=text, summary='申请材料清单：\n1.登记表。\n2.学生证。')
    assert wrong_material_stage(later, ASK)
    assert not wrong_material_stage({**later, 'summary': CHECKLIST}, ASK)


@pytest.mark.asyncio
async def test_only_irrelevant_late_procedure_cannot_replace_the_previous_turn(tmp_path):
    runtime, _ = setup(tmp_path, rows=[row(RULES, '六、录取\n' + LATER, '?later')])
    first = await runtime.start('student', request(ASK))
    assert first.cards
    second = await runtime.start('student', request('申请材料有哪些？', first))
    assert not second.cards and second.platform_reasons['official'] == 'no_application_checklist'
    assert len(runtime.store.completed('student', first.task_id)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['改报志愿', '第二批报名', '复试', '录取后'])
async def test_explicit_later_stage_followup_remains_readable(tmp_path, stage):
    later = f'{stage}时需要提交材料清单及相关证明材料，审核通过后办理相关手续。'
    runtime, _ = setup(tmp_path, rows=[row(RULES, '六、录取\n' + later, '?later')])
    first = await runtime.start('student', request(ASK))
    second = await runtime.start('student', request(f'{stage}需要准备哪些材料？', first))
    assert [c.summary for c in second.cards] == [later]
