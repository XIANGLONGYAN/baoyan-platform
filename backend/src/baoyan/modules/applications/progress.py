"""Additive, owner-scoped progress records; legacy project bodies stay untouched."""
from datetime import date
import hashlib
import json
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime, Field, HttpUrl, field_validator, model_validator
from .schemas import Input, Short, ProjectRead, ProjectPage
from .store import canonical, now

Priority = Literal['low', 'normal', 'high']


class PreferenceData(Input):
    priority: Priority = 'normal'
    position: int = Field(default=100000, ge=0, le=1000000)
    reason: str = Field(default='', max_length=3000)


class PreferenceWrite(Input):
    request_id: UUID
    expected_revision: int = Field(ge=0)
    data: PreferenceData


class PreferenceRead(Input):
    project_id: UUID
    revision: int
    data: PreferenceData
    updated_at: str | None = None


class TaskData(Input):
    title: Short
    project_id: UUID | None = None
    due_day: date | None = None
    priority: Priority = 'normal'
    state: Literal['open', 'done', 'cancelled'] = 'open'
    note: str = Field(default='', max_length=3000)
    archived: bool = False

    @field_validator('due_day')
    @classmethod
    def supported_day(cls, value):
        if value and not 2000 <= value.year <= 2100:
            raise ValueError('日期必须在2000至2100年之间')
        return value


class TaskCreate(Input):
    request_id: UUID
    data: TaskData


class TaskEdit(TaskCreate):
    expected_revision: int = Field(ge=1)


class TaskRead(Input):
    id: UUID
    revision: int
    created_at: str
    updated_at: str
    data: TaskData


class TaskPage(Input):
    items: list[TaskRead]
    total: int
    offset: int
    limit: int


class ProgressEventData(Input):
    kind: Literal['contact', 'result']
    category: str = Field(min_length=1, max_length=40)
    person: str = Field(default='', max_length=160)
    contact_id: UUID | None = None
    happened_at: AwareDatetime | None = None
    basis: Literal['user_confirmation', 'external_record']
    evidence: Short
    source_url: HttpUrl | None = None
    note: str = Field(default='', max_length=3000)
    voided: bool = False
    confirmed: Literal[True]

    @field_validator('source_url')
    @classmethod
    def no_credentials(cls, value):
        if value and (value.username or value.password):
            raise ValueError('来源链接不能包含登录凭据')
        return value

    @model_validator(mode='after')
    def valid_category(self):
        choices = {'contact': {'sent', 'reply', 'positive', 'rejected', 'auto_reply', 'bounced', 'materials_requested', 'interview', 'unknown'},
                   'result': {'submitted', 'camp_admitted', 'camp_excellent', 'interview_completed', 'waitlist', 'offer', 'rejected', 'withdrawn', 'other'}}
        if self.category not in choices[self.kind]:
            raise ValueError('记录类别与类型不符')
        if self.kind != 'contact' and self.contact_id is not None:
            raise ValueError('结果记录不关联联系条目')
        return self


class ProgressEventCreate(Input):
    request_id: UUID
    data: ProgressEventData


class ProgressEventEdit(ProgressEventCreate):
    expected_revision: int = Field(ge=1)


class ProgressEventRead(Input):
    id: UUID
    project_id: UUID
    revision: int
    created_at: str
    updated_at: str
    data: ProgressEventData


class ProgressEventPage(Input):
    items: list[ProgressEventRead]
    total: int
    offset: int
    limit: int


def init(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS application_progress(
            owner TEXT NOT NULL,kind TEXT NOT NULL,id TEXT NOT NULL,project_id TEXT,
            revision INTEGER NOT NULL,body TEXT NOT NULL,PRIMARY KEY(owner,kind,id));
        CREATE INDEX IF NOT EXISTS progress_project ON application_progress(owner,project_id,kind);
        CREATE TABLE IF NOT EXISTS application_progress_versions(
            owner TEXT NOT NULL,kind TEXT NOT NULL,id TEXT NOT NULL,revision INTEGER NOT NULL,
            body TEXT NOT NULL,PRIMARY KEY(owner,kind,id,revision));
        CREATE TABLE IF NOT EXISTS application_progress_requests(
            owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,body TEXT NOT NULL,
            PRIMARY KEY(owner,request_id));
    ''')


def require_project(store, owner, identifier):
    project = store.read(owner, identifier)
    if not project:
        raise HTTPException(404, detail={'code': 'APPLICATION_NOT_FOUND'})
    return project


def get(db, owner, kind, identifier):
    row = db.execute('SELECT body FROM application_progress WHERE owner=? AND kind=? AND id=?',
                     (owner, kind, str(identifier))).fetchone()
    return json.loads(row[0]) if row else None


def replay(db, owner, request_id, fingerprint):
    row = db.execute('SELECT fingerprint,body FROM application_progress_requests WHERE owner=? AND request_id=?',
                     (owner, str(request_id))).fetchone()
    if row:
        if row['fingerprint'] != fingerprint:
            raise HTTPException(409, detail={'code': 'PROGRESS_REQUEST_CONFLICT'})
        return json.loads(row['body'])


def write(store, owner, kind, payload, *, identifier=None, project_id=None):
    fingerprint = hashlib.sha256(canonical({'kind': kind, 'id': str(identifier or ''), 'project': str(project_id or ''),
                                          'payload': payload.model_dump(mode='json')}).encode()).hexdigest()
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        old_request = replay(db, owner, payload.request_id, fingerprint)
        if old_request:
            return old_request
        previous = get(db, owner, kind, identifier) if identifier else None
        expected = getattr(payload, 'expected_revision', 0)
        if identifier and kind != 'preferences' and not previous:
            raise HTTPException(404, detail={'code': 'PROGRESS_NOT_FOUND'})
        if expected != (previous['revision'] if previous else 0):
            raise HTTPException(409, detail={'code': 'PROGRESS_REVISION_CONFLICT'})
        if kind == 'task':
            project_id = payload.data.project_id
        # Validate references after replay, so an immutable successful write still
        # replays when a later legacy edit removes the referenced contact.
        if project_id:
            row = db.execute('SELECT body FROM application_projects WHERE owner=? AND id=?', (owner, str(project_id))).fetchone()
            if not row:
                raise HTTPException(404, detail={'code': 'APPLICATION_NOT_FOUND'})
            if kind == 'event' and payload.data.contact_id:
                project = ProjectRead.model_validate_json(row[0])
                if payload.data.contact_id not in {c.id for c in project.data.contacts}:
                    # Existing evidence keeps its original stable reference even
                    # after a contact is removed, but cannot acquire another one.
                    if not previous or previous['data']['contact_id'] != str(payload.data.contact_id):
                        raise HTTPException(422, detail={'code': 'CONTACT_REFERENCE_INVALID'})
        if not previous:
            total = db.execute('SELECT count(*) FROM application_progress WHERE owner=? AND kind=?', (owner, kind)).fetchone()[0]
            if total >= {'preferences': 1000, 'task': 2000, 'event': 5000}[kind]:
                raise HTTPException(409, detail={'code': 'PROGRESS_LIMIT_REACHED'})
        timestamp = now()
        result = {'revision': (previous['revision'] if previous else 0) + 1, 'updated_at': timestamp,
                  'data': payload.data.model_dump(mode='json')}
        if kind == 'preferences':
            result['project_id'] = str(project_id)
        else:
            result.update(id=previous['id'] if previous else str(uuid4()), created_at=previous['created_at'] if previous else timestamp)
            if kind == 'event': result['project_id'] = str(project_id)
        record_id = str(identifier or result.get('id'))
        raw = canonical(result)
        db.execute('INSERT INTO application_progress VALUES(?,?,?,?,?,?) ON CONFLICT(owner,kind,id) DO UPDATE SET project_id=excluded.project_id,revision=excluded.revision,body=excluded.body',
                   (owner, kind, record_id, str(project_id) if project_id else None, result['revision'], raw))
        db.execute('INSERT INTO application_progress_versions VALUES(?,?,?,?,?)', (owner, kind, record_id, result['revision'], raw))
        db.execute('INSERT INTO application_progress_requests VALUES(?,?,?,?)', (owner, str(payload.request_id), fingerprint, raw))
        return result


def tasks(store, owner, *, project_id=None, state='all', include_archived=False):
    with store.db() as db:
        rows = db.execute("SELECT body FROM application_progress WHERE owner=? AND kind='task' ORDER BY rowid DESC", (owner,)).fetchall()
    items = [TaskRead.model_validate_json(row[0]) for row in rows]
    items = [item for item in items if (project_id is None or item.data.project_id == project_id)
             and (include_archived or not item.data.archived) and (state == 'all' or item.data.state == state)]
    return sorted(items, key=lambda item: (item.data.state != 'open', item.data.due_day or date.max,
                                         {'high': 0, 'normal': 1, 'low': 2}[item.data.priority], item.created_at, str(item.id)))


def sorted_projects(store, owner, *, order, **kwargs):
    page = store.list(owner, offset=0, limit=1000, archived=kwargs['archived'], query=kwargs['query'])
    with store.db() as db:
        rows = db.execute("SELECT id,body FROM application_progress WHERE owner=? AND kind='preferences'", (owner,)).fetchall()
    preferences = {r['id']: PreferenceData(**json.loads(r['body'])['data']) for r in rows}
    def key(item):
        pref = preferences.get(str(item.id), PreferenceData())
        priority = {'high': 0, 'normal': 1, 'low': 2}[pref.priority]
        return (priority, pref.position) if order == 'priority' else (pref.position, priority)
    result = sorted(page.items, key=key)
    offset, limit = kwargs['offset'], kwargs['limit']
    return ProjectPage(items=result[offset:offset+limit], total=page.total, offset=offset, limit=limit)


def create_router(store, owner_dependency):
    router = APIRouter(tags=['application-progress'])

    @router.get('/projects/{identifier}/preferences', response_model=PreferenceRead)
    def preference(identifier: UUID, owner: str = Depends(owner_dependency)):
        require_project(store, owner, identifier)
        with store.db() as db: record = get(db, owner, 'preferences', identifier)
        return record or PreferenceRead(project_id=identifier, revision=0, data=PreferenceData())

    @router.put('/projects/{identifier}/preferences', response_model=PreferenceRead)
    def save_preference(identifier: UUID, payload: PreferenceWrite, owner: str = Depends(owner_dependency)):
        return write(store, owner, 'preferences', payload, identifier=identifier, project_id=identifier)

    @router.get('/tasks', response_model=TaskPage)
    def task_list(owner: str = Depends(owner_dependency), project_id: UUID | None = None,
                  state: Literal['all', 'open', 'done', 'cancelled'] = 'all', include_archived: bool = False,
                  offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
        if project_id: require_project(store, owner, project_id)
        items = tasks(store, owner, project_id=project_id, state=state, include_archived=include_archived)
        return TaskPage(items=items[offset:offset+limit], total=len(items), offset=offset, limit=limit)

    @router.post('/tasks', response_model=TaskRead, status_code=201)
    def create_task(payload: TaskCreate, owner: str = Depends(owner_dependency)):
        return write(store, owner, 'task', payload)

    @router.patch('/tasks/{identifier}', response_model=TaskRead)
    def edit_task(identifier: UUID, payload: TaskEdit, owner: str = Depends(owner_dependency)):
        return write(store, owner, 'task', payload, identifier=identifier)

    @router.get('/tasks/{identifier}', response_model=TaskRead)
    def task(identifier: UUID, owner: str = Depends(owner_dependency)):
        with store.db() as db: record = get(db, owner, 'task', identifier)
        if not record: raise HTTPException(404, detail={'code': 'PROGRESS_NOT_FOUND'})
        return record

    @router.get('/tasks/{identifier}/versions', response_model=list[TaskRead])
    def task_versions(identifier: UUID, owner: str = Depends(owner_dependency), before: int | None = Query(default=None, ge=1)):
        return history(owner, 'task', identifier, before)

    def history(owner, kind, identifier, before):
        with store.db() as db:
            if not get(db, owner, kind, identifier):
                raise HTTPException(404, detail={'code': 'PROGRESS_NOT_FOUND'})
            rows = db.execute('SELECT body FROM application_progress_versions WHERE owner=? AND kind=? AND id=? AND revision<? ORDER BY revision DESC LIMIT 50',
                              (owner, kind, str(identifier), before or 2**63-1)).fetchall()
        return [json.loads(row[0]) for row in rows]

    @router.get('/projects/{identifier}/events', response_model=ProgressEventPage)
    def events(identifier: UUID, owner: str = Depends(owner_dependency), offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
        require_project(store, owner, identifier)
        with store.db() as db:
            args = (owner, str(identifier))
            count = db.execute("SELECT count(*) FROM application_progress WHERE owner=? AND project_id=? AND kind='event'", args).fetchone()[0]
            rows = db.execute("SELECT body FROM application_progress WHERE owner=? AND project_id=? AND kind='event' ORDER BY rowid DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return ProgressEventPage(items=[ProgressEventRead.model_validate_json(r[0]) for r in rows], total=count, offset=offset, limit=limit)

    @router.post('/projects/{identifier}/events', response_model=ProgressEventRead, status_code=201)
    def create_event(identifier: UUID, payload: ProgressEventCreate, owner: str = Depends(owner_dependency)):
        return write(store, owner, 'event', payload, project_id=identifier)

    @router.patch('/events/{identifier}', response_model=ProgressEventRead)
    def edit_event(identifier: UUID, payload: ProgressEventEdit, owner: str = Depends(owner_dependency)):
        with store.db() as db: old = get(db, owner, 'event', identifier)
        if not old: raise HTTPException(404, detail={'code': 'PROGRESS_NOT_FOUND'})
        return write(store, owner, 'event', payload, identifier=identifier, project_id=old['project_id'])

    @router.get('/events/{identifier}/versions', response_model=list[ProgressEventRead])
    def event_versions(identifier: UUID, owner: str = Depends(owner_dependency), before: int | None = Query(default=None, ge=1)):
        return history(owner, 'event', identifier, before)

    @router.get('/export', response_class=Response, responses={200: {'content': {'application/json': {}}}})
    def export(owner: str = Depends(owner_dependency)):
        # One read transaction across current application records, including archived
        # entries. Export references, not material bodies, history or receipts.
        with store.db() as db:
            db.execute('BEGIN')
            projects = [json.loads(r[0]) for r in db.execute('SELECT body FROM application_projects WHERE owner=? ORDER BY rowid', (owner,))]
            records = [dict(kind=r['kind'], record=json.loads(r['body'])) for r in db.execute('SELECT kind,body FROM application_progress WHERE owner=? ORDER BY rowid', (owner,))]
            marks = [{k: r[k] for k in ('id', 'revision', 'day', 'title', 'note', 'color', 'done')} for r in db.execute('SELECT * FROM application_calendar_marks WHERE owner=? ORDER BY day,rowid', (owner,))]
        body = {'format': 'yanlu-applications', 'format_version': 1, 'exported_at': now(), 'timezone': 'Asia/Shanghai',
                'scope': '当前申请（含归档）、当前排序/任务/依据记录（含归档或撤回）、私人日历标记。材料仅含引用，不含正文、附件或全部历史版本，不是数据库备份。',
                'projects': projects, 'progress': records, 'calendar_marks': marks}
        return Response(canonical(body), media_type='application/json', headers={'Content-Disposition': 'attachment; filename="yanlu-applications.json"'})

    return router
