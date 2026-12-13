"""Owner-scoped keyword watches, independent from the noon publisher scan."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from baoyan.accounts import can_run_background_job
from baoyan.modules.official_notices.following import read as read_scopes
from baoyan.web_sources import WebError
from .inbox import database

Channel = Literal['web', 'zhihu', 'xiaohongshu', 'diandian']
CHANNELS = ('web', 'zhihu', 'xiaohongshu', 'diandian')
XHS_PEERS = {'xiaohongshu': 'diandian', 'diandian': 'xiaohongshu'}
SECONDS = {'minute': 60, 'hour': 3600, 'day': 86400, 'week': 604800}
RETRY_SECONDS = 5 * 60
# Retrying a different keyword cannot fix a channel-wide login or configuration
# failure. Leave the next scheduled cycle enabled, including existing baselines.
CHANNEL_BLOCKED = {
    'FOLLOW_OWNER_INACTIVE', 'LOGIN_REQUIRED', 'XHS_COLLECTION_DISABLED',
    'DIANDIAN_LOGIN_REQUIRED', 'DIANDIAN_VERIFICATION_REQUIRED', 'DIANDIAN_AUTHORIZATION_ERROR',
    'DIANDIAN_ACCOUNT_RESTRICTED', 'DIANDIAN_AUTH_WINDOW_OPEN', 'DIANDIAN_NOT_CONFIGURED',
    'ZHIHU_AUTH_REQUIRED', 'ZHIHU_HTTP_401', 'ZHIHU_NOT_CONFIGURED', 'ZHIHU_FREE_QUOTA_UNAVAILABLE',
    'MODEL_QUOTA_OR_AUTH', 'MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE',
}
TRANSIENT_ERRORS = {
    'FOLLOW_TEMPORARILY_UNAVAILABLE', 'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE',
    'DIANDIAN_BUSY', 'DIANDIAN_ANSWER_TIMEOUT', 'ZHIHU_QUOTA_BUSY', 'XHS_WORKER_BUSY', 'TASK_LIMIT_REACHED',
}
Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Scope(BaseModel):
    school: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    department: str = Field(default='', max_length=100)


class Rule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    keywords: list[Word] = Field(default_factory=list, max_length=12)
    interval_value: int = Field(default=1, ge=1, le=525600, strict=True)
    interval_unit: Literal['minute', 'hour', 'day', 'week'] = 'day'

    time_of_day: Annotated[str, StringConstraints(pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')] | None = None
    scopes: list[Scope] | None = Field(default=None, min_length=1, max_length=12)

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
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_preparations(
            owner TEXT, channel TEXT, PRIMARY KEY(owner,channel))""")
        # An empty key marks an existing group eligible to check the first
        # results of an added keyword. Nonempty keys are candidates, not alerts.
        db.execute("""CREATE TABLE IF NOT EXISTS keyword_overlaps(
            owner TEXT, channel TEXT, scope_key TEXT, added_word TEXT, key TEXT, expires INTEGER NOT NULL,
            PRIMARY KEY(owner,channel,scope_key,added_word,key))""")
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
        items = db.execute("SELECT * FROM keyword_deliveries WHERE owner=? AND channel IN ('web','zhihu','xiaohongshu','diandian') ORDER BY received DESC,rowid DESC LIMIT 100", (owner,))
        return State(scopes=scopes_for(notices, owner), channels=channels, items=[Item(**dict(r)) for r in items])


def save(path, owner, channel, rule, now):
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        write_rule(db, owner, channel, rule, now)


def write_rule(db, owner, channel, rule, now):
    # Both names share one visible switch. Reconcile only on an explicit save,
    # even if that save leaves the selected rule unchanged. The ordinary pause
    # path revokes any in-flight lease and preserves the other rule's settings.
    peer = XHS_PEERS.get(channel)
    if peer:
        row = db.execute('SELECT rule FROM keyword_watches WHERE owner=? AND channel=?', (owner, peer)).fetchone()
        if row:
            other = Rule.model_validate_json(row['rule'])
            if other.enabled:
                _write_rule(db, owner, peer, other.model_copy(update={'enabled': False}), now)
    _write_rule(db, owner, channel, rule, now)


def _write_rule(db, owner, channel, rule, now):
    payload = rule.model_dump_json()
    row = db.execute('SELECT rule,checked,due FROM keyword_watches WHERE owner=? AND channel=?', (owner, channel)).fetchone()
    if row and Rule.model_validate_json(row['rule']) == rule:
        return
    previous = Rule.model_validate_json(row['rule']) if row else None
    scope_changed = not previous or (previous.keywords, previous.enabled, previous.scopes) != (rule.keywords, rule.enabled, rule.scopes)
    # A keyword edit should neither move the weekly slot nor convert unread
    # matches for unchanged keywords into historical records.
    active = bool(previous and previous.enabled and rule.enabled and previous.time_of_day and rule.time_of_day)
    reset = scope_changed and not (active and previous.scopes == rule.scopes)
    if reset:
        db.execute('DELETE FROM keyword_baselines WHERE owner=? AND channel=?', (owner,channel))
        db.execute('DELETE FROM keyword_preparations WHERE owner=? AND channel=?', (owner,channel))
    elif scope_changed:
        db.execute("""DELETE FROM keyword_baselines WHERE owner=? AND channel=?
                      AND CASE WHEN json_valid(scope_key) THEN json_extract(scope_key, '$[2]')
                          NOT IN (SELECT value FROM json_each(?)) ELSE 1 END""",
                   (owner, channel, json.dumps(rule.keywords)))
    added = set(rule.keywords) - set(previous.keywords) if previous else set()
    if scope_changed:
        db.execute("""DELETE FROM keyword_overlaps WHERE owner=? AND channel=? AND (
                      added_word NOT IN (SELECT value FROM json_each(?)) OR
                      scope_key NOT IN (SELECT scope_key FROM keyword_baselines WHERE owner=? AND channel=?))""",
                   (owner, channel, json.dumps(rule.keywords), owner, channel))
    due = None
    if rule.enabled:
        if (active and previous.time_of_day == rule.time_of_day and previous.seconds == rule.seconds
                and row['due'] is not None):
            due = row['due']
        elif rule.time_of_day:
            zone = timezone(timedelta(hours=8))
            hour, minute = map(int, rule.time_of_day.split(':'))
            first = datetime.fromtimestamp(now, zone).replace(hour=hour, minute=minute, second=0, microsecond=0)
            anchor = int(first.timestamp())
            due = anchor if anchor >= now else anchor + ((now-anchor + rule.seconds-1)//rule.seconds)*rule.seconds
        else:
            due = max(now, row['checked'] + rule.seconds) if row and row['checked'] is not None else now
    if added and not reset and row['checked'] is not None and due is not None:
        # No reverse inference from an initial or still-incomplete baseline.
        db.executemany("""INSERT OR IGNORE INTO keyword_overlaps
                         SELECT owner,channel,scope_key,?,'',? FROM keyword_baselines WHERE owner=? AND channel=?
                         AND NOT EXISTS(SELECT 1 FROM keyword_preparations WHERE owner=? AND channel=?)""",
                       [(word, due + 2*rule.seconds, owner, channel, owner, channel) for word in added])
    if rule.enabled and rule.time_of_day and (reset or added):
        db.execute('INSERT OR IGNORE INTO keyword_preparations VALUES(?,?)', (owner,channel))
    db.execute("""INSERT INTO keyword_watches(owner,channel,rule,due) VALUES(?,?,?,?)
        ON CONFLICT(owner,channel) DO UPDATE SET rule=excluded.rule,due=excluded.due,error=NULL,
        lease=NULL,expires=NULL,cursor=0,scopes=CASE WHEN ? THEN NULL ELSE keyword_watches.scopes END""", (owner, channel, payload, due, reset))


def xhs_unavailable(collection_enabled):
    from ..information_search import diandian

    if not collection_enabled:
        return 'XHS_COLLECTION_DISABLED'
    if not diandian.enabled():
        return 'DIANDIAN_NOT_CONFIGURED'
    return None


def create_router(notices, path, owner_dependency, *, collection_enabled=True):
    def require_available(channel, rule):
        # Allow pausing and reading an existing watch during a service outage.
        if channel in XHS_PEERS and rule.enabled:
            if error := xhs_unavailable(collection_enabled):
                raise HTTPException(503, detail={'code': error})

    router = APIRouter(prefix='/web-api/information-messages/scheduled', tags=['information-messages'])

    @router.get('', response_model=State)
    def get(owner: str = Depends(owner_dependency)):
        return state(path, notices, owner)

    @router.put('/{channel}', response_model=State)
    def put(channel: Channel, rule: Rule, owner: str = Depends(owner_dependency)):
        if rule.enabled and rule.time_of_day is None:
            rule = rule.model_copy(update={'time_of_day':'12:00'})
        if rule.enabled and not rule.scopes and not scopes_for(notices, owner):
            raise HTTPException(422, detail={'code':'SCHOOL_SCOPE_REQUIRED'})
        require_available(channel, rule)
        save(path, owner, channel, rule, int(time.time()))
        return state(path, notices, owner)
    from .scheduled_instruction import Instruction, plan
    @router.post('/instruction', response_model=State)
    async def from_instruction(body: Instruction, owner: str = Depends(owner_dependency)):
        with connect(path) as db:
            old = dict(db.execute('SELECT channel,rule FROM keyword_watches WHERE owner=?', (owner,)))
        previous = {channel: Rule.model_validate_json(payload) for channel,payload in old.items() if channel in CHANNELS}
        rules = await plan(body, previous, scopes_for(notices, owner))
        if any(rule.scopes is None for rule in rules.values()) and not scopes_for(notices, owner):
            raise HTTPException(422, detail={'code':'SCHOOL_SCOPE_REQUIRED'})
        now = int(time.time())
        with connect(path) as db:
            db.execute('BEGIN IMMEDIATE')
            # An instruction planned against stale settings must not silently
            # pause a sibling rule saved while the model was generating.
            affected = set(rules) | {XHS_PEERS[key] for key in rules if key in XHS_PEERS}
            for channel in affected:
                current = db.execute('SELECT rule FROM keyword_watches WHERE owner=? AND channel=?',(owner,channel)).fetchone()
                if (current[0] if current else None) != old.get(channel):
                    raise HTTPException(409,detail={'code':'WATCH_RULE_CHANGED'})
            # Validate the entire instruction before changing any peer or its baseline.
            for channel, rule in rules.items():
                require_available(channel, rule)
            for channel, rule in rules.items():
                write_rule(db, owner, channel, rule, now)
        return state(path, notices, owner)

    return router


def _pending_key(db, owner, channel, key, url):
    # Both Rednote adapters represent the same subscription. A provider switch
    # must not resend a note whose signed URL or path variant has changed.
    if channel not in XHS_PEERS:
        return key, False
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in ('www.xiaohongshu.com', 'xiaohongshu.com'):
        return key, False
    note = re.fullmatch(r'/(?:explore|discovery/item|search_result)/([0-9a-f]{24})/?', parsed.path)
    if not note:
        return key, False
    keys = (note[1], '/explore/' + note[1], '/discovery/item/' + note[1], '/search_result/' + note[1])
    if db.execute("""SELECT 1 FROM keyword_seen WHERE owner=? AND channel IN ('diandian','xiaohongshu')
                      AND key IN (?,?,?,?,?) LIMIT 1""", (owner, key, *keys)).fetchone():
        return note[1], True
    return note[1], False


def _group(scope, word):
    return json.dumps([scope.school, scope.department, word], ensure_ascii=False)


def _new_match(db, owner, channel, scope, word, group, baseline_ready, key, url):
    key, seen_alias = _pending_key(db, owner, channel, key, url)
    if not key:
        return None
    first = not seen_alias and db.execute('INSERT OR IGNORE INTO keyword_seen VALUES(?,?,?)',
                                         (owner,channel,key)).rowcount
    if not baseline_ready:
        if first:
            # A new word's first scan never delivers. Only an independently
            # matched, established group at the same school may claim it later.
            db.execute("""INSERT OR IGNORE INTO keyword_overlaps
                          SELECT owner,channel,scope_key,added_word,?,expires FROM keyword_overlaps
                          WHERE owner=? AND channel=? AND added_word=? AND key=''
                          AND json_extract(scope_key,'$[0]')=? AND json_extract(scope_key,'$[1]')=?""",
                       (key, owner, channel, word, scope.school, scope.department))
        return None
    if not first:
        if not db.execute("""SELECT 1 FROM keyword_overlaps WHERE owner=? AND channel=?
                             AND scope_key=? AND key=?""", (owner, channel, group, key)).fetchone():
            return None
        db.execute('DELETE FROM keyword_overlaps WHERE owner=? AND channel=? AND key=?', (owner, channel, key))
    return key


def dispatch(path, notices, collector, *, clock=time.time, owner_active=can_run_background_job):
    """Advance one scope/keyword pair per tick. A stale lease cannot deliver."""
    now = int(clock())
    token = uuid4().hex
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT *,EXISTS(SELECT 1 FROM keyword_preparations p WHERE p.owner=w.owner AND p.channel=w.channel) AS preparing
            FROM keyword_watches w WHERE channel IN ('web','zhihu','xiaohongshu','diandian') AND (due<=? OR EXISTS(SELECT 1 FROM keyword_preparations p WHERE p.owner=w.owner AND p.channel=w.channel))
            AND (expires IS NULL OR expires<=?)
            AND (channel NOT IN ('xiaohongshu','diandian') OR (SELECT count(*) FROM keyword_watches
                WHERE channel IN ('xiaohongshu','diandian') AND lease IS NOT NULL AND expires>?)<3)
            ORDER BY rowid LIMIT 1""", (now, now, now)).fetchone()
        if not row:
            return
        owner, channel = row['owner'], row['channel']
        # Once due, restart at the first pair. Completed baselines can now
        # deliver; unprepared pairs still just record their own history.
        ready = set()
        if row['preparing'] and now >= row['due']:
            row = dict(row, preparing=False, cursor=0)
            db.execute('DELETE FROM keyword_preparations WHERE owner=? AND channel=?', (owner,channel))
            db.execute('UPDATE keyword_watches SET cursor=0 WHERE owner=? AND channel=?', (owner,channel))
        elif row['preparing']:
            ready = {r[0] for r in db.execute('SELECT scope_key FROM keyword_baselines WHERE owner=? AND channel=?',
                                              (owner, channel))}
        # A rule's due time anchors its next cycle. Ordering repeatedly by that
        # anchor lets an overdue batch monopolize every tick, and a minute rule
        # can consume every other plan's baseline window. Rotate eligible rows
        # under the claim lock. All references use the stable (owner, channel).
        db.execute('''UPDATE keyword_watches SET rowid=(SELECT MAX(rowid)+1 FROM keyword_watches),
                      lease=?,expires=? WHERE owner=? AND channel=?''',
                   (token, now + (300 if channel in ('diandian', 'xiaohongshu') else 120), owner, channel))
    rule = Rule.model_validate_json(row['rule'])
    scopes = rule.scopes or scopes_for(notices, owner)
    fingerprint = json.dumps([s.model_dump() for s in scopes], sort_keys=True)
    pairs = [(s, word) for s in scopes for word in rule.keywords]
    cursor = row['cursor'] if row['scopes'] == fingerprint and row['cursor'] < len(pairs) else 0
    if ready and row['scopes'] == fingerprint:
        while cursor < len(pairs) and _group(*pairs[cursor]) in ready:
            cursor += 1
    records, error = [], None
    try:
        if not owner_active(owner):
            raise WebError('FOLLOW_OWNER_INACTIVE')
        if not pairs:
            raise WebError('SCHOOL_SCOPE_REQUIRED')
        if cursor < len(pairs):
            scope, word = pairs[cursor]
            records = asyncio.run(asyncio.wait_for(collector(owner, channel, scope, word), timeout=240 if channel in ('diandian', 'xiaohongshu') else 55))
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
        if not rule.scopes and scopes_for(notices, owner) != scopes:
            records, error, cursor = [], None, -1
        # A transient failure while preparing the baseline would otherwise
        # consume the next scheduled delivery just to establish that baseline.
        # A cleared lease with a deadline is a single durable retry, not an
        # active browser slot. Keep the original due time and keyword cursor.
        if cursor >= 0 and error in TRANSIENT_ERRORS and row['expires'] is None:
            retry_at = now + RETRY_SECONDS
            if row['preparing'] and row['due'] > now:
                retry_at = min(retry_at, row['due'])
            if retry_at < row['due'] + rule.seconds:
                db.execute('UPDATE keyword_watches SET lease=NULL,expires=? WHERE owner=? AND channel=?',
                           (retry_at, owner, channel))
                return
        if row['scopes'] != fingerprint:
            db.execute('DELETE FROM keyword_baselines WHERE owner=? AND channel=?', (owner,channel))
            db.execute('DELETE FROM keyword_overlaps WHERE owner=? AND channel=?', (owner,channel))
        # Allow one missed tick (e.g. re-login), never replay an unbounded backlog.
        db.execute('DELETE FROM keyword_overlaps WHERE owner=? AND channel=? AND expires<=?', (owner, channel, now))
        baseline_ready = False
        if 0 <= cursor < len(pairs) and not error:
            group = _group(scope, word)
            baseline_ready = not db.execute('INSERT OR IGNORE INTO keyword_baselines VALUES(?,?,?)',
                                            (owner,channel,group)).rowcount
        for key, title, url, excerpt in records:
            key = _new_match(db, owner, channel, scope, word, group, baseline_ready, key, url)
            if key is None:
                continue
            db.execute('INSERT OR IGNORE INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)',
                       (owner, channel, key, title[:500], url, excerpt[:500], now))
        if baseline_ready:
            # One successful regular check closes the group's window even
            # when the added result did not recur. Failures keep it retryable.
            db.execute('DELETE FROM keyword_overlaps WHERE owner=? AND channel=? AND scope_key=?',
                       (owner, channel, group))
        complete = error in CHANNEL_BLOCKED or cursor + 1 >= len(pairs)
        cycle_error = error or (row['error'] if cursor > 0 else None)
        next_due = now + rule.seconds if complete else now
        if rule.time_of_day:
            anchor = row['due']
            next_due = anchor + (max(0, now-anchor)//rule.seconds + 1)*rule.seconds if complete and cursor >= 0 else anchor
        if row['preparing']:
            if complete:
                db.execute('DELETE FROM keyword_preparations WHERE owner=? AND channel=?',(owner,channel))
            if not error or row['due'] > now:
                next_due = row['due']
        db.execute("""UPDATE keyword_watches SET lease=NULL,expires=NULL,error=?,checked=?,due=?,cursor=?,scopes=?
            WHERE owner=? AND channel=?""",
            (cycle_error, now if complete else row['checked'], next_due,
             0 if complete else cursor + 1, fingerprint, owner, channel))
