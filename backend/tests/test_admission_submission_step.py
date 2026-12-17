"""A missing calendar date may still have an explicit, sourced hand-in step."""
from copy import deepcopy

import pytest

from baoyan.modules.information_search.admission_checklists import restore_submission_step
from baoyan.modules.information_search.workflow_model import filter_admission_text


def scope(content):
    return dict(goal_id='g1', school=dict(value='云南大学'), time_range=dict(value='2027年'),
                content=dict(value=content), stage=dict(value='推免'), platforms=dict(value=['official']))


CURRENT = scope('接收推免生材料提交截止时间')
PRIOR = scope('推免报名材料')
NOTIFY = '（四）考生收到我校面试通知后，请及时登录系统进行确认，并按培养单位要求提供相关材料。'
OFFICE = '云南大学研究生院'
POLICY = '云南大学2027年接收推荐免试研究生章程-' + OFFICE
EVENT = '现场复试考生在复试报到时需交验以下书面材料：\n①身份证及学生证；\n②成绩单。'
UPLOAD = '2.申请人须在报名时提交以下材料：\n（1）身份证；\n（2）成绩单。'


def view(text=NOTIFY, title=POLICY):
    base = dict(doc_id='d1', goal_id='g1', platform='official', title=title,
                url='https://www.grs.ynu.edu.cn/info/1008/example.htm',
                text_truncated=False, retrieval_method='official_reader')
    body = '一、申请流程\n' + text
    return dict(application_topic='材料提交截止时间', selected_platforms=['official'],
                cards=[dict(base, read_text=body)], documents=[dict(base, body=body)],
                displayed_doc_ids=['d1'], answer_blocks=[])


@pytest.mark.parametrize('title, text, expected', [
    (POLICY, NOTIFY, '收到学校面试通知后'),
    ('2027年接收推荐免试攻读硕士学位研究生办法-' + OFFICE, EVENT, '现场复试考生在复试报到时需交验书面材料'),
    ('云南大学关于接收2027年推荐免试研究生预报名的通知-' + OFFICE, UPLOAD, '预报名，申请人须在报名时提交材料'),
])
def test_preserves_event_without_inventing_a_date_or_replacing_cards(title, text, expected):
    data = view('预报名系统开放时间为9月2日至9月12日。\n' + text, title)
    cards = deepcopy(data['cards'])
    restore_submission_step(data, CURRENT, PRIOR)
    answer, = data['answer_blocks']
    assert expected in answer['text'] and '9月' not in answer['text']
    ref, = answer['citations']
    evidence, = data['synthesis_materials']['d1']['evidence']
    assert evidence['quote'] in text and ref['evidence_id'] == evidence['evidence_id']
    assert ref['url'] == cards[0]['url'] and cards == data['cards']
    assert data['platform_status']['official'] == 'partial'


@pytest.mark.parametrize('change', [
    dict(school=dict(value='河北大学')), dict(department=dict(value='计算机学院')),
    dict(time_range=dict(value='2026年')), dict(stage=dict(value='统考')),
    dict(direction=dict(value='人工智能')), dict(content=dict(value='退役人员报名材料')),
    dict(platforms=dict(value=['official', 'wechat'])), dict(goal_id='g2'),
])
def test_scoped_or_changed_question_is_not_a_general_application(change):
    for current, prior in [(dict(CURRENT, **change), PRIOR), (CURRENT, dict(PRIOR, **change))]:
        data = view()
        restore_submission_step(data, current, prior)
        assert data == view()


@pytest.mark.parametrize('body', [
    NOTIFY + '\n申请材料提交截止日期为9月20日。',
    NOTIFY + '\n' + UPLOAD, '二、直博专项流程\n' + NOTIFY,
    '仅限本校生\n' + EVENT, '2026年接收推免生通知\n' + UPLOAD, '考生于9月10日提交材料。',
    '考生须在报名时提交以下材料：', '材料交到考试办公室。', '考生编号：12345678901\n' + UPLOAD,
])
def test_ambiguous_or_restricted_step_stays_unanswered(body):
    data = view(body)
    restore_submission_step(data, CURRENT, PRIOR)
    assert data == view(body)


@pytest.mark.parametrize('change', [
    dict(title=POLICY.replace('2027', '2026')), dict(title=POLICY.replace('云南大学', '其他大学')),
    dict(title=POLICY.replace('研究生章程', '研究生补充通知')), dict(title=POLICY.replace('接收', '仅接收退役人员')),
    dict(retrieval_method='official_index'), dict(text_truncated=True),
    dict(url='https://www.other.edu.cn/example.htm'), dict(platform='zhihu'),
])
def test_only_the_current_displayed_original_can_support_a_step(change):
    data = view()
    for key in ('documents', 'cards'):
        data[key][0].update(change)
    before = deepcopy(data)
    restore_submission_step(data, CURRENT, PRIOR)
    assert data == before


@pytest.mark.parametrize('change', [
    dict(displayed_doc_ids=[]), dict(application_topic='报名截止时间'),
    dict(answer_blocks=[dict(text='已有回答')]), dict(synthesis_materials={'d1': {}}),
    dict(selected_platforms=['official', 'zhihu']),
])
def test_no_overwrite_or_implicit_expansion(change):
    data = dict(view(), **change)
    before = deepcopy(data)
    restore_submission_step(data, CURRENT, PRIOR)
    assert data == before


def test_rejects_mismatched_display_and_multiple_charters():
    invalid = view()
    invalid['cards'][0]['read_text'] = '已变更'
    duplicate = view()
    for key in ('documents', 'cards'):
        duplicate[key].append(dict(duplicate[key][0], doc_id='d2', url='https://www.grs.ynu.edu.cn/info/b.htm'))
    duplicate['displayed_doc_ids'].append('d2')
    for data in (invalid, duplicate):
        before = deepcopy(data)
        restore_submission_step(data, CURRENT, PRIOR)
        assert data == before


def test_do_not_display_a_dangling_scope_note_as_a_result():
    qualifier = '以上是该学院的实施方案，并非全校统一条件。'
    answer = '数学学院申请人须提供成绩单。'
    question = '接收推免生有什么条件？'
    evidence = [(POLICY, answer)]
    assert not filter_admission_text(qualifier, question, PRIOR, evidence)
    assert filter_admission_text(answer + qualifier, question, PRIOR, evidence) == answer + qualifier
