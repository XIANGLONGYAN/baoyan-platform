"""Manage only the authenticated workbench owner's follow targets."""

import asyncio
import json
import re
import time
import unicodedata
from typing import Annotated, Literal
from urllib.parse import urlencode, urlsplit

from baoyan.modules.message_sources.wechat import link_key, query_params, read_article
from baoyan.modules.message_sources.wechat_search import (
    article_key, candidate_url, named_public_pages, public_source_article_links, search_wechat,
    selected_ids, university_accounts, university_article_links, verified_identity,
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


class PublisherSchedule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    interval_minutes: int = Field(ge=1, le=525600, strict=True)
    time_of_day: str = Field(pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')


class PublisherTopics(BaseModel):
    model_config = ConfigDict(extra='forbid')
    topics: list[Annotated[str, Field(min_length=1,max_length=32,pattern=r'\S')]] = Field(max_length=6)


class Verification(BaseModel):
    rechecking: bool
    token: str
    url: str | None = None


class ResumeVerification(BaseModel):
    token: str = Field(min_length=1, max_length=64)
    public_column: bool = False


class Follow(BaseModel):
    public_column_available: bool = False
    public_column_only: bool = False
    verification: Verification | None = None
    publisher_topics: list[str] = Field(default_factory=list)
    schedule: PublisherSchedule | None = None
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
    recurring_on_create: bool = False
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


def _school_references(hits, references):
    """Attach a school's citation to the exact original verified in this request."""
    verified = {}
    for hit in hits:
        if verified_identity(hit):
            verified[hit.source_key()] = verified[article_key(hit.url)] = hit
    known, pending = {}, {}
    for url, reference in references.items():
        original = candidate_url(url)
        if not original:
            continue
        try:
            key = link_key(original)
        except ValueError:
            continue
        hit = verified.get(key)
        if not hit:
            pending[url] = reference
            continue
        # A short share URL identifies the path but may contain contradictory
        # query metadata. Never transfer the citation or reread a conflicting copy.
        params = query_params(urlsplit(original).query, keep_blank_values=True)
        if any(field in params and params[field] != [value]
               for field, value in zip(('__biz', 'mid', 'idx'), hit.source_key(), strict=True)):
            continue
        # Conflicting school descriptions of the same original are ambiguous;
        # do not pick a publisher based on the order of those references.
        if known.setdefault(hit.url, reference) != reference:
            known[hit.url] = None
    return known, pending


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


def create_router(store, discoveries, owner_dependency, *, verification_enqueue=None):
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

    def verification_required(url=None):
        detail = {'code': 'VERIFICATION_REQUIRED'}
        article = candidate_url(url) if url else None
        if article:
            # Match the reconnect draft's public fields. Never send personal
            # share or login parameters back to the verification tab.
            parsed = urlsplit(article)
            fields = query_params(parsed.query, keep_blank_values=True)
            public = {}
            for key, pattern in (('__biz', r'[a-zA-Z0-9_+/=-]{1,80}'), ('mid', r'\d{1,20}'),
                                 ('idx', r'\d{1,4}'), ('sn', r'[a-zA-Z0-9_-]{1,128}'),
                                 ('chksm', r'[a-zA-Z0-9_-]{1,256}')):
                if key in fields:
                    if len(fields[key]) != 1 or not re.fullmatch(pattern, fields[key][0]):
                        return HTTPException(422, detail=detail)
                    public[key] = fields[key][0]
            if parsed.path != '/s' or {'__biz', 'mid', 'idx'} <= public.keys():
                detail['verification_url'] = parsed._replace(query=urlencode(public)).geturl()
        return HTTPException(422, detail=detail)

    async def reviewed_lookup(term):
        # Only explicitly named, operator-reviewed pages may be visited. No
        # subscription history, receipt, or previously saved article is a hit.
        name = unicodedata.normalize('NFC', term)
        targets = named_public_pages(name)
        if not targets:
            return None
        if len(targets) != 1:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        publisher, pages = next(iter(targets.items()))
        references = await asyncio.to_thread(public_source_article_links, pages, strict_host=True)
        urls = []
        for url in references:
            try:
                link_key(url)
            except ValueError:
                continue
            hints = query_params(urlsplit(url).query, keep_blank_values=True).get('__biz', [])
            if not hints or hints == [publisher]:
                urls.append(url)
            if len(urls) == 6:
                break
        if not urls:
            raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
        result = await search_wechat('', direct_urls=urls)
        checked = []
        for hit in result.items:
            if hit.read_status == 'verification_required' and not hit._access_restricted:
                # A short URL alone cannot bind an automatic return to this publisher.
                key = link_key(hit.url)
                raise verification_required(hit.url if isinstance(key, tuple) and key[0] == publisher else None)
            if not verified_identity(hit):
                raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
            same_name = unicodedata.normalize('NFC', hit.publisher.strip()) == name
            if same_name != (hit.verified_publisher_id == publisher):
                raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
            if same_name and type(hit._published_at) is int and 0 < hit._published_at <= int(time.time()):
                checked.append(hit)
        if not checked or named_public_pages(name) != targets:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        return sorted(checked, key=lambda hit: hit._published_at, reverse=True), references

    @router.post('/wechat-account-lookup', response_model=list[WechatAccountMatch])
    async def lookup_accounts(payload: WechatAccountLookup, owner: str = Depends(owner_dependency)):
        term = payload.query.strip()
        original = candidate_url(term)
        name = account_name(term)
        if not original and (not 2 <= len(term) <= 96 or len(name) < 2
                             or not any(char.isalnum() for char in name)):
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'})
        # Bind to a challenge that already existed before this direct lookup.
        # A normal name search or an older receipt cannot authorize a retry.
        pending = store.pending_original(owner, original) if original else {}
        lookup_error = None
        primary = []
        try:
            query = term if payload.mode == 'article' or original or term.endswith('公众号') else f'{term} 公众号'
            result = await asyncio.wait_for(
                search_wechat(query, direct_urls=(original,) if original else ()), timeout=35,
            )
            primary = result.items
        except TimeoutError:
            lookup_error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
        except WebError as error:
            lookup_error = error.code
        by_name = not original and payload.mode == 'account'
        index_offline = lookup_error in {'MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE'}
        if lookup_error == 'VERIFICATION_REQUIRED':
            raise verification_required(original)
        if lookup_error and (not by_name or (not index_offline and lookup_error not in {
                'FOLLOW_TEMPORARILY_UNAVAILABLE', 'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE'})):
            raise HTTPException(503, detail={'code': lookup_error})

        def collect_matches(hits, references):
            for hit in hits:
                if not verified_identity(hit):
                    continue
                reference = references.get(hit.url)
                publisher = account_name(hit.publisher)
                if lookup_error and publisher != name:
                    continue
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
        collect_matches(primary, {})
        def check_verification(hits):
            if not matches:
                for hit in hits:
                    if hit.read_status == 'verification_required' and not hit._access_restricted:
                        challenge = verification_required(hit.url)
                        if 'verification_url' in challenge.detail:
                            raise challenge
                if any(hit.read_status == 'verification_required' and not hit._access_restricted for hit in hits):
                    raise verification_required()
                # A refused connection or a rate limit is not a captcha. Avoid
                # a second discovery request or erasing a pending name draft.
                if any(hit._access_restricted for hit in hits):
                    raise HTTPException(503, detail={'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'})
        check_verification(primary)
        reviewed = None
        if not matches and by_name:
            # A healthy index may return no relevant account. Check the
            # explicitly named column before paying for another index query.
            # Challenges and provider denials have already returned above.
            try:
                reviewed = await asyncio.wait_for(reviewed_lookup(term), timeout=12)
            except TimeoutError:
                raise HTTPException(503, detail={'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'}) from None
            except WebError as error:
                raise HTTPException(503, detail={'code': error.code}) from None
            if reviewed:
                primary, reviewed_references = reviewed
                collect_matches(primary, reviewed_references)
            if not matches and index_offline:
                raise HTTPException(503, detail={'code': lookup_error})
        if not matches and by_name:
            async def check_public_links():
                known, references = _school_references(primary, await university_article_links(name))
                collect_matches(primary, known)
                if matches:
                    return [], {}
                attempted = {hit.url for hit in primary}
                references = {url: ref for url, ref in references.items() if candidate_url(url) not in attempted}
                if not references:
                    return [], {}
                public_links = await search_wechat('', direct_urls=references)
                return public_links.items, references

            try:
                alternatives, references = await asyncio.wait_for(check_public_links(), timeout=14)
            except WebError as error:
                if error.code == 'VERIFICATION_REQUIRED':
                    raise HTTPException(422, detail={'code': error.code}) from None
                alternatives, references = [], {}
            except TimeoutError:
                alternatives, references = [], {}
            collect_matches(alternatives, references)
        else:
            alternatives = []
        check_verification(alternatives)
        if not matches and lookup_error:
            raise HTTPException(503, detail={'code': lookup_error})
        receipts = []
        checked = (*primary, *alternatives)
        # Individual transport errors are reported on the hits. A successful
        # empty response would discard a user's pending verification link.
        if checked and all(hit._read_interrupted for hit in checked):
            raise HTTPException(503, detail={'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'})
        for hit in checked:
            match = matches.get(hit.verified_publisher_id)
            if match and match.url == hit.url and verified_identity(hit) and hit._article_key:
                # Preserve only dated, verified URLs for scheduled checks. They do
                # not become separate follow receipts or entries in the inbox.
                prior_links = [
                    (other._article_key, other.url, other._published_at) for other in checked
                    if other.url != hit.url and verified_identity(other)
                    and other.verified_publisher_id == hit.verified_publisher_id
                    and type(other._published_at) is int and other._published_at > 0
                ]
                receipts.append(dict(url=hit.url, title=hit.title, text=hit.excerpt or '', publisher=hit.publisher,
                                     publisher_id=hit.verified_publisher_id, publisher_alias=hit._publisher_alias,
                                     article_key=hit._article_key, prior_links=prior_links,
                                     reviewed_lookup=bool(reviewed)))
                challenge = pending.get(hit.verified_publisher_id)
                if (challenge and hit.url == original and type(hit._published_at) is int
                        and 0 < hit._published_at <= int(time.time())):
                    receipts[-1].update(verification=challenge, published_at=hit._published_at)
        if receipts:
            store.save_lookup_receipts(owner, receipts)
        return list(matches.values())

    @router.post('/wechat-article-follows', response_model=Created)
    def follow_article(payload: ArticleInput, owner: str = Depends(owner_dependency)):
        try:
            proof = store.lookup_receipt(owner, payload.url, payload.expected_publisher_id)
            article = proof if proof is not None else read_article(payload.url, include_publisher=True)
            publisher, alias = article['publisher_id'], article['publisher_alias']
            selected, campus = selected_ids(), university_accounts()
        except WebError as error:
            if error.code == 'VERIFICATION_REQUIRED':
                raise verification_required(payload.url) from None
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
        seed = (json.dumps(article.get('article_key') or article_key(article['url'])), article['title'], article['url'], article['text'][:260])
        try:
            identifier = store.add(owner, 'wechat', target, label, criteria, enabled=payload.enable_on_create,
                                   seed=seed, seed_publisher=publisher, from_article_follow=True, lookup_proof=proof,
                                   recurring_on_create=payload.recurring_on_create)
        except UpdatesUnavailable:
            raise HTTPException(422, detail={'code': 'FOLLOW_TARGET_INVALID'}) from None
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

    @router.put('/follows/{identifier}/topics',status_code=204)
    def change_topics(identifier:str,payload:PublisherTopics,owner:str=Depends(owner_dependency)):
        topics=list(dict.fromkeys(term.strip() for term in payload.topics))
        with store.database() as db:
            changed=db.execute("""UPDATE follows SET criteria=json_set(criteria,'$.publisher_topics',json(?))
                WHERE owner=? AND id=? AND platform='wechat' AND json_extract(criteria,'$.collector') IS NOT 'desktop'
                AND json_extract(criteria,'$.werss_biz') IS NULL
                AND (json_type(criteria,'$.publisher_id')='text' OR json_type(criteria,'$.account')='text')""",
                (json.dumps(topics,ensure_ascii=False),owner,identifier)).rowcount
        if not changed:
            raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'})

    @router.post('/follows/{identifier}/resume-verification', status_code=204)
    def resume_verification(identifier: str, payload: ResumeVerification, owner: str = Depends(owner_dependency)):
        state = store.resume_verification(owner, identifier, payload.token, distinguish_replay=True,
                                          public_column=payload.public_column)
        if state not in ('ok', 'already'):
            raise HTTPException(404 if state == 'missing' else 409, detail={'code': 'FOLLOW_VERIFICATION_CHANGED'})
        if state == 'ok' and verification_enqueue is not None:
            try:
                verification_enqueue(owner, identifier, payload.token)
            except Exception:
                # The due row is durable and the existing periodic worker can pick it up.
                pass

    @router.put('/follows/{identifier}/schedule', status_code=204)
    def change_schedule(identifier: str, payload: PublisherSchedule, owner: str = Depends(owner_dependency)):
        try:
            found=store.set_schedule(owner,identifier,payload.model_dump())
        except UpdatesUnavailable:
            raise HTTPException(409,detail={'code':'FOLLOW_TARGET_INVALID'}) from None
        if not found:
            raise HTTPException(404,detail={'code':'FOLLOW_NOT_FOUND'})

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
