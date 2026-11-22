"""Owner-managed, read-only iCalendar subscriptions."""
from datetime import datetime, timezone
import hmac
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from .progress import tasks


class SubscriptionOptions(BaseModel):
    include_tasks: bool = False
    include_marks: bool = False


class Subscription(SubscriptionOptions):
    path: str


def folded(line):
    """Fold at 75 UTF-8 octets, including the continuation space."""
    parts, part, width = [], [], 0
    for char in line:
        size = len(char.encode())
        if width + size > 75:
            parts.append(''.join(part))
            part, width = [' '], 1
        part.append(char)
        width += size
    return '\r\n'.join([*parts, ''.join(part)])


def event(uid, start, title, revision, stamp):
    title = re.sub(r'[\x00-\x1f\x7f]+', ' ', title)
    title = title.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;')
    if isinstance(start, datetime):
        when = start.astimezone(timezone.utc).strftime('DTSTART:%Y%m%dT%H%M%SZ')
    else:
        when = start.strftime('DTSTART;VALUE=DATE:%Y%m%d')
    return ['BEGIN:VEVENT', f'UID:{uid}@yanluai.cn', f'DTSTAMP:{stamp}',
            f'SEQUENCE:{revision}', when, folded('SUMMARY:' + title), 'END:VEVENT']


def render(store, sub):
    owner = sub['owner']
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Yanlu AI//Applications//ZH',
             'CALSCALE:GREGORIAN', 'X-WR-CALNAME:研路申请日程']
    for project in store.list(owner, limit=1000).items:
        data = project.data
        name = ' · '.join(filter(None, [data.school, data.department, data.program]))
        for kind, label, at in [('deadline', '申请截止', data.deadline),
                                ('interview', '面试', data.interview_at),
                                ('followup', '联系跟进', data.follow_up_at),
                                ('offer', 'Offer 确认', data.offer.confirm_by if data.offer else None)]:
            if at:
                lines.extend(event(f'{project.id}-{kind}', at, f'{label} · {name}', project.revision, stamp))
    if sub['include_tasks']:
        for task in tasks(store, owner):
            if task.data.due_day and task.data.state != 'cancelled':
                lines.extend(event(f'task-{task.id}', task.data.due_day, task.data.title, task.revision, stamp))
    if sub['include_marks']:
        from datetime import date
        with store.db() as db:
            for mark in db.execute('SELECT id, day, title, revision FROM application_calendar_marks WHERE owner=?', (owner,)):
                lines.extend(event('mark-' + mark['id'], date.fromisoformat(mark['day']), mark['title'], mark['revision'], stamp))
    return '\r\n'.join([*lines, 'END:VCALENDAR', ''])


def create_router(store, owner_dependency, secret):
    router = APIRouter(tags=['calendar-subscription'])
    settings = '/web-api/applications/calendar/subscription'

    def signature(identifier):
        return hmac.digest(secret().encode(), ('calendar-feed:' + identifier).encode(), 'sha256').hex()

    def view(row):
        identifier = row['identifier']
        return Subscription(include_tasks=bool(row['include_tasks']), include_marks=bool(row['include_marks']),
                            path=f'/calendar-feed/{identifier}.{signature(identifier)}.ics')

    @router.get(settings, response_model=Subscription | None)
    def read_subscription(owner: str = Depends(owner_dependency)):
        with store.db() as db:
            row = db.execute('SELECT * FROM application_subscriptions WHERE owner=?', (owner,)).fetchone()
            return view(row) if row else None

    @router.post(settings, response_model=Subscription)
    def save_subscription(options: SubscriptionOptions, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute('''INSERT INTO application_subscriptions VALUES(?,?,?,?)
                ON CONFLICT(owner) DO UPDATE SET include_tasks=excluded.include_tasks, include_marks=excluded.include_marks''',
                       (owner, uuid4().hex, options.include_tasks, options.include_marks))
            return view(db.execute('SELECT * FROM application_subscriptions WHERE owner=?', (owner,)).fetchone())

    @router.post(settings + '/revoke', status_code=204)
    def revoke(owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute('DELETE FROM application_subscriptions WHERE owner=?', (owner,))

    @router.get('/calendar-feed/{token}.ics', include_in_schema=False)
    def feed(token: str):
        identifier, _, supplied = token.partition('.')
        if not re.fullmatch('[a-f0-9]{32}', identifier) or not re.fullmatch('[a-f0-9]{64}', supplied) or not hmac.compare_digest(signature(identifier), supplied):
            raise HTTPException(404)
        with store.db() as db:
            sub = db.execute('SELECT * FROM application_subscriptions WHERE identifier=?', (identifier,)).fetchone()
        if not sub:
            raise HTTPException(404)
        return Response(render(store, sub), media_type='text/calendar; charset=utf-8',
                        headers={'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer'})
    return router
