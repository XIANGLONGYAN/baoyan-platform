"""Single-account worker with durable queue, cooperative cancel and restart reporting."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import errno
from functools import partial
import os
from pathlib import Path
import sys

from .connector.client import isolated_demo_owner
from .schemas import Issue, ResearchResult
from .settings import Settings
from .store import TaskStore


@contextmanager
def worker_lock(directory: Path):
    """Hold a nonblocking OS lock for the lifetime of this directory's consumer."""
    path = directory / "worker.lock"
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(descriptor, "r+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                # Windows byte locks are mandatory. Lock past the PID so that
                # status readers can still read it, even on a new empty file.
                handle.seek(64)
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            raise RuntimeError("此数据目录已有worker运行；单账号初版只允许一个worker。") from None
        try:
            handle.seek(0)
            handle.write(str(os.getpid()).encode("ascii"))
            handle.truncate()
            handle.flush()
            yield
        finally:
            if os.name == "nt":
                handle.seek(64)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(descriptor, fcntl.LOCK_UN)


class RequestedCancellation(Exception):
    pass


async def _execute(record, store, engine):
    async def progress(stage: str, result: ResearchResult):
        store.progress(record.id, stage, result)

    future = asyncio.create_task(engine(record.request, on_progress=progress))

    def finish_stopped(status: str, code: str, message: str):
        latest = store.get(record.id)
        if latest:
            store.finish(record.id, status, latest.result, Issue(code=code, message=message))

    try:
        async with asyncio.timeout(record.request.limits.timeout_seconds):
            while not future.done():
                if store.is_cancel_requested(record.id):
                    raise RequestedCancellation
                await asyncio.wait({future}, timeout=0.2)
            outcome = await future
            store.finish(record.id, outcome.status, outcome.result, outcome.error)
    except RequestedCancellation:
        finish_stopped("cancelled", "CANCELLED", "操作者取消了任务，已取得的来源仍保留。")
    except TimeoutError:
        latest = store.get(record.id)
        finish_stopped("partial" if latest and latest.result.sources else "failed", "TIME_LIMIT",
                       "达到任务时间上限，已取得的来源仍保留。")
    except asyncio.CancelledError:
        finish_stopped("interrupted", "WORKER_INTERRUPTED", "执行进程中断，未自动重做外部调用。")
        raise
    except Exception:
        latest = store.get(record.id)
        finish_stopped("partial" if latest and latest.result.sources else "failed", "EXECUTION_ERROR",
                       "执行失败，请检查模型服务和小红书连接；未记录原始异常或凭据。")
    finally:
        if not future.done():
            future.cancel()
        await asyncio.gather(future, return_exceptions=True)


async def execute_task_async(task_id: str, store: TaskStore, *, engine=None):
    record = store.claim(task_id)
    if record is None:
        return
    if engine is None:
        from .sessions import owner_client, personal_sessions
        bound_owner = None if personal_sessions() else isolated_demo_owner()
        if bound_owner is not None and (not bound_owner or record.owner_id != bound_owner):
            store.finish(record.id, "failed", ResearchResult(),
                         Issue(code="XHS_PERSONAL_SESSION_REQUIRED", message="当前小红书采集会话仅供已绑定账号使用。"))
            return
        if url := store.evidence_link(task_id):
            from ..information_search.xhs_queue import run_link_task
            engine = partial(run_link_task, url, owner=record.owner_id, store=store)
        elif store.is_evidence_task(task_id):
            from ..information_search.xhs_queue import run_evidence_task
            engine = partial(run_evidence_task, owner=record.owner_id)
        else:
            from .research.engine import run_research
            connector = partial(owner_client, record.owner_id, recovered=store.is_login_retry(task_id))
            engine = partial(run_research, connector_factory=connector)
    await _execute(record, store, engine)


def execute_task(task_id: str, store: TaskStore, *, engine=None):
    asyncio.run(execute_task_async(task_id, store, engine=engine))


def main():
    try:
        settings = Settings.from_env()
        with worker_lock(settings.data_dir):
            from huey.consumer import Consumer
            from .queue import build_queue
            store = TaskStore(settings.database)
            recovered = store.recover_interrupted()
            store.prune_evidence()
            from ..mentor_matching.discovery import DiscoveryStore
            discoveries = DiscoveryStore(settings.data_dir / 'mentor-discovery.sqlite3')
            discoveries.init()
            recovered_discoveries = discoveries.recover()
            from ..interview.store import InterviewStore
            interviews = InterviewStore(settings.data_dir / 'interview.sqlite3')
            interviews.init()
            recovered_interviews = interviews.recover()
            from ..official_notices.store import NoticeStore
            notices = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
            notices.init()
            recovered_notices = notices.recover()
            from ..reading.store import ReadingStore
            reading = ReadingStore(settings.data_dir / 'reading')
            reading.init()
            recovered_reading = reading.recover()
            from ..mentor_matching.outreach.store import OutreachStore
            outreach = OutreachStore(settings.data_dir / 'mentor-outreach.sqlite3')
            outreach.init()
            recovered_outreach = outreach.recover()
            from ..materials.revision.store import RevisionStore
            revisions = RevisionStore(settings.data_dir / 'material-revisions.sqlite3')
            revisions.init()
            recovered_revisions = revisions.recover()
            from ..mentor_matching.library.recommendations import Recommendations
            recommendations = Recommendations(settings.data_dir / 'mentor-recommendations.sqlite3')
            recommendations.recover()
            from ..mentor_matching.intents.store import IntentStore
            from ..mentor_matching.intents.collaboration_store import NetworkStore
            intents = IntentStore(settings.data_dir / 'mentor-intents.sqlite3')
            intents.init()
            networks = NetworkStore(intents)
            networks.recover()
            huey, enqueue = build_queue(settings)
            for identifier in networks.queued_ids():
                huey.collaboration_enqueue(identifier)
            for identifier in recommendations.queued_ids():
                huey.mentor_library_enqueue(identifier)
            for identifier in revisions.queued_ids():
                huey.revision_enqueue(identifier)
            for identifier in outreach.queued_ids():
                huey.outreach_enqueue(identifier)
            for identifier in reading.queued_ids():
                huey.reading_enqueue(identifier)
            for identifier in notices.queued_ids():
                huey.notice_enqueue(identifier)
            for identifier in interviews.queued_ids():
                huey.interview_enqueue(identifier)
            for identifier in discoveries.queued_ids():
                huey.discovery_enqueue(identifier)
            # The DB creation/enqueue boundary can be interrupted. Re-enqueue is safe:
            # queued->running claim is atomic and terminal records never execute again.
            for task_id in store.queued_ids():
                enqueue(task_id)
            print(f"小红书worker已启动（单任务执行；标记中断小红书任务 {recovered} 个、导师任务 {recovered_discoveries} 个、面试步骤 {recovered_interviews} 个、公告任务 {recovered_notices} 个、图文任务 {recovered_reading} 个、导师准备 {recovered_outreach} 个、简历修改 {recovered_revisions} 个）。", flush=True)
            Consumer(huey, workers=1, worker_type="thread", periodic=True,
                     shutdown_timeout=10, max_delay=1).run()
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
