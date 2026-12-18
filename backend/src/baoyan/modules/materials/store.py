from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from uuid import UUID, uuid4

from .schemas import DocumentRead, DocumentSummary, DocumentWrite, EditWrite, FileRead
from .resume import store as resume_store
from .ppt import store as ppt_store
from baoyan.storage import artifact_lock

MAX_OWNER_FILE_BYTES = 100 * 1024 * 1024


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
        deleted = self.root / 'files' / '.deleted'
        deleted.mkdir(mode=0o700, exist_ok=True)
        if deleted.is_symlink():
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
            # Existing JSON rows gain category/dimensions in-place; file bytes and IDs stay intact.
            from .file_library import auto_category
            for row in db.execute('SELECT id,body FROM files').fetchall():
                value = json.loads(row['body'])
                if 'category' not in value:
                    current = db.execute('SELECT 1 FROM current_resumes WHERE file_id=?', (row['id'],)).fetchone()
                    value['category'] = auto_category(value['filename'], bool(current))
                    db.execute('UPDATE files SET body=? WHERE id=?', (json.dumps(value, ensure_ascii=False), row['id']))
            from .folders import migrate
            migrate(db)
            from .packages import init_packages
            init_packages(db)
            resume_store.init_resume(db)
            ppt_store.init_ppt(db)
            from .submission.store import init as init_submission
            init_submission(db)
            from .resume.assist import init_assist
            init_assist(db)
            # A process crash can occur after moving a file to the recovery
            # area but before committing its metadata transaction.
            for row in db.execute('SELECT id FROM files').fetchall():
                path = self.root / 'files' / row['id']
                if path.exists() or path.is_symlink():
                    continue
                candidates = sorted(deleted.glob(row['id'] + '-*'), key=lambda item: item.stat().st_mtime_ns, reverse=True)
                if candidates and candidates[0].is_file() and not candidates[0].is_symlink():
                    os.replace(candidates[0], path)
                    path.chmod(0o600)
            for candidate in deleted.iterdir():
                if candidate.is_file() or candidate.is_symlink():
                    candidate.unlink(missing_ok=True)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _write_file_atomically(path, data):
        """Finish a private file before its metadata can become visible in SQLite."""
        descriptor, temporary_name = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
        temporary = Path(temporary_name)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, 'wb') as stream:
                descriptor = None
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            path.chmod(0o600)
        except Exception:
            if descriptor is not None:
                os.close(descriptor)
            temporary.unlink(missing_ok=True)
            raise

    def add_file(self, owner, filename, media_type, data, text, warning, *, identifier=None, current_resume=False, category=None, folder_id=None, width=None, height=None):
        from uuid import UUID
        from .file_library import auto_category
        identifier = str(UUID(str(identifier))) if identifier is not None else str(uuid4())
        record = FileRead(id=identifier, filename=filename, media_type=media_type, bytes=len(data),
                          sha256=hashlib.sha256(data).hexdigest(), created_at=now(), text=text, parse_warning=warning, category=category or auto_category(filename, current_resume), width=width, height=height)
        path = self.root / 'files' / identifier
        created = False
        guard = artifact_lock(self.root)
        guard.__enter__()
        try:
            try:
                with self.connection() as db:
                    db.execute('BEGIN IMMEDIATE')
                    from .folders import destination
                    folder = destination(db, owner, folder_id, category)
                    record.folder_id, record.category = UUID(folder['id']), ((category or record.category) if folder['system_key'] == 'documents' else folder['system_key'] or 'other')
                    old = db.execute('SELECT owner,body FROM files WHERE id=?',(identifier,)).fetchone()
                    if old:
                        previous=FileRead.model_validate_json(old['body'])
                        if old['owner']!=owner or previous.sha256!=record.sha256 or previous.filename!=record.filename or previous.category!=record.category or str(previous.folder_id)!=str(record.folder_id):raise Conflict()
                        if path.is_symlink():
                            raise ValueError('Invalid material path')
                        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != record.sha256:
                            self._write_file_atomically(path, data)
                        if current_resume:self._mark_resume(db,owner,identifier)
                        return self._flag(db,owner,previous)
                    used = db.execute(
                        "SELECT COALESCE(SUM(json_extract(body, '$.bytes')), 0) FROM files WHERE owner=?",
                        (owner,),
                    ).fetchone()[0]
                    if used + len(data) > MAX_OWNER_FILE_BYTES:
                        raise GenerationState('FILE_STORAGE_LIMIT')
                    if path.is_symlink():raise ValueError('Invalid material path')
                    if path.exists():
                        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=record.sha256:raise Conflict()
                    had_existing = path.exists()
                    self._write_file_atomically(path, data)
                    created = not had_existing
                    db.execute('INSERT INTO files VALUES(?,?,?)', (identifier, owner, record.model_dump_json(exclude={'current_resume'})))
                    if current_resume:
                        self._mark_resume(db, owner, identifier)
                        record.current_resume = True
            except Exception:
                if created:
                    path.unlink(missing_ok=True)
                raise
            return record
        finally:
            guard.__exit__(None, None, None)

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

    def edit_file(self, owner, identifier, category=None, filename=None, folder_id=None):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if row is None:
                return None
            record = FileRead.model_validate_json(row[0])
            if folder_id is not None or category is not None:
                from .folders import destination
                folder = destination(db, owner, folder_id, category or record.category)
                record.folder_id, record.category = UUID(folder['id']), ((category or record.category) if folder['system_key'] == 'documents' else folder['system_key'] or 'other')
            if filename is not None:
                record.filename = filename
            record.updated_at = now()
            db.execute('UPDATE files SET body=? WHERE owner=? AND id=?', (record.model_dump_json(exclude={'current_resume'}), owner, str(identifier)))
            return self._flag(db, owner, record)

    def delete_file(self, owner, identifier):
        path = self.root / 'files' / str(identifier)
        recovery = self.root / 'files' / '.deleted' / f'{identifier}-{uuid4().hex}'
        moved = False
        deleted = False
        guard = artifact_lock(self.root)
        guard.__enter__()
        try:
            with self.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone():
                    return False
                # Check references under the same write lock as deletion; a concurrent form commit cannot
                # attach a template/photo/output between the check and byte removal.
                if db.execute("SELECT 1 FROM versions WHERE owner=? AND (json_extract(body,'$.form.template_file_id')=? "
                              "OR json_extract(body,'$.form.photo_file_id')=? OR json_extract(body,'$.form.output_file_id')=?) LIMIT 1",
                              (owner, str(identifier), str(identifier), str(identifier))).fetchone():
                    raise GenerationState('FILE_IN_USE')
                if path.is_symlink():
                    raise ValueError('Invalid material path')
                if path.is_file():
                    os.replace(path, recovery)
                    recovery.chmod(0o600)
                    moved = True
                try:
                    db.execute('DELETE FROM files WHERE owner=? AND id=?', (owner, str(identifier)))
                    db.execute('DELETE FROM current_resumes WHERE owner=? AND file_id=?', (owner, str(identifier)))
                except Exception:
                    if moved and recovery.exists() and not path.exists():
                        os.replace(recovery, path)
                    raise
                deleted = True
            if moved:
                recovery.unlink(missing_ok=True)
            return deleted
        except Exception:
            if moved and recovery.exists() and not path.exists():
                os.replace(recovery, path)
            raise
        finally:
            guard.__exit__(None, None, None)

    def create(self, owner, payload: DocumentWrite, **metadata):
        metadata.setdefault('folder_id', payload.folder_id)
        record = DocumentRead(id=uuid4(), kind=payload.kind, title=payload.title, body=payload.body,
                              revision=1, created_at=now(), updated_at=now(), reviewed=False, **metadata)
        with self.connection() as db:
            self._insert(db, owner, record)
        return record

    @staticmethod
    def _json(record):
        # Resume/PPT content is stored in separate per-revision tables, not in document JSON.
        excluded = set(resume_store.EXCLUDED) | {'ppt_content', 'application_id'}
        if record.submission_plan_id is None:
            excluded.add('submission_plan_id')
        if record.form is None:
            excluded.add('form')  # Keep ordinary documents readable by the existing strict old schema.
        return record.model_dump_json(exclude=excluded)

    def _insert(self, db, owner, record):
        from .folders import destination
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        record.folder_id = UUID(destination(db, owner, record.folder_id)['id'])
        db.execute('INSERT INTO documents VALUES(?,?,?,?)', (str(record.id), owner, record.revision, self._json(record)))
        self._version(db, owner, record)

    def _version(self, db, owner, record):
        if record.form:
            for identifier in (record.form.template_file_id, record.form.photo_file_id, record.form.output_file_id):
                if identifier and not db.execute('SELECT 1 FROM files WHERE owner=? AND id=?', (owner, str(identifier))).fetchone():
                    raise GenerationState('FILE_NOT_FOUND')
        db.execute('INSERT INTO versions VALUES(?,?,?,?)', (str(record.id), owner, record.revision, self._json(record)))
        resume_store.write_version(db, owner, record)
        ppt_store.write_version(db, owner, record)

    def _update(self, db, owner, record):
        db.execute('UPDATE documents SET revision=?,body=? WHERE id=? AND owner=?', (record.revision, self._json(record), str(record.id), owner))
        self._version(db, owner, record)

    def _current(self, db, owner, identifier):
        row = db.execute('SELECT body FROM documents WHERE id=? AND owner=?', (str(identifier), owner)).fetchone()
        return self._attach(db, owner, DocumentRead.model_validate_json(row[0])) if row else None

    @staticmethod
    def _attach(db, owner, record):
        record = ppt_store.attach(db, owner, resume_store.attach(db, owner, record))
        linked = db.execute('SELECT application_id FROM document_applications WHERE owner=? AND document_id=?', (owner, str(record.id))).fetchone()
        if linked:
            from uuid import UUID
            record.application_id = UUID(linked[0])
        return record

    def read(self, owner, identifier, revision=None):
        with self.connection() as db:
            if revision is None:
                return self._current(db, owner, identifier)
            row = db.execute('SELECT body FROM versions WHERE id=? AND owner=? AND revision=?', (str(identifier), owner, revision)).fetchone()
            return self._attach(db, owner, DocumentRead.model_validate_json(row[0])) if row else None

    @staticmethod
    def _summaries(rows):
        fields = set(DocumentSummary.model_fields) - {'template', 'application_id'}
        return [DocumentSummary(**DocumentRead.model_validate_json(r['body']).model_dump(include=fields), template=r['template'], application_id=r['application_id'])
                for r in rows]

    def list(self, owner):
        with self.connection() as db:
            rows = db.execute('SELECT d.body, COALESCE(r.template,p.template) AS template, COALESCE(a.application_id,p.application_id) AS application_id FROM documents d '
                              'LEFT JOIN resume_contents r ON r.document_id=d.id AND r.revision=d.revision AND r.owner=d.owner '
                              'LEFT JOIN ppt_contents p ON p.document_id=d.id AND p.revision=d.revision AND p.owner=d.owner '
                              'LEFT JOIN document_applications a ON a.document_id=d.id AND a.owner=d.owner '
                              'WHERE d.owner=? ORDER BY d.rowid DESC', (owner,)).fetchall()
        return self._summaries(rows)

    def versions(self, owner, identifier):
        with self.connection() as db:
            rows = db.execute('SELECT v.body, COALESCE(r.template,p.template) AS template, COALESCE(a.application_id,p.application_id) AS application_id FROM versions v '
                              'LEFT JOIN resume_contents r ON r.document_id=v.id AND r.revision=v.revision AND r.owner=v.owner '
                              'LEFT JOIN ppt_contents p ON p.document_id=v.id AND p.revision=v.revision AND p.owner=v.owner '
                              'LEFT JOIN document_applications a ON a.document_id=v.id AND a.owner=v.owner '
                              'WHERE v.id=? AND v.owner=? ORDER BY v.revision DESC',
                              (str(identifier), owner)).fetchall()
        return self._summaries(rows)

    @staticmethod
    def _keep_structure(previous, body):
        # A text edit keeps structure only while the text is still its derived body.
        return {} if body == previous.body else {'content': None, 'ppt_content': None, 'template': None}

    def edit(self, owner, identifier, payload: EditWrite):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            record = self._current(db, owner, identifier)
            if record is None:
                return None
            if payload.expected_revision != record.revision:
                raise Conflict()
            from .folders import destination
            folder_id = (UUID(destination(db, owner, payload.folder_id)['id'])
                         if 'folder_id' in payload.model_fields_set else record.folder_id)
            body = record.body if payload.body is None else payload.body
            reviewed = payload.reviewed
            if reviewed is None:
                reviewed = False if payload.title is not None or payload.body is not None else record.reviewed
            record = record.model_copy(update=dict(title=payload.title or record.title, body=body, reviewed=reviewed,
                                                   folder_id=folder_id, revision=record.revision + 1, updated_at=now(),
                                                   **self._keep_structure(record, body)))
            self._update(db, owner, record)
        return record

    def save_resume(self, owner, identifier, *, expected_revision, title, template, content, body, reviewed):
        """New revision of a resume from structured content; `body` is its derived text."""
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            record = self._current(db, owner, identifier)
            if record is None:
                raise GenerationState('DOCUMENT_NOT_FOUND')
            if record.kind != 'resume':
                raise GenerationState('RESUME_KIND_REQUIRED')
            if expected_revision != record.revision:
                raise Conflict()
            record = record.model_copy(update=dict(title=title, body=body, content=content, template=template,
                                                   reviewed=reviewed, revision=record.revision + 1, updated_at=now()))
            self._update(db, owner, record)
        return record

    def delete(self, owner, identifier):
        with self.connection() as db:
            if not db.execute('DELETE FROM documents WHERE id=? AND owner=?', (str(identifier), owner)).rowcount:
                return False
            db.execute('DELETE FROM versions WHERE id=? AND owner=?', (str(identifier), owner))
            resume_store.remove(db, owner, identifier)
            ppt_store.remove(db, owner, identifier)
            db.execute('DELETE FROM document_applications WHERE owner=? AND document_id=?', (owner,str(identifier)))
            db.execute('UPDATE material_commits SET document_id=NULL WHERE document_id=? AND owner=?',(str(identifier),owner))
            db.execute('UPDATE generations SET document_id=NULL WHERE document_id=? AND owner=?', (str(identifier), owner))
        return True

    def replay(self, owner, request_id, fingerprint, accepted=None):
        with self.connection() as db:
            row = db.execute('SELECT * FROM generations WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
            if not row:
                return None
            if row['fingerprint'] not in (accepted if accepted is not None else {fingerprint}):
                raise Conflict()
            if row['state'] == 'completed' and row['document_id']:
                return row['document_id']
            raise GenerationState(row['error'] or ('GENERATION_IN_PROGRESS' if row['state'] == 'pending' else 'GENERATION_NOT_REPLAYABLE'))

    def reserve(self, owner, request_id, fingerprint, accepted=None):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM generations WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
            if row:
                if row['fingerprint'] not in (accepted if accepted is not None else {fingerprint}):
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
        metadata.setdefault('folder_id', payload.folder_id)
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
        return self._attach(db,owner,DocumentRead.model_validate_json(record[0]))

    def commit(self,owner,request_id,fingerprint,payload,*,identifier=None,expected_revision=None,metadata=None,db=None):
        from uuid import uuid5,NAMESPACE_URL
        if db is not None and not db.in_transaction:
            raise ValueError('A caller-owned material transaction is required')
        with (self.connection() if db is None else nullcontext(db)) as db:
            if not db.in_transaction:
                db.execute('BEGIN IMMEDIATE')
            old=self._commit_replay(db,owner,request_id,fingerprint)
            if old:return old
            previous=None
            if identifier:
                previous=self._current(db,owner,identifier)
                if previous is None:raise GenerationState('DOCUMENT_NOT_FOUND')
                if previous.revision!=expected_revision:raise Conflict()
                data=previous.model_dump(mode='json');data.update({**self._keep_structure(previous,payload.body),**(metadata or {}),'body':payload.body,'title':payload.title,'reviewed':False,'updated_at':now(),'revision':previous.revision+1})
                record=DocumentRead.model_validate(data)
                self._update(db,owner,record)
            else:
                metadata = dict(metadata or {})
                metadata.setdefault('folder_id', payload.folder_id)
                record=DocumentRead(id=uuid5(NAMESPACE_URL,'material-commit:'+owner+':'+str(request_id)),kind=payload.kind,title=payload.title,body=payload.body,revision=1,created_at=now(),updated_at=now(),reviewed=False,**(metadata or {}));self._insert(db,owner,record)
            db.execute('INSERT INTO material_commits VALUES(?,?,?,?,?)',(owner,str(request_id),fingerprint,str(record.id),record.revision))
        return record
