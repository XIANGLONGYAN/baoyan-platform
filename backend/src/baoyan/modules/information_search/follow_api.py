"""Manage only the authenticated workbench owner's follow targets."""

import asyncio
import json
import re
import unicodedata
from typing import Annotated, Literal

from baoyan.modules.message_sources.wechat import read_article, public_article_url
from baoyan.modules.message_sources.wechat_search import (
    article_key, candidate_url, search_wechat, selected_ids, university_accounts, university_article_links, verified_identity,
)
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
    check_interval_seconds: int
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
    enable_on_create: bool = True
    expected_publisher_id: str | None = Field(default=None, max_length=80)


class WechatAccountLookup(BaseModel):
    mode: Literal['account', 'article'] = 'account'
    query: str = Field(min_length=2, max_length=2000)


class WechatAccountMatch(BaseModel):
    publisher_id: str
    label: str
    title: str
    url: str
    official_evidence_url: str | None
    discovery_url: str | None = None


def account_name(value: str) -> str:
    normalized = unicodedata.normalize('NFKC', value).casefold()
    return ''.join(char for char in normalized if char.isalnum()).removesuffix('微信公众号')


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

    @router.post('/wechat-account-lookup', response_model=list[WechatAccountMatch])
    async def lookup_accounts(payload: WechatAccountLookup, owner: str = Depends(owner_dependency)):
        term = payload.query.strip()
        original = candidate_url(term)
        if original:
            try: original = term = public_article_url(original)
            except ValueError:
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'}) from None
        name = account_name(term)
        if not original and (not 2 <= len(term) <= 96 or len(name) < 2
                             or not any(char.isalnum() for char in name)):
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        from . import wechat_search_cache as cache
        operation = 'lookup:metadata-v1:' + payload.mode
        cached = cache.read(store, owner, operation, term)
        if cached is not None:
            return [WechatAccountMatch.model_validate(item) for item in cached]
        try:
            with cache.lease(store, owner, operation, term):
                cached = cache.read(store, owner, operation, term)
                if cached is not None:
                    return [WechatAccountMatch.model_validate(item) for item in cached]
                try:
                    cache.guard(store)
                    result = await asyncio.wait_for(
                        search_wechat(term if payload.mode == 'article' else f'{term} 公众号', direct_urls=(original,) if original else (), metadata_only=True), timeout=35,
                    )
                except TimeoutError:
                    raise HTTPException(503, detail={'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'}) from None
                except WebError as error:
                    if error.code == 'WERSS_RATE_LIMITED':
                        cache.mark_limited(store)
                    raise HTTPException(503, detail={'code': error.code}) from None
                def collect_matches(hits, references):
                    for hit in hits:
                        if not verified_identity(hit):
                            continue
                        reference = references.get(hit.url)
                        publisher = account_name(hit.publisher)
                        same_name = name in publisher or name in account_name(CAMPUS_NAMES.get(hit._publisher_alias, ''))
                        if not same_name and reference:
                            section = account_name(reference[2])
                            campus = re.fullmatch(r'(.{2,16}?大学)(.{3,})', name)
                            if campus and any(re.search(r'大学(?!生)', value.replace(campus[1], ''))
                                              for value in (section, publisher)):
                                continue
                            same_name = name in section or bool(
                                campus and campus[1] in account_name(reference[1])
                                and (campus[2] in section or campus[2] in publisher))
                        title = account_name(hit.title)
                        title_matches = name == title or (len(name) >= 4 and name in title)
                        if not original and not (title_matches if payload.mode == 'article' else same_name):
                            continue
                        matches.setdefault(hit.verified_publisher_id, WechatAccountMatch(
                            publisher_id=hit.verified_publisher_id, label=hit.publisher, title=hit.title,
                            url=hit.url, official_evidence_url=hit.evidence_url,
                            discovery_url=reference[0] if reference else None,
                        ))

                matches = {}
                collect_matches(result.items, {})
                if not matches and not original and payload.mode == 'account':
                    async def check_public_links():
                        cache.guard(store)
                        references = await university_article_links(name)
                        if not references:
                            return [], {}
                        public_references = {}
                        for url, reference in references.items():
                            try: public_references[public_article_url(url)] = reference
                            except ValueError: continue
                        references = public_references
                        if not references:
                            return [], {}
                        cache.guard(store)
                        public_links = await search_wechat('', direct_urls=references, metadata_only=True)
                        return public_links.items, references

                    try:
                        alternatives, references = await asyncio.wait_for(check_public_links(), timeout=14)
                    except (TimeoutError, WebError) as error:
                        if isinstance(error, WebError) and error.code == 'WERSS_RATE_LIMITED':
                            cache.mark_limited(store)
                            raise
                        alternatives, references = [], {}
                    collect_matches(alternatives, references)
                else:
                    alternatives = []
                if not matches and any(hit.read_status == 'verification_required' for hit in (*result.items, *alternatives)):
                    raise HTTPException(422, detail={'code': 'VERIFICATION_REQUIRED'})
                cache.write(store, owner, operation, term, [item.model_dump(mode='json') for item in matches.values()])
                return list(matches.values())
        except WebError as error:
            raise HTTPException(503, detail={'code': error.code}) from None

    @router.post('/wechat-article-follows', response_model=Created)
    def follow_article(payload: ArticleInput, owner: str = Depends(owner_dependency)):
        from . import wechat_search_cache as cache
        try:
            cache.guard(store)
            article = read_article(payload.url, include_publisher=True, metadata_only=True)
            publisher, alias = article['publisher_id'], article['publisher_alias']
            selected, campus = selected_ids(), university_accounts()
        except WebError as error:
            if error.code == 'WERSS_RATE_LIMITED':
                cache.mark_limited(store)
                raise HTTPException(503, detail={'code': error.code}) from None
            if error.code == 'VERIFICATION_REQUIRED':
                raise HTTPException(422, detail={'code': error.code}) from None
            raise HTTPException(422, detail={'code': 'FOLLOW_ARTICLE_UNAVAILABLE'}) from None
        except ValueError:
            raise HTTPException(422, detail={'code': 'FOLLOW_ARTICLE_UNAVAILABLE'}) from None
        by_alias, by_id = UNIVERSITY_WECHAT_IDS.get(alias), campus.get(publisher)
        if ((by_alias and by_id and by_alias != by_id) or ((by_alias or by_id) and publisher in selected)):
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        if payload.expected_publisher_id and (
            publisher != payload.expected_publisher_id
            or (article.get('article_key') or (None,))[0] != publisher
        ):
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        if by_alias and alias in CAMPUS_NAMES:
            target, label, criteria = alias, CAMPUS_NAMES[alias], {'account': alias}
        elif article['publisher'] and publisher and (
            by_id or publisher in selected or payload.expected_publisher_id
        ):
            target, label = 'biz:' + publisher, article['publisher']
            criteria = {'publisher_id': publisher, 'name': label}
            if not by_id and publisher not in selected:
                criteria['unlisted_publisher'] = True
                heading = unicodedata.normalize('NFKC', article['title']).strip()
                prefix, *activity = re.split(r'20[0-9]{2}|夏令营|招生|预推免|考核|复试|报名', heading, maxsplit=1)
                subject = account_name(prefix)
                if activity and 3 <= len(subject) <= 64:
                    criteria['publisher_search_term'] = subject
        else:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        seed = (json.dumps(article.get('article_key') or article_key(article['url'])), article['title'], article['url'], '')
        try:
            identifier = store.add(owner, 'wechat', target, label, criteria, enabled=payload.enable_on_create,
                                   recurring_on_create=payload.enable_on_create, seed=seed, seed_publisher=publisher)
        except UpdatesUnavailable:
            raise HTTPException(409, detail={'code': 'FOLLOW_TARGET_INVALID'}) from None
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

    from .wechat_provider_api import create_router as provider_router
    router.include_router(provider_router(store, owner_dependency))
    from .wechat_desktop_links import create_router as desktop_router
    router.include_router(desktop_router(store, owner_dependency))
    return router
