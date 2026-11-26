"""College follows, scheduled refresh, durable progress and private update feed."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, StringConstraints, field_validator, model_validator
from typing import Annotated, Literal
from .schemas import Input, Start, Criteria, Notice
from .store import now, dump, Conflict, public_notice

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ACTIVE = ('queued', 'running')
DAILY = timedelta(hours=24)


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


class FollowWrite(Input):
    expected_revision: int = Field(ge=0)
    enabled: bool = True
    periodic: bool = False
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
    return dict(revision=0, enabled=False, entry_year=datetime.now(timezone.utc).year+1, targets=[],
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
        state.update(revision=state['revision']+1,enabled=payload.enabled,periodic=payload.enabled and periodic,entry_year=payload.entry_year,targets=targets,
                     last_attempt_at=None,last_error=None,checked=0)
        state.pop('_remaining', None)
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
        if not row:
            state.update(enabled=True, periodic=True)
        state['targets'].append(dict(target.model_dump(),id=str(uuid4()),last_success_at=None,last_error=None,last_job_id=None))
        state['revision'] += 1
        save_db(db,owner,state)


def next_job(store, db, owner, state, *, background=False):
    while state.get('_remaining'):
        target_id = state['_remaining'][0]
        target = next(t for t in state['targets'] if t['id']==target_id)
        criteria = Criteria(schools=[target['school']],topic=target['department']+' 推免 夏令营 招生通知',
                            entry_year=state['entry_year'],max_searches=4,max_pages=8,
                            source_urls=[target['source_url']] if target['source_url'] else [])
        try: job,_ = store._create(db,owner,Start(request_id=uuid4(),criteria=criteria),None)
        except Conflict:
            state.update(running=False,last_error='NOTICE_LIMIT_REACHED');return None
        job['_follow'] = {'target_id':target_id,'since':target['last_success_at'], 'department':target['department'],
                          'school':target['school'],'cutoff':job['created_at'],'background':background}
        db.execute('UPDATE notice_jobs SET body=? WHERE id=?',(dump(job),job['id']))
        target['last_job_id']=job['id'];state['running']=True
        return job['id']
    state['running']=False
    return None


def start(store,owner,*,instant=None,background=False):
    instant = instant or datetime.now(timezone.utc)
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
        if not row:return empty(),None
        state=json.loads(row[0])
        if not state['enabled'] or (background and not state.get('periodic')):return state,None
        if state['running']:
            target_id = (state.get('_remaining') or [None])[0]
            target = next((t for t in state['targets'] if t['id']==target_id),None)
            job = db.execute('SELECT status FROM notice_jobs WHERE owner=? AND id=?',(owner,target['last_job_id'])).fetchone() if target else None
            if job and job[0] in ACTIVE:return state,None
            state['running']=False
        minimum_interval = DAILY if background else timedelta(minutes=10)
        if state['last_attempt_at'] and instant-datetime.fromisoformat(state['last_attempt_at'])<minimum_interval:
            save_db(db,owner,state);return state,None
        # One failed college cannot advance the watermark of another.
        previous_attempt = state['last_attempt_at']
        state.update(last_attempt_at=instant.isoformat(),last_error=None,checked=0,_remaining=[t['id'] for t in state['targets']])
        identifier=next_job(store,db,owner,state,background=background)
        if background and not identifier:
            state['last_attempt_at'] = previous_attempt
        save_db(db,owner,state)
    return state,identifier


def dispatch_due(store, enqueue, *, instant=None, owner_active=None):
    from baoyan.accounts import can_run_background_job
    from baoyan.web_sources import NativeSettings, WebError
    instant = instant or datetime.now(timezone.utc)
    owner_active = owner_active or can_run_background_job
    try:
        NativeSettings.from_env()
    except WebError:
        return
    with store.db() as db:
        rows = db.execute("""SELECT owner FROM notice_follows
            WHERE json_extract(body, '$.enabled') AND json_extract(body, '$.periodic')
            AND COALESCE(json_extract(body, '$.last_attempt_at'), '') <= ?
            ORDER BY json_extract(body, '$.last_attempt_at'), owner""",
            ((instant - DAILY).isoformat(),)).fetchall()
    for row in rows:
        owner = row['owner']
        try:
            if not owner_active(owner):
                continue
        except sqlite3.Error:
            return
        _, identifier = start(store, owner, instant=instant, background=True)
        if identifier:
            enqueue_check(store, identifier, enqueue)
            return identifier
    return None


def finish(store,job):
    if not job:return None
    context=job.get('_follow')
    if not context:return None
    owner=job['_owner']
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
        if not row:return None
        state=json.loads(row[0]);target=next((t for t in state['targets'] if t['id']==context['target_id']),None)
        if not target or target['last_job_id']!=job['id'] or not state.get('_remaining') or state['_remaining'][0]!=target['id']:return None
        # A bounded check may set a watermark after reaching verified evidence.
        non_blocking = {'ENTRY_YEAR_UNVERIFIED','PUBLICATION_DATE_UNVERIFIED','DEADLINE_QUOTE_UNVERIFIED',
                        'DEADLINE_DATE_REQUIRES_REVIEW','DEADLINE_TIME_UNVERIFIED'}
        if job['notice_ids'] or job['_state'].get('sections'):
            non_blocking.add('PAGE_BUDGET_LIMITED_COVERAGE')
        incomplete = job.get('error') or next((w for w in job['warnings'] if w not in non_blocking), None)
        if job['status'] in ACTIVE:return None
        if job['status'] not in ('succeeded','partial'): incomplete=incomplete or 'FOLLOW_CHECK_INCOMPLETE'
        if not job['_state'].get('sources'): incomplete=incomplete or 'FOLLOW_NO_SOURCES'
        if job.get('error') in ('FOLLOW_OWNER_INACTIVE', 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'):
            state.update(running=False,last_error=job['error'],_remaining=[])
            target['last_error']=job['error']
            save_db(db,owner,state)
            return None
        target['last_error']=incomplete
        if not incomplete:target['last_success_at']=context['cutoff']
        if incomplete:state['last_error']='FOLLOW_SOME_FAILED'
        for trace in job['trace']:
            if trace.get('step')!='saved' or not trace.get('changed'):continue
            notice=db.execute('SELECT body FROM notices WHERE owner=? AND id=?',(owner,trace['notice_id'])).fetchone()
            if not notice:continue
            record=json.loads(notice[0]);published=record['data'].get('published_on')
            kind='initial' if not context['since'] else 'updated' if record['revision']>1 else 'discovered' if not published or published<context['since'][:10] else 'new'
            # The first run establishes a baseline. Only later successful checks
            # create an update item, so a new follow never floods the feed.
            if context['since']:
                db.execute('INSERT OR IGNORE INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                           (str(uuid4()),owner,record['id'],record['revision'],target['school'],target['department'],kind,now()))
        state['_remaining'].pop(0);state['checked']+=1
        if job.get('error') in ('MODEL_QUOTA_OR_AUTH','MODEL_QUOTA','MODEL_NOT_CONFIGURED'):
            state.update(running=False,enabled=False,revision=state['revision']+1,last_error=job['error']);state['_remaining']=[];identifier=None
        else:identifier=next_job(store,db,owner,state,background=context.get('background',False))
        save_db(db,owner,state)
    return identifier


def enqueue_check(store, identifier, enqueue):
    """Make both the first dispatch and chained dispatch failures visible."""
    try:enqueue(identifier)
    except Exception:
        job=store.get(identifier)
        if not job:return
        job.update(status='interrupted',stage='interrupted',error='QUEUE_UNAVAILABLE');store.save(job)
        with store.db() as db:
            row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(job['_owner'],)).fetchone()
            if row:
                state=json.loads(row[0])
                if any(t['last_job_id']==identifier for t in state['targets']):
                    state.update(running=False,last_error='QUEUE_UNAVAILABLE')
                    save_db(db,job['_owner'],state)


def feed(store,owner):
    with store.db() as db:
        rows=db.execute('''SELECT e.*,n.body,n.read_revision,n.revision AS current_revision FROM notice_follow_news e
            JOIN notices n ON n.id=e.notice_id AND n.owner=e.owner
            WHERE e.owner=? AND e.revision=(SELECT MAX(x.revision) FROM notice_follow_news x WHERE x.owner=e.owner AND x.notice_id=e.notice_id)
            ORDER BY e.detected_at DESC,e.rowid DESC''',(owner,)).fetchall()
    items=[];unread=0
    for row in rows:
        record=json.loads(row['body']);record['unread']=row['read_revision']<row['current_revision']
        unread+=int(record['unread'])
        if len(items)<50:items.append(FollowNews(id=row['id'],school=row['school'],department=row['department'],kind=row['kind'],detected_at=row['detected_at'],notice=public_notice(record)))
    return FollowFeed(items=items,unread=unread,total=len(rows))


def create_router(store,owner_dependency,enqueue):
    router=APIRouter(prefix='/following',tags=['notice-following'])

    @router.get('',response_model=FollowState)
    def get(owner:str=Depends(owner_dependency)):return FollowState(**{k:v for k,v in read(store,owner).items() if not k.startswith('_')})

    @router.put('',response_model=FollowState)
    def put(payload:FollowWrite,owner:str=Depends(owner_dependency)):
        try:state=save(store,owner,payload)
        except Conflict as error:raise HTTPException(422 if str(error)=='FOLLOW_MINIMUM_TARGETS' else 409,detail={'code':str(error)}) from None
        return FollowState(**{k:v for k,v in state.items() if not k.startswith('_')})

    @router.post('/check',response_model=FollowState)
    def check(owner:str=Depends(owner_dependency)):
        from baoyan.web_sources import NativeSettings,WebError
        current=read(store,owner)
        if current['enabled']:
            try:NativeSettings.from_env()
            except WebError as error:
                with store.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT body FROM notice_follows WHERE owner=?',(owner,)).fetchone()
                    if row:
                        state=json.loads(row[0]);state['last_error']=error.code;save_db(db,owner,state)
                raise HTTPException(409,detail={'code':error.code}) from None
        state,identifier=start(store,owner)
        if identifier:
            enqueue_check(store,identifier,enqueue)
            state=read(store,owner)
        return FollowState(**{k:v for k,v in state.items() if not k.startswith('_')})

    @router.get('/feed',response_model=FollowFeed)
    def news(owner:str=Depends(owner_dependency)):return feed(store,owner)

    return router
