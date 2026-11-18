import json
import os
import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def database():
    with closing(sqlite3.connect(os.environ["BAOYAN_MESSAGE_DB"], timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS subscriptions (
            owner TEXT, source TEXT, keywords TEXT NOT NULL, PRIMARY KEY(owner, source))""")
        db.execute("""CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY, owner TEXT, source TEXT, event TEXT, content TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(owner, source, event))""")
        yield db


def allowed(owner):
    groups = json.loads(os.environ.get("BAOYAN_QQ_GROUPS", "{}")).get(owner, [])
    return {"wechat", *("qq:" + group for group in groups)}


def subscribe(owner, source, keywords):
    words = sorted({word.strip().casefold() for word in keywords if word.strip()})
    if source not in allowed(owner) or not words:
        raise ValueError("请选择已授权来源并填写至少一个关键词")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO subscriptions VALUES (?, ?, ?)",
                   (owner, source, json.dumps(words)))


def deliver(source, event, content, owner=None):
    if source == "wechat" and not owner:
        raise ValueError("微信导入需要绑定用户")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("""SELECT owner, keywords FROM subscriptions
            WHERE source=? AND (? IS NULL OR owner=?)""", (source, owner, owner))
        for row in rows:
            if source in allowed(row["owner"]) and all(
                word in content.casefold() for word in json.loads(row["keywords"])
            ):
                db.execute("""INSERT OR IGNORE INTO alerts(owner, source, event, content)
                    VALUES (?, ?, ?, ?)""", (row["owner"], source, event, content))
