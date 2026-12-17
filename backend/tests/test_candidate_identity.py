from baoyan.modules.mentor_matching.candidate_identity import (
    assign_slots, candidate_slot, group_candidates, report_view, saved_candidate, slot_pool,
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


def test_resumed_report_keeps_slots_when_candidates_are_dropped_or_reordered():
    previous = [dict(teacher('张明', 'S1', official_profile='https://faculty.example.edu.cn/A'), slot=0),
                dict(teacher('李平', 'S2', official_profile='https://faculty.example.edu.cn/B'), slot=1)]
    replacement = [teacher('李平', 'S2', official_profile='https://faculty.example.edu.cn/B'),
                   teacher('王华', 'S3', official_profile='https://faculty.example.edu.cn/C')]
    assign_slots(replacement, previous)
    assert [row['slot'] for row in replacement] == [1, 2]
    raw = dict(candidates=replacement, sources=[], recommended_order=[1, 0])
    public = raw.copy()
    report_view(public)
    # Slots are stable: removed teacher's slot no longer resolves; the surviving teacher keeps slot 1.
    assert saved_candidate(raw, 0) is None
    assert saved_candidate(raw, 1)['name'] == '李平'
    assert saved_candidate(raw, 2)['name'] == '王华'
    assert public['candidate_groups'] == [[1], [2]]
    assert public['recommended_order'] == [1, 0]


def test_reordered_resume_keeps_original_slots():
    previous = [dict(teacher('张明', 'S1'), slot=0), dict(teacher('李平', 'S2'), slot=1)]
    swapped = [teacher('李平', 'S2'), teacher('张明', 'S1')]
    assign_slots(swapped, previous)
    assert [row['slot'] for row in swapped] == [1, 0]
    raw = dict(candidates=swapped, sources=[])
    report_view(raw)
    assert raw['candidate_groups'] == [[1], [0]]
    assert saved_candidate(raw, 0)['name'] == '张明' and saved_candidate(raw, 1)['name'] == '李平'


def test_consecutive_resumes_never_reuse_slots_of_removed_teachers():
    first = [teacher('甲', 'S1', official_profile='https://faculty.example.edu.cn/A'),
             teacher('乙', 'S2', official_profile='https://faculty.example.edu.cn/B')]
    assign_slots(first, [])
    pool = slot_pool(first)
    assert [row['slot'] for row in first] == [0, 1]
    second = [first[0]]
    assign_slots(second, first, pool)
    pool = slot_pool(second, pool)
    assert [row['slot'] for row in second] == [0]
    third = [second[0], teacher('丙', 'S3', official_profile='https://faculty.example.edu.cn/C')]
    assign_slots(third, second, pool)
    raw = dict(candidates=third, sources=[])
    assert [row['slot'] for row in third] == [0, 2]
    assert saved_candidate(raw, 0)['name'] == '甲'
    assert saved_candidate(raw, 1) is None
    assert saved_candidate(raw, 2)['name'] == '丙'


def test_legacy_rows_without_slots_migrate_to_their_positions():
    previous = [teacher('甲', 'S1'), teacher('乙', 'S2')]
    assert [candidate_slot(row, index) for index, row in enumerate(previous)] == [0, 1]
    replacement = [teacher('乙', 'S2')]
    assign_slots(replacement, previous)
    assert replacement[0]['slot'] == 1
    raw = dict(candidates=replacement, sources=[])
    assert saved_candidate(raw, 0) is None and saved_candidate(raw, 1)['name'] == '乙'
