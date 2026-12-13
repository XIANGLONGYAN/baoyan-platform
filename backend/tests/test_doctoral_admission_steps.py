"""Group initial doctoral applications separately from a later interview checklist."""
import pytest

from baoyan.modules.information_search.admission_segments import admission_segments
from baoyan.modules.information_search.official_passages import displayable_excerpt, literal_summary

TITLE = '示例大学材料学院2027年博士研究生招生简章'
ASK = '示例大学材料学院博士研究生招生简章'
WINDOW = ('符合申请条件的申请人请于2026年10月31日10:00至11月30日24:00'
          '登录“示例大学博士网上报名系统”，提交报名信息，缴纳报名考试费。')
DELIVERY = '网上报名成功后，须在报名系统上提交电子版申请材料，并于12月2日前提交纸质版材料'
LIST = ('1．报考登记表。\n    2．学位证书复印件。\n    以同等学力身份报考的考生应提供学位证书。\n'
        '    3. 申请时附研究计划。\n    4. 报考定向就业的考生提交单位证明。')
BODY = f"""一、报考条件
申请人需具备以下基本条件。
二、报考流程
    （一）网上报名和缴费
    {WINDOW}具体时间见报名通知（https://grad.example.edu.cn/test）。
    （二）提交申请材料
    {DELIVERY}至：示例校区一号楼（联系人：某老师）。
    {LIST}
    （三）并非所有材料都可以后补。
三、综合考核
    请在复审时出示以下材料。
    1. 面试报到单。
    2. 身份证原件。"""


@pytest.mark.parametrize(('question', 'expected'), [
    (ASK, [WINDOW, DELIVERY]),
    ('什么时候报名？', [WINDOW, DELIVERY]),
    ('需要准备哪些材料？', [DELIVERY, LIST]),
    ('申请材料和报名截止时间分别是什么？', [WINDOW, DELIVERY, LIST]),
])
def test_initial_application_group_is_literal_and_complete(question, expected):
    source = dict(title=TITLE, read_text=BODY)
    summary = literal_summary(source, question, ASK + ' ' + question, '1．报考登记表。', displayable_excerpt)
    assert summary.split('\n…\n') == expected
    assert all(text in BODY for text in expected)
    assert all(word not in summary for word in ('https', '老师', '面试报到单'))


@pytest.mark.parametrize(('old', 'new'), [
    ('11月30日', '11月31日'), ('11月30日', '9月30日'), ('12月2日', '8月2日'),
    ('24:00', '24:31'), ('10月31日', '2月29日'), ('2026年', '2022年'),
    ('提交纸质版材料', '无需提交纸质版材料'), ('提交电子版', '特殊情况下提交电子版'),
    ('3. 申请', '7. 申请'), ('3. 申请', '申请'), ('4. 报考', '4. 学号12345678报考'),
    ('研究计划。', '研究计划，'), ('（三）', '（四）'), ('报考条件', '延期报考条件'),
])
def test_invalid_or_private_sections_do_not_leak_incomplete_checklists(old, new):
    assert old in BODY
    assert not admission_segments(TITLE, BODY.replace(old, new), '需要准备哪些材料？', ASK)


@pytest.mark.parametrize('topic', ['直博', '硕博连读', '专项', '定向', '应届', '报名条件', '复审', '2028年'])
def test_different_track_or_stage_does_not_borrow_the_general_checklist(topic):
    assert not admission_segments(TITLE, BODY, '需要准备哪些材料？', ASK + ' ' + topic)
