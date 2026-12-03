"""Owner-scoped keyword watches, independent from the noon publisher scan."""
import asyncio
from contextlib import contextmanager
import json
import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from baoyan.accounts import can_run_background_job
from baoyan.modules.official_notices.following import read as read_scopes
from baoyan.web_sources import WebError
from .inbox import database

Channel = Literal['web', 'wechat', 'zhihu', 'xiaohongshu', 'diandian']
CHANNELS = ('web', 'wechat', 'zhihu', 'xiaohongshu', 'diandian')
SECONDS = {'minute': 60, 'hour': 3600, 'day': 86400, 'week': 604800}
Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Rule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    keywords: list[Word] = Field(default_factory=list, max_length=12)
    interval_value: int = Field(default=1, ge=1, le=525600, strict=True)
    interval_unit: Literal['minute', 'hour', 'day', 'week'] = 'day'

    @model_validator(mode='after')
    def validate_interval(self):
        self.keywords = list(dict.fromkeys(self.keywords))
        if self.seconds > 365 * 86400 or self.enabled and not self.keywords:
            raise ValueError('开启关注需填写关键词，间隔最多365天。')
        return self

    @property
    def seconds(self):
        return self.interval_value * SECONDS[self.interval_unit]


class Status(Rule):
    channel: Channel
    due: int | None = None
    last_checked: int | None = None
    error: str | None = None


class Scope(BaseModel):
    school: str
    department: str = ''


class Item(BaseModel):
    channel: Channel
    title: str
    url: str
    excerpt: str
    received: int


class State(BaseModel):
    scopes: list[Scope]
    channels: list[Status]
    items: list[Item]


@contextmanager
def connect(path):
    with database(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_watches(
            owner TEXT, channel TEXT, rule TEXT NOT NULL, due INTEGER, checked INTEGER, error TEXT,
            lease TEXT, expires INTEGER, cursor INTEGER NOT NULL DEFAULT 0, scopes TEXT,
            PRIMARY KEY(owner,channel))""")
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_deliveries(
            owner TEXT,channel TEXT,key TEXT,title TEXT,url TEXT,excerpt TEXT,received INTEGER,
            PRIMARY KEY(owner,channel,key))""")
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_baselines(
            owner TEXT,channel TEXT,scope_key TEXT,PRIMARY KEY(owner,channel,scope_key))""")
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_seen(
            owner TEXT,channel TEXT,key TEXT,PRIMARY KEY(owner,channel,key))""")
        yield db


def scopes_for(notices, owner):
    return [Scope.model_validate(t) for t in read_scopes(notices, owner)['targets']]


def state(path, notices, owner):
    with connect(path) as db:
        rows = {r['channel']: r for r in db.execute('SELECT * FROM keyword_watches WHERE owner=?', (owner,))}
        channels = []
        for channel in CHANNELS:
            row = rows.get(channel)
            channels.append(Status(channel=channel, **(json.loads(row['rule']) if row else {}),
                                   due=row['due'] if row else None, last_checked=row['checked'] if row else None,
                                   error=row['error'] if row else None))
        items = db.execute('SELECT * FROM keyword_deliveries WHERE owner=? ORDER BY received DESC,rowid DESC LIMIT 100', (owner,))
        return State(scopes=scopes_for(notices, owner), channels=channels, items=[Item(**dict(r)) for r in items])


def save(path, owner, channel, rule, now):
    payload = rule.model_dump_json()
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT rule,checked FROM keyword_watches WHERE owner=? AND channel=?', (owner, channel)).fetchone()
        if row and row['rule'] == payload:
            return
        if row:
            previous = Rule.model_validate_json(row['rule'])
            if previous.keywords != rule.keywords or previous.enabled != rule.enabled:
                db.execute('DELETE FROM keyword_baselines WHERE owner=? AND channel=?', (owner,channel))
        due = None
        if rule.enabled:
            due = max(now, row['checked'] + rule.seconds) if row and row['checked'] is not None else now
        db.execute("""INSERT INTO keyword_watches(owner,channel,rule,due) VALUES(?,?,?,?)
            ON CONFLICT(owner,channel) DO UPDATE SET rule=excluded.rule,due=excluded.due,error=NULL,
            lease=NULL,expires=NULL,cursor=0,scopes=NULL""", (owner, channel, payload, due))


def create_router(notices, path, owner_dependency):
    router = APIRouter(prefix='/web-api/information-messages/scheduled', tags=['information-messages'])

    @router.get('', response_model=State)
    def get(owner: str = Depends(owner_dependency)):
        return state(path, notices, owner)

    @router.put('/{channel}', response_model=State)
    def put(channel: Channel, rule: Rule, owner: str = Depends(owner_dependency)):
        if rule.enabled and not scopes_for(notices, owner):
            raise HTTPException(422, detail={'code':'SCHOOL_SCOPE_REQUIRED'})
        save(path, owner, channel, rule, int(time.time()))
        return state(path, notices, owner)
    return router


def dispatch(path, notices, collector, *, clock=time.time, owner_active=can_run_background_job):
    """Advance one scope/keyword pair per tick. A stale lease cannot deliver."""
    now = int(clock())
    token = uuid4().hex
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT * FROM keyword_watches WHERE due<=? AND (lease IS NULL OR expires<=?)
            AND (channel!='diandian' OR (SELECT count(*) FROM keyword_watches
                WHERE channel='diandian' AND lease IS NOT NULL AND expires>?)<3)
            ORDER BY due,rowid LIMIT 1""", (now, now, now)).fetchone()
        if not row:
            return
        owner, channel = row['owner'], row['channel']
        db.execute('UPDATE keyword_watches SET lease=?,expires=? WHERE owner=? AND channel=?',
                   (token, now + (300 if channel == 'diandian' else 120), owner, channel))
    rule = Rule.model_validate_json(row['rule'])
    scopes = scopes_for(notices, owner)
    fingerprint = json.dumps([s.model_dump() for s in scopes], sort_keys=True)
    pairs = [(s, word) for s in scopes for word in rule.keywords]
    cursor = row['cursor'] if row['scopes'] == fingerprint and row['cursor'] < len(pairs) else 0
    records, error = [], None
    try:
        if not owner_active(owner):
            raise WebError('FOLLOW_OWNER_INACTIVE')
        if not pairs:
            raise WebError('SCHOOL_SCOPE_REQUIRED')
        scope, word = pairs[cursor]
        records = asyncio.run(asyncio.wait_for(collector(owner, channel, scope, word), timeout=240 if channel == 'diandian' else 55))
        if not owner_active(owner):
            raise WebError('FOLLOW_OWNER_INACTIVE')
    except WebError as exc:
        records, error = [], exc.code
    except (TimeoutError, OSError):
        records, error = [], 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    now = int(clock())
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        valid = db.execute('SELECT 1 FROM keyword_watches WHERE owner=? AND channel=? AND lease=?', (owner,channel,token)).fetchone()
        if not valid:
            return
        if scopes_for(notices, owner) != scopes:
            records, error, cursor = [], None, -1
        if row['scopes'] != fingerprint:
            db.execute('DELETE FROM keyword_baselines WHERE owner=? AND channel=?', (owner,channel))
        baseline_ready = False
        if pairs and cursor >= 0 and not error:
            group = json.dumps([scope.school, scope.department, word], ensure_ascii=False)
            baseline_ready = not db.execute('INSERT OR IGNORE INTO keyword_baselines VALUES(?,?,?)',
                                            (owner,channel,group)).rowcount
        for key, title, url, excerpt in records:
            first = db.execute('INSERT OR IGNORE INTO keyword_seen VALUES(?,?,?)', (owner,channel,key)).rowcount
            if not first or not baseline_ready:
                continue
            db.execute('INSERT OR IGNORE INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)',
                       (owner, channel, key, title[:500], url, excerpt[:500], now))
        if error == 'FOLLOW_TEMPORARILY_UNAVAILABLE':
            # A failed pair has not completed. Retry that pair after a bounded
            # pause rather than skipping it for the entire configured cycle.
            db.execute("""UPDATE keyword_watches SET lease=NULL,expires=NULL,error=?,due=?,cursor=?,scopes=?
                WHERE owner=? AND channel=?""",
                (error, now + min(rule.seconds, 300), cursor, fingerprint, owner, channel))
            return
        complete = error == 'FOLLOW_OWNER_INACTIVE' or cursor + 1 >= len(pairs)
        previous_error = row['error'] if row['error'] != 'FOLLOW_TEMPORARILY_UNAVAILABLE' else None
        cycle_error = error or (previous_error if cursor > 0 else None)
        db.execute("""UPDATE keyword_watches SET lease=NULL,expires=NULL,error=?,checked=?,due=?,cursor=?,scopes=?
            WHERE owner=? AND channel=?""",
            (cycle_error, now if complete else row['checked'], now + rule.seconds if complete else now,
             0 if complete else cursor + 1, fingerprint, owner, channel))
