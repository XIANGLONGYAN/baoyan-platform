"""Owner-submitted desktop article metadata, without network/body collection."""
import json
import re
import time
from urllib.parse import urlsplit, unquote, urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from baoyan.web_sources import WebError
from baoyan.modules.message_sources.werss import identity
from . import wechat_delivery


class DesktopLink(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(min_length=1, max_length=2000)


class DesktopBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    follow_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    articles: list[DesktopLink] = Field(min_length=1,max_length=50)


class DesktopReceipt(BaseModel):
    evidence_added: int
    inbox_added: int
    baseline_established: bool
    provenance: str = 'desktop_user_metadata'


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


def receive(store, owner, payload):
    articles = []
    for item in payload.articles:
        publisher,key,url = canonical_article(item.url)
        if not item.title.strip():
            raise ValueError('DESKTOP_LINK_INVALID')
        articles.append((publisher,key,item.title.strip(),url))
    with store.database() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM follows WHERE owner=? AND id=? AND platform='wechat'",
                         (owner,payload.follow_id)).fetchone()
        if not row:
            raise LookupError('FOLLOW_NOT_FOUND')
        follow = dict(row,criteria=json.loads(row['criteria']))
        expected = follow['criteria'].get('werss_biz') or follow['criteria'].get('publisher_id')
        if not expected or any(expected != publisher for publisher,_,_,_ in articles) or follow['target'] != 'biz:' + expected:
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
        now = int(time.time())
        first_desktop_batch = not db.execute('SELECT 1 FROM wechat_desktop_receipts WHERE owner=? AND follow_id=?',
                                             (owner,follow['id'])).fetchone()
        before_inbox = db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',(owner,)).fetchone()[0]
        evidence = [(key,title,url,'') for _,key,title,url in articles]
        added = 0

        def save_evidence():
            count = 0
            for key,title,url,excerpt in evidence:
                count += db.execute("""INSERT OR IGNORE INTO follow_evidence
                    (follow_id,source_key,title,url,excerpt,found) VALUES(?,?,?,?,?,?)""",
                                    (follow['id'],key,title,url,excerpt,now)).rowcount
            return count

        # Establish this desktop source's entire initial visible batch as seen,
        # even when another collector already established a delivery cursor.
        if first_desktop_batch:
            added = save_evidence()
        wechat_delivery.record(db,follow,evidence,None,now)
        if not first_desktop_batch:
            added = save_evidence()
        for key,title,url,excerpt in evidence:
            db.execute("INSERT OR IGNORE INTO wechat_desktop_receipts VALUES(?,?,?,?,'desktop_user_metadata')",
                       (owner,follow['id'],key,now))
            db.execute("""INSERT OR IGNORE INTO personal_wechat_articles
                (owner,source_key,target,label,title,url,excerpt,found) VALUES(?,?,?,?,?,?,?,?)""",
                       (owner,key,follow['target'],follow['label'],title,url,excerpt,now))
        preferences.import_read_state(db,owner)
        after_inbox = db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',(owner,)).fetchone()[0]
        return dict(evidence_added=added,inbox_added=after_inbox-before_inbox,
                    baseline_established=first_desktop_batch)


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

    return router
