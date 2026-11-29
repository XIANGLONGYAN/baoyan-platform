"""Durable task snapshots for the single-worker research API.

SQLite is deliberately local to this internal version. Each operation opens its
own connection and every state change holds a short write transaction. Network
work must happen outside the store. A worker must hold the application worker
lock before calling ``recover_interrupted``.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
from typing import Iterator
from uuid import uuid4

from .schemas import (
    Issue,
    ResearchRequest,
    ResearchResult,
    TaskRecord,
    TaskStatus,
    TERMINAL_STATUSES,
)


class IdempotencyConflict(ValueError):
    """The same owner's idempotency key was already used for another request."""

    def __init__(self) -> None:
        # Do not expose an owner's other request or the key in API error text.
        super().__init__("该幂等键已经用于不同的查询请求。")


MAX_ACTIVE_PER_OWNER = 2
MAX_ACTIVE_TOTAL = 20
EVIDENCE_RETENTION = timedelta(minutes=15)
EVIDENCE_QUEUE_LIFETIME = timedelta(minutes=3)
LOGIN_ISSUES = frozenset({"LOGIN_REQUIRED", "VERIFICATION_REQUIRED"})


def login_issue(task):
    if task.error:
        return task.error.code if task.error.code in LOGIN_ISSUES else None
    if task.status == "partial":
        return next((w.code for w in reversed(task.result.warnings) if w.code in LOGIN_ISSUES), None)
    return None


class TaskCapacityExceeded(ValueError):
    """A browser user's or the shared worker's bounded queue is full."""


def _has_acquired_result(result: ResearchResult) -> bool:
    return bool(result.sources or result.answer)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request_json(request: ResearchRequest, *, include_default_model: bool = False) -> str:
    # Omitting only the new default keeps the fingerprint from before model selection.
    exclude = {"model_choice"} if request.model_choice is None and not include_default_model else None
    return json.dumps(
        request.model_dump(mode="json", exclude=exclude),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )


class TaskStore:
    """Persist private task data and atomically advance task state.

    ``get(..., owner_id=None)`` is for trusted local workers. API callers must
    always supply their authenticated owner ID. Cancellation is durable and wins
    a race against completion; a terminal snapshot cannot be overwritten.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser().absolute()
        self._prepare_private_file()
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_tasks (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN (
                        'queued', 'running', 'succeeded', 'partial', 'failed',
                        'cancelled', 'interrupted'
                    )),
                    stage TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    request_json TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    error_json TEXT,
                    cancel_requested INTEGER NOT NULL DEFAULT 0
                        CHECK (cancel_requested IN (0, 1)),
                    idempotency_key TEXT,
                    UNIQUE (owner_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS research_evidence_tasks (task_id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS login_probes (
                    owner TEXT PRIMARY KEY, lease TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS research_login_retries (
                    task_id TEXT PRIMARY KEY, previous_status TEXT NOT NULL, previous_error TEXT NOT NULL,
                    previous_started_at TEXT, previous_finished_at TEXT
                );
                CREATE TABLE IF NOT EXISTS research_evidence_links (
                    task_id TEXT PRIMARY KEY, link_url TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS research_evidence_link_cleanup
                    AFTER DELETE ON research_evidence_tasks
                    BEGIN
                        DELETE FROM research_evidence_links WHERE task_id = OLD.task_id;
                    END;
                CREATE INDEX IF NOT EXISTS research_tasks_owner_created
                    ON research_tasks (owner_id, created_at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS research_tasks_status_created
                    ON research_tasks (status, created_at, id);
                """
            )
        with self._connection(write=True) as conn:
            # A prerelease briefly added the URL to the evidence marker. Preserve
            # those URLs while restoring the one-column layout used by older builds.
            if any(row["name"] == "link_url" for row in conn.execute("PRAGMA table_info(research_evidence_tasks)")):
                conn.execute("""INSERT OR IGNORE INTO research_evidence_links (task_id, link_url)
                                SELECT task_id, link_url FROM research_evidence_tasks WHERE link_url IS NOT NULL""")
                conn.execute("ALTER TABLE research_evidence_tasks DROP COLUMN link_url")

    def _prepare_private_file(self) -> None:
        # mkdir(parents=True) does not apply mode to intermediate directories.
        # Create only missing directories and never chmod existing ancestors.
        missing: list[Path] = []
        parent = self.path.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for directory in reversed(missing):
            directory.mkdir(mode=0o700, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(self.path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError("任务数据库路径必须是普通文件。")
            if os.name != "nt":
                os.fchmod(descriptor, 0o600)
            # Windows uses the parent directory's ACL, not POSIX mode bits.
        finally:
            os.close(descriptor)

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=10000")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _record(row: sqlite3.Row | None) -> TaskRecord | None:
        if row is None:
            return None
        return TaskRecord(
            id=row["id"],
            owner_id=row["owner_id"],
            status=row["status"],
            stage=row["stage"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            request=ResearchRequest.model_validate_json(row["request_json"]),
            result=ResearchResult.model_validate_json(row["result_json"]),
            error=Issue.model_validate_json(row["error_json"]) if row["error_json"] else None,
            cancel_requested=bool(row["cancel_requested"]),
        )

    @classmethod
    def _get(cls, conn: sqlite3.Connection, task_id: str) -> TaskRecord | None:
        return cls._record(
            conn.execute("SELECT * FROM research_tasks WHERE id = ?", (task_id,)).fetchone()
        )

    @staticmethod
    def _check_capacity(conn, owner_id, max_active_per_owner, max_active_total):
        active = "status IN ('queued', 'running')"
        if max_active_per_owner is not None:
            count = conn.execute(f"SELECT COUNT(*) FROM research_tasks WHERE {active} AND owner_id = ?",
                                 (owner_id,)).fetchone()[0]
            if count >= max_active_per_owner:
                raise TaskCapacityExceeded()
        if max_active_total is not None:
            count = conn.execute(f"SELECT COUNT(*) FROM research_tasks WHERE {active}").fetchone()[0]
            if count >= max_active_total:
                raise TaskCapacityExceeded()

    def create(
        self,
        request: ResearchRequest,
        owner_id: str,
        idempotency_key: str | None = None,
        *,
        max_active_per_owner: int | None = None,
        max_active_total: int | None = None,
        evidence_only: bool = False,
        evidence_link: str | None = None,
    ) -> tuple[TaskRecord, bool]:
        """Create once per owner/key, rejecting keys reused for other inputs."""
        request_json = _request_json(request)
        digest = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
        replay_hashes = {digest}
        if idempotency_key is not None and request.model_choice is None:
            # A transitional version saved the same default as an explicit JSON null.
            transitional_json = _request_json(request, include_default_model=True)
            replay_hashes.add(hashlib.sha256(transitional_json.encode("utf-8")).hexdigest())
        with self._connection(write=True) as conn:
            self._prune_evidence(conn)
            if idempotency_key is not None:
                previous = conn.execute(
                    "SELECT * FROM research_tasks WHERE owner_id = ? AND idempotency_key = ?",
                    (owner_id, idempotency_key),
                ).fetchone()
                if previous is not None:
                    if previous["request_hash"] not in replay_hashes:
                        raise IdempotencyConflict()
                    record = self._record(previous)
                    assert record is not None
                    return record, False
            # Check and insert under the same write transaction, including across API processes.
            self._check_capacity(conn, owner_id, max_active_per_owner, max_active_total)
            task_id, now = uuid4().hex, _now()
            conn.execute(
                """INSERT INTO research_tasks (
                    id, owner_id, status, stage, created_at, updated_at,
                    request_json, request_hash, result_json, idempotency_key
                ) VALUES (?, ?, 'queued', 'queued', ?, ?, ?, ?, ?, ?)""",
                (
                    task_id,
                    owner_id,
                    now,
                    now,
                    request_json,
                    digest,
                    ResearchResult().model_dump_json(),
                    idempotency_key,
                ),
            )
            if evidence_only or evidence_link:
                conn.execute("INSERT INTO research_evidence_tasks (task_id) VALUES (?)", (task_id,))
            if evidence_link:
                conn.execute("INSERT INTO research_evidence_links (task_id, link_url) VALUES (?, ?)",
                             (task_id, evidence_link))
            record = self._get(conn, task_id)
            assert record is not None
            return record, True

    def is_evidence_task(self, task_id: str) -> bool:
        with self._connection() as conn:
            return conn.execute(
                "SELECT 1 FROM research_evidence_tasks WHERE task_id = ?", (task_id,),
            ).fetchone() is not None

    def evidence_link(self, task_id: str) -> str | None:
        with self._connection() as conn:
            row = conn.execute("SELECT link_url FROM research_evidence_links WHERE task_id = ?", (task_id,)).fetchone()
        return row["link_url"] if row else None

    @staticmethod
    def _prune_evidence(conn):
        now = datetime.now(timezone.utc)
        removed = conn.execute(
            """DELETE FROM research_tasks WHERE id IN (SELECT task_id FROM research_evidence_tasks)
               AND ((status NOT IN ('queued', 'running') AND finished_at < ?)
                    OR (status = 'queued' AND created_at < ?)) RETURNING id""",
            ((now - EVIDENCE_RETENTION).isoformat(), (now - EVIDENCE_QUEUE_LIFETIME).isoformat()),
        ).fetchall()
        conn.executemany("DELETE FROM research_evidence_tasks WHERE task_id = ?", removed)

    def prune_evidence(self) -> None:
        with self._connection(write=True) as conn:
            self._prune_evidence(conn)

    def expose_login_recovery(self, task_id: str, owner_id: str) -> bool:
        """Promote only this owner's completed login-blocked evidence task."""
        with self._connection(write=True) as conn:
            record = self._get(conn, task_id)
            if (not record or record.owner_id != owner_id or record.cancel_requested
                    or record.status not in {"failed", "partial"}
                    or login_issue(record) != "LOGIN_REQUIRED"):
                return False
            return bool(conn.execute(
                "DELETE FROM research_evidence_tasks WHERE task_id = ?", (task_id,),
            ).rowcount)

    def discard_evidence(self, task_id: str, owner_id: str) -> None:
        with self._connection(write=True) as conn:
            deleted = conn.execute(
                """DELETE FROM research_tasks WHERE id = ? AND owner_id = ?
                   AND status NOT IN ('queued', 'running')
                   AND id IN (SELECT task_id FROM research_evidence_tasks)""",
                (task_id, owner_id),
            )
            if deleted.rowcount:
                conn.execute("DELETE FROM research_evidence_tasks WHERE task_id = ?", (task_id,))

    def get(self, task_id: str, owner_id: str | None = None, *, include_evidence: bool = False) -> TaskRecord | None:
        with self._connection() as conn:
            if owner_id is None:
                return self._get(conn, task_id)
            return self._record(
                conn.execute(
                    """SELECT * FROM research_tasks WHERE id = ? AND owner_id = ?
                       AND (? OR id NOT IN (SELECT task_id FROM research_evidence_tasks))""",
                    (task_id, owner_id, include_evidence),
                ).fetchone()
            )

    def list(self, owner_id: str, limit: int = 50) -> list[TaskRecord]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit 必须为正整数。")
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT * FROM research_tasks WHERE owner_id = ?
                   AND id NOT IN (SELECT task_id FROM research_evidence_tasks)
                   ORDER BY created_at DESC, id DESC LIMIT ?""",
                (owner_id, limit),
            ).fetchall()
            return [record for row in rows if (record := self._record(row)) is not None]

    def claim(self, task_id: str) -> TaskRecord | None:
        with self._connection(write=True) as conn:
            self._prune_evidence(conn)
            now = _now()
            cursor = conn.execute(
                """UPDATE research_tasks
                   SET status = 'running', stage = 'starting', started_at = ?, updated_at = ?
                   WHERE id = ? AND status = 'queued' AND cancel_requested = 0""",
                (now, now, task_id),
            )
            return self._get(conn, task_id) if cursor.rowcount == 1 else None

    def progress(
        self, task_id: str, stage: str, result: ResearchResult
    ) -> TaskRecord | None:
        with self._connection(write=True) as conn:
            task = self._get(conn, task_id)
            if task is None or task.status != "running":
                return None
            keep_result = _has_acquired_result(task.result) and not _has_acquired_result(result)
            cursor = conn.execute(
                """UPDATE research_tasks
                   SET stage = CASE WHEN cancel_requested = 1 THEN 'cancelling' ELSE ? END,
                       result_json = CASE WHEN ? THEN result_json ELSE ? END,
                       updated_at = ?
                   WHERE id = ? AND status = 'running'""",
                (stage, int(keep_result), result.model_dump_json(), _now(), task_id),
            )
            return self._get(conn, task_id) if cursor.rowcount == 1 else None

    def finish(
        self,
        task_id: str,
        status: TaskStatus,
        result: ResearchResult,
        error: Issue | None = None,
    ) -> TaskRecord | None:
        if status not in TERMINAL_STATUSES:
            raise ValueError("finish 仅接受终态。")
        with self._connection(write=True) as conn:
            task = self._get(conn, task_id)
            if task is None or task.status in TERMINAL_STATUSES:
                return task
            if task.cancel_requested:
                status, error = "cancelled", None
            now = _now()
            keep_result = _has_acquired_result(task.result) and not _has_acquired_result(result)
            conn.execute(
                """UPDATE research_tasks
                   SET status = ?, stage = ?,
                       result_json = CASE WHEN ? THEN result_json ELSE ? END,
                       error_json = ?, updated_at = ?, finished_at = ?
                   WHERE id = ?""",
                (
                    status,
                    status,
                    int(keep_result),
                    result.model_dump_json(),
                    error.model_dump_json() if error else None,
                    now,
                    now,
                    task_id,
                ),
            )
            return self._get(conn, task_id)

    def begin_probe(self, owner):
        with self._connection(write=True) as db:
            db.execute("DELETE FROM login_probes WHERE expires <= unixepoch()")
            if db.execute("SELECT count(*) FROM login_probes").fetchone()[0] >= 2:
                return None
            lease = uuid4().hex
            inserted = db.execute("INSERT OR IGNORE INTO login_probes VALUES (?, ?, unixepoch()+60)",
                                  (owner, lease)).rowcount
            return lease if inserted else None

    def end_probe(self, lease):
        with self._connection(write=True) as db:
            db.execute("DELETE FROM login_probes WHERE lease=?", (lease,))

    @staticmethod
    def _waiting_for_login(task, retry_used):
        return (
            task.status in {"failed", "partial"}
            and not task.cancel_requested
            and login_issue(task) is not None
            and not retry_used
        )

    def login_retry_state(self, task_id: str, owner_id: str) -> tuple[TaskRecord | None, bool, bool]:
        with self._connection() as conn:
            row = conn.execute(
                """SELECT t.*, EXISTS(SELECT 1 FROM research_login_retries r WHERE r.task_id=t.id) AS retry_used
                   FROM research_tasks t WHERE t.id=? AND t.owner_id=?
                   AND t.id NOT IN (SELECT task_id FROM research_evidence_tasks)""",
                (task_id, owner_id),
            ).fetchone()
            task = self._record(row)
            used = bool(row and row["retry_used"])
            return task, bool(task and self._waiting_for_login(task, used)), used

    def is_login_retry(self, task_id):
        with self._connection() as conn:
            return conn.execute("SELECT 1 FROM research_login_retries WHERE task_id=?", (task_id,)).fetchone() is not None

    def retry_after_login(
        self, task_id: str, owner_id: str, *, max_active_per_owner=None, max_active_total=None
    ) -> tuple[TaskRecord | None, bool]:
        with self._connection(write=True) as conn:
            task = self._public_task(conn, task_id, owner_id)
            used = conn.execute("SELECT 1 FROM research_login_retries WHERE task_id=?", (task_id,)).fetchone()
            if task is None or not self._waiting_for_login(task, used):
                return task, False
            self._check_capacity(conn, owner_id, max_active_per_owner, max_active_total)
            conn.execute(
                "INSERT INTO research_login_retries VALUES (?,?,?,?,?)",
                (task_id, task.status, task.error.model_dump_json() if task.error else "null", task.started_at, task.finished_at),
            )
            conn.execute(
                """UPDATE research_tasks SET status='queued', stage='queued', error_json=NULL,
                   updated_at=?, started_at=NULL, finished_at=NULL WHERE id=?""", (_now(), task_id),
            )
            return self._get(conn, task_id), True

    def rollback_login_retry(self, task_id: str) -> None:
        with self._connection(write=True) as conn:
            retry = conn.execute(
                "SELECT * FROM research_login_retries WHERE task_id=?", (task_id,),
            ).fetchone()
            if retry is None:
                return
            changed = conn.execute(
                """UPDATE research_tasks SET status=?, stage=?, error_json=?, started_at=?, finished_at=?, updated_at=?
                   WHERE id=? AND status='queued' AND cancel_requested=0""",
                (retry["previous_status"], retry["previous_status"], None if retry["previous_error"] == "null" else retry["previous_error"],
                 retry["previous_started_at"], retry["previous_finished_at"], _now(), task_id),
            ).rowcount
            if changed:
                conn.execute("DELETE FROM research_login_retries WHERE task_id=?", (task_id,))

    @classmethod
    def _public_task(cls, conn, task_id, owner_id, *, include_evidence=False):
        return cls._record(conn.execute(
            """SELECT * FROM research_tasks WHERE id=? AND owner_id=?
               AND (? OR id NOT IN (SELECT task_id FROM research_evidence_tasks))""",
            (task_id, owner_id, include_evidence),
        ).fetchone())

    def request_cancel(self, task_id: str, owner_id: str, *, include_evidence: bool = False) -> TaskRecord | None:
        with self._connection(write=True) as conn:
            task = self._public_task(conn, task_id, owner_id, include_evidence=include_evidence)
            if task is None or task.cancel_requested:
                return task
            used = conn.execute("SELECT 1 FROM research_login_retries WHERE task_id=?", (task_id,)).fetchone()
            waiting_for_login = not include_evidence and self._waiting_for_login(task, used)
            if task.status in TERMINAL_STATUSES and not waiting_for_login:
                return task
            now = _now()
            status = "cancelled" if task.status == "queued" or waiting_for_login else "running"
            stage = "cancelled" if status == "cancelled" else "cancelling"
            conn.execute(
                """UPDATE research_tasks SET status = ?, stage = ?, cancel_requested = 1,
                   error_json = CASE WHEN ? = 'cancelled' THEN NULL ELSE error_json END,
                   updated_at = ?, finished_at = ? WHERE id = ?""",
                (status, stage, status, now, now if status == "cancelled" else None, task_id),
            )
            return self._get(conn, task_id)

    def is_cancel_requested(self, task_id: str) -> bool:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT cancel_requested FROM research_tasks WHERE id = ?", (task_id,)
            ).fetchone()
            return bool(row and row["cancel_requested"])

    def recover_interrupted(self) -> int:
        """Recover crashed work; caller must exclusively own the worker lock."""
        error = Issue(
            code="worker_interrupted",
            message="后台执行进程已中断；保留已取得的资料，请重新提交以继续查询。",
        )
        with self._connection(write=True) as conn:
            now = _now()
            cursor = conn.execute(
                """UPDATE research_tasks
                   SET status = CASE WHEN cancel_requested = 1 THEN 'cancelled' ELSE 'interrupted' END,
                       stage = CASE WHEN cancel_requested = 1 THEN 'cancelled' ELSE 'interrupted' END,
                       error_json = CASE WHEN cancel_requested = 1 THEN NULL ELSE ? END,
                       updated_at = ?, finished_at = ?
                   WHERE status = 'running'""",
                (error.model_dump_json(), now, now),
            )
            return cursor.rowcount

    def queued_ids(self) -> list[str]:
        with self._connection() as conn:
            return [
                row["id"]
                for row in conn.execute(
                    """SELECT id FROM research_tasks WHERE status = 'queued'
                       ORDER BY created_at, id"""
                ).fetchall()
            ]
