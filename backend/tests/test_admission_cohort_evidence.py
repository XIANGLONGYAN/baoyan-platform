"""The year of entry may support intake rules, but does not date an event."""
import pytest

from baoyan.modules.information_search.workflow_models import Assessment
from baoyan.modules.information_search.workflow_runtime import validate_assessment


def field(value):
    return dict(value=value, status='explicit', source='turn:prior')


def accepts(*, title='示例大学外语学院2027级接收推荐免试攻读研究生细则',
            quote='做好2027级推免生接收工作。', content='2027年接收推免生的申请条件',
            period='2027年', time='2027', source='official', platform='official',
            time_match='match', method='official_reader', focus='', truncated=False):
    goal = dict(goal_id='g1', school=field('示例大学'), content=field(content),
                time_range=field(period), focus=field(focus))
    doc = dict(doc_id='d1', platform=platform, retrieval_method=method, title=title,
               text_truncated=truncated, paragraphs=[dict(paragraph_id='p1', text=quote),
                                                   dict(paragraph_id='p2', text='应取得推免资格。')])
    assessment = Assessment(
        doc_id='d1', goal_id='g1', decision='keep', source_type=source,
        coverage='truncated' if truncated else 'complete', time_basis='event', time_value=time,
        hard_match=dict(school='match', time=time_match, content='match'),
        evidence=[dict(evidence_id='e1', paragraph_id='p1'), dict(evidence_id='e2', paragraph_id='p2')],
        contributions=[dict(text='应取得推免资格。', evidence_ids=['e1', 'e2'])])
    return validate_assessment(assessment, doc, goal)


def test_eligibility_identifies_the_admission_cohort_in_title_and_body():
    assert accepts()
    assert accepts(title='示例大学接收2027级推荐免试研究生工作办法', time='2027级', method='browser')
    assert accepts(quote='2027 级 接收推荐免试研究生细则。', content='推免报名条件')


@pytest.mark.parametrize('change', [
    dict(title='示例大学2027级学生推免加分细则'), dict(title='其他大学2027级接收推荐免试研究生细则'),
    dict(title='示例大学2026级接收推荐免试研究生细则'), dict(title='示例大学2027级接收推免生名单'),
    dict(title='示例大学2027级接收推免生及2026级考核'), dict(quote='接收2026级推免生。'),
    dict(quote='仅限2027级本科生。'), dict(quote='应取得推免资格。'), dict(content='推免报名截止时间'),
    dict(content='推免复试日期'), dict(content='2026年接收推免生的申请条件'), dict(focus='面试时间'),
    dict(period='2027-01-01到2027-05-01'), dict(period='2028年'), dict(time='2027-03-15'),
    dict(time_match='unknown'), dict(source='personal_experience'), dict(platform='zhihu'),
    dict(method='official_index'), dict(truncated=True),
])
def test_cohort_alone_cannot_date_events_or_override_scope(change):
    assert not accepts(**change)
