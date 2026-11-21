"""Versioned application records and idempotent writes in private SQLite."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4
from zoneinfo import ZoneInfo

from .schemas import ProjectRead, ProjectPage, Version, Reminder, ReminderPage


def now(): return datetime.now(timezone.utc).isoformat()


def canonical(value): return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class Conflict(ValueError):
    pass


class ApplicationStore:
    def __init__(self, path: Path): self.path = Path(path)

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink(): raise ValueError('Invalid application data path')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600); os.close(fd); self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS application_projects(
                id TEXT PRIMARY KEY,owner TEXT NOT NULL,revision INTEGER NOT NULL,archived INTEGER NOT NULL,search TEXT NOT NULL,body TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS applications_owner ON application_projects(owner,archived);
                CREATE TABLE IF NOT EXISTS application_versions(id TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL,body TEXT NOT NULL,PRIMARY KEY(id,revision));
                CREATE TABLE IF NOT EXISTS application_requests(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,id TEXT NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(owner,request_id));
                CREATE TABLE IF NOT EXISTS application_dismissals(owner TEXT NOT NULL,id TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(owner,id));''')
            from .calendar import init
            init(db)
            from .progress import init as init_progress
            init_progress(db)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10); db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    def _fingerprint(self, payload, identifier=''):
        return hashlib.sha256(canonical({'id': str(identifier), 'payload': payload.model_dump(mode='json')}).encode()).hexdigest()

    def _replay(self, db, owner, request_id, fingerprint):
        row = db.execute('SELECT * FROM application_requests WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if not row: return None
        if row['fingerprint'] != fingerprint: raise Conflict('APPLICATION_REQUEST_CONFLICT')
        old = db.execute('SELECT body FROM application_versions WHERE owner=? AND id=? AND revision=?', (owner, row['id'], row['revision'])).fetchone()
        return ProjectRead.model_validate_json(old[0])

    def replay(self, owner, payload, identifier=''):
        with self.db() as db: return self._replay(db, owner, payload.request_id, self._fingerprint(payload, identifier))

    def read(self, owner, identifier, revision=None):
        with self.db() as db:
            if revision is None:
                row = db.execute('SELECT body FROM application_projects WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            else:
                row = db.execute('SELECT body FROM application_versions WHERE owner=? AND id=? AND revision=?', (owner, str(identifier), revision)).fetchone()
        return ProjectRead.model_validate_json(row[0]) if row else None

    def list(self, owner, *, offset=0, limit=100, archived=False, query=''):
        where, args = 'owner=?', [owner]
        if archived is not None: where += ' AND archived=?'; args.append(int(archived))
        if query:
            escaped = query.lower().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            where += " AND search LIKE ? ESCAPE '\\'"; args.append('%' + escaped + '%')
        with self.db() as db:
            total = db.execute('SELECT count(*) FROM application_projects WHERE ' + where, args).fetchone()[0]
            rows = db.execute('SELECT body FROM application_projects WHERE ' + where + ' ORDER BY rowid DESC LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
        return ProjectPage(items=[ProjectRead.model_validate_json(r[0]) for r in rows], total=total, offset=offset, limit=limit)

    def write(self, owner, payload, data, refs, profile_hash, identifier=None):
        fingerprint = self._fingerprint(payload, identifier or '')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, fingerprint)
            if old: return old
            previous = None
            if identifier:
                row = db.execute('SELECT body FROM application_projects WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
                if not row: return None
                previous = ProjectRead.model_validate_json(row[0])
                if previous.revision != payload.expected_revision: raise Conflict('APPLICATION_REVISION_CONFLICT')
            elif db.execute('SELECT count(*) FROM application_projects WHERE owner=?', (owner,)).fetchone()[0] >= 1000:
                raise Conflict('APPLICATION_LIMIT_REACHED')
            change = 'created' if not previous else 'archived' if data.archived and not previous.data.archived else 'reopened' if previous.data.archived and not data.archived else 'edited'
            record = ProjectRead(id=previous.id if previous else uuid4(), revision=previous.revision + 1 if previous else 1,
                                 created_at=previous.created_at if previous else now(), updated_at=now(), data=data,
                                 material_refs=refs, profile_hash=profile_hash, change=change)
            raw = record.model_dump_json()
            db.execute('INSERT INTO application_projects VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,archived=excluded.archived,search=excluded.search,body=excluded.body',
                       (str(record.id), owner, record.revision, int(data.archived), ' '.join([data.school, data.department, data.program, data.cycle, data.notes]).lower(), raw))
            db.execute('INSERT INTO application_versions VALUES(?,?,?,?)', (str(record.id), owner, record.revision, raw))
            db.execute('INSERT INTO application_requests VALUES(?,?,?,?,?)', (owner, str(payload.request_id), fingerprint, str(record.id), record.revision))
        return record

    def versions(self, owner, identifier, before=None):
        with self.db() as db:
            rows = db.execute('SELECT body FROM application_versions WHERE owner=? AND id=? AND revision<? ORDER BY revision DESC LIMIT 50',
                              (owner, str(identifier), before or 2**63-1)).fetchall()
        records = [ProjectRead.model_validate_json(r[0]) for r in rows]
        return [Version(revision=r.revision, updated_at=r.updated_at, change=r.change, school=r.data.school, stage=r.data.stage) for r in records]

    def reminders(self, owner, *, horizon_days=14, include_dismissed=False, instant=None):
        instant = instant or datetime.now(timezone.utc)
        local = instant.astimezone(ZoneInfo('Asia/Shanghai')).date()
        with self.db() as db:
            rows = db.execute('SELECT body FROM application_projects WHERE owner=? AND archived=0', (owner,)).fetchall()
            dismissed = {r[0] for r in db.execute('SELECT id FROM application_dismissals WHERE owner=?', (owner,))}
        reminders = []
        for row in rows:
            record = ProjectRead.model_validate_json(row[0]); data = record.data
            if data.stage in ('rejected', 'withdrawn'): continue
            dates = []
            if data.deadline and data.stage in ('planning', 'preparing'): dates.append(('application', data.deadline))
            if data.interview_at and data.stage in ('submitted', 'interview', 'waitlist'): dates.append(('interview', data.interview_at))
            if data.offer and data.offer.decision == 'pending' and data.offer.confirm_by: dates.append(('offer', data.offer.confirm_by))
            if data.follow_up_at: dates.append(('follow_up', data.follow_up_at))
            for kind, due in dates:
                if due > instant + timedelta(days=horizon_days): continue
                identifier = hashlib.sha256(f'{record.id}:{kind}:{due.astimezone(timezone.utc).isoformat()}'.encode()).hexdigest()
                if identifier in dismissed and not include_dismissed: continue
                reminders.append(Reminder(id=identifier, project_id=record.id, title=data.school + (' · ' + data.program if data.program else ''),
                    kind=kind, due_at=due, level='overdue' if due < instant else 'today' if due.astimezone(ZoneInfo('Asia/Shanghai')).date() == local else 'upcoming',
                    dismissed=identifier in dismissed, source_url=str(data.source_url) if data.source_url else None))
        return ReminderPage(generated_at=instant.isoformat(), items=sorted(reminders, key=lambda r: r.due_at))

    def dismiss(self, owner, identifier, dismissed=True):
        # Verify ownership through the current event rather than trusting the hash.
        if not any(row.id == identifier for row in self.reminders(owner, horizon_days=36500, include_dismissed=True).items): return False
        with self.db() as db:
            if dismissed: db.execute('INSERT OR IGNORE INTO application_dismissals VALUES(?,?,?)', (owner, identifier, now()))
            else: db.execute('DELETE FROM application_dismissals WHERE owner=? AND id=?', (owner, identifier))
        return True
