"""Durable, owner-bound native-web discovery jobs; old sample workflow stays intact."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..profile_intake.context import Evidence
from .college_discovery import COLLEGE_HOMEPAGES, MATCH_BATCH, PAGE_LIMIT, ROSTER_VERSION, parse_college, repair_legacy_roster
from .discovery_audit import AUDIT_VERSION, MAX_AUDIT_CALLS, ensure_audit
from .discovery_report import FindingNote, readable_result, address_candidate, address_reader
from .candidate_identity import candidate_slot, report_view, slot_pool


def now():
    return datetime.now(timezone.utc).isoformat()


def research_directions(profile):
    """Count explicit future domains, never methods or inferred past experience."""
    interests = (profile or {}).get('student_profile', {}).get('interests', {})
    domains = interests.get('future_goal', {}).get('priority_domains') or interests.get('accepted_topics') or []
    if not isinstance(domains, list):
        domains = []
    result = []
    for value in domains:
        if not isinstance(value, str):
            continue
        value = value.strip()
        if value and value not in ('其他', '其他领域', '尚不确定', '不确定') and value not in result:
            result.append(value)
    if not result and isinstance(interests.get('custom_topic'), str) and interests['custom_topic'].strip():
        result.append(interests['custom_topic'].strip())
    return result


def model_budget(job):
    if job['_state'].get('research_version') == 2:
        return min(40, job['request']['max_pages'] + job['request']['max_searches'] + 7)
    scope = parse_college(job['request']['question'])
    if scope and scope.topic:
        return max(5, (job['request']['max_pages'] + MATCH_BATCH - 1) // MATCH_BATCH + 5)
    extra = 2 if job['_state'].get('audit_research_retry') else 0
    return max(5, len(research_directions(job.get('_profile'))) + 3) + extra


def needs_individual_search(job):
    scope = parse_college(job['request']['question'])
    progress = job['result'].get('college') or {}
    usage = job['result']['usage']
    return bool(scope and scope.topic and progress and not progress.get('directory_source_ids')
                and not job['_state'].get('college_agent')
                and usage['search_requests'] < job['request']['max_searches']
                and usage['fetch_requests'] < job['request']['max_pages'])


def legacy_audit_pending(job):
    """Old reports without an audit version still need the independent review before reuse."""
    if job['_state'].get('audit_version') == AUDIT_VERSION:
        return False
    college = job['_state'].get('college') or {}
    return bool(job['result'].get('candidates') or (college and college.get('people')))


def stopped_resume(job):
    """v2 research finished with a stop marker; resuming continues at the pending step."""
    if job['_state'].get('research_version') != 2:
        return False
    session = job['_state'].get('research') or {}
    return bool(session.get('stop')) and not session.get('finished')


def roster_extraction_pending(job):
    """Rosters extract findings with research budget before any audit call."""
    session = job['_state'].get('research') or {}
    stop = session.get('stop') or {}
    return (stop.get('task') == 'roster' and not session.get('finished')
            and 'proposed' not in session and session.get('extract_offset', 0) < 1)


def audit_only_resume(job):
    """Research has stopped and the next step only spends audit budget."""
    if job['_state'].get('research_version') != 2:
        return False
    session = job['_state'].get('research') or {}
    return (bool(session.get('stop')) and not session.get('finished')
            and not roster_extraction_pending(job)
            and job['result']['usage'].get('audit_requests', 0) < MAX_AUDIT_CALLS)


def needs_page_increase(job):
    """A partial report stopped at the page cap and needs a higher limit to continue."""
    if job['status'] != 'partial' or legacy_audit_pending(job) or stopped_resume(job):
        return False
    if job['_state'].get('research_version') == 2:
        return job['result']['usage'].get('fetch_requests', 0) >= job['request']['max_pages']
    return bool((job['result'].get('college') or {}).get('read_limit_reached'))


def audit_pending(job):
    """Research stopped without publishing: the next step is audit or finalisation."""
    session = job['_state'].get('research') or {}
    return bool(session.get('stop')) and not session.get('finished')


def _with_page_limit(job, max_pages):
    if max_pages is None or max_pages <= job['request']['max_pages']:
        return job
    return {**job, 'request': {**job['request'], 'max_pages': max_pages}}


def can_resume_job(job, *, max_pages=None):
    if _can_resume_job(job, max_pages):
        return True
    # A report stopped at the page cap may only become resumable after its
    # limit is raised; check whether the largest allowed limit provides enough budget.
    if max_pages is None and needs_page_increase(job) and job['request']['max_pages'] < PAGE_LIMIT:
        return _can_resume_job(job, PAGE_LIMIT)
    return False


def _can_resume_job(job, max_pages=None):
    view = _with_page_limit(job, max_pages)
    if legacy_audit_pending(job):
        return job['status'] in ('succeeded', 'partial', 'failed', 'interrupted')
    if job['_state'].get('research_version') == 2:
        usage = job['result']['usage']
        research_left = usage.get('research_model_requests', 0) < model_budget(view) - 2
        audit_left = usage.get('audit_requests', 0) < MAX_AUDIT_CALLS
        # The pending step needs audit calls; research budget or pages cannot substitute.
        if audit_pending(job) and not audit_left:
            return False
        # Roster extraction is the pending step and spends one research call, not the loop's margin.
        extraction = roster_extraction_pending(job)
        if extraction and usage.get('research_model_requests', 0) + 1 > model_budget(view):
            return False
        if job['status'] in ('failed', 'interrupted'):
            return research_left or audit_left
        if job['status'] != 'partial':
            return False
        if audit_only_resume(job):
            return True
        if extraction:
            return True
        if not research_left:
            return False
        if needs_page_increase(job):
            return job['request']['max_pages'] < PAGE_LIMIT
        return True
    if job['status'] in ('failed', 'interrupted'):
        progress = job['result'].get('college') or {}
        usage = job['result']['usage']
        audit_calls = usage.get('audit_requests', 0)
        state = job['_state']
        checkpoint = state.get('college', {})
        needs_audit = (state.get('phase') == 'audit' or state.get('pending_candidates')
                       or checkpoint.get('pending_match')
                       or checkpoint.get('people', {}).keys() - checkpoint.get('reviewed_roster', {}).keys())
        return ((needs_audit and audit_calls < MAX_AUDIT_CALLS)
                or usage['model_requests'] - audit_calls < model_budget(view)
                or (progress.get('read_limit_reached', False) and job['request']['max_pages'] < PAGE_LIMIT))
    return job['status'] == 'partial' and (
        needs_individual_search(job)
        or (needs_page_increase(job) and job['request']['max_pages'] < PAGE_LIMIT)
    )


class DiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_revision: int | None = Field(default=None, ge=1)
    request_id: UUID
    question: str = Field(default='', max_length=2000)
    max_searches: int = Field(default=15, ge=1, le=50)
    max_pages: int = Field(default=30, ge=1, le=PAGE_LIMIT)

    @model_validator(mode='after')
    def require_goal(self):
        if self.profile_revision is None and not self.question.strip():
            raise ValueError('A research question is required without a profile')
        return self


class Source(BaseModel):
    id: str
    url: str
    title: str
    fetched_at: str
    sha256: str
    text_truncated: bool = False


class SourceSnapshot(Source):
    text: str


class Quote(BaseModel):
    source_id: str
    quote: str


class CandidateRead(BaseModel):
    name: str
    school: str
    department: str
    identity_evidence: list[Quote]
    research_evidence: list[Quote]
    fit_reason: str
    preparation: str
    profile_fact_ids: list[str]
    email: str | None = None
    official_profile: str | None = None
    unknowns: list[str] = Field(default_factory=list)
    citation_check: str = 'excerpt_presence_only'
    annual_admissions_verified: bool = False


class Usage(BaseModel):
    model_requests: int = 0
    audit_requests: int = 0
    search_requests: int = 0
    fetch_requests: int = 0
    total_tokens: int = 0


class Trace(BaseModel):
    step: str
    at: str
    query: str | None = None
    results: int | None = None
    source_id: str | None = None
    title: str | None = None


class OfficialFacultyLink(BaseModel):
    name: str
    url: str


class CollegeProgress(BaseModel):
    faculty: list[OfficialFacultyLink] = Field(default_factory=list)
    faculty_pending_review: int = 0
    faculty_rejected: int = 0
    school: str
    department: str
    topic: str
    directory_source_ids: list[str]
    discovered_profiles: int
    profiles_read: int
    profiles_checked: int
    unreadable_profiles: int
    remaining_pages: int | None = None
    minimum_page_limit: int
    read_limit_reached: bool
    directory_incomplete: bool
    history_job_id: UUID | None = None


class DiscoveryResume(BaseModel):
    model_config = ConfigDict(extra='forbid')
    max_pages: int | None = Field(default=None, ge=1, le=PAGE_LIMIT)


class DiscoveryResult(BaseModel):
    notes: list[FindingNote] = Field(default_factory=list)
    college: CollegeProgress | None = None
    sources: list[Source] = Field(default_factory=list)
    candidates: list[CandidateRead] = Field(default_factory=list)
    candidate_groups: list[list[int]] = Field(default_factory=list)
    trace: list[Trace] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    summary: str = ''
    clarifications: list[str] = Field(default_factory=list)
    uncovered_directions: list[str] = Field(default_factory=list)
    recommended_order: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    profile_facts: list[Evidence] = Field(default_factory=list)
    scope: str = '有限官网检索；研究契合为模型分析，当年招生情况待核实。'


class DiscoveryJob(BaseModel):
    id: UUID
    official_college_homepage: str | None = None
    request: DiscoveryRequest
    status: Literal['queued', 'running', 'succeeded', 'partial', 'failed', 'interrupted', 'cancelled']
    stage: str
    created_at: str
    updated_at: str
    result: DiscoveryResult = Field(default_factory=DiscoveryResult)
    error: str | None = None
    cancel_requested: bool = False
    can_resume: bool = False
    resume_requires_increase: bool = False


class DiscoveryCapabilities(BaseModel):
    ready: bool
    can_view_snapshots: bool = False
    max_searches: int = 50
    max_pages: int = PAGE_LIMIT
    description: str = '使用现有DeepSeek接口搜索并读取国内高校、科研院所官网。配置就绪不代表外部服务实时可用。'


class DiscoveryConflict(ValueError):
    pass


class DiscoveryStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def init(self):
        import os
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Invalid discovery private path')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600); os.close(fd)
        self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS discovery_jobs(
                id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,
                body TEXT NOT NULL,UNIQUE(owner,request_id))''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    @staticmethod
    def fingerprint(request):
        raw = request.model_dump(mode='json')
        return hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    @classmethod
    def accepted_fingerprints(cls, existing, request):
        """Pre-upgrade receipts keep the old 4/6 defaults; new jobs match only their own form."""
        body = json.loads(existing['body'])
        state = body.get('_state') or {}
        legacy = 'legacy_checkpoint' in state or not state.get('research_version')
        return cls.fingerprints(request) if legacy else {cls.fingerprint(request)}

    def replay(self,owner,request):
        with self.db() as db:
            existing=db.execute('SELECT body, fingerprint FROM discovery_jobs WHERE owner=? AND request_id=?',
                                (owner,str(request.request_id))).fetchone()
        if existing:
            # Compare against the original creation request; a resumed job may carry a raised page limit.
            if existing['fingerprint'] not in self.accepted_fingerprints(existing, request):
                raise DiscoveryConflict('REQUEST_CONFLICT')
            return json.loads(existing['body'])

    @staticmethod
    def fingerprint_dict(raw):
        return hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    @classmethod
    def fingerprints(cls, request):
        """Current fingerprint plus pre-upgrade forms whose omitted limits defaulted to 4 and 6."""
        raw = request.model_dump(mode='json')
        explicit = request.model_fields_set
        options = [raw]
        if 'max_searches' not in explicit and raw.get('max_searches') == 15:
            options = [{**item, 'max_searches': 4} for item in options] + options
        if 'max_pages' not in explicit and raw.get('max_pages') == 30:
            options = [{**item, 'max_pages': 6} for item in options] + options
        return {cls.fingerprint_dict(item) for item in options}

    def create(self, owner, request, profile):
        raw = request.model_dump(mode='json')
        fingerprint = self.fingerprint(request)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT * FROM discovery_jobs WHERE owner=? AND request_id=?', (owner, str(request.request_id))).fetchone()
            if existing:
                if existing['fingerprint'] not in self.accepted_fingerprints(existing, request): raise DiscoveryConflict('REQUEST_CONFLICT')
                return json.loads(existing['body']), True
            rows = [json.loads(r[0]) for r in db.execute('SELECT body FROM discovery_jobs')]
            active = [r for r in rows if r['status'] in ('queued', 'running')]
            if len(active) >= 20 or sum(r['_owner'] == owner for r in active) >= 2:
                raise DiscoveryConflict('DISCOVERY_LIMIT_REACHED')
            job = {'id': str(uuid4()), '_owner': owner, '_profile': profile, '_state': {'audit_version': AUDIT_VERSION, 'research_version': 2},
                   'request': raw, 'status': 'queued', 'stage': 'queued', 'created_at': now(), 'updated_at': now(),
                   'result': {'sources': [], 'candidates': [], 'trace': [], 'usage': {'model_requests': 0, 'search_requests': 0, 'fetch_requests': 0}},
                   'error': None, 'cancel_requested': False}
            db.execute('INSERT INTO discovery_jobs VALUES(?,?,?,?,?)', (job['id'], owner, str(request.request_id), fingerprint, json.dumps(job, ensure_ascii=False)))
        return job, False

    def get(self, identifier, owner=None):
        with self.db() as db:
            row = db.execute('SELECT body FROM discovery_jobs WHERE id=?' + (' AND owner=?' if owner else ''),
                             (str(identifier), owner) if owner else (str(identifier),)).fetchone()
        if not row:
            return None
        job = json.loads(row[0])
        return job

    def list(self, owner):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT body FROM discovery_jobs WHERE owner=? ORDER BY rowid DESC LIMIT 30', (owner,))]

    def save(self, job):
        job['updated_at'] = now()
        with self.db() as db:
            old = db.execute('SELECT body FROM discovery_jobs WHERE id=?', (job['id'],)).fetchone()
            if old and json.loads(old[0]).get('cancel_requested'):
                job['cancel_requested'] = True
            db.execute('UPDATE discovery_jobs SET body=? WHERE id=?', (json.dumps(job, ensure_ascii=False), job['id']))

    def claim(self, identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM discovery_jobs WHERE id=?', (str(identifier),)).fetchone()
            job = json.loads(row[0]) if row else None
            if not job or job['status'] != 'queued': return None
            job.update(status='running', stage='planning', updated_at=now())
            db.execute('UPDATE discovery_jobs SET body=? WHERE id=?', (json.dumps(job, ensure_ascii=False), str(identifier)))
        return job

    def action(self, owner, identifier, resume=False, max_pages=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM discovery_jobs WHERE id=? AND owner=?', (str(identifier), owner)).fetchone()
            if not row: return None
            job = json.loads(row[0])
            if resume:
                # Capture published positions before migration filters or clears them.
                published = deepcopy(job['result'].get('candidates')
                                     or (job['_state'].get('legacy_result') or {}).get('candidates') or [])
                repair_legacy_roster(job)
                ensure_audit(job)
                if not can_resume_job(job, max_pages=max_pages):
                    raise DiscoveryConflict('DISCOVERY_NOT_RESUMABLE')
                old_limit = job['request']['max_pages']
                needs_increase = needs_page_increase(job) and not audit_only_resume(job)
                if needs_increase and (max_pages is None or max_pages <= old_limit):
                    raise DiscoveryConflict('DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED')
                if max_pages is not None:
                    if max_pages <= old_limit or (job['_state'].get('research_version') != 2 and not parse_college(job['request']['question'])):
                        raise DiscoveryConflict('DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED')
                    job['request']['max_pages'] = max_pages
                active = [json.loads(row[0]) for row in db.execute('SELECT body FROM discovery_jobs')
                          if json.loads(row[0])['status'] in ('queued', 'running')]
                if len(active) >= 20 or sum(row['_owner'] == owner for row in active) >= 2:
                    raise DiscoveryConflict('DISCOVERY_LIMIT_REACHED')
                if job['_state'].get('research_version') != 2:
                    # Keep the old checkpoint and publication snapshot for traceability.
                    # Explicit continuation uses the new model-led engine with the same source evidence.
                    job['_state'] = {'research_version':2,'audit_version':AUDIT_VERSION,
                                     'legacy_checkpoint':deepcopy(job['_state']),
                                     'legacy_result':deepcopy(job['result'])}
                    job['result'].pop('college',None)
                    job['result']['candidates'] = []
                elif job['result'].get('candidates'):
                    job['_state'].setdefault('research',{})['prior_publication']=True
                # Saved favourites point at published slots: reserve every one ever shown.
                if published and not (job['_state'].get('research') or {}).get('candidate_pool') \
                        and not job['_state'].get('legacy_slot_pool'):
                    job['_state']['legacy_slot_pool'] = slot_pool(
                        [{**c, 'slot': candidate_slot(c, i)} for i, c in enumerate(published)])
                job.update(status='queued', stage='queued', error=None, cancel_requested=False)
            elif job['status'] in ('queued', 'running'):
                job['cancel_requested'] = True
                if job['status'] == 'queued': job.update(status='cancelled', stage='cancelled')
            job['updated_at'] = now()
            db.execute('UPDATE discovery_jobs SET body=? WHERE id=? AND owner=?', (json.dumps(job, ensure_ascii=False), str(identifier), owner))
        return job

    def recover(self):
        with self.db() as db:
            rows = db.execute('SELECT id,body FROM discovery_jobs').fetchall()
            count = 0
            for row in rows:
                job = json.loads(row['body'])
                if job['status'] == 'running':
                    job.update(status='interrupted', stage='interrupted', error='DISCOVERY_INTERRUPTED', updated_at=now())
                    db.execute('UPDATE discovery_jobs SET body=? WHERE id=?', (json.dumps(job, ensure_ascii=False), row['id'])); count += 1
        return count

    def queued_ids(self):
        with self.db() as db:
            return [r['id'] for r in db.execute('SELECT id,body FROM discovery_jobs') if json.loads(r['body'])['status'] == 'queued']


def public_job(job, *, include_faculty=True):
    checkpoint = job['_state'].get('college')
    legacy_roster = checkpoint and checkpoint.get('roster_version') != ROSTER_VERSION
    legacy_audit = job['_state'].get('audit_version') != AUDIT_VERSION
    if legacy_roster:
        job = deepcopy(job)
        repair_legacy_roster(job)
    if legacy_audit:
        # Old reports stay readable as a historical view until the owner asks to re-audit them.
        job = deepcopy(job)
    result = json.loads(json.dumps(job['result']))
    if legacy_audit:
        result.setdefault('warnings', [])
        if 'LEGACY_REPORT_UNREVIEWED' not in result['warnings']:
            result['warnings'].append('LEGACY_REPORT_UNREVIEWED')
    if result.get('summary'):
        result['summary'] = result['summary'].removesuffix('本次有限检索仍有信息待补充。')
    if include_faculty and not legacy_audit:
        readable_result(job,result)
    report_view(result)
    for source in result.get('sources', []):
        source.pop('text', None)
    scope = parse_college(job['request']['question'])
    college = result.get('college')
    if college:
        checkpoint = job['_state'].get('college', {})
        people = checkpoint.get('people', {})
        reviewed = checkpoint.get('reviewed_roster', {})
        accepted = {url: profile for url, profile in people.items() if reviewed.get(url)}
        college['discovered_profiles'] = len(accepted)
        college['faculty_pending_review'] = len(people.keys() - reviewed.keys())
        college['faculty_rejected'] = sum(reviewed.get(url) is False for url in people)
        if include_faculty:
            college['faculty'] = [{'name': profile['name'], 'url': profile.get('url', url)}
                                  for url, profile in accepted.items()]
    public = DiscoveryJob(**{k: job[k] for k in DiscoveryJob.model_fields
                           if k in job and k not in ('result', 'can_resume', 'resume_requires_increase', 'official_college_homepage')},
                        result=result, can_resume=can_resume_job(job),
                        resume_requires_increase=needs_page_increase(job) and not audit_only_resume(job),
                        official_college_homepage=COLLEGE_HOMEPAGES.get(tuple(scope.key)) if scope else None)
    report = public.result
    report.summary = address_reader(report.summary)
    report.clarifications = [address_reader(line) for line in report.clarifications]
    report.uncovered_directions = [address_reader(line) for line in report.uncovered_directions]
    for note in report.notes:
        note.relevance = address_reader(note.relevance)
    for candidate in report.candidates:
        address_candidate(candidate)
    return public
