import pytest

from baoyan.modules.information_search.workflow_source_recovery import _excerpt


APPLICATION = '申请时间：2026 年9 月15 日前，通过“示例大学推免\n生 服 务 系 统 ” 进 行 网 上 报 名 。'
COURSES = ('表：2027年硕士研究生招生专业列表（含推免）\n专业代码\n招生专业\n学位类别\n招生领域\n学习方式\n'
           '080000\n材料与化工\n专业学位\n\xa0\xa0\n材料工程\n\xa0\n全日制\n'
           '最终以我校研究生招生网2027年招生简章及专业目录为准。')


def test_keep_online_registration_date_separate_from_later_document_submission():
    source = dict(title='材料学院接收推免生通知',
                  read_text='五、报名要求\n' + APPLICATION + ' 报 名 网 址 ：\nhttps://example.edu.cn/\n'
                            '完成网上申请的学生于9 月20 日前提交资格审查材料。')
    question = '示例大学 材料科学与工程学院 推免报名'
    assert _excerpt(source, question) == APPLICATION
    assert _excerpt(source, '报名截止日期是什么？', question) == APPLICATION
    assert '9 月20 日' in _excerpt(source, '提交材料截止日期', question)


@pytest.mark.parametrize('suffix', ['仅限直博生', '统考考生', '专项', '1.其他事项', '取消', '更正'])
def test_never_join_a_date_with_another_applicant_group_or_clause(suffix):
    text = APPLICATION.replace('\n', '\n' + suffix)
    assert not _excerpt(dict(title='推免生报名通知', read_text=text, excerpt=text.splitlines()[0]), '推免报名')


def test_professional_programme_change_preserves_original_columns_and_qualification():
    source = dict(title='材料学院关于硕士研究生招生学科专业调整的公告',
                  read_text='根据学校的工作安排，现公告如下。\n' + COURSES + '\n学院办公室')
    assert _excerpt(source, '示例大学 材料科学与工程学院 招生通知') == COURSES
    assert not _excerpt(source, '申请材料清单')
    assert not _excerpt({**source, 'read_text': COURSES.split('最终')[0]}, '招生专业调整')
    assert not _excerpt({**source, 'read_text': COURSES.replace('全日制', '全日制\n李同学')}, '招生专业调整')
