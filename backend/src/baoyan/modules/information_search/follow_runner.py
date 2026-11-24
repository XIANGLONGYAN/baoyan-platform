"""Collect one due follow per tick using existing read-only evidence adapters."""

import asyncio
import hashlib
import json
import sqlite3
import time
from urllib.parse import urlsplit

from baoyan.accounts import can_run_background_job
from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, search_wechat
from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError
from baoyan.web_sources import WebError
from .api import Mentor, compact, identity_excerpt, scoped_query, source_url
from .wechat_delivery import publisher_bucket
from .follow_api import CAMPUS_NAMES
from .xhs import XhsSearchUnavailable
from .xhs_queue import BUSY_CODES, search_xhs_in_worker


PAUSE = {
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'MODEL_QUOTA_OR_AUTH',
    'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'FOLLOW_TARGET_INVALID', 'XHS_COLLECTION_DISABLED',
    'FOLLOW_OWNER_INACTIVE', 'ZHIHU_NOT_CONFIGURED', 'ZHIHU_AUTH_REQUIRED',
}


def wechat_error(items):
    statuses = {hit.read_status for hit in items}
    if 'verification_required' in statuses:
        return 'VERIFICATION_REQUIRED'
    if 'unavailable' in statuses:
        return 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    return None


def wechat_evidence(follow, hits):
    evidence = []
    verified = {}
    for hit in hits:
        key = json.dumps(hit.source_key())
        evidence.append((key, hit.title, hit.url, hit.excerpt or ''))
        if hit._article_key and hit.verified_publisher_id:
            verified[(key, hit.url)] = hit
    follow['verified_articles'] = verified
    return evidence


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


async def collect(follow, *, task_store, xhs_enabled, zhihu_searcher=None):
    criteria = follow['criteria']
    if follow['platform'] == 'wechat':
        if follow['target'].startswith('biz:'):
            publisher = criteria.get('publisher_id')
            bucket = publisher_bucket(follow['target'], criteria)
            if not bucket:
                raise WebError('FOLLOW_TARGET_INVALID')
            result = await search_wechat(f"{follow['label']} {publisher} 推免 夏令营 最新通知")
            if publisher_bucket(follow['target'], criteria) != bucket:
                raise WebError('FOLLOW_TARGET_INVALID')
            matching = [hit for hit in result.items if hit.read_status == 'readable'
                        and hit.verified_publisher_id == publisher and hit.bucket == bucket
                        and source_url('wechat', hit.url)]
            error = wechat_error(result.items)
            if not matching and not error:
                error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
            return wechat_evidence(follow, matching), error
        if 'topic' in criteria:
            topic = criteria['topic']
            result = await search_wechat(f'{topic} 保研 推免 招生通知')
            evidence = []
            for hit in result.items:
                text = hit.title + ' ' + (hit.excerpt or '')
                if (hit.read_status == 'readable' and hit.bucket in ('selected', 'university')
                        and source_url('wechat', hit.url) and all(word in text for word in topic.split())
                        and any(word in text for word in ('保研','推免','夏令营','招生'))):
                    evidence.append(hit)
            return wechat_evidence(follow, evidence), wechat_error(result.items)
        account = criteria['account']
        evidence_url = UNIVERSITY_WECHAT_IDS.get(account)
        if not evidence_url or account not in CAMPUS_NAMES:
            raise WebError('FOLLOW_TARGET_INVALID')
        result = await search_wechat(f'{CAMPUS_NAMES[account]} 推免 夏令营 最新通知', campus_alias=account)
        evidence = [hit for hit in result.items if hit.read_status == 'readable'
                    and hit.evidence_url == evidence_url and source_url('wechat', hit.url)]
        return wechat_evidence(follow, evidence), wechat_error(result.items)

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


def run_due(store, *, task_store, xhs_enabled, clock=time.time, owner_active=can_run_background_job,
            zhihu_searcher=None):
    follow = store.claim(now=int(clock()))
    if follow is None:
        return
    evidence, error = [], None
    try:
        if not owner_active(follow['owner']):
            error = 'FOLLOW_OWNER_INACTIVE'
        else:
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
    if error in BUSY_CODES or error == 'ZHIHU_QUOTA_BUSY':
        store.defer_busy(follow, now=int(clock()))
        return
    if error and error not in PAUSE | {'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'ZHIHU_FREE_QUOTA_UNAVAILABLE'}:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    store.finish(follow, [(key, title[:500], url, excerpt[:260])
                          for key, title, url, excerpt in evidence],
                 error, now=int(clock()), pause=error in PAUSE)
