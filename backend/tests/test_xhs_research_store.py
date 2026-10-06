"""Offline task durability and state-transition checks; fixtures are synthetic."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import stat
from threading import Barrier

import pytest

from baoyan.modules.xiaohongshu.schemas import (
    Issue,
    ResearchRequest,
    ResearchResult,
    SourceRecord,
)
from baoyan.modules.xiaohongshu.store import IdempotencyConflict, TaskStore


@pytest.fixture
def store(tmp_path: Path) -> TaskStore:
    return TaskStore(tmp_path / "private" / "research.sqlite3")


@pytest.fixture
def request_data() -> ResearchRequest:
    return ResearchRequest(mode="collect", keywords=["虚构学院 面试"])


@pytest.fixture
def partial_result() -> ResearchResult:
    return ResearchResult(
        sources=[
            SourceRecord(
                note_id="synthetic-note-1",
                title="合成测试资料",
                source_url="https://example.invalid/synthetic-note-1",
                queries=["虚构学院 面试"],
                fetched_at="2026-10-06T00:00:00+00:00",
                detail_read=True,
                text="此内容仅为测试。",
            )
        ]
    )


def test_persisted_snapshot_survives_a_new_instance(store, request_data, partial_result):
    task, created = store.create(request_data, "owner-a")
    assert created
    assert task.status == "queued"
    assert store.claim(task.id).status == "running"
    store.progress(task.id, "reading", partial_result)
    error = Issue(code="some_sources_failed", message="合成测试失败原因")
    finished = store.finish(task.id, "partial", partial_result, error)
    reopened = TaskStore(store.path)
    assert reopened.get(task.id, "owner-a") == finished
    assert finished.result.sources[0].text == "此内容仅为测试。"
    assert finished.started_at is not None
    assert finished.finished_at is not None
    assert finished.error == error


def test_owner_isolation_covers_get_list_and_cancel(store, request_data):
    a, _ = store.create(request_data, "owner-a")
    b, _ = store.create(request_data, "owner-b")
    assert store.get(a.id, "owner-b") is None
    assert store.request_cancel(a.id, "owner-b") is None
    assert store.get(a.id).status == "queued"
    assert [task.id for task in store.list("owner-a")] == [a.id]
    assert [task.id for task in store.list("owner-b")] == [b.id]
    assert store.list("unknown") == []


def test_idempotency_is_per_owner_and_includes_request_defaults(store, request_data):
    original, created = store.create(request_data, "owner-a", "retry")
    assert created
    # A parsed JSON representation with explicit defaults is the same request.
    equivalent = ResearchRequest.model_validate_json(request_data.model_dump_json())
    retried, created = TaskStore(store.path).create(equivalent, "owner-a", "retry")
    assert not created
    assert retried == original
    other_owner, created = store.create(equivalent, "owner-b", "retry")
    assert created
    assert other_owner.id != original.id


def test_idempotency_conflict_does_not_change_previous_task(store, request_data):
    original, _ = store.create(request_data, "owner-a", "private-key-not-in-errors")
    different = ResearchRequest(mode="collect", keywords=["另一项合成查询"])
    with pytest.raises(IdempotencyConflict) as exc:
        store.create(different, "owner-a", "private-key-not-in-errors")
    assert "private-key-not-in-errors" not in str(exc.value)
    assert "另一项合成查询" not in str(exc.value)
    assert store.get(original.id, "owner-a") == original
    assert len(store.list("owner-a")) == 1
    # The rollback must release the connection/write lock.
    assert store.create(different, "owner-a", "another-key")[1]


def test_no_idempotency_key_means_distinct_tasks(store, request_data):
    first, first_created = store.create(request_data, "owner-a")
    second, second_created = store.create(request_data, "owner-a")
    assert first_created and second_created
    assert first.id != second.id
    assert len(store.list("owner-a")) == 2


def test_simultaneous_idempotent_creates_return_one_task(store, request_data):
    stores = [store, TaskStore(store.path)]
    barrier = Barrier(2)

    def create_at_once(index):
        barrier.wait(timeout=5)
        return stores[index].create(request_data, "owner-a", "same-key")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create_at_once, range(2)))
    assert {record.id for record, _ in results} == {results[0][0].id}
    assert sorted(created for _, created in results) == [False, True]
    assert len(store.list("owner-a")) == 1


def test_claim_is_atomic_across_connections(store, request_data):
    task, _ = store.create(request_data, "owner-a")
    stores = [store, TaskStore(store.path)]
    barrier = Barrier(2)

    def claim_at_once(index):
        barrier.wait(timeout=5)
        return stores[index].claim(task.id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(claim_at_once, range(2)))
    assert sum(record is not None for record in claims) == 1
    assert store.get(task.id).status == "running"
    assert store.claim(task.id) is None
    assert store.claim("missing") is None
    assert task.id not in store.queued_ids()


def test_queued_cancellation_finishes_without_execution(store, request_data):
    task, _ = store.create(request_data, "owner-a")
    cancelled = store.request_cancel(task.id, "owner-a")
    assert cancelled.status == "cancelled"
    assert cancelled.cancel_requested
    assert cancelled.finished_at is not None
    assert cancelled.started_at is None
    assert store.claim(task.id) is None
    assert store.queued_ids() == []
    assert store.request_cancel(task.id, "owner-a") == cancelled
    assert store.finish(task.id, "succeeded", ResearchResult(answer="too late")) == cancelled


def test_running_cancel_wins_completion_and_progress_races(store, request_data, partial_result):
    task, _ = store.create(request_data, "owner-a")
    store.claim(task.id)
    assert not store.is_cancel_requested(task.id)
    pending_cancel = store.request_cancel(task.id, "owner-a")
    assert pending_cancel.status == "running"
    assert pending_cancel.stage == "cancelling"
    assert pending_cancel.finished_at is None
    assert store.is_cancel_requested(task.id)
    # An in-flight read may finish after cancellation was requested.
    progress = store.progress(task.id, "summarizing", partial_result)
    assert progress.stage == "cancelling"
    assert progress.result == partial_result
    finished = TaskStore(store.path).finish(
        task.id,
        "succeeded",
        partial_result,
        Issue(code="unrelated", message="不得盖过用户取消"),
    )
    assert finished.status == "cancelled"
    assert finished.result == partial_result
    assert finished.error is None


def test_completed_task_cannot_be_overwritten_or_cancelled(store, request_data, partial_result):
    task, _ = store.create(request_data, "owner-a")
    store.claim(task.id)
    success = store.finish(task.id, "succeeded", partial_result)
    assert store.request_cancel(task.id, "owner-a") == success
    assert not store.is_cancel_requested(task.id)
    assert store.finish(task.id, "failed", ResearchResult()) == success
    assert store.progress(task.id, "reading", ResearchResult()) is None
    assert store.get(task.id) == success


def test_restart_marks_running_interrupted_and_retains_sources(store, request_data, partial_result):
    active, _ = store.create(request_data, "owner-a")
    pending, _ = store.create(request_data, "owner-a")
    cancelled, _ = store.create(request_data, "owner-a")
    terminal, _ = store.create(request_data, "owner-a")
    for task in (active, cancelled, terminal):
        store.claim(task.id)
        store.progress(task.id, "reading", partial_result)
    store.request_cancel(cancelled.id, "owner-a")
    complete = store.finish(terminal.id, "succeeded", partial_result)
    # The application guarantees the worker lock before this recovery call.
    reopened = TaskStore(store.path)
    assert reopened.recover_interrupted() == 2
    interrupted = reopened.get(active.id)
    assert interrupted.status == "interrupted"
    assert interrupted.result == partial_result
    assert interrupted.error.code == "worker_interrupted"
    assert interrupted.finished_at is not None
    recovered_cancel = reopened.get(cancelled.id)
    assert recovered_cancel.status == "cancelled"
    assert recovered_cancel.result == partial_result
    assert recovered_cancel.error is None
    assert reopened.get(terminal.id) == complete
    assert reopened.get(pending.id).status == "queued"
    assert reopened.queued_ids() == [pending.id]
    assert reopened.recover_interrupted() == 0


def test_progress_only_updates_running_tasks(store, request_data, partial_result):
    task, _ = store.create(request_data, "owner-a")
    assert store.progress(task.id, "reading", partial_result) is None
    assert store.get(task.id) == task
    assert store.progress("missing", "reading", partial_result) is None


@pytest.mark.parametrize("status", ["queued", "running", "unexpected"])
def test_finish_rejects_nonterminal_status(store, request_data, status):
    task, _ = store.create(request_data, "owner-a")
    with pytest.raises(ValueError, match="终态"):
        store.finish(task.id, status, ResearchResult())
    assert store.get(task.id) == task


def test_missing_tasks_return_none_or_false(store):
    assert store.get("missing", "owner-a") is None
    assert store.request_cancel("missing", "owner-a") is None
    assert store.finish("missing", "failed", ResearchResult()) is None
    assert not store.is_cancel_requested("missing")


def test_list_is_newest_first_and_queued_is_fifo(store, request_data):
    tasks = [store.create(request_data, "owner-a")[0] for _ in range(3)]
    assert [task.id for task in store.list("owner-a", limit=2)] == [tasks[2].id, tasks[1].id]
    assert store.queued_ids() == [task.id for task in tasks]


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, "2"])
def test_list_rejects_invalid_limits(store, limit):
    with pytest.raises(ValueError, match="limit"):
        store.list("owner-a", limit=limit)


def test_database_and_new_directories_are_private_without_changing_ancestors(tmp_path):
    existing = tmp_path / "shared-parent"
    existing.mkdir(mode=0o755)
    existing.chmod(0o755)
    store = TaskStore(existing / "private" / "nested" / "tasks.sqlite3")
    assert stat.S_IMODE(existing.stat().st_mode) == 0o755
    assert stat.S_IMODE((existing / "private").stat().st_mode) == 0o700
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        # SQLite's WAL/shared-memory sidecars inherit the DB's private mode.
        conn.execute("BEGIN IMMEDIATE")
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(store.path) + suffix)
            if sidecar.exists():
                assert stat.S_IMODE(sidecar.stat().st_mode) == 0o600
        conn.rollback()


def test_existing_database_is_made_private(tmp_path):
    path = tmp_path / "existing.sqlite3"
    path.touch(mode=0o644)
    path.chmod(0o644)
    TaskStore(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_database_file_symlink_is_not_followed(tmp_path):
    target = tmp_path / "unrelated.txt"
    target.write_text("do not change", encoding="utf-8")
    path = tmp_path / "symlink.sqlite3"
    path.symlink_to(target)
    with pytest.raises(OSError):
        TaskStore(path)
    assert target.read_text(encoding="utf-8") == "do not change"
