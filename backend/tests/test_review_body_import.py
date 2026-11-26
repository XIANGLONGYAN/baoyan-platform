import importlib.util
from pathlib import Path
import json
import sqlite3

spec = importlib.util.spec_from_file_location('body_import', Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/import_review_bodies.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def sample_db():
    db = sqlite3.connect(':memory:')
    db.executescript('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT,mentor_id TEXT,body TEXT); CREATE TABLE mentors(id TEXT PRIMARY KEY,body TEXT,classification TEXT);')
    db.execute('insert into mentors values(?,?,?)', ('M1', '{"name":"甲"}', '{}'))
    return db


def item():
    return {'review_id': 'R1', 'mentor_id': 'M1', 'text': '正文', 'body_hash': module.body_hash('正文'),
            'source_locations': [{'file': 'a.xlsx', 'sheet': 's', 'row': 2}], 'source_record_ids': ['row1']}


def test_new_and_existing_body_replay():
    for old in [False, True]:
        db = sample_db()
        if old:
            db.execute('insert into records values(?,?,?,?)', ('old-id', 'reviews', 'M1', json.dumps({'source_locations': item()['source_locations']})))
        counts = module.apply(db, [item()], 'batch')
        assert counts['filled_existing_indexes' if old else 'new_review_records'] == 1
        assert module.apply(db, [item()], 'batch') == {'already_present': 1}
        assert db.execute("select count(*) from records where kind='reviews'").fetchone()[0] == 1
        body = json.loads(db.execute("select body from records where kind='reviews'").fetchone()[0])
        assert body['display_permission'] == 'withheld' and body['review_date'] is None
        assert db.execute("select count(*) from records where kind='review_sources'").fetchone()[0] == 1
        db.close()


def test_full_archive_includes_isolated_rows_and_replay(tmp_path):
    db = sample_db()
    row = {'record_id': 'raw1', 'text': '完整正文',
           'identity': {'institution': '未知大学', 'name': '同名', 'department': ''},
           'locator': {'file': 'a.xlsx', 'sha256': 'hash', 'sheet': 's', 'row': 5},
           'raw_cells': [{'value': '原文<br>正文'}], 'issues': ['identity_conflict']}
    (tmp_path / 'staged.jsonl').write_text(json.dumps(row)+'\n', encoding='utf-8')
    assert module.archive_rows(db, tmp_path) == 1
    assert module.archive_rows(db, tmp_path) == 0
    module.annotate_archive_privacy(db)
    assert module.archive_rows(db, tmp_path) == 0
    saved = db.execute('select text,mentor_id,association_status,physical_row from review_workbook_rows').fetchone()
    assert saved == ('完整正文', None, 'isolated', 5)
    db.close()


def test_authorized_release_keeps_plain_body_and_permission():
    db = sample_db()
    assert module.apply(db, [item()], 'full', release=True)['new_review_records'] == 1
    row = json.loads(db.execute("select body from records where kind='reviews'").fetchone()[0])
    assert row['display_permission'] == 'authenticated_display'
    assert row['text'] == '正文' and row['statement_type'] == 'anonymous_source_statement'
    assert module.apply(db, [item()], 'full', release=True) == {'already_present': 1}
    db.close()


def test_release_existing_withheld_body_and_merge_incremental_sources():
    db=sample_db()
    module.apply(db,[item()],'private',release=False)
    assert module.apply(db,[item()],'release',release=True)=={'updated_existing_bodies':1}
    extra={**item(),'source_record_ids':['row2'],'source_locations':[{'file':'b.xlsx','sheet':'s','row':8}]}
    assert module.apply(db,[extra],'source-update',release=True)=={'updated_existing_bodies':1}
    row=json.loads(db.execute("select body from records where kind='reviews'").fetchone()[0])
    assert row['source_record_ids']==['row1','row2'] and len(row['source_locations'])==2
    assert row['display_permission']=='authenticated_display'
    assert module.apply(db,[extra],'replay',release=True)=={'already_present':1}
    db.close()


def test_existing_wrong_owner_or_multiple_indexes_never_overwritten():
    for owners, expected in [(['M2'], 'existing_index_identity_conflicts'),
                              (['M1', 'M1'], 'multiple_existing_indexes_requires_review')]:
        db = sample_db()
        for i, owner in enumerate(owners):
            db.execute('insert into records values(?,?,?,?)', (str(i), 'reviews', owner,
                json.dumps({'source_locator': {'url': 'attachments/a.xlsx', 'sheet': 's', 'row': 2}})))
        before = db.execute('select * from records').fetchall()
        assert module.apply(db, [item()], 'batch') == {expected: 1}
        assert db.execute('select * from records').fetchall() == before
        db.close()


def test_reassociate_expanded_master_and_quarantine_cross_identity(tmp_path):
    masters = [{'id': mid, 'institution': '甲大学', 'name': name, 'department': '化工'}
               for mid, name in [('M1', '甲'), ('M2', '乙')]]
    rows = []
    for number, name, text in [(1, '甲', '独立正文'), (2, '甲', '转载正文'), (3, '乙', '转载正文'), (4, '甲', '邮箱 a@example.com')]:
        rows.append({'record_id': str(number), 'identity': {'institution': '甲大学', 'name': name, 'department': '化工'},
                     'text': text, 'issues': [], 'locator': {'file': 'a.xlsx', 'sheet': 's', 'row': number}})
    (tmp_path / 'staged.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows), encoding='utf-8')
    selected, quarantined, stats = module.prepare(tmp_path, masters, 100)
    assert len(selected) == 2 and all(r['mentor_id'] == 'M1' for r in selected)
    flagged = next(r for r in selected if r['privacy_flags'])
    assert flagged['text'] == '邮箱 a@example.com'
    assert flagged['privacy_flags'] == ['possible_email']
    assert len(quarantined) == 1
    assert stats['same_body_different_identity_rows'] == 2


def test_existing_other_mentor_and_multiple_indexes_quarantined():
    for mids in [('M2',), ('M1', 'M1')]:
        db = sample_db()
        for i, mid in enumerate(mids):
            db.execute('insert into records values(?,?,?,?)', (str(i), 'reviews', mid, json.dumps({'source_locations': item()['source_locations']})))
        counts = module.apply(db, [item()], 'batch')
        assert not counts.get('new_review_records') and not counts.get('filled_existing_indexes')
        assert all('text' not in json.loads(b) for b, in db.execute("select body from records"))
        db.close()


def test_expanded_master_exact_identity_and_cross_identity_conflict(tmp_path):
    masters = [{'id': 'M1', 'name': '甲', 'institution': '甲大学', 'department': '化工'}]
    row = {'record_id': '1', 'text': '正文', 'identity': {'name': '甲', 'institution': '甲大学', 'department': '化工'},
           'locator': {'file': 'a.xlsx', 'sheet': 's', 'row': 2}, 'issues': ['department_missing_or_mismatch']}
    path = tmp_path / 'staged.jsonl'
    path.write_text(json.dumps(row) + '\n', encoding='utf-8')
    selected, quarantine, stats = module.prepare(tmp_path, masters, 100)
    assert len(selected) == 1 and not quarantine
    other = {**row, 'record_id': '2', 'identity': {**row['identity'], 'name': '乙'}}
    path.write_text(json.dumps(row) + '\n' + json.dumps(other) + '\n', encoding='utf-8')
    selected, quarantine, stats = module.prepare(tmp_path, masters, 100)
    assert not selected and len(quarantine) == 1
