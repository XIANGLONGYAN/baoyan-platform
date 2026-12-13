"""College follows, scheduled refresh, durable progress and private update feed."""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, StringConstraints, field_validator, model_validator
from typing import Annotated, Literal
from .schemas import Input, Start, Criteria, Notice
from .store import now, dump, Conflict, public_notice
from .follow_index import previous_lists, publication_start, needs_second_batch

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ACTIVE = ('queued', 'running')
DAILY = timedelta(hours=24)
SHANGHAI = ZoneInfo('Asia/Shanghai')


class FollowTarget(Input):
    school: Name
    department: Name
    source_url: str = Field(default='', max_length=2000)

    @field_validator('source_url')
    @classmethod
    def official(cls, value):
        from baoyan.web_sources import official_url
        from .service import DOMAINS
        if not value.strip(): return ''
        url = official_url(value.strip(), DOMAINS)
        if not url: raise ValueError('请填写公开的学院官网通知栏目链接')
        return url


class NoticeSchedule(Input):
    time_of_day: str = Field(default='12:00', pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')
    interval_minutes: int = Field(default=1440, ge=10, le=525600, strict=True)


def next_slot(schedule, instant, previous=None):
    """Anchor the first slot in Shanghai. Late workers skip missed slots without drift."""
    if previous:
        anchor = datetime.fromisoformat(previous)
    else:
        hour, minute = map(int, schedule['time_of_day'].split(':'))
        anchor = instant.astimezone(SHANGHAI).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if anchor <= instant:
        interval = timedelta(minutes=schedule['interval_minutes'])
        anchor += ((instant - anchor) // interval + 1) * interval
    return anchor.astimezone(timezone.utc).isoformat()


class FollowWrite(Input):
    expected_revision: int = Field(ge=0)
    enabled: bool = True
    periodic: bool = False
    official_only: bool = Field(default=False, strict=True)
    schedule: NoticeSchedule | None = None
    entry_year: int = Field(ge=2000, le=2100)
    targets: list[FollowTarget] = Field(min_length=1, max_length=7)

    @model_validator(mode='after')
    def unique(self):
        keys = [(t.school.replace(' ', ''), t.department.replace(' ', '')) for t in self.targets]
        if len(set(keys)) != len(keys): raise ValueError('同一学校学院不能重复关注')
        return self


class FollowTargetRead(FollowTarget):
    id: UUID
    last_success_at: str | None = None
    last_error: str | None = None
    last_job_id: UUID | None = None


class FollowState(Input):
    revision: int = 0
    enabled: bool = False
    periodic: bool = False
    official_only: bool = Field(default=False, strict=True)
    schedule: NoticeSchedule | None = None
    next_check_at: str | None = None
    entry_year: int
    targets: list[FollowTargetRead] = Field(default_factory=list)
    running: bool = False
    last_attempt_at: str | None = None
    last_error: str | None = None
    checked: int = 0


class FollowNews(Input):
    id: UUID
    school: str
    department: str
    kind: Literal['initial', 'new', 'updated', 'discovered']
    detected_at: str
    notice: Notice


class FollowFeed(Input):
    items: list[FollowNews]
    unread: int
    total: int


def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS notice_follows(owner TEXT PRIMARY KEY,body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notice_follow_news(id TEXT PRIMARY KEY,owner TEXT NOT NULL,
        notice_id TEXT NOT NULL,revision INTEGER NOT NULL,school TEXT NOT NULL,department TEXT NOT NULL,
        kind TEXT NOT NULL,detected_at TEXT NOT NULL,UNIQUE(owner,notice_id,revision));
        CREATE INDEX IF NOT EXISTS follow_news_owner ON notice_follow_news(owner,detected_at);''')


def empty():
    return dict(revision=0, enabled=False, entry_year=datetime.now(SHANGHAI).year+1, targets=[],
                running=False, periodic=False, last_attempt_at=None, last_error=None, checked=0)


def read(store, owner):
    with store.db() as db:
        row = db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()
    return json.loads(row[0]) if row else empty()


def save_db(db, owner, state):
    db.execute('INSERT INTO notice_follows VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET body=excluded.body', (owner, dump(state)))


def save(store, owner, payload):
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()
        state = json.loads(row[0]) if row else empty()
        if state['revision'] != payload.expected_revision: raise Conflict('FOLLOW_REVISION_CONFLICT')
        if len(payload.targets)<3 and not (0<len(state['targets'])<3): raise Conflict('FOLLOW_MINIMUM_TARGETS')
        if state['running']: raise Conflict('FOLLOW_CHECK_ACTIVE')
        targets = []
        for target in payload.targets:
            match = next((t for t in state['targets'] if all(t[k] == v for k,v in target.model_dump().items())), None) if state['entry_year'] == payload.entry_year else None
            targets.append(match or dict(target.model_dump(),id=str(uuid4()),last_success_at=None,last_error=None,last_job_id=None))
        periodic = payload.periodic if 'periodic' in payload.model_fields_set else state.get('periodic', False)
        # Old clients cannot silently opt their owner into paid discovery.
        previous_only = state.get('official_only', False)
        only = payload.official_only if 'official_only' in payload.model_fields_set else previous_only
        # An older check resumed through /jobs may still be active without
        # owning the current schedule. Serialize its retry with a mode change.
        if previous_only != only and db.execute("""SELECT 1 FROM notice_jobs
                WHERE owner=? AND status IN ('queued','running')
                AND json_extract(body, '$._follow') IS NOT NULL LIMIT 1""", (owner,)).fetchone():
            raise Conflict('FOLLOW_CHECK_ACTIVE')
        if only:
            from .official_only import available, check_owner
            # An existing user may pause even after access was revoked.
            stopping = (previous_only and (not payload.enabled or (state['periodic'] and not periodic))
                        and {t['id'] for t in targets} <= {t['id'] for t in state['targets']})
            if not stopping:
                if not all(available(t) for t in targets):
                    raise Conflict('FOLLOW_OFFICIAL_ONLY_UNAVAILABLE')
                from baoyan.web_sources import WebError
                try:
                    check_owner(owner)
                except WebError as exc:
                    raise Conflict(exc.code) from None
            state['official_only'] = True
        else:
            state.pop('official_only', None)
        keep_progress = (payload.enabled and state['enabled'] and periodic
                         and (payload.schedule is not None or 'schedule' not in payload.model_fields_set)
                         and state['entry_year'] == payload.entry_year
                         and {t['id'] for t in targets} == {t['id'] for t in state['targets']})
        # Clients which omit the field retain their previous schedule. Old
        # records without a clock still use their original rolling interval.
        schedule = state.get('schedule')
        if 'schedule' in payload.model_fields_set:
            schedule = payload.schedule.model_dump() if payload.schedule else None
        if not (payload.enabled and periodic and schedule):
            state.pop('next_check_at', None)
        elif schedule != state.get('schedule') or not state.get('next_check_at'):
            state['next_check_at'] = next_slot(schedule, datetime.fromisoformat(now()))
        state['schedule'] = schedule
        for key in ('_overflow', '_overflow_running'):
            keep = [t['id'] for t in targets if t['id'] in state.get(key, ())]
            state[key] = keep if payload.enabled and periodic else []
        state['_needs_baseline'] = bool(payload.enabled and periodic and schedule
                                        and any(not t['last_job_id'] for t in targets))
        if '_title_baselines' in state:
            partial = state.pop('_title_baselines')
            if only == previous_only:
                state['_title_baselines'] = {t['id']: partial[t['id']] for t in targets if t['id'] in partial}
        for key in ('_baselines', '_baseline_versions'):
            saved = state.get(key, {})
            state[key] = {t['id']: saved[t['id']] for t in targets if t['id'] in saved}
        state.update(revision=state['revision']+1,enabled=payload.enabled,periodic=payload.enabled and periodic,
                     entry_year=payload.entry_year,targets=targets)
        if not keep_progress:
            state.update(last_attempt_at=state.get('last_attempt_at') if state.get('_overflow') else None,
                         last_error=None,checked=0)
        # A schedule edit must not acknowledge an undelivered queue slot.
        # Retain only still-followed targets and baseline any new ones.
        pending = state.pop('_remaining', ())
        if state.pop('_retry_dispatch', False) and state['periodic'] and pending:
            # Never put a newly added or reordered school before a saved result
            # that is waiting for its permission check.
            selected = {t['id'] for t in targets}
            remaining = [key for key in pending if key in selected]
            remaining.extend(t['id'] for t in targets if not t['last_job_id'] and t['id'] not in pending)
            if remaining:
                state.update(_retry_dispatch=True, _remaining=remaining)
        save_db(db,owner,state)
    return state


def add_verified(store, owner, target):
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()
        state = json.loads(row[0]) if row else empty()
        if any(t['school']==target.school and t['department']==target.department for t in state['targets']):
            return
        if state['running']: raise Conflict('FOLLOW_CHECK_ACTIVE')
        if len(state['targets']) >= 7: raise Conflict('FOLLOW_LIMIT_REACHED')
        if state.get('official_only'):
            from .official_only import available
            if not available(target.model_dump()):
                raise Conflict('FOLLOW_OFFICIAL_ONLY_UNAVAILABLE')
        if not row:
            state.update(enabled=True, periodic=True, schedule=NoticeSchedule().model_dump())
        state['targets'].append(dict(target.model_dump(),id=str(uuid4()),last_success_at=None,last_error=None,last_job_id=None))
        if row and state['enabled'] and state.get('periodic') and state.get('schedule'):
            # An invitation can arrive just after the daily run. Waiting for
            # tomorrow to establish the baseline would hide today's new notices.
            if state.get('_retry_dispatch') and state.get('_remaining'):
                state['_remaining'].append(state['targets'][-1]['id'])
            else:
                state['_needs_baseline'] = True
        state['revision'] += 1
        save_db(db,owner,state)


def remember_failed_dispatch(state, background):
    if not state['enabled'] or not state.get('periodic'):
        return
    if not background:
        # A manual check can consume an automatic baseline. Recover only
        # those missing baselines, never schedule unrelated manual work.
        if not state.get('schedule'):
            return
        missing = {t['id'] for t in state['targets']
                   if not t['last_success_at'] and t['id'] not in state.get('_baselines', {})}
        state['_remaining'] = [key for key in state.get('_remaining', ()) if key in missing]
    if state.get('_remaining'):
        state['_retry_dispatch'] = True


def next_job(store, db, owner, state, *, background=False):
    while state.get('_remaining'):
        target_id = state['_remaining'][0]
        target = next(t for t in state['targets'] if t['id']==target_id)
        criteria = Criteria(schools=[target['school']],topic=target['department']+' 推免 夏令营 招生通知',
                            entry_year=state['entry_year'],max_searches=4,max_pages=8,
                            source_urls=[target['source_url']] if target['source_url'] else [])
        try: job,_ = store._create(db,owner,Start(request_id=uuid4(),criteria=criteria),None)
        except Conflict:
            if state.get('checked'):
                remember_failed_dispatch(state, background)
            state.update(running=False,last_error='NOTICE_LIMIT_REACHED');return None
        since = target['last_success_at'] or state.get('_baselines', {}).get(target_id)
        job['_follow'] = {'target_id':target_id,'since':since, 'department':target['department'],
                          'school':target['school'],'cutoff':job['created_at'],'background':background}
        if background and target_id in state.get('_overflow_running', ()):
            job['_follow'].update(overflow=True, prior_error=target.get('last_error'))
        previous = db.execute('SELECT body FROM notice_jobs WHERE owner=? AND id=?',
                              (owner, target['last_job_id'])).fetchone()
        if previous:
            earlier = json.loads(previous['body'])
            # A title may pass its last read just before authorization is
            # revoked. Keep it pending until delivery is actually allowed.
            if earlier['_follow'].get('official_only') and target['last_error'] in (
                    'FOLLOW_OWNER_INACTIVE', 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE'):
                saved = earlier['_state']
                saved['unconfirmed_details'] = list(saved.get('verified_titles', ()))
            job['_follow']['listings'] = previous_lists(earlier)
            sections = earlier['_state'].get('sections', {})
            failed_urls = {step['url'] for step in earlier['trace'] if step['step'] in ('read_failed','extraction_failed')}
            job['_follow']['retry_details'] = list(dict.fromkeys(
                link['url'] for step in earlier['trace']
                if step['step'] == 'discover' and step['url'] in sections
                for link in step['links'] if link['role'] == 'detail' and link['url'] in failed_urls
            ))[:2]
            if not sections and earlier.get('error') in ('QUEUE_UNAVAILABLE', 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'):
                job['_follow']['retry_details'] = earlier.get('_follow', {}).get('retry_details', [])[:2]
        partial = state.get('_title_baselines', {}).get(target_id)
        if background and partial and not since:
            # Only use a partial window if this run actually reopens the
            # registered directory; never apply it to a manual or web search.
            job['_follow']['registered_since'] = partial
        if state.get('official_only'):
            if not since:
                job['_follow']['since'] = partial
            # Manual checks use the same verified listings and access checks.
            job['_follow'].update(official_only=True, background=True)
        db.execute('UPDATE notice_jobs SET body=? WHERE id=?',(dump(job),job['id']))
        target['last_job_id']=job['id'];state['running']=True
        return job['id']
    state['running']=False
    return None


def retry_error(state):
    if any(t['last_error'] for t in state['targets'] if t['id'] not in state['_remaining']):
        return 'FOLLOW_SOME_FAILED'
    return None


def start(store,owner,*,instant=None,background=False,require_only=False):
    instant = instant or datetime.now(timezone.utc)
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
        if not row:return empty(),None
        state=json.loads(row[0])
        if not state['enabled'] or (background and not state.get('periodic')):return state,None
        # Recheck under the write lock in case a concurrent save changed mode.
        if require_only and not state.get('official_only'):
            return state, None
        if state.get('official_only') and not state['running']:
            from .official_only import available
            if not all(available(t) for t in state['targets']):
                if state['last_error'] != 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE':
                    state['last_error'] = 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE'
                    save_db(db, owner, state)
                return state, None
        if state['running'] or state.get('_retry_dispatch'):
            resuming = not state['running']
            target_id = (state.get('_remaining') or [None])[0]
            target = next((t for t in state['targets'] if t['id']==target_id),None)
            job = db.execute('SELECT status,body FROM notice_jobs WHERE owner=? AND id=?',
                             (owner,target['last_job_id'])).fetchone() if target else None
            if resuming:
                # A saved result may only lack the final owner check. Revalidate
                # it in this transaction, without reading the public site again.
                if (target and target['last_error'] == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
                        and job and job['status'] in ('succeeded', 'partial')
                        and bool(json.loads(job['body'])['_follow'].get('official_only')) == bool(state.get('official_only'))):
                    state.update(running=True, last_error=retry_error(state))
                    save_db(db, owner, state)
                else:
                    job = None
            if job and job['status'] in ACTIVE:
                return state,None
            if job:
                # execute() persisted the result but its worker has not yet
                # delivered the event. Finish that slot before replacing it.
                continuation = finish_saved(store, db, json.loads(job['body']))
                state = json.loads(db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()[0])
                if resuming or continuation or state['running'] or state['last_error'] or not state['enabled']:
                    return state,continuation
            else:
                state['running']=False
        if state.get('_rate_until') and instant < datetime.fromisoformat(state['_rate_until']):
            return state, None
        state.pop('_rate_until', None)
        retry = background and state.get('_retry_dispatch') and state.get('_remaining')
        due = state.get('next_check_at') if background and state.get('schedule') else None
        minimum_interval = DAILY if background else timedelta(minutes=10)
        too_early = (instant < datetime.fromisoformat(due) if due else
                     state['last_attempt_at'] and instant-datetime.fromisoformat(state['last_attempt_at']) < minimum_interval)
        overflow = (background and not retry and too_early and state.get('_overflow')
                    and not state.get('_needs_baseline') and state.get('last_attempt_at')
                    and instant - datetime.fromisoformat(state['last_attempt_at']) >= timedelta(minutes=1))
        if not retry and not overflow and too_early and not (background and state.get('_needs_baseline')):
            save_db(db,owner,state);return state,None
        # One failed college cannot advance the watermark of another.
        previous_attempt = state['last_attempt_at']
        if not retry:
            pending = [t['id'] for t in state['targets']]
            if background and too_early and previous_attempt and state.get('_needs_baseline'):
                # The clock is not due yet. Only the new colleges need a read.
                pending = [t['id'] for t in state['targets'] if not t['last_job_id']]
            if overflow:
                pending = [key for key in pending if key in state['_overflow']]
            state['_overflow_running'] = pending[:] if overflow else []
            state.update(checked=len(state['targets'])-len(pending) if overflow else 0, _remaining=pending)
        if not overflow:
            state.update(last_attempt_at=instant.isoformat(),last_error=retry_error(state) if retry else None)
        identifier=next_job(store,db,owner,state,background=background)
        if identifier:
            state.pop('_retry_dispatch', None)
            state.pop('_needs_baseline', None)
            if state.get('periodic') and state.get('schedule'):
                # Manual checks must not postpone an existing calendar slot.
                previous = state.get('next_check_at')
                if not previous or (background and not retry):
                    state['next_check_at'] = next_slot(state['schedule'], instant, previous)
        if background and not identifier:
            state['last_attempt_at'] = previous_attempt
        save_db(db,owner,state)
    return state,identifier


def dispatch_due(store, enqueue, *, instant=None, owner_active=None, batch_limit=1):
    from baoyan.accounts import can_run_background_job
    from baoyan.web_sources import NativeSettings, WebError
    instant = instant or datetime.now(timezone.utc)
    owner_active = owner_active or can_run_background_job
    configured = None
    with store.db() as db:
        rows = db.execute("""SELECT owner,json_extract(body, '$.official_only') AS official_only FROM notice_follows
            WHERE json_extract(body, '$.enabled') AND json_extract(body, '$.periodic')
            AND (json_extract(body, '$._retry_dispatch') OR json_extract(body, '$._needs_baseline')
                OR json_array_length(body, '$._overflow') > 0
                OR CASE WHEN json_extract(body, '$.next_check_at') IS NOT NULL
                    THEN julianday(json_extract(body, '$.next_check_at')) <= julianday(?)
                    ELSE COALESCE(julianday(json_extract(body, '$.last_attempt_at')), 0) <= julianday(?) END)
            ORDER BY julianday(json_extract(body, '$.last_attempt_at')), owner""",
            (instant.isoformat(), (instant - DAILY).isoformat())).fetchall()
    first = None
    count = 0
    for row in rows:
        owner = row['owner']
        if not row['official_only']:
            if configured is None:
                try:
                    NativeSettings.from_env()
                    configured = True
                except WebError:
                    configured = False
            if not configured:
                continue
        try:
            if not owner_active(owner):
                continue
        except sqlite3.Error:
            continue
        _, identifier = start(store, owner, instant=instant, background=True, require_only=bool(row['official_only']))
        if identifier:
            enqueue_check(store, identifier, enqueue)
            first = first or identifier
            count += 1
            if count >= batch_limit:
                break
    return first


def finish(store,job,*,transaction=None):
    if not job:return None
    context=job.get('_follow')
    if not context:return None
    if job['status'] == 'interrupted' and job.get('error') == 'QUEUE_UNAVAILABLE':
        # A delayed duplicate worker must not finalize an undispatched job.
        return None
    owner=job['_owner']
    with (store.db() if transaction is None else nullcontext(transaction)) as db:
        if transaction is None:
            db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
        if not row:return None
        state=json.loads(row[0]);target=next((t for t in state['targets'] if t['id']==context['target_id']),None)
        if not state.get('running'):return None
        if not target or target['last_job_id']!=job['id'] or not state.get('_remaining') or state['_remaining'][0]!=target['id']:return None
        if context.get('official_only'):
            from .service import check_follow_owner, WebError
            try:
                check_follow_owner(job)
            except WebError as exc:
                job['error'] = exc.code
        # A bounded check may set a watermark after reaching verified evidence.
        non_blocking = {'ENTRY_YEAR_UNVERIFIED','PUBLICATION_DATE_UNVERIFIED','DEADLINE_QUOTE_UNVERIFIED',
                        'DEADLINE_DATE_REQUIRES_REVIEW','DEADLINE_TIME_UNVERIFIED'}
        if job['notice_ids'] or job['_state'].get('sections'):
            non_blocking.add('PAGE_BUDGET_LIMITED_COVERAGE')
        incomplete = job.get('error') or next((w for w in job['warnings'] if w not in non_blocking), None)
        if job['status'] in ACTIVE:return None
        state.pop('_retry_dispatch', None)
        if job['status'] not in ('succeeded','partial'): incomplete=incomplete or 'FOLLOW_CHECK_INCOMPLETE'
        if not job['_state'].get('sources'): incomplete=incomplete or 'FOLLOW_NO_SOURCES'
        if job.get('error') in ('FOLLOW_OWNER_INACTIVE', 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE'):
            state.update(running=False,last_error=job['error'])
            if job['error'] == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE' and context.get('background'):
                # No permission decision yet. Keep this college and the untouched
                # tail eligible for the next dispatcher tick, not tomorrow's slot.
                remember_failed_dispatch(state, True)
            else:
                state['_remaining'] = []
            target['last_error']=job['error']
            save_db(db,owner,state)
            return None
        incomplete = incomplete or context.get('prior_error')
        if context.get('background') and target['id'] in state.get('_overflow', ()):
            state['_overflow'].remove(target['id'])
        if needs_second_batch(job):
            state.setdefault('_overflow', []).append(target['id'])
        target['last_error']=incomplete
        if not incomplete and not context.get('overflow'):
            target['last_success_at']=context['cutoff']
            state.get('_title_baselines', {}).pop(target['id'], None)
        elif (context.get('background') and not context['since'] and not job.get('error')
                and job['status'] == 'partial' and job['_state'].get('registered_partial')):
            # Keep the observed column's cutoff without marking the other
            # column successful. Its first later read is a separate baseline.
            state.setdefault('_title_baselines', {})[target['id']] = context['cutoff']
        # A verified section with saved notice evidence can seed an inbox even
        # when secondary pages fail. Keep the full-coverage watermark and error
        # independent, so an incomplete first check is never reported as complete.
        if (not context['since'] and not job.get('error') and job['status'] == 'succeeded'
                and job['_state'].get('sections') and job['notice_ids']):
            state.setdefault('_baselines', {})[target['id']] = context['cutoff']
        # The cutoff precedes the baseline's own writes. Remember the exact
        # versions seen, without masking a concurrent save outside this check.
        if not context['since'] and (target['last_success_at'] or target['id'] in state.get('_baselines', {})):
            state.setdefault('_baseline_versions', {})[target['id']] = {
                step['notice_id']: step['revision'] for step in job['trace']
                if step.get('notice_id') and step.get('revision')}
        if incomplete:state['last_error']='FOLLOW_SOME_FAILED'
        # The first run only establishes a baseline. Later checks deliver the
        # versions they actually observed, even if another job saves a newer one.
        if context['since']:
            from . import title_alerts
            title_alerts.record(db, job, now(), SHANGHAI)
            has_titles = title_alerts.exists(db)
            since = datetime.fromisoformat(context['since'])
            baseline_versions = state.get('_baseline_versions', {}).get(target['id'], {})
            for trace in job['trace']:
                if trace.get('step') not in ('unchanged', 'saved'):
                    continue
                # Another job may save the same publication during extraction.
                # In that case upsert reused its revision; apply all cache checks.
                cached = trace['step'] == 'unchanged' or not trace.get('changed')
                if not trace.get('notice_id') or not trace.get('revision'):
                    continue
                # An improved extraction is a new archive revision, not a new
                # publication. Recheck the original event as cached so a
                # concurrent first save cannot be lost or delivered twice.
                publication = db.execute('''SELECT published_revision FROM notice_publications
                    WHERE owner=? AND id=? AND revision=?''',
                    (owner,trace['notice_id'],trace['revision'])).fetchone()
                revision = publication[0] if publication else trace['revision']
                cached = cached or revision != trace['revision']
                if baseline_versions.get(trace['notice_id'], 0) >= revision:
                    continue
                notice = db.execute('SELECT body FROM notice_versions WHERE owner=? AND id=? AND revision=?',
                                    (owner, trace['notice_id'], revision)).fetchone()
                if not notice:
                    continue
                record = json.loads(notice['body'])
                start = publication_start(context, record, since)
                if start is None:
                    continue
                # Full extraction may be explicitly restored in a later month.
                # Promote only a title delivered to this owner and this unit.
                if (has_titles and record['revision'] == 1 and record['data'].get('published_on')
                        and db.execute('''SELECT 1 FROM notice_listing_alerts
                            WHERE owner=? AND url=? AND school=? AND department=? AND published=?''',
                            (owner, record['source']['url'], target['school'], target['department'],
                             record['data']['published_on'])).fetchone()):
                    start = min(start, datetime.fromisoformat(record['data']['published_on']).replace(tzinfo=SHANGHAI))
                since_day = start.astimezone(SHANGHAI).date().isoformat()
                published = record['data'].get('published_on')
                if (context.get('background') and context.get('listings') and record['revision'] == 1
                        and published and published < since_day):
                    continue
                if cached:
                    # In notice_versions last_seen_at is the immutable revision
                    # time. created_at on later revisions belongs to revision 1.
                    if datetime.fromisoformat(record['last_seen_at']) <= start:
                        continue
                    if record['revision'] == 1 and (not published or published < since_day):
                        continue
                detected = title_alerts.promote(db, owner, context, record, now()) if has_titles else now()
                detected_day = datetime.fromisoformat(detected).astimezone(SHANGHAI).date().isoformat()
                kind = ('updated' if record['revision'] > 1 else
                        'new' if published and since_day <= published <= detected_day else 'discovered')
                db.execute('INSERT OR IGNORE INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                           (str(uuid4()),owner,record['id'],record['revision'],target['school'],target['department'],kind,detected))
        state['_remaining'].pop(0);state['checked']+=1
        if job.get('error') == 'MODEL_RATE_LIMITED':
            # Stop the batch without disabling the user's subscription. Keep the
            # normal calendar slot; block an adjacent manual/overflow check too.
            after = datetime.fromisoformat(now()) + timedelta(minutes=1)
            state.update(running=False, last_error=job['error'], _remaining=[], _rate_until=after.isoformat())
            identifier = None
        elif job.get('error') in ('MODEL_QUOTA_OR_AUTH','MODEL_QUOTA','MODEL_NOT_CONFIGURED'):
            state.update(running=False,enabled=False,revision=state['revision']+1,last_error=job['error']);state['_remaining']=[];identifier=None
        else:identifier=next_job(store,db,owner,state,background=context.get('background',False))
        save_db(db,owner,state)
    return identifier


def finish_saved(store, db, job):
    from .service import check_follow_owner, WebError

    try:
        check_follow_owner(job)
    except WebError as error:
        job['error'] = error.code
    return finish(store, job, transaction=db)


def recover_pending_finishes(store, db):
    """A worker may die after execute() saves a result but before finish()."""
    pending = db.execute("SELECT owner,body FROM notice_follows WHERE json_extract(body,'$.running')").fetchall()
    for row in pending:
        state = json.loads(row['body'])
        current = (state.get('_remaining') or [None])[0]
        target = next((t for t in state['targets'] if t['id'] == current), None)
        if not target:
            continue
        result = db.execute("""SELECT body FROM notice_jobs WHERE owner=? AND id=?
                               AND status NOT IN ('running','queued')""",
                            (row['owner'], target['last_job_id'])).fetchone()
        if not result:
            continue
        # Do not repeat source/model calls. The existing queued_ids() startup
        # pass will pick up the next school created by finish in this transaction.
        finish_saved(store, db, json.loads(result['body']))


def recover_running_follow(db, job):
    """Resume the active periodic checkpoint once on worker startup."""
    follow = job.get('_follow')
    if not follow:
        return
    owner = job['_owner']
    row = db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()
    if not row:
        return
    state = json.loads(row[0])
    if not state.get('running') or (state.get('_remaining') or [None])[0] != follow['target_id']:
        return
    target = next((t for t in state['targets'] if t['id'] == follow['target_id']), None)
    if not target or target['last_job_id'] != job['id']:
        return
    if (follow.get('background') and state.get('enabled') and state.get('periodic')
            and not job['cancel_requested'] and not follow.get('recovered')):
        # Existing startup re-enqueues queued_ids(). The worker rechecks
        # account access before using any persisted source or model.
        follow['recovered'] = True
        job.update(status='queued', stage='queued', error=None)
        return
    state.update(running=False, last_error='NOTICE_INTERRUPTED')
    target['last_error'] = 'NOTICE_INTERRUPTED'
    save_db(db, owner, state)


def enqueue_check(store, identifier, enqueue):
    """Make both the first dispatch and chained dispatch failures visible."""
    try:enqueue(identifier)
    except Exception:
        with store.db() as db:
            # A worker may already own the job despite a lost queue acknowledgement.
            db.execute('BEGIN IMMEDIATE')
            queued = db.execute("SELECT body FROM notice_jobs WHERE id=? AND status='queued'", (identifier,)).fetchone()
            if not queued:return
            job=json.loads(queued[0])
            job.update(status='interrupted',stage='interrupted',error='QUEUE_UNAVAILABLE',updated_at=now())
            db.execute("UPDATE notice_jobs SET status='interrupted',body=? WHERE id=?", (dump(job),identifier))
            row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(job['_owner'],)).fetchone()
            if row:
                state=json.loads(row[0])
                if any(t['last_job_id']==identifier for t in state['targets']):
                    state.update(running=False,last_error='QUEUE_UNAVAILABLE')
                    remember_failed_dispatch(state, job.get('_follow', {}).get('background', False))
                    save_db(db,job['_owner'],state)


def feed(store,owner):
    with store.db() as db:
        rows=db.execute('''SELECT e.*,v.body,n.read_revision FROM notice_follow_news e
            JOIN notices n ON n.id=e.notice_id AND n.owner=e.owner
            JOIN notice_versions v ON v.id=e.notice_id AND v.owner=e.owner AND v.revision=COALESCE(
                (SELECT MAX(p.revision) FROM notice_publications p WHERE p.owner=e.owner
                 AND p.id=e.notice_id AND p.published_revision=e.revision),e.revision)
            WHERE e.owner=? AND e.revision=(SELECT MAX(x.revision) FROM notice_follow_news x WHERE x.owner=e.owner AND x.notice_id=e.notice_id)
            ORDER BY e.detected_at DESC,e.rowid DESC''',(owner,)).fetchall()
    items=[];unread=0
    for row in rows:
        record=json.loads(row['body']);record['unread']=row['read_revision']<row['revision']
        unread+=int(record['unread'])
        if len(items)<50:items.append(FollowNews(id=row['id'],school=row['school'],department=row['department'],kind=row['kind'],detected_at=row['detected_at'],notice=public_notice(record)))
    return FollowFeed(items=items,unread=unread,total=len(rows))


def create_router(store,owner_dependency,enqueue):
    router=APIRouter(prefix='/following',tags=['notice-following'])

    @router.get('',response_model=FollowState)
    def get(owner:str=Depends(owner_dependency)):return FollowState(**{k:v for k,v in read(store,owner).items() if not k.startswith('_')})

    @router.get('/official-options', response_model=list[FollowTarget])
    def official_options(owner: str = Depends(owner_dependency)):
        from ..information_search.official_direct import _ADMISSIONS
        from .official_only import available
        options = (FollowTarget(school=school, department=department)
                   for school, department in sorted(_ADMISSIONS))
        return [target for target in options if available(target.model_dump())]

    @router.put('',response_model=FollowState)
    def put(payload:FollowWrite,owner:str=Depends(owner_dependency)):
        try:state=save(store,owner,payload)
        except Conflict as error:raise HTTPException(422 if str(error)=='FOLLOW_MINIMUM_TARGETS' else 409,detail={'code':str(error)}) from None
        # A fresh scheduled directory must go through the worker's baseline
        # path, before a client can mistake it for a one-off manual discovery.
        if state.get('_needs_baseline') and not state.get('_retry_dispatch'):
            from .service import registered_watch
            from baoyan.accounts import can_run_background_job
            from baoyan.web_sources import NativeSettings, WebError
            if any(not target['last_job_id'] and not target['source_url']
                   and registered_watch(dict(target, background=True), ()) for target in state['targets']):
                try:
                    if not state.get('official_only'):
                        NativeSettings.from_env()
                    allowed = can_run_background_job(owner)
                except (WebError, sqlite3.Error):
                    allowed = False
                if allowed:
                    state, identifier = start(store, owner, background=True, require_only=bool(state.get('official_only')))
                    if identifier:
                        enqueue_check(store, identifier, enqueue)
                        state = read(store, owner)
        return FollowState(**{k:v for k,v in state.items() if not k.startswith('_')})

    @router.post('/check',response_model=FollowState)
    def check(owner:str=Depends(owner_dependency)):
        from baoyan.web_sources import NativeSettings,WebError
        current=read(store,owner)
        if current['enabled']:
            try:
                if current.get('official_only'):
                    from .official_only import available, check_owner
                    if not all(available(t) for t in current['targets']):
                        raise WebError('FOLLOW_OFFICIAL_ONLY_UNAVAILABLE')
                    check_owner(owner)
                else:
                    NativeSettings.from_env()
            except WebError as error:
                with store.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
                    if row:
                        state=json.loads(row[0]);state['last_error']=error.code;save_db(db,owner,state)
                raise HTTPException(409,detail={'code':error.code}) from None
        state,identifier=start(store,owner,require_only=bool(current.get('official_only')))
        if identifier:
            enqueue_check(store,identifier,enqueue)
            state=read(store,owner)
        return FollowState(**{k:v for k,v in state.items() if not k.startswith('_')})

    @router.get('/feed',response_model=FollowFeed)
    def news(owner:str=Depends(owner_dependency)):return feed(store,owner)

    return router
