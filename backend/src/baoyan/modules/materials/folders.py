"""Owner-scoped folders; category remains the system meaning consumed by other modules."""
import json
import sqlite3
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException

from .file_library import FolderCreate, FolderRead, FolderWrite
from .store import GenerationState, now
from .folder_items import FolderItem, items_for


def ensure_defaults(db, owner):
    # Existing example folders (and their deleted state) stay untouched.
    db.execute('INSERT OR IGNORE INTO file_folder_owners VALUES(?)', (owner,))
    if db.execute("SELECT 1 FROM file_folders WHERE owner=? AND system_key='documents'", (owner,)).fetchone():
        return
    order = db.execute('SELECT COALESCE(MAX(sort_order),-1)+1 FROM file_folders WHERE owner=?', (owner,)).fetchone()[0]
    db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)',
               (str(uuid4()), owner, '做好的材料', 'system', 'documents', order, now(), None))


def destination(db, owner, identifier, category=None):
    ensure_defaults(db, owner)
    if identifier is not None:
        row = db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
    else:
        row = db.execute('SELECT * FROM file_folders WHERE owner=? AND system_key=?', (owner, category)).fetchone() if category else None
        if row is None:
            row = db.execute("SELECT * FROM file_folders WHERE owner=? AND system_key='documents'", (owner,)).fetchone()
    if row is None:
        raise GenerationState('FOLDER_NOT_FOUND')
    return row


def migrate(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS file_folders(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL COLLATE NOCASE,
        kind TEXT NOT NULL, system_key TEXT, sort_order INTEGER NOT NULL, created_at TEXT NOT NULL,
        request_id TEXT, UNIQUE(owner,system_key));
      CREATE TABLE IF NOT EXISTS file_folder_owners(owner TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS file_folder_requests(
        owner TEXT NOT NULL, request_id TEXT NOT NULL, name TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(owner,request_id));
    ''')
    db.execute('BEGIN IMMEDIATE')
    # Remove the old table-level name constraint so a legacy custom folder named
    # 做好的材料 can remain byte-for-byte unchanged beside the new system folder.
    schema = db.execute("SELECT sql FROM sqlite_master WHERE name='file_folders'").fetchone()[0]
    if 'UNIQUE(owner,name)' in schema.replace(' ', ''):
        db.execute('ALTER TABLE file_folders RENAME TO old_file_folders')
        db.execute('CREATE TABLE file_folders(id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL COLLATE NOCASE, '
                   'kind TEXT NOT NULL, system_key TEXT, sort_order INTEGER NOT NULL, created_at TEXT NOT NULL, '
                   'request_id TEXT, UNIQUE(owner,system_key))')
        db.execute('INSERT INTO file_folders SELECT * FROM old_file_folders')
        db.execute('DROP TABLE old_file_folders')
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS folder_names ON file_folders(owner,name) WHERE system_key IS NULL OR system_key!='documents'")
    owners = db.execute('SELECT owner FROM file_folder_owners UNION SELECT owner FROM file_folders UNION SELECT owner FROM files UNION SELECT owner FROM documents').fetchall()
    for row in owners:
        ensure_defaults(db, row['owner'])
    for row in db.execute('SELECT id,owner,body FROM files').fetchall():
        value = json.loads(row['body'])
        if not value.get('folder_id'):
            folder = destination(db, row['owner'], None, value.get('category', 'other'))
            value['folder_id'] = folder['id']
            db.execute('UPDATE files SET body=? WHERE id=? AND owner=?', (json.dumps(value, ensure_ascii=False), row['id'], row['owner']))

    for table in ('documents', 'versions'):
        for row in db.execute(f'SELECT id,owner,body FROM {table}').fetchall():
            value = json.loads(row['body'])
            if not value.get('folder_id'):
                folder = destination(db, row['owner'], None)
                # Version rows share an id; update only bodies that still lack a folder.
                db.execute(f"UPDATE {table} SET body=json_set(body,'$.folder_id',?) WHERE id=? AND owner=? AND json_extract(body,'$.folder_id') IS NULL",
                           (folder['id'], row['id'], row['owner']))


def read(db, row):
    count = db.execute("SELECT COUNT(*) FROM files WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                       (row['owner'], row['id'])).fetchone()[0]
    documents = db.execute("SELECT COUNT(*) FROM documents WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                           (row['owner'], row['id'])).fetchone()[0]
    return FolderRead(**{key: row[key] for key in ('id', 'name', 'kind', 'system_key', 'sort_order', 'created_at')}, file_count=count, item_count=count + documents)


def add_routes(router, store, owner_dependency):
    @router.get('/folders/{identifier}/items', response_model=list[FolderItem])
    def items(identifier: UUID, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            if not db.execute('SELECT 1 FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone():
                raise HTTPException(404, detail={'code': 'FOLDER_NOT_FOUND'})
            return items_for(db, owner, str(identifier))

    @router.get('/folders', response_model=list[FolderRead])
    @router.get('/files/folders', response_model=list[FolderRead])
    def folders(owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            ensure_defaults(db, owner)
            return [read(db, row) for row in db.execute('SELECT * FROM file_folders WHERE owner=? ORDER BY sort_order,id', (owner,)).fetchall()]

    @router.post('/folders', response_model=FolderRead, status_code=201)
    @router.post('/files/folders', response_model=FolderRead, status_code=201)
    def create_folder(payload: FolderCreate, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            ensure_defaults(db, owner)
            old = db.execute('SELECT name,body FROM file_folder_requests WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            if old:
                if old['name'] != payload.name:
                    raise HTTPException(409, detail={'code': 'FOLDER_REQUEST_CONFLICT'})
                return FolderRead.model_validate_json(old['body'])
            if db.execute('SELECT 1 FROM file_folders WHERE owner=? AND name=?', (owner, payload.name)).fetchone():
                raise HTTPException(409, detail={'code': 'FOLDER_NAME_EXISTS'})
            order = db.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM file_folders WHERE owner=?', (owner,)).fetchone()[0]
            try:
                identifier = str(uuid4())
                db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)',
                           (identifier, owner, payload.name, 'custom', None, order, now(), str(payload.request_id)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, detail={'code': 'FOLDER_NAME_EXISTS'}) from None
            result = read(db, db.execute('SELECT * FROM file_folders WHERE id=? AND owner=?', (identifier, owner)).fetchone())
            db.execute('INSERT INTO file_folder_requests VALUES(?,?,?,?)', (owner, str(payload.request_id), payload.name, result.model_dump_json()))
            return result

    @router.patch('/folders/{identifier}', response_model=FolderRead)
    @router.patch('/files/folders/{identifier}', response_model=FolderRead)
    def rename_folder(identifier: UUID, payload: FolderWrite, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if row is None:
                raise HTTPException(404, detail={'code': 'FOLDER_NOT_FOUND'})
            if row['system_key'] == 'documents':
                raise HTTPException(422, detail={'code': 'FOLDER_PROTECTED'})
            if db.execute('SELECT 1 FROM file_folders WHERE owner=? AND name=? AND id!=?', (owner, payload.name, str(identifier))).fetchone():
                raise HTTPException(409, detail={'code': 'FOLDER_NAME_EXISTS'})
            try:
                db.execute('UPDATE file_folders SET name=? WHERE owner=? AND id=?', (payload.name, owner, str(identifier)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, detail={'code': 'FOLDER_NAME_EXISTS'}) from None
            return read(db, db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone())

    @router.delete('/folders/{identifier}', status_code=204)
    @router.delete('/files/folders/{identifier}', status_code=204)
    def delete_folder(identifier: UUID, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if row is None:
                raise HTTPException(404, detail={'code': 'FOLDER_NOT_FOUND'})
            if row['system_key'] == 'documents':
                raise HTTPException(422, detail={'code': 'FOLDER_PROTECTED'})
            target = destination(db, owner, None)
            moved_at = now()
            db.execute("UPDATE files SET body=json_set(body,'$.folder_id',?,'$.updated_at',?) WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                       (target['id'], moved_at, owner, str(identifier)))
            db.execute("UPDATE documents SET body=json_set(body,'$.folder_id',?,'$.updated_at',?) WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                       (target['id'], moved_at, owner, str(identifier)))
            db.execute('DELETE FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier)))
