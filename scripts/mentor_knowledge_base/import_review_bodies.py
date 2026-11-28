"""Import a bounded local-only body batch into a new inactive SQLite version."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
import unicodedata
from urllib.parse import unquote, urlsplit


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split())


def body_hash(value):
    return sha256(norm(value).encode()).hexdigest()


def privacy_flags(value):
    flags = []
    if re.search(r'(?<!\d)1[3-9]\d{9}(?!\d)', value):
        flags.append('possible_phone')
    if '@' in value and re.search(r'[\w.+-]{1,64}@[\w.-]{1,253}\.[A-Za-z]{2,63}', value, flags=re.ASCII):
        flags.append('possible_email')
    if re.search(r'(?<!\d)\d{17}[\dXx](?!\d)', value):
        flags.append('possible_identity_number')
    return flags


def locations(review):
    return review.get('source_locations') or [review.get('source_locator', {})]


def loc_key(location):
    filename = location.get('file') or unquote(urlsplit(location.get('url', '')).path).rsplit('/', 1)[-1]
    return filename, location.get('sheet'), location.get('row')


def prepare(stage, masters, limit):
    index = defaultdict(list)
    for m in masters:
        index[(norm(m['institution']), norm(m['name']), norm(m.get('department')))].append(m['id'])
    # Read physical JSONL lines. Preserve raw stage separately; only retain compact body groups here.
    groups = {}
    stats = Counter()
    quarantined = []
    staged_digest = sha256(b'[')
    with (stage / 'staged.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            if stats['parsed_rows']:
                staged_digest.update(b',')
            staged_digest.update(canonical(row).encode())
            stats['parsed_rows'] += 1
            if not row.get('text'):
                stats['no_body_rows'] += 1
                continue
            identity = row['identity']
            key = tuple(norm(identity.get(k)) for k in ('institution', 'name', 'department'))
            h = body_hash(row['text'])
            group = groups.setdefault(h, {'text': row['text'], 'identities': set(), 'rows': []})
            group['identities'].add(key)
            candidates = index.get(key, []) if all(key) else []
            issues = set(row.get('issues', [])) - {'same_text_different_identity', 'department_missing_or_mismatch',
                                                  'possible_personal_contact', 'possible_sensitive_identifier'}
            # Re-evaluate identity against the expanded master, never trust old candidate IDs.
            if len(candidates) != 1:
                issues.add('identity_not_unique_exact_school_name_department')
            group['rows'].append({'record_id': row['record_id'], 'locator': row['locator'],
                                  'mentor_id': candidates[0] if len(candidates) == 1 else None,
                                  'issues': sorted(issues)})
            stats['body_rows'] += 1
    candidates = []
    for h, group in sorted(groups.items()):
        conflict = len(group['identities']) != 1
        eligible = [r for r in group['rows'] if not r['issues']]
        if conflict or not eligible:
            reason = 'same_body_different_identity' if conflict else 'identity_or_content_requires_review'
            quarantined.append({'body_hash': h, 'reason': reason,
                                 'records': [{k: r[k] for k in ('record_id', 'locator', 'issues')} for r in group['rows']]})
            stats[reason + '_rows'] += len(group['rows'])
            continue
        mid = eligible[0]['mentor_id']
        candidates.append({'review_id': 'workbook-' + sha256((mid + '|' + h).encode()).hexdigest(),
                           'mentor_id': mid, 'text': group['text'], 'body_hash': h,
                           'privacy_flags': privacy_flags(group['text']),
                           'source_locations': [{**r['locator'], 'url': 'attachments/' + r['locator']['file']}
                                                for r in eligible],
                           'source_record_ids': [r['record_id'] for r in eligible]})
    stats['unique_bodies'] = len(groups)
    stats['duplicate_body_rows'] = stats['body_rows'] - len(groups)
    stats['eligible_unique_bodies'] = len(candidates)
    stats['eligible_mentors'] = len({r['mentor_id'] for r in candidates})
    staged_digest.update(b']')
    stats['staged_content_hash'] = staged_digest.hexdigest()
    return candidates[:limit], quarantined, dict(stats)


def apply(db, selected, batch_id, release=False):
    existing = [(rid, mid, json.loads(body)) for rid, mid, body in
                db.execute("select id,mentor_id,body from records where kind='reviews'")]
    by_location, by_body = defaultdict(list), defaultdict(list)
    for rid, mid, row in existing:
        for loc in locations(row):
            if loc.get('row'):
                by_location[loc_key(loc)].append((rid, mid, row))
        if row.get('text'):
            by_body[(mid, body_hash(row['text']))].append((rid, mid, row))
    counts = Counter()
    for item in selected:
        matches = {rid: (rid, mid, row) for loc in item['source_locations']
                   for rid, mid, row in by_location[loc_key(loc)]}
        matches.update({rid: (rid, mid, row) for rid, mid, row in by_body[(item['mentor_id'], item['body_hash'])]})
        if any(mid != item['mentor_id'] for rid, mid, row in matches.values()):
            counts['existing_index_identity_conflicts'] += 1
            continue
        if len(matches) > 1:
            # Preserve old IDs/links until index consolidation has explicit review.
            counts['multiple_existing_indexes_requires_review'] += 1
            continue
        if matches:
            rid, mid, row = next(iter(matches.values()))
            if row.get('text'):
                if body_hash(row['text']) != item['body_hash']:
                    counts['existing_body_conflicts'] += 1
                    continue
                old_sources=set(row.get('source_record_ids',[]))
                old_locs={canonical(l) for l in locations(row)}
                needs_sources=not set(item['source_record_ids']).issubset(old_sources) or not all(canonical(l) in old_locs for l in item['source_locations'])
                if (not release or row.get('display_permission')=='authenticated_display') and not needs_sources:
                    counts['already_present'] += 1
                    continue
                counts['updated_existing_bodies'] += 1
            else:
                counts['filled_existing_indexes'] += 1
        else:
            rid, row = item['review_id'], {'mentor_id': item['mentor_id'], 'source': 'private_workbook_batch',
                                         'source_review_id': item['review_id']}
            counts['new_review_records'] += 1
        old_locations = locations(row) if matches else []
        merged = {canonical(l): l for l in old_locations + item['source_locations'] if l}
        display=release or row.get('display_permission')=='authenticated_display'
        row.update(text=item['text'], content_status='body_available' if display else 'body_available_local_only',
                   privacy_flags=item.get('privacy_flags', privacy_flags(item['text'])),
                   privacy_notice='含隐私信息，请勿传播或用于联系个人' if item.get('privacy_flags', privacy_flags(item['text'])) else None,
                   statement_type='anonymous_source_statement', review_date=row.get('review_date'),
                   display_permission='authenticated_display' if display else 'withheld', import_batch=batch_id,
                   source_locations=list(merged.values()), source_record_ids=sorted(set(row.get('source_record_ids',[]))|set(item['source_record_ids'])))
        if matches:
            db.execute('update records set body=? where id=?', (canonical(row), rid))
        else:
            db.execute('insert into records values(?,?,?,?)', (rid, 'reviews', item['mentor_id'], canonical(row)))
        # Counts and detail summaries follow the actual final records, not workbook rows.
        mid = item['mentor_id']
        m = json.loads(db.execute('select body from mentors where id=?', (mid,)).fetchone()[0])
        review_count = db.execute("select count(*) from records where kind='reviews' and mentor_id=?", (mid,)).fetchone()[0]
        m.setdefault('review_evidence', {}).update(indexed_review_count=review_count,
            status='indexed_with_body' if release else 'indexed_with_local_body',
            message='匿名来源陈述，不代表已核实事实' if release else '匿名来源陈述，正文仅供本地核验，未批准展示')
        source_id = 'workbook-source-' + mid
        source = {'mentor_id': mid, 'source': 'private_workbook_batch', 'source_teacher_id': mid,
                  'source_status': 'local_body_identity_exact', 'indexed_review_count':
                  db.execute("select count(*) from records where kind='reviews' and mentor_id=? and json_extract(body,'$.import_batch') is not null", (mid,)).fetchone()[0],
                  'display_permission': 'authenticated_display' if release else 'withheld'}
        db.execute('insert or replace into records values(?,?,?,?)', (source_id, 'review_sources', mid, canonical(source)))
        sources = m['review_evidence'].setdefault('sources', [])
        sources[:] = [s for s in sources if s.get('source') != 'private_workbook_batch'] + [source]
        db.execute('update mentors set body=? where id=?', (canonical(m), mid))
        classification = json.loads(db.execute('select classification from mentors where id=?', (mid,)).fetchone()[0])
        classification['review_index_count'] = review_count
        db.execute('update mentors set classification=? where id=?', (canonical(classification), mid))
    return dict(counts)


def export_details(target):
    hashes = {}
    with closing(sqlite3.connect((target / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as db:
        reviews = defaultdict(list)
        for mid, body in db.execute("select mentor_id,body from records where kind='reviews' order by id"):
            reviews[mid].append(json.loads(body))
        for name, details in [('导师知识库.jsonl', False), ('导师详情.jsonl', True)]:
            path = target / name
            with path.open('w', encoding='utf-8') as stream:
                for mid, body in db.execute('select id,body from mentors order by id'):
                    row = json.loads(body)
                    if details:
                        row['reviews'] = reviews[mid]
                    stream.write(canonical(row) + '\n')
            hashes[name] = sha256(path.read_bytes()).hexdigest()
        path = target / '导师分类索引.jsonl'
        with path.open('w', encoding='utf-8') as stream:
            for body, in db.execute('select classification from mentors order by id'):
                stream.write(canonical(json.loads(body)) + '\n')
        hashes[path.name] = sha256(path.read_bytes()).hexdigest()
    return hashes


def archive_rows(db, stage):
    """Every narrative row is retained, including unlinked and conflict rows."""
    db.executescript('''
      CREATE TABLE IF NOT EXISTS review_workbook_rows(
        record_id TEXT PRIMARY KEY, file TEXT NOT NULL, file_sha256 TEXT NOT NULL,
        sheet TEXT NOT NULL, physical_row INTEGER NOT NULL,
        institution TEXT NOT NULL, name TEXT NOT NULL, department TEXT NOT NULL,
        text TEXT NOT NULL, body_sha256 TEXT NOT NULL, raw_cells_json TEXT NOT NULL,
        mentor_id TEXT REFERENCES mentors(id), review_record_id TEXT REFERENCES records(id),
        association_status TEXT NOT NULL, display_permission TEXT NOT NULL,
        statement_type TEXT NOT NULL, review_date TEXT, original_issues_json TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS workbook_body ON review_workbook_rows(body_sha256);
      CREATE INDEX IF NOT EXISTS workbook_status ON review_workbook_rows(association_status);
    ''')
    linked = {}
    for rid, mid, body in db.execute("SELECT id,mentor_id,body FROM records WHERE kind='reviews'"):
        value = json.loads(body)
        for key in value.get('source_record_ids', []):
            linked[key] = (mid, rid, value.get('display_permission', 'withheld'))
    before = db.execute('SELECT count(*) FROM review_workbook_rows').fetchone()[0]
    with (stage / 'staged.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            if not row.get('text'):
                continue
            loc, identity = row['locator'], row['identity']
            mid, rid, permission = linked.get(row['record_id'], (None, None, 'identity_quarantine'))
            db.execute('INSERT OR IGNORE INTO review_workbook_rows(record_id,file,file_sha256,sheet,physical_row,institution,name,department,text,body_sha256,raw_cells_json,mentor_id,review_record_id,association_status,display_permission,statement_type,review_date,original_issues_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (row['record_id'], loc['file'], loc['sha256'], loc['sheet'], loc['row'],
                 identity.get('institution', ''), identity.get('name', ''), identity.get('department', ''),
                 row['text'], body_hash(row['text']), canonical(row['raw_cells']), mid, rid,
                 'linked' if rid else 'isolated', permission, 'anonymous_source_statement', None,
                 canonical(row.get('issues', []))))
    return db.execute('SELECT count(*) FROM review_workbook_rows').fetchone()[0] - before


def annotate_archive_privacy(db):
    columns = {r[1] for r in db.execute('pragma table_info(review_workbook_rows)')}
    for name in ('privacy_flags_json', 'privacy_notice'):
        if name not in columns:
            db.execute(f'ALTER TABLE review_workbook_rows ADD COLUMN {name} TEXT')
    # Separate from immutable raw cells. Flags are detection hints, not proof
    # that every number/email belongs to a private individual.
    db.create_function('privacy_flags_for_text', 1, lambda t: canonical(privacy_flags(t)))
    db.execute("UPDATE review_workbook_rows SET privacy_flags_json=privacy_flags_for_text(text)")
    db.execute("UPDATE review_workbook_rows SET privacy_notice=CASE WHEN privacy_flags_json!='[]' THEN ? ELSE NULL END",
               ('含隐私信息，请勿传播或用于联系个人',))


def build(source, stage, attachments, destination, version, limit=100, release=False):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', version):
        raise ValueError('Invalid version')
    if limit is not None and limit < 1:
        raise ValueError('Invalid batch limit')
    manifest = json.loads((stage / 'manifest.json').read_text(encoding='utf-8'))
    # Re-use parsed cells only after comparing every input and the complete JSONL hash.
    for item in manifest['inputs']:
        if Path(item['file']).name != item['file']:
            raise ValueError('Unsafe attachment filename')
        if sha256((attachments / item['file']).read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Attachment hash mismatch')
    stage_hash = sha256((stage / 'staged.jsonl').read_bytes()).hexdigest()
    original_hash = sha256((source / 'mentors.sqlite3').read_bytes()).hexdigest()
    with closing(sqlite3.connect((source / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as old:
        masters = [json.loads(body) for body, in old.execute('select body from mentors')]
    selected, quarantine, stats = prepare(stage, masters, limit)
    manifest = json.loads((stage / 'manifest.json').read_text(encoding='utf-8'))
    if stats['staged_content_hash'] != manifest['staged_hash']:
        raise ValueError('Staged content fingerprint mismatch')
    batch_id = sha256(canonical([original_hash, stage_hash, [x['review_id'] for x in selected]]).encode()).hexdigest()
    target = destination / 'versions' / version
    target.mkdir(parents=True, exist_ok=False)
    try:
        shutil.copytree(source / 'attachments', target / 'attachments')
        with closing(sqlite3.connect((source / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as old:
            with closing(sqlite3.connect(target / 'mentors.sqlite3')) as db:
                old.backup(db)
                db.execute('pragma foreign_keys=on')
                with db:
                    counts = apply(db, selected, batch_id, release)
                    replay = apply(db, selected, batch_id, release)
                    if replay.get('new_review_records') or replay.get('filled_existing_indexes'):
                        raise ValueError('Replay changed review bodies')
                    db.execute('update metadata set value=? where key=?', (canonical(version), 'dataset_version'))
                    totals = {'mentors': len(masters), **dict(db.execute('select kind,count(*) from records group by kind'))}
                    db.execute('update metadata set value=? where key=?', (canonical(totals), 'counts'))
                archived = archive_rows(db, stage)
                db.commit()
                archive_replay = archive_rows(db, stage)
                db.commit()
                annotate_archive_privacy(db)
                db.commit()
                if archive_replay:
                    raise ValueError('Archive replay created duplicate rows')
                if db.execute('select count(*) from review_workbook_rows').fetchone()[0] != stats['body_rows']:
                    raise ValueError('Narrative row archive incomplete')
                if db.execute('pragma integrity_check').fetchone()[0] != 'ok' or db.execute('pragma foreign_key_check').fetchall():
                    raise ValueError('Database integrity check failed')
                for rid, kind, mid, body in old.execute('select id,kind,mentor_id,body from records'):
                    saved = db.execute('select kind,mentor_id,body from records where id=?', (rid,)).fetchone()
                    if not saved or saved[:2] != (kind, mid):
                        raise ValueError('Old record lost or reassigned')
                    if kind != 'reviews' and saved[2] != body:
                        raise ValueError('Non-review evidence changed')
                if db.execute('select count(*) from mentors').fetchone()[0] != len(masters):
                    raise ValueError('Mentor count changed')
        if sha256((source / 'mentors.sqlite3').read_bytes()).hexdigest() != original_hash:
            raise ValueError('Source changed')
        report = {'parsed': stats, 'selected': len(selected), 'applied': counts, 'replay': replay,
                  'old_records_retained': True, 'mentor_count': len(masters), 'batch_id': batch_id,
                  'source_database_sha256': original_hash, 'stage_jsonl_sha256': stage_hash,
                  'display_permission': 'authenticated_display' if release else 'withheld', 'activated': False,
                  'archived_body_rows': archived, 'archive_replay_new_rows': archive_replay}
        for name, value in [('review-import-report.json', report), ('review-quarantine.json', quarantine),
                            ('review-selected.json', selected)]:
            (target / name).write_text(canonical(value) + '\n', encoding='utf-8')
        output = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
        output['snapshot_exports'] = export_details(target)
        output.update(dataset_version=version, counts=totals,
                      database_sha256=sha256((target / 'mentors.sqlite3').read_bytes()).hexdigest(), review_import=report)
        (target / 'manifest.json').write_text(canonical(output) + '\n', encoding='utf-8')
        print(canonical(report))
        return report
    except BaseException:
        (target / 'manifest.json').unlink(missing_ok=True)
        (target / 'BUILD_FAILED').write_text('Do not activate', encoding='utf-8')
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    for name in ('source', 'stage', 'attachments', 'destination'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--limit', type=int, default=100)
    parser.add_argument('--all', action='store_true', help='Process every eligible body and archive every narrative row')
    parser.add_argument('--release', action='store_true', help='Explicitly authorized authenticated display')
    args = parser.parse_args()
    build(args.source, args.stage, args.attachments, args.destination, args.version,
          None if args.all else args.limit, args.release)
