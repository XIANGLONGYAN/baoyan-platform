"""Authenticated discovery tickets persist across workbench restarts."""
import json
import asyncio
import time
import unicodedata
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from baoyan.web_sources import WebError
from baoyan.modules.message_sources.werss import WeRSS, configured


class ProviderQuery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(min_length=1, max_length=2000)


class ProviderSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    candidate_id: str = Field(min_length=1, max_length=64)


class ProviderCandidate(BaseModel):
    id: str
    label: str
    description: str
    article_title: str
    article_url: str


class ProviderDiscovery(BaseModel):
    candidates: list[ProviderCandidate]
    article_title_scope: str = 'provider_library'
    warning: str | None = None


class ProviderStatus(BaseModel):
    configured: bool
    article_title_scope: str = 'provider_library'
    warning: str | None = None


class ProviderCreated(BaseModel):
    id: str


def create_router(store, owner_dependency):
    router = APIRouter()

    def database():
        return store.database()

    def init(db):
        db.execute('''CREATE TABLE IF NOT EXISTS wechat_provider_candidates(
            id TEXT PRIMARY KEY,owner TEXT NOT NULL,body TEXT NOT NULL,expires INTEGER NOT NULL)''')

    def guard():
        now = int(time.time())
        if store.werss_cooldown_until(now) > now:
            raise WebError('WERSS_RATE_LIMITED')

    def limited():
        from .follows import WERSS_RATE_LIMIT_RETRY_SECONDS
        until = int(time.time()) + WERSS_RATE_LIMIT_RETRY_SECONDS
        with database() as db:
            db.execute("""INSERT INTO follow_source_cooldowns VALUES ('werss',?)
                ON CONFLICT(source) DO UPDATE SET until_time=max(until_time,excluded.until_time)""", (until,))

    def tickets(owner, candidates, scope, warning):
        result = []
        now = int(time.time())
        with database() as db:
            init(db)
            db.execute('DELETE FROM wechat_provider_candidates WHERE expires<?', (now,))
            for candidate in candidates:
                identifier = uuid4().hex
                db.execute('INSERT INTO wechat_provider_candidates VALUES (?,?,?,?)',
                           (identifier, owner, json.dumps(candidate), now + 3600))
                result.append(dict(id=identifier, **{k: v for k,v in candidate.items() if k != 'biz'}))
        return {'candidates': result, 'article_title_scope': scope, 'warning': warning}

    @router.get('/wechat-provider/status', response_model=ProviderStatus)
    def status(owner: str = Depends(owner_dependency)):
        return {'configured': configured()}

    @router.post('/wechat-provider/discover', response_model=ProviderDiscovery)
    def discover(payload: ProviderQuery, owner: str = Depends(owner_dependency)):
        query = payload.query.strip()
        if not query:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        # Normalize human queries, preserving the case-sensitive URL identity.
        key = query if query.startswith(('http:', 'https:')) else unicodedata.normalize('NFKC', ' '.join(query.split())).casefold()
        from . import wechat_search_cache as cache
        cached = cache.read(store, owner, 'provider', key)
        if cached:
            data = cached
            return tickets(owner, data['candidates'], data['scope'], data['warning'])
        try:
            with cache.lease(store, owner, 'provider', key):
                cached = cache.read(store, owner, 'provider', key)
                if cached is not None:
                    return tickets(owner, cached['candidates'], cached['scope'], cached['warning'])
                try:
                    guard()
                except WebError as error:
                    raise HTTPException(503, detail={'code': error.code}) from None
                warning = None
                scope = 'provider_library'
                try:
                    provider = WeRSS()
                    provider.before_request = guard
                    provider.on_rate_limited = limited
                    try:
                        candidates = provider.discover(query)
                    except WebError as error:
                        if query.startswith(('http:', 'https:')) or error.code == 'WERSS_RATE_LIMITED':
                            raise
                        candidates = []
                        warning = error.code
                    if not query.startswith(('http:', 'https:')):
                        from baoyan.web_sources import NativeSettings
                        from baoyan.modules.message_sources.wechat_search import search_wechat
                        try:
                            guard()
                            NativeSettings.from_env()
                            hits = asyncio.run(search_wechat(query))
                            scope = 'public_web_and_provider_library'
                            for hit in hits.items:
                                if hit.read_status == 'readable' and hit.verified_publisher_id:
                                    candidates.append(provider.candidate(hit.verified_publisher_id, hit.publisher,
                                                                         title=hit.title, url=hit.url))
                        except WebError as error:
                            if error.code == 'WERSS_RATE_LIMITED':
                                limited()
                                raise
                            if warning and not candidates:
                                raise WebError(warning) from None
                            warning = error.code
                    candidates = list({c['biz']: c for c in reversed(candidates)}.values())
                except WebError as error:
                    if error.code == 'WERSS_RATE_LIMITED':
                        limited()
                    raise HTTPException(503, detail={'code': error.code}) from None
                cache.write(store, owner, 'provider', key, dict(candidates=candidates, scope=scope, warning=warning))
                return tickets(owner, candidates, scope, warning)
        except WebError as error:
            raise HTTPException(503, detail={'code': error.code}) from None

    @router.post('/wechat-provider/confirm', response_model=ProviderCreated)
    def confirm(payload: ProviderSelection, owner: str = Depends(owner_dependency)):
        with database() as db:
            init(db)
            row = db.execute('SELECT body FROM wechat_provider_candidates WHERE owner=? AND id=? AND expires>=?',
                             (owner, payload.candidate_id, int(time.time()))).fetchone()
        if row is None:
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})
        candidate = json.loads(row['body'])
        try:
            identifier = store.confirm_provider(owner, candidate, lambda selected: WeRSS().subscribe(selected))
        except WebError as error:
            raise HTTPException(404 if error.code == 'FOLLOW_NOT_FOUND' else 503, detail={'code': error.code}) from None
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    return router
