"""Collect one due follow per tick using existing read-only evidence adapters."""

import asyncio
import json
import sqlite3
import time

from baoyan.accounts import can_run_background_job
from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, article_key, search_wechat
from baoyan.web_sources import WebError
from .api import Mentor, identity_excerpt, scoped_query, source_url
from .follow_api import CAMPUS_NAMES
from .xhs import XhsSearchUnavailable
from .xhs_queue import BUSY_CODES, search_xhs_in_worker


PAUSE = {
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'MODEL_QUOTA_OR_AUTH',
    'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'FOLLOW_TARGET_INVALID', 'XHS_COLLECTION_DISABLED',
    'FOLLOW_OWNER_INACTIVE',
}


async def collect(follow, *, task_store, xhs_enabled):
    criteria = follow['criteria']
    if follow['platform'] == 'wechat':
        if 'topic' in criteria:
            topic = criteria['topic']
            result = await search_wechat(f'{topic} 保研 推免 招生通知')
            evidence = []
            for hit in result.items:
                text = hit.title + ' ' + (hit.excerpt or '')
                if (hit.read_status == 'readable' and hit.bucket in ('selected', 'university')
                        and source_url('wechat', hit.url) and all(word in text for word in topic.split())
                        and any(word in text for word in ('保研', '推免', '夏令营', '招生'))):
                    evidence.append((json.dumps(article_key(hit.url)), hit.title, hit.url, hit.excerpt or ''))
            return evidence, ('VERIFICATION_REQUIRED' if any(
                hit.read_status == 'verification_required' for hit in result.items) else None)
        if 'publisher_id' in criteria:
            result = await search_wechat(criteria['name'] + ' 推免 夏令营 最新通知', publisher_id=criteria['publisher_id'])
            evidence = [(json.dumps(article_key(hit.url)), hit.title, hit.url, hit.excerpt or '')
                        for hit in result.items if hit.read_status == 'readable' and hit.bucket != 'unverified'
                        and source_url('wechat', hit.url)]
            return evidence, ('VERIFICATION_REQUIRED' if any(
                hit.read_status == 'verification_required' for hit in result.items) else None)
        account = criteria['account']
        evidence_url = UNIVERSITY_WECHAT_IDS.get(account)
        if not evidence_url or account not in CAMPUS_NAMES:
            raise WebError('FOLLOW_TARGET_INVALID')
        result = await search_wechat(f'{CAMPUS_NAMES[account]} 推免 夏令营 最新通知', campus_alias=account)
        evidence = [(json.dumps(article_key(hit.url)), hit.title, hit.url, hit.excerpt or '')
                    for hit in result.items if hit.read_status == 'readable'
                    and hit.evidence_url == evidence_url and source_url('wechat', hit.url)]
        return evidence, ('VERIFICATION_REQUIRED' if any(
            hit.read_status == 'verification_required' for hit in result.items) else None)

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


def run_due(store, *, task_store, xhs_enabled, clock=time.time, owner_active=can_run_background_job):
    follow = store.claim(now=int(clock()))
    if follow is None:
        return
    evidence, error = [], None
    try:
        if not owner_active(follow['owner']):
            error = 'FOLLOW_OWNER_INACTIVE'
        else:
            evidence, error = asyncio.run(asyncio.wait_for(
                collect(follow, task_store=task_store, xhs_enabled=xhs_enabled), timeout=50,
            ))
            if not owner_active(follow['owner']):
                evidence, error = [], 'FOLLOW_OWNER_INACTIVE'
    except WebError as failure:
        error = failure.code
    except sqlite3.Error:
        evidence, error = [], 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    except (TimeoutError, OSError):
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    if error in BUSY_CODES:
        store.defer_busy(follow, now=int(clock()))
        return
    if error and error not in PAUSE | {'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'}:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    store.finish(follow, [(key, title[:500], url, excerpt[:260])
                          for key, title, url, excerpt in evidence],
                 error, now=int(clock()), pause=error in PAUSE)
