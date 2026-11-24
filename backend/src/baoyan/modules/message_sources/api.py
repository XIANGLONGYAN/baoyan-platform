"""Cookie-owned bridge to PR40. Never changes the process-wide MCP identity."""
import hashlib
import importlib.util
import json
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from baoyan.web_sources import WebError

from . import qq_subscriptions as qq_subs
from .bindings import BindingError, begin_challenge, connection_details, set_binding_state
from .inbox import allowed, database, deliver, subscribe
from .wechat import article_url
from .wechat_search import WeChatResults, search_wechat

WECHAT_TEXT_EVENT_PREFIX = 'wechat-text:'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Subscription(Input):
    source: str = Field(min_length=1, max_length=200)
    keywords: list[str] = Field(min_length=1, max_length=20)


class SubscriptionInput(Subscription):
    pause_new: bool = False


class SubscriptionStatus(Subscription):
    enabled: bool = True


class QQMonitoring(Input):
    source: str = Field(min_length=1, max_length=200)
    enabled: bool


class Sources(Input):
    available: list[str]
    subscriptions: list[SubscriptionStatus]
    article_available: bool
    qq_callback_configured: bool


class TextImport(Input):
    text: str = Field(min_length=1, max_length=50000)
    url: str = Field(default='', max_length=3000)


class ArticleImport(Input):
    url: str = Field(min_length=1, max_length=3000)


class WeChatQuery(Input):
    query: str = Field(min_length=1, max_length=96)


class Imported(Input):
    created: int
    title: str = ''
    text: str = ''
    url: str = ''
    deadline_excerpts: list[str] = Field(default_factory=list)
    provenance: Literal['user_text', 'article']


class Alert(Input):
    target_match: str = ''
    id: int
    source: str
    event: str
    content: str
    created: str
    read_at: str | None
    url: str = ''
    provenance: Literal['user_text', 'article', 'qq_group']


class Alerts(Input):
    items: list[Alert]
    total: int
    unread: int
    offset: int
    limit: int


def alert_from_row(row):
    url = ''
    provenance = 'qq_group'
    if row['source'] == 'wechat':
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

class QQPending(Input):
    kind: Literal['bind', 'test']
    expires_at: int
    failure: Literal['role_unavailable', 'administrator_required', 'different_administrator'] | None


Word = Annotated[str, Field(min_length=1, max_length=80)]
GroupNumber = Annotated[str, Field(pattern=r'^[1-9][0-9]{4,11}$')]


class QQNumber(Input):
    number: GroupNumber


class QQRequested(QQNumber):
    failure: Literal['role_unavailable', 'administrator_required'] | None
    code: str | None


class QQRules(Input):
    mode: Literal['default', 'custom']
    includes: list[Word] = Field(default_factory=list, max_length=20)
    excludes: list[Word] = Field(default_factory=list, max_length=20)
    targets: list[Word] = Field(default_factory=list, max_length=20)


class QQGroup(Input):
    full_state: Literal['mentions_only', 'awaiting_event', 'verified']
    monitoring: bool
    rules: QQRules | None
    code: str
    label: str
    state: Literal['unbound', 'active', 'paused', 'departed']
    last_test_at: int | None
    pending: QQPending | None


class QQConnections(Input):
    requests: list[QQRequested]
    enabled: bool
    card_url: str
    groups: list[QQGroup]


class QQChallengeRequest(Input):
    kind: Literal['bind', 'test']


class QQChallenge(Input):
    command: str
    expires_at: int


class QQState(Input):
    state: Literal['active', 'paused', 'unbound']


def binding_http_error(error):
    code = str(error)
    status = {'QQ_GROUP_UNKNOWN': 404, 'QQ_BINDING_CONFIGURATION': 503, 'QQ_BINDING_UNAVAILABLE': 503}
    return HTTPException(status.get(code, 409), detail={'code': code})


def create_router(path, owner_dependency):
    router = APIRouter(prefix='/web-api/information-messages', tags=['information-messages'])

    def sources_for(owner, *, db=None):
        try:
            return sorted(allowed(owner, path=path, db=db))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(503, detail={'code': 'MESSAGE_SOURCE_CONFIGURATION'}) from None

    @router.get('/qq/connections', response_model=QQConnections)
    def qq_connections(owner: str = Depends(owner_dependency)):
        try:
            return connection_details(path, owner)
        except BindingError as error:
            raise binding_http_error(error) from None

    @router.post('/qq/group-requests', response_model=QQConnections)
    def add_group(payload: QQNumber, owner: str = Depends(owner_dependency)):
        qq_subs.add_request(path, owner, payload.number)
        return qq_connections(owner)

    @router.delete('/qq/group-requests/{number}', status_code=204)
    def cancel_group(number: GroupNumber, owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('DELETE FROM qq_requests WHERE owner=? AND number=?', (owner, number))

    @router.post('/qq/group-requests/{number}/challenge', response_model=QQChallenge)
    def group_handoff(number: GroupNumber, owner: str = Depends(owner_dependency)):
        try:
            return qq_subs.issue_handoff(path, owner, number)
        except BindingError as error:
            raise binding_http_error(error) from None

    @router.put('/qq/connections/{code}/rules', response_model=QQConnections)
    def save_qq_rules(code: str, payload: QQRules, owner: str = Depends(owner_dependency)):
        if payload.mode == 'custom' and not payload.includes:
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'})
        try:
            qq_subs.save_rules(path, owner, code, payload)
            return qq_connections(owner)
        except BindingError as error:
            raise binding_http_error(error) from None

    @router.post('/qq/connections/{code}/challenge', response_model=QQChallenge)
    def qq_challenge(code: str, payload: QQChallengeRequest, owner: str = Depends(owner_dependency)):
        try:
            return begin_challenge(path, owner, code, payload.kind)
        except BindingError as error:
            raise binding_http_error(error) from None

    @router.put('/qq/connections/{code}', response_model=QQConnections)
    def qq_state(code: str, payload: QQState, owner: str = Depends(owner_dependency)):
        try:
            set_binding_state(path, owner, code, payload.state)
            return connection_details(path, owner)
        except BindingError as error:
            raise binding_http_error(error) from None

    @router.get('/sources', response_model=Sources)
    def sources(owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN')
            available = sources_for(owner, db=db)
            rows = db.execute("""SELECT s.source, s.keywords, p.owner IS NULL AS enabled
                FROM subscriptions s LEFT JOIN paused_subscriptions p ON p.owner=s.owner AND p.source=s.source
                WHERE s.owner=?""", (owner,))
            subscriptions = [SubscriptionStatus(source=row['source'], keywords=json.loads(row['keywords']),
                             enabled=bool(row['enabled'])) for row in rows if row['source'] in available]
        return Sources(available=available, subscriptions=subscriptions,
                       article_available=importlib.util.find_spec('bs4') is not None,
                       qq_callback_configured=bool(os.environ.get('BAOYAN_QQ_APP_ID') and os.environ.get('BAOYAN_QQ_SECRET')))

    @router.put('/subscriptions', response_model=Sources)
    def save(payload: SubscriptionInput, owner: str = Depends(owner_dependency)):
        if any(not w.strip() or len(w.strip()) > 80 for w in payload.keywords):
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'})
        sources_for(owner)
        try:
            subscribe(owner, payload.source, payload.keywords, path=path, pause_new=payload.pause_new)
        except ValueError:
            raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'}) from None
        return sources(owner)

    @router.put('/qq-monitoring', response_model=Sources)
    def set_qq_monitoring(payload: QQMonitoring, owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN IMMEDIATE')
            if not payload.source.startswith('qq:') or payload.source not in sources_for(owner, db=db):
                raise HTTPException(422, detail={'code': 'MESSAGE_SUBSCRIPTION_INVALID'})
            fields = (owner, payload.source)
            if db.execute('SELECT 1 FROM subscriptions WHERE owner=? AND source=?', fields).fetchone() is None:
                raise HTTPException(409, detail={'code': 'MESSAGE_SUBSCRIPTION_REQUIRED'})
            if payload.enabled:
                db.execute('DELETE FROM paused_subscriptions WHERE owner=? AND source=?', fields)
            else:
                db.execute('INSERT OR IGNORE INTO paused_subscriptions VALUES (?,?)', fields)
        return sources(owner)

    @router.delete('/subscriptions', status_code=204)
    def remove(source: str = Query(min_length=1, max_length=200), owner: str = Depends(owner_dependency)):
        with database(path) as db:
            if source.startswith('qq:'):
                db.execute('DELETE FROM qq_rules WHERE owner=? AND group_id=?', (owner, source[3:]))
            db.execute('DELETE FROM subscriptions WHERE owner=? AND source=?', (owner, source))
            db.execute('DELETE FROM paused_subscriptions WHERE owner=? AND source=?', (owner, source))

    @router.post('/imports/text', response_model=Imported)
    def import_text(payload: TextImport, owner: str = Depends(owner_dependency)):
        sources_for(owner)
        try:
            url = article_url(payload.url) if payload.url else ''
        except ValueError:
            raise HTTPException(422, detail={'code': 'MESSAGE_ARTICLE_URL_INVALID'}) from None
        digest = hashlib.sha256(payload.text.encode()).hexdigest()
        event = WECHAT_TEXT_EVENT_PREFIX + digest + ':' + url if url else digest
        created = deliver('wechat', event, payload.text, owner, path=path)
        return Imported(created=created, text=payload.text, url=url, provenance='user_text')

    @router.post('/imports/article', response_model=Imported)
    def import_article(payload: ArticleImport, owner: str = Depends(owner_dependency)):
        from .wechat import read_article
        sources_for(owner)
        try:
            result = read_article(payload.url)
        except ValueError as error:
            raise HTTPException(422, detail={'code': str(error) if str(error).startswith('MESSAGE_') else 'MESSAGE_ARTICLE_UNREADABLE'}) from None
        except Exception:
            raise HTTPException(502, detail={'code': 'MESSAGE_ARTICLE_UNREADABLE'}) from None
        count = deliver('wechat', result['url'], result['title']+'\n'+result['text'], owner, path=path)
        return Imported(created=count, provenance='article', **result)

    @router.post('/wechat/search', response_model=WeChatResults)
    async def search(payload: WeChatQuery, owner: str = Depends(owner_dependency)):
        try:
            return await search_wechat(payload.query)
        except WebError as error:
            status = 503 if error.code in {'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'MODEL_QUOTA_OR_AUTH'} else 502
            raise HTTPException(status, detail={'code': error.code}) from None

    @router.get('/alerts', response_model=Alerts)
    def alerts(owner: str = Depends(owner_dependency), offset: int = Query(default=0, ge=0, le=100000),
               limit: int = Query(default=20, ge=1, le=100), unread_only: bool = False):
        with database(path) as db:
            db.execute('BEGIN')
            available = sources_for(owner, db=db)
            placeholders = ','.join('?' for _ in available)
            where = f'a.owner=? AND a.source IN ({placeholders})'
            values = [owner, *available]
            join = ' FROM alerts a LEFT JOIN qq_alert_matches m ON a.id=m.alert_id LEFT JOIN alert_reads r ON a.id=r.alert_id AND a.owner=r.owner WHERE '
            unread = db.execute('SELECT count(*)'+join+where+' AND r.read_at IS NULL', values).fetchone()[0]
            if unread_only:
                where += ' AND r.read_at IS NULL'
            total = db.execute('SELECT count(*)'+join+where, values).fetchone()[0]
            rows = db.execute('SELECT a.id,a.source,a.event,a.content,a.created,r.read_at,coalesce(m.target,\'\') AS target_match'+join+where+' ORDER BY (r.read_at IS NULL AND coalesce(length(m.target),0)>0) DESC,a.id DESC LIMIT ? OFFSET ?',
                              [*values, limit, offset]).fetchall()
        return Alerts(items=[alert_from_row(row) for row in rows], total=total, unread=unread, offset=offset, limit=limit)

    @router.get('/alerts/{identifier}', response_model=Alert)
    def alert(identifier: int = Path(ge=1, le=2**63 - 1), owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN')
            available = sources_for(owner, db=db)
            row = db.execute(
                "SELECT a.id,a.source,a.event,a.content,a.created,r.read_at,coalesce(m.target,'') AS target_match FROM alerts a "
                'LEFT JOIN qq_alert_matches m ON a.id=m.alert_id '
                'LEFT JOIN alert_reads r ON a.id=r.alert_id AND a.owner=r.owner WHERE a.id=? AND a.owner=?',
                (identifier, owner),
            ).fetchone()
        if not row or row['source'] not in available:
            raise HTTPException(404, detail={'code': 'MESSAGE_NOT_FOUND'})
        return alert_from_row(row)

    @router.post('/alerts/{identifier}/read', status_code=204)
    def mark_read(identifier: int = Path(ge=1, le=2**63 - 1), owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN IMMEDIATE')
            available = sources_for(owner, db=db)
            row = db.execute('SELECT source FROM alerts WHERE id=? AND owner=?', (identifier, owner)).fetchone()
            if not row or row['source'] not in available:
                raise HTTPException(404, detail={'code': 'MESSAGE_NOT_FOUND'})
            db.execute('INSERT OR IGNORE INTO alert_reads(owner,alert_id) VALUES(?,?)', (owner, identifier))

    return router
