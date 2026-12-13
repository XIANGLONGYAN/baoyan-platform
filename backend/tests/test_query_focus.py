"""Exact school-scoped research questions on the model-unavailable path."""

import pytest

from baoyan.modules.information_search.faculty_intersection import requested
from baoyan.modules.information_search.official_passages import joint_research, research_focus
from test_workflow_source_recovery import setup, request


def teacher(name, text):
    return dict(platform='official', title=name + '-厦门大学能源学院',
                url='https://energy.xmu.edu.cn/info/1111/' + str(ord(name[0])) + '.htm',
                read_status='readable', read_text=name + '\n研究方向\n' + text, retrieval_method='official_reader')


@pytest.mark.parametrize('question,method,subject', [
    ('有没有 AI+电化学相关的？', 'AI', '电化学'),
    ('有没有用人工智能研究电化学的老师？', '人工智能', '电化学'),
    ('有没有机器学习做电催化相关的老师？', '机器学习', '电催化'),
    ('人工智能用于低维磁性材料的老师', '人工智能', '低维磁性材料'),
    ('导师推荐 请问是否有做机器学习辅助催化剂设计的导师？', '机器学习', '催化剂设计'),
])
def test_consistent_fields(question, method, subject):
    assert research_focus(question).groups() == (method, subject)


@pytest.mark.parametrize('evidence', [
    '一项研究使用机器学习，另一项研究电催化。',
    '机器学习相关工作尚无成果。另在电催化领域开展研究。',
    '研究方向列为机器学习、电催化、能源转换。',
    '尚未开展机器学习辅助电催化工作。',
    '机器学习辅助电催化的研究与本课题无关。',
    '仅开发人工智能用于电催化的通用工具。',
])
def test_different_activities_and_method_mismatch(evidence):
    assert not joint_research(evidence, research_focus('有没有机器学习做电催化相关的老师？'))


def test_profile_route_requires_actual_institution_and_both_subject_fields():
    base = '浙江大学 化工学院 导师推荐 请问是否有做机器学习辅助催化剂设计的导师？'
    assert requested(base)
    assert requested('浙江大学 化工学院 导师 机器学习 催化剂设计')
    assert not research_focus('机器学习研究方向有哪些')
    for value in (base.replace('化工学院', '材料学院'), base.replace('浙江大学', '厦门大学'),
                  base.replace('机器学习', '深度学习'), base.replace('催化剂', '药物'),
                  base.replace('请问', '2027级'), base.replace('请问', '李老师')):
        assert not requested(value)


@pytest.mark.asyncio
async def test_focused_recovery_then_more_does_not_revert_to_initial_scope(tmp_path):
    rows = [teacher('张晓明', '本课题组发展数学、人工智能、电化学、材料科学交叉研究方法。')]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request('厦门大学 能源学院 AI for Science相关导师推荐'))
    assert first.cards
    rows.append(teacher('吴晓明', '本课题组开展人工智能用于能源研究，另外也研究电化学。'))
    follow = await runtime.start('student', request('有没有 AI+电化学相关的？', first))
    assert len(follow.cards) == 1 and '张晓明' in follow.cards[0].title
    rows.append(teacher('林晓明', '本课题组开展人工智能辅助电化学建模研究。'))
    more = await runtime.start('student', request('再找一些', follow))
    assert len(more.cards) == 1 and '林晓明' in more.cards[0].title


@pytest.mark.asyncio
@pytest.mark.parametrize('prefix', ['', '李晓明老师', '2027年'])
async def test_direct_question_requires_subject_evidence_and_no_extra_limits(tmp_path, prefix):
    rows = [teacher('张晓明', '基于图论的新型机器学习特征算法开发及其在电催化剂设计领域的应用。'),
            teacher('吴晓明', '本课题组开展机器学习用于能源研究，另外也研究电催化。')]
    runtime, _ = setup(tmp_path, rows=rows)
    question = '厦门大学 能源学院 ' + prefix + '有没有用机器学习做电催化的导师？'
    result = await runtime.start('student', request(question))
    if prefix:
        assert not result.cards
    else:
        assert len(result.cards) == 1 and '张晓明' in result.cards[0].title
