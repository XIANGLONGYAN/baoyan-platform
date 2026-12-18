"""Owner-scoped scheduling state and small, deduplicated evidence history."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit
from uuid import uuid4

from baoyan.modules.message_sources.wechat import query_params
from baoyan.web_sources import WebError

from . import wechat_delivery


INTERVAL_SECONDS = 24 * 60 * 60
DEFAULT_PUBLISHER_SCHEDULE = {'time_of_day': '12:00', 'interval_minutes': 1440}
BUSY_RETRY_SECONDS = 5 * 60
LEASE_SECONDS = 120
MAX_WECHAT_CHECKS = 2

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
    interval = schedule['interval_minutes'] * 60
    return anchor + ((now - anchor) // interval + 1) * interval


def same_original(parsed, path, identity):
    query = query_params(parsed.query, keep_blank_values=True)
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
            db.execute("""CREATE TABLE IF NOT EXISTS zhihu_follow_starts (
                follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE, started INTEGER NOT NULL)""")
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
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_verification(
                follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE,
                token TEXT NOT NULL, url TEXT, recurring INTEGER NOT NULL, scheduled_due INTEGER, resumed INTEGER NOT NULL DEFAULT 0)""")
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_verification_pending(
                follow_id TEXT PRIMARY KEY REFERENCES wechat_verification(follow_id) ON DELETE CASCADE,
                token TEXT NOT NULL, url TEXT NOT NULL, urls TEXT NOT NULL)""")
            # Independent of the subscription: editing or deleting a follow can
            # invalidate its result but cannot cancel an in-flight provider call.
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_request_slots(
                owner TEXT PRIMARY KEY, token TEXT NOT NULL, expires INTEGER NOT NULL)""")
            wechat_delivery.init(db)
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_publisher_lookup_receipts(
                owner TEXT NOT NULL, url TEXT NOT NULL, publisher TEXT NOT NULL, expires INTEGER NOT NULL,
                article TEXT NOT NULL, PRIMARY KEY(owner,url,publisher))""")
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_lookup_challenges(
                owner TEXT NOT NULL, url TEXT NOT NULL, name TEXT NOT NULL, expires INTEGER NOT NULL,
                publisher_id TEXT NOT NULL DEFAULT '', PRIMARY KEY(owner,url))""")
            if 'publisher_id' not in {r['name'] for r in db.execute('PRAGMA table_info(wechat_lookup_challenges)')}:
                db.execute("ALTER TABLE wechat_lookup_challenges ADD COLUMN publisher_id TEXT NOT NULL DEFAULT ''")
            yield db

    def save_lookup_challenge(self, owner, url, name, expires, publisher_id=''):
        with self.database() as db:
            db.execute('DELETE FROM wechat_lookup_challenges WHERE expires<=?', (int(time.time()),))
            db.execute('INSERT OR REPLACE INTO wechat_lookup_challenges(owner,url,name,expires,publisher_id) VALUES(?,?,?,?,?)',
                       (owner, url, name, expires, publisher_id))

    def lookup_challenge(self, owner, url):
        with self.database() as db:
            row = db.execute('SELECT name, publisher_id FROM wechat_lookup_challenges WHERE owner=? AND url=? AND expires>?',
                             (owner, url, int(time.time()))).fetchone()
        return {'name': row['name'], 'publisher_id': row['publisher_id']} if row else None

    def pending_original(self, owner, url):
        with self.database() as db:
            rows = db.execute("""SELECT f.id, v.token, json_extract(f.criteria,'$.publisher_id') AS publisher
                FROM follows f JOIN wechat_verification v ON v.follow_id=f.id
                WHERE f.owner=? AND f.platform='wechat' AND f.enabled=0
                  AND f.error IN ('VERIFICATION_REQUIRED','FOLLOW_TEMPORARILY_UNAVAILABLE')
                  AND v.resumed=0 AND v.recurring=1 AND v.url=?""", (owner, url))
            return {row['publisher']: [row['id'], row['token']] for row in rows if row['publisher']}

    def save_lookup_receipts(self, owner, articles):
        now = int(time.time())
        with self.database() as db:
            db.execute('DELETE FROM wechat_publisher_lookup_receipts WHERE expires<=?', (now,))
            for article in articles:
                # A public short link or publisher alias can be rebound. A
                # conflicting verified read supersedes the old authority for
                # this owner only. A display name is not an identifier.
                alias = article.get('publisher_alias') or ''
                path = urlsplit(article['url']).path
                db.execute("""DELETE FROM wechat_publisher_lookup_receipts
                    WHERE owner=? AND publisher<>? AND (
                        url=? OR (?<>'' AND json_extract(article,'$.publisher_alias')=?)
                        OR (? LIKE '/s/%' AND substr(url,1,instr(url||'?', '?')-1)=?))""",
                    (owner, article['publisher_id'], article['url'], alias, alias,
                     path, 'https://mp.weixin.qq.com' + path))
                challenge = article.get('verification')
                # Another in-flight lookup might finish after a worker consumed
                # this receipt. Never re-arm a resumed or superseded challenge.
                if challenge and not db.execute("""SELECT 1 FROM wechat_verification
                        WHERE follow_id=? AND token=? AND resumed=0""", challenge).fetchone():
                    article = dict(article)
                    article.pop('verification')
                if 'verification' not in article:
                    # A concurrent name search must not replace the server read
                    # bound to a pending or queued retry, or extend its lifetime.
                    active = db.execute("""SELECT r.article FROM wechat_publisher_lookup_receipts r
                        JOIN wechat_verification v ON v.follow_id=json_extract(r.article,'$.verification[0]')
                            AND v.token=json_extract(r.article,'$.verification[1]') AND v.url=r.url
                        JOIN follows f ON f.id=v.follow_id AND f.owner=r.owner
                        WHERE r.owner=? AND r.url=? AND r.publisher=? AND v.recurring=1""",
                        (owner, article['url'], article['publisher_id'])).fetchone()
                    if active and article.get('article_key') and (
                            json.loads(active['article']).get('article_key') == list(article['article_key'])):
                        continue
                db.execute('INSERT OR REPLACE INTO wechat_publisher_lookup_receipts VALUES(?,?,?,?,?)',
                           (owner, article['url'], article['publisher_id'], now + 600,
                            json.dumps(article, ensure_ascii=False)))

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
                CASE WHEN error IN ('FOLLOW_SOURCE_BUSY','FOLLOW_ACCOUNT_STATUS_UNAVAILABLE','FOLLOW_TEMPORARILY_UNAVAILABLE')
                     AND lease_token IS NULL AND lease_until IS NOT NULL
                     THEN lease_until WHEN b.follow_id IS NULL OR {RECURRING} THEN due END AS due,last_checked,error,
                COALESCE({PUBLISHER_BASELINE},0) AND NOT {RECURRING} AS baseline_only,
                b.follow_id IS NOT NULL AND NOT {RECURRING} AS baseline_ready,
                {RECURRING} AS recurring_enabled
                FROM follows LEFT JOIN wechat_baselines b ON b.follow_id=follows.id
                WHERE owner=? AND {ACTIVE_SCOPE} ORDER BY label,id""", (owner,)).fetchall()
            results = []
            for row in follows:
                criteria = json.loads(row['criteria'])
                verification = self._verification(db, row)
                results.append(dict(
                    row, verification=verification, publisher_topics=criteria.get('publisher_topics', []),
                    schedule=criteria.get('schedule', DEFAULT_PUBLISHER_SCHEDULE.copy() if row['recurring_enabled'] else None),
                    updates_available=not row['baseline_ready'],
                    recurring_available=row['platform'] == 'wechat' and not row['target'].startswith('topic-discovery:')
                                        and wechat_delivery.can_enable(row),
                    public_column_available=bool(
                        verification and not verification['rechecking'] and not criteria.get('public_column_only')
                        and self._has_reviewed_column(criteria) and db.execute(
                            'SELECT 1 FROM wechat_verification WHERE follow_id=? AND recurring=1', (row['id'],)
                        ).fetchone()
                    ),
                    public_column_only=criteria.get('public_column_only') is True,
                    evidence=[dict(item) for item in db.execute(
                        """SELECT title,url,excerpt,found FROM follow_evidence
                        WHERE follow_id=? ORDER BY found DESC,rowid DESC LIMIT 10""", (row['id'],)
                    )],
                ))
            return results

    @staticmethod
    def _has_reviewed_column(criteria):
        from baoyan.modules.message_sources.wechat_search import publisher_public_pages, reviewed_public_column

        try:
            if criteria.get('unlisted_publisher') is True:
                publisher = criteria.get('publisher_id') or ''
                return (wechat_delivery.publisher_bucket('biz:' + publisher, criteria) == 'unverified'
                        and reviewed_public_column(publisher_public_pages().get(publisher)))
            return bool(wechat_delivery.university_column(criteria))
        except WebError:
            return False

    def add(self, owner, platform, target, label, criteria, *, enabled=False, seed=None,
            seed_publisher=None, recurring_on_create=False, from_article_follow=False, lookup_proof=None):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            if lookup_proof is not None:
                # Close the gap between the API's lookup and this write. The
                # owner may have unsubscribed or verified a changed identity.
                current = db.execute("""SELECT article FROM wechat_publisher_lookup_receipts
                    WHERE owner=? AND url=? AND publisher=? AND expires>?""",
                    (owner, seed[2], seed_publisher, int(time.time()))).fetchone()
                if not current or json.loads(current['article']) != lookup_proof:
                    raise UpdatesUnavailable
            existing = db.execute('SELECT id,enabled FROM follows WHERE owner=? AND platform=? AND target=?',
                                  (owner, platform, target)).fetchone()
            if existing:
                identifier = existing['id']
            else:
                if recurring_on_create and not (enabled and wechat_delivery.can_enable(
                        {'platform': platform, 'target': target, 'criteria': json.dumps(criteria)})):
                    raise UpdatesUnavailable
                identifier = uuid4().hex
                if platform == 'wechat' and ('publisher_id' in criteria or 'account' in criteria):
                    criteria = {**criteria, 'follow_started_at': int(time.time())}
                    # Only the atomic creation receipt can establish this baseline.
                    # A repeat lookup must never hide a post-subscription article.
                    if (recurring_on_create and criteria.get('unlisted_publisher') and lookup_proof
                            and lookup_proof.get('reviewed_lookup')):
                        criteria['reviewed_baseline'] = {
                            json.dumps(key): url for key, url, stamp in lookup_proof.get('prior_links', [])
                            if key and key[0] == seed_publisher and 0 < stamp < criteria['follow_started_at']
                        }
                db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria,enabled,due) VALUES (?,?,?,?,?,?,?,?)',
                           (identifier, owner, platform, target, label, json.dumps(criteria, ensure_ascii=False), enabled, int(time.time()) if enabled else None))
                if recurring_on_create:
                    db.execute('INSERT INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
            if seed is not None:
                if platform == 'wechat':
                    key = verified_evidence_key(db, identifier, seed[0], seed[2], seed_publisher)
                    # A second name lookup is not a scheduled delivery. Recording
                    # an unseen article as history would suppress the next check.
                    # Guard repeated user actions even if an older client saves
                    # without enabling. Allow a first article for an invitation and
                    # distinct disabled imports that may share one short URL.
                    paused = existing and not existing['enabled'] and (
                        recurring_on_create or ((enabled or from_article_follow) and db.execute(
                            'SELECT 1 FROM follow_evidence WHERE follow_id=? LIMIT 1', (identifier,)).fetchone()))
                    if existing and (paused or wechat_delivery.has_permission(db, owner, identifier) or db.execute(
                            'SELECT 1 FROM wechat_verification WHERE follow_id=? AND recurring=1 AND resumed=0',
                            (identifier,)).fetchone()) and not db.execute(
                            'SELECT 1 FROM follow_evidence WHERE follow_id=? AND source_key=?',
                            (identifier, key)).fetchone():
                        return identifier
                    seed = (key, *seed[1:])
                db.execute("""INSERT INTO follow_evidence(follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)
                    ON CONFLICT(follow_id,source_key) DO UPDATE SET url=excluded.url
                    WHERE follow_evidence.url NOT LIKE 'https://mp.weixin.qq.com/s/%'
                      AND excluded.url LIKE 'https://mp.weixin.qq.com/s/%'""",
                           (identifier, *seed, int(time.time())))
            return identifier

    @staticmethod
    def _verification(db, follow):
        if follow['platform'] != 'wechat':
            return None
        row = db.execute('SELECT token,url,resumed FROM wechat_verification WHERE follow_id=?',
                         (follow['id'],)).fetchone()
        if row and row['resumed'] == 1 and follow['enabled']:
            return {'token': row['token'], 'url': row['url'], 'rechecking': True}
        interrupted = (follow['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
                       and row and row['url'] and not row['resumed'])
        if follow['enabled'] or (follow['error'] != 'VERIFICATION_REQUIRED' and not interrupted):
            return None
        return {'token': row['token'] if row else 'legacy', 'url': row['url'] if row else None, 'rechecking': False}

    def resume_verification(self, owner, identifier, token, *, distinguish_replay=False, public_column=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT * FROM follows WHERE owner=? AND id=? AND platform='wechat'",
                             (owner, identifier)).fetchone()
            if row is None:
                return 'missing'
            marker = db.execute('SELECT * FROM wechat_verification WHERE follow_id=?',(identifier,)).fetchone()
            if marker and marker['token'] == token and marker['resumed']:
                return 'already' if distinguish_replay else 'ok'
            current = self._verification(db, row)
            if not current or current['rechecking'] or token != current['token']:
                return 'stale'
            criteria = json.loads(row['criteria'])
            if public_column and (not marker or not marker['recurring'] or not self._has_reviewed_column(criteria)):
                return 'stale'
            if public_column and not criteria.get('unlisted_publisher'):
                try:
                    column = wechat_delivery.university_column(criteria)
                except WebError:
                    return 'stale'
                if not column:
                    return 'stale'
                criteria['university_column_url'] = column
            # A completed one-shot baseline can only have been scanned again after recurring opt-in.
            completed_baseline = db.execute('SELECT 1 FROM wechat_baselines WHERE follow_id=?', (identifier,)).fetchone()
            if (marker and marker['recurring']) or (not marker and completed_baseline):
                if not wechat_delivery.can_enable(row):
                    return 'stale'
                db.execute('INSERT OR IGNORE INTO wechat_delivery_permissions VALUES(?,?)', (identifier, owner))
            db.execute("INSERT INTO wechat_verification(follow_id,token,recurring,resumed) VALUES(?,?,0,1) "
                       "ON CONFLICT(follow_id) DO UPDATE SET resumed=1", (identifier, token))
            if public_column:
                criteria['public_column_only'] = True
                db.execute('UPDATE follows SET criteria=? WHERE owner=? AND id=?',
                           (json.dumps(criteria, ensure_ascii=False), owner, identifier))
                db.execute('UPDATE wechat_verification SET url=NULL WHERE follow_id=?', (identifier,))
                db.execute('DELETE FROM wechat_verification_pending WHERE follow_id=?', (identifier,))
            db.execute('UPDATE follows SET enabled=1,due=?,error=NULL WHERE owner=? AND id=?',
                       (int(time.time()),owner,identifier))
            return 'ok'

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
            if not enabled or bool(found['enabled']) != enabled or use_recurring != bool(found['recurring']):
                removed = db.execute('DELETE FROM wechat_verification WHERE follow_id=?',(identifier,)).rowcount
                if not enabled:
                    db.execute("""UPDATE follows SET error=NULL WHERE id=? AND
                        (error='VERIFICATION_REQUIRED' OR (? AND error='FOLLOW_TEMPORARILY_UNAVAILABLE'))""",
                               (identifier, removed))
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
            now = int(time.time())
            first_due = next_custom_due(criteria, now)
            due = row['due']
            if row['enabled'] and row['recurring']:
                rechecking = db.execute('SELECT 1 FROM wechat_verification WHERE follow_id=? AND resumed=1',
                                        (identifier,)).fetchone()
                # Keep an explicitly requested verification retry eligible now. Clearing its lease below
                # prevents an already-running check from committing against the previous schedule.
                due = now if rechecking else first_due
            # Recovery advances from the preceding slot, including when an explicit retry runs before first_due.
            db.execute('UPDATE wechat_verification SET scheduled_due=? WHERE follow_id=? AND resumed IN (0,1)',
                       (first_due - schedule['interval_minutes'] * 60, identifier))
            # An explicitly changed schedule supersedes a pending catch-up.
            db.execute('UPDATE wechat_verification SET resumed=2 WHERE follow_id=? AND resumed=3', (identifier,))
            db.execute('UPDATE follows SET criteria=?,due=?,lease_until=NULL,lease_token=NULL WHERE owner=? AND id=?',
                       (json.dumps(criteria,ensure_ascii=False),due,owner,identifier))
            return True

    def remove(self, owner, identifier):
        with self.database() as db:
            # A later explicit re-follow must verify the article again.
            db.execute("""DELETE FROM wechat_publisher_lookup_receipts
                WHERE owner=? AND EXISTS (
                    SELECT 1 FROM follows f WHERE f.id=? AND f.owner=? AND f.platform='wechat'
                    AND (f.target='biz:'||publisher OR f.target=json_extract(article,'$.publisher_alias'))
                )""", (owner, identifier, owner))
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

    def claim(self, *, now, verification=None, wechat_only=None):
        scope = ''
        parameters = [now, now + BUSY_RETRY_SECONDS, now]
        if wechat_only is True:
            # BEGIN IMMEDIATE below serializes admission across queue instances.
            scope = """ AND platform='wechat'
                AND (SELECT count(*) FROM wechat_request_slots) < ?
                AND NOT EXISTS(SELECT 1 FROM wechat_request_slots busy WHERE busy.owner=follows.owner)"""
            parameters.append(MAX_WECHAT_CHECKS)
        elif wechat_only is False:
            scope = " AND platform!='wechat'"
        if verification is not None:
            scope += ''' AND owner=? AND id=? AND platform='wechat' AND EXISTS (
                SELECT 1 FROM wechat_verification v
                WHERE v.follow_id=follows.id AND v.resumed=1 AND v.token=?
            )'''
            parameters.extend(verification)
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            if wechat_only is True:
                db.execute('DELETE FROM wechat_request_slots WHERE expires<=?', (now,))
            row = db.execute(f"""SELECT *, {RECURRING} AS recurring FROM follows WHERE enabled=1
                AND (due<=? OR (due>? AND platform='wechat' AND {RECURRING} AND EXISTS (
                    SELECT 1 FROM wechat_verification v WHERE v.follow_id=follows.id AND v.resumed=3)))
                AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})
                AND (lease_until IS NULL OR lease_until<=?) {scope} ORDER BY due,id LIMIT 1""", parameters).fetchone()
            if row is None:
                return None
            # An expired initial claim must not consume the deferred attempt.
            # Preserve that distinction if a worker exits during the retry.
            deferred = row['platform'] == 'wechat' and row['lease_until'] is not None and (
                row['lease_token'] is None or row['lease_token'].startswith('retry:'))
            token = ('retry:' if deferred else '') + uuid4().hex
            db.execute('UPDATE follows SET lease_token=?,lease_until=? WHERE id=?',
                       (token, now + LEASE_SECONDS, row['id']))
            if wechat_only is True:
                db.execute('INSERT INTO wechat_request_slots(owner, token, expires) VALUES(?,?,?)',
                           (row['owner'], token, now + LEASE_SECONDS))
            follow = dict(row, lease_token=token, criteria=json.loads(row['criteria']))
            if follow['platform'] == 'zhihu':
                # Earlier versions only recorded when evidence was first found.
                start = db.execute("""SELECT COALESCE(
                    (SELECT started FROM zhihu_follow_starts WHERE follow_id=?),
                    (SELECT MIN(found) FROM follow_evidence WHERE follow_id=?))""",
                    (row['id'], row['id'])).fetchone()[0]
                if start is None and not row['error']:
                    start = row['last_checked']
                follow['zhihu_since'] = start
            if follow['platform'] == 'wechat':
                resumed = db.execute("""SELECT v.url, v.token, p.urls FROM wechat_verification v
                    LEFT JOIN wechat_verification_pending p USING(follow_id,token,url)
                    WHERE v.follow_id=? AND v.resumed=1""", (follow['id'],)).fetchone()
                if resumed and resumed['url']:
                    follow['verification_retry_url'] = resumed['url']
                    # Atomically consume a direct server read once, only for the
                    # challenge explicitly resumed by this owner. Receipts contain
                    # excerpts, so full-text topic filters must still read live.
                    publisher = follow['criteria'].get('publisher_id')
                    if publisher and not follow['criteria'].get('publisher_topics'):
                        key = (follow['owner'], resumed['url'], publisher)
                        receipt = db.execute("""SELECT article FROM wechat_publisher_lookup_receipts
                            WHERE owner=? AND url=? AND publisher=? AND expires>?""", (*key, now)).fetchone()
                        article = json.loads(receipt['article']) if receipt else {}
                        if article.get('verification') == [follow['id'], resumed['token']]:
                            db.execute("""UPDATE wechat_publisher_lookup_receipts
                                SET article=json_remove(article,'$.verification')
                                WHERE owner=? AND url=? AND publisher=?""", key)
                            article['article_key'] = tuple(article['article_key'])
                            follow['verified_retry_article'] = article
                    if resumed['urls']:
                        follow['verification_pending'] = tuple(json.loads(resumed['urls']))
            return follow

    def publisher_short_links(self, owner, follow_id):
        # A short link has no tuple in its URL. A tuple stored beside it came from the original page.
        return self.publisher_recent_links(owner, follow_id, short_only=True)

    def publisher_recent_links(self, owner, follow_id, *, short_only=False, reviewed=False):
        """Bounded, subscription-local history for discovery and URL matching."""
        with self.database() as db:
            rows = db.execute("""SELECT e.source_key,e.url FROM follow_evidence e
                JOIN follows f ON f.id=e.follow_id
                WHERE f.owner=? AND f.id=? AND f.platform='wechat' AND f.enabled=1
                  AND ((? AND e.url LIKE 'https://mp.weixin.qq.com/s/%')
                       OR (NOT ? AND substr(e.source_key,1,1)='['))
                ORDER BY e.found DESC,e.source_key LIMIT ?""",
                (owner, follow_id, short_only, short_only, 192 if reviewed else 48))
            history = {row['source_key']: row['url'] for row in rows}
            if short_only or not history or len(history) >= 48:
                return history
            # Reuse the seed's still-valid lookup only on the first scheduled
            # check. A repeat lookup must never hide a post-subscription update.
            receipt = db.execute("""SELECT r.article, json_extract(f.criteria,'$.follow_started_at') AS started
                FROM follows f JOIN follow_evidence e ON e.follow_id=f.id
                JOIN wechat_publisher_lookup_receipts r ON r.owner=f.owner AND r.url=e.url
                    AND r.publisher=json_extract(f.criteria,'$.publisher_id')
                WHERE f.owner=? AND f.id=? AND f.enabled=1 AND f.platform='wechat'
                    AND f.last_checked IS NULL AND r.expires>? LIMIT 1""",
                (owner, follow_id, int(time.time()))).fetchone()
            if receipt and type(receipt['started']) is int:
                for key, url, stamp in json.loads(receipt['article']).get('prior_links', []):
                    if 0 < stamp < receipt['started']:
                        history.setdefault(json.dumps(key), url)
                        if len(history) >= 48:
                            break
            return history

    @staticmethod
    def _release_request_slot(db, follow):
        # Legacy receipts without an owner never acquired a request slot.
        if follow.get('platform') == 'wechat' and follow.get('owner'):
            db.execute('DELETE FROM wechat_request_slots WHERE owner=? AND token=?',
                       (follow['owner'], follow['lease_token']))

    @staticmethod
    def _owns_recheck(db, follow, now):
        return db.execute("""SELECT 1 FROM follows WHERE owner=? AND id=? AND enabled=1
            AND lease_token=? AND lease_until>?""",
            (follow['owner'], follow['id'], follow['lease_token'], now)).fetchone() is not None

    def owns_recheck(self, follow, *, now):
        with self.database() as db:
            return self._owns_recheck(db, follow, now)

    def finish(self, follow, evidence, error, *, now, pause=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self._release_request_slot(db, follow)
            if follow.get('verification_retry_url') and not self._owns_recheck(db, follow, now):
                return
            if evidence and follow.get('verified_retry_article'):
                # A topic added after claim needs the full article. The excerpt
                # receipt was consumed, so release this lease without advancing
                # the schedule or marking the article as previously seen.
                changed = db.execute("""UPDATE follows SET lease_token=NULL, lease_until=NULL
                    WHERE owner=? AND id=? AND lease_token=?
                    AND json_array_length(criteria, '$.publisher_topics') > 0""",
                    (follow['owner'], follow['id'], follow['lease_token'])).rowcount
                if changed:
                    return
            is_wechat = follow['platform'] == 'wechat'
            one_check = is_wechat and bool(follow.get('criteria', {}).get('publisher_id')) and not follow.get('recurring', False)
            if one_check and not error and not evidence:
                error = 'FOLLOW_NO_VERIFIED_ARTICLES'
            completed = one_check and bool(evidence) and not error
            catch_up = None
            cadence_due = follow.get('due', now)
            next_due = now + INTERVAL_SECONDS
            if follow.get('recurring'):
                # The first scan runs immediately. Keep the default daily delivery on
                # Shanghai noon, even for existing subscriptions and delayed scans.
                schedule = follow['criteria'].get('schedule', DEFAULT_PUBLISHER_SCHEDULE)
                seconds = schedule['interval_minutes'] * 60
                marker = db.execute('SELECT scheduled_due,resumed FROM wechat_verification WHERE follow_id=? AND resumed IN (1,3)',
                                    (follow['id'],)).fetchone()
                if marker and marker['scheduled_due'] is not None:
                    cadence_due = marker['scheduled_due']
                if seconds == INTERVAL_SECONDS:
                    next_due = next_custom_due({'schedule': schedule}, now)
                else:
                    next_due = cadence_due + (max(0, now - cadence_due) // seconds + 1) * seconds
                if is_wechat and follow.get('public_publication_check') and 'publisher_id' in follow['criteria']:
                    last_slot = next_due - seconds
                    if (not marker or marker['resumed'] == 3) and pause and last_slot <= follow.get('checked_at', now):
                        # A delayed full scan already covered earlier slots.
                        cadence_due = max(cadence_due, last_slot)
                    if (marker and marker['resumed'] == 1 and follow.get('verification_retry_url')
                            and evidence and not pause and not error and cadence_due < last_slot
                            and now + BUSY_RETRY_SECONDS < next_due):
                        # A targeted retry reads only the original batch. Collapse
                        # missed scans into one, leaving the next regular due intact.
                        catch_up = last_slot
                # A first transport failure before any result gets one retry
                # only if the next regular check would be later.
                if (is_wechat and not pause and not marker and not evidence and follow.get('transport_failed')
                        and not follow['lease_token'].startswith('retry:') and now + BUSY_RETRY_SECONDS < next_due):
                    self._defer(db, follow, now, error)
                    return
            changed = db.execute(f"""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                last_checked=?,error=? WHERE id=? AND enabled=1 AND lease_token=? AND {ACTIVE_SCOPE}
                AND (NOT EXISTS (SELECT 1 FROM wechat_baselines b WHERE b.follow_id=follows.id) OR {RECURRING})""",
                                 (not pause, None if pause or completed else next_due, now,
                                  error, follow['id'], follow['lease_token'])).rowcount
            if not changed:
                return
            if follow['platform'] == 'zhihu' and not error:
                start = follow.get('zhihu_since')
                db.execute('INSERT OR IGNORE INTO zhihu_follow_starts VALUES (?,?)',
                           (follow['id'], follow.get('checked_at', now) if start is None else start))
            if is_wechat:
                if (error in (None, 'FOLLOW_PUBLICATION_TIME_UNAVAILABLE', 'FOLLOW_NO_VERIFIED_ARTICLES') and not pause
                        and follow.get('reviewed_detail_position')
                        and wechat_delivery.has_permission(db, follow['owner'], follow['id'])):
                    db.execute("""UPDATE follows SET criteria=json_set(criteria,'$.reviewed_detail_position',json(?))
                        WHERE owner=? AND id=? AND json_extract(criteria,'$.public_column_only')=1""",
                        (json.dumps(follow['reviewed_detail_position']), follow['owner'], follow['id']))
                if pause and (error == 'VERIFICATION_REQUIRED' or
                              (error == 'FOLLOW_TEMPORARILY_UNAVAILABLE' and follow.get('verification_url'))):
                    db.execute("""INSERT OR REPLACE INTO wechat_verification(follow_id,token,url,recurring,scheduled_due)
                                  VALUES(?,?,?,?,?)""", (follow['id'], follow['lease_token'], follow.get('verification_url'),
                                                       bool(follow.get('recurring')), cadence_due))
                    if follow.get('verification_url') and follow.get('verification_pending'):
                        db.execute("""INSERT INTO wechat_verification_pending(follow_id,token,url,urls)
                                      VALUES(?,?,?,?)""", (follow['id'], follow['lease_token'], follow['verification_url'],
                                                          json.dumps(follow['verification_pending'])))
                else:
                    # Verification states: 0 waiting, 1 rechecking, 2 finished,
                    # 3 finished with one regular publisher scan outstanding.
                    db.execute('''UPDATE wechat_verification SET url=NULL,resumed=?,scheduled_due=?
                        WHERE follow_id=? AND resumed IN (1,3)''',
                        (3 if catch_up is not None else 2, catch_up, follow['id']))
                    db.execute('DELETE FROM wechat_verification_pending WHERE follow_id=?', (follow['id'],))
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

    def defer_busy(self, follow, *, now, error='FOLLOW_SOURCE_BUSY'):
        with self.database() as db:
            self._release_request_slot(db, follow)
            if follow.get('verification_retry_url') and not self._owns_recheck(db, follow, now):
                return
            self._defer(db, follow, now, error)

    @staticmethod
    def _defer(db, follow, now, error):
        # Preserve the planned slot for custom schedules. The lease deadline
        # gates retries without moving every subsequent delivery by five minutes.
        retry_at = now + BUSY_RETRY_SECONDS
        db.execute(f"""UPDATE follows SET due=?,lease_token=NULL,lease_until=?,error=?
            WHERE id=? AND enabled=1 AND lease_token=? AND {ACTIVE_SCOPE}""",
                   (follow['due'] if follow.get('recurring') else retry_at, retry_at, error, follow['id'], follow['lease_token']))
