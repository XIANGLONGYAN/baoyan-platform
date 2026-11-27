"""Additive schema and durable request receipts; no document JSON migration."""
from datetime import datetime, timedelta, timezone
import hashlib
from ...profile_intake.store import canonical
from ..store import Conflict, GenerationState, now


def init(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS submission_requests(owner TEXT NOT NULL,request_id TEXT NOT NULL,
          operation TEXT NOT NULL,fingerprint TEXT NOT NULL,state TEXT NOT NULL,created_at TEXT NOT NULL,
          result TEXT,error TEXT,is_ai INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(owner,request_id));
        CREATE TABLE IF NOT EXISTS submission_plans(id TEXT PRIMARY KEY,owner TEXT NOT NULL,application_id TEXT NOT NULL,body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS submission_exports(id TEXT PRIMARY KEY,owner TEXT NOT NULL,application_id TEXT NOT NULL,body TEXT NOT NULL,content BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS document_applications(document_id TEXT NOT NULL,owner TEXT NOT NULL,application_id TEXT NOT NULL,PRIMARY KEY(owner,document_id));
    ''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(submission_requests)')}
    if 'is_ai' not in columns:
        db.execute('ALTER TABLE submission_requests ADD COLUMN is_ai INTEGER NOT NULL DEFAULT 1')


def reserve(store, owner, request_id, operation, payload, *, ai=True):
    digest = hashlib.sha256(canonical([operation, payload]).encode()).hexdigest()
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT * FROM submission_requests WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if old:
            if old['operation'] != operation or old['fingerprint'] != digest:
                raise Conflict()
            if old['state'] == 'completed':
                import json
                return json.loads(old['result'])
            raise GenerationState(old['error'] or 'SUBMISSION_IN_PROGRESS')
        if ai:
            recent = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
            pending = db.execute("SELECT owner FROM submission_requests WHERE is_ai=1 AND state='pending' AND created_at>?", (recent,)).fetchall()
            if any(row['owner'] == owner for row in pending):
                raise GenerationState('SUBMISSION_IN_PROGRESS')
            if len(pending) >= 20:
                raise GenerationState('ASSIST_BUSY')
            day = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
            if db.execute('SELECT COUNT(*) FROM submission_requests WHERE owner=? AND is_ai=1 AND created_at>?', (owner, day)).fetchone()[0] >= 100:
                raise GenerationState('ASSIST_LIMIT_REACHED')
        db.execute('INSERT INTO submission_requests(owner,request_id,operation,fingerprint,state,created_at,result,error,is_ai) VALUES(?,?,?,?,?,?,?,?,?)',
                   (owner, str(request_id), operation, digest, 'pending', now(), None, None, int(ai)))
    return None


def finish(store, owner, request_id, result=None, error=None):
    with store.connection() as db:
        db.execute('UPDATE submission_requests SET state=?,result=?,error=? WHERE owner=? AND request_id=?',
                   ('completed' if result is not None else 'failed', result.model_dump_json() if result is not None else None,
                    error, owner, str(request_id)))
