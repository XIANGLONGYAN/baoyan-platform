"""Owner-scoped scheduling state and small, deduplicated evidence history."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from . import wechat_delivery


INTERVAL_SECONDS = 24 * 60 * 60
BUSY_RETRY_SECONDS = 5 * 60
LEASE_SECONDS = 120
MAX_FOLLOWS = 5
DELIVERY_SCOPE = """(platform<>'wechat' OR target NOT LIKE 'biz:%' OR EXISTS(
    SELECT 1 FROM wechat_delivery_permissions p WHERE p.follow_id=follows.id AND p.owner=follows.owner))"""


class UpdatesUnavailable(Exception):
    pass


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
            db.execute("""CREATE TABLE IF NOT EXISTS zhihu_inbox_reads (
                owner TEXT NOT NULL, source_key TEXT NOT NULL, PRIMARY KEY(owner, source_key))""")
            db.execute("CREATE TABLE IF NOT EXISTS wechat_invitations(owner TEXT, id TEXT, account TEXT, label TEXT, PRIMARY KEY(owner,id))")
            wechat_delivery.init(db)
            yield db

    def list(self, owner):
        with self.database() as db:
            follows = db.execute("""SELECT id,platform,target,criteria,label,enabled,due,last_checked,error
                FROM follows WHERE owner=? ORDER BY label,id""", (owner,)).fetchall()
            return [
                dict(row, enabled=bool(row['enabled']) and (not row['target'].startswith('biz:') or
                    wechat_delivery.has_permission(db,owner,row['id'])), updates_available=wechat_delivery.can_enable(row), evidence=[dict(item) for item in db.execute(
                    """SELECT title,url,excerpt,found FROM follow_evidence
                    WHERE follow_id=? ORDER BY found DESC,rowid DESC LIMIT 10""", (row['id'],)
                )])
                for row in follows
            ]

    def add(self, owner, platform, target, label, criteria):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT id FROM follows WHERE owner=? AND platform=? AND target=?',
                                  (owner, platform, target)).fetchone()
            if existing:
                return existing['id']
            count = db.execute('SELECT count(*) FROM follows WHERE owner=?', (owner,)).fetchone()[0]
            if count >= MAX_FOLLOWS:
                return None
            identifier = uuid4().hex
            db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria) VALUES (?,?,?,?,?,?)',
                       (identifier, owner, platform, target, label, json.dumps(criteria, ensure_ascii=False)))
            return identifier

    def toggle(self, owner, identifier, enabled):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            found = db.execute('SELECT enabled,platform,target,criteria FROM follows WHERE owner=? AND id=?', (owner, identifier)).fetchone()
            if not found:
                return False
            if enabled and not wechat_delivery.can_enable(found):
                raise UpdatesUnavailable
            publisher = found['platform'] == 'wechat' and found['target'].startswith('biz:')
            consent_changed = publisher and enabled != wechat_delivery.has_permission(db,owner,identifier)
            if publisher:
                if enabled:
                    db.execute('INSERT OR IGNORE INTO wechat_delivery_permissions VALUES(?,?)',(identifier,owner))
                else:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE follow_id=? AND owner=?',(identifier,owner))
            if bool(found['enabled']) != enabled or consent_changed:
                db.execute("""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                    error=CASE WHEN ? THEN NULL ELSE error END WHERE owner=? AND id=?""",
                           (enabled, int(time.time()) if enabled else None, enabled, owner, identifier))
            return True

    def remove(self, owner, identifier):
        with self.database() as db:
            removed = db.execute('DELETE FROM follows WHERE owner=? AND id=?', (owner, identifier)).rowcount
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
            row = db.execute(f"""SELECT * FROM follows WHERE enabled=1 AND due<=?
                AND {DELIVERY_SCOPE}
                AND (lease_until IS NULL OR lease_until<=?) ORDER BY due,id LIMIT 1""", (now, now)).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            db.execute('UPDATE follows SET lease_token=?,lease_until=? WHERE id=?',
                       (token, now + LEASE_SECONDS, row['id']))
            return dict(row, lease_token=token, criteria=json.loads(row['criteria']))

    def finish(self, follow, evidence, error, *, now, pause=False):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute(f"""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                last_checked=?,error=? WHERE id=? AND enabled=1 AND lease_token=?
                AND {DELIVERY_SCOPE}""",
                                 (not pause, None if pause else now + INTERVAL_SECONDS, now,
                                  error, follow['id'], follow['lease_token'])).rowcount
            if changed:
                if pause:
                    db.execute('DELETE FROM wechat_delivery_permissions WHERE owner=? AND follow_id=?',
                               (follow['owner'],follow['id']))
                if follow['platform'] == 'wechat':
                    wechat_delivery.record(db, follow, evidence, error, now)
                db.executemany("""INSERT OR IGNORE INTO follow_evidence
                    (follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)""",
                               [(follow['id'], key, title, url, excerpt, now) for key, title, url, excerpt in evidence])
                if (follow['platform'] == 'wechat' and any(key.startswith('"') for key, *_ in evidence)
                        and wechat_delivery.personal_articles_exist(db)):
                    from .wechat_preferences import sync_legacy_reads
                    sync_legacy_reads(db, follow['owner'])

    def defer_busy(self, follow, *, now):
        with self.database() as db:
            db.execute(f"""UPDATE follows SET due=?,lease_token=NULL,lease_until=NULL,error='FOLLOW_SOURCE_BUSY'
                WHERE id=? AND enabled=1 AND lease_token=?
                AND {DELIVERY_SCOPE}""",
                       (now + BUSY_RETRY_SECONDS, follow['id'], follow['lease_token']))
