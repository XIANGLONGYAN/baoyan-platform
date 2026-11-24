"""Owner-scoped cache of previously verified public pages and observed search timings."""
from contextlib import closing, contextmanager
from datetime import datetime
import json
import re
import sqlite3
import time
from urllib.parse import unquote_plus, urldefrag, urlsplit

from pydantic import BaseModel
from baoyan.modules.message_sources.wechat_search import article_key

from .api import EVIDENCE_TOPICS, Platform, Source, source_url
from baoyan.modules.xiaohongshu.library.service import SourceError, capture_source, source_search


class CachedSource(BaseModel):
    source: Source
    fetched_at: int
    user_supplied_text: bool | None = None
    saved_item_id: str | None = None


class TopicPlan(BaseModel):
    cached: list[CachedSource]
    online: list[Platform]
    covered: list[Platform]
    estimates: dict[Platform, int]


@contextmanager
def database(path):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS pages(owner TEXT, platform TEXT, query TEXT, url TEXT,
            body TEXT NOT NULL, fetched INTEGER NOT NULL, PRIMARY KEY(owner,platform,query,url))""")
        db.execute("""CREATE TABLE IF NOT EXISTS timings(owner TEXT,platform TEXT,ms INTEGER)""")
        yield db


def identity(platform, url):
    clean = urldefrag(url).url
    if platform == 'official':
        parsed = urlsplit(clean)
        # Preserve content parameters verbatim, including duplicates, order and encoding.
        query = '&'.join(field for field in parsed.query.split('&')
                         if not unquote_plus(field.partition('=')[0]).startswith('utm_'))
        return platform, parsed._replace(query=query).geturl()
    if platform == 'wechat' and re.fullmatch(r'/s(?:/[a-zA-Z0-9_-]+)?',urlsplit(clean).path):
        return (platform, article_key(clean))
    return (platform, clean)


def record(path, owner, query, platform, response, elapsed):
    block = response.blocks[0]
    if block.blocked_sources or block.busy_sources:
        return
    now = int(time.time())
    with database(path) as db:
        db.execute('INSERT INTO timings VALUES(?,?,?)',(owner,platform,max(1,round(elapsed*1000))))
        db.execute("""DELETE FROM timings WHERE owner=? AND platform=? AND rowid NOT IN
            (SELECT rowid FROM timings WHERE owner=? AND platform=? ORDER BY rowid DESC LIMIT 10)""",
            (owner,platform,owner,platform))
        if platform not in ('official','wechat'):
            return
        db.execute('DELETE FROM pages WHERE owner=? AND platform=? AND query=?',(owner,platform,query))
        db.executemany('INSERT OR REPLACE INTO pages VALUES(?,?,?,?,?,?)',[
            (owner,platform,query,urldefrag(hit.url).url,hit.model_dump_json(),now)
            for hit in block.sources if hit.read_status=='readable' and source_url(platform,hit.url)])
        db.execute("""DELETE FROM pages WHERE owner=? AND rowid NOT IN
            (SELECT rowid FROM pages WHERE owner=? ORDER BY fetched DESC,rowid DESC LIMIT 300)""",(owner,owner))


def route(question, platforms, explicit):
    if explicit:
        return platforms
    admissions = re.search(r'招生|夏令营|推免|简章|报名|截止|名额|开营', question)
    experience = re.search(r'评价|面经|面试经验|复盘|背景|bg|口碑', question, re.I)
    wanted = set()
    if admissions:
        wanted.update(('official','wechat','qq'))
    if experience:
        wanted.add('xiaohongshu')
    return tuple(p for p in platforms if not wanted or p in wanted)


def covers_question(query, hits):
    if not hits:
        return False
    text = ' '.join(hit.title + ' ' + hit.excerpt for hit in hits).casefold()
    requested = [terms for terms in EVIDENCE_TOPICS.values() if any(term in query.casefold() for term in terms)]
    specific = ['截止', '报名时间', '申请条件', '面试形式', '材料清单']
    # Unknown modifiers are requirements too. Conservatively recheck when a phrase is absent.
    phrases = [word for word in re.split(r'[\s，、,。；;？?]+|以及|同时|还有',query.casefold()) if word]
    return (all(word in text for word in phrases)
            and all(any(term in text for term in terms) for terms in requested)
            and all(term in text for term in specific if term in query))


def saved_pages(library, owner, terms, platforms):
    # Search fixed source fields only. User tags, private notes and group snapshots stay outside this path.
    mapping={'notice':'official','official':'official','xhs':'xiaohongshu','wechat':'wechat','zhihu':'zhihu'}
    conditions=['owner=?','active=1',"kind IN ('notice','official','xhs','wechat','zhihu')"]
    params=[owner]
    for term in terms.split()[:12]:
        conditions.append("""instr(lower(json_extract(snapshot,'$.title') || ' ' || json_extract(snapshot,'$.text')
            || ' ' || coalesce(json_extract(snapshot,'$.preview'),'')),?)>0""")
        params.append(term.casefold())
    with library.db() as db:
        rows=db.execute("""SELECT id,kind,json_extract(snapshot,'$.url') AS url,json_extract(snapshot,'$.title') AS title,
            substr(json_extract(snapshot,'$.text'),1,260) AS text,substr(json_extract(snapshot,'$.preview'),1,260) AS preview,
            json_extract(snapshot,'$.fetched_at') AS fetched,json_extract(snapshot,'$.warnings') AS warnings FROM information_items WHERE """+' AND '.join(conditions)
            +' ORDER BY updated_at DESC LIMIT 60',params).fetchall()
    for row in rows:
        p=mapping[row['kind']]
        if p not in platforms or not source_url(p,row['url']):
            continue
        try:
            fetched=int(datetime.fromisoformat(row['fetched'].replace('Z','+00:00')).timestamp())
        except (ValueError, OSError, OverflowError):
            continue
        user_supplied = any(warning in ('用户提供的正文','用户补充的正文') for warning in json.loads(row['warnings'] or '[]'))
        yield CachedSource(saved_item_id=row['id'],user_supplied_text=user_supplied,source=Source(platform=p,title=row['title'],url=row['url'],
            excerpt=row['text'] or row['preview'] or '',read_status='readable' if row['text'] and not user_supplied else 'excerpt_only'),fetched_at=fetched)


def plan(path, owner, query, platforms, fresh, scoped, stores, *, explicit=False, include_source=None):
    found,covered = {},set()
    lookup = re.sub(r'强制联网|重新核验|重新查询|查最新|查最近|最新|近期|最近|实时|联网', '', query).strip(' ，,。') or query
    now=int(time.time())
    with database(path) as db:
        estimates={p: max(1,round(ms/1000)) for p,ms in db.execute(
            'SELECT platform,avg(ms) FROM timings WHERE owner=? GROUP BY platform',(owner,)) if p in platforms}
        if not scoped:
            recent={}
            rows=db.execute('SELECT platform,query,url,body,fetched FROM pages WHERE owner=? ORDER BY fetched DESC',(owner,))
            for p,term,url,body,fetched in rows:
                if p not in platforms or not source_url(p,url) or (include_source and not include_source(p,url)):
                    continue
                record = json.loads(body)
                if p != 'official':
                    # Older caches also stored invitation metadata for other sources.
                    record.pop('invitation', None)
                hit = Source.model_validate(record)
                if query!=term and not all(word.casefold() in (hit.title+' '+hit.excerpt).casefold() for word in lookup.split()):
                    continue
                found.setdefault(identity(p,hit.url),CachedSource(source=hit,fetched_at=fetched))
                if term==query and now-fetched<=86400 and not fresh:
                    recent.setdefault(p,[]).append(hit)
            covered.update(p for p,hits in recent.items() if covers_question(query,hits))
    if not scoped and stores:
        tasks,notices,library=stores
        saved_recent={}
        for item in (() if include_source else saved_pages(library,owner,lookup,platforms)):
            key = identity(item.source.platform,item.source.url)
            # Expose the actual saved snapshot with its ID, not a newer web excerpt
            # incorrectly attributed to an older notice revision.
            if key not in found or found[key].saved_item_id is None:
                found[key] = item
            if not fresh and item.source.read_status=='readable' and 0 <= now-item.fetched_at <= 86400:
                saved_recent.setdefault(item.source.platform,[]).append(item.source)
        covered.update(p for p,hits in saved_recent.items() if covers_question(query,hits))
        for p,kind in [('official','notice'),('xiaohongshu','xhs')]:
            if p not in platforms:
                continue
            hits=source_search(owner,tasks,notices,library,query=lookup,kind=kind,limit=6).items
            for hit in hits:
                try:
                    snap=capture_source(owner,hit.capture,tasks,notices)
                except SourceError:
                    continue
                if not source_url(p,snap.url) or (include_source and not include_source(p,snap.url)):
                    continue
                url=identity(p,snap.url)
                try:
                    fetched=int(datetime.fromisoformat(snap.fetched_at.replace('Z','+00:00')).timestamp())
                except (ValueError, OverflowError, OSError):
                    continue
                if not fresh and 0 <= now-fetched <= 86400 and query.casefold() in (snap.title+' '+snap.text[:400]).casefold():
                    covered.add(p)
                found.setdefault(url,CachedSource(source=Source(platform=p,title=snap.title,url=snap.url,
                    excerpt=hit.excerpt[:260],read_status='readable'),fetched_at=fetched))
    # For an ordinary admissions query an adequate official source covers the announcement;
    # an explicitly requested second outlet still runs, as does the owner's live QQ inbox.
    online=[p for p in platforms if p not in covered]
    if not explicit and 'official' in covered and 'wechat' in online:
        online.remove('wechat')
    return TopicPlan(cached=list(found.values())[:30],online=online,
                     covered=[p for p in platforms if p in covered],estimates=estimates)
