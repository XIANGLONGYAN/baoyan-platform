import pytest

from baoyan.modules.information_search.workflow_models import Assessment
from baoyan.modules.information_search.workflow_runtime import confirmation_terms, validate_assessment


@pytest.mark.parametrize('case', ['both', 'single', 'other', 'unofficial', 'ambiguous'])
def test_confirmation_windows(case):
    question = '复试通知多久确认，逾期会怎样？'
    lines = ['2027年推免细则', '1.学校推免服务系统报名',
             '复试通知发出后36小时内确认，否则视为放弃；',
             '预接收通知发出后8小时内确认，否则视为放弃；',
             '2.全国推免管理服务系统报名',
             '复试通知发出后6小时内确认，逾期视为放弃复试资格；']
    if case == 'single':
        lines.pop()
    if case == 'ambiguous':
        lines.append(lines[-1])
    if case == 'other':
        question = '拟录取通知多久确认？'
    doc = dict(doc_id='d', platform='wechat' if case == 'unofficial' else 'official',
               paragraphs=[dict(paragraph_id=str(n), text=t) for n,t in enumerate(lines)])
    goal = dict(goal_id='g', time_range=dict(value='2027年', status='explicit'))
    item = Assessment(doc_id='d', goal_id='g', decision='keep', hard_match={},
                      time_basis='event', time_value='2027年', source_type='official', coverage='complete',
                      evidence=[dict(evidence_id='e1', paragraph_id='0', quote=lines[0])],
                      contributions=[dict(text=lines[0], evidence_ids=['e1'])])
    result = confirmation_terms(question, doc, item)
    if case != 'both':
        assert result is item
        return
    assert validate_assessment(result, doc, goal)
    assert [e.paragraph_id for e in result.evidence] == ['1','2','4','5','0']
    assert '36小时' in result.contributions[0].text and '6小时' in result.contributions[1].text
    for system, ids in [('全国推免管理服务系统', ['4', '5', '0']), ('校内系统', ['1', '2', '0'])]:
        selected = confirmation_terms('只看'+system+'，'+question, doc, item)
        assert validate_assessment(selected, doc, goal)
        assert [e.paragraph_id for e in selected.evidence] == ids
        assert len(selected.contributions) == 1
