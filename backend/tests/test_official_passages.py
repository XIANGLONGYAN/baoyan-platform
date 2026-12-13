import pytest

from baoyan.modules.information_search.official_passages import (
    FOCUSED, joint_research, literal_summary, newest_intake,
)
from baoyan.modules.information_search.workflow_source_recovery import _displayable


def summary(title, text, question, primary='', **overrides):
    source = dict(title=title, read_text=text, **overrides)
    result = literal_summary(source, question, question, primary, _displayable)
    assert all(part in text and _displayable(part) for part in result.split('\n…\n'))
    return result


def test_checklist_includes_conditional_items_and_preserves_deadline():
    materials = ('示例大学2027年接收推免生申请材料清单\n1.申请表\n2.身份证复印件\n'
                 '3.推荐信两封（申请直博者须提交）\n4.跨专业证明材料（跨专业申请者须提供）')
    primary = '收到复试通知后须于9月10日前邮寄材料。'
    question = '推免申请材料清单和截止时间'
    for text in (materials, materials.replace('1.', '（1）').replace('2.', '（2）')):
        result = summary('推免报名通知', primary + '\n' + text, question, primary)
        assert result.split('\n…\n') == [text, primary]
    for bad in (materials.replace('2.', '5.'), materials.replace('2.身份证复印件', '2.姓名：小张，考生编号1234'),
                materials.replace('2.', '2.sam@example.com'), materials.replace('2.', '2.统考报名要求')):
        assert not summary('推免报名通知', bad, question)
    assert not summary('推免报名通知', materials, question, text_truncated=True)


def test_keep_distinct_batches_and_conditions_together():
    primary = '我校2027年博士招生分为两批次报名。'
    passage = primary + '\n第一批次：2026年12月10日至12月30日；\n第二批次：2027年3月至5月，仅限首批剩余名额及国家专项。'
    assert summary('2027年博士招生简章', passage, '什么时候报名', primary) == passage
    assert summary('2027年博士招生简章', primary + '\n第一批次：2026年12月15日', '什么时候报名', primary) == primary


def test_two_steps_share_date_but_not_address():
    first = '报名时间：2026年9月15日前完成网上报名。'
    second = '完成网上申请的学生于9月15日前提交资格审查材料'
    text = first + '\n五、材料\n' + second + '\n至电子邮箱邮箱名@example.cn。'
    assert summary('推免报名通知', text, '报名截止日期', first) == first + '\n…\n' + second
    assert summary('推免报名通知', text.replace(second, second.replace('15', '17')), '报名截止日期', first) == first


def test_exam_contents_do_not_include_special_supplemental_exam():
    head = '报名截止9月1日。'
    exam = '复试时间：9月4日至9月6日\n复试具体要求：\n（1）复试内容：综合口试、实践操作。'
    text = head + '\n' + exam + '\n跨专业申请同学另须笔试。'
    assert summary('推免报名通知', text, '推免报名和考核', head) == head + '\n…\n' + exam


def test_followup_requests_research_details_instead_of_intro():
    intro = '研究方向如下，本课题组致力于人工智能与新能源研究。'
    details = '具体研究方向如下：\n1. 机器学习算法研究\n2. 电池材料设计\n3. 机器学习势'
    text = intro + details + '\n每年招收研究生，欢迎来函。'
    assert summary('示例导师', text, '详细的研究方向', intro) == details
    assert summary('示例导师', text, '这位导师的简介', intro) == intro
    assert summary('示例导师', text.replace('机器学习势', '邮件 a@site.cn'), '详细的研究方向', intro) == intro


@pytest.mark.parametrize('other', ['并未涉及', '不包括', '。方向二：', '；', '\n'])
def test_specific_intersection_requires_one_direct_statement(other):
    focus = FOCUSED.fullmatch('有没有用机器学习做催化剂设计的老师？')
    line = '方向四：发展机器学习算法辅助催化剂和药物结构设计。'
    assert joint_research('方向一：有机合成；' + line, focus) == line
    assert not joint_research('实验室使用机器学习模型' + other + '催化剂设计。', focus)


def test_do_not_mix_intakes_or_narrow_a_historical_request():
    cards = [dict(title='材料学院2027年招生专业调整公告', doc_id='one'),
             dict(title='材料学院2026年招生考试复试资格核验材料', doc_id='two')]
    assert newest_intake(cards, '材料学院研究生招生 申请材料有哪些') == cards[:1]
    assert newest_intake(cards, '材料学院历年招生') == cards
    assert newest_intake(cards, '2027年和2026年招生对比') == cards
    assert newest_intake(cards, '材料学院导师推荐') == cards
