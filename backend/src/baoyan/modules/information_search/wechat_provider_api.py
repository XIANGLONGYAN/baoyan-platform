"""Authenticated discovery tickets persist across workbench restarts."""
import json
import asyncio
import time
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

    @router.get('/wechat-provider/status', response_model=ProviderStatus)
    def status(owner: str = Depends(owner_dependency)):
        return {'configured': configured()}

    @router.post('/wechat-provider/discover', response_model=ProviderDiscovery)
    def discover(payload: ProviderQuery, owner: str = Depends(owner_dependency)):
        query = payload.query.strip()
        if not query:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        warning = None
        scope = 'provider_library'
        try:
            provider = WeRSS()
            try:
                candidates = provider.discover(query)
            except WebError as error:
                if query.startswith(('http:', 'https:')):
                    raise
                candidates = []
                warning = error.code
            if not query.startswith(('http:', 'https:')):
                from baoyan.web_sources import NativeSettings
                from baoyan.modules.message_sources.wechat_search import search_wechat
                try:
                    NativeSettings.from_env()
                    hits = asyncio.run(search_wechat(query))
                    scope = 'public_web_and_provider_library'
                    for hit in hits.items:
                        if hit.read_status == 'readable' and hit.verified_publisher_id:
                            candidates.append(provider.candidate(hit.verified_publisher_id, hit.publisher,
                                                                 title=hit.title, url=hit.url))
                except WebError as error:
                    if warning and not candidates:
                        raise WebError(warning) from None
                    warning = error.code
            candidates = list({c['biz']: c for c in reversed(candidates)}.values())
        except WebError as error:
            raise HTTPException(503, detail={'code': error.code}) from None
        result = []
        with database() as db:
            init(db)
            db.execute('DELETE FROM wechat_provider_candidates WHERE expires<?', (int(time.time()),))
            for candidate in candidates:
                identifier = uuid4().hex
                db.execute('INSERT INTO wechat_provider_candidates VALUES (?,?,?,?)',
                           (identifier, owner, json.dumps(candidate), int(time.time()) + 3600))
                result.append(dict(id=identifier, **{k: v for k,v in candidate.items() if k != 'biz'}))
        return {'candidates': result, 'article_title_scope': scope, 'warning': warning}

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
