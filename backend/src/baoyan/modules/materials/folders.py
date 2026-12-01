"""Owner-scoped folders; category remains the system meaning consumed by other modules."""
import json
import sqlite3
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException

from .file_library import FILE_CATEGORIES, FolderCreate, FolderRead, FolderWrite
from .store import GenerationState, now


def ensure_defaults(db, owner):
    # The marker survives deletes: a removed example must never reappear on read/startup.
    if db.execute('SELECT 1 FROM file_folder_owners WHERE owner=?', (owner,)).fetchone():
        return
    for order, (key, name) in enumerate(FILE_CATEGORIES.items()):
        db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)',
                   (str(uuid4()), owner, name, 'system', key, order, now(), None))
    db.execute('INSERT INTO file_folder_owners VALUES(?)', (owner,))


def destination(db, owner, identifier, category):
    ensure_defaults(db, owner)
    if identifier is not None:
        row = db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
    else:
        row = db.execute('SELECT * FROM file_folders WHERE owner=? AND system_key=?', (owner, category)).fetchone()
        if row is None:
            row = db.execute("SELECT * FROM file_folders WHERE owner=? AND system_key='other'", (owner,)).fetchone()
    if row is None and identifier is None:
        # Every folder may be deleted, 其他 included. A file still needs a home, so the fallback is recreated on demand.
        order = db.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM file_folders WHERE owner=?', (owner,)).fetchone()[0]
        name, suffix = FILE_CATEGORIES['other'], 1
        while db.execute('SELECT 1 FROM file_folders WHERE owner=? AND name=?', (owner, name)).fetchone():
            suffix += 1
            name = f"{FILE_CATEGORIES['other']}{suffix}"
        db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)', (str(uuid4()), owner, name, 'system', 'other', order, now(), None))
        row = db.execute("SELECT * FROM file_folders WHERE owner=? AND system_key='other'", (owner,)).fetchone()
    if row is None:
        raise GenerationState('FOLDER_NOT_FOUND')
    return row


def migrate(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS file_folders(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL COLLATE NOCASE,
        kind TEXT NOT NULL, system_key TEXT, sort_order INTEGER NOT NULL, created_at TEXT NOT NULL,
        request_id TEXT, UNIQUE(owner,name), UNIQUE(owner,system_key));
      CREATE TABLE IF NOT EXISTS file_folder_owners(owner TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS file_folder_requests(
        owner TEXT NOT NULL, request_id TEXT NOT NULL, name TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(owner,request_id));
    ''')
    db.execute('BEGIN IMMEDIATE')
    for row in db.execute('SELECT id,owner,body FROM files').fetchall():
        value = json.loads(row['body'])
        if not value.get('folder_id'):
            folder = destination(db, row['owner'], None, value.get('category', 'other'))
            value['folder_id'] = folder['id']
            db.execute('UPDATE files SET body=? WHERE id=? AND owner=?', (json.dumps(value, ensure_ascii=False), row['id'], row['owner']))


def read(db, row):
    count = db.execute("SELECT COUNT(*) FROM files WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                       (row['owner'], row['id'])).fetchone()[0]
    return FolderRead(**{key: row[key] for key in ('id', 'name', 'kind', 'system_key', 'sort_order', 'created_at')}, file_count=count)


def add_routes(router, store, owner_dependency):
    @router.get('/files/folders', response_model=list[FolderRead])
    def folders(owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            ensure_defaults(db, owner)
            return [read(db, row) for row in db.execute('SELECT * FROM file_folders WHERE owner=? ORDER BY sort_order,id', (owner,)).fetchall()]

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

    @router.patch('/files/folders/{identifier}', response_model=FolderRead)
    def rename_folder(identifier: UUID, payload: FolderWrite, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone():
                raise HTTPException(404, detail={'code': 'FOLDER_NOT_FOUND'})
            try:
                db.execute('UPDATE file_folders SET name=? WHERE owner=? AND id=?', (payload.name, owner, str(identifier)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, detail={'code': 'FOLDER_NAME_EXISTS'}) from None
            return read(db, db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone())

    @router.delete('/files/folders/{identifier}', status_code=204)
    def delete_folder(identifier: UUID, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if row is None:
                raise HTTPException(404, detail={'code': 'FOLDER_NOT_FOUND'})
            # No folder is protected. Files move to 其他; deleting 其他 itself moves them to a new 其他 so nothing is lost.
            has_files = db.execute("SELECT 1 FROM files WHERE owner=? AND json_extract(body,'$.folder_id')=?", (owner, str(identifier))).fetchone()
            db.execute('DELETE FROM file_folders WHERE owner=? AND id=?', (owner, str(identifier)))
            if has_files:
                target = destination(db, owner, None, 'other')
                db.execute("UPDATE files SET body=json_set(body,'$.folder_id',?,'$.category','other') WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                           (target['id'], owner, str(identifier)))
