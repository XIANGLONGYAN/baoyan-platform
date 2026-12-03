"""Daily deliveries in the authenticated user's Shanghai calendar day."""
import asyncio
from weakref import WeakValueDictionary
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .inbox import database
from typing import Literal

Channel = Literal["official", "wechat"]

SHANGHAI = timezone(timedelta(hours=8))

class DigestItem(BaseModel):
    title: str
    source: str
    url: str
    received: str
    article_id: int | None = None
    in_inbox: bool = False
    platform: Literal["official", "wechat", "diandian"] = "wechat"

class Latest(BaseModel):
    day: str
    version: str
    items: list[DigestItem]

class Summary(BaseModel):
    text: str


def latest(notices, follow_path, owner, channel, now=None, *, message_path=None):
    start = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    bounds = int(start.timestamp()), int((start + timedelta(days=1)).timestamp())
    entries = []
    article_ids = {}
    inbox_urls = set()
    if channel == "official":
        with notices.db() as db:
            for row in db.execute("""SELECT n.body,e.school,e.department,unixepoch(e.detected_at) AS received
                FROM notice_follow_news e JOIN notices n ON n.owner=e.owner AND n.id=e.notice_id
                WHERE e.owner=? AND unixepoch(e.detected_at)>=? AND unixepoch(e.detected_at)<?""", (owner,*bounds)):
                record = json.loads(row['body'])
                entries.append((row['received'], record['data']['title'], ' · '.join(filter(None,[row['school'],row['department']])),record['source']['url'],'official'))
    elif follow_path.is_file():
        with closing(sqlite3.connect(follow_path)) as db:
            for table in ('personal_wechat_articles', 'wechat_inbox'):
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    if table == 'wechat_inbox' and db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_inbox_backfills' AND type='table'").fetchone():
                        rows = db.execute('''SELECT i.id,COALESCE(b.collected_at,i.found) AS collected,i.title,i.label,i.url
                            FROM wechat_inbox i LEFT JOIN wechat_inbox_backfills b ON b.inbox_id=i.id
                            WHERE i.owner=? ORDER BY collected DESC,i.id DESC LIMIT 50''', (owner,))
                    else:
                        rows = db.execute(f'SELECT id,found,title,label,url FROM {table} WHERE owner=? ORDER BY found DESC,id DESC LIMIT 50', (owner,))
                    for identifier, stamp, title, label, url in rows:
                        entries.append((stamp, title, label, url, 'wechat'))
                        if table == 'personal_wechat_articles':
                            article_ids.setdefault(url, identifier)
            if article_ids and db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_inbox' AND type='table'").fetchone():
                placeholders = ','.join('?' for _ in article_ids)
                inbox_urls = {url for url, in db.execute(
                    f'SELECT url FROM wechat_inbox WHERE owner=? AND url IN ({placeholders})', (owner,*article_ids))}
    if channel == 'wechat' and message_path and Path(message_path).is_file():
        with closing(sqlite3.connect(message_path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='keyword_deliveries' AND type='table'").fetchone():
                entries.extend((stamp,title,'小红书点点',url,'diandian') for stamp,title,url in db.execute(
                    "SELECT received,title,url FROM keyword_deliveries WHERE owner=? AND channel='diandian' ORDER BY received DESC,rowid DESC LIMIT 50", (owner,)))
    seen = set()
    items = []
    for stamp, title, source, url, platform in sorted(entries, key=lambda entry: entry[0], reverse=True):
        if url and urlsplit(url).scheme not in ('https','http'):
            url = ''
        key = url or (title,source)
        if key in seen: continue
        seen.add(key)
        items.append(DigestItem(title=title,source=source,url=url,platform=platform,article_id=article_ids.get(url) if platform=='wechat' else None,in_inbox=url in inbox_urls,received=datetime.fromtimestamp(stamp,SHANGHAI).isoformat()))
        if channel == "wechat" and len(items) == 50: break
    fingerprint = hashlib.sha256(json.dumps(["source-summary-v2", channel, [i.model_dump(exclude={'article_id','in_inbox'}) for i in items]], ensure_ascii=False).encode()).hexdigest()
    return Latest(day=start.date().isoformat(),version=fingerprint,items=items)


def create_router(notices, follow_path, message_path, owner_dependency):
    router = APIRouter(prefix='/web-api/information-messages/latest',tags=['information-messages'])
    locks = WeakValueDictionary()

    @router.get('', response_model=Latest)
    def read(channel: Channel, owner: str = Depends(owner_dependency)):
        return latest(notices,follow_path,owner,channel,message_path=message_path)

    @router.post('/summary',response_model=Summary)
    async def summary(version: str, channel: Channel, owner: str = Depends(owner_dependency)):
        from .digest_model import summarize
        lock = locks.setdefault((owner, channel), asyncio.Lock())
        async with lock:
            result = read(channel,owner)
            if result.version != version:
                raise HTTPException(409,detail={'code':'DIGEST_CHANGED'})
            if not result.items: return Summary(text='')
            with database(message_path) as db:
                db.execute("""CREATE TABLE IF NOT EXISTS latest_channel_summaries(
                    owner TEXT,channel TEXT,day TEXT,version TEXT,summary TEXT NOT NULL,PRIMARY KEY(owner,channel))""")
                cached = db.execute('SELECT summary FROM latest_channel_summaries WHERE owner=? AND channel=? AND day=? AND version=?',(owner,channel,result.day,version)).fetchone()
            if cached: return Summary(text=cached[0])
            try:
                text = await summarize([i.model_dump(include={'title','source'}) for i in result.items])
            except ValueError:
                raise HTTPException(503,detail={'code':'DIGEST_MODEL_UNAVAILABLE'}) from None
            with database(message_path) as db:
                db.execute('INSERT OR REPLACE INTO latest_channel_summaries VALUES(?,?,?,?,?)',(owner,channel,result.day,version,text))
            return Summary(text=text)
    return router
