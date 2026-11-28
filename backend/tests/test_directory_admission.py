import importlib.util
import sys
import json
import sqlite3
import hashlib
import pytest
from pathlib import Path

scripts = Path(__file__).parents[2] / 'scripts/mentor_knowledge_base'
sys.path.insert(0, str(scripts))
import admit_directory_profiles as admission


def pending(name='甲', url='https://example.edu.cn/a', department='化工'):
    return {'pending_id': name + department, 'name': name, 'institution': '甲大学', 'department': department,
            'provenance': [{'line': 1, 'record_hash': 'hash', 'official_url': url,
                            'directory_url': 'https://example.edu.cn/list', 'source_checked_on': '2026-11-18'}],
            'directory_claims': [{'data': {'discipline': '化工', 'title': '教授', 'education': '某大学博士',
                                          'research_summary': '官方目录所列专业方向：化工'}}]}


def test_stable_id_dedup_replay_and_format():
    row = pending()
    additions, links, quarantine = admission.plan([row, row], [])
    assert len(additions) == 1 and len(links) == 2 and not quarantine
    mentor = additions[0]
    assert mentor['directions'] == ''
    assert mentor['title'] == '教授'
    assert mentor['admissions_status'] == 'not_checked'
    assert mentor['review_evidence']['indexed_review_count'] == 0
    assert admission.plan([row], additions)[0] == []
    assert admission.plan([row], [])[0][0]['id'] == mentor['id']


def test_shared_homepage_and_missing_department_isolation():
    additions, links, quarantine = admission.plan([pending(), pending('乙'), pending('丙', department='')], [])
    assert not additions and not links and len(quarantine) == 3


def test_distinct_identity_keys_and_homepages_never_merge():
    first, second = pending(), pending(url='https://example.edu.cn/b')
    first['pending_id'], second['pending_id'] = 'identity-a', 'identity-b'
    second['directory_claims'][0]['data']['education'] = '另一人的教育经历'
    additions, links, quarantine = admission.plan([first, second], [])
    assert not additions and not links
    assert quarantine[0]['reason'] == 'distinct_source_identities_require_same_person_review'
    # Equal names/departments cannot be used to attach a new identity to an old mentor either.
    master = {'id': 'old', 'name': '甲', 'institution': '甲大学', 'department': '化工'}
    assert not admission.plan([first], [master])[1]


@pytest.mark.parametrize('url,checked,accepted', [
    ('https://untrusted.example/list', '2026-11-18', False),
    ('https://example.edu.cn/list', '', False),
    ('https://example.edu.cn/list', 'not-a-date', False),
    ('https://example.edu.cn/list', '2026-11-18', True),
])
def test_prepare_to_build_validates_official_source(tmp_path, url, checked, accepted):
    from stage_directory_delta import prepare, write_rows
    from baoyan.modules.mentor_matching.library.importer import DDL
    record = {'school': '甲大学', 'teacher_name': '甲', 'department': '化工',
              'official_url': 'https://example.edu.cn/a', 'directory_url': url,
              'checked_on': checked, 'identity_key': 'person-a',
              'data_json': json.dumps({'research_summary': '膜分离'})}
    outputs, _ = prepare([record], [])
    source, stage = tmp_path / 'source', tmp_path / 'stage'
    source.mkdir(); stage.mkdir(); (source / 'attachments').mkdir()
    with sqlite3.connect(source / 'mentors.sqlite3') as db:
        db.executescript(DDL)
        db.executemany('insert into metadata values(?,?)', [('dataset_version', '"old"'), ('counts', '{}')])
        db.execute('insert into records values(?,?,?,?)', ('directory-1', 'directory', None, admission.canonical(record)))
    (source / 'manifest.json').write_text('{"ready":true}', encoding='utf-8')
    path = stage / 'pending-profiles.jsonl'
    write_rows(path, outputs['pending-profiles'])
    manifest = {'inputs': {'database': hashlib.sha256((source / 'mentors.sqlite3').read_bytes()).hexdigest()},
                'outputs': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()}}
    (stage / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    result = admission.build(source, stage, tmp_path / 'out', 'test')
    assert result['admission']['added_mentors'] == int(accepted)
    with sqlite3.connect(tmp_path / 'out/versions/test/mentors.sqlite3') as db:
        linked_id = db.execute('select mentor_id from records').fetchone()[0]
        assert (linked_id is not None) == accepted


def test_build_roundtrip_source_binding_and_failed_export(tmp_path, monkeypatch):
    from baoyan.modules.mentor_matching.library.importer import DDL
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'attachments').mkdir()
    dbpath = source / 'mentors.sqlite3'
    row = pending()
    directory = {'school': '甲大学', 'teacher_name': '甲', 'department': '化工'}
    row['provenance'][0]['record_hash'] = admission.fingerprint(directory)
    with sqlite3.connect(dbpath) as db:
        db.executescript(DDL)
        db.executemany('insert into metadata values(?,?)', [('dataset_version', '"old"'), ('counts', '{}')])
        db.execute('insert into records values(?,?,?,?)', ('directory-1', 'directory', None, admission.canonical(directory)))
    (source / 'manifest.json').write_text(json.dumps({'ready': True, 'dataset_version': 'old'}), encoding='utf-8')
    stage = tmp_path / 'stage'
    stage.mkdir()
    path = stage / 'pending-profiles.jsonl'
    path.write_text(admission.canonical(row) + '\n', encoding='utf-8')
    source_hash = hashlib.sha256(dbpath.read_bytes()).hexdigest()
    manifest = {'inputs': {'database': source_hash},
                'outputs': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()}}
    (stage / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    destination = tmp_path / 'library'
    result = admission.build(source, stage, destination, 'new')
    assert result['admission']['added_mentors'] == 1
    assert result['admission']['replay_added_mentors'] == 0
    target = destination / 'versions/new'
    assert len(admission.read_rows(target / '导师详情.jsonl')) == 1
    with sqlite3.connect(target / 'mentors.sqlite3') as db:
        assert db.execute('select mentor_id from records').fetchone()[0].startswith('D')
        assert not db.execute('pragma foreign_key_check').fetchall()
    assert hashlib.sha256(dbpath.read_bytes()).hexdigest() == source_hash
    assert not (destination / 'current.json').exists()
    monkeypatch.setattr(admission, 'export_snapshot', lambda _: (_ for _ in ()).throw(RuntimeError('export failed')))
    with pytest.raises(RuntimeError, match='export failed'):
        admission.build(source, stage, destination, 'failed')
    assert (destination / 'versions/failed/BUILD_FAILED').exists()
    assert not (destination / 'versions/failed/manifest.json').exists()
    manifest['inputs']['database'] = 'different'
    (stage / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match='different source database'):
        admission.build(source, stage, destination, 'mismatch')
    assert not (destination / 'versions/mismatch').exists()
