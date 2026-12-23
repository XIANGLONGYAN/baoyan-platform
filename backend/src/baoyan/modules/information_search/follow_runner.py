"""Collect a leased follow using the existing read-only evidence adapters."""

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
import time
from urllib.parse import urlsplit

from baoyan.accounts import can_run_background_job
from baoyan.modules.message_sources import wechat_operator
from baoyan.modules.message_sources.wechat_search import (
    UNIVERSITY_WECHAT_IDS, article_key, candidate_url, public_source_article_links, publisher_public_pages, reviewed_public_column, search_wechat,
    named_public_pages, publication_retry_key, university_article_links, verified_identity,
)
from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError
from baoyan.web_sources import WebError
from .api import Mentor, identity_excerpt, matches_follow_terms, scoped_query, source_url
from .wechat_invites import selected_publisher
from .wechat_delivery import publisher_bucket, university_column
from .xhs import XhsSearchUnavailable
from .xhs_queue import BUSY_CODES, search_xhs_in_worker

CAMPUS_NAMES = {
    'tju_yz': '天津大学研究生招生',
    'SJTUME-PG': '上海交通大学机械与动力工程学院研究生',
    'shsmuyzb': '上海交通大学医学院研究生招生',
}



PAUSE = {
    'OFFICIAL_ACCESS_RESTRICTED',
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'MODEL_QUOTA_OR_AUTH',
    'MODEL_NOT_CONFIGURED', 'WECHAT_SEARCH_CONFIGURATION', 'FOLLOW_TARGET_INVALID', 'XHS_COLLECTION_DISABLED',
    'FOLLOW_OWNER_INACTIVE', 'ZHIHU_NOT_CONFIGURED', 'ZHIHU_AUTH_REQUIRED',
}


def wechat_check_error(items, follow=None):
    statuses = {hit.read_status for hit in items}
    interrupted = []
    if follow and ('publisher_id' in follow['criteria'] or 'account' in follow['criteria']):
        interrupted = [url for hit in items
                       if hit.read_status == 'unavailable' and hit._read_interrupted and (url := candidate_url(hit.url))]
    if 'verification_required' in statuses:
        if follow is not None:
            for hit in items:
                if hit.read_status == 'verification_required' and (url := candidate_url(hit.url)):
                    follow['verification_url'] = url
                    follow['verification_pending'] = tuple(dict.fromkeys((*interrupted, *hit._pending_urls)))[:5]
                    break
        return 'VERIFICATION_REQUIRED'
    if 'unavailable' in statuses:
        # A transient failure after explicit verification is not confirmation.
        # Remember only the unread originals, never replace them by a new search.
        if follow and follow.get('verification_retry_url') and interrupted:
            follow['verification_url'] = interrupted[0]
            if interrupted[0] != follow['verification_retry_url']:
                follow['verification_pending'] = tuple(interrupted[1:])[:5]
        return 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    return None


async def _resume_targeted(follow, url, *, check_pending=None, **options):
    # Recheck exactly the challenged original before touching any later links.
    # A repeated challenge rotates the token but keeps the same remaining batch.
    retry_options = options.copy()
    retry_options.pop('short_links', None)
    if follow.get('verified_retry_article'):
        retry_options['verified_retry_article'] = follow['verified_retry_article']
    result = await search_wechat('', direct_urls=(url,), **retry_options)
    pending = follow.get('verification_pending', ())
    if not pending or not result.items or result.items[0].url != url:
        return result
    first = result.items[0]
    if first.read_status == 'verification_required':
        first._pending_urls = pending
        return result
    if not verified_identity(first):
        return result
    pending = tuple(other for other in pending if article_key(other) != first.source_key())
    if not pending:
        return result
    # The original can take long enough for this authorization to change.
    if check_pending is not None and not check_pending():
        return result
    try:
        rest = await search_wechat('', direct_urls=pending, **options)
    except WebError as error:
        # A tail made up entirely of other publishers must not lose the
        # original we have already verified for this subscription.
        if error.code == 'FOLLOW_TEMPORARILY_UNAVAILABLE':
            return result
        raise
    result.items.extend(hit for hit in rest.items if hit.source_key() != first.source_key())
    return result


def wechat_evidence(follow, hits):
    if follow.get('recurring') and ('publisher_id' in follow['criteria'] or 'account' in follow['criteria']):
        follow['public_publication_check'] = True
    follow['original_publishers'] = {hit.url: hit._publisher_id for hit in hits}
    follow['verified_articles'] = {
        (json.dumps(hit.source_key()), hit.url): hit for hit in hits if hit._article_key and hit.verified_publisher_id
    }
    return [(json.dumps(hit.source_key()), hit.title, hit.url, hit.excerpt or '') for hit in hits]


async def collect_zhihu(query, searcher, *, since=None, checked_at=None):
    if searcher is None:
        raise WebError('ZHIHU_NOT_CONFIGURED')
    if not isinstance(query, str) or not 2 <= len(query) <= 96:
        raise WebError('FOLLOW_TARGET_INVALID')
    terms = query.split()
    evidence = []
    try:
        hits = await searcher.search(query, count=3)
    except ZhihuSearchError as failure:
        reason = str(failure)
        if reason in {'ZHIHU_HTTP_401', 'ZHIHU_HTTP_403', 'ZHIHU_API_20001'}:
            reason = 'ZHIHU_AUTH_REQUIRED'
        raise WebError(reason) from None
    for hit in hits:
        created = getattr(hit, 'created_at', None)
        if type(created) is int and created > 0 and (
                (since is not None and created < since) or (checked_at is not None and created > checked_at)):
            continue
        if not hit.excerpt or not matches_follow_terms(terms, hit.title, hit.excerpt) or not source_url('zhihu', hit.url):
            continue
        url = urlsplit(hit.url)
        key = hashlib.sha256((url.netloc + url.path.rstrip('/')).encode()).hexdigest()
        evidence.append((key, hit.title, hit.url, hit.excerpt))
    return evidence, None


def publisher_terms(criteria):
    fields = ('school', 'department', 'topic', 'publisher_topics', 'keywords')
    terms=[]
    for key in fields:
        value=criteria.get(key)
        for term in (value if isinstance(value,list) else [value]):
            if isinstance(term,str) and term.strip() and term.strip() not in terms:
                terms.append(term.strip())
    return terms


def publisher_query(name, criteria):
    terms=publisher_terms(criteria)
    return ' '.join([name,*terms,'公众号 最新文章'])[:105]


def _history_keys(options):
    history = options.get('short_links') or {}
    return set(history) | {json.dumps(article_key(url)) for url in history.values() if candidate_url(url)}


async def search_unlisted_publisher(criteria, options, *, checked_at=None, follow=None):
    # Optional operator-reviewed pages supplement discovery without changing account classification.
    pages = publisher_public_pages().get(criteria.get('publisher_id') or options.get('publisher_id'), [])
    public_only = criteria.get('public_column_only') is True
    if criteria.get('university_column_url') and (
            not public_only or university_column(criteria, pages) != criteria['university_column_url']):
        raise WebError('FOLLOW_TARGET_INVALID')
    if public_only and not reviewed_public_column(pages):
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
    if not pages:
        known_directory_article = False
        cutoff = criteria.get('follow_started_at')
        if (criteria.get('unlisted_publisher') and type(checked_at) is int and type(cutoff) is int
                and not publisher_terms(criteria)):
            publisher = wechat_operator.find_publisher(criteria['name'])
            if publisher and publisher.identifier == options.get('publisher_id'):
                skipped = _history_keys(options)
                lead = await wechat_operator.original(publisher, skip_keys=skipped, now=checked_at)
                known_directory_article = bool(lead and not lead.items and lead._matched_history)
                if lead and (wechat_check_error(lead.items) == 'VERIFICATION_REQUIRED' or any(
                        hit._published_at > cutoff and json.dumps(hit.source_key()) not in skipped
                        for hit in lead.items)):
                    return lead
        try:
            return await _search_unlisted_original(criteria, options, checked_at=checked_at)
        except WebError as error:
            # The public directory can still deliver a future article without
            # an index. Keep reporting the configuration error on this run.
            if (known_directory_article and error.code == 'MODEL_NOT_CONFIGURED'
                    and follow is not None and follow.get('recurring')):
                follow['reviewed_history_only'] = True
            raise
    progress = None
    position = criteria.get('reviewed_detail_position') if public_only and checked_at is not None else None
    deferred = position.get('undated', []) if isinstance(position, dict) else []
    if (public_only and follow is not None and checked_at is not None
            and any('detail_selector' in page for page in pages)):
        progress = {'previous': criteria.get('reviewed_detail_position')}
    public = None
    urls = {}
    try:
        # Scheduled column-only reads have no index fallback. Allow sequential
        # originals to finish within run_due's 50s limit, reserving cleanup time.
        scheduled_column = public_only and checked_at is not None and follow and follow.get('recurring')
        async with asyncio.timeout(42 if scheduled_column else 12):
            skipped = _history_keys(options) if checked_at is not None else ()
            baseline = criteria.get('reviewed_baseline')
            if (baseline and checked_at is not None and follow and follow.get('recurring')
                    and named_public_pages(criteria['name']) == {criteria['publisher_id']: pages}):
                skipped.update(_history_keys({'short_links': baseline}))
            urls = await asyncio.to_thread(public_source_article_links, pages, skip_keys=skipped,
                                           **({'strict_host': True} if any('publisher_name' in p for p in pages) else {}),
                                           **({'deferred': deferred} if deferred else {}),
                                           **({'progress': progress} if progress is not None else {}))
            if not urls and progress and progress.get('unlinked') and progress.get('next'):
                follow['reviewed_detail_position'] = progress['next']
                raise WebError('FOLLOW_NO_VERIFIED_ARTICLES')
            if urls:
                public = await search_wechat('', direct_urls=list(urls), allow_unlisted_publisher=True,
                                             skip_keys=skipped, **options)
    except WebError as error:
        if public_only and error.code in ('FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'FOLLOW_NO_VERIFIED_ARTICLES'):
            raise
        if (public_only or checked_at is not None) and error.code in PAUSE:
            raise
    except (TimeoutError, OSError):
        pass
    if public_only:
        # This configured source checks only the publisher's reviewed public
        # listing. A challenge on its own original still follows normal handling.
        if public and (public.items or public._matched_history):
            if progress and progress.get('next') and progress.get('required'):
                verified = {json.dumps(article_key(hit.url)) for hit in public.items
                            if verified_identity(hit) and hit.verified_publisher_id == options.get('publisher_id')}
                if progress['required'] <= skipped | verified:
                    follow['reviewed_detail_position'] = progress['next']
            return public
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
    if checked_at is not None and public and wechat_check_error(public.items) == 'VERIFICATION_REQUIRED':
        return public
    # Prefer an independently verified new original from a reviewed public page.
    # If the page only has known or historical articles, use normal discovery.
    cutoff = criteria.get('follow_started_at')
    known = options.get('short_links') or {}
    if public and isinstance(cutoff, int) and checked_at is not None and any(
        verified_identity(hit) and hit.verified_publisher_id == options.get('publisher_id')
        and type(hit._published_at) is int and cutoff < hit._published_at <= checked_at
        and json.dumps(hit.source_key()) not in known for hit in public.items
    ):
        return public
    # A dated old original already checked on the public page may also rank
    # first in the live index. Skip that exact article, not the index search.
    checked = {}
    if public and type(cutoff) is int and type(checked_at) is int:
        checked = {json.dumps(hit.source_key()): hit.url for hit in public.items
                   if verified_identity(hit) and hit.verified_publisher_id == options.get('publisher_id')
                   and type(hit._published_at) is int and 0 < hit._published_at <= cutoff}
        if checked:
            options = {**options, 'short_links': {**known, **checked}}
    # A usable public result survives normal search outage.
    try:
        normal = await asyncio.wait_for(_search_unlisted_original(criteria, options, checked_at=checked_at), timeout=32)
    except (WebError, TimeoutError, OSError) as failure:
        # A reviewed column consisting solely of this subscription's verified
        # articles was actually read, even if the broader index is offline.
        # A missing page, a new unverified URL, or a revoked mapping is different.
        if (isinstance(failure, WebError) and failure.code == 'MODEL_INSUFFICIENT_BALANCE'
                and checked_at is not None and follow is not None and follow.get('recurring')
                and public and public._matched_history and not public.items and urls
                and all(json.dumps(article_key(url)) in skipped for url in urls)
                and named_public_pages(criteria['name']) == {criteria['publisher_id']: pages}):
            raise WebError('FOLLOW_REVIEWED_HISTORY_ONLY') from None
        if checked_at is not None and isinstance(failure, WebError) and failure.code in PAUSE:
            # Keep a healthy, owner-matched reviewed page on its usual schedule
            # without pretending the unavailable discovery index also succeeded.
            if (failure.code == 'MODEL_NOT_CONFIGURED' and follow is not None and follow.get('recurring')
                    and public and urls and (public._matched_history or checked)
                    and all(hit.url in checked.values() and hit.publisher == criteria['name'] for hit in public.items)
                    and all(json.dumps(article_key(url)) in skipped or url in checked.values() for url in urls)
                    and named_public_pages(criteria['name']) == {criteria['publisher_id']: pages}):
                follow['reviewed_history_only'] = True
                # A school may add pre-subscription articles to its archive.
                # Save their verified keys once, preserving the index error.
                if checked:
                    return public
            raise
        if public and any(verified_identity(hit) for hit in public.items):
            return public
        if isinstance(failure, WebError):
            raise
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE') from None
    if not public or (checked_at is not None and normal and wechat_check_error(normal.items) == 'VERIFICATION_REQUIRED'):
        return normal
    if not normal:
        return public
    merged = {}
    for hit in [*public.items, *normal.items]:
        key = hit.source_key()
        previous = merged.get(key)
        if previous is None or (not verified_identity(previous) and verified_identity(hit)):
            merged[key] = hit
    result = type(public)(items=list(merged.values()))
    result._matched_history = public._matched_history or normal._matched_history
    return result


async def _supplement_stale_index(criteria, options, result, skipped, checked_at, deadline):
    # The index can rank a years-old original first. Make one dated attempt
    # without re-reading the same originals or extending the worker lease.
    remaining = min(12, deadline - asyncio.get_running_loop().time())
    if remaining <= 0:
        return result
    date = datetime.fromtimestamp(checked_at, timezone(timedelta(hours=8)))
    query = ' '.join([criteria['name'], f'{date.year}年{date.month}月', *publisher_terms(criteria)])[:105]
    attempted = skipped.copy()
    for hit in result.items:
        attempted.update((json.dumps(hit.source_key()), json.dumps(article_key(hit.url))))
    try:
        recent = await asyncio.wait_for(search_wechat(
            query, allow_unlisted_publisher=True, skip_keys=attempted, **options,
        ), timeout=remaining)
    except WebError as error:
        if error.code in PAUSE or not result.items:
            raise
        return result
    except (TimeoutError, OSError):
        if not result.items:
            raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE') from None
        return result
    existing = {hit.source_key() for hit in result.items}
    result.items.extend(hit for hit in recent.items if hit.source_key() not in existing)
    return result


async def _search_unlisted_original(criteria, options, *, checked_at=None):
    query = publisher_query(criteria['name'], criteria)
    cutoff = criteria.get('follow_started_at')
    scheduled = type(cutoff) is int and type(checked_at) is int
    skipped = _history_keys(options) if scheduled else set()
    deadline = asyncio.get_running_loop().time() + 30
    result = None
    search_error = None
    try:
        result = await search_wechat(query, allow_unlisted_publisher=True, skip_keys=skipped, **options)
    except WebError as error:
        if error.code != 'FOLLOW_TEMPORARILY_UNAVAILABLE':
            raise
        search_error = error
    if result:
        verified = [hit for hit in result.items if verified_identity(hit)]
        if wechat_check_error(result.items) == 'VERIFICATION_REQUIRED':
            return result
        if verified or result._matched_history:
            if not scheduled or any(type(hit._published_at) is int and cutoff < hit._published_at <= checked_at
                                    and json.dumps(hit.source_key()) not in skipped for hit in verified):
                return result
            return await _supplement_stale_index(criteria, options, result, skipped, checked_at, deadline)

    async def read_public_links():
        references = await university_article_links(criteria.get('publisher_search_term') or criteria['name'])
        attempted = {hit.url for hit in result.items} if result else set()
        references = [url for url in references or () if candidate_url(url) not in attempted]
        if references:
            return await search_wechat('', direct_urls=references, allow_unlisted_publisher=True,
                                       skip_keys=skipped, **options)
        return None

    try:
        alternative = await asyncio.wait_for(read_public_links(), timeout=14)
        if alternative and (alternative._matched_history or any(verified_identity(hit) for hit in alternative.items)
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


async def collect(follow, *, task_store, xhs_enabled, zhihu_searcher=None, check_pending=None):
    criteria = follow['criteria']
    if follow['platform'] == 'wechat':
        retry_url = candidate_url(follow['verification_retry_url']) if follow.get('verification_retry_url') else None
        if 'topic' in criteria:
            topic = criteria['topic']
            if retry_url:
                result = await search_wechat('', direct_urls=(retry_url,))
            else:
                result = await search_wechat(f'{topic} 保研 推免 招生通知')
            matching = []
            for hit in result.items:
                text = hit.title + ' ' + (hit.excerpt or '')
                if (hit.read_status == 'readable' and hit.bucket in ('selected', 'university')
                        and source_url('wechat', hit.url) and all(word in text for word in topic.split())
                        and any(word in text for word in ('保研', '推免', '夏令营', '招生'))):
                    matching.append(hit)
            return wechat_evidence(follow, matching), wechat_check_error(result.items, follow)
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
            chosen = criteria.get('university_column_url')
            if recurring and criteria.get('public_column_only') and not chosen and not unlisted:
                # Earlier column-only tasks have no pinned URL. Accept only
                # today's exact named university listing, never broad search.
                chosen = university_column(criteria)
                if not chosen:
                    raise WebError('FOLLOW_TARGET_INVALID')
                criteria = {**criteria, 'university_column_url': chosen}
            if recurring and criteria.get('public_column_only') and unlisted and bucket != 'unverified':
                raise WebError('FOLLOW_TARGET_INVALID')
            if chosen and (not recurring or not criteria.get('public_column_only') or bucket != 'university'
                           or university_column(criteria) != chosen):
                raise WebError('FOLLOW_TARGET_INVALID')
            options = {'publisher_id': publisher, 'short_links': follow.get('short_links')}
            if retry_url:
                result = await _resume_targeted(follow, retry_url, check_pending=check_pending, allow_unlisted_publisher=unlisted, **options)
            elif chosen or unlisted or (recurring and bucket == 'university' and
                              publisher in named_public_pages(criteria['name'])):
                if recurring and criteria.get('public_column_only') is True and check_pending is not None:
                    options['check_pending'] = check_pending
                result = await search_unlisted_publisher(
                    criteria, options, checked_at=follow.get('checked_at') if recurring else None, follow=follow,
                )
            else:
                if recurring and follow.get('short_links'):
                    options['skip_keys'] = _history_keys(options)
                result = await search_wechat(publisher_query(criteria['name'], criteria), **options)
            if selected_only and (not selected_publisher(publisher) or any(
                hit.read_status == 'readable' and (hit.bucket != 'selected' or hit.follow_account != 'biz:' + publisher)
                for hit in result.items
            )):
                raise WebError('FOLLOW_TARGET_INVALID')
            if recurring and publisher_bucket(follow['target'], criteria) != bucket:
                raise WebError('FOLLOW_TARGET_INVALID')
            if chosen and university_column(criteria) != chosen:
                raise WebError('FOLLOW_TARGET_INVALID')
            hits = [hit for hit in result.items if hit.read_status == 'readable'
                    and source_url('wechat', hit.url) and (hit.bucket != 'unverified' or
                        (unlisted and verified_identity(hit) and hit.verified_publisher_id == publisher))
                    and (not recurring or (hit.verified_publisher_id == publisher and hit.bucket == bucket))]
            error = wechat_check_error(result.items, follow)
            if not error and follow.get('reviewed_history_only'):
                error = 'MODEL_NOT_CONFIGURED'
            if recurring and not hits and not error and not result._matched_history:
                error = 'FOLLOW_NO_VERIFIED_ARTICLES'
            if recurring and result._matched_history:
                follow['matched_publisher_history'] = True
            return wechat_evidence(follow, hits), error
        account = criteria.get('account')
        evidence_url = UNIVERSITY_WECHAT_IDS.get(account)
        if not evidence_url or account not in CAMPUS_NAMES:
            raise WebError('FOLLOW_TARGET_INVALID')
        if retry_url:
            result = await _resume_targeted(follow, retry_url, check_pending=check_pending, campus_alias=account)
        else:
            result = await search_wechat(publisher_query(CAMPUS_NAMES[account], criteria), campus_alias=account)
        hits = [hit for hit in result.items if hit.read_status == 'readable'
                and hit.evidence_url == evidence_url and source_url('wechat', hit.url)]
        error = wechat_check_error(result.items, follow)
        if follow.get('recurring') and not hits and not error:
            # Alias searches also drop every result when only other accounts match.
            error = 'FOLLOW_NO_VERIFIED_ARTICLES'
        return wechat_evidence(follow, hits), error

    if follow['platform'] == 'zhihu':
        return await collect_zhihu(criteria.get('query'), zhihu_searcher,
                                   since=follow.get('zhihu_since'), checked_at=follow.get('checked_at'))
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
            zhihu_searcher=None, verification=None, wechat_only=None):
    checked_at = int(clock())
    follow = store.claim(now=checked_at, verification=verification, wechat_only=wechat_only)
    if follow is None:
        return False
    follow['checked_at'] = checked_at
    evidence, error = [], None
    try:
        if not owner_active(follow['owner']):
            error = 'FOLLOW_OWNER_INACTIVE'
        else:
            if follow['platform'] == 'wechat' and 'publisher_id' in follow['criteria']:
                history = store.publisher_recent_links if follow.get('recurring') else store.publisher_short_links
                # A reviewed listing can span many more than 48 originals. Keep
                # a bounded subscription-local lookup without adding network reads.
                reviewed = follow.get('recurring') and follow['criteria'].get('public_column_only') is True
                follow['short_links'] = history(follow['owner'], follow['id'], **({'reviewed': True} if reviewed else {}))
            def check_pending():
                if not owner_active(follow['owner']):
                    raise WebError('FOLLOW_OWNER_INACTIVE')
                return store.owns_recheck(follow, now=int(clock()))

            evidence, error = asyncio.run(asyncio.wait_for(
                collect(follow, task_store=task_store, xhs_enabled=xhs_enabled, zhihu_searcher=zhihu_searcher,
                        check_pending=check_pending), timeout=50,
            ))
            if not owner_active(follow['owner']):
                evidence, error = [], 'FOLLOW_OWNER_INACTIVE'
    except WebError as failure:
        error = failure.code
        follow['transport_failed'] = error in ('WEB_UNAVAILABLE', 'OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_DNS_FAILED')
        if error in ('WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE') and 'topic' not in follow['criteria']:
            follow['verification_url'] = follow.get('verification_retry_url')
    except sqlite3.Error:
        evidence, error = [], 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    except OSError as failure:
        follow['transport_failed'] = isinstance(failure, (TimeoutError, ConnectionError))
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
        if follow.get('verification_retry_url') and 'topic' not in follow['criteria']:
            follow['verification_url'] = follow.get('verification_retry_url')
    if error == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE' and follow['platform'] == 'wechat':
        # No permission decision was obtained. Keep the saved batch and require
        # a fresh account check before retrying, even if the articles were read.
        store.defer_busy(follow, now=int(clock()), error=error)
        return True
    if error in BUSY_CODES or error == 'ZHIHU_QUOTA_BUSY':
        store.defer_busy(follow, now=int(clock()))
        return True
    if error and error not in PAUSE | {
        'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE', 'FOLLOW_NO_VERIFIED_ARTICLES', 'FOLLOW_REVIEWED_HISTORY_ONLY',
        'ZHIHU_FREE_QUOTA_UNAVAILABLE',
    }:
        error = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    checked = int(clock())
    if evidence and follow.get('public_publication_check'):
        dated, undated = [], []
        for item in evidence:
            hit = follow['verified_articles'].get((item[0], item[2]))
            if hit and type(hit._published_at) is int and 0 < hit._published_at <= checked:
                dated.append(item)
            elif hit:
                undated.append(publication_retry_key(hit.url))
        # Deliver the verified subset without counting undated/future articles as checked.
        if len(dated) != len(evidence) and not error:
            error = 'FOLLOW_PUBLICATION_TIME_UNAVAILABLE'
            if (undated and follow.get('recurring') and follow['criteria'].get('public_column_only') is True
                    and not follow.get('verification_retry_url')):
                # Recheck the same details once before rotating. Neither a retry
                # hint nor a rotated detail is evidence that a post was delivered.
                previous = follow['criteria'].get('reviewed_detail_position') or {}
                pending = previous.get('undated', [])
                position = follow.get('reviewed_detail_position') if set(pending).intersection(undated) else None
                queue = [key for key in pending if key not in undated] + undated
                follow['reviewed_detail_position'] = {**(position or previous), 'undated': queue[-24:]}
        evidence = dated
    store.finish(follow, [(key, title[:500], url, excerpt[:260])
                          for key, title, url, excerpt in evidence],
                 error, now=checked, pause=(error in PAUSE and not follow.get('reviewed_history_only')) or (
                     error == 'FOLLOW_TEMPORARILY_UNAVAILABLE' and bool(follow.get('verification_url'))))
    return True
