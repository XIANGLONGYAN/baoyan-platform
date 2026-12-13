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


def original_index(db):
    # Optional index: keep legacy alerts readable if a partial installation
    # left a table without a column needed for a safe owner-scoped join.
    columns = {row[1] for row in db.execute('PRAGMA table_info(wechat_alert_originals)')}
    if {'owner', 'source_key', 'alert_id'} <= columns:
        return 'o.source_key', 'LEFT JOIN wechat_alert_originals o ON o.alert_id=a.id AND o.owner=a.owner'
    return 'NULL', ''


def _deliver_original(db, owner, url, content, article):
    # Only server-read originals enter this index. Text imports with attached
    # links and unrelated historical alerts must keep their own provenance.
    from .wechat import link_key, matches_article, stored_article_key

    alias = link_key(url)
    identity = getattr(article, 'article_key', None)
    if identity and not matches_article(url, identity):
        identity = None
    key = json.dumps(identity) if identity else None
    db.execute("""CREATE TABLE IF NOT EXISTS wechat_alert_originals(
        alert_id INTEGER PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
        UNIQUE(owner,source_key))""")
    column, join = original_index(db)
    if not join:
        key = None
    else:
        db.execute("""CREATE TRIGGER IF NOT EXISTS wechat_alert_cleanup AFTER DELETE ON alerts
            WHEN OLD.source='wechat' BEGIN
            DELETE FROM wechat_alert_originals WHERE owner=OLD.owner AND alert_id=OLD.id;
            DELETE FROM alert_reads WHERE owner=OLD.owner AND alert_id=OLD.id;
            END""")
    if key:
        prior = db.execute("""SELECT o.alert_id,a.event FROM wechat_alert_originals o
            LEFT JOIN alerts a ON a.id=o.alert_id AND a.owner=o.owner AND a.source='wechat'
            WHERE o.owner=? AND o.source_key=?""", (owner, key)).fetchone()
        if prior:
            try:
                link_key(prior['event'] or '')
            except (TypeError, ValueError):
                pass
            else:
                if matches_article(prior['event'], identity):
                    return 0
            # A stale side entry is not proof the new item was delivered.
            db.execute('DELETE FROM wechat_alert_originals WHERE owner=? AND alert_id=?',
                       (owner, prior['alert_id']))

    # Legacy records still carry their original URL. Upgrade one only when
    # this fresh read proves the very same path or a complete long identity.
    # Include matching paths whose mapping might be corrupt. Never infer
    # a short-link identity from a title or a hand-written query string.
    rows = db.execute(f"""SELECT a.id,a.event,{column} AS source_key FROM alerts a {join}
        WHERE a.owner=? AND a.source='wechat' AND a.event LIKE 'https://mp.weixin.qq.com/s%'
        AND ({column} IS NULL OR substr(a.event,1,instr(a.event||'?', '?')-1)=?)
        ORDER BY a.id""", (owner, url.partition('?')[0]))
    for row in rows:
        try:
            previous = link_key(row['event'])
        except ValueError:
            continue
        if previous != alias and previous != identity:
            continue
        if key and not matches_article(row['event'], identity):
            continue
        known = stored_article_key(row['source_key'])
        if known and matches_article(row['event'], known):
            if not matches_article(url, known) or (identity and known != identity):
                continue
            return 0
        if key:
            if row['source_key'] is not None:
                db.execute('DELETE FROM wechat_alert_originals WHERE owner=? AND alert_id=?', (owner, row['id']))
            db.execute('INSERT INTO wechat_alert_originals VALUES(?,?,?)', (row['id'], owner, key))
        return 0

    inserted = db.execute("""INSERT OR IGNORE INTO alerts(owner,source,event,content)
                             VALUES(?,'wechat',?,?)""", (owner, url, content))
    if inserted.rowcount and key:
        db.execute('INSERT INTO wechat_alert_originals VALUES(?,?,?)', (inserted.lastrowid, owner, key))
    return inserted.rowcount


def deliver(source, event, content, owner=None, *, path=None, article=None):
    if source != "wechat":
        return 0
    if not owner:
        raise ValueError("微信导入需要绑定用户")
    delivered = 0
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("""SELECT s.owner, s.keywords FROM subscriptions s
            LEFT JOIN paused_subscriptions p ON p.owner=s.owner AND p.source=s.source
            WHERE s.source=? AND (? IS NULL OR s.owner=?) AND p.owner IS NULL""", (source, owner, owner))
        for row in rows:
            if all(
                word in content.casefold() for word in json.loads(row["keywords"])
            ):
                if article is not None:
                    return _deliver_original(db, owner, event, content, article)
                delivered += db.execute("""INSERT OR IGNORE INTO alerts(owner, source, event, content)
                    VALUES (?, ?, ?, ?)""", (row["owner"], source, event, content)).rowcount
    return delivered
