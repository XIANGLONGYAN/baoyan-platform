"""Read-only, replayable workbook staging. Never writes the production library.

Exact identity matches are candidates only. A reviewer's decision is required
before a staged record can become a delta. All original cells remain private.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata


RULE_VERSION = 'workbook-stage-v1'
IDENTITY = {'name': ('姓名', '教师名'), 'institution': ('学校',),
            'department': ('学院', '专业', '院系')}
NARRATIVE = {'评价', '学术水平', '师生关系', '学生前途', '科研经费',
             '学生补助', '工作时间', '导师性格', '确认认识导师', '招生'}


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split())


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), default=str).encode()).hexdigest()


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.hidden += 1
        if tag in {'br', 'p', 'div', 'li'}:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in {'script', 'style'} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(value):
    parser = PlainText()
    parser.feed(str(value or ''))
    return '\n'.join(norm(x) for x in ''.join(parser.parts).splitlines() if norm(x))


def sheets(path):
    if path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=False)
        try:
            for tab in book:
                yield tab.title, ([{'value': c.value, 'type': c.data_type}
                                   for c in row] for row in tab.iter_rows())
        finally:
            book.close()
    elif path.suffix.lower() == '.xls':
        import xlrd
        book = xlrd.open_workbook(path)
        try:
            for tab in book.sheets():
                yield tab.name, ([{'value': c.value, 'type': str(c.ctype)}
                                 for c in tab.row(i)] for i in range(tab.nrows))
        finally:
            book.release_resources()
    else:
        raise ValueError('Only .xls and .xlsx are accepted')


def read_jsonl(path):
    # str.splitlines also splits literal U+0085/U+2028 inside valid JSON strings.
    with path.open(encoding='utf-8-sig') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def write_rows(path, rows):
    with path.open('w', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')


def stage(files, mentors, output, aliases=None):
    # Alias map is explicit input, never inferred from workbook text.
    aliases = aliases or {}
    school = lambda value: aliases.get(norm(value), norm(value))
    index = defaultdict(list)
    for mentor in mentors:
        index[(school(mentor['institution']), norm(mentor['name']))].append(mentor)
    output.mkdir(parents=True, exist_ok=False)
    manifest = {'rule_version': RULE_VERSION, 'master_hash': digest(mentors),
                'aliases': aliases, 'inputs': [], 'sheets': []}
    records = []
    for path in sorted(files, key=lambda p: p.name):
        file_hash = sha256(path.read_bytes()).hexdigest()
        manifest['inputs'].append({'file': path.name, 'sha256': file_hash})
        for title, iterator in sheets(path):
            headers, positions = None, {}
            stats = {'file': path.name, 'sheet': title, 'nonempty_rows': 0,
                     'staged_rows': 0, 'unparsed_rows': 0}
            for number, cells in enumerate(iterator, 1):
                values = [c['value'] for c in cells]
                if not any(v is not None and str(v).strip() for v in values):
                    continue
                stats['nonempty_rows'] += 1
                labels = [norm(v) for v in values]
                if headers is None and any(x in labels for x in IDENTITY['name']) and '学校' in labels:
                    headers = labels
                    stats['header_row'] = number
                    positions = {key: next((i for i, h in enumerate(headers) if h in names), None)
                                 for key, names in IDENTITY.items()}
                    continue
                locator = {'file': path.name, 'sha256': file_hash, 'sheet': title, 'row': number}
                record = {'record_id': digest([path.name, file_hash, title, number]), 'locator': locator,
                          'raw_cells': cells, 'headers': headers, 'issues': []}
                if headers is None:
                    record.update(status='unparsed', issues=['header_not_found'])
                    stats['unparsed_rows'] += 1
                else:
                    get = lambda i: values[i] if i is not None and i < len(values) else ''
                    identity = {k: norm(get(i)) for k, i in positions.items()}
                    identity['institution'] = school(identity['institution'])
                    parts = [(h, plain(get(i))) for i, h in enumerate(headers) if h in NARRATIVE and plain(get(i))]
                    body = '\n\n'.join((v if h == '评价' else h + '：' + v) for h, v in parts)
                    candidates = index.get((identity['institution'], identity['name']), [])
                    record.update(identity=identity, text=body, text_hash=digest(norm(body)) if body else None,
                                  review_date=None, statement_type='anonymous_source_statement',
                                  candidates=[{'mentor_id': m['id'], 'department': m.get('department', '')} for m in candidates],
                                  status='identity_candidate' if len(candidates) == 1 else 'identity_conflict' if candidates else 'unmatched')
                    if not body:
                        record['issues'].append('no_narrative')
                    if any(c['type'] == 'f' for c in cells):
                        record['issues'].append('formula_cell')
                    if re.search(r'1[3-9]\d{9}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', body):
                        record['issues'].append('possible_personal_contact')
                    if candidates and (not identity['department'] or any(norm(m.get('department')) != identity['department'] for m in candidates)):
                        record['issues'].append('department_missing_or_mismatch')
                    stats['staged_rows'] += 1
                records.append(record)
            manifest['sheets'].append(stats)
        if sha256(path.read_bytes()).hexdigest() != file_hash:
            raise ValueError('Input changed while reading')
    groups = defaultdict(list)
    for row in records:
        if row.get('text_hash'):
            groups[row['text_hash']].append(row)
    for group in groups.values():
        identities = {(r['identity']['institution'], r['identity']['name']) for r in group}
        for row in group:
            row['duplicate_group_size'] = len(group)
            if len(identities) > 1:
                row['issues'].append('same_text_different_identity')
                row['status'] = 'text_identity_conflict'
    manifest['staged_hash'] = digest(records)
    manifest['batch_id'] = digest(manifest)
    manifest['counts'] = dict(Counter(r['status'] for r in records))
    manifest['counts'].update(parsed=len(records), narrative_rows=sum(len(g) for g in groups.values()),
                              unique_texts=len(groups), repeated_text_rows=sum(len(g)-1 for g in groups.values()))
    write_json(output / 'manifest.json', manifest)
    write_rows(output / 'staged.jsonl', records)
    # Small deterministic initial queue; no record is implicitly approved.
    queue = [r for r in records if r.get('text') and r['status'] == 'identity_candidate' and not r['issues']]
    seen, pilot = set(), []
    for row in queue:
        if row['text_hash'] in seen:
            continue
        seen.add(row['text_hash'])
        pilot.append({'record_id': row['record_id'], 'batch_id': manifest['batch_id'],
                      'mentor_id': row['candidates'][0]['mentor_id'], 'decision': 'pending',
                      'identity_evidence': '', 'reviewer': '', 'content_checked': False,
                      'permission': 'pending', 'locator': row['locator'],
                      'identity': row['identity'], 'text': row['text']})
        if len(pilot) == 100:
            break
    write_rows(output / 'pilot-review.jsonl', pilot)
    return manifest


def approved_delta(staged, decisions, manifest, mentors):
    if digest(staged) != manifest['staged_hash']:
        raise ValueError('Staged records changed; restage before reviewing')
    if digest(mentors) != manifest['master_hash']:
        raise ValueError('Master changed; restage before reviewing')
    rows = {r['record_id']: r for r in staged}
    ids = {m['id']: m for m in mentors}
    seen, result, text_owners = set(), {}, {}
    for decision in decisions:
        key = decision['record_id']
        if key in seen or decision['batch_id'] != manifest['batch_id']:
            raise ValueError('Duplicate decision or stale batch')
        seen.add(key)
        if decision['decision'] != 'approve':
            continue
        row = rows[key]
        mentor = ids[decision['mentor_id']]
        if (not decision.get('reviewer', '').strip() or not decision.get('identity_evidence', '').strip()
                or decision.get('content_checked') is not True or decision.get('permission') != 'private_display'):
            raise ValueError('Approval needs identity evidence, reviewer, content and permission checks')
        if not row.get('text') or 'same_text_different_identity' in row['issues'] or 'formula_cell' in row['issues'] or 'department_missing_or_mismatch' in row['issues']:
            raise ValueError('Unresolved text conflict or invalid narrative')
        identity = row['identity']
        canonical_school = manifest['aliases'].get(norm(mentor['institution']), norm(mentor['institution']))
        if (not norm(identity.get('department')) or
                (norm(identity['institution']), norm(identity['name']), norm(identity['department'])) !=
                (canonical_school, norm(mentor['name']), norm(mentor.get('department')))):
            raise ValueError('Identity outside exact candidates; separate identity resolution required')
        if text_owners.setdefault(row['text_hash'], mentor['id']) != mentor['id']:
            raise ValueError('Same text approved under different mentors')
        review_id = 'workbook-' + digest([mentor['id'], row['text_hash']])
        entry = result.setdefault(review_id, {'source_review_id': review_id, 'mentor_id': mentor['id'],
                                  'text': row['text'], 'content_status': 'body_available',
                                  'review_date': None, 'statement_type': 'anonymous_source_statement',
                                  'source_locations': [], 'approval_evidence': []})
        entry['approval_evidence'].append(decision)
        # Provenances require their own approval; do not inherit permission.
        if row['locator'] not in entry['source_locations']:
            entry['source_locations'].append(row['locator'])
    return list(result.values())


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--attachments', type=Path, required=True)
    parser.add_argument('--master', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--aliases', type=Path)
    parser.add_argument('--reviewed-stage', type=Path)
    parser.add_argument('--decisions', type=Path)
    args = parser.parse_args()
    if args.reviewed_stage:
        if not args.decisions:
            parser.error('--decisions is required for reviewed export')
        manifest = json.loads((args.reviewed_stage / 'manifest.json').read_text(encoding='utf-8'))
        delta = approved_delta(read_jsonl(args.reviewed_stage / 'staged.jsonl'),
                               read_jsonl(args.decisions), manifest, read_jsonl(args.master))
        args.output.mkdir(parents=True, exist_ok=False)
        write_rows(args.output / 'approved-delta.jsonl', delta)
        write_json(args.output / 'manifest.json', {'batch_id': manifest['batch_id'],
                                                  'delta_hash': digest(delta), 'reviews': len(delta)})
        print(json.dumps({'approved_reviews': len(delta)}))
        return
    files = [p for p in args.attachments.iterdir() if p.suffix.lower() in {'.xls', '.xlsx'}]
    if not files:
        parser.error('No workbook inputs')
    manifest = stage(files, read_jsonl(args.master), args.output,
                     json.loads(args.aliases.read_text(encoding='utf-8')) if args.aliases else None)
    print(json.dumps(manifest['counts'], ensure_ascii=False))


if __name__ == '__main__':
    main()
