import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

@contextmanager
def database(path=None):
    with closing(sqlite3.connect(path if path is not None else os.environ["BAOYAN_MESSAGE_DB"], timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS subscriptions (
            owner TEXT, source TEXT, keywords TEXT NOT NULL, PRIMARY KEY(owner, source))""")
        db.execute("""CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY, owner TEXT, source TEXT, event TEXT, content TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(owner, source, event))""")
        db.execute('CREATE TABLE IF NOT EXISTS alert_reads(owner TEXT NOT NULL,alert_id INTEGER NOT NULL,read_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(owner,alert_id))')
        db.execute("""CREATE TABLE IF NOT EXISTS paused_subscriptions (
            owner TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(owner, source))""")
        yield db


def prepare(path):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Invalid message database path')
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(descriptor)
    path.chmod(0o600)
    with database(path):
        pass


def subscribe(owner, source, keywords, *, path=None):
    words = sorted({word.strip().casefold() for word in keywords if word.strip()})
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if source != "wechat" or not words:
            raise ValueError("请选择已授权来源并填写至少一个关键词")
        created = db.execute("INSERT OR IGNORE INTO subscriptions VALUES (?, ?, ?)",
                             (owner, source, json.dumps(words))).rowcount
        if not created:
            db.execute("UPDATE subscriptions SET keywords=? WHERE owner=? AND source=?",
                       (json.dumps(words), owner, source))


def deliver(source, event, content, owner=None, *, path=None):
    if source != "wechat":
        return 0
    if not owner:
        raise ValueError("微信导入需要绑定用户")
    created, _ = deliver_wechat(event, content, owner, path=path)
    return created


def deliver_wechat(event, content, owner, *, path=None):
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        subscription = db.execute("""SELECT s.keywords,p.owner IS NOT NULL AS paused FROM subscriptions s
            LEFT JOIN paused_subscriptions p ON p.owner=s.owner AND p.source=s.source
            WHERE s.owner=? AND s.source='wechat'""", (owner,)).fetchone()
        if not subscription:
            return 0, "no_subscription"
        if subscription["paused"]:
            return 0, "paused"
        text = content.casefold()
        if not all(word in text for word in json.loads(subscription["keywords"])):
            return 0, "no_match"
        created = db.execute("""INSERT OR IGNORE INTO alerts(owner,source,event,content)
            VALUES (?,'wechat',?,?)""", (owner,event,content)).rowcount
        return created, None if created else "duplicate"
