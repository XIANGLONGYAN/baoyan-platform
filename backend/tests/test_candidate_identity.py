from baoyan.modules.mentor_matching.candidate_identity import (
    group_candidates, report_view, saved_candidate,
)


def teacher(name, source, **changes):
    candidate = dict(name=name, school='甲大学', department='材料学院',
                     identity_evidence=[dict(source_id=source, quote=name+'教授')],
                     research_evidence=[dict(source_id=source, quote='材料设计')])
    return {**candidate, **changes}


def test_repeated_person_with_missing_profile_keeps_original_indices_and_evidence():
    url = 'https://faculty.example.edu.cn/index.htm?id=12'
    sources = [dict(id='S1', url=url, title='张明-甲大学')]
    rows = [teacher('张明', 'S1', official_profile=url),
            teacher('张明', 'S1', research_evidence=[dict(source_id='S2', quote='催化材料')]),
            teacher('李平', 'S3')]
    raw = dict(candidates=rows, sources=sources, recommended_order=[2, 1, 0], summary='3位教师')
    public = raw.copy()
    report_view(public)
    assert public['candidate_groups'] == [[0, 1], [2]]
    assert public['recommended_order'] == [1, 0]
    assert '2位' in public['summary']
    assert saved_candidate(raw, 2)['name'] == '李平'
    assert saved_candidate(raw, 0) == saved_candidate(raw, 1) == public['candidates'][0]
    assert len(public['candidates'][0]['research_evidence']) == 2
    assert len(rows) == 3 and len(rows[0]['research_evidence']) == 1
    assert group_candidates(rows[1::-1], sources)[0][0]['official_profile'] == url


def test_same_name_does_not_override_conflicting_or_missing_identity():
    first = teacher('张明', 'S1', official_profile='https://faculty.example.edu.cn/A', email='a@example.edu.cn')
    for second in (teacher('张明', 'S2'), teacher('张明', 'S1', school='乙大学'),
                   teacher('张明', 'S1', department='物理系'),
                   dict(first, email='b@example.edu.cn'),
                   dict(first, official_profile='https://faculty.example.edu.cn/B')):
        assert len(group_candidates([first, second], [])[0]) == 2


def test_seven_rows_from_two_rounds_show_four_people_even_without_summary():
    rows = [teacher(name, 'S'+str(i)) for i, name in enumerate(('张明','李平','王华','赵红'))]
    report = dict(candidates=rows + [dict(r, official_profile='https://faculty.example.edu.cn/'+str(i))
                                     for i, r in enumerate(rows[:3])], recommended_order=[])
    report_view(report)
    assert report['candidate_groups'] == [[0, 4], [1, 5], [2, 6], [3]]
    assert len(report['candidates']) == 4 and '4位' in report['summary']
    assert not report['recommended_order']
