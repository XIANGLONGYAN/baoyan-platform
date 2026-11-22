"""Collect one due follow per tick using existing read-only evidence adapters."""

import asyncio
import json
import time

from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, article_key, search_wechat
from baoyan.web_sources import WebError
from .api import Mentor, identity_excerpt, scoped_query, source_url
from .follow_api import CAMPUS_NAMES
from .xhs import XhsSearchUnavailable, search_xhs


PAUSE = {
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'MODEL_QUOTA_OR_AUTH',
    'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'FOLLOW_TARGET_INVALID', 'XHS_COLLECTION_DISABLED',
}


async def collect(follow, *, xhs_enabled):
    criteria = follow['criteria']
    if follow['platform'] == 'wechat':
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
        records = await search_xhs(follow['owner'], query)
    except XhsSearchUnavailable as failure:
        records, error = failure.records, failure.code
    evidence = []
    for item in records:
        text = item.get('match_text') or item.get('excerpt') or ''
        excerpt = identity_excerpt(mentor, text)
        if excerpt and source_url('xiaohongshu', item['url']):
            evidence.append((item['url'], item['title'], item['url'], excerpt))
    return evidence, error


def run_due(store, *, xhs_enabled, clock=time.time):
    follow = store.claim(now=int(clock()))
    if follow is None:
        return
    evidence, error = [], None
    try:
        evidence, error = asyncio.run(asyncio.wait_for(collect(follow, xhs_enabled=xhs_enabled), timeout=50))
    except WebError as failure:
        error = failure.code
    except (TimeoutError, OSError):
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    if error and error not in PAUSE:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    store.finish(follow, [(key, title[:500], url, excerpt[:260])
                          for key, title, url, excerpt in evidence],
                 error, now=int(clock()), pause=error in PAUSE)
