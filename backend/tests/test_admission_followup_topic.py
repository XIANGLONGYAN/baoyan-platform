"""Short admissions follow-ups stay within the previously shown policy."""
from copy import deepcopy

import httpx
import pytest

from baoyan.modules.information_search.admission_evidence import (
    masters_materials, registration_authority, registration_clause, submission_clause,
)
from baoyan.modules.information_search.admission_checklists import cited_list
from baoyan.modules.information_search.workflow_fallback import application_retries, replacement_policy_queries
from baoyan.modules.information_search.workflow_runtime import (
    apply_patch, application_followup, displayed_receiving_policy, previous_application_answer,
)
from test_search_workflow import Fixture, body, setup


def field(value):
    return dict(value=value, status='explicit', source='turn:old')


def scope():
    return dict(goals=[dict(goal_id='g1', school=field('示例大学'), platforms=field(['official']),
                           content=field(['推免申请条件', '推免报名材料']))])


DEADLINE = '请于 2026 年 9 月 7 日晚上 19:00 起至 2026 年 9 月 12 日晚上\n23:59 之前扫码或点击链接填写信息并上传提交电子版申请材料'
CONFIRM = '学院将于 2026 年 9 月 14 日下午 14:00 前向所有完成报名的申请人发确认邮件。'
POLICY = '示例大学计算机学院\n接收推荐免试攻读 2027 年研究生\n工作方案\n' + DEADLINE + '\n' + CONFIRM


@pytest.mark.parametrize('question', ['需要哪些报名材料？', '要什么申请材料？'])
def test_generic_materials_followup_stays_with_one_visible_receiving_policy(question):
    old = scope()
    goal = old['goals'][0]
    goal['content'] = field('2027年推免生申请条件')
    first = '示例大学2027年推免生申请条件是什么？'
    assert application_followup(old, question, 'next').scope_patch['goals.g1.content'].value == '推免报名材料'
    card = dict(doc_id='d1', goal_id='g1', url='https://yz.example.edu.cn/m', platform='official',
                title='示例大学2027年硕士研究生招生章程', read_text='全日制专业均可接收推免生。')
    block = dict(goal_id='g1', text='章程规定全日制专业均可接收推免生。',
                 citations=[dict(doc_id='d1', url=card['url'])])
    prior = dict(cards=[card], answer_blocks=[block])
    assert displayed_receiving_policy(prior, ['d1'], first, goal)
    assert not displayed_receiving_policy(prior, [], first, goal)
    assert not displayed_receiving_policy(prior, ['d1'], '比较校内推荐与接收推免生', goal)
    for change in [dict(read_text='毕业生遴选'), dict(title='其他大学研究生招生章程'),
                   dict(url='https://other.edu.cn/'), dict(platform='zhihu')]:
        assert not displayed_receiving_policy(dict(prior, cards=[dict(card, **change)]), ['d1'], first, goal)
    block['citations'].append(dict(doc_id='d2', url='https://yz.example.edu.cn/n'))
    assert not displayed_receiving_policy(prior, ['d1', 'd2'], first, goal)


@pytest.mark.parametrize('question', ['什么时候提交？', '何时交', '那材料什么时候提交呢？',
                                      '提交材料最晚是什么时候？', '材料提交最迟哪天？'])
def test_short_submission_question_needs_a_materials_antecedent(question):
    old = scope()
    old['goals'][0]['content'] = field('接收推免生报名材料')
    patch = application_followup(old, question, 'third')
    assert patch.scope_patch['goals.g1.content'].value == '推免材料提交截止时间'
    old['goals'][0]['content'] = field('接收推免生申请条件')
    assert application_followup(old, question, 'third') is None


def test_intake_and_month_day_cannot_be_combined_into_a_calendar_year():
    from baoyan.modules.information_search.workflow_model import filter_admission_text

    title = '示例大学2027年招收推免生章程'
    goal = dict(stage=field('推免'), content=field('接收推免生报名材料'))
    def check(line, date):
        quotes = [(title, '欢迎申请我校2027年研究生。'), (title, date)]
        return filter_admission_text(line, '什么时候提交？', goal, quotes)

    claim = '2027年推免生预报名在2027年9月5日至9月14日进行。'
    assert not check(claim, '预报名的同学：9月5日—9月14日，填写申请信息提交。')
    assert not check(claim, '2026年9月5日至9月14日预报名。')
    for date in ('2027年9月5日', '2027-09-05', '2027 年 09 月 05 日'):
        assert check(claim, date + '开始预报名。') == claim
    goal['content'] = field('推免材料提交截止时间')
    source = '9月5日至9月14日，申请人进入预报名系统，先申请报名编号，再填写申请信息提交。'
    assert not check('预报名在9月5日至9月14日进行。', source)
    assert not check('预报名在9月5日至9月14日进行。这一截止时间适用于网上报名。', source)
    assert not check('这是系统填报时间，不是材料提交截止时间。', source)
    assert not check('进入预报名系统，填写申请信息提交。', source)
    assert not check('请在9月14日提交申请材料。', source)
    assert check('请在9月14日提交申请材料。', '请在9月14日通过预报名系统提交申请材料。')


@pytest.mark.parametrize('step', ['缴费', '注册', '填报志愿', '完成报名', '确认邮件', '完成预报名', '预报名截止', '报名工作结束'])
def test_material_deadline_does_not_borrow_another_action_date(step):
    from baoyan.modules.information_search.workflow_model import filter_admission_text

    goal = dict(content=field('接收推免生材料提交截止时间'), stage=field('推免'))
    other = f'10月8日前请{step}。'
    method = '中医学院要求在预报名系统提交材料。'
    title = '示例大学中医学院2027年接收推免生通知'
    quotes = [(title, other), (title, method)]

    def checked(text, evidence=quotes):
        return filter_admission_text(text, '最迟哪天提交？', goal, evidence)

    assert checked(other + method) == method
    assert not checked('材料提交截止时间是10月8日。')
    assert not checked('材料须在10月8日前提交。', [(title, other + method)])
    actual = '请在10月8日前上传申请材料。'
    assert checked(actual, quotes + [(title, actual)]) == actual
    assert checked('请在9月12日前上传申请材料。', quotes + [(title, DEADLINE)])
    registration = dict(goal, content=field('推免报名截止时间'))
    assert filter_admission_text(other, '报名什么时候截止？', registration, quotes) == other
    assert checked(method) == method


@pytest.mark.parametrize('question', [
    '改成其他学院，报名材料呢？', '换学校报名什么时候截止？', '2028年申请材料呢？',
    '直博生的报名材料？', '只查知乎，报名材料呢？', '排除本科直博，报名什么时候截止？',
])
def test_different_request_goes_to_interpreter(question):
    assert application_followup(scope(), question, 'next') is None


@pytest.mark.parametrize('subject', [
    '示例大学2027年接收推免生需要具备的条件', '2027年接收推免生的申请条件',
    '2027年接收推免生条件', '2027年接收推荐免试研究生的申请条件',
])
def test_intake_in_subject_survives_two_short_questions(subject):
    old = scope()
    old['goals'][0].update(department=field('数学学院'), content=field(subject))
    first = application_followup(old, '要交什么报名材料？', 'second')
    updated = apply_patch(old, first.scope_patch, 'second', [], {})
    goal, = updated['goals']
    assert goal['time_range']['value'] == '2027年'
    assert goal['content']['value'] == '推免报名材料'
    assert goal['department'] == field('数学学院') and goal['school'] == field('示例大学')
    second = application_followup(updated, '最迟哪天提交？', 'third')
    assert list(second.scope_patch) == ['goals.g1.content']
    last, = apply_patch(updated, second.scope_patch, 'third', [], {})['goals']
    queries = application_retries(last, '材料提交截止时间', '最迟哪天提交？')
    assert len(queries) == 2 and all('示例大学 数学学院 2027年' in q for q in queries)


@pytest.mark.parametrize('subject', [
    '2027年接收推免生条件，报名材料', '2027年接收推免生的申请条件及报名材料',
    '示例大学2027年接收推免生需要具备的条件及报名材料',
])
def test_submission_deadline_after_joint_eligibility_and_materials(subject):
    old = scope()
    old['goals'][0]['content'] = field(subject)
    result = application_followup(old, '最迟哪天提交？', 'next')
    assert result.scope_patch['goals.g1.content'].value == '推免材料提交截止时间'
    assert result.scope_patch['goals.g1.time_range'].value == '2027年'
    assert not application_followup(old, '换成南开大学呢？', 'next')
    assert not application_followup(old, '要交什么直博申请材料？', 'next')


@pytest.mark.parametrize('time_field', [
    field('2026年'), field('近两年'), {'status': 'unrestricted'}, {'status': 'skipped'},
])
def test_embedded_intake_cannot_replace_an_existing_decision(time_field):
    old = scope()
    old['goals'][0].update(content=field('示例大学2027年接收推免生的申请条件'), time_range=time_field)
    assert not application_followup(old, '报名材料呢？', 'next')


def test_policy_in_direction_does_not_become_a_research_subject():
    old = scope()
    goal = old['goals'][0]
    goal.pop('content')
    goal.update(time_range=field('2027年'), direction=field('接收推免生条件'))
    result = application_followup(old, '报名材料呢？', 'next')
    current, = apply_patch(old, result.scope_patch, 'next', [], {})['goals']
    assert current['direction']['status'] == 'missing'
    assert current['time_range'] == field('2027年')
    assert current['content']['value'] == '推免报名材料'
    for subject in ('计算机', '人工智能方向接收推免生条件', '接收推免生条件及研究方向'):
        goal['direction'] = field(subject)
        assert not application_followup(old, '报名材料呢？', 'next')


@pytest.mark.parametrize('question', [
    '换成南开大学呢？只看官网。', '那南开大学呢？', '南开大学呢？只查官网。',
])
def test_only_school_changes_in_an_unambiguous_followup(question):
    old = scope()
    goal = old['goals'][0]
    goal.update(content=field('2027年接收推免生的申请条件'), time_range=field('2027年'))
    changed = application_followup(old, question, 'next')
    assert list(changed.scope_patch) == ['goals.g1.school']
    assert changed.scope_patch['goals.g1.school'].value == '南开大学'
    assert application_followup(old, '报名材料呢？', 'next').scope_patch['goals.g1.content'].value == '推免报名材料'
    goal['time_range'] = field('2026年')
    assert application_followup(old, question, 'next') is None
    assert application_followup(old, '报名材料呢？', 'next') is None


@pytest.mark.parametrize('question', [
    '不是南开大学呢？', '换成其他大学呢？', '那南开大学和天津大学呢？', '那上海交大或南开大学呢？',
    '换成北京交通大学，申请材料一样吗？', '那南开大学计算机学院呢？', '换成2028年南开大学呢？',
    '换成示例大学呢？', '换成南开大学呢？只查知乎。', '换成南开大学的直博呢？',
])
def test_school_change_does_not_suppress_other_instructions(question):
    old = scope()
    old['goals'][0]['content'] = field('推免报名材料')
    assert application_followup(old, question, 'next') is None


def test_school_switch_retries_keep_intake_and_original_subject():
    queries = replacement_policy_queries(dict(school=field('合成大学'), time_range=field('2027年'),
                                              content=field('2027年接收推免生的申请条件')))
    assert len(set(queries)) == 3
    assert all(q.startswith('合成大学 2027年 ') and '申请条件' in q for q in queries)


@pytest.mark.parametrize('subject', [
    '2027年接收推免生需要满足的条件', '接收推免生的条件', '接收推免生条件', '接收推荐免试研究生的条件',
])
def test_eligibility_phrasing_does_not_drop_the_intake_on_later_turns(subject):
    old = scope()
    goal = old['goals'][0]
    goal.update(content=field(subject), time_range=field('2027年推免'))
    result = application_followup(old, '报名材料呢？', 'next')
    assert result.scope_patch['goals.g1.content'].value == '推免报名材料'
    change = application_followup(old, '换成南开大学呢？', 'next')
    assert change.scope_patch['goals.g1.school'].value == '南开大学'
    assert replacement_policy_queries(dict(goal, school=field('南开大学')))[0] == '南开大学 2027年 推免 申请条件'
    goal['content'] = field('2027年接收推免生的报名材料')
    detail = application_followup(old, '最迟哪天提交？', 'next')
    assert detail.scope_patch['goals.g1.content'].value == '推免材料提交截止时间'
    goal['content'] = field('接收推免生材料提交截止时间')
    retries = application_retries(goal, '材料提交截止时间', '最迟哪天提交？')
    assert len(retries) == 2
    assert all('示例大学 2027年 ' in q and '材料' in q for q in retries)


@pytest.mark.parametrize('subject', [
    '2026年接收推免生的条件', '2027年接收推免生的外语条件', '2027年接收直博生的条件',
    '接收推免生与统考生的条件', '2027年推荐推免生的条件', '2027年接收推免生专项条件',
])
def test_other_tracks_or_limited_conditions_still_use_normal_interpretation(subject):
    old = scope()
    old['goals'][0].update(content=field(subject), time_range=field('2027年推免'))
    assert application_followup(old, '报名材料呢？', 'next') is None


@pytest.mark.parametrize('topic,question', [
    ('材料提交截止时间', '最迟哪天提交？'), ('报名截止时间', '报名什么时候截止？'), ('报名材料', '报名材料呢？'),
])
def test_detail_retries_keep_current_school_department_and_intake(topic, question):
    goal = dict(school=field('合成大学'), department=field('数学学院'), time_range=field('2027年'),
                content=field('推免' + topic), platforms=field(['official']))
    first, retry = application_retries(goal, topic, question)
    assert all(q.startswith('合成大学 数学学院 2027年 ') for q in (first, retry))
    assert topic in first and question in retry
    if '材料' in topic:
        assert '材料' in retry
    for change in [dict(focus=field('邮寄')), dict(time_range=field('近两年')), dict(exclusions=field('直博')),
                   dict(content=field('推免资格遴选')), dict(platforms=field(['official', 'zhihu']))]:
        assert not application_retries(dict(goal, **change), topic, question)


def test_complex_scope_does_not_skip_reinterpretation_when_changing_school():
    old = scope()
    question = '换成南开大学呢？'
    assert application_followup(old, question, 'next') is None
    goal = old['goals'][0]
    goal.update(content=field('推免报名材料'), department=field('计算机学院'))
    assert application_followup(old, question, 'next') is None
    goal.pop('department')
    goal['platforms'] = field(['official', 'zhihu'])
    assert application_followup(old, question, 'next') is None


@pytest.mark.parametrize('key,value', [
    ('platforms', ['official', 'zhihu']), ('direction', '计算机'), ('focus', '纸质材料'),
    ('exclusions', '直博'), ('content', '专项推免报名材料'), ('stage', '统考'),
])
def test_narrower_or_mixed_scope_is_not_overwritten(key, value):
    old = scope()
    old['goals'][0][key] = field(value)
    assert application_followup(old, '报名什么时候截止？', 'next') is None


def test_date_requires_an_unambiguous_application_action():
    assert registration_clause(POLICY) == DEADLINE
    assert registration_clause(CONFIRM) is None
    assert registration_clause(POLICY + '\n' + DEADLINE.replace('23:59', '17:30')) is None
    assert registration_clause('1.申请人必须在2026年9月25日（周五）晚24:00前，登录系统提出申请。')
    assert not registration_clause('申请人必须在2026年9月25日24:00前，发送至招生办公室邮箱。')


def test_deadline_is_a_complete_sentence_not_the_publication_date():
    cutoff = '我院报名截止时间为 2026 年 9 月 1 日 12:00:00。'
    assert registration_clause('选择网上报名。' + cutoff + '请及时提交。') == cutoff
    assert not registration_clause(cutoff + cutoff.replace('12:00', '14:00'))
    assert not registration_clause('第一批\n' + cutoff)
    assert not registration_clause(cutoff + '报名时间已延期。')
    assert not registration_clause('发布于 2026 年 9 月 1 日 12:00:00。')
    assert not registration_clause('仅限博士生，' + cutoff)
    assert not registration_clause('第一批\n考生须于2026年9月10日18:00前登录系统报名。\n第二批时间另行通知。')
    assert not registration_clause('考生须于2026年9月10日18:00前登录系统报名。\n报名时间已延期。')
    assert not registration_clause('首批\n考生须于2026年9月10日18:00前登录系统报名。\n第2批时间另行通知。')
    assert not registration_clause('考生须于2026年9月10日18:00前登录系统报名。\n报名截止时间延长至9月12日。')
    assert not registration_clause('第1批\n考生须于2026年9月10日18:00前登录系统报名。')
    assert not registration_clause('第 3 批\n考生须于2026年9月10日18:00前登录系统报名。')
    assert not registration_clause('考生须于2026年9月10日18:00前登录系统报名。\n报名截止时间延长到9月12日。')
    assert not registration_clause('仅限博士生\n考生须于2026年9月10日18:00前登录系统报名。\n硕士生时间另行通知。')


@pytest.mark.parametrize('text', [
    '报名截止时间以学院通知为准。',
    '各学院接收推免预报名的具体起止时间，请以系统内各学院设置和学院发布的相关通知为准。',
    '符合条件的申请人按照报考学院通知要求，在规定时间内填写报名信息，并提交个人材料。',
])
def test_department_sets_registration_time_only_when_stated(text):
    assert registration_authority('查看申请系统。\n' + text) == text
    assert not registration_authority(text + text)
    assert not registration_authority('专项考生' + text)
    assert not registration_authority('学院复试时间及相关安排参见各学院通知。')


def test_department_timing_preserves_only_one_matching_cited_notice():
    goal = scope()['goals'][0]
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/info',
               title='示例大学接收推免研究生工作办法', body='报名时间及相关安排参见各学院通知。',
               retrieval_method='official_reader', text_truncated=False)
    old = dict(scope=scope(), documents=[doc], cards=[dict(doc, read_text=doc['body'])],
               answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id='d1', url=doc['url'])])])
    data = dict(application_topic='报名截止时间')
    assert not previous_application_answer(old, ['d1'], goal, data)
    assert previous_application_answer(old, ['d1'], goal, data, authority_only=True)
    assert data['answer_blocks'][0]['text'].endswith(doc['body'])
    other = dict(doc, title='示例大学2026级接收推免生细则', body='2027年出版。\n' + doc['body'])
    goal['time_range'] = field('2027年')
    mismatch = dict(old, scope=dict(goals=[goal]), documents=[other], cards=[dict(other, read_text=other['body'])])
    assert not previous_application_answer(mismatch, ['d1'], goal, data, authority_only=True)
    goal.pop('time_range')
    data['documents'] = [dict(doc, body='时间安排已更新。')]
    assert not previous_application_answer(old, ['d1'], goal, data, authority_only=True)


def test_submission_stage_uses_a_cited_charter_without_guessing_a_date():
    goal = scope()['goals'][0]
    timing = '考生收到面试通知后，请及时登录系统进行确认，并按培养单位要求提供相关材料'
    text = '招生委员会负责审核拟录取名单。\n' + timing + '，一般包括：身份证、学生证。'
    original = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/policy',
                    title='示例大学2027年接收推免生章程', body=text, retrieval_method='official_reader',
                    text_truncated=False)

    def recover(doc, current=None):
        prior = dict(scope=scope(), documents=[doc], cards=[dict(doc, read_text=doc['body'])],
                     answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id='d1', url=doc['url'])])])
        data = dict(application_topic='材料提交截止时间', documents=[current or doc])
        if previous_application_answer(prior, ['d1'], goal, data, authority_only=True):
            return data['answer_blocks'][0]['text']

    assert recover(original, dict(original, body='学校官网\n' + text)) == original['title'] + '\n' + timing
    assert not recover(original, dict(original, body='材料提交截止时间为8月1日。\n' + text))
    assert not recover(original, dict(original, body=text.replace('面试通知', '复试通知')))
    assert not recover(dict(original, title='示例大学推免章程及拟录取名单'))
    for modified in (text + '\n学号：2026102301', text.replace('提供', '无需提供'),
                     text.replace('通知后', '通知后24小时内'), text + '\n' + text):
        assert not recover(dict(original, body=modified))


@pytest.mark.parametrize('in_person', [True, False])
def test_cited_checklist_has_its_own_timing_and_keeps_all_its_quotes(in_person):
    goal = scope()['goals'][0]
    goal.update(content=field('接收推免生报名材料'), time_range=field('2027年'))
    title = '示例大学2027年招收推免生章程-研究生院'
    body = ('9月1日预报名。\n考生复试时须携带的材料：\n申请人须携带以下材料参加复试：\n'
            '①成绩单；\n②学籍证明。\n复试具体时间由各学院另行通知。') if in_person else (
        '“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
        '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n'
        '（1）成绩单。\n考生须在预报名截止前上传上述材料。\n9月21日开始注册。')

    def recover(content, heading=title, *, truncated=False, display=True):
        doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/rules',
                   retrieval_method='official_reader', text_truncated=truncated, title=heading, body=content)
        previous = dict(scope=dict(goals=[goal]), documents=[doc], cards=[dict(doc, read_text=content)],
                        answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id='d1', url=doc['url'])])])
        data = dict(application_topic='材料提交截止时间')
        updated = dict(goal, content=field('推免材料提交截止时间'))
        if previous_application_answer(previous, ['d1'] if display else [], updated, data):
            return data

    data = recover(body)
    answer, = data['answer_blocks']
    assert '研究生院' not in answer['text'] and '9月' not in answer['text']
    assert '以下材料' not in answer['text']
    if in_person:
        assert '携带通知所列材料参加复试' in answer['text'] and '由各学院另行通知' in answer['text']
    else:
        assert '预报名截止前上传' in answer['text'] and '8月22日18时' in answer['text']
        assert not recover(body.replace('示例大学', '其他大学'))
        assert not recover(body.replace('考生须在预报名截止前上传上述材料。', ''))
        assert not recover(body + '\n现将预报名时间延长至8月25日18时。')
        assert not recover(body + '\n现将提交时间变更为9月12日18时。')
        assert not recover(body + '\n现将预报名时间提前至8月20日18时。')
    evidence = data['synthesis_materials']['d1']['evidence']
    assert len(evidence) == len(answer['citations']) == (2 if in_person else 3)
    for ref, source in zip(answer['citations'], evidence, strict=True):
        assert source['quote'] in body and ref['evidence_id'] == source['evidence_id']
    assert not recover(body, display=False)
    assert not recover(body, truncated=True)
    assert not recover(body, title.replace('2027', '2026'))
    assert not recover(body, title.replace('示例大学', '其他示例大学'))
    for change in ('材料提交截止时间另行公布。', '9月18日前另须上传申请材料。', '延期通知。', '姓名：某某学号：20260512'):
        assert not recover(body + '\n' + change)


@pytest.mark.parametrize('variant', ['same', 'date', 'stale', 'different', 'truncated', 'other_site'])
def test_college_restatement_requires_same_submission_terms(variant):
    goal = scope()['goals'][0]
    goal.update(content=field('推免报名材料'), time_range=field('2027年'))
    text = '考生复试时需携带的材料：\n申请人须携带以下材料参加复试：\n①成绩单。\n复试具体时间由各学院另行通知。'
    main = dict(doc_id='a', goal_id='g1', platform='official', url='https://yz.example.edu.cn/info/1',
                title='示例大学2027年招收推免生章程', body=text, text_truncated=False, retrieval_method='browser')
    other = dict(main, doc_id='b', title='示例大学教育学院2027年招收推免生通知',
                 url='https://jy.example.edu.cn/info/2', text_truncated=variant == 'truncated')
    if variant == 'different':
        other['body'] = text.replace('另行通知', '另行公布')
    if variant == 'date':
        other['body'] += '\n8月23日前需另行上传材料。'
    if variant == 'other_site':
        other['url'] = 'https://jy.unrelated.edu.cn/info/2'
    docs = [main, other]
    previous = dict(scope=dict(goals=[goal]), documents=docs,
                    cards=[dict(d, read_text=d['body']) for d in docs],
                    answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id=d['doc_id'], url=d['url']) for d in docs])])
    if variant == 'stale':
        previous['cards'][1]['read_text'] = '已更新'
    assert previous_application_answer(previous, ['a', 'b'], goal, dict(application_topic='材料提交截止时间')) == (variant == 'same')


def test_masters_list_does_not_include_doctoral_file_limits():
    text = ('（1）申请推免硕士生须提交以下材料\n1.身份证。\n2.本科成绩单。\n'
            '（2）申请直博生须提交以下材料\n需合并为20M以内的PDF。')
    assert masters_materials(text) == text.split('\n（2）')[0]
    assert not masters_materials(text.replace('2.', '3.'))
    assert not masters_materials(text.split('\n（2）')[0])


UPLOAD = ('1.考生在2026年8月1日9：00至9月10日17：00期间通过推免生信息采集系统：\r\n\r\n'
          '（https://yz.example.edu.cn/form）填报信息、上传以下电子版报名材料。')


def test_material_submission_requires_an_unambiguous_cutoff():
    assert submission_clause(UPLOAD) == UPLOAD
    for text in ('申请材料提交截止时间为9月20日18:00前。', '材料提交截止时间为2026年9月4日14:00，过期不再接受申请。'):
        assert submission_clause(text) == text
        assert not submission_clause(text + '\n' + UPLOAD)
    for text in (UPLOAD.split('：\r')[0], UPLOAD.replace('上传', '下载'), UPLOAD.replace('报名材料', '确认通知'),
                 UPLOAD + '\n' + UPLOAD, UPLOAD + '\n截止时间已延期。', '第二批\n' + UPLOAD, CONFIRM,
                 '仅限博士生\n材料提交截止时间为2026年9月10日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间延长至9月12日。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间变更为9月12日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间调整为9月12日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间提前至9月8日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间提前到9月8日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n现将提交时间提前两天至9月8日18:00。',
                 '材料提交截止时间为2026年9月10日18:00。\n第一批时间另行通知。'):
        assert not submission_clause(text)
    assert submission_clause('材料提交截止时间为2026年9月10日18:00。\n硕士生时间另行通知。') == (
        '材料提交截止时间为2026年9月10日18:00。')


def test_submission_followup_keeps_department_intake_and_actual_dates():
    old = scope()
    old['goals'][0]['content'] = field('推免报名需要提交的材料清单')
    response = application_followup(old, '最迟哪天提交？', 'next')
    assert response.scope_patch['goals.g1.content'].value == '推免材料提交截止时间'
    assert application_followup(scope(), '最迟哪天提交？', 'next') is None
    assert application_followup(old, '直博最迟哪天提交？', 'next') is None
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/a.htm',
               body=UPLOAD, title='数学学院2027年接收推免生通知-示例大学', retrieval_method='official_reader',
               text_truncated=False)
    prior = dict(scope=old, documents=[doc], cards=[dict(doc, read_text=UPLOAD)],
                 answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id='d1', url=doc['url'])])])
    data = dict(application_topic='材料提交截止时间')
    assert previous_application_answer(prior, ['d1'], old['goals'][0], data)
    text = data['answer_blocks'][0]['text']
    assert '数学学院2027年' in text and '2026年8月1日9：00至9月10日17：00' in text
    assert 'https://' not in text and data['cards'][0]['url'] == doc['url']
    assert data['synthesis_materials']['d1']['evidence'][0]['quote'] == UPLOAD
    prior['answer_blocks'][0]['citations'].append(dict(doc_id='d2', url='https://yz.example.edu.cn/b.htm'))
    assert not previous_application_answer(prior, ['d1', 'd2'], old['goals'][0], data)


def test_complete_only_one_cited_list_with_continuous_numbering():
    first, second = '1. 身份证；', '2. 学籍报告；'
    section = f'（二）报名材料\n{first}\n{second}\n3. 申请表。'
    text = section + '\n三、其他说明\n下一节。'
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/a.htm',
               body=text, title='示例大学接收推免通知', retrieval_method='official_reader', text_truncated=False)
    evidence = [dict(evidence_id='e1', quote=first), dict(evidence_id='e2', quote=second)]
    citations = [dict(doc_id='d1', url=doc['url'], evidence_id=e['evidence_id']) for e in evidence]
    data = dict(cards=[dict(doc, read_text=text)], documents=[doc], answer_blocks=[dict(citations=citations)],
                synthesis_materials={'d1': dict(evidence=evidence)})
    assert cited_list(data) == (doc, section)
    for modified in [section, text.replace('3.', '4.'), text + '\n（三）申请材料\n', text.replace('申请表', '学号12345678')]:
        changed = dict(doc, body=modified)
        assert not cited_list(dict(data, documents=[changed], cards=[dict(changed, read_text=modified)]))
    evidence[1]['quote'] = '下一节。'
    assert not cited_list(data)
    evidence[1]['quote'] = second
    citations[0]['doc_id'] = 'unrelated'
    assert not cited_list(data)


def test_only_cited_and_visible_matching_snapshots_can_be_reused():
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/a.htm',
               body=POLICY, title='- 1 -', retrieval_method='official_reader', text_truncated=False)
    old = dict(scope=scope(), documents=[doc], cards=[dict(doc, read_text=POLICY)],
               answer_blocks=[dict(goal_id='g1', citations=[dict(doc_id='d1', url=doc['url'])])])
    goal = deepcopy(old['scope']['goals'][0])
    data = dict(application_topic='报名截止时间')
    assert previous_application_answer(old, ['d1'], goal, data)
    assert '计算机学院' in data['answer_blocks'][0]['text']
    assert data['cards'][0]['title'].endswith('工作方案')
    assert data['answer_blocks'][0]['citations'][0]['label'] == data['cards'][0]['title']
    assert data['documents'][0]['title'] == data['cards'][0]['title']
    assert '晚上 23:59' in data['answer_blocks'][0]['text']
    assert data['synthesis_materials']['d1']['evidence'][0]['quote'] == DEADLINE
    assert CONFIRM not in data['answer_blocks'][0]['text']
    assert not previous_application_answer(old, [], goal, data)
    assert not previous_application_answer(dict(old, answer_blocks=[]), ['d1'], goal, data)
    assert not previous_application_answer(old, ['d1'], dict(goal, time_range=field('2029')), data)
    assert not previous_application_answer(old, ['d1'], dict(goal, department=field('数学学院')), data)
    for change in [dict(body=POLICY+'新'), dict(text_truncated=True), dict(retrieval_method='official_index')]:
        assert not previous_application_answer(dict(old, documents=[dict(doc, **change)]), ['d1'], goal, data)


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['报名什么时候截止？', '只看前面通知，报名截止日期是什么时候？'])
async def test_followup_uses_same_original_without_searching_other_departments(tmp_path, question):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    original_model, original_execute = fixture.model, fixture.execute

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            return dict(action='ready', scope_patch={
                f'goals.g1.{k}': dict(field(v), source='turn:'+data['turn_id'])
                for k, v in dict(school='示例大学', platforms=['official'], content='推免报名材料').items()})
        return await original_model(stage, data, choice, schema)

    async def execute(*args, **kwargs):
        result = await original_execute(*args, **kwargs)
        source = result.blocks[0].sources[0]
        source.title = '示例大学计算机学院推免通知'
        source.read_text = POLICY
        source.retrieval_method = 'official_reader'
        return result

    fixture.model, fixture.execute = model, execute
    owner, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req = body(question='只查官网，示例大学推免报名材料')
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['answer_blocks']
        counts = len(fixture.searches), len(fixture.calls)
        follow = dict(body(req['task_id'], first['scope_version'], question),
                      displayed_turn_id=first['turn_id'], displayed_doc_ids=[first['cards'][0]['doc_id']])
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert result['state'] == 'completed'
        assert result['platform_status']['official'] == 'reused'
        assert result['cards'][0]['url'] == first['cards'][0]['url']
        assert '23:59' in result['answer_blocks'][0]['text'] and '14:00' not in result['answer_blocks'][0]['text']
        assert counts == (len(fixture.searches), len(fixture.calls))
        owner[0] = 'other'
        response = await client.get(f"/w/workflow/tasks/{req['task_id']}/turns/{follow['turn_id']}")
        assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize('question,body_text,date', [
    ('报名什么时候截止？', '示例大学2027年推免报名通知\n仅限博士生\n'
                      '考生须于2026年9月10日18:00前登录系统报名。\n硕士生时间另行通知。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间延长至9月12日。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间变更为9月12日18:00。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间提前两天至9月8日18:00。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间提前 2 天至9月8日18:00。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间提前 48 小时至9月8日18:00。', '9月10日'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将提交时间提前半小时至9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述截止时间提前 30 分钟，新的截止时间是9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述截止时间提前 30 分钟\n新的截止时间是9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述截止时间\n提前 30 分钟，即9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述材料递交的最后期限提前 30 分钟，即9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述截止\n时间提前 30 分钟，即9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年接收推免生通知\n材料提交截止时间为2026年9月10日18:00。\n'
                     '现将上述材料递交期限提前 30 分钟，即9月10日17:30。', '18:00'),
    ('最迟哪天提交？', '示例大学2027年推免章程\n“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
                     '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n（1）成绩单。\n'
                     '考生须在预报名截止前上传上述材料。\n9月21日开始注册。\n现将预报名时间提前至8月20日18时。', '8月22日'),
    ('最迟哪天提交？', '示例大学2027年推免章程\n“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
                     '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n（1）成绩单。\n'
                     '考生须在预报名截止前上传上述材料。\n9月21日开始注册。\n现将预报名时间提前两天至8月20日18时。', '8月22日'),
    ('最迟哪天提交？', '示例大学2027年推免章程\n“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
                     '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n（1）成绩单。\n'
                     '考生须在预报名截止前上传上述材料。\n9月21日开始注册。\n现将预报名时间提前 2 天至8月20日18时。', '8月22日'),
    ('最迟哪天提交？', '示例大学2027年推免章程\n“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
                     '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n（1）成绩单。\n'
                     '考生须在预报名截止前上传上述材料。\n9月21日开始注册。\n现将预报名时间提前 48 小时至8月20日18时。', '8月22日'),
])
async def test_followup_does_not_reuse_restricted_or_superseded_deadline(tmp_path, question, body_text, date):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    original_model, original_execute = fixture.model, fixture.execute

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            return dict(action='ready', scope_patch={
                f'goals.g1.{k}': dict(field(v), source='turn:'+data['turn_id'])
                for k, v in dict(school='示例大学', platforms=['official'], content='推免报名材料',
                                 time_range='2027年').items()})
        result = await original_model(stage, data, choice, schema)
        if stage == 'assess':
            for item in result['items']:
                item['time_value'] = '2027-01-01'
        return result

    async def execute(*args, **kwargs):
        result = await original_execute(*args, **kwargs)
        source = result.blocks[0].sources[0]
        source.title = '示例大学2027年接收推免生通知'
        source.read_text = body_text
        source.retrieval_method = 'official_reader'
        return result

    fixture.model, fixture.execute = model, execute
    owner, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req = body(question='只查官网，示例大学推免报名材料')
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['answer_blocks']
        follow = dict(body(req['task_id'], first['scope_version'], question),
                      displayed_turn_id=first['turn_id'], displayed_doc_ids=[first['cards'][0]['doc_id']])
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert result['state'] == 'completed'
        assert all(date not in block['text'] for block in result['answer_blocks']), result['answer_blocks']


@pytest.mark.asyncio
async def test_unmodified_checklist_window_reports_its_deadline(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    original_model, original_execute = fixture.model, fixture.execute
    body_text = ('示例大学2027年推免章程\n“示例大学推免预报名系统”开放报名时间为8月1日10时至8月22日18时。\n'
                 '申请人须按照学院预报名通知的要求通过系统上传以下材料：\n（1）成绩单。\n'
                 '考生须在预报名截止前上传上述材料。\n9月21日开始注册。')

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            return dict(action='ready', scope_patch={
                f'goals.g1.{k}': dict(field(v), source='turn:'+data['turn_id'])
                for k, v in dict(school='示例大学', platforms=['official'], content='推免报名材料',
                                 time_range='2027年').items()})
        result = await original_model(stage, data, choice, schema)
        if stage == 'assess':
            for item in result['items']:
                item['time_value'] = '2027-01-01'
        return result

    async def execute(*args, **kwargs):
        result = await original_execute(*args, **kwargs)
        source = result.blocks[0].sources[0]
        source.title = '示例大学2027年接收推免生通知'
        source.read_text = body_text
        source.retrieval_method = 'official_reader'
        return result

    fixture.model, fixture.execute = model, execute
    owner, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req = body(question='只查官网，示例大学推免报名材料')
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['answer_blocks']
        follow = dict(body(req['task_id'], first['scope_version'], '最迟哪天提交？'),
                      displayed_turn_id=first['turn_id'], displayed_doc_ids=[first['cards'][0]['doc_id']])
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert result['state'] == 'completed'
        assert any('8月22日' in block['text'] for block in result['answer_blocks']), result['answer_blocks']


@pytest.mark.asyncio
async def test_only_previous_notices_filters_hidden_documents_and_never_searches_elsewhere(tmp_path):
    fixture = Fixture()
    fixture.cache_sufficient, fixture.bodies = True, 2
    original_model = fixture.model
    seen = []

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            assert not data['scope_state']['goals']
            return dict(action='ready', scope_patch={
                f'goals.g1.{k}': dict(field(v), source='turn:'+data['turn_id'])
                for k, v in dict(school='示例大学', platforms=['official'], content='推免报名材料').items()})
        result = await original_model(stage, data, choice, schema)
        if stage == 'assess' and '前面通知' in data['question']:
            assert data['goal']['content']['value'] == '接收推免生报名截止时间'
            for item in result['items']:
                seen.append(item['doc_id'])
                item.update(decision='discard', contributions=[], evidence=[], satisfies_goal=False)
        return result

    async def no_retry(*args, **kwargs):
        raise AssertionError('A request scoped to previous notices must not trigger a web fallback')

    fixture.model = model
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req = body(question='只查官网，示例大学接收推免生报名材料')
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert len(first['cards']) == 2
        runtime.fallback_search = no_retry
        shown = [first['cards'][0]['doc_id']]
        count = len(fixture.searches)
        follow = dict(body(req['task_id'], first['scope_version'], '只看前面通知，报名什么时候截止？'),
                      displayed_turn_id=first['turn_id'], displayed_doc_ids=shown)
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert result['state'] == 'completed'
        assert seen == shown and not result['answer_blocks']
        assert len(fixture.searches) == count


@pytest.mark.asyncio
async def test_changing_university_runs_new_search_without_reusing_old_evidence(tmp_path):
    fixture = Fixture()
    fixture.bodies, fixture.cache_sufficient = 1, True
    original_model, original_execute = fixture.model, fixture.execute

    async def model(stage, data, choice, schema):
        if stage == 'interpret':
            assert not data['scope_state']['goals']
            return dict(action='ready', scope_patch={
                f'goals.g1.{k}': dict(field(v), source='turn:'+data['turn_id'])
                for k, v in dict(school='示例大学', platforms=['official'], content='推免报名材料',
                                 time_range='2027年').items()})
        result = await original_model(stage, data, choice, schema)
        if stage == 'assess':
            for item in result['items']:
                item['time_value'] = '2027-01-01'
        return result

    async def execute(payload, *args, **kwargs):
        result = await original_execute(payload, *args, **kwargs)
        source = result.blocks[0].sources[0]
        school = '江南大学' if '江南大学' in payload.query else '示例大学'
        source.title = school + '2027年接收推免报名材料通知'
        source.read_text = source.title + '\n申请者需提供成绩单和个人陈述。'
        source.url = 'https://yz.example.edu.cn/' + ('new' if school == '江南大学' else 'old')
        source.retrieval_method = 'official_reader'
        return result

    fixture.model, fixture.execute = model, execute
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req = body(question='只查官网，示例大学2027年推免报名材料')
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['answer_blocks']
        count = len(fixture.searches)
        follow = dict(body(req['task_id'], first['scope_version'], '换成江南大学呢？只看官网。'),
                      displayed_turn_id=first['turn_id'], displayed_doc_ids=[first['cards'][0]['doc_id']])
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert fixture.searches[count][1] == '江南大学 2027年 推免 报名材料'
        assert result['state'] == 'completed' and result['answer_blocks']
        assert {c['url'] for c in result['cards']} == {'https://yz.example.edu.cn/new'}
        assert result['answer_blocks'][0]['citations'][0]['url'].endswith('/new')
