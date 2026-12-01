"""Manage only the authenticated workbench owner's follow targets."""

import json
import unicodedata
from typing import Annotated, Literal

from baoyan.modules.message_sources.wechat import read_article
from baoyan.modules.message_sources.wechat_search import article_key, selected_ids, university_accounts
from baoyan.web_sources import WebError
from uuid import UUID

from . import wechat_preferences as preferences
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS
from .scope import ScopeError, resolve_scope
from .follows import UpdatesUnavailable


CAMPUS_NAMES = {
    'tju_yz': '天津大学研究生招生',
    'SJTUME-PG': '上海交通大学机械与动力工程学院研究生',
    'shsmuyzb': '上海交通大学医学院研究生招生',
}
Platform = Literal['wechat', 'xiaohongshu', 'zhihu']


class FollowInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    platform: Platform
    enable_on_create: bool | None = None
    account: str | None = Field(default=None, max_length=32)
    query: str | None = Field(default=None, max_length=96)
    discovery_id: UUID | None = None
    candidate_index: StrictInt | None = None


class Toggle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool
    recurring: bool = False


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
    baseline_only: bool
    baseline_ready: bool
    updates_available: bool
    recurring_available: bool
    recurring_enabled: bool
    id: str
    platform: Platform
    label: str
    enabled: bool
    due: int | None
    last_checked: int | None
    error: str | None
    evidence: list[Evidence]


class ArticleInput(BaseModel):
    url: str = Field(max_length=2000)


class PersonalArticle(Evidence):
    id: int
    label: str
    is_read: bool


class RatingInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    rating: preferences.Rating


class Article(PersonalArticle):
    target: str
    rating: preferences.Rating | None


class Suggestion(BaseModel):
    target: str
    label: str
    title: str
    url: str
    reason: str


class FollowedAccount(BaseModel):
    id: str
    label: str
    target: str


class AccountSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    target: str = Field(max_length=200)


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
        seed = (json.dumps(article.get('article_key') or article_key(article['url'])), article['title'], article['url'], article['text'][:260])
        identifier = store.add(owner, 'wechat', target, label, criteria, enabled=True, seed=seed, seed_publisher=publisher)
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}


    personal = preferences.PersonalStore(store.path)

    @router.get('/wechat-accounts',response_model=list[FollowedAccount])
    def accounts(owner: str = Depends(owner_dependency)):
        with personal.database() as db:
            return [dict(row) for row in db.execute("""SELECT id,label,target FROM follows
                WHERE owner=? AND platform='wechat' AND target NOT LIKE 'discovery:%'
                AND target NOT LIKE 'topic-discovery:%' ORDER BY label,id""",(owner,))]

    @router.get('/wechat-articles', response_model=list[Article])
    def articles(owner: str = Depends(owner_dependency)):
        with personal.database() as db:
            db.execute("""INSERT OR IGNORE INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
                SELECT f.owner,e.source_key,f.target,f.label,e.title,e.url,e.excerpt,e.found
                FROM follows f JOIN follow_evidence e ON e.follow_id=f.id WHERE f.owner=? AND f.platform='wechat'
                AND f.target NOT LIKE 'discovery:%' AND f.target NOT LIKE 'topic-discovery:%' AND NOT EXISTS (SELECT 1 FROM personal_wechat_articles a
                WHERE a.owner=f.owner AND a.target=f.target AND substr(a.url,1,instr(a.url||'?','?')-1)=substr(e.url,1,instr(e.url||'?','?')-1)
                AND e.url LIKE 'https://mp.weixin.qq.com/s/%')""",(owner,))
            preferences.import_read_state(db, owner)
            return [dict(r) for r in db.execute("""SELECT a.*,r.rating FROM personal_wechat_articles a
                LEFT JOIN personal_wechat_ratings r ON r.article=a.id WHERE owner=? ORDER BY found DESC,a.id DESC""",(owner,))]

    @router.post('/wechat-articles/{identifier}/read', status_code=204)
    def read(identifier: int, owner: str = Depends(owner_dependency)):
        with personal.database() as db:
            if not preferences.mark_read(db, owner, identifier):
                raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'})

    @router.post('/wechat-suggestions/confirm', response_model=Created)
    def confirm_account(payload: AccountSelection, owner: str = Depends(owner_dependency)):
        from baoyan.modules.message_sources.wechat_search import selected_ids, university_accounts
        target = payload.target
        with personal.database() as db:
            row = db.execute('SELECT label FROM wechat_suggestions WHERE owner=? AND target=?',(owner,target)).fetchone()
        if not row:
            raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'})
        if target in CAMPUS_NAMES:
            criteria = {'account':target}
        else:
            publisher = target.removeprefix('biz:')
            selected, official = selected_ids(), university_accounts()
            if not target.startswith('biz:') or (publisher in selected) == (publisher in official):
                raise HTTPException(409,detail={'code':'FOLLOW_TARGET_INVALID'})
            criteria = {'publisher_id':publisher,'name':row['label'],'selected_only':publisher in selected}
        identifier = store.add(owner,'wechat',target,row['label'],criteria)
        if not identifier:
            raise HTTPException(409,detail={'code':'FOLLOW_LIMIT_REACHED'})
        return {'id':identifier}

    @router.put('/wechat-articles/{identifier}/rating', status_code=204)
    def rate(identifier: int, payload: RatingInput, tasks: BackgroundTasks, owner: str = Depends(owner_dependency)):
        if not preferences.rate(personal, owner, identifier, payload.rating):
            raise HTTPException(404, detail={'code':'FOLLOW_NOT_FOUND'})

        tasks.add_task(preferences.refresh, personal, owner)

    @router.get('/wechat-suggestions', response_model=list[Suggestion])
    def recommend(owner: str = Depends(owner_dependency)):
        return preferences.suggestions(personal, owner)

    @router.get('/wechat-account-search', response_model=list[Suggestion])
    def search_accounts(q: str, owner: str = Depends(owner_dependency)):
        term = q.strip()
        if not term:
            return []
        with personal.database() as db:
            return [dict(row) for row in db.execute(
                "SELECT target,label,url,title,reason FROM wechat_suggestions WHERE owner=? "
                "AND (instr(lower(label),lower(?)) OR instr(lower(target),lower(?))) ORDER BY label,target LIMIT 15",
                (owner,term,term))]

    @router.delete('/wechat-suggestions', status_code=204)
    def dismiss(target: str, owner: str = Depends(owner_dependency)):
        with personal.database() as db:
            db.execute('UPDATE wechat_suggestions SET dismissed=1 WHERE owner=? AND target=?', (owner,target))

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
            if (payload.enable_on_create is not None or payload.account is not None
                    or payload.discovery_id is not None or payload.candidate_index is not None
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
        identifier = store.add(owner, payload.platform, target, label, criteria, enabled=bool(payload.enable_on_create))
        if not identifier:
            raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})
        return {'id': identifier}

    @router.patch('/follows/{identifier}', status_code=204)
    def toggle(identifier: str, payload: Toggle, owner: str = Depends(owner_dependency)):
        try:
            found = store.toggle(owner, identifier, payload.enabled, recurring=payload.recurring)
        except UpdatesUnavailable:
            raise HTTPException(409, detail={'code': 'FOLLOW_TARGET_INVALID'}) from None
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
