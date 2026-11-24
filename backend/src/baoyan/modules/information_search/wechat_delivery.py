"""Personal delivery once a verified non-empty check has established the seen history."""
import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from baoyan.modules.message_sources.wechat_search import selected_ids, university_accounts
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
    return None


def can_enable(row):
    if row['platform'] != 'wechat' or not row['target'].startswith('biz:'):
        return True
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


def normalize_key(db, follow, key, url):
    path = urlsplit(url).path
    if not (key.startswith('[') and path.startswith('/s/')):
        return
    old = json.dumps(path)
    if has_prior_baseline(db, follow['id']):
        db.execute('UPDATE wechat_baselines SET verified_key=? WHERE follow_id=? AND verified_key=?',
                   (key, follow['id'], old))
    for table, scope, value in (('follow_evidence','follow_id',follow['id']), ('wechat_inbox','owner',follow['owner'])):
        if table == 'wechat_inbox':
            carry_legacy_rating(db, value, old, key)
            db.execute("""UPDATE wechat_inbox SET is_read=1 WHERE owner=? AND source_key=? AND EXISTS(
                SELECT 1 FROM wechat_inbox WHERE owner=? AND source_key=? AND is_read=1)""",
                       (value,key,value,old))
        db.execute(f'UPDATE OR IGNORE {table} SET source_key=? WHERE {scope}=? AND source_key=?', (key,value,old))
        db.execute(f'DELETE FROM {table} WHERE {scope}=? AND source_key=?', (value,old))


def record(db, follow, evidence, error, now):
    identifier = follow['id']
    if follow['target'].startswith('biz:') and not has_permission(db, follow['owner'], identifier):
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
            if personal_articles_exist(db):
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
        identifier = store.add(owner, 'wechat', 'discovery:' + topic, '公开发现 · ' + topic, {'topic':topic})
        if not identifier:
            raise HTTPException(409, detail={'code':'FOLLOW_LIMIT_REACHED'})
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
                db.execute("""UPDATE personal_wechat_articles SET is_read=1 WHERE owner=? AND source_key=(
                    SELECT source_key FROM wechat_inbox WHERE id=? AND owner=?)""",(owner,identifier,owner))
    return router
