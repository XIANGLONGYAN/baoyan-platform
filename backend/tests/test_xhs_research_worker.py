import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from baoyan.modules.xiaohongshu.queue import build_queue
from baoyan.modules.xiaohongshu.schemas import ExecutionOutcome, ResearchRequest, ResearchResult, SourceRecord
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.worker import execute_task, worker_lock


def sample():
    return ResearchResult(sources=[SourceRecord(note_id="synthetic1", title="合成资料",
        source_url="https://www.xiaohongshu.com/explore/synthetic1", fetched_at="2026-10-06T00:00:00Z",
        detail_read=True, text="离线测试数据")])


def test_queue_survives_reopen_and_only_contains_task_id(tmp_path):
    settings = Settings(tmp_path, "test-key" * 8)
    queue, enqueue = build_queue(settings)
    enqueue("opaque-task-id")
    queue2, _ = build_queue(settings)
    assert queue2.pending_count() == 1
    queued_task = queue2.dequeue()
    assert queued_task.args == ("opaque-task-id",)
    assert queue2.pending_count() == 0
    assert settings.queue_database.stat().st_mode & 0o777 == 0o600


def test_duplicate_execution_does_not_repeat_engine(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["合成"]), "internal")
    calls = []
    async def engine(request, *, on_progress):
        calls.append(request)
        result = sample()
        await on_progress("reading", result)
        return ExecutionOutcome(status="succeeded", result=result)
    execute_task(task.id, store, engine=engine)
    execute_task(task.id, store, engine=engine)
    assert len(calls) == 1
    assert store.get(task.id).status == "succeeded"
    assert TaskStore(store.path).get(task.id).result.sources[0].text == "离线测试数据"


def test_cancel_inflight_engine_preserves_evidence(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["合成"]), "internal")
    started, cleaned_up = threading.Event(), threading.Event()
    async def engine(request, *, on_progress):
        await on_progress("reading", sample())
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaned_up.set()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(execute_task, task.id, store, engine=engine)
        assert started.wait(3)
        store.request_cancel(task.id, "internal")
        future.result(timeout=3)
    assert cleaned_up.is_set()
    result = store.get(task.id)
    assert result.status == "cancelled" and result.result.sources


def test_timeout_keeps_partial_results(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["合成"]), "internal")
    # Exercise the timeout path without waiting the public minimum of 10 seconds.
    original_claim = store.claim
    def claim(task_id):
        record = original_claim(task_id)
        record.request.limits.timeout_seconds = 0.02
        return record
    store.claim = claim
    async def engine(request, *, on_progress):
        await on_progress("reading", sample())
        await asyncio.Event().wait()
    execute_task(task.id, store, engine=engine)
    result = store.get(task.id)
    assert result.status == "partial" and result.error.code == "TIME_LIMIT"
    assert result.result.sources


def test_engine_exception_is_redacted(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["合成"]), "internal")
    async def engine(request, *, on_progress):
        raise RuntimeError("private credential")
    execute_task(task.id, store, engine=engine)
    result = store.get(task.id)
    assert result.status == "failed"
    assert "private credential" not in result.model_dump_json()


def test_worker_lock_excludes_second_process(tmp_path):
    with worker_lock(tmp_path):
        code = "from pathlib import Path; from baoyan.modules.xiaohongshu.worker import worker_lock\nwith worker_lock(Path(__import__('sys').argv[1])): pass"
        result = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(tmp_path)],
                                capture_output=True, encoding="utf-8", timeout=45)
        assert result.returncode != 0
        assert "已有worker" in result.stderr
    with worker_lock(tmp_path):
        pass


def _race_consumer(directory, task_id, start, reports, crash):
    start.wait(timeout=45)
    try:
        with worker_lock(directory):
            store = TaskStore(directory / "tasks.sqlite3")
            assert store.claim(task_id) is not None
            reports.put(("owner", os.getpid()))
            assert crash.wait(timeout=45)
            os._exit(23)  # Intentionally bypass finally to exercise OS lock release.
    except RuntimeError as exc:
        if "已有worker" not in str(exc):
            raise
        reports.put(("busy", os.getpid()))


def test_concurrent_worker_start_crash_and_recovery(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    active, _ = store.create(ResearchRequest(mode="collect", keywords=["合成"]), "internal")
    pending, _ = store.create(ResearchRequest(mode="collect", keywords=["待处理"]), "internal")
    ctx = multiprocessing.get_context("spawn")
    start, reports, crash = ctx.Barrier(2), ctx.Queue(), ctx.Event()
    contenders = [ctx.Process(target=_race_consumer, args=(tmp_path, active.id, start, reports, crash))
                  for _ in range(2)]
    try:
        for process in contenders:
            process.start()
        outcomes = dict(reports.get(timeout=60) for _ in contenders)
        assert set(outcomes) == {"busy", "owner"}
        assert (tmp_path / "worker.lock").read_text() == str(outcomes["owner"])
        assert store.get(active.id).status == "running"
        assert store.queued_ids() == [pending.id]
        crash.set()
        for process in contenders:
            process.join(timeout=15)
            assert process.exitcode == (23 if process.pid == outcomes["owner"] else 0)
    finally:
        for process in contenders:
            if process.is_alive():
                process.kill()
                process.join(timeout=15)
        reports.close()
    with worker_lock(tmp_path):
        assert store.recover_interrupted() == 1
        assert store.get(active.id).status == "interrupted"
        assert store.recover_interrupted() == 0
        assert store.queued_ids() == [pending.id]


def test_worker_lock_replaces_stale_pid_and_releases_on_exception(tmp_path):
    path = tmp_path / "worker.lock"
    path.write_text("9999999999999")
    with pytest.raises(ValueError, match="offline test"):
        with worker_lock(tmp_path):
            assert path.read_text() == str(os.getpid())
            raise ValueError("offline test")
    with worker_lock(tmp_path):
        other = tmp_path / "other"
        other.mkdir()
        with worker_lock(other):
            assert (other / "worker.lock").read_text() == str(os.getpid())


def test_generated_token_persists_and_is_not_in_repr(tmp_path, monkeypatch):
    monkeypatch.setenv("XHS_APP_DATA_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("XHS_API_KEY", raising=False)
    first = Settings.from_env()
    second = Settings.from_env()
    assert first.api_key == second.api_key and len(first.api_key) >= 32
    assert first.api_key not in repr(first)
    assert (first.data_dir / "api_token").stat().st_mode & 0o777 == 0o600


def test_symlink_token_is_rejected(tmp_path, monkeypatch):
    secret = tmp_path / "unrelated"
    secret.write_text("synthetic" * 8)
    data = tmp_path / "data"
    data.mkdir()
    (data / "api_token").symlink_to(secret)
    monkeypatch.setenv("XHS_APP_DATA_DIR", str(data))
    monkeypatch.delenv("XHS_API_KEY", raising=False)
    with pytest.raises(ValueError, match="符号链接"):
        Settings.from_env()
