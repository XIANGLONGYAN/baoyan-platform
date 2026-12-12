"""Owner-scoped scheduling state and small, deduplicated evidence history."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from . import wechat_delivery


INTERVAL_SECONDS = 24 * 60 * 60
BUSY_RETRY_SECONDS = 5 * 60
LEASE_SECONDS = 120
MAX_FOLLOWS = 5

# Topic discovery rows from preview builds remain stored until the discovery worker is available.
ACTIVE_SCOPE = "NOT (platform='wechat' AND target LIKE 'discovery:%')"


RECURRING = """EXISTS (SELECT 1 FROM wechat_delivery_permissions p
    WHERE p.follow_id=follows.id AND p.owner=follows.owner)"""


class UpdatesUnavailable(Exception):
    pass


PUBLISHER_BASELINE = "(platform='wechat' AND json_type(criteria,'$.publisher_id')='text')"


def next_custom_due(criteria, now):
    schedule = criteria['schedule']
    local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
    hours, minutes = map(int, schedule['time_of_day'].split(':'))
    anchor = int(local.replace(hour=hours, minute=minutes, second=0, microsecond=0).timestamp())
    if anchor > now:
        return anchor
    interval = check_interval(criteria)
    return anchor + ((now - anchor) // interval + 1) * interval


def same_original(parsed, path, identity):
    query = parse_qs(parsed.query, keep_blank_values=True)
    return (parsed.scheme == 'https' and parsed.netloc == 'mp.weixin.qq.com' and parsed.path == path
            and all(name not in query or query[name] == [value]
                    for name, value in zip(('__biz', 'mid', 'idx'), identity, strict=True)))


def verified_evidence_key(db, identifier, key, url, publisher):
    # Both the original-article endpoint and the verified worker can learn the tuple first.
    parsed = urlsplit(url)
    if not parsed.path.startswith('/s/'):
        return key
    old_key = json.dumps(parsed.path)
    if key == old_key and publisher:
        # Only this follow's unique, previously verified tuple can bridge a later incomplete page.
        bare = 'https://mp.weixin.qq.com' + parsed.path
        rows = db.execute("""SELECT source_key,url FROM follow_evidence WHERE follow_id=?
            AND substr(source_key,1,1)='[' AND json_valid(source_key)
            AND (url=? OR instr(url,?||'?')=1 OR instr(url,?||'#')=1)
            LIMIT 2""", (identifier,bare,bare,bare)).fetchall()
        if len(rows) != 1:
            return key
        saved = rows[0]
        identity = json.loads(saved['source_key'])
        if (len(identity) != 3 or identity[0] != publisher
                or not all(isinstance(part,str) and part.isascii() and part.isdigit() for part in identity[1:])
                or not same_original(urlsplit(saved['url']),parsed.path,identity)):
            return key
        if not same_original(parsed,parsed.path,identity):
            return key
        key = saved['source_key']
    if not key.startswith('['):
        return key
    old = db.execute('SELECT url FROM follow_evidence WHERE follow_id=? AND source_key=?',
                     (identifier, old_key)).fetchone()
    if not old:
        return key
    identity = json.loads(key)
    for original in (parsed, urlsplit(old['url'])):
        if not same_original(original, parsed.path, identity):
            return key
    db.execute('UPDATE OR IGNORE follow_evidence SET source_key=? WHERE follow_id=? AND source_key=?',
               (key, identifier, old_key))
    db.execute('DELETE FROM follow_evidence WHERE follow_id=? AND source_key=?', (identifier, old_key))
    db.execute('UPDATE wechat_baselines SET verified_key=? WHERE follow_id=? AND verified_key=?',
               (key, identifier, old_key))
    return key


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def database(self):
        if self.path.is_symlink():
            raise ValueError('Invalid follow database path')
        descriptor = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys = ON')
            db.execute("""CREATE TABLE IF NOT EXISTS follows (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, platform TEXT NOT NULL,
                target TEXT NOT NULL, label TEXT NOT NULL, criteria TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 0, due INTEGER,
                lease_token TEXT, lease_until INTEGER, last_checked INTEGER, error TEXT,
                UNIQUE(owner, platform, target))""")
            db.execute("""CREATE TABLE IF NOT EXISTS follow_evidence (
                follow_id TEXT NOT NULL REFERENCES follows(id) ON DELETE CASCADE,
                source_key TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
                excerpt TEXT NOT NULL, found INTEGER NOT NULL,
                PRIMARY KEY(follow_id, source_key))""")
            db.execute("""CREATE TABLE IF NOT EXISTS source_invitations(owner TEXT NOT NULL,id TEXT NOT NULL,
                body TEXT NOT NULL,PRIMARY KEY(owner,id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS zhihu_inbox_reads (
                owner TEXT NOT NULL, source_key TEXT NOT NULL, PRIMARY KEY(owner, source_key))""")
            db.execute("CREATE TABLE IF NOT EXISTS wechat_invitations(owner TEXT, id TEXT, account TEXT, label TEXT, PRIMARY KEY(owner,id))")
            # Earlier stores tracked evidence but never recorded an explicit delivery baseline.
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_baselines(
                follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE, verified_key TEXT NOT NULL)""")
            columns = {r['name'] for r in db.execute('PRAGMA table_info(wechat_baselines)')}
            # Only a marker backed by evidence from its own follow proves a completed baseline.
            invalid = f"""SELECT b.follow_id FROM wechat_baselines b JOIN follows ON follows.id=b.follow_id
                WHERE {ACTIVE_SCOPE} AND (NOT COALESCE({PUBLISHER_BASELINE},0) OR b.verified_key IS NULL
                OR b.verified_key='' OR NOT EXISTS (SELECT 1 FROM follow_evidence e
                    WHERE e.follow_id=b.follow_id AND e.source_key=b.verified_key))"""
            if 'verified_key' not in columns or db.execute(invalid + ' LIMIT 1').fetchone():
                db.execute('BEGIN IMMEDIATE')
                if 'verified_key' not in {r['name'] for r in db.execute('PRAGMA table_info(wechat_baselines)')}:
                    db.execute('ALTER TABLE wechat_baselines ADD COLUMN verified_key TEXT')
                db.execute(f"""UPDATE follows SET due=COALESCE(due,?),lease_token=NULL,lease_until=NULL
                    WHERE enabled AND id IN ({invalid})""", (int(time.time()),))
                db.execute(f'DELETE FROM wechat_baselines WHERE follow_id IN ({invalid})')
                db.commit()
            wechat_delivery.init(db)
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_publisher_lookup_receipts(
                owner TEXT NOT NULL, url TEXT NOT NULL, publisher TEXT NOT NULL, expires INTEGER NOT NULL,
                article TEXT NOT NULL, PRIMARY KEY(owner,url,publisher))""")
            yield db

    def save_lookup_receipts(self, owner, articles):
        now = int(time.time())
        with self.database() as db:
            db.execute('DELETE FROM wechat_publisher_lookup_receipts WHERE expires<=?', (now,))
            db.executemany('INSERT OR REPLACE INTO wechat_publisher_lookup_receipts VALUES(?,?,?,?,?)',
                           [(owner, a['url'], a['publisher_id'], now + 600, json.dumps(a, ensure_ascii=False)) for a in articles])

    def lookup_receipt(self, owner, url, publisher):
        if not publisher:
            return None
        with self.database() as db:
            row = db.execute("""SELECT article FROM wechat_publisher_lookup_receipts
                WHERE owner=? AND url=? AND publisher=? AND expires>?""", (owner,url,publisher,int(time.time()))).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, owner):
        with self.database() as db:
            follows = db.execute(f"""SELECT follows.id,platform,target,criteria,label,enabled,
                CASE WHEN b.follow_id IS NULL OR {RECURRING} THEN due END AS due,last_checked,error,
                COALESCE({PUBLISHER_BASELINE},0) AND NOT {RECURRING} AS baseline_only,
                b.follow_id IS NOT NULL AND NOT {RECURRING} AS baseline_ready,
                {RECURRING} AS recurring_enabled
                FROM follows LEFT JOIN wechat_baselines b ON b.follow_id=follows.id
                WHERE owner=? AND {ACTIVE_SCOPE} ORDER BY label,id""", (owner,)).fetchall()
            return [
                dict(row, publisher_topics=json.loads(row['criteria']).get('publisher_topics', []),
                     schedule=json.loads(row['criteria']).get('schedule'), updates_available=not row['baseline_ready'],
                     recurring_available=row['platform'] == 'wechat' and not row['target'].startswith('topic-discovery:')
                                        and wechat_delivery.can_enable(row),
                     evidence=[dict(item) for item in db.execute(
                         """SELECT title,url,excerpt,found FROM follow_evidence
                         WHERE follow_id=? ORDER BY found DESC,rowid DESC LIMIT 10""", (row['id'],)
                     )])
                for row in follows
            ]

    def add(self, owner, platform, target, label, criteria, *, enabled=False, seed=None, seed_publisher=None, recurring_on_create=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT id FROM follows WHERE owner=? AND platform=? AND target=?',
                                  (owner, platform, target)).fetchone()
            if existing:
                identifier = existing['id']
            else:
                if recurring_on_create and not (enabled and wechat_delivery.can_enable(
                        {'platform': platform, 'target': target, 'criteria': json.dumps(criteria)})):
                    raise UpdatesUnavailable
                count = db.execute(f'SELECT count(*) FROM follows WHERE owner=? AND {ACTIVE_SCOPE}', (owner,)).fetchone()[0]
                if count >= MAX_FOLLOWS:
                    return None
                identifier = uuid4().hex
                if platform == 'wechat' and ('publisher_id' in criteria or 'account' in criteria):
                    criteria = {**criteria, 'follow_started_at': int(time.time())}
                db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria,enabled,due) VALUES (?,?,?,?,?,?,?,?)',
                           (identifier, owner, platform, target, label, json.dumps(criteria, ensure_ascii=False), enabled, int(time.time()) if enabled else None))
                if recurring_on_create:
                    db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
            if seed is not None:
                if platform == 'wechat':
                    key = verified_evidence_key(db, identifier, seed[0], seed[2], seed_publisher)
                    seed = (key, *seed[1:])
                db.execute("""INSERT INTO follow_evidence(follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)
                    ON CONFLICT(follow_id,source_key) DO UPDATE SET url=excluded.url
                    WHERE follow_evidence.url NOT LIKE 'https://mp.weixin.qq.com/s/%'
                      AND excluded.url LIKE 'https://mp.weixin.qq.com/s/%'""",
                           (identifier, *seed, int(time.time())))
            return identifier

    def toggle(self, owner, identifier, enabled, *, recurring=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            found = db.execute(f"""SELECT enabled, platform, target, criteria, {RECURRING} AS recurring,
                    EXISTS(SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) AS ready
                    FROM follows WHERE owner=? AND id=? AND {ACTIVE_SCOPE}""", (owner, identifier)).fetchone()
            if not found:
                return False
            delivery_source = found['platform'] == 'wechat' and not found['target'].startswith('topic-discovery:')
            if recurring and (not enabled or not delivery_source or not wechat_delivery.can_enable(found)):
                raise UpdatesUnavailable
            use_recurring = enabled and (recurring or bool(found['recurring']))
            if use_recurring and not wechat_delivery.can_enable(found):
                raise UpdatesUnavailable
            if use_recurring != bool(found['recurring']):
                if use_recurring:
                    db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
                else:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE follow_id=? AND owner=?', (identifier, owner))
            criteria = json.loads(found['criteria'])
            now = int(time.time())
            start = next_custom_due(criteria, now) if use_recurring and 'schedule' in criteria else now
            if bool(found['enabled']) != enabled or use_recurring != bool(found['recurring']):
                db.execute("""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                    error=CASE WHEN ? THEN NULL ELSE error END WHERE owner=? AND id=?""",
                           (enabled, start if enabled and (use_recurring or not found['ready']) else None,
                            enabled, owner, identifier))
            return True

    def set_schedule(self, owner, identifier, schedule):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(f"SELECT *,{RECURRING} AS recurring FROM follows WHERE owner=? AND id=? AND platform='wechat'",(owner,identifier)).fetchone()
            if not row:
                return False
            if not wechat_delivery.can_enable(row):
                raise UpdatesUnavailable
            criteria=json.loads(row['criteria'])
            if criteria.get('schedule') == schedule:
                return True
            criteria['schedule']=schedule
            due=next_custom_due(criteria,int(time.time())) if row['enabled'] and row['recurring'] else row['due']
            db.execute('UPDATE follows SET criteria=?,due=?,lease_until=NULL,lease_token=NULL WHERE owner=? AND id=?',
                       (json.dumps(criteria,ensure_ascii=False),due,owner,identifier))
            return True

    def remove(self, owner, identifier):
        with self.database() as db:
            removed = db.execute(f'DELETE FROM follows WHERE owner=? AND id=? AND {ACTIVE_SCOPE}', (owner, identifier)).rowcount
            if removed:
                db.execute("""DELETE FROM zhihu_inbox_reads WHERE owner=? AND NOT EXISTS (
                    SELECT 1 FROM follow_evidence e JOIN follows f ON f.id=e.follow_id
                    WHERE f.owner=zhihu_inbox_reads.owner AND f.platform='zhihu'
                    AND e.source_key=zhihu_inbox_reads.source_key)""", (owner,))
            return bool(removed)

    def zhihu_inbox(self, owner, *, unread_only=False):
        with self.database() as db:
            return [dict(row) for row in db.execute("""WITH owned AS (
                SELECT e.source_key AS id,e.title,e.url,e.excerpt,e.found,
                       row_number() OVER (PARTITION BY e.source_key ORDER BY e.found,e.follow_id) AS first_match
                FROM follow_evidence e JOIN follows f ON f.id=e.follow_id
                WHERE f.owner=? AND f.platform='zhihu'
                )
                SELECT owned.id,title,url,excerpt,found,r.source_key IS NOT NULL AS read
                FROM owned LEFT JOIN zhihu_inbox_reads r ON r.owner=? AND r.source_key=owned.id
                WHERE first_match=1 AND (NOT ? OR r.source_key IS NULL)
                ORDER BY found DESC,owned.id LIMIT 20""", (owner, owner, unread_only))]

    def read_zhihu(self, owner, source_key):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            owns = db.execute("""SELECT 1 FROM follow_evidence e JOIN follows f ON f.id=e.follow_id
                WHERE f.owner=? AND f.platform='zhihu' AND e.source_key=? LIMIT 1""",
                              (owner, source_key)).fetchone()
            if owns:
                db.execute("INSERT OR IGNORE INTO zhihu_inbox_reads VALUES (?,?)", (owner, source_key))
            return owns is not None

    def claim(self, *, now):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(f"""SELECT *, {RECURRING} AS recurring FROM follows WHERE enabled=1 AND due<=? AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})
                AND (lease_until IS NULL OR lease_until<=?) ORDER BY due,id LIMIT 1""", (now, now)).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            db.execute('UPDATE follows SET lease_token=?,lease_until=? WHERE id=?',
                       (token, now + LEASE_SECONDS, row['id']))
            return dict(row, lease_token=token, criteria=json.loads(row['criteria']))

    def publisher_short_links(self, owner, follow_id):
        # A short link has no tuple in its URL. A tuple stored beside it came from the original page.
        with self.database() as db:
            rows = db.execute("""SELECT e.source_key,e.url FROM follow_evidence e
                JOIN follows f ON f.id=e.follow_id
                WHERE f.owner=? AND f.id=? AND f.platform='wechat' AND f.enabled=1
                  AND e.url LIKE 'https://mp.weixin.qq.com/s/%'
                ORDER BY e.found DESC,e.source_key LIMIT 48""", (owner, follow_id))
            return {row['source_key']: row['url'] for row in rows}

    def finish(self, follow, evidence, error, *, now, pause=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            is_wechat = follow['platform'] == 'wechat'
            one_check = is_wechat and bool(follow.get('criteria', {}).get('publisher_id')) and not follow.get('recurring', False)
            if one_check and not error and not evidence:
                error = 'FOLLOW_NO_VERIFIED_ARTICLES'
            completed = one_check and bool(evidence) and not error
            next_due = now + INTERVAL_SECONDS
            if follow.get('recurring') and 'schedule' in follow['criteria']:
                seconds = follow['criteria']['schedule']['interval_minutes'] * 60
                due = follow['due']
                next_due = due + (max(0, now - due) // seconds + 1) * seconds
            changed = db.execute(f"""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                last_checked=?,error=? WHERE id=? AND enabled=1 AND lease_token=? AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})""",
                                 (not pause, None if pause or completed else next_due, now,
                                  error, follow['id'], follow['lease_token'])).rowcount
            if not changed:
                return
            if is_wechat:
                if follow.get('recurring') or follow['target'].startswith('topic-discovery:'):
                    wechat_delivery.record(db, follow, evidence, error, now)
                if pause:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE owner=? AND follow_id=?',
                               (follow['owner'], follow['id']))
                publishers = follow.get('original_publishers', {})
                evidence = [(verified_evidence_key(db, follow['id'], key, url,
                             publishers.get(url, follow['criteria'].get('publisher_id'))), title, url, excerpt)
                            for key,title,url,excerpt in evidence]
                if completed:
                    db.execute('INSERT INTO wechat_baselines(follow_id,verified_key) VALUES (?,?)',
                               (follow['id'], evidence[0][0]))
            db.executemany("""INSERT OR IGNORE INTO follow_evidence
                (follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)""",
                [(follow['id'], key, title, url, excerpt, now) for key, title, url, excerpt in evidence])

            if is_wechat and any(key.startswith('"') for key, *_ in evidence) and wechat_delivery.personal_articles_exist(db):
                from .wechat_preferences import sync_legacy_reads
                sync_legacy_reads(db, follow['owner'])

    def defer_busy(self, follow, *, now):
        with self.database() as db:
            db.execute(f"""UPDATE follows SET due=?,lease_token=NULL,lease_until=NULL,error='FOLLOW_SOURCE_BUSY'
                WHERE id=? AND enabled=1 AND lease_token=? AND {ACTIVE_SCOPE}""",
                       (now + BUSY_RETRY_SECONDS, follow['id'], follow['lease_token']))
