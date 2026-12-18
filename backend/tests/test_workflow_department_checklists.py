from copy import deepcopy

import pytest

from baoyan.modules.information_search.admission_checklists import restore

QUESTION = '只看官网，报名要交哪些材料？直接搜索。'
GOAL = dict(goal_id='g', school=dict(value='河北大学'), stage=dict(value='推免'),
            time_range=dict(value='2026年'), content=dict(value='申请材料清单'))
PASSAGE = '报名材料清单：\n（1）有效身份证正反面\n（2）本科成绩单原件\n（3）外语等级证明（如有）'
BODY = '二、申请流程\n' + PASSAGE + '\n三、复试安排\n另行通知。'


def result():
    docs, cards = [], []
    for i, unit in enumerate(['计算机学院', '经济研究院']):
        metadata = dict(doc_id=str(i), goal_id='g', platform='official',
                        url=f'https://example.hbu.edu.cn/notice/{i}',
                        title=f'河北大学{unit}2026年接收推免研究生实施细则',
                        retrieval_method='official_reader', text_truncated=False)
        docs.append(dict(**metadata, body=BODY))
        cards.append(dict(**metadata, read_text=BODY.replace('\n', '\n\n')))
    return dict(documents=docs, cards=cards, displayed_doc_ids=['0', '1'],
                answer_blocks=[], selected_platforms=['official'])


def test_closed_lists_have_independent_unit_labels_and_exact_citations():
    data = result()
    restore(data, GOAL, GOAL, QUESTION)
    assert data['platform_status']['official'] == 'partial'
    assert len(data['answer_blocks']) == 2
    for i, unit in enumerate(['计算机学院', '经济研究院']):
        block = data['answer_blocks'][i]
        assert block['text'] == f'河北大学{unit}（2026年）\n{PASSAGE}'
        ref, = block['citations']
        assert ref['doc_id'] == str(i)
        assert ref['url'] == data['documents'][i]['url']
        material = data['synthesis_materials'][str(i)]
        assert material['evidence'] == [dict(evidence_id=ref['evidence_id'], quote=PASSAGE)]
        assert material['contributions'][0]['evidence_ids'] == [ref['evidence_id']]
    previous = deepcopy(data)
    restore(data, GOAL, GOAL, QUESTION)
    assert previous == data


@pytest.mark.parametrize('change', [
    dict(school=dict(value='河南大学')), dict(department=dict(value='计算机学院')),
    dict(time_range=dict(value='2025年')), dict(direction=dict(value='机器人')),
    dict(content=dict(value='直博专项')), dict(stage=dict(value='统考')),
    dict(content=dict(value='2027 年申请材料清单')),
    dict(exclusions=dict(value='不看学院文件')), dict(goal_id='other'),
])
def test_scope_or_identity_change_does_not_recover(change):
    for prior, current in [(dict(GOAL, **change), GOAL), (GOAL, dict(GOAL, **change))]:
        data = result()
        restore(data, current, prior, QUESTION)
        assert data == result()


@pytest.mark.parametrize('body', [
    BODY.replace('（2）', '（3）'), BODY.replace('（2）', '（4）'), BODY.replace('（2）', ''),
    BODY.replace('复试安排', '材料续表'), BODY.replace('外语等级证明', '请联系13900000000'),
    BODY.replace('外语等级证明', '2027级申请书'), BODY.replace('本科成绩单', '上传附件'),
    BODY.replace('申请流程', '报名材料清单：'), BODY + BODY,
    BODY.replace('申请流程', '以下材料仅限直博申请人'), BODY.replace('申请流程', '专项计划'),
    BODY.replace('申请流程', '本校生免交以下材料'), BODY.replace('申请流程', '直博生报名' + '\n' * 12),
    BODY.replace('申请流程', '普通推免生不需要提交以下材料'), BODY.replace('外语等级证明', '2025 级申请表'),
    BODY.replace('三、复试安排', '其他人无需提交上述材料。\n三、复试安排'),
])
def test_incomplete_ambiguous_or_unsafe_lists_are_not_promoted(body):
    data = result()
    for doc, card in zip(data['documents'], data['cards']):
        card['read_text'] = doc['body'] = body
    restore(data, GOAL, GOAL, QUESTION)
    assert not data['answer_blocks']


@pytest.mark.parametrize('change', [
    dict(text_truncated=True), dict(retrieval_method='snippet'), dict(platform='zhihu'),
    dict(title='河北大学计算机学院2026届接收推免研究生实施细则'),
    dict(title='河北大学计算机学院2026年接收推免研究生专项通知'),
    dict(title='河北大学计算机学院2026年接收推免研究生实施细则-已撤销'),
    dict(url='https://hbu.edu.cn.invalid/'), dict(url='https://other.edu.cn/'),
    dict(url='https://external.example@hbu.edu.cn/'),
])
def test_visible_card_and_original_must_agree_and_belong_to_school(change):
    data = result()
    data['displayed_doc_ids'] = ['1']
    for row in [data['cards'][1], data['documents'][1]]:
        row.update(change)
    restore(data, GOAL, GOAL, QUESTION)
    assert not data['answer_blocks']


def test_no_recovery_across_snapshots_topics_or_sources():
    data = result()
    data['cards'][1]['read_text'] = BODY.replace('外语等级证明', '研究计划')
    data['documents'][0]['body'] = BODY.replace('身份证正反面', '学生证原件')
    restore(data, GOAL, GOAL, QUESTION)
    assert not data['answer_blocks']
    data = result()
    restore(data, GOAL, GOAL, '只看计算机学院，需要哪些材料？')
    assert not data['answer_blocks']
    data['selected_platforms'].append('wechat')
    restore(data, GOAL, GOAL, QUESTION)
    assert not data['answer_blocks']


@pytest.mark.parametrize('span', ['2026年', '2026级'])
def test_checklist_label_keeps_title_year_wording(span):
    data = result()
    for doc, card in zip(data['documents'], data['cards']):
        doc['title'] = doc['title'].replace('2026年', span)
        card['title'] = card['title'].replace('2026年', span)
    restore(data, GOAL, GOAL, QUESTION)
    assert len(data['answer_blocks']) == 2
    assert data['answer_blocks'][0]['text'] == f'河北大学计算机学院（{span}）\n{PASSAGE}'
