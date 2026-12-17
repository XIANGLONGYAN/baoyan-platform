import pytest
from pydantic import BaseModel

from baoyan.modules.information_search.workflow_models import Evidence, Contribution
from baoyan.modules.information_search.workflow_runtime import official_event_year, validate_assessment
from baoyan.modules.information_search.workflow_runtime import official_exam_scope


@pytest.mark.parametrize('previous,follow,expected', [
    ('查2027年推免', '只看官网，换成上一年。', '只看官网，换成2026年。'),
    ('2026年公告', '改查下一年', '改查2027年'),
    ('2026年和2027年', '换成上一年', '换成上一年'),
    ('2026-2027年', '换成上一年', '换成上一年'),
    ('2027年', '换成上一年，对比今年', '换成上一年，对比今年'),
    ('2027年', '不要换成上一年', '不要换成上一年'),
])
def test_relative_notice_year(previous, follow, expected):
    from baoyan.modules.information_search.workflow_runtime import resolve_relative_year
    assert resolve_relative_year(follow, previous) == expected


@pytest.mark.parametrize('prior,expected', [
    ('2026年', '改查2027年'), ('2026', '改查2027年'),
    ('2025年至2026年', '改查下一年'), ('', '改查下一年'),
])
def test_chain_relative_notice_year(prior, expected):
    from baoyan.modules.information_search.workflow_runtime import resolve_relative_year
    assert resolve_relative_year('改查下一年', '只看官网，换成上一年。', prior) == expected
    assert resolve_relative_year('改查下一年', '对比今年和上一年', prior) == '改查下一年'


def test_official_exam_scope_preserves_constraints():
    goal = dict(content=dict(status='explicit', value='2027年推免复试考核内容和面试经验'),
                school=dict(value='西安交通大学'), time_range=dict(value='2027年'))
    focused = official_exam_scope(goal, '复试考核内容和面试经验有哪些？')
    assert focused['content']['value'] == '2027年推免复试考核内容'
    assert goal['content']['value'].endswith('和面试经验')
    assert focused['school'] == goal['school'] and focused['time_range'] == goal['time_range']
    assert official_exam_scope(goal, '只要面试经验') is None
    assert official_exam_scope(goal, '不要复试考核内容，只问面试经验') is None
    goal['content']['value'] = ['2027年推免复试考核内容', '面试经验']
    assert official_exam_scope(goal, '复试考核内容和面试经验有哪些？') == focused
from baoyan.modules.information_search.workflow_runtime import exemption_terms, preserve_exam_requirements, prior_official_reference


class Selection(BaseModel):
    decision: str = 'keep'
    evidence: list[Evidence]
    contributions: list[Contribution]


@pytest.mark.parametrize('case', ['matched', 'dated', 'published', 'substantive', 'wrong_title', 'mixed', 'social', 'wrong_year'])
def test_official_event_year_needs_same_notice_evidence(case):
    from baoyan.modules.information_search.workflow_models import Assessment
    intro = '为做好2027年推荐免试研究生接收工作，制定本细则。'
    if case == 'mixed':
        intro += '另附2026年安排。'
    doc = dict(doc_id='d', goal_id='g', platform='zhihu' if case == 'social' else 'official',
               title='2026年招收推免生' if case == 'wrong_title' else '2027年招收推免生',
               paragraphs=[dict(paragraph_id='p1', text=intro), dict(paragraph_id='p2', text='线上复试')])
    if case in ('published', 'substantive'):
        header = '发布时间：2026-09-08' + (' 2026年推免补录' if case == 'substantive' else '')
        doc['paragraphs'].insert(0, dict(paragraph_id='p0', text=header))
    goal = dict(goal_id='g', time_range=dict(status='explicit', value='2027年'))
    item = Assessment(doc_id='d', goal_id='g', decision='keep', time_basis='event',
                      time_value='2026' if case == 'wrong_year' else '2027', hard_match={},
                      source_type='official', coverage='partial',
                      evidence=[Evidence(evidence_id='e1', paragraph_id='p2', quote='线上复试')],
                      contributions=[Contribution(text='线上复试', evidence_ids=['e1'])])
    if case == 'dated':
        item.time_value = '2027年推免招生（细则落款2026年9月4日）'
    assert not validate_assessment(item, doc, goal)
    enriched = official_event_year(doc, item)
    assert validate_assessment(enriched, doc, goal) == (case in ('matched', 'dated', 'published'))
    if case == 'published':
        assert enriched.evidence[-1].paragraph_id == 'p1'
        for label in ('细则发布', '发布时间', '考试日期'):
            enriched.time_value = f'2027年推免招生（{label}2026-09-08）'
            assert validate_assessment(enriched, doc, goal) == (label != '考试日期')
    assert len(item.evidence) == 1


@pytest.mark.parametrize('adjacent', [True, False])
@pytest.mark.parametrize('question,include', [
    ('谁无需参加复试？还需要综合素质测试吗？', True),
    ('2027年推免复试考核内容有哪些？', True),
    ('只问报名时间，不问复试内容', False),
    ('综合素质测试几点开始？', False),
])
def test_exemption_keeps_other_evidence(adjacent, question, include):
    test = '报名者均须参加综合素质测试。'
    doc = dict(platform='official', paragraphs=[
        dict(paragraph_id='p1', text='已交流者无需参加复试。'),
        dict(paragraph_id='p2', text=test)])
    if not adjacent:
        doc['paragraphs'].insert(1, dict(paragraph_id='x', text='其他规定'))
    item = Selection(evidence=[Evidence(evidence_id='e1', paragraph_id='p2', quote=test)],
                     contributions=[Contribution(text=test, evidence_ids=['e1'])])
    selected = exemption_terms(question, doc, item)
    assert selected.evidence[0] == item.evidence[0]
    assert len(selected.evidence) == 1 + (adjacent and include)
    if adjacent and include:
        assert selected.contributions[-1].evidence_ids == ['e2']

@pytest.mark.parametrize('key,old,new,reuse', [
    ('department', '材料学院', '化学学院', False),
    ('department', '', '化学学院', False),
    ('time_range', '2027年', '2026年', False),
    ('time_range', '2027年', '2027', True),
    ('time_range', '近三年', '2027年', False),
])
def test_prior_notice_scope(key, old, new, reuse):
    card = dict(doc_id='a', goal_id='g', platform='official', url='https://example.edu.cn/notice')
    prior = {'goal_id': 'g', key: dict(status='explicit', value=old)}
    goal = {'goal_id': 'g', key: dict(status='explicit', value=new)}
    previous = dict(cards=[card], documents=[card], scope=dict(goals=[prior]))
    assert prior_official_reference(previous, goal, ['a']) == (card if reuse else None)


@pytest.mark.parametrize('case', ['same', 'different', 'multiple', 'url', 'shown'])
def test_prior_official_reference(case):
    card = dict(doc_id='a', goal_id='g', platform='official', url='https://example.edu.cn/2027')
    doc = dict(card, body='复试细则')
    goal = dict(goal_id='g', school=dict(status='explicit', value='西安交通大学'))
    previous = dict(cards=[card], documents=[doc], scope=dict(goals=[goal]))
    if case == 'different':
        goal = dict(goal, school=dict(status='explicit', value='上海交通大学'))
    if case in ('multiple', 'shown'):
        previous['cards'].append(dict(card, doc_id='b', url='https://example.edu.cn/2026'))
    if case == 'url':
        doc['url'] = 'https://example.edu.cn/2026'
    result = prior_official_reference(previous, goal, ['a'] if case == 'shown' else [])
    assert result == (doc if case in ('same', 'shown') else None)


@pytest.mark.parametrize('case', ['both', 'partial', 'covered', 'equivalent', 'excerpt', 'other', 'social'])
def test_missing_exam_requirements(case):
    mode = '（3）学院安排线上复试，前期参加过系室深度交流的学生无需参加复试；'
    test = '（4）凡报名的推免生，均须参加综合素质测试，具体安排详见附件；'
    doc = dict(platform='zhihu' if case == 'social' else 'official', doc_id='d', goal_id='g',
               url='https://example.edu.cn/', title='细则', body=mode + '\n' + test)
    material = dict(evidence=[dict(evidence_id=str(i), quote=q) for i, q in enumerate((mode, test))])
    if case == 'excerpt':
        doc['body'] = '旧版：' + mode + '\n旧版：' + test
    blocks = [dict(goal_id='g', text={'covered': mode + test, 'partial': mode}.get(case, '报名要求'))]
    if case == 'equivalent':
        blocks[0]['text'] = '复试采用线上形式，前期参加过系室深度交流的学生无需参加复试。' + test
    preserve_exam_requirements('复试时间' if case == 'other' else '复试考核内容和面试经验', doc, material, blocks)
    if case in ('both', 'partial'):
        assert '综合素质测试' in blocks[0]['text']
        assert ('无需参加复试' in blocks[0]['text']) == (case == 'both')
        assert [c['evidence_id'] for c in blocks[0]['citations']] == (['0', '1'] if case == 'both' else ['1'])
    else:
        assert len(blocks) == 1
