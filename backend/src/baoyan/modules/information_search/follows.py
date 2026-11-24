"""Owner-scoped scheduling state and small, deduplicated evidence history."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time
from . import wechat_preferences as preferences
from urllib.parse import urlsplit
from uuid import uuid4


INTERVAL_SECONDS = 24 * 60 * 60
BUSY_RETRY_SECONDS = 5 * 60
LEASE_SECONDS = 120
MAX_FOLLOWS = 5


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
            db.execute("""CREATE TABLE IF NOT EXISTS wechat_inbox(
                id INTEGER PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
                label TEXT NOT NULL,title TEXT NOT NULL,url TEXT NOT NULL,excerpt TEXT NOT NULL,
                found INTEGER NOT NULL,is_read INTEGER NOT NULL DEFAULT 0,UNIQUE(owner,source_key))""")
            migrate_baselines = not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wechat_baselines'").fetchone()
            if migrate_baselines:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_baselines'").fetchone():
                    db.execute("""CREATE TABLE wechat_baselines(
                        follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE)""")
                    db.execute("""INSERT OR IGNORE INTO wechat_baselines SELECT f.id FROM follows f
                    WHERE platform='wechat' AND ((last_checked IS NOT NULL AND error IS NULL)
                    OR EXISTS (SELECT 1 FROM follow_evidence e WHERE e.follow_id=f.id))""")
                db.commit()
            preferences.init(db)
            yield db

    def inbox(self, owner, unread):
        with self.database() as db:
            return [dict(row) for row in db.execute("""SELECT id,label,title,url,excerpt,found,is_read
                FROM wechat_inbox WHERE owner=? AND (?=0 OR is_read=0) ORDER BY found DESC,id DESC LIMIT 50""",
                (owner, unread))]

    def read(self, owner, identifier):
        with self.database() as db:
            return bool(db.execute('UPDATE wechat_inbox SET is_read=1 WHERE owner=? AND id=?',
                                   (owner, identifier)).rowcount)

    def list(self, owner):
        with self.database() as db:
            follows = db.execute("""SELECT id,platform,label,enabled,due,last_checked,error
                FROM follows WHERE owner=? ORDER BY label,id""", (owner,)).fetchall()
            return [
                dict(row, evidence=[dict(item) for item in db.execute(
                    """SELECT title,url,excerpt,found FROM follow_evidence
                    WHERE follow_id=? ORDER BY found DESC,rowid DESC LIMIT 10""", (row['id'],)
                )])
                for row in follows
            ]

    def add(self, owner, platform, target, label, criteria, *, enabled=False, seed=None):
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
            db.execute('INSERT INTO follows(id,owner,platform,target,label,criteria,enabled,due) VALUES (?,?,?,?,?,?,?,?)',
                       (identifier, owner, platform, target, label, json.dumps(criteria, ensure_ascii=False), enabled, int(time.time()) if enabled else None))
            if seed is not None:
                db.execute('INSERT INTO follow_evidence(follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)',
                           (identifier, *seed, int(time.time())))
            return identifier

    def toggle(self, owner, identifier, enabled):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            found = db.execute('SELECT enabled FROM follows WHERE owner=? AND id=?', (owner, identifier)).fetchone()
            if not found:
                return False
            if bool(found['enabled']) != enabled:
                db.execute("""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                    error=CASE WHEN ? THEN NULL ELSE error END WHERE owner=? AND id=?""",
                           (enabled, int(time.time()) if enabled else None, enabled, owner, identifier))
            return True

    def remove(self, owner, identifier):
        with self.database() as db:
            return bool(db.execute('DELETE FROM follows WHERE owner=? AND id=?', (owner, identifier)).rowcount)

    def claim(self, *, now):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT * FROM follows WHERE enabled=1 AND due<=?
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
            changed = db.execute("""UPDATE follows SET enabled=?,due=?,lease_token=NULL,lease_until=NULL,
                last_checked=?,error=? WHERE id=? AND enabled=1 AND lease_token=?""",
                                 (not pause, None if pause else now + INTERVAL_SECONDS, now,
                                  error, follow['id'], follow['lease_token'])).rowcount
            if not changed:
                return
            if follow['platform'] == 'wechat':
                for key, _, url, _ in evidence:
                    path = urlsplit(url).path
                    if key.startswith('[') and path.startswith('/s/'):
                        # Older runners used only the share path, even with a query string.
                        old = json.dumps(path)
                        for table, scope, value in (
                            ('follow_evidence', 'follow_id', follow['id']),
                            ('wechat_inbox', 'owner', follow['owner']),
                        ):
                            db.execute(f'UPDATE OR IGNORE {table} SET source_key=? WHERE {scope}=? AND source_key=?',
                                       (key, value, old))
                            # A previous run may already have stored both keys.
                            db.execute(f'DELETE FROM {table} WHERE {scope}=? AND source_key=?', (value, old))
                if not error and follow.get('recommendation_hits'):
                    preferences.remember_hits(db, follow['owner'], follow['recommendation_hits'],
                                              '关注主题：' + follow['criteria']['topic'])
                self._deliver_wechat(db, follow, evidence, error, now)
            db.executemany("""INSERT OR IGNORE INTO follow_evidence
                (follow_id,source_key,title,url,excerpt,found) VALUES (?,?,?,?,?,?)""",
                [(follow['id'], key, title, url, excerpt, now) for key, title, url, excerpt in evidence])

    def _deliver_wechat(self, db, follow, evidence, error, now):
        ready = db.execute('SELECT 1 FROM wechat_baselines WHERE follow_id=?',
                           (follow['id'],)).fetchone()
        if not ready:
            if not error:
                db.execute('INSERT INTO wechat_baselines VALUES (?)', (follow['id'],))
            return
        for key, title, url, excerpt in evidence:
            db.execute("""INSERT OR IGNORE INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS(
                    SELECT 1 FROM follow_evidence WHERE follow_id=? AND source_key=?)""",
                (follow['owner'], key, follow['label'], title, url, excerpt, now, follow['id'], key))

    def defer_busy(self, follow, *, now):
        with self.database() as db:
            db.execute("""UPDATE follows SET due=?,lease_token=NULL,lease_until=NULL,error='FOLLOW_SOURCE_BUSY'
                WHERE id=? AND enabled=1 AND lease_token=?""",
                       (now + BUSY_RETRY_SECONDS, follow['id'], follow['lease_token']))
