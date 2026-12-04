"""Idempotent startup schema, revision snapshots and durable AI reservations."""
from datetime import datetime, timedelta, timezone
import json
from uuid import UUID, uuid4

from .model import PptContent, to_text

OWNER_DAILY = 100
GLOBAL_PENDING = 20


def init_ppt(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS ppt_contents(document_id TEXT NOT NULL, owner TEXT NOT NULL,
        revision INTEGER NOT NULL, template TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY(document_id, revision));
      CREATE INDEX IF NOT EXISTS ppt_contents_owner ON ppt_contents(owner);
      CREATE TABLE IF NOT EXISTS ppt_requests(owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        operation TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, result TEXT, error TEXT,
        PRIMARY KEY(owner, request_id));
      CREATE INDEX IF NOT EXISTS ppt_requests_recent ON ppt_requests(owner, created_at);
    ''')
    if 'application_id' not in {row[1] for row in db.execute('PRAGMA table_info(ppt_contents)')}:
        db.execute('ALTER TABLE ppt_contents ADD COLUMN application_id TEXT')


def attach(db, owner, record):
    if record.kind == 'presentation':
        row = db.execute('SELECT template, content, application_id FROM ppt_contents WHERE owner=? AND document_id=? AND revision=?',
                         (owner, str(record.id), record.revision)).fetchone()
        record.ppt_content = PptContent.model_validate_json(row['content']) if row else None
        record.template = row['template'] if row else None
        record.application_id = UUID(row['application_id']) if row and row['application_id'] else None
    return record


def write_version(db, owner, record):
    if record.ppt_content is not None:
        db.execute('INSERT INTO ppt_contents(document_id,owner,revision,template,content,application_id) VALUES(?,?,?,?,?,?)',
                   (str(record.id), owner, record.revision, record.template, record.ppt_content.model_dump_json(),
                    str(record.application_id) if record.application_id else None))


def remove(db, owner, identifier):
    db.execute('DELETE FROM ppt_contents WHERE document_id=? AND owner=?', (str(identifier), owner))


def save(store, owner, identifier, payload):
    from ..store import Conflict, GenerationState, now
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = store._current(db, owner, identifier)
        if previous is None:
            raise GenerationState('DOCUMENT_NOT_FOUND')
        if previous.kind != 'presentation' or previous.ppt_content is None:
            raise GenerationState('PPT_KIND_REQUIRED')
        if previous.revision != payload.expected_revision:
            raise Conflict()
        record = previous.model_copy(update=dict(title=payload.title, body=to_text(payload.content),
                                                template=payload.template, ppt_content=payload.content, reviewed=False,
                                                revision=previous.revision + 1, updated_at=now()))
        store._update(db, owner, record)
    return record


def reserve(store, owner, request_id, operation, fingerprint):
    from ..store import Conflict, GenerationState, now
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM ppt_requests WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if row:
            if row['fingerprint'] != fingerprint or row['operation'] != operation:
                raise Conflict()
            if row['state'] == 'completed':
                return json.loads(row['result'])
            raise GenerationState(row['error'] or 'PPT_AI_IN_PROGRESS')
        moment = datetime.now(timezone.utc)
        cutoff = (moment - timedelta(minutes=3)).isoformat()
        if db.execute("SELECT 1 FROM ppt_requests WHERE owner=? AND state='pending' AND created_at>?", (owner, cutoff)).fetchone():
            raise GenerationState('PPT_AI_IN_PROGRESS')
        if db.execute("SELECT COUNT(*) FROM ppt_requests WHERE state='pending' AND created_at>?", (cutoff,)).fetchone()[0] >= GLOBAL_PENDING:
            raise GenerationState('PPT_AI_BUSY')
        if db.execute('SELECT COUNT(*) FROM ppt_requests WHERE owner=? AND created_at>?',
                      (owner, (moment - timedelta(days=1)).isoformat())).fetchone()[0] >= OWNER_DAILY:
            raise GenerationState('PPT_AI_LIMIT_REACHED')
        db.execute('INSERT INTO ppt_requests VALUES(?,?,?,?,?,?,?,?)',
                   (owner, str(request_id), fingerprint, operation, 'pending', now(), None, None))
    return None


def finish(store, owner, request_id, result=None, error=None):
    with store.connection() as db:
        _finish(db, owner, request_id, result, error)


def _finish(db, owner, request_id, result=None, error=None):
    db.execute('UPDATE ppt_requests SET state=?, result=?, error=? WHERE owner=? AND request_id=?',
               ('completed' if result is not None else 'failed', json.dumps(result) if result is not None else None,
                error, owner, str(request_id)))


def generated(store, owner, payload, content, profile, evidence, model, usage, *, missing_information=None):
    """Insert the revision and mark its AI request completed in the same transaction."""
    from ..schemas import DocumentRead
    from ..store import now
    record = DocumentRead(id=uuid4(), kind='presentation', title=payload.title, body=to_text(content),
                          revision=1, created_at=now(), updated_at=now(), reviewed=False,
                          template=payload.template, ppt_content=content,
                          application_id=payload.application_id,
                          profile_revision=profile.profile_revision, profile_hash=profile.profile_hash,
                          evidence=evidence, missing_information=missing_information or [], model=model, usage=usage, generation_version='ppt.profile.v1')
    with store.connection() as db:
        store._insert(db, owner, record)
        _finish(db, owner, payload.request_id, dict(document_id=str(record.id), revision=record.revision))
    return record
