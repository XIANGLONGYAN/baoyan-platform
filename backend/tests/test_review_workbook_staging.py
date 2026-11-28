"""Synthetic data only; exercise identity isolation and review gates."""
import importlib.util
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location('review_staging', Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/parse_review_workbooks.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_jsonl_unicode_line_separators(tmp_path):
    file = tmp_path / 'unicode.jsonl'
    rows = [{'text': '正文\u0085后续\u2028段落'}]
    module.write_rows(file, rows)
    assert module.read_jsonl(file) == rows


def test_full_parse_provenance_and_review_gates(tmp_path):
    from openpyxl import Workbook
    mentors = [{'id': 'M1', 'institution': '甲大学', 'name': '同名', 'department': '化工'}]
    files = []
    for name in ['a.xlsx', 'b.xlsx']:
        book = Workbook()
        tab = book.active
        tab.append(['学校', '学院', '姓名', '评价'])
        tab.append(['甲大学', '化工', '同名', '<b>评价甲</b><br>第二行<script>alert(1)</script>'])
        tab.append([])
        tab.append(['乙大学', '材料', '另一个人', '评价乙'])
        file = tmp_path / name
        book.save(file)
        files.append(file)
    out = tmp_path / 'stage'
    manifest = module.stage(files, mentors, out)
    replay = module.stage(files, mentors, tmp_path / 'replay')
    assert replay == manifest
    assert (tmp_path / 'replay' / 'staged.jsonl').read_bytes() == (out / 'staged.jsonl').read_bytes()
    rows = module.read_jsonl(out / 'staged.jsonl')
    assert manifest['counts']['parsed'] == 4
    assert manifest['counts']['repeated_text_rows'] == 2
    assert rows[0]['text'] == '评价甲\n第二行'
    assert rows[1]['locator']['row'] == 4
    assert rows[1]['status'] == 'unmatched'
    decisions = module.read_jsonl(out / 'pilot-review.jsonl')
    assert module.approved_delta(rows, decisions, manifest, mentors) == []
    decision = decisions[0]
    decision['decision'] = 'approve'
    with pytest.raises(ValueError, match='Approval needs'):
        module.approved_delta(rows, decisions, manifest, mentors)
    decision.update(reviewer='synthetic-reviewer', identity_evidence='Synthetic official profile confirmed',
                    permission='private_display', content_checked=True)
    delta = module.approved_delta(rows, decisions, manifest, mentors)
    assert len(delta) == 1 and len(delta[0]['source_locations']) == 1
    decisions.append({**decision, 'record_id': rows[2]['record_id']})
    delta = module.approved_delta(rows, decisions, manifest, mentors)
    assert len(delta) == 1 and len(delta[0]['source_locations']) == 2
    assert module.approved_delta(rows, decisions, manifest, mentors) == delta
    rows[0]['text'] = 'tampered'
    with pytest.raises(ValueError, match='Staged records changed'):
        module.approved_delta(rows, decisions, manifest, mentors)


def test_same_body_across_identities_quarantined(tmp_path):
    from openpyxl import Workbook
    book = Workbook()
    book.active.append(['学校', '学院', '姓名', '评价'])
    book.active.append(['甲大学', '化工', '甲', '同一正文'])
    book.active.append(['甲大学', '化工', '乙', '同一正文'])
    file = tmp_path / 'conflict.xlsx'
    book.save(file)
    out = tmp_path / 'stage'
    module.stage([file], [], out)
    rows = module.read_jsonl(out / 'staged.jsonl')
    assert all(r['status'] == 'text_identity_conflict' for r in rows)
    assert module.read_jsonl(out / 'pilot-review.jsonl') == []


@pytest.mark.parametrize('department', ['', 'Different department'])
def test_approval_cannot_override_missing_or_mismatched_department(tmp_path, department):
    from openpyxl import Workbook
    book = Workbook()
    book.active.append(['学校', '学院', '姓名', '评价'])
    book.active.append(['甲大学', department, '同名', '评价正文'])
    source = tmp_path / 'input.xlsx'
    book.save(source)
    mentors = [{'id': 'M1', 'institution': '甲大学', 'name': '同名', 'department': '化工'}]
    manifest = module.stage([source], mentors, tmp_path / 'stage')
    rows = module.read_jsonl(tmp_path / 'stage/staged.jsonl')
    decision = {'record_id': rows[0]['record_id'], 'batch_id': manifest['batch_id'], 'decision': 'approve',
                'mentor_id': 'M1', 'reviewer': 'test', 'identity_evidence': 'test',
                'content_checked': True, 'permission': 'private_display'}
    with pytest.raises(ValueError):
        module.approved_delta(rows, [decision], manifest, mentors)


def test_homonyms_and_formula_never_auto_approved(tmp_path):
    from openpyxl import Workbook
    book = Workbook()
    tab = book.active
    tab.append(['学校', '学院', '姓名', '评价'])
    tab.append(['甲大学', '化工', '同名', '需查证'])
    tab.append(['甲大学', '化工', '公式', '=1+1'])
    file = tmp_path / 'homonyms.xlsx'
    book.save(file)
    mentors = [{'id': mid, 'name': name, 'institution': '甲大学', 'department': dep}
               for mid, name, dep in [('M1', '同名', '化工'), ('M2', '同名', '材料'), ('M3', '公式', '化工')]]
    out = tmp_path / 'stage'
    module.stage([file], mentors, out)
    rows = module.read_jsonl(out / 'staged.jsonl')
    assert rows[0]['status'] == 'identity_conflict'
    assert len(rows[0]['candidates']) == 2
    assert 'formula_cell' in rows[1]['issues']
    assert module.read_jsonl(out / 'pilot-review.jsonl') == []
