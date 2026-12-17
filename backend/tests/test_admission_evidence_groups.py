import pytest

from baoyan.modules.information_search import admission_documents as docs, workflow_model as model, workflow_runtime as runtime
from baoyan.modules.information_search.workflow_models import Assessments


def test_clock_colon_and_page_headers_do_not_separate_a_condition_from_its_deadline():
    text = ('1/4\n1/4\n示例大学推免\n工作实施细则\n一、申请材料\n2．\n收到通知的申请人，\n2/4\n请于 9 月 21 日 9:00 前'
            '\n3/4\n邮寄到学校。\n3．当日\n9 月 24 日 14:00 之前。\n4/4')
    assert docs._unwrap_rules(text).splitlines() == [
        '示例大学推免工作实施细则', '一、申请材料', '2．收到通知的申请人，请于 9 月 21 日 9:00 前邮寄到学校。', '3．当日9 月 24 日 14:00 之前。']



TITLE = '示例大学计算机学院2030年接收推荐免试研究生工作实施细则'
GOAL = {'goal_id': 'g1', 'stage': {'value': '推免'}}
FORM = '1．报名后须在预报名系统打印“示例大学接收推荐免试研究生申请表”，须加盖公章。'
MAIL = '2．申请人须提交申请材料和签名的承诺书。如接到复试通知，请于9月20日前寄（送）至学院，仅接受EMS或顺丰，以寄出时邮戳为准。'
REFERENCE = '3．申请直博者须提交两位教授的专家推荐信。申请硕士者无需提交专家推荐信。'
CHECKLIST = '示例大学2030年接收推免生申请材料清单\n1.申请表\n2.两封专家推荐信（申请直博者须提交）\n3.跨专业者须提交证明材料'
REGISTER = '1．8月3日至8月12日登录报名系统，选择“推免预报名”。'
BODY = '\n'.join([TITLE, '一、申请流程', REGISTER, '二、申请材料', FORM, MAIL, REFERENCE, '三、工作流程',
                  '复试时间：9月4日', '审核通知。', CHECKLIST])
QUESTION = '申请材料清单和提交截止时间分别是什么？'


def assess(question=QUESTION, body=BODY, title=TITLE, platform='official', overrides=None, count=1):
    doc = runtime.reading_view(dict(doc_id='d1', title=title, platform=platform, paragraphs=runtime.paragraphs(body)))
    doc.update(overrides or {})
    item = dict(doc_id='d1', goal_id='g1', decision='keep', hard_match={'stage': 'match'}, time_basis='unknown',
                source_type='official', coverage='complete', satisfies_goal=True, evidence=[], contributions=[])
    for i in range(count):
        eid = 'section-p6' if i == 0 else 'e' + str(i)
        item['evidence'].append(dict(evidence_id=eid, paragraph_id='p9' if len(doc['paragraphs']) >= 9 else 'p1'))
        item['contributions'].append(dict(evidence_ids=[eid], text='复试时间：9月4日' if count > 1 else '学院要求，学生须提交三封信。'))
    result = Assessments(items=[item])
    runtime.validate_batch(result, [doc], GOAL)
    model._filter_assessment_claims(result, dict(goal=GOAL, question=question, documents_with_paragraph_ids=[doc]))
    out = result.items[0]
    if out.decision == 'keep':
        assert runtime.validate_assessment(out, doc, GOAL)
        assert all(e.quote in body for e in out.evidence)
        assert not out.satisfies_goal or count > 1
    return out


def test_full_delivery_clauses_keep_separate_original_ids_even_without_an_attachment():
    body = BODY.split(CHECKLIST)[0]
    parts = runtime.paragraphs(body)
    assert [part['text'] for part in parts[4:7]] == [FORM, MAIL, REFERENCE]
    assert [part['paragraph_id'] for part in parts[4:7]] == ['p5', 'p6', 'p7']
    assert [e.quote for e in assess(body=body).evidence] == [MAIL, FORM, REFERENCE]
    assert runtime._application_section(body) == '\n'.join(['二、申请材料', FORM, MAIL, REFERENCE])


def test_application_delivery_conditions_and_limited_documents_survive_an_invalid_paraphrase():
    out = assess()
    assert [e.quote for e in out.evidence] == [MAIL, CHECKLIST, FORM, REFERENCE]
    assert [c.text for c in out.contributions] == [MAIL, CHECKLIST, FORM, REFERENCE]
    for e in out.evidence:
        assert model.filter_admission_text(e.quote, QUESTION, GOAL, [(TITLE, e.quote)]) == e.quote
    assert [e.quote for e in assess('推免报名与考核通知').evidence] == [REGISTER]


def test_capped_evidence_is_closed_and_existing_ids_do_not_collide():
    out = assess(count=12)
    assert len(out.evidence) == len(out.contributions) == len({e.evidence_id for e in out.evidence}) == 12
    assert out.evidence[0].evidence_id != 'section-p6'
    assert out.evidence[0].quote == MAIL and out.evidence[1].quote == CHECKLIST
    assert out.contributions[-1].text == '复试时间：9月4日'
    assert not out.satisfies_goal


@pytest.mark.parametrize('kwargs', [
    {'title': '示例大学2030年接收推免名单'}, {'title': TITLE.replace('推荐免试', '统考')}, {'platform': 'wechat'},
    {'title': TITLE + '（专项）'}, {'overrides': {'has_unread': True}}, {'question': '只问面试安排'},
    {'question': '改看考研申请材料清单'}, {'body': '一、其他事项\n' + MAIL},
])
def test_no_evidence_inferred_from_a_different_or_incomplete_track(kwargs):
    assert assess(**kwargs).decision == 'discard'


@pytest.mark.parametrize('wrong', [CHECKLIST.replace('2030', '2027'), CHECKLIST.replace('示例大学', '另一所大学'),
                                   CHECKLIST.replace('申请表', '姓名：学生甲')])
def test_no_adjacent_attachment_or_personal_document(wrong):
    assert [e.quote for e in assess(body=BODY.replace(CHECKLIST, wrong)).evidence] == [MAIL, FORM, REFERENCE]


def test_extra_condition_fake_quotes_and_other_programme_not_authorized():
    for claim, quote in [(FORM, FORM.replace('“', '').replace('”', '')), (FORM[:-1] + '，须提交五份。', FORM),
                         (REFERENCE.split('。')[0].replace('两位', '三位') + '。', REFERENCE), ('申请直博者须提交两位教授的专家推荐信。',
                           '如学院另行通知，申请直博者须提交两位教授的专家推荐信。')]:
        assert not model.filter_admission_text(claim, QUESTION, GOAL, [(TITLE, quote)])
    assert not model.filter_admission_text(FORM, QUESTION, GOAL, [('统考公告', FORM)])
    assert model.filter_admission_text(REFERENCE.replace('两位', '三位'), QUESTION, GOAL, [(TITLE, REFERENCE)]) == (
        '申请硕士者无需提交专家推荐信。')
    assert not model.filter_admission_text('请于9月20日前寄（送）至学院，仅接受EMS或顺丰，以寄出时邮戳为准。',
                                           QUESTION, GOAL, [(TITLE, MAIL)])
    assert not model.filter_admission_text('纸质材料截止8月12日。', QUESTION, GOAL, [(TITLE, REGISTER)])
