"""Manage only the authenticated workbench owner's follow targets."""

import json
from . import wechat_preferences as preferences
from typing import Literal

from baoyan.modules.message_sources.wechat import read_article
from baoyan.modules.message_sources.wechat_search import article_key, selected_ids, university_accounts
from baoyan.web_sources import WebError
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS
from .scope import ScopeError, resolve_scope


CAMPUS_NAMES = {
    'tju_yz': '天津大学研究生招生',
    'SJTUME-PG': '上海交通大学机械与动力工程学院研究生',
    'shsmuyzb': '上海交通大学医学院研究生招生',
}
Platform = Literal['wechat', 'xiaohongshu']


class FollowInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    platform: Platform
    enable_on_create: bool | None = None
    account: str | None = Field(default=None, max_length=32)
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


class Follow(BaseModel):
    baseline_only: bool
    baseline_ready: bool
    updates_available: bool
    id: str
    platform: Platform
    label: str
    enabled: bool
    due: int | None
    last_checked: int | None
    error: str | None
    evidence: list[Evidence]


class WechatInboxItem(Evidence):
    id: int
    label: str
    is_read: bool


class RatingInput(BaseModel):
    rating: preferences.Rating


class Article(WechatInboxItem):
    rating: preferences.Rating | None


class AccountFeed(BaseModel):
    id: str
    target: str
    label: str
    unread: int
    articles: list[Article]


class Suggestion(BaseModel):
    target: str
    label: str
    title: str
    url: str
    reason: str


class ArticleInput(BaseModel):
    expected_target: str | None = Field(default=None, max_length=200)
    url: str = Field(max_length=2000)


class DiscoveryInput(BaseModel):
    topic: str = Field(min_length=1, max_length=60)


class Account(BaseModel):
    id: str
    label: str


class FollowList(BaseModel):
    accounts: list[Account]
    follows: list[Follow]


class Created(BaseModel):
    id: str


def create_router(store, discoveries, owner_dependency):
    router = APIRouter()

    @router.get('/follows', response_model=FollowList)
    def follows(owner: str = Depends(owner_dependency)):
        return {
            'accounts': [{'id': alias, 'label': label} for alias, label in CAMPUS_NAMES.items()
                         if alias in UNIVERSITY_WECHAT_IDS],
            'follows': store.list(owner),
        }

    @router.get('/wechat-feeds', response_model=list[AccountFeed])
    def feeds(owner: str = Depends(owner_dependency)):
        with store.database() as db:
            rows = db.execute("""SELECT id,target,label FROM follows WHERE owner=? AND platform='wechat'
                AND target NOT LIKE 'discovery:%' ORDER BY label,id""", (owner,)).fetchall()
            result = []
            for row in rows:
                items = [dict(i) for i in db.execute("""SELECT i.*,r.rating FROM follow_evidence e
                    JOIN wechat_inbox i ON i.source_key=e.source_key AND i.owner=?
                    LEFT JOIN wechat_ratings r ON r.article=i.id WHERE e.follow_id=?
                    ORDER BY i.is_read ASC,i.found DESC,i.id DESC""", (owner,row['id']))]
                result.append(dict(row, articles=items, unread=sum(not i['is_read'] for i in items)))
            return result

    @router.put('/wechat-inbox/{identifier}/rating', status_code=204)
    def rate(identifier: int, payload: RatingInput, tasks: BackgroundTasks, owner: str = Depends(owner_dependency)):
        if not preferences.rate(store, owner, identifier, payload.rating):
            raise HTTPException(404, detail={'code':'FOLLOW_NOT_FOUND'})

        tasks.add_task(preferences.refresh, store, owner)

    @router.get('/wechat-suggestions', response_model=list[Suggestion])
    def recommend(owner: str = Depends(owner_dependency)):
        return preferences.suggestions(store, owner)

    @router.get('/wechat-account-search', response_model=list[Suggestion])
    def search_accounts(q: str, owner: str = Depends(owner_dependency)):
        term = q.strip()
        if not term:
            return []
        with store.database() as db:
            return [dict(row) for row in db.execute(
                "SELECT target,label,url,title,reason FROM wechat_suggestions WHERE owner=? "
                "AND (instr(lower(label),lower(?)) OR instr(lower(target),lower(?))) ORDER BY label,target LIMIT 15",
                (owner,term,term))]

    @router.delete('/wechat-suggestions', status_code=204)
    def dismiss(target: str, owner: str = Depends(owner_dependency)):
        with store.database() as db:
            db.execute('UPDATE wechat_suggestions SET dismissed=1 WHERE owner=? AND target=?', (owner,target))

    @router.get('/wechat-inbox', response_model=list[WechatInboxItem])
    def inbox(unread: bool = False, owner: str = Depends(owner_dependency)):
        return store.inbox(owner, unread)

    @router.post('/wechat-inbox/{identifier}/read', status_code=204)
    def read(identifier: int, owner: str = Depends(owner_dependency)):
        if not store.read(owner, identifier):
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})

    @router.post('/wechat-article-follows', response_model=Created)
    def follow_article(payload: ArticleInput, owner: str = Depends(owner_dependency)):
        try:
            article = read_article(payload.url, include_publisher=True)
            publisher, alias = article['publisher_id'], article['publisher_alias']
            selected, campus = selected_ids(), university_accounts()
        except WebError as error:
            if error.code == 'VERIFICATION_REQUIRED':
                raise HTTPException(422, detail={'code': error.code}) from None
            raise HTTPException(422, detail={'code': 'FOLLOW_ARTICLE_UNAVAILABLE'}) from None
        except ValueError:
            raise HTTPException(422, detail={'code': 'FOLLOW_ARTICLE_UNAVAILABLE'}) from None
        by_alias, by_id = UNIVERSITY_WECHAT_IDS.get(alias), campus.get(publisher)
        if ((by_alias and by_id and by_alias != by_id) or ((by_alias or by_id) and publisher in selected)):
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        if by_alias and alias in CAMPUS_NAMES:
            target, label, criteria = alias, CAMPUS_NAMES[alias], {'account': alias}
        elif article['publisher'] and publisher and (by_id or publisher in selected):
            target, label = 'biz:' + publisher, article['publisher']
            criteria = {'publisher_id': publisher, 'name': label}
        else:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        if payload.expected_target is not None and payload.expected_target != target:
            raise HTTPException(409, detail={'code': 'FOLLOW_TARGET_INVALID'})
        seed = (json.dumps(article.get('article_key') or article_key(article['url'])), article['title'], article['url'], article['text'][:260])
        identifier = store.add(owner, 'wechat', target, label, criteria, enabled=True, seed=seed)
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    @router.post('/wechat-discoveries', response_model=Created)
    def discover(payload: DiscoveryInput, owner: str = Depends(owner_dependency)):
        topic = ' '.join(payload.topic.split())
        if not topic:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        identifier = store.add(owner, 'wechat', 'discovery:' + topic, '公开发现 · ' + topic,
                               {'topic': topic}, enabled=True)
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    @router.post('/follows', response_model=Created)
    def create(payload: FollowInput, owner: str = Depends(owner_dependency)):
        if payload.platform == 'wechat':
            alias = payload.account
            if alias not in CAMPUS_NAMES or alias not in UNIVERSITY_WECHAT_IDS or (
                payload.discovery_id is not None or payload.candidate_index is not None
            ):
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
            label, criteria = CAMPUS_NAMES[alias], {'account': alias}
            target = alias
        else:
            if payload.account is not None or payload.discovery_id is None or payload.candidate_index is None:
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
        identifier = store.add(owner, payload.platform, target, label, criteria, enabled=bool(payload.enable_on_create))
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    @router.patch('/follows/{identifier}', status_code=204)
    def toggle(identifier: str, payload: Toggle, owner: str = Depends(owner_dependency)):
        if not store.toggle(owner, identifier, payload.enabled):
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})

    @router.delete('/follows/{identifier}', status_code=204)
    def remove(identifier: str, owner: str = Depends(owner_dependency)):
        if not store.remove(owner, identifier):
            raise HTTPException(404, detail={'code': 'FOLLOW_NOT_FOUND'})

    return router
