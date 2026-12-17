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

from .inbox import database, original_index
from .delivery_identity import delivery_identity, distinct_deliveries
from .wechat import article_url, link_key, matches_article, stored_article_key
from .wechat_history import follow_history_sql
from typing import Literal

Channel = Literal["official", "wechat"]

SHANGHAI = timezone(timedelta(hours=8))

class DigestItem(BaseModel):
    title: str
    source: str
    url: str
    received: str
    platform: Literal["official", "wechat", "diandian", "zhihu", "xiaohongshu", "web"] = "wechat"

class Latest(BaseModel):
    day: str
    version: str
    items: list[DigestItem]

class Summary(BaseModel):
    text: str


def original_link(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or any(c.isspace() for c in url)):
            return ''
        if parsed.hostname == 'mp.weixin.qq.com':
            clean = article_url(url)
            link_key(clean)  # Reject incomplete or ambiguous long links.
            return clean
        return url
    except (TypeError, ValueError):
        return ''


def latest(notices, follow_path, owner, channel, now=None, *, message_path=None):
    start = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    bounds = int(start.timestamp()), int((start + timedelta(days=1)).timestamp())
    entries = []
    verified = set()
    if channel == "official":
        from ..official_notices import title_alerts
        with notices.db() as db:
            if title_alerts.enabled():
                if not db.in_transaction:
                    db.execute('BEGIN')
                entries.extend(title_alerts.entries(db, owner, bounds))
            for row in db.execute("""SELECT COALESCE(v.body,n.body) AS body,e.school,e.department,
                    unixepoch(e.detected_at) AS received
                FROM notice_follow_news e JOIN notices n ON n.owner=e.owner AND n.id=e.notice_id
                LEFT JOIN notice_versions v ON v.owner=e.owner AND v.id=e.notice_id AND v.revision=COALESCE(
                    (SELECT MAX(p.revision) FROM notice_publications p WHERE p.owner=e.owner
                     AND p.id=e.notice_id AND p.published_revision=e.revision),e.revision)
                WHERE e.owner=? AND unixepoch(e.detected_at)>=? AND unixepoch(e.detected_at)<?
                ORDER BY received DESC,e.revision DESC,e.rowid DESC""", (owner,*bounds)):
                record = json.loads(row['body'])
                entries.append((row['received'], record['data']['title'], ' · '.join(filter(None,[row['school'],row['department']])),record['source']['url'],'official',None))
    elif follow_path.is_file():
        with closing(sqlite3.connect(follow_path)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ('personal_wechat_articles', 'wechat_inbox', 'follow_evidence'):
                if table in tables:
                    columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
                    source_key = 'i.source_key' if 'source_key' in columns else 'NULL'
                    if table == 'follow_evidence':
                        # A name follow saves its first article here before the history
                        # screen is ever opened. Showing it must not create a delivery.
                        if 'follows' not in tables:
                            continue
                        pending = follow_history_sql(exclude_saved='personal_wechat_articles' in tables)
                        rows = db.execute(f"""SELECT found,title,label,url,source_key FROM
                            ({pending} ORDER BY e.found DESC,e.rowid DESC LIMIT 50)""", (owner,))
                    elif table == 'wechat_inbox' and 'wechat_inbox_backfills' in tables:
                        rows = db.execute(f'''SELECT COALESCE(b.collected_at,i.found) AS collected,i.title,i.label,i.url,{source_key}
                            FROM wechat_inbox i LEFT JOIN wechat_inbox_backfills b ON b.inbox_id=i.id
                            WHERE i.owner=? ORDER BY collected DESC,i.id DESC LIMIT 50''', (owner,))
                    else:
                        rows = db.execute(f'SELECT found,title,label,url,{source_key} FROM {table} i WHERE owner=? ORDER BY found DESC,id DESC LIMIT 50', (owner,))
                    for stamp, title, label, url, key in rows:
                        identity = stored_article_key(key)
                        if table == 'follow_evidence' and (not original_link(url) or urlsplit(url).hostname != 'mp.weixin.qq.com'
                                                           or (identity and not matches_article(url, identity))):
                            continue
                        if identity:
                            url = original_link(url)
                            if url and urlsplit(url).hostname == 'mp.weixin.qq.com' and matches_article(url, identity):
                                verified.update((identity, link_key(url)))
                            else:
                                # Preserve a lone receipt, but do not link to a different
                                # article or let it supersede an intact copy.
                                url = ''
                        entries.append((stamp, title, label, url, 'wechat', identity))
    if channel == 'wechat' and message_path and Path(message_path).is_file():
        with closing(sqlite3.connect(message_path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='alerts' AND type='table'").fetchone():
                # Article imports store their verified original URL as the event. Text imports use
                # a hash or wechat-text: prefix, even when the sender supplied an article link.
                column, join = original_index(db)
                rows = db.execute(f"""SELECT unixepoch(a.created),a.event,substr(a.content,1,instr(a.content,char(10))-1),{column}
                    FROM alerts a {join} WHERE a.owner=? AND a.source='wechat' AND a.event LIKE 'https://mp.weixin.qq.com/s%'
                    AND instr(a.content,char(10))>1 AND unixepoch(a.created) IS NOT NULL
                    ORDER BY a.created DESC,a.id DESC""", (owner,))
                count = 0
                for stamp, event, title, key in rows:
                    url = original_link(event)
                    if url and title.strip():
                        identity = stored_article_key(key)
                        if identity and matches_article(url, identity):
                            verified.update((identity, link_key(url)))
                        else:
                            identity = None
                        entries.append((stamp,title.strip(),'微信原文导入',url,'wechat',identity))
                        count += 1
                        if count >= 50: break
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='keyword_deliveries' AND type='table'").fetchone():
                labels = {'web': '公开网页', 'diandian': '小红书', 'xiaohongshu': '小红书', 'zhihu': '知乎'}
                rows = db.execute("""SELECT received,title,url,channel FROM keyword_deliveries
                    WHERE owner=? AND channel IN ('diandian','xiaohongshu','zhihu','web')
                    ORDER BY received DESC,rowid DESC""", (owner,))
                entries.extend((stamp,title,labels[source],url,source,None)
                               for stamp,title,url,source in distinct_deliveries(rows, 50))
    seen = set()
    items = []
    for stamp, title, source, url, platform, identity in sorted(entries, key=lambda entry: entry[0], reverse=True):
        url = original_link(url)
        key = url or (title, source)
        if identity:
            if not url and identity in verified:
                continue
            key = ('wechat', identity)
        elif url and urlsplit(url).hostname == 'mp.weixin.qq.com':
            alias = link_key(url)
            if alias in verified:
                continue
            key = ('wechat', alias)
        if canonical := delivery_identity(platform, url):
            key = ('platform', canonical)
        if key in seen: continue
        seen.add(key)
        items.append(DigestItem(title=title,source=source,url=url,platform=platform,received=datetime.fromtimestamp(stamp,SHANGHAI).isoformat()))
        if channel == "wechat" and len(items) == 50: break
    fingerprint = hashlib.sha256(json.dumps(["source-summary-v3", channel, [i.model_dump() for i in items]], ensure_ascii=False).encode()).hexdigest()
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
            if channel == 'official':
                from ..official_notices import following
                if following.read(notices, owner).get('official_only'):
                    return Summary(text='')
            with database(message_path) as db:
                db.execute("""CREATE TABLE IF NOT EXISTS latest_channel_summaries(
                    owner TEXT,channel TEXT,day TEXT,version TEXT,summary TEXT NOT NULL,PRIMARY KEY(owner,channel))""")
                cached = db.execute('SELECT summary FROM latest_channel_summaries WHERE owner=? AND channel=? AND day=? AND version=?',(owner,channel,result.day,version)).fetchone()
            if cached: return Summary(text=cached[0])
            try:
                text = await summarize([i.model_dump(include={'title','source'}) for i in result.items])
            except ValueError:
                raise HTTPException(503,detail={'code':'DIGEST_MODEL_UNAVAILABLE'}) from None
            # A new delivery or a removal can race a slow model response.
            current = read(channel, owner)
            if current.day != result.day or current.version != version:
                raise HTTPException(409,detail={'code':'DIGEST_CHANGED'})
            with database(message_path) as db:
                db.execute('INSERT OR REPLACE INTO latest_channel_summaries VALUES(?,?,?,?,?)',(owner,channel,result.day,version,text))
            return Summary(text=text)
    return router
