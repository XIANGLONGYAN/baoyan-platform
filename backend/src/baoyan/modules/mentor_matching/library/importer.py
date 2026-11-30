"""Offline delivery audit and immutable SQLite build. Never edits source files."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unicodedata
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, text


FILES = {
    'mentors': '导师知识库.jsonl', 'classifications': '导师分类索引.jsonl',
    'details': '导师详情.jsonl', 'reviews': '导师评价索引.jsonl',
    'review_sources': '导师评价来源.jsonl', 'directory': '官网师资目录.jsonl',
    'admissions': '年度招生证据.jsonl',
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())


def safe_file(root: Path, relative: str):
    """Reject absolute, traversal and symlink components, including Windows paths."""
    if not relative or '\\' in relative or ':' in relative or relative.startswith('/'):
        raise ValueError('Unsafe relative source path')
    parts = Path(relative).parts
    if any(p in {'.', '..'} for p in parts):
        raise ValueError('Unsafe relative source path')
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink source not allowed')
    resolved = current.resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise ValueError('Source file missing or outside delivery')
    return resolved


class MentorInput(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    name: str = Field(min_length=1, max_length=300)
    institution: str = Field(min_length=1, max_length=500)
    department: str | None = None


def read_rows(root, name):
    rows = []
    for number, line in enumerate(safe_file(root, name).read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f'{name}:{number}: expected object')
        rows.append(row)
    return rows


def audit(root: Path):
    root = root.resolve()
    errors, warnings, hashes = [], [], {}
    try:
        for line in safe_file(root, 'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():
                continue
            expected, relative = line.split(None, 1)
            relative = relative.strip()
            if relative in hashes or not re.fullmatch(r'[a-f0-9]{64}', expected):
                raise ValueError('Invalid or duplicate checksum entry')
            actual = hashlib.sha256(safe_file(root, relative).read_bytes()).hexdigest()
            hashes[relative] = actual
            if actual != expected:
                errors.append({'code': 'HASH_MISMATCH', 'file': relative})
        for required in FILES.values():
            if required not in hashes:
                errors.append({'code': 'UNHASHED_INPUT', 'file': required})
        rows = {key: read_rows(root, filename) for key, filename in FILES.items()}
    except (ValueError, OSError) as exc:
        return {'ready': False, 'errors': [{'code': 'DELIVERY_INVALID', 'message': str(exc)}]}, None
    ids, mentors = set(), {}
    for row in rows['mentors']:
        try:
            MentorInput.model_validate(row)
        except ValueError:
            errors.append({'code': 'MENTOR_SCHEMA', 'id': row.get('id')})
            continue
        if row['id'] in ids:
            errors.append({'code': 'DUPLICATE_ID', 'id': row['id']})
        ids.add(row['id'])
        mentors[row['id']] = row
    for key in ('classifications', 'reviews', 'review_sources'):
        for row in rows[key]:
            if row.get('mentor_id') not in ids:
                errors.append({'code': 'ORPHAN', 'table': key, 'id': row.get('mentor_id')})
    classified = [r.get('mentor_id') for r in rows['classifications']]
    if set(classified) != ids or len(classified) != len(set(classified)):
        errors.append({'code': 'CLASSIFICATION_ID_SET'})
    for row in rows['classifications']:
        mentor = mentors.get(row.get('mentor_id'))
        if mentor and any(normalize(row.get(k)) != normalize(mentor.get(k)) for k in ('name', 'institution')):
            errors.append({'code': 'CLASSIFICATION_IDENTITY', 'id': row.get('mentor_id')})
    review_map = {}
    for row in rows['reviews']:
        review_map.setdefault(row['mentor_id'], []).append(row)
        mentor = mentors.get(row['mentor_id'], {})
        if row.get('source_school') and normalize(row['source_school']) != normalize(mentor.get('institution')):
            warnings.append({'code': 'REVIEW_SCHOOL_RECHECK', 'id': row['mentor_id']})
    details = {}
    for row in rows['details']:
        mid = row.get('id')
        if mid in details:
            errors.append({'code': 'DETAIL_DUPLICATE', 'id': mid})
        details[mid] = row
        if {k: v for k, v in row.items() if k != 'reviews'} != mentors.get(mid):
            errors.append({'code': 'DETAIL_MENTOR_MISMATCH', 'id': mid})
        # Preserve order-independent equality, including duplicate records.
        if Counter(map(canonical, row.get('reviews', []))) != Counter(map(canonical, review_map.get(mid, []))):
            errors.append({'code': 'DETAIL_REVIEWS_MISMATCH', 'id': mid})
    if set(details) != ids:
        errors.append({'code': 'DETAIL_ID_SET'})
    attachments = {name: value for name, value in hashes.items() if name.startswith('attachments/')}
    for table in ('mentors', 'reviews', 'review_sources'):
        def walk(value):
            if isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
            elif isinstance(value, str):
                if value.startswith('file:'):
                    errors.append({'code': 'LOCAL_FILE_URL', 'table': table})
                if value.startswith('attachments/') and value not in attachments:
                    errors.append({'code': 'UNREGISTERED_ATTACHMENT', 'file': value})
        for row in rows[table]:
            walk(row)
    report = {
        'ready': not errors, 'hash_count': len(hashes), 'hashes': hashes,
        'counts': {key: len(value) for key, value in rows.items()},
        'mentors_with_reviews': len(review_map), 'errors': errors, 'warnings': warnings,
        'workbook_identity_audit': 'not_run',
        'duplicate_names': sum(v > 1 for v in Counter(normalize(m['name']) for m in mentors.values()).values()),
        'unlisted_files': sorted(str(p.relative_to(root)).replace('\\', '/') for p in root.rglob('*')
                                 if p.is_file() and p.name != 'SHA256SUMS.txt'
                                 and str(p.relative_to(root)).replace('\\', '/') not in hashes),
    }
    return report, rows


DDL = '''
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE mentors(id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized_name TEXT NOT NULL,
 institution TEXT NOT NULL, department TEXT NOT NULL, scope TEXT NOT NULL, city TEXT,
 body TEXT NOT NULL, classification TEXT NOT NULL);
CREATE INDEX mentor_name ON mentors(normalized_name);
CREATE INDEX mentor_institution ON mentors(institution,department);
CREATE INDEX mentor_scope ON mentors(scope,city);
CREATE TABLE mentor_aliases(mentor_id TEXT REFERENCES mentors(id), alias TEXT NOT NULL,
 normalized_alias TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(mentor_id,normalized_alias));
CREATE INDEX mentor_alias_search ON mentor_aliases(normalized_alias);
CREATE TABLE records(id TEXT PRIMARY KEY, kind TEXT NOT NULL, mentor_id TEXT REFERENCES mentors(id), body TEXT NOT NULL);
CREATE INDEX record_mentor ON records(mentor_id,kind);
CREATE TABLE attachments(id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE research_keywords(id TEXT PRIMARY KEY, canonical_name TEXT NOT NULL, category TEXT NOT NULL);
CREATE TABLE keyword_aliases(keyword_id TEXT REFERENCES research_keywords(id), alias TEXT NOT NULL,
 normalized_alias TEXT NOT NULL, PRIMARY KEY(keyword_id,normalized_alias));
CREATE TABLE mentor_keywords(mentor_id TEXT REFERENCES mentors(id), keyword_id TEXT REFERENCES research_keywords(id),
 field_path TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(mentor_id,keyword_id,field_path));
'''


def build(root: Path, destination: Path, version: str, *, registry=None, keywords=None, aliases=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', version):
        raise ValueError('Invalid dataset version')
    report, rows = audit(root)
    if not report['ready']:
        raise ValueError('Delivery failed audit; run --check and inspect the report')
    from .workbooks import verify_locations
    workbook_report = verify_locations(root, rows)
    report['workbook_identity_audit'] = workbook_report
    if workbook_report['errors']:
        raise ValueError('Workbook identity audit failed')
    versions = destination / 'versions'
    versions.mkdir(parents=True, exist_ok=True)
    target = versions / version
    if target.exists():
        raise ValueError('Version exists; immutable builds cannot be overwritten')
    registry, aliases = registry or {}, aliases or []
    from .vocabulary import load_keywords, validate_keywords, VERSION as vocabulary_version
    if keywords is None:
        keywords = load_keywords()
        vocabulary_release = vocabulary_version
    else:
        vocabulary_release = 'custom'
    validate_keywords(keywords)
    staging = Path(tempfile.mkdtemp(prefix='.build-', dir=versions))
    engine = None
    try:
        database = staging / 'mentors.sqlite3'
        engine = create_engine('sqlite:///' + database.as_posix())
        with engine.begin() as connection:
            connection.exec_driver_sql('PRAGMA foreign_keys=ON')
            for statement in DDL.split(';'):
                if statement.strip():
                    connection.exec_driver_sql(statement)
            metadata = {'dataset_version': version, 'schema_version': 1,
                        'dictionary_version': digest(canonical(keywords)), 'vocabulary_release': vocabulary_release,
                        'registry_version': digest(canonical(registry)),
                        'mentor_alias_version': digest(canonical(aliases)),
                        'normalization_version': 'nfkc-casefold-space-v1', 'counts': report['counts']}
            for key, value in metadata.items():
                connection.execute(text('INSERT INTO metadata VALUES(:k,:v)'), {'k': key, 'v': canonical(value)})
            classification = {r['mentor_id']: r for r in rows['classifications']}
            for row in rows['mentors']:
                location = registry.get(row['institution'], {})
                scope = location.get('scope', 'unknown')
                if scope not in {'domestic', 'foreign', 'unknown'}:
                    raise ValueError('Invalid institution scope')
                if scope != 'unknown' and not location.get('evidence'):
                    raise ValueError('Institution scope requires evidence')
                connection.execute(text('INSERT INTO mentors VALUES(:id,:name,:normalized,:institution,:department,:scope,:city,:body,:classification)'),
                    {'id': row['id'], 'name': row['name'], 'normalized': normalize(row['name']),
                     'institution': row['institution'], 'department': row.get('department') or '',
                     'scope': scope, 'city': location.get('city'), 'body': canonical(row),
                     'classification': canonical(classification[row['id']])})
            for alias in aliases:
                if alias.get('review_status') != 'verified' or not alias.get('evidence') or not normalize(alias.get('alias')):
                    raise ValueError('Mentor aliases require verified identity evidence')
                connection.execute(text('INSERT INTO mentor_aliases VALUES(:mentor,:alias,:normalized,:evidence)'),
                    {'mentor': alias['mentor_id'], 'alias': alias['alias'], 'normalized': normalize(alias['alias']),
                     'evidence': canonical(alias['evidence'])})
            identity_index = {}
            for mentor in rows['mentors']:
                identity_index.setdefault((normalize(mentor['institution']), normalize(mentor['name'])), []).append(mentor)
            for kind in ('reviews', 'review_sources', 'directory', 'admissions'):
                for i, row in enumerate(rows[kind]):
                    linked = row.get('mentor_id')
                    if kind in {'directory', 'admissions'} and row.get('teacher_name'):
                        possible = identity_index.get((normalize(row.get('school')), normalize(row['teacher_name'])), [])
                        # Link only a unique identity whose supplied department agrees.
                        dept = normalize(row.get('department') or row.get('admission_unit'))
                        possible = [m for m in possible if not dept or normalize(m.get('department')) == dept]
                        if len(possible) == 1:
                            linked = possible[0]['id']
                    connection.execute(text('INSERT INTO records VALUES(:id,:kind,:mentor,:body)'),
                        {'id': f'{kind}-{i+1}', 'kind': kind, 'mentor': linked, 'body': canonical(row)})
            for relative, checksum in report['hashes'].items():
                if relative.startswith('attachments/'):
                    attachment = safe_file(root, relative)
                    (staging / relative).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(attachment, staging / relative)
                    connection.execute(text('INSERT INTO attachments VALUES(:id,:path,:hash)'),
                        {'id': 'att-' + digest(relative)[:24], 'path': relative, 'hash': checksum})
            from .terms import contains_term
            for keyword in keywords:
                connection.execute(text('INSERT INTO research_keywords VALUES(:id,:name,:category)'),
                    {'id': keyword['keyword_id'], 'name': keyword['canonical_name'], 'category': keyword['category']})
                aliases = {normalize(v): v for v in [keyword['canonical_name'], *keyword.get('aliases', [])]}
                for normalized, alias in aliases.items():
                    connection.execute(text('INSERT INTO keyword_aliases VALUES(:id,:alias,:normalized)'),
                        {'id': keyword['keyword_id'], 'alias': alias, 'normalized': normalized})
                for mentor in rows['mentors']:
                    for field in ('directions', 'domain'):
                        value = str(mentor.get(field) or '')
                        if any(contains_term(value, alias) for alias in aliases):
                            connection.execute(text('INSERT INTO mentor_keywords VALUES(:mentor,:keyword,:field,:evidence)'),
                                {'mentor': mentor['id'], 'keyword': keyword['keyword_id'], 'field': field, 'evidence': value})
            if connection.exec_driver_sql('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Foreign key audit failed')
            if connection.exec_driver_sql('PRAGMA integrity_check').scalar() != 'ok':
                raise ValueError('SQLite integrity audit failed')
        engine.dispose()
        engine = None
        report['dataset_version'] = version
        report['created_at'] = datetime.now(timezone.utc).isoformat()
        report['database_sha256'] = hashlib.sha256(database.read_bytes()).hexdigest()
        (staging / 'manifest.json').write_text(canonical(report), encoding='utf-8')
        for file in staging.rglob('*'):
            if file.is_file():
                file.chmod(0o600)
        staging.rename(target)
        return report
    finally:
        if engine:
            engine.dispose()
        if staging.exists():
            shutil.rmtree(staging)


def activate(destination: Path, version: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', version):
        raise ValueError('Invalid version')
    root = destination / 'versions' / version
    report = json.loads(safe_file(root, 'manifest.json').read_text(encoding='utf-8'))
    checksum = hashlib.sha256(safe_file(root, 'mentors.sqlite3').read_bytes()).hexdigest()
    if not report.get('ready') or checksum != report['database_sha256']:
        raise ValueError('Version not ready or database changed')
    temporary = destination / ('.current-' + os.urandom(8).hex())
    try:
        temporary.write_text(canonical({'dataset_version': version}), encoding='utf-8')
        os.replace(temporary, destination / 'current.json')
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--version')
    parser.add_argument('--registry', type=Path)
    parser.add_argument('--keywords', type=Path)
    parser.add_argument('--aliases', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--activate', action='store_true')
    parser.add_argument('--workbooks', action='store_true', help='Also verify physical workbook identity locations')
    args = parser.parse_args()
    if args.activate:
        if not args.destination or not args.version:
            parser.error('--activate requires --destination and --version')
        activate(args.destination, args.version)
        report = {'activated': args.version}
    else:
        if not args.source:
            parser.error('--source required')
        report, rows = audit(args.source)
        if args.workbooks and rows is not None:
            from .workbooks import verify_locations
            report['workbook_identity_audit'] = verify_locations(args.source, rows)
            report['ready'] = report['ready'] and not report['workbook_identity_audit']['errors']
        if not args.check and report['ready']:
            if not args.destination or not args.version:
                parser.error('build requires --destination and --version')
            report = build(args.source, args.destination, args.version,
                registry=json.loads(args.registry.read_text(encoding='utf-8')) if args.registry else None,
                keywords=json.loads(args.keywords.read_text(encoding='utf-8')) if args.keywords else None,
                aliases=json.loads(args.aliases.read_text(encoding='utf-8')) if args.aliases else None)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(canonical(report), encoding='utf-8')
    print(canonical({k: v for k, v in report.items() if k not in {'hashes', 'warnings'}}))
    return 0 if report.get('ready', args.activate) else 1


if __name__ == '__main__':
    raise SystemExit(main())
