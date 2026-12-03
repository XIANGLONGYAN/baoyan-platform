"""Owner-scoped scheduling state and small, deduplicated evidence history."""

from contextlib import closing, contextmanager, nullcontext
import json
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from . import wechat_delivery


INTERVAL_SECONDS = 24 * 60 * 60
def check_interval(criteria):
    return INTERVAL_SECONDS


WERSS_RATE_LIMIT_RETRY_SECONDS = 60 * 60
BUSY_RETRY_SECONDS = 5 * 60
LEASE_SECONDS = 120
DAILY_LEASE_SECONDS = 15 * 60
MAX_FOLLOWS = 5

# Topic discovery rows from preview builds remain stored until the discovery worker is available.
ACTIVE_SCOPE = "NOT (platform='wechat' AND target LIKE 'discovery:%')"


RECURRING = """EXISTS (SELECT 1 FROM wechat_delivery_permissions p
    WHERE p.follow_id=follows.id AND p.owner=follows.owner)"""


class UpdatesUnavailable(Exception):
    pass


PUBLISHER_BASELINE = "(platform='wechat' AND json_type(criteria,'$.publisher_id')='text')"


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
    wechat_delivery.normalize_provider_key(db, identifier, key, url, publisher)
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


DAILY_SOURCE = "COALESCE(json_extract(criteria,'$.werss_biz'),json_extract(criteria,'$.publisher_id'),json_extract(criteria,'$.account'))"


def next_batch_due(db, source, now):
    """Project the actual Shanghai batch gate without altering historical row state."""
    from datetime import datetime, timezone, timedelta
    local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
    noon = local.replace(hour=12,minute=0,second=0,microsecond=0)
    complete = False
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wechat_daily_batches'").fetchone():
        complete = bool(db.execute('SELECT 1 FROM wechat_daily_batches WHERE day=? AND source=? AND complete=1',
                                   (local.date().isoformat(),source)).fetchone())
    if complete:
        due = int((noon+timedelta(days=1)).timestamp())
    else:
        due = max(now,int(noon.timestamp()))
    shared = db.execute("SELECT MAX(until_time) FROM follow_source_cooldowns WHERE source='werss' AND until_time>?", (now,)).fetchone()[0]
    legacy = db.execute("""SELECT MAX(MIN(due,COALESCE(last_checked+3600,due))) FROM follows
        WHERE platform='wechat' AND json_type(criteria,'$.werss_biz')='text'
        AND error='WERSS_RATE_LIMITED' AND MIN(due,COALESCE(last_checked+3600,due))>?""", (now,)).fetchone()[0]
    return max(due,shared or 0,legacy or 0)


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
            # One configured WeRSS upstream per deployment shares one scheduler database.
            db.execute("CREATE TABLE IF NOT EXISTS follow_source_cooldowns(source TEXT PRIMARY KEY, until_time INTEGER NOT NULL)")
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
            db.execute('CREATE TABLE IF NOT EXISTS follow_schema_migrations(name TEXT PRIMARY KEY)')
            if not db.execute("SELECT 1 FROM follow_schema_migrations WHERE name='werss-permissions-v1'").fetchone():
                db.execute('BEGIN IMMEDIATE')
                # Recheck after acquiring the writer lock: another connection may have migrated.
                if not db.execute("SELECT 1 FROM follow_schema_migrations WHERE name='werss-permissions-v1'").fetchone():
                    # Legacy provider confirms opted into updates. Main's one-check sources did not.
                    for row in db.execute("SELECT * FROM follows WHERE enabled=1 AND json_type(criteria,'$.werss_biz')='text'"):
                        if 'publisher_id' not in json.loads(row['criteria']) and wechat_delivery.can_enable(row):
                            db.execute('INSERT OR IGNORE INTO wechat_delivery_permissions VALUES(?,?)', (row['id'], row['owner']))
                    db.execute("INSERT INTO follow_schema_migrations VALUES('werss-permissions-v1')")
                db.commit()
            yield db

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
                dict(row, due=(max(row['due'] or 0,next_batch_due(db, (json.loads(row['criteria']).get('werss_biz') or json.loads(row['criteria']).get('publisher_id') or json.loads(row['criteria']).get('account')), int(time.time())))
                               if row['enabled'] and row['platform']=='wechat' and row['recurring_enabled'] and json.loads(row['criteria']).get('collector')!='desktop' else row['due']),
                     check_interval_seconds=check_interval(json.loads(row['criteria'])), updates_available=not row['baseline_ready'],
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
                count = db.execute(f'SELECT count(*) FROM follows WHERE owner=? AND {ACTIVE_SCOPE}', (owner,)).fetchone()[0]
                if count >= MAX_FOLLOWS:
                    return None
                recurring = bool(recurring_on_create and enabled)
                if recurring and not wechat_delivery.can_enable({
                    'platform':platform,'target':target,'criteria':json.dumps(criteria),
                }):
                    raise UpdatesUnavailable
                identifier = uuid4().hex
                source = criteria.get('werss_biz') or criteria.get('publisher_id') or criteria.get('account')
                due = next_batch_due(db,source,int(time.time())) if recurring else (int(time.time()) if enabled else None)
                db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria,enabled,due) VALUES (?,?,?,?,?,?,?,?)',
                           (identifier, owner, platform, target, label, json.dumps(criteria, ensure_ascii=False), enabled, due))
                if recurring:
                    db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier,owner))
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

    def add_provider(self, owner, biz, label, provider_id):
        """Upgrade a verified publisher in place without changing its opt-in state."""
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            return self._add_provider(db, owner, biz, label, provider_id)

    def _add_provider(self, db, owner, biz, label, provider_id):
        criteria = {'werss_biz': biz, 'werss_id': provider_id}
        target = 'biz:' + biz
        existing = db.execute("SELECT id,enabled,criteria FROM follows WHERE owner=? AND platform='wechat' AND target=?",
                              (owner, target)).fetchone()
        if existing:
            if 'werss_biz' not in json.loads(existing['criteria']):
                criteria = {**json.loads(existing['criteria']), **criteria}
                db.execute('UPDATE follows SET criteria=?,lease_token=NULL,lease_until=NULL WHERE id=?',
                           (json.dumps(criteria), existing['id']))
            return existing['id']
        count = db.execute(f'SELECT count(*) FROM follows WHERE owner=? AND {ACTIVE_SCOPE}', (owner,)).fetchone()[0]
        if count >= MAX_FOLLOWS:
            return None
        identifier = uuid4().hex
        db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria,enabled,due) VALUES (?,?,?,?,?,?,1,?)',
                   (identifier, owner, 'wechat', target, label, json.dumps(criteria), next_batch_due(db,biz,int(time.time()))))
        db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
        return identifier

    def confirm_provider(self, owner, candidate, subscribe):
        """Reserve a shared registration briefly; perform HTTP outside the DB lock."""
        from baoyan.modules.message_sources.werss import identity
        from baoyan.web_sources import WebError
        biz = candidate['biz']
        provider_id = identity(biz)

        def limited(db):
            return (db.execute("SELECT 1 FROM follow_source_cooldowns WHERE source='werss' AND until_time>?",
                               (int(time.time()),)).fetchone() or
                    db.execute("""SELECT 1 FROM follows WHERE platform='wechat'
                        AND json_type(criteria,'$.werss_biz')='text' AND error='WERSS_RATE_LIMITED' AND MIN(due,COALESCE(last_checked+3600,due))>?""",
                               (int(time.time()),)).fetchone())

        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            # Repeated confirmation never re-enables an explicitly paused follow.
            existing = db.execute("SELECT id,criteria FROM follows WHERE owner=? AND platform='wechat' AND target=?",
                                  (owner, 'biz:' + biz)).fetchone()
            if existing and json.loads(existing['criteria']).get('werss_id') == provider_id:
                return self._add_provider(db, owner, biz, candidate['label'], provider_id)
            if limited(db):
                raise WebError('WERSS_RATE_LIMITED')
            count = db.execute(f'SELECT count(*) FROM follows WHERE owner=? AND {ACTIVE_SCOPE}', (owner,)).fetchone()[0]
            if not existing and count >= MAX_FOLLOWS:
                return None
            db.execute("CREATE TABLE IF NOT EXISTS wechat_provider_sources(id TEXT PRIMARY KEY,biz TEXT NOT NULL)")
            registered = db.execute('SELECT 1 FROM wechat_provider_sources WHERE id=? AND biz=?',
                                    (provider_id,biz)).fetchone()
            registered = registered or db.execute("""SELECT 1 FROM follows WHERE platform='wechat'
                AND COALESCE(json_extract(criteria,'$.collector'),'')!='desktop'
                AND json_extract(criteria,'$.werss_id')=? AND json_extract(criteria,'$.werss_biz')=?""",
                                                  (provider_id,biz)).fetchone()
            if registered:
                db.execute('INSERT OR IGNORE INTO wechat_provider_sources VALUES(?,?)', (provider_id,biz))
                return self._add_provider(db, owner, biz, candidate['label'], provider_id)
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_provider_registrations(
                id TEXT PRIMARY KEY, token TEXT NOT NULL, until_time INTEGER NOT NULL)""")
            if db.execute('SELECT 1 FROM wechat_provider_registrations WHERE id=? AND until_time>?',
                          (provider_id,int(time.time()))).fetchone():
                raise WebError('FOLLOW_SOURCE_BUSY')
            token = uuid4().hex
            db.execute('INSERT OR REPLACE INTO wechat_provider_registrations VALUES(?,?,?)',
                       (provider_id,token,int(time.time())+LEASE_SECONDS))
        try:
            if subscribe(candidate) != provider_id:
                raise WebError('WERSS_UNAVAILABLE')
        except Exception as failure:
            with self.database() as db:
                db.execute('DELETE FROM wechat_provider_registrations WHERE id=? AND token=?', (provider_id,token))
                if isinstance(failure, WebError) and failure.code == 'WERSS_RATE_LIMITED':
                    db.execute("""INSERT INTO follow_source_cooldowns VALUES('werss',?)
                        ON CONFLICT(source) DO UPDATE SET until_time=MAX(until_time,excluded.until_time)""",
                               (int(time.time())+WERSS_RATE_LIMIT_RETRY_SECONDS,))
            raise
        blocked = False
        cancelled = False
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('DELETE FROM wechat_provider_registrations WHERE id=? AND token=?',
                              (provider_id,token)).rowcount:
                raise WebError('FOLLOW_SOURCE_BUSY')
            # Registration is reusable even if capacity or cooldown changed during HTTP.
            db.execute('INSERT OR IGNORE INTO wechat_provider_sources VALUES(?,?)', (provider_id,biz))
            blocked = bool(limited(db))
            cancelled = bool(existing and not db.execute('SELECT 1 FROM follows WHERE owner=? AND id=?',
                                                          (owner,existing['id'])).fetchone())
            result = None if blocked or cancelled else self._add_provider(db, owner, biz, candidate['label'], provider_id)
        if cancelled:
            raise WebError('FOLLOW_NOT_FOUND')
        if blocked:
            raise WebError('WERSS_RATE_LIMITED')
        return result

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
            use_recurring = enabled and (recurring or bool(found['recurring']) or ('werss_biz' in json.loads(found['criteria']) and 'publisher_id' not in json.loads(found['criteria'])))
            if use_recurring and not wechat_delivery.can_enable(found):
                raise UpdatesUnavailable
            if use_recurring != bool(found['recurring']):
                if use_recurring:
                    db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
                else:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE follow_id=? AND owner=?', (identifier, owner))
            if bool(found['enabled']) != enabled or use_recurring != bool(found['recurring']):
                db.execute("""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                    error=CASE WHEN ? THEN NULL ELSE error END WHERE owner=? AND id=?""",
                           (enabled, (next_batch_due(db, (json.loads(found['criteria']).get('werss_biz') or json.loads(found['criteria']).get('publisher_id') or json.loads(found['criteria']).get('account')), int(time.time()))
                                      if use_recurring else int(time.time())) if enabled and (use_recurring or not found['ready']) else None,
                            enabled, owner, identifier))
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
            # Preserve an outstanding limit recorded before shared cooldowns existed.
            db.execute("""INSERT INTO follow_source_cooldowns(source,until_time)
                SELECT 'werss',MAX(MIN(due,COALESCE(last_checked+3600,due))) FROM follows
                WHERE platform='wechat' AND json_type(criteria,'$.werss_biz')='text'
                AND error='WERSS_RATE_LIMITED' AND MIN(due,COALESCE(last_checked+3600,due))>?
                HAVING MAX(MIN(due,COALESCE(last_checked+3600,due))) IS NOT NULL
                ON CONFLICT(source) DO UPDATE SET until_time=MAX(until_time,excluded.until_time)""", (now,))
            # Existing subscriptions may still carry the old daily due time.
            db.execute('''UPDATE follows SET due=MIN(due,COALESCE(last_checked,?)+?)
                WHERE enabled=1 AND platform='wechat' AND due IS NOT NULL
                AND json_type(criteria,'$.werss_biz')='text'
                AND COALESCE(error,'')!='WERSS_RATE_LIMITED' ''',
                       (now, check_interval({'werss_biz': True})))
            row = db.execute(f"""SELECT *, {RECURRING} AS recurring FROM follows WHERE enabled=1 AND due<=? AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})
                AND NOT (platform='wechat' AND json_type(criteria,'$.werss_biz') IS 'text'
                    AND EXISTS (SELECT 1 FROM follow_source_cooldowns WHERE source='werss' AND until_time>?))
                AND NOT (platform='wechat' AND (json_type(criteria,'$.werss_biz') IS 'text' OR {RECURRING}))
                AND COALESCE(json_extract(criteria,'$.collector'),'')!='desktop'
                AND (lease_until IS NULL OR lease_until<=?) ORDER BY due,id LIMIT 1""", (now, now, now)).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            db.execute('UPDATE follows SET lease_token=?,lease_until=? WHERE id=?',
                       (token, now + LEASE_SECONDS, row['id']))
            return dict(row, lease_token=token, criteria=json.loads(row['criteria']))

    def werss_cooldown_until(self, now):
        with self.database() as db:
            shared = db.execute("SELECT MAX(until_time) FROM follow_source_cooldowns WHERE source='werss' AND until_time>?", (now,)).fetchone()[0]
            legacy = db.execute("""SELECT MAX(MIN(due,COALESCE(last_checked+3600,due))) FROM follows WHERE platform='wechat'
                AND json_type(criteria,'$.werss_biz')='text' AND error='WERSS_RATE_LIMITED' AND MIN(due,COALESCE(last_checked+3600,due))>?""", (now,)).fetchone()[0]
            return max(shared or 0, legacy or 0)

    def claim_daily_wechat(self, *, now):
        from datetime import datetime, timezone, timedelta
        local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
        if local.hour < 12:
            return None
        # A desktop follow is fulfilled by its owner's companion. Keep it due
        # until receive() commits a matching receipt, including after a restart.
        with self.database() as db:
            db.execute(f"""UPDATE follows SET error='FOLLOW_DESKTOP_SYNC_REQUIRED'
                WHERE enabled=1 AND platform='wechat' AND due<=?
                AND json_extract(criteria,'$.collector')='desktop' AND {RECURRING}
                AND (error IS NULL OR error='FOLLOW_TEMPORARILY_UNAVAILABLE')""", (now,))
        if self.werss_cooldown_until(now):
            return None
        day = local.date().isoformat()
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_daily_batches(
                day TEXT NOT NULL, source TEXT NOT NULL, token TEXT NOT NULL,
                lease_until INTEGER NOT NULL, complete INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(day,source))""")
            # One external request at a time, even when several workers are alive.
            if db.execute('SELECT 1 FROM wechat_daily_batches WHERE complete=0 AND lease_until>?', (now,)).fetchone():
                return None
            row = db.execute(f"""SELECT *, {RECURRING} AS recurring FROM follows
                WHERE enabled=1 AND platform='wechat' AND {DAILY_SOURCE} IS NOT NULL
                AND COALESCE(json_extract(criteria,'$.collector'),'')!='desktop'
                AND (json_type(criteria,'$.werss_biz') IS 'text' OR {RECURRING})
                AND (NOT EXISTS(SELECT 1 FROM wechat_baselines WHERE follow_id=follows.id) OR {RECURRING})
                AND NOT EXISTS(SELECT 1 FROM wechat_daily_batches b WHERE b.day=?
                    AND b.source={DAILY_SOURCE} AND b.complete=1)
                ORDER BY id LIMIT 1""", (day,)).fetchone()
            if not row:
                return None
            criteria = json.loads(row['criteria'])
            source = criteria.get('werss_biz') or criteria.get('publisher_id') or criteria.get('account')
            token = uuid4().hex
            db.execute('INSERT OR REPLACE INTO wechat_daily_batches VALUES(?,?,?,?,0)', (day,source,token,now+DAILY_LEASE_SECONDS))
            rows = db.execute(f"""SELECT *, {RECURRING} AS recurring FROM follows WHERE enabled=1
                AND platform='wechat' AND {DAILY_SOURCE}=?
                AND COALESCE(json_extract(criteria,'$.collector'),'')!='desktop'
                AND (json_type(criteria,'$.werss_biz') IS 'text' OR {RECURRING})
                AND (NOT EXISTS(SELECT 1 FROM wechat_baselines WHERE follow_id=follows.id) OR {RECURRING})""", (source,)).fetchall()
            follows = []
            for item in rows:
                db.execute('UPDATE follows SET lease_token=?,lease_until=? WHERE id=?', (token,now+DAILY_LEASE_SECONDS,item['id']))
                follows.append(dict(item,lease_token=token,criteria=json.loads(item['criteria'])))
            return dict(day=day,source=source,token=token,follows=follows)

    def defer_daily_wechat(self, batch):
        with self.database() as db:
            db.execute('DELETE FROM wechat_daily_batches WHERE day=? AND source=? AND token=? AND complete=0',
                       (batch['day'],batch['source'],batch['token']))
            db.execute('UPDATE follows SET lease_token=NULL,lease_until=NULL WHERE lease_token=?', (batch['token'],))

    def finish_daily_wechat(self, batch, results, *, now):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("""UPDATE wechat_daily_batches SET complete=1 WHERE day=? AND source=?
                AND token=? AND complete=0""", (batch['day'],batch['source'],batch['token'])).rowcount:
                return
            for follow,evidence,error,pause in results:
                self.finish(follow,evidence,error,now=now,pause=pause,_db=db)
                from datetime import datetime, timezone, timedelta
                local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
                next_noon = local.replace(hour=12,minute=0,second=0,microsecond=0)
                if next_noon <= local:
                    next_noon += timedelta(days=1)
                next_due = int(next_noon.timestamp())
                db.execute('UPDATE follows SET due=? WHERE id=? AND enabled=1 AND last_checked=?',
                           (next_due,follow['id'],now))

    def publisher_short_links(self, owner, follow_id):
        # A short link has no tuple in its URL. A tuple stored beside it came from the original page.
        with self.database() as db:
            rows = db.execute("""SELECT e.source_key,e.url FROM follow_evidence e
                JOIN follows f ON f.id=e.follow_id
                WHERE f.owner=? AND f.id=? AND f.platform='wechat' AND f.enabled=1
                  AND e.url LIKE 'https://mp.weixin.qq.com/s/%'
                ORDER BY e.found DESC,e.source_key LIMIT 48""", (owner, follow_id))
            return {row['source_key']: row['url'] for row in rows}

    def finish(self, follow, evidence, error, *, now, pause=False, _db=None):
        with (nullcontext(_db) if _db is not None else self.database()) as db:
            if _db is None:
                db.execute('BEGIN IMMEDIATE')
            is_wechat = follow['platform'] == 'wechat'
            one_check = is_wechat and bool(follow.get('criteria', {}).get('publisher_id')) and not follow.get('recurring', False)
            if one_check and not error and not evidence:
                error = 'FOLLOW_NO_VERIFIED_ARTICLES'
            completed = one_check and bool(evidence) and not error
            interval = check_interval(follow.get('criteria', {}))
            if error == 'WERSS_RATE_LIMITED' and 'werss_biz' in follow.get('criteria', {}):
                interval = WERSS_RATE_LIMIT_RETRY_SECONDS
            changed = db.execute(f"""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                last_checked=?,error=? WHERE id=? AND enabled=1 AND lease_token=? AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})""",
                                 (not pause, None if pause or completed else now + interval, now,
                                  error, follow['id'], follow['lease_token'])).rowcount
            if not changed:
                return
            if error == 'WERSS_RATE_LIMITED' and 'werss_biz' in follow.get('criteria', {}):
                db.execute("""INSERT INTO follow_source_cooldowns(source,until_time) VALUES('werss',?)
                    ON CONFLICT(source) DO UPDATE SET until_time=MAX(until_time,excluded.until_time)""", (now + interval,))
            if is_wechat:
                if 'werss_biz' in follow['criteria']:
                    evidence = [(verified_evidence_key(db, follow['id'], key, url, follow['criteria']['werss_biz']), title, url, excerpt)
                                for key, title, url, excerpt in evidence]
                if follow.get('recurring') or follow['target'].startswith('topic-discovery:'):
                    wechat_delivery.record(db, follow, evidence, error, now)
                if pause:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE owner=? AND follow_id=?',
                               (follow['owner'], follow['id']))
                publishers = follow.get('original_publishers', {})
                evidence = evidence if 'werss_biz' in follow['criteria'] else [(verified_evidence_key(db, follow['id'], key, url,
                             publishers.get(url, follow['criteria'].get('publisher_id') or follow['criteria'].get('werss_biz'))), title, url, excerpt)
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
