"""Private calendar marks and dated application milestones, in Shanghai time."""
from datetime import date
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from .store import canonical
from .progress import TaskRead
import hashlib


class MarkWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    day: date
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    note: str = Field(default='', max_length=3000)
    color: Literal['sage', 'amber', 'blue', 'rose'] = 'sage'
    done: bool = False

    @field_validator('day')
    @classmethod
    def supported_year(cls, value):
        if not 2000 <= value.year <= 2100: raise ValueError('日期必须在2000至2100年之间')
        return value


class MarkCreate(MarkWrite):
    request_id: UUID


class MarkEdit(MarkWrite):
    expected_revision: int = Field(ge=1)


class CalendarMark(MarkWrite):
    id: UUID
    revision: int


class CalendarEvent(BaseModel):
    id: str
    day: date
    title: str
    kind: str
    project_id: UUID
    stage: str
    at: str


class CalendarMonth(BaseModel):
    marks: list[CalendarMark]
    events: list[CalendarEvent]
    tasks: list[TaskRead] = Field(default_factory=list)
    timezone: str = 'Asia/Shanghai'


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS application_subscriptions(
        owner TEXT PRIMARY KEY, identifier TEXT NOT NULL UNIQUE, include_tasks INTEGER NOT NULL,
        include_marks INTEGER NOT NULL)""")
    db.executescript('''CREATE TABLE IF NOT EXISTS application_calendar_marks(
        id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,day TEXT NOT NULL,
        title TEXT NOT NULL,note TEXT NOT NULL,color TEXT NOT NULL,done INTEGER NOT NULL,
        revision INTEGER NOT NULL,UNIQUE(owner,request_id));
        CREATE INDEX IF NOT EXISTS calendar_owner_day ON application_calendar_marks(owner,day);''')
    db.execute('CREATE TABLE IF NOT EXISTS calendar_create_requests(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,body TEXT NOT NULL,PRIMARY KEY(owner,request_id))')


def create_router(store, owner_dependency):
    router = APIRouter(prefix='/calendar', tags=['application-calendar'])

    def public(row):
        return CalendarMark(**{key: row[key] for key in CalendarMark.model_fields})

    def require(db, owner, identifier):
        row = db.execute('SELECT * FROM application_calendar_marks WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        if not row: raise HTTPException(404, detail={'code': 'CALENDAR_MARK_NOT_FOUND'})
        return row

    @router.get('', response_model=CalendarMonth)
    def month(year: int = Query(ge=2000, le=2100), month: int = Query(ge=1, le=12), owner: str = Depends(owner_dependency)):
        prefix = f'{year:04}-{month:02}-'
        with store.db() as db:
            rows = db.execute('SELECT * FROM application_calendar_marks WHERE owner=? AND day LIKE ? ORDER BY day,rowid', (owner, prefix+'%')).fetchall()
        events = []
        # The project limit is 1000; load every active project without UI pagination loss.
        projects = store.list(owner, limit=1000).items
        for project in projects:
            data = project.data
            milestones = [('application', data.deadline), ('interview', data.interview_at), ('follow_up', data.follow_up_at), ('offer', data.offer.confirm_by if data.offer else None)]
            for kind, instant in milestones:
                if not instant: continue
                local = instant.astimezone(ZoneInfo('Asia/Shanghai'))
                day = local.date()
                if day.isoformat().startswith(prefix):
                    events.append(CalendarEvent(id=f'{project.id}:{kind}', day=day, title=' · '.join(filter(None, [data.school, data.department, data.program])), kind=kind, project_id=project.id, stage=data.stage, at=local.isoformat()))
        from .progress import tasks
        scheduled = [task for task in tasks(store, owner) if task.data.state != 'cancelled' and task.data.due_day and task.data.due_day.isoformat().startswith(prefix)]
        return CalendarMonth(marks=[public(r) for r in rows], events=sorted(events, key=lambda e: e.at), tasks=scheduled)

    @router.post('/marks', response_model=CalendarMark, status_code=201)
    def create(payload: MarkCreate, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            fingerprint = hashlib.sha256(canonical(payload.model_dump(mode='json')).encode()).hexdigest()
            old = db.execute('SELECT * FROM calendar_create_requests WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint'] != fingerprint: raise HTTPException(409, detail={'code': 'CALENDAR_REQUEST_CONFLICT'})
                return CalendarMark.model_validate_json(old['body'])
            if db.execute('SELECT count(*) FROM application_calendar_marks WHERE owner=?', (owner,)).fetchone()[0] >= 5000:
                raise HTTPException(409, detail={'code': 'CALENDAR_MARK_LIMIT'})
            identifier = str(uuid4())
            db.execute('INSERT INTO application_calendar_marks VALUES(?,?,?,?,?,?,?,?,1)', (identifier, owner, str(payload.request_id), payload.day.isoformat(), payload.title, payload.note, payload.color, int(payload.done)))
            result = public(require(db, owner, identifier))
            db.execute('INSERT INTO calendar_create_requests VALUES(?,?,?,?)',(owner,str(payload.request_id),fingerprint,result.model_dump_json()))
            return result

    @router.patch('/marks/{identifier}', response_model=CalendarMark)
    def edit(identifier: UUID, payload: MarkEdit, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = require(db, owner, identifier)
            if old['revision'] != payload.expected_revision: raise HTTPException(409, detail={'code': 'CALENDAR_REVISION_CONFLICT'})
            db.execute('UPDATE application_calendar_marks SET day=?,title=?,note=?,color=?,done=?,revision=revision+1 WHERE owner=? AND id=?',
                       (payload.day.isoformat(), payload.title, payload.note, payload.color, int(payload.done), owner, str(identifier)))
            return public(require(db, owner, identifier))

    @router.delete('/marks/{identifier}', status_code=204)
    def remove(identifier: UUID, expected_revision: int = Query(ge=1), owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if require(db, owner, identifier)['revision'] != expected_revision: raise HTTPException(409, detail={'code': 'CALENDAR_REVISION_CONFLICT'})
            db.execute('DELETE FROM application_calendar_marks WHERE owner=? AND id=?', (owner, str(identifier)))

    return router
