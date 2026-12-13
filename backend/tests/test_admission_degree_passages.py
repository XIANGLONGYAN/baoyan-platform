"""The offline reader should quote the whole applicable group or link to the original."""
import pytest

from baoyan.modules.information_search.admission_segments import degree_passage, special_registration
from baoyan.modules.information_search.official_passages import displayable_excerpt, literal_summary

TITLE = '示例大学材料学院2027年博士生招生简章'
ASK = '报考条件是什么？'
GROUP = ('三、报考条件\n除学校要求外，还须符合下列条件：\n'
         '（一）外语水平须符合以下条件之一：\n1. 通过本校规定的英语测试。\n2. 提交等效的课程证明。\n'
         '以上证明须在2024年及以后取得。\n（二）学术能力须符合以下条件之一：\n'
         '1. 有相关的科研经历。\n2. 取得与申请方向相关的研究成果。')
RULE = GROUP + '\n四、报名安排\n申请人须于规定时间登录系统报名。'
SPECIAL = '示例大学2027年少数民族高层次骨干人才计划博士研究生招生报考须知'
TIME = '报名时间为2026年11月5日0:00-12月12日17:00。由于审核考生资格需要时间，请考生预留足够时间。'
WINDOW = '三、报名\n考生即日起可通过指定平台（https://example.edu.cn/）申请。' + TIME + '报名时须提交证明材料。\n四、录取\n'


def test_groups_and_alternative_routes_survive():
    assert degree_passage(TITLE, RULE, ASK, TITLE) == GROUP
    assert degree_passage(TITLE, RULE, '报名时间', TITLE) is None
    assert degree_passage(TITLE, RULE, ASK, TITLE.replace('2027', '2029')) == ''
    assert literal_summary(dict(title=TITLE, read_text=RULE), ASK, TITLE, '1. 有相关的科研经历。',
                           displayable_excerpt) == GROUP


@pytest.mark.parametrize(('needle', 'replacement'), [
    ('（二）', '（三）'), ('2. 取得', '3. 取得'), ('1. 有相关', '2. 有相关'), ('四、报名安排', '报名安排'),
    ('提交等效', '考生编号：01234567，提交等效'), ('取得与申请方向相关的研究成果。', '取得以下条件：'),
    ('本校规定', '本校（原定9月6日）'), ('科研经历', '科研经历（包括研究方向'),
    ('研究成果。', '研究成果。\n三、报考条件\n1.其他条件。'), ('课程证明', '课程证明 https://example.edu.cn'),
])
def test_a_broken_or_revised_list_cannot_degrade_to_a_single_option(needle, replacement):
    body = RULE.replace(needle, replacement)
    assert body != RULE
    assert literal_summary(dict(title=TITLE, read_text=body), ASK, TITLE, '1. 有相关的科研经历。',
                           displayable_excerpt) == ''


def test_general_exam_block_and_professional_only_conditions_are_not_mixed():
    first = ('三、报考条件\n（一）报名参加全国硕士研究生招生考试的人员，须符合下列条件：\n'
             '1. 须符合通用健康要求。\n2. 须符合下列条件之一：\n（1）持本校规定的有效证明。\n'
             '（2）持有关部门出具的等效证明。\n3. 被给予暂停参加国家教育考试处理且在停考期的，不得报考。')
    body = first + '\n（二）专业学位的考生还需满足下列条件：\n' + '1.按专业提交相关材料。\n' * 92 + '2.另有要求。\n四、报名\n'
    title = '示例大学2027年硕士研究生招生章程'
    assert degree_passage(title, body, ASK, title) == first
    assert degree_passage(title, body, ASK, title + '专业学位') == ''
    assert degree_passage(title, body.replace('（2）', '（3）'), ASK, title) == ''


def test_general_prospectus_keeps_enrolment_modes_not_just_the_heading():
    title = '示例大学2027年普通招考博士研究生招生办法'
    overview = '二、招生方式和招生类型\n学术博士接收全日制非定向考生。\n专业博士限非全日制。'
    assert degree_passage(title, overview + '\n三、学制\n', title, title) == overview


@pytest.mark.parametrize(('original', 'new'), [
    ('11月5', '11月31'), ('11月5', '12月20'), ('17:00', '25:01'), ('2026', '2024'),
    ('四、录取', '四.录取'), ('报名时须', '报名时间另有延长，报名时须'),
    ('报名时须', '另一批次报名时间为12月1日，报名时须'),
    ('报名时须', '延长报名时须'), ('录取', '录取\n五、报名\n另行说明。'),
])
def test_irregular_dates_are_not_repaired_by_guessing(original, new):
    assert special_registration(SPECIAL, WINDOW.replace(original, new), '什么时候报名', SPECIAL) == ''


def test_preserves_complete_deadline_and_caveat_without_quoting_external_links():
    assert special_registration(SPECIAL, WINDOW, '报名截止什么时候？', SPECIAL) == TIME
    assert special_registration(SPECIAL, WINDOW, '报考条件', SPECIAL) is None
    assert special_registration(SPECIAL, WINDOW, '报名时间', '博士研究生招生') is None
    assert special_registration(SPECIAL, WINDOW, '报名时间', SPECIAL.replace('2027', '2028')) == ''
    assert literal_summary(dict(title=SPECIAL, read_text=WINDOW), '报名时间', SPECIAL,
                           '报名时须提交证明材料。', displayable_excerpt) == TIME
