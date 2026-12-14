"""Immutable confirmed versions and optimistic drafts in the existing private state root."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
from uuid import uuid4, uuid5, NAMESPACE_URL

from pydantic import ValidationError

from .context import SECTIONS
from . import portfolio
from .original import confirmed_student, original_issues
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


CONTACT_FIELDS = ("name", "phone", "email")
MARKER = "questionnaire_contact"


def questionnaire_base(records: list[ProfileRead]) -> tuple[dict, dict]:
    """What the questionnaire itself produced at its latest save: the raw student_profile and contact of the
    newest revision that carries questionnaire_state. Later profile-page saves and merged saves never change it."""
    source = next((r for r in records if r.questionnaire_state is not None), None)
    original = source.original_profile if source and isinstance(source.original_profile, dict) else {}
    raw = original.get("student_profile")
    try:
        base = confirmed_student(raw, allow_incomplete=True).model_dump(mode="json") if isinstance(raw, dict) else {}
    except (ValueError, TypeError, ValidationError):
        base = {}
    contact = original.get(MARKER, original.get("contact"))
    return base, contact if isinstance(contact, dict) else {}


def merge_questionnaire_save(records: list[ProfileRead], mine: StudentProfile, original: dict | None) -> tuple[StudentProfile, dict | None]:
    """Three-way merge per top-level key: a key the questionnaire left as it was at its last save keeps the
    latest revision's value; any other key takes the questionnaire's answer."""
    base, base_contact = questionnaire_base(records)
    latest = records[0]
    empty = StudentProfile().model_dump(mode="json")
    mine_data, theirs = mine.model_dump(mode="json"), latest.student_profile.model_dump(mode="json")
    merged = {key: theirs[key] if mine_data[key] == base.get(key, empty[key]) else mine_data[key] for key in mine_data}
    original = dict(original or {})
    mine_contact = original.get("contact") if isinstance(original.get("contact"), dict) else {}
    theirs_contact = (latest.original_profile or {}).get("contact")
    theirs_contact = theirs_contact if isinstance(theirs_contact, dict) else {}
    contact = {k: theirs_contact.get(k, "") if mine_contact.get(k, "") == base_contact.get(k, "") else mine_contact.get(k, "")
               for k in CONTACT_FIELDS}
    if mine_contact or theirs_contact or base_contact:
        original[MARKER] = {k: mine_contact.get(k, "") for k in CONTACT_FIELDS}
        original["contact"] = contact
    return StudentProfile.model_validate(merged), original


class ProfileStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.file_lookup = None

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
            if version not in {0, 1, 2, 3, 4}:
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

            # Append a canonical migration snapshot; never rewrite historical profile bodies.
            c.execute('BEGIN IMMEDIATE')
            rows = c.execute('SELECT p.* FROM profiles p WHERE revision=(SELECT MAX(revision) FROM profiles WHERE owner=p.owner)').fetchall()
            for row in rows:
                old = ProfileRead.model_validate_json(row['body'])
                if old.resume_records is not None:
                    continue
                try:
                    basic, records = portfolio.from_student(old.student_profile, old.original_profile)
                except (ValueError, TypeError, AttributeError, KeyError) as error:
                    # One unusual stored answer must not stop the service; that account stays on its old revision.
                    logging.getLogger(__name__).warning('profile portfolio migration skipped for one account: %s', type(error).__name__)
                    continue
                result = old.model_copy(deep=True)
                result.basic, result.resume_records = basic, records
                # Migration is not a questionnaire save: keep its actual date and newer drafts intact.
                result.questionnaire_state = None
                result.profile_revision += 1
                result.created_at = datetime.now(timezone.utc).isoformat()
                result.profile_hash = self._hash(result)
                identifier = str(uuid5(NAMESPACE_URL, 'profile-portfolio-migration:' + row['owner'] + ':' + str(row['revision'])))
                c.execute('INSERT INTO profiles VALUES(?,?,?,?,?,?)', (row['owner'], result.profile_revision, str(result.submission_id), identifier, 'portfolio-migration-v1', result.model_dump_json()))
            c.execute('PRAGMA user_version=4')

    @staticmethod
    def _hash(record):
        return hashlib.sha256(canonical({'student_profile': record.student_profile.model_dump(mode='json'),
            'basic': record.basic.model_dump(mode='json'), 'resume_records': [r.model_dump(mode='json') for r in record.resume_records]}).encode()).hexdigest()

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

    def review_profile(self, owner: str, expected_revision: int, answers: StudentProfile | None):
        """Use the same questionnaire merge and project identities as the eventual save."""
        with self.connection() as c:
            rows = c.execute("SELECT body FROM profiles WHERE owner=? ORDER BY revision DESC", (owner,)).fetchall()
        history = [ProfileRead.model_validate_json(row['body']) for row in rows]
        latest = history[0] if history else None
        if (latest.profile_revision if latest else 0) != expected_revision:
            raise RevisionConflict()
        previous = latest.resume_records or [] if latest else []
        if answers is None:
            return latest.student_profile if latest else StudentProfile(), previous
        if latest:
            answers, _ = merge_questionnaire_save(history, answers, None)
            if answers.experience == latest.student_profile.experience:
                return answers, previous
        _, records = portfolio.from_student(answers, None, previous_records=previous, changed={'experience'})
        return answers, records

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

    def confirm(self, owner: str, payload: ProfileWrite, missing: list[str] = (), merge_questionnaire: bool = False, edit: dict | None = None, *, db=None) -> ProfileRead:
        # Keep fingerprints of requests stored before allow_incomplete and contact existed unchanged.
        body = payload.model_dump(mode="json", exclude={k for k, keep in (("allow_incomplete", payload.allow_incomplete),
                                                                         ("contact", payload.contact is not None)) if not keep})
        if not payload.review_changes:
            body.pop("review_changes", None)
        if edit is not None:
            body = edit
        fingerprint = hashlib.sha256(canonical(body).encode()).hexdigest()
        # A form save can stage the profile in its caller-owned transaction. A failed material
        # commit then rolls it back without publishing an extra profile revision or replay record.
        if db is not None and not db.in_transaction:
            raise ValueError('A caller-owned profile transaction is required')
        with (self.connection() if db is None else nullcontext(db)) as c:
            if db is None:
                c.execute("BEGIN IMMEDIATE")
            previous = c.execute("SELECT request_hash, body FROM profiles WHERE owner=? AND request_id=?", (owner, str(payload.request_id))).fetchone()
            if previous:
                if previous["request_hash"] != fingerprint:
                    raise RevisionConflict()
                return ProfileRead.model_validate_json(previous["body"])
            rows = c.execute("SELECT revision, submission_id, body FROM profiles WHERE owner=? ORDER BY revision DESC", (owner,)).fetchall()
            last = rows[0] if rows else None
            revision = last["revision"] if last else 0
            if revision != payload.expected_revision:
                raise RevisionConflict()
            previous_record = ProfileRead.model_validate_json(last['body']) if last else None
            student, original = payload.student_profile, payload.original_profile
            if merge_questionnaire and last:
                records = [ProfileRead.model_validate_json(r["body"]) for r in rows]
                student, original = merge_questionnaire_save(records, student, original)
                missing = [i.field for i in original_issues(student)]
            elif original is None and last:
                # A profile-page save keeps what it does not edit; the questionnaire answers stay with their own revision.
                original = ProfileRead.model_validate_json(last["body"]).original_profile
            if payload.contact is not None:
                original = {**(original or {}), "contact": payload.contact.model_dump()}
            previous_basic = previous_record.basic if previous_record else None
            previous_records = previous_record.resume_records or [] if previous_record else []
            if edit is not None:
                from .schemas import Basic, ResumeRecord
                basic = previous_basic or Basic()
                records = [r.model_copy(deep=True) for r in previous_records]
                if edit['operation'] == 'basic':
                    basic = Basic.model_validate(edit['basic'])
                else:
                    identifier = edit['identifier']
                    existing = next((r for r in records if str(r.id) == identifier), None)
                    if edit['operation'] == 'delete' and existing is None:
                        raise KeyError('RECORD_NOT_FOUND')
                    if edit['operation'] == 'delete':
                        records = [r for r in records if str(r.id) != identifier]
                    elif edit['operation'] == 'record':
                        record = ResumeRecord.model_validate(edit['record'])
                        records = [record if str(r.id) == identifier else r for r in records]
                        if existing is None:
                            records.append(record)
                student = portfolio.project(previous_record.student_profile if previous_record else student, basic, records)
                missing = [i.field for i in original_issues(student)]
            else:
                changed = [k for k in portfolio.FACT_SECTIONS if not previous_record or getattr(student, k) != getattr(previous_record.student_profile, k)]
                basic, records = portfolio.from_student(student, original, previous_basic, previous_records, changed)
                student = portfolio.project(student, basic, records)
            if payload.review_changes:
                from .review import apply_changes
                student = apply_changes(student, basic, records, payload.review_changes)
                missing = [i.field for i in original_issues(student)]
            if self.file_lookup:
                for r in records:
                    if any(self.file_lookup(owner, file_id) is None for file_id in r.file_ids):
                        raise KeyError('FILE_NOT_FOUND')
            if any(getattr(basic, k) for k in CONTACT_FIELDS) or isinstance(original, dict) and 'contact' in original or payload.contact is not None or edit is not None:
                original = {**(original or {}), 'contact': {k: getattr(basic, k) for k in CONTACT_FIELDS}}
            result = record_profile(student, last["submission_id"] if last else str(uuid4()), revision + 1, missing)
            result.basic, result.resume_records = basic, records
            result.profile_hash = self._hash(result)
            result.original_profile = original
            result.questionnaire_state = payload.questionnaire_state
            c.execute("INSERT INTO profiles VALUES(?,?,?,?,?,?)", (owner, result.profile_revision, str(result.submission_id),
                       str(payload.request_id), fingerprint, result.model_dump_json()))
        return result

    def edit_portfolio(self, owner, payload, operation, identifier=None, *, db=None):
        edit = payload.model_dump(mode='json')
        edit.update(operation=operation, identifier=str(identifier) if identifier else None)
        return self.confirm(owner, ProfileWrite(student_profile=StudentProfile(), expected_revision=payload.expected_revision,
            request_id=payload.request_id, confirmed=True, data_processing_consent=True, allow_incomplete=True), edit=edit, db=db)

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
