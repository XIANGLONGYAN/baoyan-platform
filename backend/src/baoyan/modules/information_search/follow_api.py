"""Manage only the authenticated workbench owner's follow targets."""

import unicodedata
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS
from .scope import ScopeError, resolve_scope


CAMPUS_NAMES = {
    'tju_yz': '天津大学研究生招生',
    'SJTUME-PG': '上海交通大学机械与动力工程学院研究生',
    'shsmuyzb': '上海交通大学医学院研究生招生',
}
Platform = Literal['wechat', 'xiaohongshu', 'zhihu']


class FollowInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    platform: Platform
    account: str | None = Field(default=None, max_length=32)
    query: str | None = Field(default=None, max_length=96)
    discovery_id: UUID | None = None
    candidate_index: StrictInt | None = None


class Toggle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool


class Evidence(BaseModel):
    title: str
    url: str
    excerpt: str
    found: int


class InboxItem(Evidence):
    id: str
    read: bool


class ZhihuInbox(BaseModel):
    items: list[InboxItem]


class Follow(BaseModel):
    updates_available: bool
    id: str
    platform: Platform
    label: str
    enabled: bool
    due: int | None
    last_checked: int | None
    error: str | None
    evidence: list[Evidence]


class Account(BaseModel):
    id: str
    label: str


class FollowList(BaseModel):
    accounts: list[Account]
    follows: list[Follow]


class Created(BaseModel):
    id: str


def create_router(store, discoveries, owner_dependency):
    from . import wechat_delivery
    router = APIRouter()
    router.include_router(wechat_delivery.create_router(store, owner_dependency))

    @router.get('/follows', response_model=FollowList)
    def follows(owner: str = Depends(owner_dependency)):
        return {
            'accounts': [{'id': alias, 'label': label} for alias, label in CAMPUS_NAMES.items()
                         if alias in UNIVERSITY_WECHAT_IDS],
            'follows': store.list(owner),
        }

    @router.post('/follows', response_model=Created)
    def create(payload: FollowInput, owner: str = Depends(owner_dependency)):
        if payload.platform == 'wechat':
            alias = payload.account
            if alias not in CAMPUS_NAMES or alias not in UNIVERSITY_WECHAT_IDS or (
                payload.discovery_id is not None or payload.candidate_index is not None or payload.query is not None
            ):
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
            label, criteria = CAMPUS_NAMES[alias], {'account': alias}
            target = alias
        elif payload.platform == 'zhihu':
            words = unicodedata.normalize('NFKC', payload.query or '').casefold().split()
            if (payload.account is not None or payload.discovery_id is not None or payload.candidate_index is not None
                    or not 2 <= len(' '.join(words)) <= 96 or not 1 <= len(words) <= 6
                    or any(not all(char.isalnum() or char in '-·' for char in word) for word in words)):
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
            label = ' '.join(dict.fromkeys(words))
            target = ' '.join(sorted(set(words)))
            criteria = {'query': label}
        else:
            if (payload.account is not None or payload.query is not None or
                    payload.discovery_id is None or payload.candidate_index is None):
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
            try:
                criteria, = resolve_scope(discoveries, owner, payload.discovery_id, [payload.candidate_index])
            except ScopeError as error:
                status = {'DISCOVERY_SCOPE_NOT_FOUND': 404, 'DISCOVERY_SCOPE_NOT_COMPLETE': 409}.get(str(error), 422)
                raise HTTPException(status, detail={'code': str(error)}) from None
            if not criteria['department'].strip():
                raise HTTPException(422, detail={'code': 'FOLLOW_MENTOR_DEPARTMENT_REQUIRED'})
            label = ' · '.join(criteria.values())
            target = label
        identifier = store.add(owner, payload.platform, target, label, criteria)
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    @router.patch('/follows/{identifier}', status_code=204)
    def toggle(identifier: str, payload: Toggle, owner: str = Depends(owner_dependency)):
        from .follows import UpdatesUnavailable
        try:
            found = store.toggle(owner, identifier, payload.enabled)
        except UpdatesUnavailable:
            raise HTTPException(409, detail={'code': 'FOLLOW_UPDATES_UNAVAILABLE'}) from None
        if not found:
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})

    @router.delete('/follows/{identifier}', status_code=204)
    def remove(identifier: str, owner: str = Depends(owner_dependency)):
        if not store.remove(owner, identifier):
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})

    @router.get('/zhihu-inbox', response_model=ZhihuInbox)
    def zhihu_inbox(unread_only: bool = False, owner: str = Depends(owner_dependency)):
        return {'items': store.zhihu_inbox(owner, unread_only=unread_only)}

    @router.post('/zhihu-inbox/{identifier}/read', status_code=204)
    def read_zhihu(identifier: Annotated[str, Path(pattern=r'^[a-f0-9]{64}$')],
                   owner: str = Depends(owner_dependency)):
        if not store.read_zhihu(owner, identifier):
            raise HTTPException(404, detail={'code': 'FOLLOW_EVIDENCE_NOT_FOUND'})

    return router
