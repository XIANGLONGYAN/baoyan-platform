"""Deterministic, evidence-bound retrieval and durable owner-isolated results."""
from datetime import datetime, timezone
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from uuid import uuid4

from baoyan.modules.profile_intake.context import profile_facts
from .importer import canonical, digest, normalize
from .repository import Library, LibraryError
from .terms import contains_term
from .vocabulary import questionnaire_catalog


RULE_VERSION = 'confirmed-interest-topic-scope-v4'
ACTIVE = {'queued', 'running'}


def interest_terms(profile):
    facts = profile_facts(profile)
    # Only explicit, confirmed direction fields can supply positive retrieval evidence.
    # Conversation turns (including user negations), drafts and AI summaries are not topics.
    interests = [f for f in facts if f.field_path == 'student_profile.interests.custom_topic'
                 or (f.field_path or '').startswith('student_profile.interests.accepted_topics[')]
    facts = [f for f in facts if f in interests or (f.field_path or '').startswith(
        ('student_profile.methods.', 'student_profile.experience.'))]
    terms = []
    field_names = {field['name'] for field in questionnaire_catalog()['fields']}
    for fact in interests:
        # Preserve phrases. Broad field labels are not an acquired skill or a research topic.
        text = fact.text
        prefix, separator, topic = text.partition('/')
        if separator and prefix.strip() in field_names:
            text = topic
        for value in re.split(r'[;；、\n/]', text):
            value = normalize(value)
            if len(value) >= 2 and value not in {'未提供', '计算机与软件', '自定义', '尚不确定'}:
                terms.append((value, fact.id))
    return facts, list(dict.fromkeys(terms))[:30]


def rank(library, version, profile, payload):
    facts, terms = interest_terms(profile)
    warnings = ['排序仅衡量库内研究线索相关性，不代表录取概率；当前招生均需另行核实。']
    if not terms:
        return [], [], warnings + ['确认画像中没有可用于检索的研究兴趣，请先补充并确认。'], facts
    unsupported = []
    constraints = profile.student_profile.constraints.model_dump(mode='json')
    if (any(v for k, v in constraints.items() if k != 'mode') or
            constraints.get('mode') not in {'', '暂无限制', '没有硬性限制', '暂无硬性条件', '无'}):
        unsupported.append('画像含尚未结构化核验的限制，候选只能列为待核实。')
    location = profile.student_profile.location.model_dump(mode='json')
    if ((location.get('mode') and location['mode'] not in {'地区不限', '不限', '全国均可'}) or
            any(v for k, v in location.items() if k != 'mode')):
        # Fail closed: do not interpret arbitrary questionnaire dictionaries as geographic eligibility.
        unsupported.append('画像地区限制需明确核对；系统不会自行放宽或推断。')
    rows = library.query(version, "SELECT * FROM mentors ORDER BY id")
    aliases = library.query(version, 'SELECT * FROM keyword_aliases')
    keyword_names = {r['id']: r['canonical_name'] for r in library.query(version, 'SELECT * FROM research_keywords')}
    associations = library.query(version, 'SELECT * FROM mentor_keywords')
    keyword_facts = {}
    mapped_terms = set()
    for alias in aliases:
        for term, fact_id in terms:
            if contains_term(term, alias['alias']):
                keyword_facts.setdefault(alias['keyword_id'], fact_id)
                mapped_terms.add(term)
    keyword_ids = set(keyword_facts)
    mapped = {}
    for item in associations:
        if item['keyword_id'] in keyword_ids:
            mapped.setdefault(item['mentor_id'], []).append(item)
    candidates, pending = [], []
    for row in rows:
        if payload.institutions and row['institution'] not in payload.institutions:
            continue
        if payload.cities and row['city'] and row['city'] not in payload.cities:
            continue
        body = json.loads(row['body'])
        direction = str(body.get('directions') or '')
        matched, evidence = [], []
        for term, fact_id in terms:
            if term not in mapped_terms and contains_term(direction, term):
                matched.append(term)
                evidence.append({'id': 'E' + digest(row['id'] + ':directions:' + term)[:16],
                    'mentor_id': row['id'], 'field_path': 'directions', 'text': direction,
                    'profile_fact_id': fact_id, 'match_method': 'literal'})
        for association in mapped.get(row['id'], []):
            matched.append(keyword_names[association['keyword_id']])
            evidence.append({'id': 'E' + digest(canonical(association))[:16], 'mentor_id': row['id'],
                             'field_path': association['field_path'], 'text': association['evidence'],
                             'profile_fact_id': keyword_facts[association['keyword_id']],
                             'match_method': 'verified_dictionary'})
        if not matched:
            continue
        unknown = list(unsupported)
        if payload.cities and not row['city']:
            unknown.append('库中未登记城市，无法核验指定城市限制。')
        candidate = {'mentor': library.summary(row, 'research_keywords'), 'score': len(set(matched)),
                     'matched_terms': sorted(set(matched)), 'evidence': evidence,
                     'condition_status': 'unknown' if unknown else 'satisfied',
                     'warnings': unknown + ['当年招生、名额和指导安排未核验。']}
        (pending if unknown else candidates).append(candidate)
    sort = lambda c: (-c['score'], c['mentor']['id'])
    return sorted(candidates, key=sort)[:payload.top_k], sorted(pending, key=sort)[:payload.top_k], warnings, facts


class Recommendations:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._init_lock = Lock()
        self._initialized = False

    def init(self):
        # SQLite's write transaction serializes cold initialization across processes.
        # Keep the existing journal mode: changing it per connection races other readers.
        with self._init_lock:
            if self._initialized:
                return
            if self.path.is_symlink() or self.path.parent.is_symlink():
                raise LibraryError('INVALID_PRIVATE_PATH')
            self.path.parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(self.path, timeout=10)
            try:
                self.path.chmod(0o600)
                c.execute('BEGIN IMMEDIATE')
                c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(owner,request_id))')
                c.commit()
                self._initialized = True
            finally:
                c.close()

    @contextmanager
    def db(self):
        self.init()
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise LibraryError('INVALID_PRIVATE_PATH')
        c = sqlite3.connect(self.path, timeout=10)
        try:
            c.row_factory = sqlite3.Row
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def queued_ids(self):
        with self.db() as c:
            return [r['id'] for r in c.execute('SELECT id,body FROM jobs')
                    if json.loads(r['body'])['status'] == 'queued']

    def create(self, owner, payload, library, profile):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            previous = c.execute('SELECT * FROM jobs WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            fingerprint = digest(canonical(payload.model_dump(mode='json')))
            if previous:
                if previous['fingerprint'] != fingerprint:
                    raise LibraryError('REQUEST_CONFLICT', 409)
                return json.loads(previous['body']), True
            active = c.execute('SELECT owner,body FROM jobs').fetchall()
            active = [r for r in active if json.loads(r['body'])['status'] in ACTIVE]
            if len(active) >= 20 or sum(r['owner'] == owner for r in active) >= 2:
                raise LibraryError('RECOMMENDATION_LIMIT_REACHED', 429)
            metadata = library.metadata()
            version = metadata['dataset_version']
            candidates, pending, warnings, facts = rank(library, version, profile, payload)
            job = {'id': str(uuid4()), 'status': 'queued' if payload.explain else 'succeeded',
                   'stage': 'explaining' if payload.explain else 'complete',
                   'explanation_status': 'pending' if payload.explain else 'not_requested',
                   'created_at': datetime.now(timezone.utc).isoformat(), 'dataset_version': version,
                   'dictionary_version': metadata['dictionary_version'], 'rule_version': RULE_VERSION,
                   'normalization_version': metadata['normalization_version'], 'retrieval_version': 'keyword-evidence-v1',
                   'profile_revision': profile.profile_revision, 'candidates': candidates,
                   'pending_candidates': pending, 'warnings': warnings, 'error': None,
                   'can_resume': False, 'usage': {}, '_owner': owner, '_request': payload.model_dump(mode='json'),
                   '_profile_hash': profile.profile_hash,
                   '_profile_facts': [f.model_dump(mode='json') for f in facts if f.field_path and
                                      f.field_path.startswith(('student_profile.interests.', 'student_profile.methods.', 'student_profile.experience.'))],
                   '_cancel': False}
            if payload.explain and not candidates and not pending:
                job.update(status='succeeded', stage='complete', explanation_status='not_applicable')
            c.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (job['id'], owner, str(payload.request_id), fingerprint, canonical(job)))
            return job, False

    def get(self, identifier, owner=None):
        with self.db() as c:
            row = c.execute('SELECT body FROM jobs WHERE id=?' + (' AND owner=?' if owner is not None else ''),
                            (str(identifier), owner) if owner is not None else (str(identifier),)).fetchone()
        if not row:
            raise LibraryError('RECOMMENDATION_NOT_FOUND', 404)
        return json.loads(row['body'])

    def history(self, owner, limit=20, offset=0):
        with self.db() as c:
            return [json.loads(r['body']) for r in c.execute('SELECT body FROM jobs WHERE owner=? ORDER BY rowid DESC LIMIT ? OFFSET ?', (owner, limit, offset))]

    def update(self, identifier, change, *, owner=None, expected=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT * FROM jobs WHERE id=?', (str(identifier),)).fetchone()
            if not row or (owner is not None and row['owner'] != owner):
                raise LibraryError('RECOMMENDATION_NOT_FOUND', 404)
            job = json.loads(row['body'])
            old_status = job['status']
            if expected and job['status'] not in expected:
                raise LibraryError('RECOMMENDATION_STATE_CONFLICT', 409)
            change(job)
            if old_status not in ACTIVE and job['status'] in ACTIVE:
                active = [r for r in c.execute('SELECT owner,body FROM jobs').fetchall()
                          if json.loads(r['body'])['status'] in ACTIVE]
                if len(active) >= 20 or sum(r['owner'] == row['owner'] for r in active) >= 2:
                    raise LibraryError('RECOMMENDATION_LIMIT_REACHED', 429)
            c.execute('UPDATE jobs SET body=? WHERE id=?', (canonical(job), str(identifier)))
            return job

    def recover(self):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            for row in c.execute('SELECT id,body FROM jobs').fetchall():
                job = json.loads(row['body'])
                if job['status'] in ACTIVE and job.get('_cancel'):
                    job.update(status='cancelled', stage='cancelled', explanation_status='cancelled', can_resume=False)
                    c.execute('UPDATE jobs SET body=? WHERE id=?', (canonical(job), row['id']))
                elif job['status'] == 'running':
                    job.update(status='interrupted', stage='interrupted', explanation_status='interrupted',
                               error='RECOMMENDATION_INTERRUPTED',
                               can_resume=job.get('usage', {}).get('model_requests', 0) < 2)
                    c.execute('UPDATE jobs SET body=? WHERE id=?', (canonical(job), row['id']))
