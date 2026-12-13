"""A PDF's application checklist is not an individual applicant's eligibility condition."""

import pytest

from baoyan.modules.information_search.official_passages import displayable_excerpt, literal_summary

TITLE = '某大学工程学院 2027 年学术学位博士研究生 “申请-考核制”招生选拔实施细则'
QUERY = '某大学工程学院2027年博士研究生报名要求'
ASK = '申请材料有哪些？'
SPECIAL = '8．在读博士须于报考次年提交离校证明。'
MAIL = ('网上报名后，请将下列指定材料通过 EMS（恕不接受其他快递）在 2026 年 12 月 30 日前（含 12 月 30 日，\n'
        '以寄出邮戳为准）寄送到某大学工程学院，逾期不予考虑。')
LIST = ('（1）身份证复印件。 \n（2）应届硕士提交在读证明，已毕业者提交学位证复印件，复试时核对\n'
        '原件。 \n（3）个人研究计划，不少于800字。 \n（4）境外毕业生还需提供学历认证书。')
NOTES = '备注： \n（1）签名盖章务必完整； \n（2）必须通过 EMS 寄送申请材料。'
BODY = f"""一、报考条件
{SPECIAL}
二、报名安排
报名包括网上报名及纸质申请材料寄送两个环节。
（一）网上报名
报名时间另行通知。
（二）纸质申请材料寄送
寄送至本学院的材料：
{MAIL}邮寄地址：某地行政楼，某老师，电话000-12345678。
所有材料装入档案袋并在档案袋封面写上考生姓名、报考专业及报考导师姓名：
{LIST}
{NOTES}

材料真实性由考生本人负责。
三、材料审核
（1）复试人员请提交原件。
（2）复试另交面试报告。"""


def excerpt(body=BODY, query=QUERY, title=TITLE, question=ASK, truncated=False):
    return literal_summary(dict(title=title, read_text=body, text_truncated=truncated),
                           question, query + ' ' + question, SPECIAL, displayable_excerpt)


@pytest.mark.parametrize('ask', [ASK, '需要准备哪些材料？', '申请材料和提交截止时间是什么？'])
def test_mail_and_checklist_remain_separate_original_quotes(ask):
    result = excerpt(question=ask)
    assert result.split('\n…\n') == [MAIL, LIST + '\n' + NOTES]
    assert all(part in BODY for part in result.split('\n…\n'))
    assert not any(s in result for s in ('姓名', '电话', '老师', '地址', '离校证明', '面试报告'))


@pytest.mark.parametrize(('old', 'bad'), [
    ('（3）个人', '（5）个人'), ('（4）境外', '（3）境外'),
    ('（2）必须通过', '（4）必须通过'), ('800字。', '800字，'),
    ('（2）应届', '（2）联系人电话00012345678，应届'), ('（2）应届', '（2）姓名：某甲，应届'),
    ('（2）应届', '（2）邮箱private@example.org，应届'),
    ('（2）应届', '（2）准考证号：123456789，应届'),
    ('（2）应届', '（2）博士生拟录取名单，应届'),
    ('12 月 30 日前', '11 月 31 日前'), ('含 12 月 30 日', '含 12 月 29 日'),
    ('2026 年', '2023 年'), ('（二）纸质', '（三）纸质'),
    ('含 12 月 30 日', '含 2027 年 12 月 30 日'), ('所有材料装入', '仅限应届生。所有材料装入'),
    ('报名时间另行通知。', '报名延期。'), ('网上报名后', '仅限应届生网上报名后'),
    ('备注：', '备注缺失'), ('三、材料审核', '三、另一通知'),
    ('材料真实性', '（二）纸质申请材料寄送\n材料真实性'),
])
def test_bad_checklist_does_not_fall_back_to_an_individual_condition(old, bad):
    assert old in BODY
    assert excerpt(BODY.replace(old, bad, 1)) == ''


@pytest.mark.parametrize('restriction', ['2028年', '复试', '硕博连读', '专项', '定向', '直博', '在读博士', '面试', '专业学位', '非全日制', '同等学力'])
def test_other_track_or_later_stage_does_not_reuse_general_list(restriction):
    assert excerpt(query=QUERY + restriction) == ''


def test_truncation_and_other_sources_cannot_complete_a_list():
    assert not excerpt(truncated=True)
    assert not excerpt(title=TITLE + '补充通知')
    assert not excerpt(title=TITLE + '（专项）')
    assert not excerpt(title=TITLE.replace('学术学位', '专业学位'), query=QUERY + '学术学位')
    assert not excerpt(body=BODY.partition('二、报名安排')[0], truncated=True)
    assert not excerpt(body=BODY.replace('二、报名安排', '二、资格审核'))
