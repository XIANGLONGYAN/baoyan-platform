from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from .schemas import DocumentRead, DocumentSummary, DocumentWrite, EditWrite, FileRead


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(ValueError):
    pass


class GenerationState(ValueError):
    def __init__(self, code):
        self.code = code


class MaterialStore:
    def __init__(self, root: Path):
        self.root, self.path = Path(root), Path(root) / 'materials.sqlite3'

    def init(self):
        if self.root.is_symlink() or self.path.is_symlink():
            raise ValueError('材料目录不能为符号链接')
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        (self.root / 'files').mkdir(mode=0o700, exist_ok=True)
        if (self.root / 'files').is_symlink():
            raise ValueError('材料目录不能为符号链接')
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
              CREATE TABLE IF NOT EXISTS material_commits(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,document_id TEXT,revision INTEGER NOT NULL,PRIMARY KEY(owner,request_id));
              CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, owner TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS versions(id TEXT NOT NULL, owner TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(id,revision));
              CREATE TABLE IF NOT EXISTS generations(owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, document_id TEXT, error TEXT, PRIMARY KEY(owner,request_id));
              CREATE INDEX IF NOT EXISTS materials_owner ON documents(owner);
              CREATE INDEX IF NOT EXISTS material_files_owner ON files(owner);
              CREATE TABLE IF NOT EXISTS current_resumes(owner TEXT PRIMARY KEY, file_id TEXT NOT NULL, marked_at TEXT NOT NULL);
            ''')
            from .packages import init_packages
            init_packages(db)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add_file(self, owner, filename, media_type, data, text, warning, *, identifier=None, current_resume=False):
        from uuid import UUID
        identifier = str(UUID(str(identifier))) if identifier is not None else str(uuid4())
        record = FileRead(id=identifier, filename=filename, media_type=media_type, bytes=len(data),
                          sha256=hashlib.sha256(data).hexdigest(), created_at=now(), text=text, parse_warning=warning)
        path = self.root / 'files' / identifier
        created = False
        try:
            with self.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                old = db.execute('SELECT owner,body FROM files WHERE id=?',(identifier,)).fetchone()
                if old:
                    previous=FileRead.model_validate_json(old['body'])
                    if old['owner']!=owner or previous.sha256!=record.sha256:raise Conflict()
                    if current_resume:self._mark_resume(db,owner,identifier)
                    return self._flag(db,owner,previous)
                if path.is_symlink():raise ValueError('Invalid material path')
                if path.exists():
                    if hashlib.sha256(path.read_bytes()).hexdigest()!=record.sha256:raise Conflict()
                    path.unlink()  # Matching orphan left by an interrupted deterministic file creation.
                count = db.execute('SELECT COUNT(*) FROM files WHERE owner=?', (owner,)).fetchone()[0]
                if count >= 100:
                    raise GenerationState('FILE_LIMIT_REACHED')
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                created = True
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(data)
                db.execute('INSERT INTO files VALUES(?,?,?)', (identifier, owner, record.model_dump_json(exclude={'current_resume'})))
                if current_resume:
                    self._mark_resume(db, owner, identifier)
                    record.current_resume = True
        except Exception:
            if created:
                path.unlink(missing_ok=True)
            raise
        return record

    @staticmethod
    def _mark_resume(db, owner, identifier):
        db.execute('INSERT INTO current_resumes VALUES(?,?,?) ON CONFLICT(owner) DO UPDATE SET file_id=excluded.file_id, marked_at=excluded.marked_at',
                   (owner, str(identifier), now()))

    @staticmethod
    def _flag(db, owner, record):
        row = db.execute('SELECT file_id FROM current_resumes WHERE owner=?', (owner,)).fetchone()
        record.current_resume = bool(row) and row[0] == str(record.id)
        return record

    def files(self, owner):
        with self.connection() as db:
            return [self._flag(db, owner, FileRead.model_validate_json(r[0])) for r in db.execute('SELECT body FROM files WHERE owner=? ORDER BY rowid DESC', (owner,)).fetchall()]

    def file(self, owner, identifier):
        with self.connection() as db:
            row = db.execute('SELECT body FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            return self._flag(db, owner, FileRead.model_validate_json(row[0])) if row else None

    def current_resume(self, owner):
        with self.connection() as db:
            row = db.execute('SELECT f.body FROM current_resumes c JOIN files f ON f.id=c.file_id AND f.owner=c.owner WHERE c.owner=?', (owner,)).fetchone()
        return FileRead.model_validate_json(row[0]).model_copy(update={'current_resume': True}) if row else None

    def set_current_resume(self, owner, identifier):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if not row:
                return None
            self._mark_resume(db, owner, identifier)
        return FileRead.model_validate_json(row[0]).model_copy(update={'current_resume': True})

    def delete_file(self, owner, identifier):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone():
                return False
            (self.root / 'files' / str(identifier)).unlink(missing_ok=True)
            db.execute('DELETE FROM files WHERE owner=? AND id=?', (owner, str(identifier)))
            db.execute('DELETE FROM current_resumes WHERE owner=? AND file_id=?', (owner, str(identifier)))
        return True

    def create(self, owner, payload: DocumentWrite, **metadata):
        record = DocumentRead(id=uuid4(), kind=payload.kind, title=payload.title, body=payload.body,
                              revision=1, created_at=now(), updated_at=now(), reviewed=False, **metadata)
        with self.connection() as db:
            self._insert(db, owner, record)
        return record

    def _insert(self, db, owner, record):
        db.execute('INSERT INTO documents VALUES(?,?,?,?)', (str(record.id), owner, record.revision, record.model_dump_json()))
        db.execute('INSERT INTO versions VALUES(?,?,?,?)', (str(record.id), owner, record.revision, record.model_dump_json()))

    def read(self, owner, identifier, revision=None):
        with self.connection() as db:
            if revision is None:
                row = db.execute('SELECT body FROM documents WHERE id=? AND owner=?', (str(identifier), owner)).fetchone()
            else:
                row = db.execute('SELECT body FROM versions WHERE id=? AND owner=? AND revision=?', (str(identifier), owner, revision)).fetchone()
        return DocumentRead.model_validate_json(row[0]) if row else None

    def list(self, owner):
        with self.connection() as db:
            rows = db.execute('SELECT body FROM documents WHERE owner=? ORDER BY rowid DESC', (owner,)).fetchall()
        return [DocumentSummary(**DocumentRead.model_validate_json(r[0]).model_dump(include=set(DocumentSummary.model_fields))) for r in rows]

    def versions(self, owner, identifier):
        with self.connection() as db:
            rows = db.execute('SELECT body FROM versions WHERE id=? AND owner=? ORDER BY revision DESC', (str(identifier), owner)).fetchall()
        return [DocumentSummary(**DocumentRead.model_validate_json(r[0]).model_dump(include=set(DocumentSummary.model_fields))) for r in rows]

    def edit(self, owner, identifier, payload: EditWrite):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM documents WHERE id=? AND owner=?', (str(identifier), owner)).fetchone()
            if not row:
                return None
            record = DocumentRead.model_validate_json(row[0])
            if payload.expected_revision != record.revision:
                raise Conflict()
            record = record.model_copy(update=dict(title=payload.title, body=payload.body, reviewed=payload.reviewed,
                                                   revision=record.revision + 1, updated_at=now()))
            db.execute('UPDATE documents SET revision=?,body=? WHERE id=? AND owner=?', (record.revision, record.model_dump_json(), str(identifier), owner))
            db.execute('INSERT INTO versions VALUES(?,?,?,?)', (str(identifier), owner, record.revision, record.model_dump_json()))
        return record

    def delete(self, owner, identifier):
        with self.connection() as db:
            if not db.execute('DELETE FROM documents WHERE id=? AND owner=?', (str(identifier), owner)).rowcount:
                return False
            db.execute('DELETE FROM versions WHERE id=? AND owner=?', (str(identifier), owner))
            db.execute('UPDATE material_commits SET document_id=NULL WHERE document_id=? AND owner=?',(str(identifier),owner))
            db.execute('UPDATE generations SET document_id=NULL WHERE document_id=? AND owner=?', (str(identifier), owner))
        return True

    def reserve(self, owner, request_id, fingerprint):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM generations WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
            if row:
                if row['fingerprint'] != fingerprint:
                    raise Conflict()
                if row['state'] == 'completed' and row['document_id']:
                    return row['document_id']
                raise GenerationState(row['error'] or ('GENERATION_IN_PROGRESS' if row['state'] == 'pending' else 'GENERATION_NOT_REPLAYABLE'))
            cutoff = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
            if db.execute("SELECT 1 FROM generations WHERE owner=? AND state='pending' AND created_at>?", (owner, cutoff)).fetchone():
                raise GenerationState('GENERATION_IN_PROGRESS')
            db.execute('INSERT INTO generations VALUES(?,?,?,?,?,?,?)', (owner, str(request_id), fingerprint, 'pending', now(), None, None))
        return None

    def generated(self, owner, request_id, payload, **metadata):
        record = DocumentRead(id=uuid4(), kind=payload.kind, title=payload.title, body=payload.body,
                              revision=1, created_at=now(), updated_at=now(), reviewed=False, **metadata)
        with self.connection() as db:
            self._insert(db, owner, record)
            db.execute("UPDATE generations SET state='completed',document_id=? WHERE owner=? AND request_id=?", (str(record.id), owner, str(request_id)))
        return record

    def failed(self, owner, request_id, code):
        with self.connection() as db:
            db.execute("UPDATE generations SET state='failed',error=? WHERE owner=? AND request_id=?", (code, owner, str(request_id)))

    def commit_replay(self,owner,request_id,fingerprint):
        with self.connection() as db:return self._commit_replay(db,owner,request_id,fingerprint)

    def _commit_replay(self,db,owner,request_id,fingerprint):
        row=db.execute('SELECT * FROM material_commits WHERE owner=? AND request_id=?',(owner,str(request_id))).fetchone()
        if not row:return None
        if row['fingerprint']!=fingerprint:raise Conflict()
        if not row['document_id']:raise GenerationState('REVISION_COMMIT_REMOVED')
        record=db.execute('SELECT body FROM versions WHERE owner=? AND id=? AND revision=?',(owner,row['document_id'],row['revision'])).fetchone()
        if not record:raise GenerationState('REVISION_COMMIT_REMOVED')
        return DocumentRead.model_validate_json(record[0])

    def commit(self,owner,request_id,fingerprint,payload,*,identifier=None,expected_revision=None,metadata=None):
        from uuid import uuid5,NAMESPACE_URL
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE');old=self._commit_replay(db,owner,request_id,fingerprint)
            if old:return old
            previous=None
            if identifier:
                row=db.execute('SELECT body FROM documents WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
                if not row:raise GenerationState('DOCUMENT_NOT_FOUND')
                previous=DocumentRead.model_validate_json(row[0])
                if previous.revision!=expected_revision:raise Conflict()
                data=previous.model_dump(mode='json');data.update({**(metadata or {}),'body':payload.body,'title':payload.title,'reviewed':False,'updated_at':now(),'revision':previous.revision+1})
                record=DocumentRead.model_validate(data)
                db.execute('UPDATE documents SET revision=?,body=? WHERE owner=? AND id=?',(record.revision,record.model_dump_json(),owner,str(record.id)))
                db.execute('INSERT INTO versions VALUES(?,?,?,?)',(str(record.id),owner,record.revision,record.model_dump_json()))
            else:
                record=DocumentRead(id=uuid5(NAMESPACE_URL,'material-commit:'+owner+':'+str(request_id)),kind=payload.kind,title=payload.title,body=payload.body,revision=1,created_at=now(),updated_at=now(),reviewed=False,**(metadata or {}));self._insert(db,owner,record)
            db.execute('INSERT INTO material_commits VALUES(?,?,?,?,?)',(owner,str(request_id),fingerprint,str(record.id),record.revision))
        return record
