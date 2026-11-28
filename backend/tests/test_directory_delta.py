import importlib.util
from pathlib import Path
import json


spec = importlib.util.spec_from_file_location('directory_delta', Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/stage_directory_delta.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def entry(name='甲', department='化工', url='https://faculty.example.edu.cn/a', **data):
    return {'school': '甲大学', 'teacher_name': name, 'department': department,
            'official_url': url, 'directory_url': 'https://example.edu.cn/list',
            'checked_on': '2026-11-18', 'identity_key': url,
            'data_json': json.dumps(data, ensure_ascii=False)}


def test_fill_proposals_provenance_and_no_mutation():
    masters = [{'id': 'M1', 'institution': '甲大学', 'name': '甲', 'department': '化工',
                'directions': '', 'title': '教授', 'education': ''}]
    before = module.canonical(masters)
    rows = [entry(research_summary='膜分离', title='副教授', education='本科经历', rank=1)] * 2
    result, summary = module.prepare(rows, masters)
    assert module.canonical(masters) == before
    assert module.prepare(rows, masters) == (result, summary)
    assert summary['supported_association_rows'] == 2
    assert summary['supported_mentors'] == 1
    assert summary['fill_missing_fields'] == {'directions': 1, 'education': 1, 'official_profile': 1}
    title = next(p for p in result['field-proposals'] if p['field'] == 'title')
    assert title['operation'] == 'existing_value_conflict'
    assert all(len(p['provenance']) == 2 for p in result['field-proposals'])
    assert summary['new_formal_mentors'] == summary['applied_fields'] == 0


def test_identity_conflicts_and_outside_profiles():
    masters = [{'id': 'M1', 'institution': '甲大学', 'name': '甲', 'department': '化工'},
               {'id': 'M2', 'institution': '甲大学', 'name': '同名', 'department': '化工'},
               {'id': 'M3', 'institution': '甲大学', 'name': '同名', 'department': '材料'}]
    result, summary = module.prepare([entry(department='材料'), entry(name='同名'), entry(name='新导师', url='https://example.edu.cn/new')], masters)
    assert summary['identity_conflict_rows'] == 2
    assert summary['pending_profiles'] == 1
    assert result['pending-profiles'][0]['status'] == 'pending_identity_review'
    assert not result['field-proposals']


def test_shared_url_and_multiple_values_quarantined():
    master = [{'id': 'M1', 'institution': '甲大学', 'name': '甲', 'department': '化工'}]
    result, summary = module.prepare([entry(research_summary='方向一'), entry(research_summary='方向二')], master)
    assert all(p['operation'] == 'multiple_source_value_conflict' for p in result['field-proposals'] if p['field'] == 'directions')
    result, summary = module.prepare([entry(research_summary='方向'), entry(name='乙')], master)
    assert summary['identity_conflict_rows'] == 1
    assert not result['field-proposals']
    assert not module.official('https://example.edu.cn.evil.test/a')
    assert not module.official('https://user:pass@example.edu.cn/a')


def test_dirty_source_fields_not_treated_as_clean_fills():
    master = [{'id': 'M1', 'institution': '甲大学', 'name': '甲', 'department': '化工'}]
    result, summary = module.prepare([entry(research_summary='官方目录所列专业方向：2026 化学',
                  education='研究方向：催化。教育背景：某大学博士。', title='简介' * 50)], master)
    assert summary['content_issue_proposals'] == 3
    assert summary['fill_missing_fields'] == {'official_profile': 1}
    assert all(p['operation'] == 'source_content_requires_review' for p in result['field-proposals'] if p['field'] != 'official_profile')
