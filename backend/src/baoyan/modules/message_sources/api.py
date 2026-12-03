"""Cookie-owned bridge to PR40. Never changes the process-wide MCP identity."""
import hashlib
import importlib.util
import json
from typing import Literal

from pathlib import Path as FilePath
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from baoyan.web_sources import WebError

from .inbox import database, deliver_wechat, subscribe
from .wechat import article_url
from .wechat_search import WeChatResults, search_wechat

WECHAT_TEXT_EVENT_PREFIX = 'wechat-text:'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Subscription(Input):
    source: str = Field(min_length=1, max_length=200)
    keywords: list[str] = Field(min_length=1, max_length=20)


class SubscriptionStatus(Subscription):
    enabled: bool = True


class Sources(Input):
    available: list[str]
    subscriptions: list[SubscriptionStatus]
    article_available: bool


class TextImport(Input):
    text: str = Field(min_length=1, max_length=50000)
    url: str = Field(default='', max_length=3000)


class ArticleImport(Input):
    url: str = Field(min_length=1, max_length=3000)


class WeChatQuery(Input):
    query: str = Field(min_length=1, max_length=96)


class Imported(Input):
    reason: Literal["no_subscription", "paused", "no_match", "duplicate"] | None = None
    created: int
    title: str = ''
    text: str = ''
    url: str = ''
    deadline_excerpts: list[str] = Field(default_factory=list)
    provenance: Literal['user_text', 'article']


class Alert(Input):
    id: int
    source: str
    event: str
    content: str
    created: str
    read_at: str | None
    url: str = ''
    provenance: Literal['user_text', 'article']


class Alerts(Input):
    items: list[Alert]
    total: int
    unread: int
    offset: int
    limit: int


def alert_from_row(row):
    url = ''
    if row['source'] != 'wechat':
        raise ValueError('Unsupported alert source')
    event = row['event']
    provenance = 'user_text'
    user_linked = event.startswith(WECHAT_TEXT_EVENT_PREFIX)
    candidate = event.removeprefix(WECHAT_TEXT_EVENT_PREFIX).partition(':')[2] if user_linked else event
    try:
        url = article_url(candidate)
    except ValueError:
        pass  # Text-only imports use a hash as the event identifier.
    else:
        if not user_linked:
            provenance = 'article'
    return Alert(**dict(row), url=url, provenance=provenance)

def create_router(path, owner_dependency, *, follow_path=None):
    router = APIRouter(prefix='/web-api/information-messages', tags=['information-messages'])

    @router.get('/sources', response_model=Sources)
    def sources(owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN')
            available = ["wechat"]
            rows = db.execute("""SELECT s.source, s.keywords, p.owner IS NULL AS enabled
                FROM subscriptions s LEFT JOIN paused_subscriptions p ON p.owner=s.owner AND p.source=s.source
                WHERE s.owner=?""", (owner,))
            subscriptions = [SubscriptionStatus(source=row['source'], keywords=json.loads(row['keywords']),
                             enabled=bool(row['enabled'])) for row in rows if row['source'] in available]
        return Sources(available=available, subscriptions=subscriptions,
                       article_available=importlib.util.find_spec('bs4') is not None)

    @router.put('/subscriptions', response_model=Sources)
    def save(payload: Subscription, owner: str = Depends(owner_dependency)):
        if any(not w.strip() or len(w.strip()) > 80 for w in payload.keywords):
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'})
        try:
            subscribe(owner, payload.source, payload.keywords, path=path)
        except ValueError:
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'}) from None
        return sources(owner)

    @router.delete('/subscriptions', status_code=204)
    def remove(source: str = Query(min_length=1, max_length=200), owner: str = Depends(owner_dependency)):
        if source != 'wechat':
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'})
        with database(path) as db:
            db.execute('DELETE FROM subscriptions WHERE owner=? AND source=?', (owner, source))
            db.execute('DELETE FROM paused_subscriptions WHERE owner=? AND source=?', (owner, source))

    @router.post('/imports/text', response_model=Imported)
    def import_text(payload: TextImport, owner: str = Depends(owner_dependency)):
        try:
            url = article_url(payload.url) if payload.url else ''
        except ValueError:
            raise HTTPException(422, detail={'code': 'MESSAGE_ARTICLE_URL_INVALID'}) from None
        digest = hashlib.sha256(payload.text.encode()).hexdigest()
        event = WECHAT_TEXT_EVENT_PREFIX + digest + ':' + url if url else digest
        created, reason = deliver_wechat(event, payload.text, owner, path=path)
        return Imported(created=created, reason=reason, text=payload.text, url=url, provenance='user_text')

    @router.post('/imports/article', response_model=Imported)
    def import_article(payload: ArticleImport, owner: str = Depends(owner_dependency)):
        from .wechat import read_article
        try:
            result = read_article(payload.url)
        except WebError as error:
            if error.code == 'VERIFICATION_REQUIRED':
                raise HTTPException(422, detail={'code': error.code}) from None
            raise HTTPException(502, detail={'code': 'MESSAGE_ARTICLE_UNREADABLE'}) from None
        except ValueError as error:
            raise HTTPException(422, detail={'code': str(error) if str(error).startswith('MESSAGE_') else 'MESSAGE_ARTICLE_UNREADABLE'}) from None
        except Exception:
            raise HTTPException(502, detail={'code': 'MESSAGE_ARTICLE_UNREADABLE'}) from None
        count, reason = deliver_wechat(result['url'], result['title']+'\n'+result['text'], owner, path=path)
        return Imported(created=count, reason=reason, provenance='article', **result)

    @router.post('/wechat/search', response_model=WeChatResults)
    async def search(payload: WeChatQuery, owner: str = Depends(owner_dependency)):
        try:
            from baoyan.modules.information_search import wechat_preferences as preferences
            store = preferences.PersonalStore(follow_path if follow_path is not None else FilePath(path).with_name('information-follows.sqlite3'))
            from baoyan.modules.information_search import wechat_search_cache as cache
            from baoyan.modules.information_search.follows import Store
            scheduling = Store(store.path)
            with store.database() as db:
                row = db.execute('SELECT revision FROM wechat_profiles WHERE owner=?', (owner,)).fetchone()
            operation = 'article:' + str(row['revision'] if row else 0)
            cached = cache.read(scheduling, owner, operation, payload.query)
            if cached is not None:
                return WeChatResults.model_validate(cached)
            with cache.lease(scheduling, owner, operation, payload.query):
                cached = cache.read(scheduling, owner, operation, payload.query)
                if cached is not None:
                    return WeChatResults.model_validate(cached)
                cache.guard(scheduling)
                profile = await preferences.refresh(store, owner)
                cache.guard(scheduling)
                result = await search_wechat(profile.query(payload.query))
                result.items.sort(key=lambda hit: profile.relevance(hit, payload.query), reverse=True)
                matching = [hit for hit in result.items if any(term in (hit.publisher + ' ' + hit.title
                            + ' ' + (hit.excerpt or '') + ' ' + (hit.follow_account or ''))
                            for term in payload.query.split())]
                with store.database() as db:
                    preferences.remember_articles(db, owner, result.items)
                    preferences.remember_hits(db, owner, matching, '与本次检索「' + payload.query + '」相关')
                cache.write(scheduling, owner, operation, payload.query, result.model_dump(mode='json'))
                return result
        except WebError as error:
            if error.code == 'WERSS_RATE_LIMITED':
                cache.mark_limited(scheduling)
            status = 503 if error.code in {'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'MODEL_QUOTA_OR_AUTH', 'WERSS_RATE_LIMITED'} else 502
            raise HTTPException(status, detail={'code': error.code}) from None

    @router.get('/alerts', response_model=Alerts)
    def alerts(owner: str = Depends(owner_dependency), offset: int = Query(default=0, ge=0, le=100000),
               limit: int = Query(default=20, ge=1, le=100), unread_only: bool = False):
        with database(path) as db:
            db.execute('BEGIN')
            where = "a.owner=? AND a.source='wechat'"
            values = [owner]
            join = ' FROM alerts a LEFT JOIN alert_reads r ON a.id=r.alert_id AND a.owner=r.owner WHERE '
            unread = db.execute('SELECT count(*)'+join+where+' AND r.read_at IS NULL', values).fetchone()[0]
            if unread_only:
                where += ' AND r.read_at IS NULL'
            total = db.execute('SELECT count(*)'+join+where, values).fetchone()[0]
            rows = db.execute('SELECT a.id,a.source,a.event,a.content,a.created,r.read_at'+join+where+' ORDER BY a.id DESC LIMIT ? OFFSET ?',
                              [*values, limit, offset]).fetchall()
        return Alerts(items=[alert_from_row(row) for row in rows], total=total, unread=unread, offset=offset, limit=limit)

    @router.get('/alerts/{identifier}', response_model=Alert)
    def alert(identifier: int = Path(ge=1, le=2**63 - 1), owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN')
            row = db.execute(
                'SELECT a.id,a.source,a.event,a.content,a.created,r.read_at FROM alerts a '
                'LEFT JOIN alert_reads r ON a.id=r.alert_id AND a.owner=r.owner WHERE a.id=? AND a.owner=?',
                (identifier, owner),
            ).fetchone()
        if not row or row['source'] != 'wechat':
            raise HTTPException(404, detail={'code': 'MESSAGE_NOT_FOUND'})
        return alert_from_row(row)

    @router.post('/alerts/{identifier}/read', status_code=204)
    def mark_read(identifier: int = Path(ge=1, le=2**63 - 1), owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT source FROM alerts WHERE id=? AND owner=?', (identifier, owner)).fetchone()
            if not row or row['source'] != 'wechat':
                raise HTTPException(404, detail={'code': 'MESSAGE_NOT_FOUND'})
            db.execute('INSERT OR IGNORE INTO alert_reads(owner,alert_id) VALUES(?,?)', (owner, identifier))

    return router
