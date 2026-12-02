"""Collect one due follow per tick using existing read-only evidence adapters."""

import asyncio
import hashlib
import json
import sqlite3
import time
from urllib.parse import urlsplit

from baoyan.accounts import can_run_background_job
from baoyan.modules.message_sources.wechat_search import (
    UNIVERSITY_WECHAT_IDS, search_wechat, university_article_links, verified_identity,
)
from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError
from baoyan.web_sources import WebError
from .api import Mentor, compact, identity_excerpt, scoped_query, source_url
from .follow_api import CAMPUS_NAMES
from .wechat_invites import selected_publisher
from .wechat_delivery import publisher_bucket
from .xhs import XhsSearchUnavailable
from .xhs_queue import BUSY_CODES, search_xhs_in_worker


PAUSE = {
    'OFFICIAL_ACCESS_RESTRICTED',
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'MODEL_QUOTA_OR_AUTH',
    'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'FOLLOW_TARGET_INVALID', 'XHS_COLLECTION_DISABLED',
    'FOLLOW_OWNER_INACTIVE', 'ZHIHU_NOT_CONFIGURED', 'ZHIHU_AUTH_REQUIRED',
}


def wechat_check_error(items):
    statuses = {hit.read_status for hit in items}
    if 'verification_required' in statuses:
        return 'VERIFICATION_REQUIRED'
    if 'unavailable' in statuses:
        return 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    return None


def wechat_evidence(follow, hits):
    follow['original_publishers'] = {hit.url: hit._publisher_id for hit in hits}
    follow['verified_articles'] = {
        (json.dumps(hit.source_key()), hit.url): hit for hit in hits if hit._article_key and hit.verified_publisher_id
    }
    return [(json.dumps(hit.source_key()), hit.title, hit.url, hit.excerpt or '') for hit in hits]


async def collect_zhihu(query, searcher):
    if searcher is None:
        raise WebError('ZHIHU_NOT_CONFIGURED')
    if not isinstance(query, str) or not 2 <= len(query) <= 96:
        raise WebError('FOLLOW_TARGET_INVALID')
    terms = tuple(compact(word) for word in query.split())
    evidence = []
    try:
        hits = await searcher.search(query, count=3)
    except ZhihuSearchError as failure:
        reason = str(failure)
        if reason in {'ZHIHU_HTTP_401', 'ZHIHU_HTTP_403', 'ZHIHU_API_20001'}:
            reason = 'ZHIHU_AUTH_REQUIRED'
        raise WebError(reason) from None
    for hit in hits:
        passage = compact(f'{hit.title} {hit.excerpt}')
        if not hit.excerpt or not all(word in passage for word in terms) or not source_url('zhihu', hit.url):
            continue
        url = urlsplit(hit.url)
        key = hashlib.sha256((url.netloc + url.path.rstrip('/')).encode()).hexdigest()
        evidence.append((key, hit.title, hit.url, hit.excerpt))
    return evidence, None


async def search_unlisted_publisher(criteria, options):
    query = criteria['name'] + ' 推免 夏令营 最新通知'
    result = None
    search_error = None
    try:
        result = await search_wechat(query, allow_unlisted_publisher=True, **options)
    except WebError as error:
        if error.code != 'FOLLOW_TEMPORARILY_UNAVAILABLE':
            raise
        search_error = error
    if result and (any(verified_identity(hit) for hit in result.items) or wechat_check_error(result.items) == 'VERIFICATION_REQUIRED'):
        return result

    async def read_public_links():
        references = await university_article_links(criteria.get('publisher_search_term') or criteria['name'])
        if references:
            return await search_wechat('', direct_urls=references, allow_unlisted_publisher=True, **options)
        return None

    try:
        alternative = await asyncio.wait_for(read_public_links(), timeout=14)
        if alternative and (any(verified_identity(hit) for hit in alternative.items)
                            or wechat_check_error(alternative.items) == 'VERIFICATION_REQUIRED'):
            return alternative
    except WebError as error:
        if error.code in {'OFFICIAL_ACCESS_RESTRICTED', 'VERIFICATION_REQUIRED'}:
            raise
    except TimeoutError:
        pass
    if search_error is not None:
        raise search_error
    return result


async def collect(follow, *, task_store, xhs_enabled, zhihu_searcher=None):
    criteria = follow['criteria']
    if follow['platform'] == 'wechat':
        if 'werss_biz' in criteria:
            from baoyan.modules.message_sources.werss import WeRSS
            return await asyncio.to_thread(WeRSS().collect, criteria)
        if 'topic' in criteria:
            topic = criteria['topic']
            result = await search_wechat(f'{topic} 保研 推免 招生通知')
            matching = []
            for hit in result.items:
                text = hit.title + ' ' + (hit.excerpt or '')
                if (hit.read_status == 'readable' and hit.bucket in ('selected', 'university')
                        and source_url('wechat', hit.url) and all(word in text for word in topic.split())
                        and any(word in text for word in ('保研', '推免', '夏令营', '招生'))):
                    matching.append(hit)
            return wechat_evidence(follow, matching), wechat_check_error(result.items)
        if 'publisher_id' in criteria:
            publisher = criteria['publisher_id']
            recurring = follow.get('recurring', False)
            bucket = publisher_bucket(follow['target'], criteria) if recurring else None
            if recurring and not bucket:
                raise WebError('FOLLOW_TARGET_INVALID')
            selected_only = criteria.get('selected_only')
            if selected_only and not selected_publisher(publisher):
                raise WebError('FOLLOW_TARGET_INVALID')
            unlisted = criteria.get('unlisted_publisher') is True
            options = {'publisher_id': publisher, 'short_links': follow.get('short_links')}
            result = (await search_unlisted_publisher(criteria, options) if unlisted else
                      await search_wechat(criteria['name'] + ' 推免 夏令营 最新通知', **options))
            if selected_only and (not selected_publisher(publisher) or any(
                hit.read_status == 'readable' and (hit.bucket != 'selected' or hit.follow_account != 'biz:' + publisher)
                for hit in result.items
            )):
                raise WebError('FOLLOW_TARGET_INVALID')
            if recurring and publisher_bucket(follow['target'], criteria) != bucket:
                raise WebError('FOLLOW_TARGET_INVALID')
            hits = [hit for hit in result.items if hit.read_status == 'readable'
                    and source_url('wechat', hit.url) and (hit.bucket != 'unverified' or
                        (unlisted and verified_identity(hit) and hit.verified_publisher_id == publisher))
                    and (not recurring or (hit.verified_publisher_id == publisher and hit.bucket == bucket))]
            error = wechat_check_error(result.items)
            if recurring and not hits and not error:
                error = 'FOLLOW_NO_VERIFIED_ARTICLES'
            return wechat_evidence(follow, hits), error
        account = criteria.get('account')
        evidence_url = UNIVERSITY_WECHAT_IDS.get(account)
        if not evidence_url or account not in CAMPUS_NAMES:
            raise WebError('FOLLOW_TARGET_INVALID')
        result = await search_wechat(f'{CAMPUS_NAMES[account]} 推免 夏令营 最新通知', campus_alias=account)
        hits = [hit for hit in result.items if hit.read_status == 'readable'
                and hit.evidence_url == evidence_url and source_url('wechat', hit.url)]
        return wechat_evidence(follow, hits), wechat_check_error(result.items)

    if follow['platform'] == 'zhihu':
        return await collect_zhihu(criteria.get('query'), zhihu_searcher)
    if follow['platform'] != 'xiaohongshu':
        raise WebError('FOLLOW_TARGET_INVALID')
    if not xhs_enabled:
        raise WebError('XHS_COLLECTION_DISABLED')
    mentor = Mentor.model_validate(criteria)
    query = scoped_query(mentor, '招生 评价')[:93] + ' 最新'
    error = None
    try:
        records = await search_xhs_in_worker(task_store, follow['owner'], query)
    except XhsSearchUnavailable as failure:
        records, error = failure.records, failure.code
    evidence = []
    for item in records:
        text = item.get('match_text') or item.get('excerpt') or ''
        excerpt = identity_excerpt(mentor, text)
        if excerpt and source_url('xiaohongshu', item['url']):
            evidence.append((item['url'], item['title'], item['url'], excerpt))
    return evidence, error


def run_daily_wechat(store, *, now, owner_active, clock=None):
    batch = store.claim_daily_wechat(now=now)
    if not batch:
        return
    def owner_status(owner):
        try:
            return None if owner_active(owner) else 'FOLLOW_OWNER_INACTIVE'
        except sqlite3.Error:
            return 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    before = {follow['id']:owner_status(follow['owner']) for follow in batch['follows']}
    allowed = [follow for follow in batch['follows'] if before[follow['id']] is None]
    evidence, error = [], None
    if allowed:
        try:
            if store.werss_cooldown_until(now):
                store.defer_daily_wechat(batch)
                return
            if 'publisher_id' in allowed[0]['criteria']:
                allowed[0]['short_links'] = store.publisher_short_links(allowed[0]['owner'], allowed[0]['id'])
            evidence,error = asyncio.run(asyncio.wait_for(
                collect(allowed[0],task_store=None,xhs_enabled=False), timeout=300))
        except WebError as failure:
            error = failure.code
        except sqlite3.Error:
            error = 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
        except (TimeoutError,OSError):
            error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    if error in BUSY_CODES or error in {'FOLLOW_SOURCE_BUSY','ZHIHU_QUOTA_BUSY'}:
        store.defer_daily_wechat(batch)
        return
    if error and error not in PAUSE | {'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE','WERSS_AUTH_REQUIRED','WERSS_NOT_CONFIGURED','WERSS_RATE_LIMITED'}:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    results = []
    for follow in batch['follows']:
        for name in ('verified_articles','original_publishers'):
            if allowed and name in allowed[0]:
                follow[name] = allowed[0][name]
        status = before[follow['id']] or owner_status(follow['owner'])
        active = status is None
        failure = error if active else status
        items = [(key,title[:500],url,excerpt[:260]) for key,title,url,excerpt in evidence] if active else []
        results.append((follow,items,failure,failure in PAUSE))
    store.finish_daily_wechat(batch,results,now=int(clock()) if clock else now)


def run_due(store, *, task_store, xhs_enabled, clock=time.time, owner_active=can_run_background_job,
            zhihu_searcher=None):
    run_daily_wechat(store, now=int(clock()), owner_active=owner_active, clock=clock)
    follow = store.claim(now=int(clock()))
    if follow is None:
        return
    evidence, error = [], None
    try:
        if not owner_active(follow['owner']):
            error = 'FOLLOW_OWNER_INACTIVE'
        else:
            if follow['platform'] == 'wechat' and 'publisher_id' in follow['criteria']:
                follow['short_links'] = store.publisher_short_links(follow['owner'], follow['id'])
            evidence, error = asyncio.run(asyncio.wait_for(
                collect(follow, task_store=task_store, xhs_enabled=xhs_enabled, zhihu_searcher=zhihu_searcher), timeout=50,
            ))
            if not owner_active(follow['owner']):
                evidence, error = [], 'FOLLOW_OWNER_INACTIVE'
    except WebError as failure:
        error = failure.code
    except sqlite3.Error:
        evidence, error = [], 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    except (TimeoutError, OSError):
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    if error in BUSY_CODES or error in {'ZHIHU_QUOTA_BUSY', 'FOLLOW_SOURCE_BUSY'}:
        store.defer_busy(follow, now=int(clock()))
        return
    if error and error not in PAUSE | {'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'ZHIHU_FREE_QUOTA_UNAVAILABLE', 'WERSS_AUTH_REQUIRED', 'WERSS_NOT_CONFIGURED', 'WERSS_RATE_LIMITED'}:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    store.finish(follow, [(key, title[:500], url, excerpt[:260])
                          for key, title, url, excerpt in evidence],
                 error, now=int(clock()), pause=error in PAUSE)
