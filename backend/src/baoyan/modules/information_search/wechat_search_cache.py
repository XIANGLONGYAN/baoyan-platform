"""Owner-private short-lived active search snapshots, independent of inbox dedup."""
from contextlib import contextmanager
from uuid import uuid4
import json
import os
import hashlib
import time
import unicodedata
from baoyan.web_sources import WebError


def scope():
    keys = ('BAOYAN_WECHAT_SELECTED_IDS', 'BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', 'BAOYAN_WERSS_URL')
    return hashlib.sha256(json.dumps([os.getenv(key, '') for key in keys]).encode()).hexdigest()


def normalized(value):
    value = value.strip()
    return value if value.startswith(('http:', 'https:')) else unicodedata.normalize('NFKC', ' '.join(value.split())).casefold()


def guard(store):
    now = int(time.time())
    if store.werss_cooldown_until(now) > now:
        raise WebError('WERSS_RATE_LIMITED')



def mark_limited(store):
    # A blocked local action must not prolong an already active cooldown.
    if store.werss_cooldown_until(int(time.time())) > int(time.time()):
        return
    from .follows import WERSS_RATE_LIMIT_RETRY_SECONDS
    until = int(time.time()) + WERSS_RATE_LIMIT_RETRY_SECONDS
    with store.database() as db:
        db.execute("""INSERT INTO follow_source_cooldowns VALUES ('werss',?)
            ON CONFLICT(source) DO UPDATE SET until_time=max(until_time,excluded.until_time)""", (until,))

def read(store, owner, operation, query):
    operation += ":" + scope()
    with store.database() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS wechat_active_search_cache(
            owner TEXT NOT NULL,operation TEXT NOT NULL,query TEXT NOT NULL,body TEXT NOT NULL,
            expires INTEGER NOT NULL,PRIMARY KEY(owner,operation,query))''')
        db.execute('DELETE FROM wechat_active_search_cache WHERE expires<=?', (int(time.time()),))
        row = db.execute('SELECT body FROM wechat_active_search_cache WHERE owner=? AND operation=? AND query=?',
                         (owner,operation,normalized(query))).fetchone()
    return json.loads(row['body']) if row else None


def write(store, owner, operation, query, value):
    operation += ":" + scope()
    with store.database() as db:
        db.execute('INSERT OR REPLACE INTO wechat_active_search_cache VALUES (?,?,?,?,?)',
                   (owner,operation,normalized(query),json.dumps(value),int(time.time())+3600))


@contextmanager
def lease(store, owner, operation, query):
    """Coalesce overlapping cold requests without holding SQLite during HTTP."""
    operation += ":" + scope()
    token = uuid4().hex
    key = normalized(query)
    now = int(time.time())
    with store.database() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS wechat_search_leases(
            owner TEXT NOT NULL,operation TEXT NOT NULL,query TEXT NOT NULL,
            token TEXT NOT NULL,expires INTEGER NOT NULL,PRIMARY KEY(owner,operation,query))''')
        db.execute('DELETE FROM wechat_search_leases WHERE expires<=?', (now,))
        if db.execute('SELECT 1 FROM wechat_search_leases WHERE owner=? AND operation=? AND query=?',
                      (owner,operation,key)).fetchone():
            raise WebError('FOLLOW_SOURCE_BUSY')
        db.execute('INSERT INTO wechat_search_leases VALUES (?,?,?,?,?)',(owner,operation,key,token,now+900))
    try:
        yield
    finally:
        with store.database() as db:
            db.execute('DELETE FROM wechat_search_leases WHERE owner=? AND operation=? AND query=? AND token=?',
                       (owner,operation,key,token))
