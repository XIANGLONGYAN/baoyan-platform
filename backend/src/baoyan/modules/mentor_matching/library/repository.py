"""Read-only, version-pinned queries. No implicit version fallback."""
import json
from pathlib import Path
import re

from rapidfuzz import fuzz
from sqlalchemy import URL, create_engine, text
from sqlalchemy.pool import NullPool

from .importer import normalize, safe_file


class LibraryError(ValueError):
    def __init__(self, code, status=503):
        self.code, self.status = code, status
        super().__init__(code)


def visible_review(data):
    """Body access is opt-in per record; metadata remains available."""
    result = dict(data)
    if data.get('display_permission') != 'authenticated_display':
        for field in ('text', 'body', 'content', 'review_text'):
            result.pop(field, None)
    return result


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)

    def version(self, requested=None):
        try:
            version = requested or json.loads((self.root / 'current.json').read_text(encoding='utf-8'))['dataset_version']
            if not isinstance(version, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', version):
                raise ValueError('invalid version')
            root = self.root / 'versions' / version
            if root.is_symlink() or self.root.is_symlink() or (self.root / 'versions').is_symlink():
                raise ValueError('invalid version directory')
            report = json.loads(safe_file(root, 'manifest.json').read_text(encoding='utf-8'))
            if not report['ready'] or report['dataset_version'] != version:
                raise ValueError('not ready')
            safe_file(root, 'mentors.sqlite3')
            return version
        except (OSError, ValueError, KeyError):
            raise LibraryError('DATASET_VERSION_UNAVAILABLE' if requested else 'LIBRARY_NOT_READY', 409 if requested else 503) from None

    def query(self, version, sql, params=None):
        version = self.version(version)
        path = self.root / 'versions' / version / 'mentors.sqlite3'
        url = URL.create('sqlite', database='file:' + path.resolve().as_posix(), query={'mode': 'ro', 'uri': 'true'})
        engine = create_engine(url, poolclass=NullPool)
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql('PRAGMA query_only=ON')
                return [dict(row) for row in connection.execute(text(sql), params or {}).mappings()]
        except Exception as exc:
            from sqlalchemy.exc import SQLAlchemyError
            if isinstance(exc, SQLAlchemyError):
                raise LibraryError('LIBRARY_SCHEMA_UNAVAILABLE') from None
            raise
        finally:
            engine.dispose()

    def metadata(self, version=None):
        version = self.version(version)
        values = {r['key']: json.loads(r['value']) for r in self.query(version, 'SELECT * FROM metadata')}
        if values.get('schema_version') != 1 or values.get('dataset_version') != version:
            raise LibraryError('LIBRARY_SCHEMA_UNAVAILABLE')
        return values

    @staticmethod
    def summary(row, method='exact'):
        body = json.loads(row['body'])
        return {k: row[k] for k in ('id', 'name', 'institution', 'department', 'scope', 'city')} | {
            'title': str(body.get('title') or ''), 'directions': str(body.get('directions') or ''), 'match_method': method}

    def search(self, *, name='', institution='', department='', scope='all', version=None, page=1, page_size=20):
        version = self.version(version)
        clauses, params = [], {}
        institution = institution.strip()
        if institution:
            clauses.append('(instr(lower(institution), lower(:institution)) > 0 OR '
                           'instr(lower(department), lower(:institution)) > 0)')
            params['institution'] = institution
        if department:
            clauses.append('department=:department')
            params['department'] = department
        if scope != 'all':
            clauses.append('scope=:scope')
            params['scope'] = scope
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        ordering = ' ORDER BY normalized_name,institution,id'
        method = 'browse'
        if name:
            query = normalize(name)
            params['name'] = query
            identity_clause = '(normalized_name=:name OR id IN (SELECT mentor_id FROM mentor_aliases WHERE normalized_alias=:name))'
            selected_where = where + (' AND ' if where else ' WHERE ') + identity_clause
            selected = self.query(version, 'SELECT * FROM mentors' + selected_where + ordering, params)
            if selected:
                rows, method = selected, 'exact_or_verified_alias'
            else:
                if len(query) < 2:
                    return {'dataset_version': version, 'total': 0, 'page': page, 'items': [], 'warnings': []}
                # Fuzzy scans are bounded by delivery size and keep every requested scope filter.
                rows = self.query(version, 'SELECT * FROM mentors' + where + ordering, params)
                # Short Chinese names have low edit distance; only suggest, never auto-resolve.
                scored = [(fuzz.ratio(query, r['normalized_name']), r) for r in rows]
                rows = [r for score, r in sorted(scored, key=lambda x: (-x[0], x[1]['id'])) if score >= 65][:30]
                method = 'fuzzy_candidate'
        else:
            total = self.query(version, 'SELECT count(*) AS total FROM mentors' + where, params)[0]['total']
            rows = self.query(version, 'SELECT * FROM mentors' + where + ordering + ' LIMIT :limit OFFSET :offset',
                              params | {'limit': page_size, 'offset': (page-1)*page_size})
            return {'dataset_version': version, 'total': total, 'page': page,
                    'items': [self.summary(r, method) for r in rows], 'warnings': []}
        if len(rows) > 1:
            candidate_ids = {f'candidate_{index}': row['id'] for index, row in enumerate(rows)}
            placeholders = ', '.join(f':{key}' for key in candidate_ids)
            counts = self.query(version, f"""
                SELECT mentor_id, count(*) AS review_count
                FROM records
                WHERE kind='reviews' AND mentor_id IN ({placeholders})
                GROUP BY mentor_id
            """, candidate_ids)
            review_counts = {row['mentor_id']: row['review_count'] for row in counts}
            rows.sort(key=lambda row: -review_counts.get(row['id'], 0))
        total = len(rows)
        return {'dataset_version': version, 'total': total, 'page': page,
                'items': [self.summary(r, method) for r in rows[(page-1)*page_size:page*page_size]],
                'warnings': ['模糊结果仅供确认身份，不代表精确匹配。'] if method == 'fuzzy_candidate' else []}

    def row(self, mentor_id, version):
        rows = self.query(version, 'SELECT * FROM mentors WHERE id=:id', {'id': mentor_id})
        if not rows:
            raise LibraryError('MENTOR_NOT_FOUND', 404)
        return rows[0]

    def records(self, mentor_id, version, kind):
        self.row(mentor_id, version)
        rows = self.query(version, 'SELECT * FROM records WHERE mentor_id=:id AND kind=:kind ORDER BY id', {'id': mentor_id, 'kind': kind})
        return [{'id': r['id'], 'kind': r['kind'], 'mentor_id': r['mentor_id'],
                 'data': visible_review(json.loads(r['body'])) if kind == 'reviews' else json.loads(r['body'])} for r in rows]

    def detail(self, mentor_id, version=None):
        version = self.version(version)
        row = self.row(mentor_id, version)
        body = json.loads(row['body'])
        # Research facts are delivered as-is; no hidden review sentiment is promoted to rating.
        return self.summary(row) | {'dataset_version': version, 'profile': body,
            'classification': json.loads(row['classification']),
            'sources': sum((self.records(mentor_id, version, kind) for kind in ('review_sources','directory','admissions')), []),
            'missing_fields': [k for k in ('directions', 'education', 'career', 'official_profile') if not body.get(k)],
            'review_count': len(self.records(mentor_id, version, 'reviews')),
            'warnings': ['库内资料不代表当前招生或名额已经核实。', '评价索引不等于评价正文，不据此推断指导体验。']}

    def facets(self, version=None):
        version = self.version(version)
        return {'dataset_version': version,
                'institutions': [r['institution'] for r in self.query(version, 'SELECT DISTINCT institution FROM mentors ORDER BY institution')],
                'cities': [r['city'] for r in self.query(version, "SELECT DISTINCT city FROM mentors WHERE city IS NOT NULL ORDER BY city")]}
