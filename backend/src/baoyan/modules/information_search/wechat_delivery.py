"""Personal delivery once a verified non-empty check has established the seen history."""
from importlib.util import find_spec
import json
import re
import unicodedata
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from baoyan.modules.message_sources.wechat import query_params
from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, candidate_url, selected_ids, university_accounts
from baoyan.web_sources import WebError
from .api import matches_follow_terms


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


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS wechat_inbox(
        id INTEGER PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
        label TEXT NOT NULL,title TEXT NOT NULL,url TEXT NOT NULL,excerpt TEXT NOT NULL,
        found INTEGER NOT NULL,is_read INTEGER NOT NULL DEFAULT 0,UNIQUE(owner,source_key))""")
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


def university_column(criteria, pages=None):
    """Bind a column-only choice to the single reviewed issuer and its exact listing."""
    from baoyan.modules.message_sources.wechat_search import publisher_public_pages

    publisher = criteria.get('publisher_id')
    name = criteria.get('name')
    if not publisher or not name or publisher_bucket('biz:' + publisher, criteria) != 'university':
        return None
    if pages is None:
        pages = publisher_public_pages().get(publisher)
    if not pages or len(pages) != 1:
        return None
    page = pages[0]
    if (page.get('public_only') is not True or not page.get('publisher_name')
            or unicodedata.normalize('NFC', page['publisher_name']) != unicodedata.normalize('NFC', name)
            or page['url'] != university_accounts().get(publisher)):
        return None
    return page['url']


def can_enable(row):
    if row['platform'] != 'wechat':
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
    query = query_params(urlsplit(stored).query, keep_blank_values=True)
    return all(name not in query or query[name] == [part]
               for name, part in zip(('__biz','mid','idx'), identity, strict=True))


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
        # An exact match in this subscription's verified history establishes
        # the cursor without re-reading (or re-delivering) the original.
        if ready or ((evidence or follow.get('matched_publisher_history')) and not error):
            db.execute('INSERT INTO wechat_delivery_cursors VALUES(?)', (identifier,))
    cutoff=None
    current_topics=[]
    if follow.get('public_publication_check'):
        saved=db.execute('SELECT criteria FROM follows WHERE owner=? AND id=?',(follow['owner'],identifier)).fetchone()
        if not saved:
            return
        current_topics=json.loads(saved['criteria']).get('publisher_topics',[])
        cutoff=follow['criteria'].get('follow_started_at')
        if not cutoff:
            # Legacy publisher subscriptions normally have a verified seed recorded at enrollment.
            cutoff=db.execute('SELECT MIN(found) FROM follow_evidence WHERE follow_id=?',(identifier,)).fetchone()[0]
        if cutoff is not None and evidence:
            ready=True
    for key,title,url,excerpt in evidence:
        normalize_key(db, follow, key, url)
        if follow.get('public_publication_check'):
            hit=follow.get('verified_articles',{}).get((key,url))
            if cutoff is None or hit is None or not hit._published_at or not cutoff < hit._published_at <= now:
                continue
            if current_topics and not matches_follow_terms(current_topics, hit.title, hit._read_text):
                continue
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
        return {'id':identifier}

    @router.get('/wechat-inbox', response_model=list[WechatInboxItem])
    def inbox(unread: bool = False, owner: str = Depends(owner_dependency)):
        with store.database() as db:
            return [dict(row) for row in db.execute("""SELECT * FROM wechat_inbox WHERE owner=?
                AND (?=0 OR is_read=0) ORDER BY found DESC,id DESC LIMIT 50""", (owner,unread))]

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
