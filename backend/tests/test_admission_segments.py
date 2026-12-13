"""Only contiguous, bounded excerpts from the same verified admissions notice."""
import pytest

from baoyan.modules.information_search.admission_segments import admission_segments


TITLE = '某学院2027年推免招生通知'
REVIEW = ('二、综合考核\n（一）材料审核\n学院审核材料，择优确定进入下一轮考核的考生名单，在报名系统中公布审核结果。\n'
          '（二）面试\n面试以线下形式进行，具体安排另行通知。\n面试不合格者不得录取。')
APPLICATION = ('三、申请流程\n1.9月1日至9月4日，申请人可登录某校推免系统（[https://a.edu.cn/](https://a.edu.cn/)），'
               '申请并上传附件材料，上传附件材料后表示报名成功。\n'
               '2．待教育部开通“推免服务系统”（https://b.edu.cn/）后，所有申请我院，且通过我院考核并取得'
               '所在学校推免资格的考生须进行报名确认，否则申请无效。')
NAMING = '邮件主题为“申请材料+本科学校名称+姓名”，所有材料按顺序整理成一份PDF文件，文件命名为“申请材料+本科学校名称+姓名”。'
EMAIL_STEP = '二、资格审查\n完成网上申请的学生于9月5日前提交资格审查材料\n至电子邮箱admissions@example.org，' + NAMING
SCHEDULE = ('学院按学生报名先后组织两\n轮面试。\n第一轮面试时间：2026年9月12日；资格审核材料提交截止时间：9月7日。\n'
            '第二轮面试时间：2026年9月19日；资格审核材料提交截止时间：9月15日。')
CONDITIONS = ('一、报考条件\n1．考生学业水平必须符合下列条件之一：\n（1）应届毕业生。\n（2）已有相应学位者。\n'
              '2．英语水平达到以下条件之一：\n（1）达到甲级；\n（2）达到乙级且发表外文论文。\n备注：两项要求同时满足。')


def extract(body, question='推免考核', title=TITLE):
    parts = admission_segments(title, body, question, question)
    assert all(part in body for part in parts)
    return parts


def test_admission_review_prose_not_an_actual_list():
    assert extract(REVIEW + '\n三、咨询\n联系电话：000-11111111。') == [REVIEW]
    assert not extract(REVIEW.replace('考生名单，', '考生名单：张某，'))
    assert not extract(REVIEW.replace('学院审核', '张老师审核'))


@pytest.mark.parametrize('unsafe', ['电话：123-45678901', '姓名：某同学', '邮箱：someone@example.org', '某老师',
                                    '身份证号：000000000000000000', '考生编号：AB1234', 'https://a.edu.cn/'])
def test_never_leak_contact(unsafe):
    assert not extract(REVIEW.replace('学院审核', unsafe + '学院审核'))


def test_conditions_keep_every_alternative_and_exception():
    body = CONDITIONS + '\n二、报名安排\n另行通知。'
    assert extract(body, '考核条件') == [CONDITIONS]
    assert not extract(body.replace('2．英语', '3．英语'), '考核条件')
    assert not extract(CONDITIONS, '考核条件')


def test_application_retains_both_prerequisites():
    parts = extract(APPLICATION, '推免报名')
    assert len(parts) == 4 and '上传附件' in parts[1] and '教育部' in parts[2] and '取得' in parts[3]
    assert 'http' not in ''.join(parts)
    assert not extract(APPLICATION.replace('a.edu.cn', 'a.edu.cn（仅直博）'), '推免报名')
    assert not extract(APPLICATION.replace('取得所在学校推免资格', '已入选'), '推免报名')


def test_submission_template_not_personal_example_and_rounds_kept_together():
    assert extract(EMAIL_STEP, '推免报名') == ['完成网上申请的学生于9月5日前提交资格审查材料', NAMING]
    assert not extract(EMAIL_STEP.replace('姓名', '张某'), '推免报名')
    body = '四、面试安排\n' + SCHEDULE
    assert extract(body, '报名截止日期是什么？') == [SCHEDULE]
    assert not extract(body.replace('2026年', '2022年'), '报名截止日期是什么？')
    assert not extract(body.replace('9月7日', '13月31日'), '推免报名')
    assert not extract(body.partition('第二轮')[0], '推免报名')


@pytest.mark.parametrize('question', ['2026年考核安排', '去年的考核安排', '最新考核内容'])
def test_wrong_cohort_or_relative_date_is_not_resolved(question):
    assert not extract(REVIEW, question)


def test_historical_exam_keeps_scope_and_delivery_method():
    limit = '本院将在2024年开展预选拔，报名仅开放2025级硕博连读项目。'
    details = '2.复试考核内容包括研究基础。\n3.复试考核采用线上笔试+线下面试考核方式。\n笔试时间：9月，面试另行通知。'
    body = '一、预选拔活动简介\n' + limit + '\n三、预选拔复试实施细则\n' + details
    assert extract(body, '预选拔面试通知', '2025年推免招生通知（历史通知）') == [limit, details]
    assert not extract(body + '\n后续安排将延期。', '预选拔面试通知', '2025年推免招生通知（历史通知）')

    assert not extract(body.replace(limit, '预选拔仅限特殊项目。'), '预选拔面试通知', '2025年推免招生通知（历史通知）')


def test_multiple_competing_sections_do_not_merge():
    assert not extract(REVIEW + '\n' + REVIEW.replace('线下形式', '线上形式'))


CHECKLIST = ('申请人应提交以下书面申请材料：\n1. 《某学院2027年推荐免试研究生申请表》。\n'
             '2.两位专家的推荐信（需亲笔签名）。\n3.在读证明。\n'
             '请将以上材料按照1-3项顺序整理成一个PDF文件（不超过10M）上传报名系统。')


def test_materials_question_returns_one_complete_numbered_group_not_registration():
    body = APPLICATION.replace('1.9月', '1. 9月') + '\n（二）申请材料\n' + CHECKLIST + '\n四、其他事项\n电话：12345678'
    assert extract(body, '报名材料有哪些？') == [CHECKLIST]
    both = extract(body, '推免报名时间和申请材料是什么？')
    assert both == [*extract(APPLICATION, '推免报名'), CHECKLIST]
    assert not extract(body, '推免报名材料有哪些？', '2026年推免招生通知')


@pytest.mark.parametrize('bad', ['2.延期后改为三封。', '2.2026年推免表。', '2.电话：010-11111111。',
                                 '2.报名号：000012345。', '4.请提交成绩单。', '2.扫描指定二维码：https://example.org/',
                                 '2.统考申请人填写成绩。', '2.姓名：张某。', '2.另有以下规定：'])
def test_full_list_declines_incomplete_mixed_or_private_content(bad):
    body = '二、申请程序\n（二）申请材料\n' + CHECKLIST.replace('2.两位专家的推荐信（需亲笔签名）。', bad)
    assert not extract(body, '推免报名材料有哪些？')


def test_checklist_rejects_ambiguous_numbering_limits_and_invalid_calendar_dates():
    body = '二、申请程序\n（二）申请材料\n' + CHECKLIST
    for invalid in (body.replace('1-3项', '1-4项'), body.partition('请将')[0], body + '\n' + CHECKLIST,
                    body + '\n4.需要另附一封推荐信。', body.replace('在读证明。', '2月30日前的在读证明。')):
        assert not extract(invalid, '报名材料有哪些？')
    assert not extract(APPLICATION.replace('9月4日', '9月31日'), '推免报名')
    assert not extract('四、面试安排\n' + SCHEDULE.replace('9月12日', '2月29日'), '推免报名')
    leap = SCHEDULE.replace('2026年9月12日', '2028年2月29日').replace('2026年9月19日', '2028年3月8日')
    assert extract('四、面试安排\n' + leap, '推免报名', '2029年推免通知') == [leap]
