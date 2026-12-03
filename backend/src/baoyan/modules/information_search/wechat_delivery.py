"""Personal delivery once a verified non-empty check has established the seen history."""
from importlib.util import find_spec
import json
import re
import time
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, candidate_url, selected_ids, university_accounts
from baoyan.web_sources import WebError


class DiscoveryInput(BaseModel):
    topic: str = Field(min_length=1, max_length=60)


class WechatInboxItem(BaseModel):
    id: int
    title: str
    label: str
    url: str
    excerpt: str
    found: int
    is_read: bool
    delivery: Literal['automatic', 'manual'] = 'automatic'
    collected_at: int | None = None


class CollectResult(BaseModel):
    added: bool


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS wechat_inbox(
        id INTEGER PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
        label TEXT NOT NULL,title TEXT NOT NULL,url TEXT NOT NULL,excerpt TEXT NOT NULL,
        found INTEGER NOT NULL,is_read INTEGER NOT NULL DEFAULT 0,UNIQUE(owner,source_key))""")
    db.execute("""CREATE TABLE IF NOT EXISTS wechat_inbox_backfills(
        inbox_id INTEGER PRIMARY KEY REFERENCES wechat_inbox(id) ON DELETE CASCADE,
        collected_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS wechat_delivery_cursors(
        follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE)""")

    db.execute("""CREATE TABLE IF NOT EXISTS wechat_delivery_permissions(
        follow_id TEXT PRIMARY KEY REFERENCES follows(id) ON DELETE CASCADE, owner TEXT NOT NULL)""")


def has_permission(db, owner, identifier):
    return bool(db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE owner=? AND follow_id=?',
                           (owner, identifier)).fetchone())


def personal_articles_exist(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_wechat_articles'").fetchone())


def publisher_bucket(target, criteria):
    publisher = criteria.get('publisher_id')
    if not publisher or target != 'biz:' + publisher:
        return None
    selected = publisher in selected_ids()
    campus = publisher in university_accounts()
    if selected and not campus:
        return 'selected'
    if campus and not selected and not criteria.get('selected_only'):
        return 'university'
    if not selected and not campus and criteria.get('unlisted_publisher') is True:
        return 'unverified'
    return None


def can_enable(row):
    if row['platform'] != 'wechat':
        return False
    try:
        criteria = json.loads(row['criteria'])
    except (ValueError, TypeError):
        return False
    if not isinstance(criteria, dict):
        return False
    if 'werss_biz' in criteria:
        from baoyan.modules.message_sources.werss import identity
        try:
            return row['target'] == 'biz:' + criteria['werss_biz'] and criteria.get('werss_id') == identity(criteria['werss_biz'])
        except (WebError, ValueError, TypeError):
            return False
    if not row['target'].startswith('biz:'):
        return row['target'] in UNIVERSITY_WECHAT_IDS
    try:
        return bool(publisher_bucket(row['target'], json.loads(row['criteria'])))
    except WebError:
        return False


def has_prior_baseline(db, identifier):
    # A publisher collector may have established a verified baseline before delivery was enabled.
    if not any(row[1] == 'verified_key' for row in db.execute('PRAGMA table_info(wechat_baselines)')):
        return False
    return db.execute("""SELECT 1 FROM wechat_baselines b JOIN follow_evidence e
        ON e.follow_id=b.follow_id AND e.source_key=b.verified_key
        WHERE b.follow_id=? AND b.verified_key<>''""", (identifier,)).fetchone() is not None


def carry_legacy_rating(db, owner, old_key, canonical_key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wechat_ratings'").fetchone():
        return
    rows = db.execute("""SELECT i.id, r.rating, r.revision FROM wechat_inbox i
        LEFT JOIN wechat_ratings r ON r.article=i.id WHERE i.owner=? AND i.source_key IN (?,?)
        ORDER BY i.source_key=? DESC""", (owner, old_key, canonical_key, canonical_key)).fetchall()
    if len(rows) == 2:
        canonical, old = rows
        if old['revision'] is not None and (canonical['revision'] is None or old['revision'] > canonical['revision']):
            db.execute("""INSERT OR REPLACE INTO wechat_ratings(article,rating,revision) VALUES(?,?,?)""",
                       (canonical['id'], old['rating'], old['revision']))


def same_short_url(stored, current, identity):
    if not candidate_url(stored) or urlsplit(stored).scheme != 'https' or urlsplit(stored).path != urlsplit(current).path:
        return False
    query = parse_qs(urlsplit(stored).query, keep_blank_values=True)
    return all(name not in query or query[name] == [part]
               for name, part in zip(('__biz','mid','idx'), identity, strict=True))


def normalize_provider_key(db, identifier, key, url, publisher):
    """Reconcile personal delivery using the same scoped provider proof as evidence."""
    row = db.execute('SELECT owner,target,criteria FROM follows WHERE id=?', (identifier,)).fetchone()
    if not publisher or not row or row['target'] != 'biz:' + publisher or json.loads(row['criteria']).get('werss_biz') != publisher:
        return
    identity = json.loads(key)
    if (not isinstance(identity,list) or len(identity)!=3 or identity[0]!=publisher
            or not all(isinstance(part,str) for part in identity)
            or not re.fullmatch(r'[0-9]{1,20}',identity[1]) or not re.fullmatch(r'[0-9]{1,4}',identity[2])
            or not re.fullmatch(r'/s/[A-Za-z0-9_-]+',urlsplit(url).path)
            or not same_short_url(url,url,identity)):
        return
    old = json.dumps(urlsplit(url).path)
    sources = db.execute("""SELECT f.target,e.url FROM follows f JOIN follow_evidence e ON e.follow_id=f.id
        WHERE f.owner=? AND f.platform='wechat' AND e.source_key IN (?,?)""", (row['owner'], old, key)).fetchall()
    unambiguous = sources and all(source['target'] == row['target'] and same_short_url(source['url'],url,identity)
                                for source in sources)
    for table, ratings in (('personal_wechat_articles','personal_wechat_ratings'), ('wechat_inbox','wechat_ratings')):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            continue
        previous = db.execute(f'SELECT * FROM {table} WHERE owner=? AND source_key=?', (row['owner'],old)).fetchone()
        if not previous or not same_short_url(previous['url'],url,identity):
            continue
        if table == 'personal_wechat_articles':
            if previous['target'] != row['target']:
                continue
        elif not unambiguous:
            continue
        current = db.execute(f'SELECT * FROM {table} WHERE owner=? AND source_key=?', (row['owner'],key)).fetchone()
        if current:
            if table == 'personal_wechat_articles' and current['target'] != row['target']:
                continue
            db.execute(f'UPDATE {table} SET is_read=max(is_read,?) WHERE id=?', (current['is_read'],previous['id']))
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (ratings,)).fetchone():
                db.execute(f"""INSERT INTO {ratings}(article,rating,revision)
                    SELECT ?,rating,revision FROM {ratings} WHERE article=?
                    ON CONFLICT(article) DO UPDATE SET rating=excluded.rating,revision=excluded.revision
                    WHERE excluded.revision>{ratings}.revision""", (previous['id'],current['id']))
            db.execute(f'DELETE FROM {table} WHERE id=?', (current['id'],))
        db.execute(f'UPDATE {table} SET source_key=? WHERE id=?', (key,previous['id']))
    if personal_articles_exist(db) and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wechat_inbox'").fetchone():
        db.execute("""UPDATE wechat_inbox SET is_read=1 WHERE owner=? AND source_key=?
            AND EXISTS(SELECT 1 FROM personal_wechat_articles WHERE owner=? AND source_key=? AND is_read=1)""",
                   (row['owner'],key,row['owner'],key))
        db.execute("""UPDATE personal_wechat_articles SET is_read=1 WHERE owner=? AND source_key=?
            AND EXISTS(SELECT 1 FROM wechat_inbox WHERE owner=? AND source_key=? AND is_read=1)""",
                   (row['owner'],key,row['owner'],key))


def normalize_key(db, follow, key, url):
    hit = follow.get('verified_articles', {}).get((key, url))
    if not hit or hit.read_status != 'readable' or hit.bucket not in ('university','selected'):
        return
    identity = hit._article_key
    publisher = hit.verified_publisher_id
    if (not isinstance(identity,tuple) or len(identity)!=3 or identity[0]!=publisher
            or not all(isinstance(part,str) for part in identity) or not re.fullmatch(r'[A-Za-z0-9_+/=-]{8,80}',publisher)
            or not re.fullmatch(r'[0-9]{1,20}',identity[1]) or not re.fullmatch(r'[0-9]{1,4}',identity[2])
            or not candidate_url(url) or not re.fullmatch(r'/s/[A-Za-z0-9_-]+',urlsplit(url).path)
            or not hit.follow_account or (hit.follow_account.startswith('biz:') and hit.follow_account != 'biz:'+publisher)
            or (not follow['target'].startswith('topic-discovery:') and follow['target'] not in (hit.follow_account,'biz:'+publisher))
            or not same_short_url(url,url,identity) or json.dumps(identity)!=key):
        return
    if hit._publisher_alias in UNIVERSITY_WECHAT_IDS or not hit.follow_account.startswith('biz:'):
        alias = hit.follow_account
        university = UNIVERSITY_WECHAT_IDS.get(alias)
        if (not university or hit.bucket != 'university' or hit._publisher_alias != alias
                or hit.evidence_url != university):
            return
        try:
            if publisher in selected_ids() or university_accounts().get(publisher,university) != university:
                return
        except WebError:
            return
        if not db.execute("""SELECT 1 FROM follows WHERE owner=? AND platform='wechat'
                AND target=? AND json_extract(criteria,'$.account')=?""",(follow['owner'],alias,alias)).fetchone():
            return
    if personal_articles_exist(db) and find_spec(__package__+'.wechat_preferences'):
        from . import wechat_preferences
        reconcile = getattr(wechat_preferences, 'reconcile_verified_short_link', None)
        if reconcile:
            reconcile(db, follow['owner'], hit)
    old = json.dumps(urlsplit(url).path)
    previous = db.execute('SELECT url FROM follow_evidence WHERE follow_id=? AND source_key=?',
                          (follow['id'],old)).fetchone()
    if not previous or not same_short_url(previous['url'],url,identity):
        return
    sources = db.execute("""SELECT f.target,e.url FROM follows f JOIN follow_evidence e ON e.follow_id=f.id
        WHERE f.owner=? AND f.platform='wechat' AND e.source_key=?""",(follow['owner'],old)).fetchall()
    inbox = db.execute('SELECT url FROM wechat_inbox WHERE owner=? AND source_key=?',(follow['owner'],old)).fetchone()
    merge_inbox = inbox and same_short_url(inbox['url'],url,identity) and all(
        source['target'] in (hit.follow_account,'biz:'+publisher) and same_short_url(source['url'],url,identity)
        for source in sources)
    if has_prior_baseline(db, follow['id']):
        db.execute('UPDATE wechat_baselines SET verified_key=? WHERE follow_id=? AND verified_key=?',
                   (key, follow['id'], old))
    for table, scope, value in (('follow_evidence','follow_id',follow['id']), ('wechat_inbox','owner',follow['owner'])):
        if table == 'wechat_inbox':
            if not merge_inbox:
                continue
            carry_legacy_rating(db, value, old, key)
            db.execute("""UPDATE wechat_inbox SET is_read=1 WHERE owner=? AND source_key=? AND EXISTS(
                SELECT 1 FROM wechat_inbox WHERE owner=? AND source_key=? AND is_read=1)""",
                       (value,key,value,old))
        db.execute(f'UPDATE OR IGNORE {table} SET source_key=? WHERE {scope}=? AND source_key=?', (key,value,old))
        db.execute(f'DELETE FROM {table} WHERE {scope}=? AND source_key=?', (value,old))


def record(db, follow, evidence, error, now):
    identifier = follow['id']
    if not follow['target'].startswith('topic-discovery:') and not has_permission(db, follow['owner'], identifier):
        return
    ready = db.execute('SELECT 1 FROM wechat_delivery_cursors WHERE follow_id=?', (identifier,)).fetchone()
    if not ready:
        ready = has_prior_baseline(db, identifier)
        if ready or (evidence and not error):
            db.execute('INSERT INTO wechat_delivery_cursors VALUES(?)', (identifier,))
    for key,title,url,excerpt in evidence:
        normalize_key(db, follow, key, url)
        if ready:
            db.execute("""INSERT OR IGNORE INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (
                    SELECT 1 FROM follow_evidence WHERE follow_id=? AND source_key=?)""",
                       (follow['owner'],key,follow['label'],title,url,excerpt,now,identifier,key))
            if personal_articles_exist(db) and key.startswith('['):
                db.execute("""UPDATE wechat_inbox SET is_read=1 WHERE owner=? AND source_key=? AND is_read=0
                    AND EXISTS(SELECT 1 FROM personal_wechat_articles WHERE owner=? AND source_key=? AND is_read=1)""",
                           (follow['owner'],key,follow['owner'],key))


def create_router(store, owner_dependency):
    router = APIRouter()

    @router.post('/wechat-discoveries', response_model=dict[str,str])
    def discover(payload: DiscoveryInput, owner: str = Depends(owner_dependency)):
        topic = ' '.join(payload.topic.split())
        if not topic:
            raise HTTPException(422, detail={'code':'FOLLOW_TARGET_INVALID'})
        identifier = store.add(owner, 'wechat', 'topic-discovery:' + topic, '公开发现 · ' + topic, {'topic':topic})
        if not identifier:
            raise HTTPException(409, detail={'code':'FOLLOW_LIMIT_REACHED'})
        return {'id':identifier}

    @router.post('/wechat-articles/{identifier}/inbox', response_model=CollectResult)
    def collect_article(identifier: int, owner: str = Depends(owner_dependency)):
        with store.database() as db:
            db.execute('BEGIN IMMEDIATE')
            article = None
            if personal_articles_exist(db):
                article = db.execute('SELECT * FROM personal_wechat_articles WHERE owner=? AND id=?',
                                     (owner, identifier)).fetchone()
            if article is None:
                raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})
            cursor = db.execute("""INSERT OR IGNORE INTO wechat_inbox
                (owner,source_key,label,title,url,excerpt,found,is_read)
                SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS (
                    SELECT 1 FROM wechat_inbox WHERE owner=? AND url=?)""",
                (owner, article['source_key'], article['label'], article['title'], article['url'],
                 article['excerpt'], int(time.time()), article['is_read'], owner, article['url']))
            if cursor.rowcount:
                db.execute('INSERT INTO wechat_inbox_backfills VALUES(?,?)', (cursor.lastrowid, article['found']))
            return CollectResult(added=bool(cursor.rowcount))

    @router.get('/wechat-inbox', response_model=list[WechatInboxItem])
    def inbox(unread: bool = False, owner: str = Depends(owner_dependency)):
        with store.database() as db:
            return [dict(row) for row in db.execute("""SELECT i.*, b.collected_at,
                CASE WHEN b.inbox_id IS NULL THEN 'automatic' ELSE 'manual' END AS delivery
                FROM wechat_inbox i LEFT JOIN wechat_inbox_backfills b ON b.inbox_id=i.id
                WHERE i.owner=? AND (?=0 OR i.is_read=0) ORDER BY i.found DESC,i.id DESC LIMIT 50""", (owner,unread))]

    @router.post('/wechat-inbox/{identifier}/read', status_code=204)
    def read(identifier: int, owner: str = Depends(owner_dependency)):
        with store.database() as db:
            if not db.execute('UPDATE wechat_inbox SET is_read=1 WHERE id=? AND owner=?', (identifier,owner)).rowcount:
                raise HTTPException(404, detail={'code':'FOLLOW_NOT_FOUND'})
            if personal_articles_exist(db):
                key = db.execute("SELECT source_key FROM wechat_inbox WHERE id=? AND owner=?", (identifier,owner)).fetchone()[0]
                if key.startswith('['):
                    db.execute("UPDATE personal_wechat_articles SET is_read=1 WHERE owner=? AND source_key=?", (owner,key))
                else:
                    from .wechat_preferences import sync_legacy_reads
                    sync_legacy_reads(db, owner, key)
    return router
