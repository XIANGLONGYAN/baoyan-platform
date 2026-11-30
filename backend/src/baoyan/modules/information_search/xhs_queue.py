"""Run all workbench XHS evidence searches through the existing durable worker."""

import asyncio
from datetime import datetime, timezone
from urllib.parse import urlsplit

from ..xiaohongshu.schemas import (
    ExecutionOutcome, Issue, Limits, ResearchRequest, ResearchResult, SourceRecord,
    TERMINAL_STATUSES,
)
from ..xiaohongshu.store import MAX_ACTIVE_PER_OWNER, MAX_ACTIVE_TOTAL, TaskCapacityExceeded, login_issue
from .xhs import DEADLINE_SECONDS, MAX_READS, XhsSearchUnavailable, _evidence_text, query_terms, search_xhs

WAIT_SECONDS = 42
BUSY_CODES = frozenset({'TASK_LIMIT_REACHED', 'XHS_WORKER_BUSY'})


def _submit(store, owner, query, *, link=None):
    query = ' '.join(query.split())
    if not owner or not 1 <= len(query) <= 96:
        raise XhsSearchUnavailable('SEARCH_QUERY_INVALID', [])
    request = ResearchRequest(
        mode='collect',
        keywords=[query],
        limits=Limits(max_searches=1, max_notes=MAX_READS, max_tool_calls=2 + MAX_READS,
                      timeout_seconds=DEADLINE_SECONDS + 1),
    )
    try:
        record, _ = store.create(
            request, owner, max_active_per_owner=MAX_ACTIVE_PER_OWNER,
            max_active_total=MAX_ACTIVE_TOTAL, evidence_only=True, evidence_link=link,
        )
    except TaskCapacityExceeded:
        raise XhsSearchUnavailable('TASK_LIMIT_REACHED', []) from None
    return record


def _evidence(record):
    if record is None:
        raise XhsSearchUnavailable('XHS_WORKER_UNAVAILABLE', [])
    sources = []
    keywords, topics, years = query_terms(record.request.keywords[0])
    terms = tuple(sorted(years)) or topics or keywords
    for source in record.result.sources:
        readable = source.detail_read and bool(source.text)
        sources.append({
            'platform': 'xiaohongshu', 'title': source.title, 'url': source.source_url,
            'excerpt': _evidence_text(source.text, terms) if readable else '',
            'match_text': source.text if readable else '', 'read_status': 'readable' if readable else 'excerpt_only',
            'text_truncated': source.text_truncated,
        })
    issue = record.error.code if record.error else login_issue(record)
    if issue or record.status in {'cancelled', 'interrupted', 'failed'}:
        raise XhsSearchUnavailable(issue or 'XHS_WORKER_UNAVAILABLE', sources)
    return sources


async def run_evidence_task(request, *, on_progress, owner):
    records = []
    issue = None
    try:
        # Owner and query admission are checked before the task enters the private worker.
        records = await search_xhs(owner, request.keywords[0])
    except XhsSearchUnavailable as error:
        records = error.records
        issue = Issue(code=error.code, message='小红书证据采集暂未完成。')
    now = datetime.now(timezone.utc).isoformat()
    result = ResearchResult(sources=[
        SourceRecord(note_id=urlsplit(item['url']).path.rsplit('/', 1)[-1], title=item['title'],
                     source_url=item['url'], text=item.get('read_text') or item.get('match_text'),
                     detail_read=bool(item.get('match_text')), fetched_at=now,
                     text_truncated=item.get('text_truncated') is True,
                     queries=[request.keywords[0]])
        for item in records
    ])
    result.counts.notes_read = sum(source.detail_read for source in result.sources)
    await on_progress('collecting', result)
    return ExecutionOutcome(status=('partial' if records else 'failed') if issue else 'succeeded',
                            result=result, error=issue)


async def _wait_for_worker(store, enqueue, owner, record, *, disconnected=None, retain_login_recovery=False):
    try:
        try:
            enqueue(record.id)
        except Exception:
            store.finish(record.id, 'failed', ResearchResult(),
                         Issue(code='QUEUE_UNAVAILABLE', message='小红书任务队列暂不可用。'))
            raise XhsSearchUnavailable('QUEUE_UNAVAILABLE', []) from None
        try:
            async with asyncio.timeout(WAIT_SECONDS):
                while True:
                    if disconnected is not None and await disconnected():
                        raise asyncio.CancelledError
                    latest = store.get(record.id, owner, include_evidence=True)
                    if latest is None or latest.status in TERMINAL_STATUSES:
                        return latest
                    await asyncio.sleep(.15)
        except TimeoutError:
            latest = store.request_cancel(record.id, owner, include_evidence=True)
            # A worker completion winning the timeout race still supplies its result.
            if latest and latest.status in {'succeeded', 'partial', 'failed', 'interrupted'}:
                return latest
            raise XhsSearchUnavailable('XHS_WORKER_BUSY', []) from None
    except asyncio.CancelledError:
        store.request_cancel(record.id, owner, include_evidence=True)
        raise
    finally:
        if not retain_login_recovery:
            store.discard_evidence(record.id, owner)


async def search_queued_xhs(store, enqueue, owner, query, *, retain_login_recovery=False):
    """Admit one HTTP request; timeout or cancellation stops its own task."""
    record = _submit(store, owner, query)
    keep = False
    try:
        result = await _wait_for_worker(store, enqueue, owner, record, retain_login_recovery=retain_login_recovery)
        try:
            return _evidence(result)
        except XhsSearchUnavailable as error:
            if retain_login_recovery and store.expose_login_recovery(record.id, owner):
                error.recovery_task_id = record.id
                keep = True
            raise
    finally:
        if retain_login_recovery and not keep:
            store.discard_evidence(record.id, owner)


async def run_link_task(url, _request, *, owner, store, on_progress):
    from functools import partial
    from ..xiaohongshu.library.service import owned_note_search_hint
    from ..xiaohongshu.library.xhs_link_body import collect_link

    from ..xiaohongshu.connector import ConnectorError
    try:
        article = await collect_link(url, owner=owner, recovery_hint=partial(owned_note_search_hint, store, owner))
    except ConnectorError as error:
        result = ResearchResult()
        title = getattr(error, 'verified_title', '')
        if title and error.code != 'NOTE_ID_MISMATCH':
            result.sources.append(SourceRecord(note_id='saved-link', title=title, source_url=url,
                detail_read=False, fetched_at=datetime.now(timezone.utc).isoformat()))
        return ExecutionOutcome(status='failed', result=result,
                                error=Issue(code=error.code, message=str(error)))
    if article is None:
        return ExecutionOutcome(status='failed', result=ResearchResult(),
                                error=Issue(code='NOTE_UNREADABLE', message='未能核实这篇小红书原文，请打开原始链接或提供新的分享链接。'))
    result = ResearchResult()
    if article:
        title, body = article
        result.sources.append(SourceRecord(
            note_id='saved-link', title=title, text=body or None, detail_read=bool(body),
            source_url=url, fetched_at=datetime.now(timezone.utc).isoformat(),
        ))
        result.counts.notes_read = int(bool(body))
    await on_progress('collecting', result)
    return ExecutionOutcome(status='succeeded', result=result)


async def read_queued_xhs_link(store, enqueue, owner, url, *, disconnected=None):
    """Read one bookmark through the same admission, queue and cancellation as research."""
    try:
        record = _submit(store, owner, '收藏原文', link=url)
        latest = await _wait_for_worker(store, enqueue, owner, record, disconnected=disconnected)
    except XhsSearchUnavailable:
        raise
    if latest and latest.error:
        error = XhsSearchUnavailable(latest.error.code, [])
        if latest.error.code != 'NOTE_ID_MISMATCH' and latest.result.sources:
            error.verified_title = latest.result.sources[0].title
        raise error
    if latest and latest.status == 'succeeded' and latest.result.sources:
        source = latest.result.sources[0]
        return source.title, source.text or ''
    return None


async def search_xhs_in_worker(store, owner, query):
    """Admit a scheduled check inside the sole Huey worker without a nested queue."""
    from ..xiaohongshu.worker import execute_task_async

    record = _submit(store, owner, query)
    try:
        await execute_task_async(record.id, store)
        return _evidence(store.get(record.id, owner, include_evidence=True))
    finally:
        store.discard_evidence(record.id, owner)


evidence_records = _evidence
