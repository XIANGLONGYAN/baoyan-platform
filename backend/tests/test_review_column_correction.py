import sys
from pathlib import Path
import sqlite3
import json

sys.path.insert(0, str(Path(__file__).parents[2] / 'scripts/mentor_knowledge_base'))
from correct_review_columns import correct
from parse_review_workbooks import digest


def row(number, file, identity, text='同一正文'):
    return {'record_id': str(number), 'identity': identity, 'text': text, 'text_hash': digest(text),
            'locator': {'file': file, 'sheet': 's', 'row': number}, 'issues': ['same_text_different_identity'],
            'headers': ['学校', '姓名', '学院'],
            'raw_cells': [{'value': '甲'}, {'value': '甲大学'}, {'value': '化工'}]}


def test_exact_evidence_corrects_swapped_identity_preserves_raw_and_real_conflict(tmp_path):
    source = tmp_path / 'stage'; source.mkdir()
    good = {'institution': '甲大学', 'name': '甲', 'department': '化工'}
    bad = {'institution': '甲', 'name': '化工', 'department': '甲大学'}
    rows = [row(2, 'one.xlsx', good), row(3, 'two.xlsx', bad)]
    # A real second identity sharing the body is not erased by the correction.
    third = row(4, 'three.xlsx', {'institution': '乙大学', 'name': '乙', 'department': '材料'})
    third['raw_cells'] = [{'value': '乙大学'}, {'value': '乙'}, {'value': '材料'}]
    rows.append(third)
    (source / 'staged.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows), encoding='utf-8')
    (source / 'manifest.json').write_text(json.dumps({'staged_hash': digest(rows), 'inputs': []}), encoding='utf-8')
    database = tmp_path / 'db.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('create table mentors(body text)')
        db.execute('insert into mentors values(?)', (json.dumps({'institution': '甲大学', 'name': '甲', 'department': '化工'}),))
    report = correct(source, database, tmp_path / 'out')
    result = [json.loads(l) for l in (tmp_path / 'out/staged.jsonl').open(encoding='utf-8')]
    assert report['corrected_rows'] == 1
    assert result[1]['identity'] == good
    assert result[1]['original_identity'] == bad
    assert result[1]['raw_cells'] == rows[1]['raw_cells']
    assert all('same_text_different_identity' in r['issues'] for r in result)
    manifest = json.loads((tmp_path / 'out/manifest.json').read_text(encoding='utf-8'))
    assert manifest['staged_hash'] == digest(result)
    correct(source, database, tmp_path / 'replay')
    assert (tmp_path / 'out/staged.jsonl').read_bytes() == (tmp_path / 'replay/staged.jsonl').read_bytes()


def test_ambiguous_or_unsupported_permutation_not_guessed(tmp_path):
    source = tmp_path/'stage'; source.mkdir()
    original = {'institution':'甲','name':'化工','department':'甲大学'}
    sample = row(2,'single.xlsx',original)
    (source/'staged.jsonl').write_text(json.dumps(sample,ensure_ascii=False)+'\n',encoding='utf-8')
    (source/'manifest.json').write_text(json.dumps({'staged_hash':digest([sample]),'inputs':[]}),encoding='utf-8')
    database = tmp_path/'db.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('create table mentors(body text)')
        for institution,name,department in [('甲大学','甲','化工'),('甲大学','化工','甲')]:
            db.execute('insert into mentors values(?)',(json.dumps(dict(institution=institution,name=name,department=department)),))
    report=correct(source,database,tmp_path/'out')
    saved=json.loads((tmp_path/'out/staged.jsonl').read_text(encoding='utf-8'))
    assert report.get('corrected_rows',0)==0
    assert saved['identity']==original
    assert 'column_permutation_ambiguous' in saved['issues']


def test_other_workbook_anchor_corrects_identity_absent_from_master(tmp_path):
    source=tmp_path/'stage';source.mkdir()
    good={'institution':'甲大学','name':'甲','department':'化工'}
    bad={'institution':'甲','name':'化工','department':'甲大学'}
    entries=[row(2,'one.xlsx',good),row(3,'two.xlsx',bad)]
    (source/'staged.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in entries),encoding='utf-8')
    (source/'manifest.json').write_text(json.dumps({'staged_hash':digest(entries),'inputs':[]}),encoding='utf-8')
    database=tmp_path/'db.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('create table mentors(body text)')
        db.execute('insert into mentors values(?)',(json.dumps(dict(institution='甲大学',name='其他人',department='材料')),))
    report=correct(source,database,tmp_path/'out')
    result=[json.loads(l) for l in (tmp_path/'out/staged.jsonl').open(encoding='utf-8')]
    assert report['corrected_rows']==1
    assert result[1]['identity']==good
    assert result[1]['column_correction']['method']=='independent_workbook_same_body'
    assert not any('same_text_different_identity' in r['issues'] for r in result)
