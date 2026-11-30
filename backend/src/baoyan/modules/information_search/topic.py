"""Owner-scoped cache of previously verified public pages and observed search timings."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
import sqlite3
import time
from urllib.parse import unquote_plus, urldefrag, urlsplit

from pydantic import BaseModel
from baoyan.modules.message_sources.wechat_search import article_key

from .api import Platform, Source, YEAR, active_query, compact, question_without_platform_terms, source_url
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
        db.execute("""CREATE TABLE IF NOT EXISTS retrieval_recoveries(
            task_id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_digest TEXT NOT NULL)""")
        yield db


def recovery_digest(query):
    return sha256(query.model_dump_json().encode()).hexdigest()


def store_recoveries(path, owner, query, identifiers):
    digest = recovery_digest(query)
    with database(path) as db:
        db.executemany('INSERT OR IGNORE INTO retrieval_recoveries VALUES (?, ?, ?)',
                       [(identifier, owner, digest) for identifier in identifiers])


def recovery_matches(path, owner, query, identifier):
    with database(path) as db:
        return db.execute(
            'SELECT 1 FROM retrieval_recoveries WHERE task_id=? AND owner=? AND request_digest=?',
            (identifier, owner, recovery_digest(query)),
        ).fetchone() is not None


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


FRESHNESS_TERMS = r'强制联网|重新核验|重新查询|重新查|查最新|查最近|最新|近期|最近|实时|今天|刚刚|联网'
ADMISSIONS = re.compile(r'招生|夏令营|推免|简章|报名|截止|名额|开营')
QUESTION_WORDS = re.compile(
    r'我想了解|我想知道|我想找|帮我查找|帮我找|想了解|想知道|请问|请帮我|查一下|给我找|'
    r'有哪些|是什么|有没有|什么时候|以及|还有|同时|分别|相关的|的相关|的通知'
)


def question_terms(query):
    query = re.sub(FRESHNESS_TERMS, ' ', query)
    query = QUESTION_WORDS.sub(' ', query)
    query = re.sub(r'(?:的)?(夏令营|预推免|招生)(?:的)?(?:通知|信息)?',r' \1 ', query)
    query = re.sub(r'(20[0-9]{2})年?的?', r' \1 ', query)
    return tuple(dict.fromkeys(re.findall(r'[㐀-鿿0-9a-z]+', query.casefold())))


def lookup_terms(query):
    return question_terms(active_query(query))[:12]


def covers_question(query, hits):
    terms = question_terms(question_without_platform_terms(query))
    if not terms:
        return False
    years = set(YEAR.findall(query))
    if not years and ADMISSIONS.search(query):
        years.add(str(datetime.now(timezone(timedelta(hours=8))).year))
    for hit in hits:
        if hit.read_status != 'readable' or not hit.excerpt.strip():
            continue
        if hit.platform == 'wechat' and ADMISSIONS.search(query) and hit.bucket not in ('university', 'selected'):
            continue
        excerpt = compact(hit.excerpt)
        if not years.issubset(YEAR.findall(excerpt)):
            continue
        if all(compact(term) in excerpt for term in terms):
            return True
    return False


def saved_pages(library, owner, terms, platforms):
    # Search fixed source fields only. User tags, private notes and group snapshots stay outside this path.
    mapping = {'notice':'official', 'official':'official', 'xhs':'xiaohongshu', 'wechat':'wechat', 'zhihu':'zhihu'}
    kinds = tuple(kind for kind, platform in mapping.items() if platform in platforms)
    if not kinds:
        return
    placeholders = ','.join('?' for _ in kinds)
    conditions = ['owner=?', 'active=1', f'kind IN ({placeholders})']
    params = [owner, *kinds]
    for term in terms.split()[:12]:
        conditions.append("""instr(lower(json_extract(snapshot,'$.title') || ' ' || json_extract(snapshot,'$.text')
            || ' ' || coalesce(json_extract(snapshot,'$.preview'),'')),?)>0""")
        params.append(term.casefold())
    with library.db() as db:
        rows=db.execute("""SELECT id,kind,json_extract(snapshot,'$.url') AS url,json_extract(snapshot,'$.title') AS title,
            substr(json_extract(snapshot,'$.text'),1,260) AS text,substr(json_extract(snapshot,'$.text'),1,12000) AS read_text,substr(json_extract(snapshot,'$.preview'),1,260) AS preview,
            (coalesce(json_extract(snapshot,'$.text_truncated'),0) OR length(json_extract(snapshot,'$.text'))>12000) AS text_truncated,
            json_extract(snapshot,'$.fetched_at') AS fetched,json_extract(snapshot,'$.warnings') AS warnings FROM information_items WHERE """+' AND '.join(conditions)
            +' ORDER BY updated_at DESC LIMIT 60',params).fetchall()
    for row in rows:
        p=mapping[row['kind']]
        if p not in platforms or not source_url(p,row['url']):
            continue
        if p == 'xiaohongshu' and not row['text']:
            continue
        try:
            fetched=int(datetime.fromisoformat(row['fetched'].replace('Z','+00:00')).timestamp())
        except (ValueError, OSError, OverflowError):
            continue
        user_supplied = any(warning in ('用户提供的正文','用户补充的正文','个人浏览器读取的正文') for warning in json.loads(row['warnings'] or '[]'))
        yield CachedSource(saved_item_id=row['id'],user_supplied_text=user_supplied,source=Source(platform=p,title=row['title'],url=row['url'],
            excerpt=row['text'] or row['preview'] or '',read_text=row['read_text'] if not user_supplied else '',text_truncated=bool(row['text_truncated']),read_status='readable' if row['text'] and not user_supplied else 'excerpt_only'),fetched_at=fetched)


def plan(path, owner, query, platforms, fresh, scoped, stores, *, explicit=False, include_source=None):
    found = {}
    terms = lookup_terms(query)
    lookup = ' '.join(terms)
    now=int(time.time())
    def covers(item):
        return not fresh and 0 <= now - item.fetched_at <= 86400 and covers_question(query, [item.source])

    with database(path) as db:
        estimates={p: max(1,round(ms/1000)) for p,ms in db.execute(
            'SELECT platform,avg(ms) FROM timings WHERE owner=? GROUP BY platform',(owner,)) if p in platforms}
        if not scoped and terms:
            rows=db.execute('SELECT platform,query,url,body,fetched FROM pages WHERE owner=? ORDER BY fetched DESC',(owner,))
            for p,term,url,body,fetched in rows:
                if p not in platforms or not source_url(p,url) or (include_source and not include_source(p,url)):
                    continue
                record = json.loads(body)
                if p != 'official':
                    # Older caches also stored invitation metadata for other sources.
                    record.pop('invitation', None)
                hit = Source.model_validate(record)
                if query != term and not all(word in compact(hit.title + ' ' + hit.excerpt) for word in terms):
                    continue
                found.setdefault(identity(p,hit.url),CachedSource(source=hit,fetched_at=fetched))
    if not scoped and terms and stores:
        tasks,notices,library=stores
        for item in (() if include_source else saved_pages(library,owner,lookup,platforms)):
            key = identity(item.source.platform,item.source.url)
            previous = found.get(key)
            if previous is None or previous.saved_item_id is None:
                # Link to the stored copy even when a newer web reading answers the question.
                if previous and covers(previous) and not covers(item):
                    found[key] = previous.model_copy(update={'saved_item_id': item.saved_item_id})
                else:
                    found[key] = item
        for p,kind in [('official','notice'),('xiaohongshu','xhs')]:
            if p not in platforms or (notices if kind == 'notice' else tasks) is None:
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
                source = Source(platform=p, title=snap.title, url=snap.url,
                                excerpt=hit.excerpt[:260], read_status='readable')
                item = CachedSource(source=source, fetched_at=fetched)
                if url not in found or (not found[url].saved_item_id and covers(item) and not covers(found[url])):
                    found[url] = item
    cached = sorted(found.values(), key=lambda item: not covers(item))[:30]
    covered = {item.source.platform for item in cached if covers(item)}
    if explicit or scoped:
        online = [p for p in platforms if p not in covered]
    else:
        online = [] if covered else list(platforms)
    return TopicPlan(cached=cached,online=online,
                     covered=[p for p in platforms if p in covered],estimates=estimates)
