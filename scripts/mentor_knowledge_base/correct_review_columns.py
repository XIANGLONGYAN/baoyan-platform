"""Correct identity permutations with exact master or independent workbook evidence."""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import argparse
import itertools
import json
from pathlib import Path
import sqlite3
from parse_review_workbooks import norm, digest


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def rows(stage):
    with (stage/'staged.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            yield json.loads(line)


def key(row):
    return tuple(norm(row.get('identity', {}).get(k)) for k in ('institution', 'name', 'department'))


def options(row):
    slots = [i for i,h in enumerate(row.get('headers') or []) if h in {'学校','姓名','教师名','学院','专业','院系'}]
    cells = row.get('raw_cells', [])
    if len(slots) != 3 or any(i >= len(cells) for i in slots):
        return set()
    return set(itertools.permutations(norm(cells[i]['value']) for i in slots))


def correct(stage, database, output):
    manifest = json.loads((stage/'manifest.json').read_text(encoding='utf-8'))
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        master = Counter(tuple(norm(m.get(k)) for k in ('institution','name','department'))
                         for m in (json.loads(b) for b, in db.execute('select body from mentors')))
    schools = {k[0] for k in master}
    anchors = defaultdict(lambda: defaultdict(set))
    original = sha256(b'[')
    first = True
    for row in rows(stage):
        if not first: original.update(b',')
        original.update(canonical(row).encode()); first = False
        ident = key(row)
        if row.get('text_hash') and all(ident) and ident[0] in schools and ident in options(row):
            anchors[row['text_hash']][ident].add(row['locator']['file'])
    original.update(b']')
    if original.hexdigest() != manifest['staged_hash']:
        raise ValueError('Original fingerprint mismatch')
    output.mkdir(parents=True, exist_ok=False)
    temp = output/'intermediate.jsonl'
    stats = Counter(); sheets = Counter(); identities = defaultdict(set)
    with temp.open('w', encoding='utf-8') as out, (output/'column-corrections.jsonl').open('w', encoding='utf-8') as audit:
        for row in rows(stage):
            if row.get('identity'):
                old = key(row)
                proposed = [(ident, 'exact_master_identity' if master[ident] == 1 else 'independent_workbook_same_body')
                    for ident in options(row) if all(ident) and (master[ident] == 1 or
                    anchors.get(row.get('text_hash'), {}).get(ident, set()) - {row['locator']['file']})]
                if len(proposed) == 1 and proposed[0][0] != old:
                    ident, method = proposed[0]
                    row['original_identity'] = row['identity']
                    row['identity'] = dict(zip(('institution','name','department'), ident))
                    row['column_correction'] = {'method': method}
                    audit.write(canonical({k:row[k] for k in ('record_id','locator','original_identity','identity','column_correction')})+'\n')
                    stats['corrected_rows'] += 1
                    stats['corrected_body_rows'] += bool(row.get('text'))
                    sheets[(row['locator']['file'],row['locator']['sheet'])] += 1
                elif len(proposed) > 1:
                    row['issues'].append('column_permutation_ambiguous')
                    stats['ambiguous_rows'] += 1
                row['issues'] = [i for i in row['issues'] if i not in {'same_text_different_identity','department_missing_or_mismatch'}]
                row['candidates'] = []
                if row.get('text_hash'): identities[row['text_hash']].add(key(row))
            out.write(canonical(row)+'\n')
    hashed = sha256(b'['); first = True
    with temp.open(encoding='utf-8') as stream, (output/'staged.jsonl').open('w', encoding='utf-8') as out:
        for line in stream:
            row = json.loads(line)
            if row.get('text_hash') and len(identities[row['text_hash']]) > 1:
                row['issues'].append('same_text_different_identity')
                row['status'] = 'text_identity_conflict'
                stats['remaining_conflict_rows'] += 1
            elif row.get('identity'): row['status'] = 'corrected_identity_pending_import'
            encoded = canonical(row)
            if not first: hashed.update(b',')
            hashed.update(encoded.encode()); first = False
            out.write(encoded+'\n')
    hashed.update(b']'); temp.unlink()
    report = {**dict(stats), 'by_sheet':[{'file':f,'sheet':s,'corrected':n} for (f,s),n in sorted(sheets.items())],
              'master_database_sha256':sha256(database.read_bytes()).hexdigest()}
    manifest.update(staged_hash=hashed.hexdigest(), rule_version='identity-column-evidence-v2', correction_report=report)
    manifest['batch_id'] = digest(manifest)
    (output/'manifest.json').write_text(canonical(manifest)+'\n',encoding='utf-8')
    print(canonical(report))
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(__doc__)
    for name in ('stage','database','output'): p.add_argument('--'+name,type=Path,required=True)
    a = p.parse_args(); correct(a.stage,a.database,a.output)
