"""Admit user-approved pending identities into a new, inactive library version."""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3

from stage_directory_delta import canonical, fingerprint, norm, official, urlkey, text, content_issues, read_rows


def valid_source(evidence):
    try:
        date.fromisoformat(evidence.get('source_checked_on', ''))
    except (TypeError, ValueError):
        return False
    return official(evidence.get('directory_url'))


def export_snapshot(target):
    """Export canonical master/classification/detail files alongside SQLite."""
    with closing(sqlite3.connect((target / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as db:
        reviews = defaultdict(list)
        for mid, body in db.execute("select mentor_id,body from records where kind='reviews' order by id"):
            reviews[mid].append(json.loads(body))
        exports = {'导师知识库.jsonl': [], '导师分类索引.jsonl': [], '导师详情.jsonl': []}
        from baoyan.modules.mentor_matching.library.importer import MentorInput
        for mid, body, classification in db.execute('select id,body,classification from mentors order by id'):
            m = json.loads(body)
            MentorInput.model_validate(m)
            exports['导师知识库.jsonl'].append(m)
            exports['导师分类索引.jsonl'].append(json.loads(classification))
            exports['导师详情.jsonl'].append({**m, 'reviews': reviews[mid]})
        hashes = {}
        for name, rows in exports.items():
            path = target / name
            with path.open('w', encoding='utf-8') as stream:
                for row in rows:
                    stream.write(canonical(row) + '\n')
            hashes[name] = sha256(path.read_bytes()).hexdigest()
        return hashes


def plan(pending, masters):
    groups = defaultdict(list)
    existing = defaultdict(list)
    for m in masters:
        existing[(norm(m['institution']), norm(m['name']), norm(m.get('department')))].append(m)
    for row in pending:
        groups[(norm(row['institution']), norm(row['name']), norm(row.get('department')))].append(row)
    additions, links, quarantine = [], [], []
    url_owners = defaultdict(set)
    for identity, items in groups.items():
        for item in items:
            for e in item['provenance']:
                if urlkey(e.get('official_url')):
                    url_owners[urlkey(e['official_url'])].add(identity)
    for m in masters:
        if urlkey(m.get('official_profile')):
            url_owners[urlkey(m['official_profile'])].add((norm(m['institution']), norm(m['name']), norm(m.get('department'))))
    by_id = {m['id']: m for m in masters}
    for identity, items in sorted(groups.items()):
        provenance = [e for item in items for e in item['provenance']]
        pending_ids = {item['pending_id'] for item in items}
        homepages = {urlkey(e.get('official_url')) for e in provenance if urlkey(e.get('official_url'))}
        # A user-approved batch is not a same-person mapping. Preserve the
        # distinct identity keys encoded by staging pending IDs.
        if len(pending_ids) > 1 or len(homepages) > 1:
            quarantine.append({'identity': identity, 'pending_ids': sorted(pending_ids),
                               'reason': 'distinct_source_identities_require_same_person_review'})
            continue
        if not provenance or not all(valid_source(e) for e in provenance):
            quarantine.append({'identity': identity, 'pending_ids': sorted(pending_ids),
                               'reason': 'missing_or_invalid_official_directory_provenance'})
            continue
        if not all(identity) or any(len(url_owners[urlkey(e.get('official_url'))]) > 1 for e in provenance if urlkey(e.get('official_url'))):
            quarantine.append({'identity': identity, 'pending_ids': [i['pending_id'] for i in items],
                               'reason': 'missing_identity_or_shared_homepage'})
            continue
        if len(existing.get(identity, [])) > 1:
            quarantine.append({'identity': identity, 'reason': 'existing_identity_ambiguous'})
            continue
        if existing.get(identity):
            matched = existing[identity][0]
            admitted_ids = set(matched.get('admission_provenance', {}).get('pending_ids', []))
            if admitted_ids != pending_ids:
                quarantine.append({'identity': identity, 'pending_ids': sorted(pending_ids),
                                   'reason': 'existing_identity_requires_explicit_mapping'})
                continue
            mid = matched['id']
        else:
            mid = 'D' + fingerprint(list(identity))[:24]
            if mid in by_id:
                raise ValueError('Stable ID collision')
            source = items[0]
            claims = [claim['data'] for item in items for claim in item['directory_claims']]
            values = defaultdict(set)
            mappings = {'directions': 'research_summary', 'title': 'title', 'education': 'education',
                        'career': 'career', 'honors': 'honors'}
            for d in claims:
                for field, origin in mappings.items():
                    value = text(d.get(origin))
                    if value and not content_issues(field, value, d):
                        values[field].add(value)
            urls = sorted({e['official_url'] for e in provenance if official(e.get('official_url'))})
            mentor = {'id': mid, 'name': source['name'], 'institution': source['institution'],
                      'department': source['department'], 'institution_type': '',
                      'domain': '', 'directions': '', 'title': '', 'education': '', 'career': '', 'honors': '',
                      'official_profile': urls[0] if len(urls) == 1 else '',
                      'schema_version': 2, 'batch': 'approved-directory-admission',
                      'admissions_status': 'not_checked',
                      'limitations': '目录身份经用户批准准入；来源日期见证据，当前任职及招生状态未重新联网核验。',
                      'additional_sources': [{'label': '官网师资目录', 'url': e['directory_url'],
                                              'checked_on': e['source_checked_on']} for e in provenance],
                      'review_evidence': {'status': 'not_found_in_kb', 'indexed_review_count': 0,
                                         'message': '未找到对应导师评价信息，可联网搜索', 'sources': []},
                      'admission_provenance': {'approval': 'user_approved_pending_profiles',
                                              'pending_ids': [i['pending_id'] for i in items],
                                              'source_locations': provenance}}
            for field, candidates in values.items():
                if len(candidates) == 1:
                    mentor[field] = next(iter(candidates))
            # Keep broad directory discipline labels separate from individual research.
            domains = sorted({str(d['discipline']) for d in claims if d.get('discipline')})
            mentor['domain'] = ' / '.join(domains)
            additions.append(mentor)
        links.extend({'mentor_id': mid, 'line': e['line'], 'record_hash': e['record_hash']} for e in provenance)
    return additions, links, quarantine


def build(source, stage, destination, version):
    if not version or len(version) > 80 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in version):
        raise ValueError('Invalid version')
    source_hash = sha256((source / 'mentors.sqlite3').read_bytes()).hexdigest()
    stage_manifest = json.loads((stage / 'manifest.json').read_text(encoding='utf-8'))
    if stage_manifest.get('inputs', {}).get('database') != source_hash:
        raise ValueError('Stage belongs to a different source database')
    if 'pending-profiles.jsonl' not in stage_manifest.get('outputs', {}):
        raise ValueError('Missing approved pending profiles hash')
    for name, expected in stage_manifest['outputs'].items():
        if Path(name).name != name or '/' in name or '\\' in name:
            raise ValueError('Unsafe stage filename')
        if sha256((stage / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Stage input hash mismatch')
    pending = read_rows(stage / 'pending-profiles.jsonl')
    target = destination / 'versions' / version
    if target.exists():
        raise ValueError('Version already exists')
    with closing(sqlite3.connect((source / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as old:
        masters = [json.loads(body) for body, in old.execute('select body from mentors')]
        additions, links, quarantine = plan(pending, masters)
    target.mkdir(parents=True)
    try:
        shutil.copytree(source / 'attachments', target / 'attachments')
        database = target / 'mentors.sqlite3'
        with closing(sqlite3.connect((source / 'mentors.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as old:
            with closing(sqlite3.connect(database)) as db:
                old.backup(db)
                db.execute('pragma foreign_keys=on')
                with db:
                    for m in additions:
                        classification = {'mentor_id': m['id'], 'name': m['name'], 'institution': m['institution'],
                            'department': m['department'], 'discipline_groups': [], 'discipline_tags': [],
                            'official_profile_present': bool(m['official_profile']), 'research_direction_present': bool(m['directions']),
                            'review_index_count': 0, 'admissions_status': 'not_checked'}
                        db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',
                            (m['id'], m['name'], norm(m['name']), m['institution'], m['department'], 'unknown', None,
                             canonical(m), canonical(classification)))
                    for link in links:
                        record = db.execute('select body,mentor_id from records where id=? and kind=?',
                                            (f"directory-{link['line']}", 'directory')).fetchone()
                        if not record or fingerprint(json.loads(record[0])) != link['record_hash']:
                            raise ValueError('Directory record mismatch')
                        if record[1] not in {None, link['mentor_id']}:
                            raise ValueError('Existing directory link conflict')
                        db.execute('update records set mentor_id=? where id=?', (link['mentor_id'], f"directory-{link['line']}"))
                    aliases = db.execute('select keyword_id,alias from keyword_aliases').fetchall()
                    from baoyan.modules.mentor_matching.library.terms import contains_term
                    for m in additions:
                        for field in ('directions', 'domain'):
                            for kid, alias in aliases:
                                if contains_term(m[field], alias):
                                    db.execute('insert or ignore into mentor_keywords values(?,?,?,?)', (m['id'], kid, field, m[field]))
                    db.execute('update metadata set value=? where key=?', (canonical(version), 'dataset_version'))
                    counts = {'mentors': len(masters) + len(additions)}
                    for kind, count in db.execute('select kind,count(*) from records group by kind'):
                        counts[kind] = count
                    db.execute('update metadata set value=? where key=?', (canonical(counts), 'counts'))
                assert db.execute('pragma integrity_check').fetchone()[0] == 'ok'
                assert not db.execute('pragma foreign_key_check').fetchall()
                for mid, body, classification in old.execute('select id,body,classification from mentors'):
                    assert db.execute('select body,classification from mentors where id=?', (mid,)).fetchone() == (body, classification)
                assert not plan(pending, masters + additions)[0]
                for table in ('records', 'attachments', 'mentor_aliases'):
                    assert db.execute(f'select count(*) from {table}').fetchone() == old.execute(f'select count(*) from {table}').fetchone()
        assert source_hash == sha256((source / 'mentors.sqlite3').read_bytes()).hexdigest()
        manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
        manifest.update(dataset_version=version, counts=counts, database_sha256=sha256(database.read_bytes()).hexdigest(),
                        created_at=datetime.now(timezone.utc).isoformat(),
                        admission={'source_database_sha256': source_hash, 'added_mentors': len(additions),
                                   'linked_directory_rows': len(links), 'quarantined_identities': len(quarantine),
                                   'replay_added_mentors': 0, 'old_mentor_bodies_unchanged': len(masters),
                                   'stage_manifest_sha256': sha256((stage / 'manifest.json').read_bytes()).hexdigest()})
        manifest['snapshot_exports'] = export_snapshot(target)
        (target / 'admission-quarantine.json').write_text(canonical(quarantine) + '\n', encoding='utf-8')
        # Publish readiness last: a failed export must never leave a ready manifest.
        (target / 'manifest.json').write_text(canonical(manifest) + '\n', encoding='utf-8')
        print(canonical(manifest['admission']))
        return manifest
    except BaseException:
        (target / 'manifest.json').unlink(missing_ok=True)
        # Leave a failed build clearly unactivatable; preserve diagnostic evidence.
        (target / 'BUILD_FAILED').write_text('Do not activate this incomplete version', encoding='utf-8')
        raise


if __name__ == '__main__':
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--stage', type=Path, required=True)
    p.add_argument('--destination', type=Path, required=True)
    p.add_argument('--version', required=True)
    a = p.parse_args()
    build(a.source, a.stage, a.destination, a.version)
