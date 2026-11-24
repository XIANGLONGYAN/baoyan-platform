"""Immutable confirmed versions and optimistic drafts in the existing private state root."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from .context import SECTIONS
from .schemas import DraftRead, DraftWrite, Evidence, ProfileRead, ProfileStatus, ProfileWrite, RevisionSummary, StudentProfile


class RevisionConflict(ValueError):
    pass


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


MISSING_SECTION = "未填写"


def is_complete(record: ProfileRead) -> bool:
    """Section-by-section saves may leave whole sections unanswered; only those gaps make a profile incomplete.
    Other gaps (no rank, no research goal yet) are valid answers in a complete profile."""
    return not any(gap.endswith(MISSING_SECTION) for gap in record.gaps)


def record_profile(p: StudentProfile, submission_id: str, revision: int, missing: list[str] = ()) -> ProfileRead:
    data = p.model_dump(mode="json")
    gaps = [f"{SECTIONS.get(field, field)}{MISSING_SECTION}" for field in dict.fromkeys(missing)]
    if p.background.rank is None:
        gaps.append("排名信息未提供")
    if p.background.grade_value is None:
        gaps.append("成绩信息未提供")
    if p.interests.clarity == "还没有想法":
        gaps.append("未来研究目标待探索；不能用既往经历代替未来意愿")
    if p.experience.status != "有相关经历或成果":
        gaps.append("代表经历未提供；不据此推断能力不足")
    return ProfileRead(submission_id=submission_id, profile_revision=revision,
                       profile_hash=hashlib.sha256(canonical(data).encode()).hexdigest(),
                       created_at=datetime.now(timezone.utc).isoformat(), student_profile=p,
                       evidence=[Evidence(path=f"student_profile.{key}") for key in data], gaps=gaps)


class ProfileStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("画像私有数据路径不能是符号链接。")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.connection() as c:
            c.execute("PRAGMA journal_mode=WAL")
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version not in {0, 1, 2, 3}:
                raise RuntimeError("画像数据库版本不兼容，需先迁移。")
            if version == 0:
                if c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone():
                    raise RuntimeError("未识别的画像数据库，拒绝覆盖。")
                c.executescript("""
                    CREATE TABLE profiles(owner TEXT NOT NULL, revision INTEGER NOT NULL,
                        submission_id TEXT NOT NULL, request_id TEXT NOT NULL,
                        request_hash TEXT NOT NULL, body TEXT NOT NULL,
                        PRIMARY KEY(owner, revision), UNIQUE(owner, request_id));
                    CREATE TABLE drafts(owner TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                        updated_at TEXT NOT NULL, body TEXT NOT NULL);
                    PRAGMA user_version=1;
                """)
            if version < 2:
                c.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS questionnaire_drafts(owner TEXT PRIMARY KEY,
                        revision INTEGER NOT NULL, updated_at TEXT NOT NULL, body TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS assist_calls(owner TEXT NOT NULL,
                        request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, day TEXT NOT NULL,
                        status TEXT NOT NULL, result TEXT, PRIMARY KEY(owner,request_id));
                    PRAGMA user_version=2;
                    COMMIT;
                """)
            if version < 3:
                c.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS questionnaire_visits(owner TEXT PRIMARY KEY, visited_at TEXT NOT NULL);
                    PRAGMA user_version=3;
                    COMMIT;
                """)

    @contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def status(self, owner: str) -> ProfileStatus:
        with self.connection() as c:
            rows = c.execute("SELECT body FROM profiles WHERE owner=? ORDER BY revision DESC", (owner,)).fetchall()
            draft = c.execute("SELECT * FROM drafts WHERE owner=?", (owner,)).fetchone()
            started = bool(rows) or draft is not None or any(
                c.execute(f"SELECT 1 FROM {table} WHERE owner=?", (owner,)).fetchone()
                for table in ("questionnaire_visits", "questionnaire_drafts"))
        records = [ProfileRead.model_validate_json(r["body"]) for r in rows]
        return ProfileStatus(latest=records[0] if records else None,
                             draft=DraftRead(student_profile=StudentProfile.model_validate_json(draft["body"]),
                                             revision=draft["revision"], updated_at=draft["updated_at"]) if draft else None,
                             revisions=[RevisionSummary(**r.model_dump()) for r in records],
                             questionnaire_started=started)

    def record_visit(self, owner: str):
        with self.connection() as c:
            c.execute("INSERT OR IGNORE INTO questionnaire_visits VALUES(?,?)", (owner, datetime.now(timezone.utc).isoformat()))

    def read(self, owner: str, revision: int) -> ProfileRead | None:
        with self.connection() as c:
            row = c.execute("SELECT body FROM profiles WHERE owner=? AND revision=?", (owner, revision)).fetchone()
        return ProfileRead.model_validate_json(row["body"]) if row else None

    def draft(self, owner: str, payload: DraftWrite) -> DraftRead:
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT revision FROM drafts WHERE owner=?", (owner,)).fetchone()
            revision = old[0] if old else 0
            if payload.expected_revision != revision:
                raise RevisionConflict()
            result = DraftRead(student_profile=payload.student_profile, revision=revision + 1,
                               updated_at=datetime.now(timezone.utc).isoformat())
            c.execute("INSERT INTO drafts VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision, updated_at=excluded.updated_at, body=excluded.body",
                      (owner, result.revision, result.updated_at, canonical(payload.student_profile.model_dump(mode="json"))))
        return result

    def confirm(self, owner: str, payload: ProfileWrite, missing: list[str] = ()) -> ProfileRead:
        # Keep fingerprints of requests stored before allow_incomplete existed unchanged.
        body = payload.model_dump(mode="json", exclude=None if payload.allow_incomplete else {"allow_incomplete"})
        fingerprint = hashlib.sha256(canonical(body).encode()).hexdigest()
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            previous = c.execute("SELECT request_hash, body FROM profiles WHERE owner=? AND request_id=?", (owner, str(payload.request_id))).fetchone()
            if previous:
                if previous["request_hash"] != fingerprint:
                    raise RevisionConflict()
                return ProfileRead.model_validate_json(previous["body"])
            last = c.execute("SELECT revision, submission_id FROM profiles WHERE owner=? ORDER BY revision DESC LIMIT 1", (owner,)).fetchone()
            revision = last["revision"] if last else 0
            if revision != payload.expected_revision:
                raise RevisionConflict()
            result = record_profile(payload.student_profile, last["submission_id"] if last else str(uuid4()), revision + 1, missing)
            result.original_profile = payload.original_profile
            result.questionnaire_state = payload.questionnaire_state
            c.execute("INSERT INTO profiles VALUES(?,?,?,?,?,?)", (owner, result.profile_revision, str(result.submission_id),
                       str(payload.request_id), fingerprint, result.model_dump_json()))
        return result

    def original_draft(self, owner: str, state: dict, expected_revision: int):
        from .original import OriginalDraftRead, private_state
        value = private_state(state)
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT revision FROM questionnaire_drafts WHERE owner=?", (owner,)).fetchone()
            revision = old[0] if old else 0
            if revision != expected_revision:
                raise RevisionConflict()
            result = OriginalDraftRead(state=value, draft_revision=revision + 1,
                                       updated_at=datetime.now(timezone.utc).isoformat())
            c.execute("INSERT INTO questionnaire_drafts VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,updated_at=excluded.updated_at,body=excluded.body",
                      (owner, result.draft_revision, result.updated_at, canonical(value)))
        return result

    def original_state(self, owner: str):
        with self.connection() as c:
            row = c.execute("SELECT revision,updated_at,body FROM questionnaire_drafts WHERE owner=?", (owner,)).fetchone()
            bodies = c.execute("SELECT body FROM profiles WHERE owner=? ORDER BY revision DESC", (owner,)).fetchall()
        records = [ProfileRead.model_validate_json(r["body"]) for r in bodies]
        latest = records[0] if records else None
        # Saves from the profile page carry no answers; resume from the questionnaire's own last save.
        source = next((r for r in records if r.questionnaire_state is not None), None)
        state = source.questionnaire_state if source else None
        if row and (source is None or row["updated_at"] > source.created_at):
            state = json.loads(row["body"])
        return state, latest.profile_revision if latest else 0, row["revision"] if row else 0, latest

    def reserve_assist(self, owner: str, request_id: str, fingerprint: str, day: str, limit: int):
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            previous = c.execute("SELECT * FROM assist_calls WHERE owner=? AND request_id=?", (owner, request_id)).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise RevisionConflict()
                return previous["status"], json.loads(previous["result"]) if previous["result"] else None
            if c.execute("SELECT count(*) FROM assist_calls WHERE day=?", (day,)).fetchone()[0] >= limit:
                return "budget_exhausted", None
            c.execute("INSERT INTO assist_calls VALUES(?,?,?,?,?,?)", (owner, request_id, fingerprint, day, "running", None))
        return "new", None

    def finish_assist(self, owner: str, request_id: str, *, succeeded: bool, result: dict):
        with self.connection() as c:
            c.execute("UPDATE assist_calls SET status=?,result=? WHERE owner=? AND request_id=? AND status='running'",
                      ("succeeded" if succeeded else "failed", canonical(result), owner, request_id))
