"""Run all workbench XHS evidence searches through the existing durable worker."""

import asyncio
from datetime import datetime, timezone

from ..xiaohongshu.schemas import (
    ExecutionOutcome, Issue, Limits, ResearchRequest, ResearchResult, SourceRecord,
    TERMINAL_STATUSES,
)
from ..xiaohongshu.store import MAX_ACTIVE_PER_OWNER, MAX_ACTIVE_TOTAL, TaskCapacityExceeded
from .xhs import DEADLINE_SECONDS, MAX_READS, XhsSearchUnavailable, _evidence_text, query_terms, search_xhs

WAIT_SECONDS = 42
BUSY_CODES = frozenset({'TASK_LIMIT_REACHED', 'XHS_WORKER_BUSY'})


def _submit(store, owner, query):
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
            max_active_total=MAX_ACTIVE_TOTAL, evidence_only=True,
        )
    except TaskCapacityExceeded:
        raise XhsSearchUnavailable('TASK_LIMIT_REACHED', []) from None
    return record


def evidence_records(record):
    if record is None:
        raise XhsSearchUnavailable('XHS_WORKER_UNAVAILABLE', [])
    sources = []
    keywords, topics, years = query_terms(record.request.keywords[0])
    terms = tuple(sorted(years)) or topics or keywords
    for source in record.result.sources:
        if not source.detail_read or not source.text:
            continue
        sources.append({
            'platform': 'xiaohongshu', 'title': source.title, 'url': source.source_url,
            'excerpt': _evidence_text(source.text, terms), 'match_text': source.text, 'read_status': 'readable',
        })
    if record.error or record.status in {'cancelled', 'interrupted', 'failed'}:
        raise XhsSearchUnavailable(record.error.code if record.error else 'XHS_WORKER_UNAVAILABLE', sources)
    return sources


async def run_evidence_task(request, *, on_progress):
    records = []
    issue = None
    try:
        # Owner and query admission are checked before the task enters the private worker.
        records = await search_xhs('worker', request.keywords[0])
    except XhsSearchUnavailable as error:
        records = error.records
        issue = Issue(code=error.code, message='小红书证据采集暂未完成。')
    now = datetime.now(timezone.utc).isoformat()
    result = ResearchResult(sources=[
        SourceRecord(note_id=item['url'].rsplit('/', 1)[-1], title=item['title'],
                     source_url=item['url'], text=item['match_text'], detail_read=True, fetched_at=now,
                     queries=[request.keywords[0]])
        for item in records
    ])
    result.counts.notes_read = len(records)
    await on_progress('collecting', result)
    return ExecutionOutcome(status=('partial' if records else 'failed') if issue else 'succeeded',
                            result=result, error=issue)


async def search_queued_xhs(store, enqueue, owner, query, *, retain_login_recovery=False):
    """Admit one HTTP request; timeout or handler cancellation cancels only its own task."""
    record = _submit(store, owner, query)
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
                    latest = store.get(record.id, owner, include_evidence=True)
                    if latest is None or latest.status in TERMINAL_STATUSES:
                        return evidence_records(latest)
                    await asyncio.sleep(.15)
        except TimeoutError:
            latest = store.request_cancel(record.id, owner, include_evidence=True)
            # A worker completion winning the timeout race still supplies its result.
            if latest and latest.status in {'succeeded', 'partial', 'failed', 'interrupted'}:
                return evidence_records(latest)
            raise XhsSearchUnavailable('XHS_WORKER_BUSY', []) from None
    except XhsSearchUnavailable as error:
        if retain_login_recovery and store.expose_login_recovery(record.id, owner):
            error.recovery_task_id = record.id
        raise
    except asyncio.CancelledError:
        store.request_cancel(record.id, owner, include_evidence=True)
        raise
    finally:
        store.discard_evidence(record.id, owner)


async def search_xhs_in_worker(store, owner, query):
    """Admit a scheduled check inside the sole Huey worker without a nested queue."""
    from ..xiaohongshu.worker import execute_task_async

    record = _submit(store, owner, query)
    try:
        await execute_task_async(record.id, store)
        return evidence_records(store.get(record.id, owner, include_evidence=True))
    finally:
        store.discard_evidence(record.id, owner)
