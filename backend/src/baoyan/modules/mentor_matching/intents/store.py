import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from ..discovery import now
from ..provenance import repair_intent_homepage
from .schemas import Intent


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class Conflict(ValueError):
    pass


class IntentStore:
    def __init__(self, path: Path):
        self.path = path

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Invalid intent private path')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.db() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS mentor_collaboration_jobs(
                    id TEXT PRIMARY KEY,owner TEXT NOT NULL,intent_id TEXT NOT NULL,request_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id));
                CREATE INDEX IF NOT EXISTS mentor_collaboration_owner ON mentor_collaboration_jobs(owner,intent_id);
                CREATE TABLE IF NOT EXISTS mentor_intents(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
                    body TEXT NOT NULL, UNIQUE(owner,source_key));
                CREATE TABLE IF NOT EXISTS mentor_intent_versions(
                    id TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL,
                    body TEXT NOT NULL,PRIMARY KEY(owner,id,revision));
                CREATE TABLE IF NOT EXISTS mentor_intent_reorders(
                    owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,
                    result TEXT NOT NULL,PRIMARY KEY(owner,request_id));
                CREATE TABLE IF NOT EXISTS mentor_intent_requests(
                    owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,
                    id TEXT NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(owner,request_id));
            ''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, owner, identifier):
        with self.db() as db:
            row = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        return json.loads(row[0]) if row else None

    def all(self, owner):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT body FROM mentor_intents WHERE owner=? ORDER BY rowid DESC', (owner,))]

    def versions(self, owner, identifier):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT body FROM mentor_intent_versions WHERE owner=? AND id=? ORDER BY revision DESC', (owner, str(identifier)))]

    def fingerprint(self, operation, payload, identifier=''):
        return hashlib.sha256(dump([operation, str(identifier), payload.model_dump(mode='json')]).encode()).hexdigest()

    def _replay(self, db, owner, request_id, fingerprint):
        if db.execute('SELECT 1 FROM mentor_intent_reorders WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone():
            raise Conflict('INTENT_REQUEST_CONFLICT')
        receipt = db.execute('SELECT * FROM mentor_intent_requests WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if not receipt:
            return None
        if receipt['fingerprint'] != fingerprint:
            raise Conflict('INTENT_REQUEST_CONFLICT')
        row = db.execute('SELECT body FROM mentor_intent_versions WHERE owner=? AND id=? AND revision=?', (owner, receipt['id'], receipt['revision'])).fetchone()
        return json.loads(row[0])

    def replay(self, owner, operation, payload, identifier=''):
        with self.db() as db:
            return self._replay(db, owner, payload.request_id, self.fingerprint(operation, payload, identifier))

    def _receipt(self, db, owner, payload, fingerprint, row):
        db.execute('INSERT INTO mentor_intent_requests VALUES(?,?,?,?,?)', (owner, str(payload.request_id), fingerprint, row['id'], row['revision']))

    def _version(self, db, owner, row):
        db.execute('INSERT INTO mentor_intent_versions VALUES(?,?,?,?)', (row['id'], owner, row['revision'], dump(row)))

    def create(self, owner, payload, snapshot):
        fingerprint = self.fingerprint('create', payload)
        source_key = f"library:{payload.library_id}" if payload.library_id else (f"discovery:{payload.discovery_id}:{payload.candidate_index}" if payload.discovery_id else f"manual:{payload.request_id}")
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, fingerprint)
            if old:
                return old
            existing = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND source_key=?', (owner, source_key)).fetchone()
            if existing:
                # Joining the same candidate never resets notes, restores archives or replaces evidence.
                row = json.loads(existing[0])
                if payload.library_id and row['preferences']['archived']:
                    row['preferences']['archived'] = False
                    row.update(revision=row['revision'] + 1, updated_at=now())
                    db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, row['id']))
                    self._version(db, owner, row)
            else:
                count = db.execute('SELECT count(*) FROM mentor_intents WHERE owner=?', (owner,)).fetchone()[0]
                if count >= 1000:
                    raise Conflict('INTENT_LIMIT_REACHED')
                row = dict(snapshot, id=str(uuid4()), revision=1, created_at=now(), updated_at=now(), preferences=payload.preferences.model_dump(mode='json'))
                if snapshot.get('origin') == 'discovery':
                    row['preferences']['personal_info']['match_explanation'] = snapshot['target']['fit_reason']
                db.execute('INSERT INTO mentor_intents VALUES(?,?,?,?)', (row['id'], owner, source_key, dump(row)))
                self._version(db, owner, row)
            self._receipt(db, owner, payload, fingerprint, row)
            return row

    def edit(self, owner, identifier, payload):
        fingerprint = self.fingerprint('edit', payload, identifier)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, fingerprint)
            if old:
                return old
            record = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if not record:
                return None
            row = json.loads(record[0])
            if row['revision'] != payload.expected_revision:
                raise Conflict('INTENT_REVISION_CONFLICT')
            row.update(revision=row['revision'] + 1, updated_at=now(), preferences=payload.preferences.model_dump(mode='json'))
            db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, str(identifier)))
            self._version(db, owner, row)
            self._receipt(db, owner, payload, fingerprint, row)
            return row

    def reorder(self, owner, payload):
        fingerprint = self.fingerprint('reorder', payload)
        ids = [str(i) for i in payload.ids]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            receipt = db.execute('SELECT fingerprint,result FROM mentor_intent_reorders WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise Conflict('INTENT_REQUEST_CONFLICT')
                return json.loads(receipt['result'])
            if db.execute('SELECT 1 FROM mentor_intent_requests WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone():
                raise Conflict('INTENT_REQUEST_CONFLICT')
            rows = {r['id']: json.loads(r['body']) for r in db.execute('SELECT id,body FROM mentor_intents WHERE owner=?', (owner,))}
            active = {i for i, r in rows.items() if not r['preferences']['archived']}
            if len(set(ids)) != len(ids) or set(ids) != active or set(payload.revisions) != active:
                raise Conflict('INTENT_ORDER_CONFLICT')
            if any(rows[i]['revision'] != payload.revisions[i] for i in ids):
                raise Conflict('INTENT_REVISION_CONFLICT')
            for position, identifier in enumerate(ids):
                row = rows[identifier]
                row['preferences']['position'] = position
                row.update(revision=row['revision'] + 1, updated_at=now())
                db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, identifier))
                self._version(db, owner, row)
            result = [rows[i] for i in ids]
            db.execute('INSERT INTO mentor_intent_reorders VALUES(?,?,?,?)', (owner, str(payload.request_id), fingerprint, dump(result)))
            return result

    @staticmethod
    def public(row):
        return Intent(**{k: v for k, v in repair_intent_homepage(row).items() if not k.startswith('_')})
