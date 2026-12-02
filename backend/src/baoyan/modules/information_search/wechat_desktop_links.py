"""Owner-submitted desktop article metadata, without network/body collection."""
import json
import re
import time
from contextlib import nullcontext
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, unquote, urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from baoyan.web_sources import WebError
from baoyan.modules.message_sources.werss import identity
from . import wechat_delivery


class DesktopLink(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(min_length=1, max_length=2000)
    published_at: StrictInt | None = Field(
        default=None, ge=0,
        description='UTC Unix seconds from the desktop publication header; absent or unclear time is never auto-notified.',
    )


class DesktopBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    follow_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    articles: list[DesktopLink] = Field(min_length=1,max_length=50)


class DesktopReceipt(BaseModel):
    evidence_added: int
    inbox_added: int
    baseline_established: bool
    provenance: str = 'desktop_user_metadata'


class DesktopSource(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_id: str = Field(pattern=r'^gh_[0-9a-f]{12}$')
    publisher_name: str = Field(min_length=1,max_length=100)
    enable: StrictBool = False
    articles: list[DesktopLink] = Field(min_length=1,max_length=50)


class DesktopSourceReceipt(DesktopReceipt):
    id: str


def canonical_article(url):
    """Allow only an explicit canonical identity and its public article signature."""
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'mp.weixin.qq.com'
            or parsed.path != '/s' or parsed.fragment or any(c.isspace() for c in url)):
        raise ValueError('DESKTOP_LINK_INVALID')
    fields = {}
    for pair in parsed.query.split('&'):
        key, separator, value = pair.partition('=')
        key, value = unquote(key), unquote(value)
        if not separator or key not in {'__biz','mid','idx','sn'} or key in fields:
            raise ValueError('DESKTOP_LINK_INVALID')
        fields[key] = value
    if set(fields) != {'__biz','mid','idx','sn'}:
        raise ValueError('DESKTOP_LINK_INVALID')
    identity(fields['__biz'])
    if (not re.fullmatch(r'[0-9]{1,20}',fields['mid'])
            or not re.fullmatch(r'[0-9]{1,4}',fields['idx'])
            or not re.fullmatch(r'[A-Fa-f0-9]{32}',fields['sn'])):
        raise ValueError('DESKTOP_LINK_INVALID')
    key = json.dumps([fields['__biz'],fields['mid'],fields['idx']])
    return fields['__biz'], key, 'https://mp.weixin.qq.com/s?' + urlencode(fields)


def receive(store, owner, payload, *, _db=None):
    articles = []
    now = int(time.time())
    for item in payload.articles:
        publisher,key,url = canonical_article(item.url)
        if not item.title.strip():
            raise ValueError('DESKTOP_LINK_INVALID')
        if item.published_at is not None and item.published_at > now:
            raise ValueError('DESKTOP_PUBLISHED_AT_FUTURE')
        articles.append((publisher,key,item.title.strip(),url,item.published_at))
    with (nullcontext(_db) if _db is not None else store.database()) as db:
        if _db is None:
            db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM follows WHERE owner=? AND id=? AND platform='wechat'",
                         (owner,payload.follow_id)).fetchone()
        if not row:
            raise LookupError('FOLLOW_NOT_FOUND')
        follow = dict(row,criteria=json.loads(row['criteria']))
        expected = follow['criteria'].get('werss_biz') or follow['criteria'].get('publisher_id')
        if not expected or any(expected != publisher for publisher,_,_,_,_ in articles) or follow['target'] != 'biz:' + expected:
            raise ValueError('DESKTOP_PUBLISHER_MISMATCH')
        if not follow['enabled'] or not wechat_delivery.has_permission(db,owner,follow['id']):
            raise PermissionError('FOLLOW_UPDATES_NOT_ENABLED')
        db.execute("""CREATE TABLE IF NOT EXISTS wechat_desktop_receipts(
            owner TEXT NOT NULL,follow_id TEXT NOT NULL REFERENCES follows(id) ON DELETE CASCADE,
            source_key TEXT NOT NULL,received INTEGER NOT NULL,
            provenance TEXT NOT NULL CHECK(provenance='desktop_user_metadata'),
            PRIMARY KEY(owner,follow_id,source_key))""")
        from . import wechat_preferences as preferences
        preferences.init(db)
        first_desktop_batch = not db.execute('SELECT 1 FROM wechat_desktop_receipts WHERE owner=? AND follow_id=?',
                                             (owner,follow['id'])).fetchone()
        db.execute("""CREATE TABLE IF NOT EXISTS wechat_desktop_baselines(
            owner TEXT NOT NULL,follow_id TEXT NOT NULL REFERENCES follows(id) ON DELETE CASCADE,
            baseline_at INTEGER NOT NULL,PRIMARY KEY(owner,follow_id))""")
        # Seed old installations once from their first desktop receipt, never from a later scan.
        db.execute("""INSERT OR IGNORE INTO wechat_desktop_baselines(owner,follow_id,baseline_at)
            SELECT ?,?,COALESCE(MIN(received),?) FROM wechat_desktop_receipts WHERE owner=? AND follow_id=?""",
                   (owner,follow['id'],now,owner,follow['id']))
        baseline_at = db.execute('SELECT baseline_at FROM wechat_desktop_baselines WHERE owner=? AND follow_id=?',
                                 (owner,follow['id'])).fetchone()[0]
        before_inbox = db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',(owner,)).fetchone()[0]
        evidence = [(key,title,url,'') for _,key,title,url,_ in articles]
        silent_keys = {key for _,key,_,_,published in articles
                       if published is None or published <= baseline_at}
        eligible = [item for item in evidence if item[0] not in silent_keys]
        def save_evidence(items):
            count = 0
            for key,title,url,excerpt in items:
                count += db.execute("""INSERT OR IGNORE INTO follow_evidence
                    (follow_id,source_key,title,url,excerpt,found) VALUES(?,?,?,?,?,?)""",
                                    (follow['id'],key,title,url,excerpt,now)).rowcount
            return count

        # Unknown or historical metadata is permanently seen without notification;
        # adding a timestamp on a later scan must not promote that article.
        silent = evidence if first_desktop_batch else [item for item in evidence if item[0] in silent_keys]
        added = save_evidence(silent)
        wechat_delivery.record(db,follow,evidence if first_desktop_batch else eligible,None,now)
        added += save_evidence(eligible if not first_desktop_batch else [])
        for key,title,url,excerpt in evidence:
            db.execute("INSERT OR IGNORE INTO wechat_desktop_receipts VALUES(?,?,?,?,'desktop_user_metadata')",
                       (owner,follow['id'],key,now))
            db.execute("""INSERT OR IGNORE INTO personal_wechat_articles
                (owner,source_key,target,label,title,url,excerpt,found) VALUES(?,?,?,?,?,?,?,?)""",
                       (owner,key,follow['target'],follow['label'],title,url,excerpt,now))
        preferences.import_read_state(db,owner)
        if follow['criteria'].get('collector') == 'desktop':
            local = datetime.fromtimestamp(now,timezone(timedelta(hours=8)))
            noon = local.replace(hour=12,minute=0,second=0,microsecond=0)
            if noon <= local:
                noon += timedelta(days=1)
            db.execute('UPDATE follows SET last_checked=?,due=?,error=NULL WHERE owner=? AND id=?',
                       (now,int(noon.timestamp()),owner,follow['id']))
        after_inbox = db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',(owner,)).fetchone()[0]
        return dict(evidence_added=added,inbox_added=after_inbox-before_inbox,
                    baseline_established=first_desktop_batch)


def register_source(store, owner, payload):
    publishers = {canonical_article(item.url)[0] for item in payload.articles}
    if len(publishers) != 1 or not payload.publisher_name.strip():
        raise ValueError('DESKTOP_PUBLISHER_MISMATCH')
    publisher = publishers.pop()
    with store.database() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE IF NOT EXISTS wechat_desktop_profiles(
            owner TEXT NOT NULL,profile_id TEXT NOT NULL,biz TEXT NOT NULL,
            PRIMARY KEY(owner,profile_id),UNIQUE(owner,biz))""")
        bindings = db.execute('SELECT profile_id,biz FROM wechat_desktop_profiles WHERE owner=? AND (profile_id=? OR biz=?)',
                              (owner,payload.profile_id,publisher)).fetchall()
        if any(row['profile_id'] != payload.profile_id or row['biz'] != publisher for row in bindings):
            raise ValueError('DESKTOP_PROFILE_CONFLICT')
        existing = db.execute("SELECT id FROM follows WHERE owner=? AND platform='wechat' AND target=?",
                              (owner,'biz:'+publisher)).fetchone()
        if existing:
            identifier = existing['id']
        else:
            if not payload.enable:
                raise PermissionError('FOLLOW_UPDATES_NOT_ENABLED')
            identifier = store._add_provider(db,owner,publisher,payload.publisher_name.strip(),identity(publisher))
            if not identifier:
                raise PermissionError('FOLLOW_LIMIT_REACHED')
            criteria = {'werss_biz':publisher,'werss_id':identity(publisher),
                        'collector':'desktop','desktop_profile_id':payload.profile_id}
            db.execute('UPDATE follows SET criteria=? WHERE owner=? AND id=?',
                       (json.dumps(criteria),owner,identifier))
        # Receive checks the existing owner's enable/permission state without restoring it.
        result = receive(store,owner,DesktopBatch(follow_id=identifier,articles=payload.articles),_db=db)
        db.execute('INSERT OR IGNORE INTO wechat_desktop_profiles VALUES(?,?,?)',
                   (owner,payload.profile_id,publisher))
        return dict(id=identifier,**result)


def create_router(store, owner_dependency):
    router = APIRouter()

    @router.post('/wechat-desktop-links', response_model=DesktopReceipt)
    def submit(payload: DesktopBatch, owner: str = Depends(owner_dependency)):
        try:
            return receive(store,owner,payload)
        except LookupError:
            raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'}) from None
        except PermissionError:
            raise HTTPException(409,detail={'code':'FOLLOW_UPDATES_NOT_ENABLED'}) from None
        except (ValueError,WebError) as error:
            code = str(error) if not isinstance(error,WebError) else 'DESKTOP_LINK_INVALID'
            raise HTTPException(422,detail={'code':code}) from None

    @router.post('/wechat-desktop-sources', response_model=DesktopSourceReceipt)
    def register(payload: DesktopSource, owner: str = Depends(owner_dependency)):
        try:
            return register_source(store,owner,payload)
        except PermissionError as error:
            raise HTTPException(409,detail={'code':str(error)}) from None
        except LookupError:
            raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'}) from None
        except (ValueError,WebError) as error:
            code = str(error) if not isinstance(error,WebError) else 'DESKTOP_LINK_INVALID'
            raise HTTPException(422,detail={'code':code}) from None

    return router
