"""Stage evidence-backed directory proposals; never mutates a library or creates mentors."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
from pathlib import Path
import sqlite3
import unicodedata
from urllib.parse import urlsplit, urlunsplit


RULE = 'official-directory-delta-v2'
FIELDS = {'directions': 'research_summary', 'title': 'title', 'education': 'education',
          'career': 'career', 'honors': 'honors'}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def fingerprint(value):
    return sha256(canonical(value).encode()).hexdigest()


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split()).casefold()


def official(url):
    if not isinstance(url, str):
        return False
    p = urlsplit(url)
    host = (p.hostname or '').lower()
    return (p.scheme in {'http', 'https'} and not p.username and not p.password
            and any(host.endswith('.' + suffix) for suffix in ('edu.cn', 'ac.cn', 'cas.cn', 'edu.hk')))


def urlkey(url):
    if not official(url):
        return None
    p = urlsplit(url)
    return urlunsplit(('', p.netloc.lower(), p.path.rstrip('/'), p.query, ''))


def text(value):
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        value = '\n'.join(value)
    if not isinstance(value, str) or norm(value) in {'', 'unknown', '暂无', '未知', '未提供', '无', '待核实', '未核实'}:
        return None
    return value.strip()


def read_rows(path):
    with path.open(encoding='utf-8-sig') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def content_issues(field, value, data):
    issues = []
    if field == 'directions' and ('所列专业方向' in value or
                                  data.get('research_summary_kind') in {'program_scope', 'admission_direction'}):
        issues.append('program_directory_direction_not_individual_research')
    if field == 'title' and (len(value) > 40 or not re.search(r'教授|研究员|讲师|助教|工程师|Professor|Lecturer|Research', value, re.I)):
        issues.append('title_contains_biography_or_unrecognized_rank')
    if field == 'education' and (len(value) > 800 or re.search(r'研究方向|科研项目|联系方式|E\s*-?\s*Mail|主要论文', value, re.I)):
        issues.append('education_contains_mixed_profile_content')
    if data.get('profile_status') in {'insufficient_visible_content', 'failed', 'error'}:
        issues.append('source_profile_content_not_verified')
    return issues


def write_rows(path, rows):
    with path.open('w', encoding='utf-8') as stream:
        for row in rows:
            stream.write(canonical(row) + '\n')


def prepare(directory, mentors):
    index, urls = defaultdict(list), defaultdict(set)
    for mentor in mentors:
        index[(norm(mentor['institution']), norm(mentor['name']))].append(mentor)
        if urlkey(mentor.get('official_profile')):
            urls[urlkey(mentor['official_profile'])].add(mentor['id'])
    for row in directory:
        if urlkey(row.get('official_url')):
            urls[urlkey(row['official_url'])].add((norm(row['school']), norm(row['teacher_name'])))
    associations, conflicts, pending, proposals = [], [], {}, {}
    for number, row in enumerate(directory, 1):
        raw = row.get('data_json')
        data = json.loads(raw) if isinstance(raw, str) else raw or {}
        if not isinstance(data, dict):
            raise ValueError(f'data_json must be an object at line {number}')
        evidence = {'line': number, 'record_hash': fingerprint(row), 'school': row['school'],
                    'name': row['teacher_name'], 'department': row['department'],
                    'official_url': row.get('official_url'), 'directory_url': row.get('directory_url'),
                    'source_checked_on': row.get('checked_on')}
        possible = index.get((norm(row['school']), norm(row['teacher_name'])), [])
        if not possible:
            key = fingerprint([norm(row['school']), norm(row['teacher_name']), norm(row['department']), row.get('identity_key')])
            item = pending.setdefault(key, {'pending_id': 'pending-' + key, 'name': row['teacher_name'],
                 'institution': row['school'], 'department': row['department'], 'status': 'pending_identity_review',
                 'provenance': [], 'directory_claims': []})
            item['provenance'].append(evidence)
            item['directory_claims'].append({'line': number, 'data': data})
            continue
        reason = None
        if len(possible) != 1:
            reason = 'school_name_collision'
        else:
            mentor = possible[0]
            if not norm(row['department']) or norm(row['department']) != norm(mentor.get('department')):
                reason = 'department_missing_or_mismatch'
            key = urlkey(row.get('official_url'))
            identities = {v for v in urls.get(key, set()) if isinstance(v, tuple)}
            owners = {v for v in urls.get(key, set()) if isinstance(v, str)}
            if len(identities) > 1 or owners - {mentor['id']}:
                reason = 'homepage_shared_across_identities'
            if not official(row.get('directory_url')) or not row.get('checked_on'):
                reason = 'missing_official_directory_provenance'
        if reason:
            conflicts.append({'reason': reason, 'candidate_ids': [m['id'] for m in possible], 'evidence': evidence})
            continue
        association = {'mentor_id': mentor['id'], 'method': 'exact_school_name_department',
                       'status': 'identity_supported_not_human_reviewed', 'evidence': evidence}
        associations.append(association)
        candidates = {dest: text(data.get(source)) for dest, source in FIELDS.items()}
        candidates['official_profile'] = row.get('official_url') if official(row.get('official_url')) else None
        for field, value in candidates.items():
            if not value:
                continue
            source_url = row.get('official_url') or row.get('directory_url')
            if not official(source_url):
                continue
            previous = mentor.get(field)
            if norm(previous) == norm(value):
                continue
            operation = 'fill_missing' if not text(previous) else 'existing_value_conflict'
            issues = content_issues(field, value, data)
            if issues and operation == 'fill_missing':
                operation = 'source_content_requires_review'
            key = fingerprint([mentor['id'], field, norm(value)])
            item = proposals.setdefault(key, {'proposal_id': key, 'mentor_id': mentor['id'], 'field': field,
                      'old_value': previous, 'proposed_value': value, 'operation': operation,
                      'status': 'pending_review', 'provenance': [],
                      'content_issues': issues,
                      'source_field': 'official_url' if field == 'official_profile' else FIELDS[field]})
            item['content_issues'] = sorted(set(item['content_issues']) | set(issues))
            if item['content_issues'] and item['operation'] == 'fill_missing':
                item['operation'] = 'source_content_requires_review'
            item['provenance'].append({**evidence, 'field_source_url': source_url,
                      'source_profile_status': data.get('profile_status'),
                      'source_review_status': data.get('review_status'),
                      'research_summary_kind': data.get('research_summary_kind')})
    by_field = defaultdict(set)
    for item in proposals.values():
        by_field[(item['mentor_id'], item['field'])].add(norm(item['proposed_value']))
    for item in proposals.values():
        if len(by_field[(item['mentor_id'], item['field'])]) > 1:
            item['operation'] = 'multiple_source_value_conflict'
    proposals = sorted(proposals.values(), key=lambda x: x['proposal_id'])
    summary = {'directory_rows': len(directory), 'master_mentors': len(mentors),
       'supported_association_rows': len(associations), 'supported_mentors': len({a['mentor_id'] for a in associations}),
       'identity_conflict_rows': len(conflicts), 'outside_master_rows': sum(len(x['provenance']) for x in pending.values()),
       'pending_profiles': len(pending), 'field_proposals': len(proposals),
       'fill_missing_fields': dict(Counter(p['field'] for p in proposals if p['operation'] == 'fill_missing')),
       'operations': dict(Counter(p['operation'] for p in proposals)),
       'content_issue_proposals': sum(bool(p['content_issues']) for p in proposals),
       'new_formal_mentors': 0, 'applied_fields': 0}
    assert summary['supported_association_rows'] + summary['identity_conflict_rows'] + summary['outside_master_rows'] == len(directory)
    return {'associations': associations, 'identity-conflicts': conflicts,
            'pending-profiles': sorted(pending.values(), key=lambda x: x['pending_id']),
            'field-proposals': proposals}, summary


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    hashes = {key: sha256(path.read_bytes()).hexdigest() for key, path in
              [('directory', args.directory), ('database', args.database)]}
    with sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        mentors = [json.loads(body) for (body,) in db.execute('select body from mentors order by id')]
    results, summary = prepare(read_rows(args.directory), mentors)
    assert hashes['directory'] == sha256(args.directory.read_bytes()).hexdigest()
    assert hashes['database'] == sha256(args.database.read_bytes()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=False)
    outputs = {}
    for name, rows in results.items():
        path = args.output / (name + '.jsonl')
        write_rows(path, rows)
        outputs[path.name] = sha256(path.read_bytes()).hexdigest()
    manifest = {'rule': RULE, 'inputs': hashes, 'summary': summary, 'outputs': outputs,
                'source_currentness': 'source_dates_preserved_not_live_reverified'}
    (args.output / 'manifest.json').write_text(canonical(manifest) + '\n', encoding='utf-8')
    print(canonical(summary))


if __name__ == '__main__':
    main()
