"""A model's match flag must not turn a different college into the requested one."""

import pytest

from baoyan.modules.information_search.workflow_models import Assessment
from baoyan.modules.information_search.workflow_runtime import paragraphs, validate_assessment


def check(text, claims, *, department='材料学院', status='explicit', platform='wechat'):
    goal = dict(goal_id='g1', school=dict(value='示例大学', status='explicit'),
                department=dict(value=department, status=status))
    doc = dict(platform=platform, doc_id='d1', paragraphs=paragraphs(text), body=text)
    item = Assessment(
        goal_id='g1', doc_id='d1', decision='keep', hard_match=dict(school='match', department='match'),
        time_basis='unknown', source_type='repost', coverage='complete', satisfies_goal=True,
        evidence=[dict(evidence_id=p['paragraph_id'], paragraph_id=p['paragraph_id']) for p in doc['paragraphs']],
        contributions=[dict(text=claim, evidence_ids=ids) for claim, ids in claims],
    )
    return validate_assessment(item, doc, goal), item


@pytest.mark.parametrize('title', ['材料科学与工程学院', '先进材料学院', '材料 科学 与 工程 学院'])
def test_different_department_in_author_bio_outweighs_university_only_excerpt(title):
    text = f'示例大学张明副教授开展光伏预测研究。\n作者简介：张明，示例大学{title}副教授。'
    assert not check(text, [('张明开展光伏预测研究。', ['p1'])])[0]
    assert check(text, [('张明开展光伏预测研究。', ['p1'])], status='skipped')[0]
    assert check(text, [('张明开展光伏预测研究。', ['p1'])], platform='official')[0]


@pytest.mark.parametrize('text', [
    '示例大学材料学院张明教授与示例大学材料科学与工程学院王敏教授共同发表论文。',
    '张明，示例大学材料学院教授。\n共同作者来自示例大学光电学院。',
    '示例大学材料学院张明教授开展光伏研究。\n本文转载自示例大学材料科学与工程学院。',
    '张明教授在示例大学开展光伏研究。\n转载来源：示例大学物理学院。',
    '张明，材料学院教授。\n共同作者为示例大学物理学院王敏。',
    '示例大学材料学院张明教授与其他大学材料科学与工程学院联合开展研究。',
])
def test_valid_affiliation_survives_coauthor_or_repost(text):
    assert check(text, [('张明教授开展光伏研究。', ['p1'])], department='示例大学材料学院')[0]


def test_mixed_article_keeps_only_supported_teacher_and_references():
    text = '示例大学材料学院张明教授研究电池。\n示例大学材料科学与工程学院王敏教授研究催化。'
    ok, item = check(text, [('张明教授研究电池。', ['p1']), ('王敏教授研究催化。', ['p2'])])
    assert ok and not item.satisfies_goal
    assert [c.text for c in item.contributions] == ['张明教授研究电池。']
    assert [e.evidence_id for e in item.evidence] == ['p1']
    assert not check(text, [('王敏教授研究催化。', ['p2'])])[0]


@pytest.mark.parametrize('text', [
    '示例大学材料学院张明教授与示例大学化工学院王敏教授分别介绍课题。',
    '张明，示例大学材料学院教授。王敏，示例大学化工学院教授。',
])
def test_authors_in_same_paragraph_are_matched_by_name(text):
    ok, item = check(text, [('张明教授介绍课题。', ['p1']), ('王敏教授介绍课题。', ['p1'])])
    assert ok
    assert [c.text for c in item.contributions] == ['张明教授介绍课题。']
