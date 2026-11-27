"""Additive, owner-scoped collections. Never writes to acquisition databases."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from .schemas import Entry, Item, Page, Snapshot, Summary


def now():
    return datetime.now(timezone.utc).isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class Conflict(ValueError):
    pass


# On restore, an omitted destination retains placement; None explicitly unfiles it.
UNSPECIFIED_FOLDER = object()


XHS_TITLE_ONLY = "小红书平台标题，正文未读取"


def freeze(data):
    snapshot = Snapshot(**data, sha256='')
    canonical = snapshot.model_dump(exclude={'sha256'})
    snapshot.sha256 = hashlib.sha256(dump(canonical).encode()).hexdigest()
    return snapshot


def searchable_text(snapshot, note='', tags=()):
    return '\n'.join((snapshot.title, snapshot.text, snapshot.preview, note, *tags)).casefold()


def repair_native_search_text(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 1:
        return
    db.execute('BEGIN IMMEDIATE')
    if db.execute('PRAGMA user_version').fetchone()[0] >= 1:
        return
    # Old link-to-native upgrades replaced the snapshot but left the old title
    # and excerpt in the index. Only snapshots with an exported native body can match.
    candidates = db.execute("""
        SELECT id, snapshot, note, tags, search_text FROM information_items
        WHERE kind='xhs' AND json_extract(snapshot, '$.origin_path') GLOB '/research/*'
          AND json_extract(snapshot, '$.text') != ''
    """)
    for row in candidates:
        snapshot = Snapshot.model_validate_json(row['snapshot'])
        current = searchable_text(snapshot, row['note'], json.loads(row['tags']))
        if row['search_text'].rstrip('\n') != current.rstrip('\n'):
            db.execute('UPDATE information_items SET search_text=? WHERE id=?', (current, row['id']))
    db.execute('PRAGMA user_version=1')


def public(row, full=True):
    if not row:
        return None
    snapshot = Snapshot.model_validate_json(row['snapshot'])
    fields = dict(id=row['id'], revision=row['revision'], active=bool(row['active']),
                  tags=json.loads(row['tags']), note=row['note'], created_at=row['created_at'],
                  updated_at=row['updated_at'], kind=snapshot.kind, source_key=snapshot.key,
                  title=snapshot.title, url=snapshot.url, origin_path=snapshot.origin_path,
                  fetched_at=snapshot.fetched_at, snapshot_sha256=snapshot.sha256,
                  excerpt=(snapshot.text or snapshot.preview)[:400])
    return Item(**fields, snapshot=snapshot) if full else Entry(**fields)


class LibraryStore:
    def __init__(self, path):
        self.path = Path(path)

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Invalid information library path')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS information_items(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
                kind TEXT NOT NULL, snapshot TEXT NOT NULL, revision INTEGER NOT NULL,
                active INTEGER NOT NULL, tags TEXT NOT NULL, note TEXT NOT NULL,
                search_text TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(owner,source_key));
                CREATE INDEX IF NOT EXISTS information_owner ON information_items(owner,active,updated_at);
                CREATE TABLE IF NOT EXISTS library_folders(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, UNIQUE(owner,name));
                CREATE TABLE IF NOT EXISTS library_placements(
                    item_id TEXT PRIMARY KEY, folder_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS library_folder_notes(
                    owner TEXT NOT NULL, folder_id TEXT NOT NULL, summary_id TEXT NOT NULL,
                    UNIQUE(owner,folder_id,summary_id));
                CREATE TABLE IF NOT EXISTS information_summaries(
                    id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,
                    UNIQUE(owner,request_id));
            ''')
            repair_native_search_text(db)
            for row in db.execute("SELECT id,body FROM information_summaries WHERE status='running'").fetchall():
                body = json.loads(row['body'])
                body.update(status='interrupted', error='LIBRARY_SUMMARY_INTERRUPTED')
                db.execute('UPDATE information_summaries SET status=?,body=? WHERE id=?',
                           ('interrupted', dump(body), row['id']))

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, owner, identifier):
        with self.db() as db:
            return public(db.execute('SELECT * FROM information_items WHERE owner=? AND id=?',
                                     (owner, str(identifier))).fetchone())

    def by_key(self, owner, key):
        with self.db() as db:
            return public(db.execute('SELECT * FROM information_items WHERE owner=? AND source_key=?',
                                     (owner, key)).fetchone())

    def capture(self, owner, snapshot, *, folder=UNSPECIFIED_FOLDER, fill_missing=False, expected_revision=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM information_items WHERE owner=? AND source_key=?',
                             (owner, snapshot.key)).fetchone()
            if folder is not UNSPECIFIED_FOLDER and folder is not None and not db.execute(
                'SELECT 1 FROM library_folders WHERE owner=? AND id=?', (owner, str(folder)),
            ).fetchone():
                raise Conflict('LIBRARY_FOLDER_NOT_FOUND')
            if row:
                previous = Snapshot.model_validate_json(row['snapshot'])
                fill_title = (fill_missing and not previous.text and previous.kind == 'xhs'
                              and XHS_TITLE_ONLY in snapshot.warnings and XHS_TITLE_ONLY not in previous.warnings)
                if expected_revision is not None and row['revision'] != expected_revision:
                    # An in-flight first read can fill an untouched empty bookmark
                    # left by a simultaneous save. Later edits and archives win.
                    if not row['active']:
                        raise Conflict('LIBRARY_REVISION_CONFLICT')
                    if previous.text:
                        return public(row)
                    if expected_revision != 0 or row['revision'] != 1:
                        raise Conflict('LIBRARY_REVISION_CONFLICT')
                    if not snapshot.text and not fill_title:
                        return public(row)
                    if not fill_missing:
                        raise Conflict('LIBRARY_REVISION_CONFLICT')
                # Preserve the first frozen source unless a native result can complete
                # an existing link that lacks the source body.
                if not previous.text and snapshot.text and (fill_missing or (previous.kind == 'xhs' and snapshot.origin_path)):
                    db.execute('UPDATE information_items SET snapshot=?, search_text=?,'
                               'revision=revision+1, updated_at=? WHERE id=?',
                               (snapshot.model_dump_json(),
                                searchable_text(snapshot, row['note'], json.loads(row['tags'])), now(), row['id']))
                elif fill_title:
                    metadata = freeze({
                        **previous.model_dump(exclude={'sha256'}),
                        'title': snapshot.title,
                        'warnings': [*previous.warnings, XHS_TITLE_ONLY],
                    })
                    # Automatic title metadata does not change the user-edit revision.
                    db.execute('UPDATE information_items SET snapshot=?, search_text=?, updated_at=? WHERE id=?',
                               (metadata.model_dump_json(),
                                searchable_text(metadata, row['note'], json.loads(row['tags'])), now(), row['id']))
                if not row['active']:
                    db.execute('UPDATE information_items SET active=1,revision=revision+1,updated_at=? WHERE id=?',
                               (now(), row['id']))
                identifier = row['id']
            else:
                if db.execute('SELECT count(*) FROM information_items WHERE owner=?', (owner,)).fetchone()[0] >= 2000:
                    raise Conflict('LIBRARY_LIMIT_REACHED')
                identifier, instant = str(uuid4()), now()
                db.execute('INSERT INTO information_items VALUES(?,?,?,?,?,1,1,?,?,?,?,?)',
                           (identifier, owner, snapshot.key, snapshot.kind, snapshot.model_dump_json(), '[]', '',
                            searchable_text(snapshot), instant, instant))
            if folder is not UNSPECIFIED_FOLDER and (not row or not row['active']):
                if folder is None:
                    db.execute('DELETE FROM library_placements WHERE item_id=?', (identifier,))
                else:
                    db.execute('INSERT OR REPLACE INTO library_placements VALUES(?,?)', (identifier, str(folder)))
            return public(db.execute('SELECT * FROM information_items WHERE id=?', (identifier,)).fetchone())

    def edit(self, owner, identifier, payload):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM information_items WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if not row:
                return None
            if row['revision'] != payload.expected_revision:
                raise Conflict('LIBRARY_REVISION_CONFLICT')
            snapshot = Snapshot.model_validate_json(row['snapshot'])
            searchable = searchable_text(snapshot, payload.note, payload.tags)
            db.execute('UPDATE information_items SET revision=revision+1,active=?,tags=?,note=?,search_text=?,updated_at=? WHERE owner=? AND id=?',
                       (int(payload.active), dump(payload.tags), payload.note, searchable, now(), owner, str(identifier)))
            return public(db.execute('SELECT * FROM information_items WHERE owner=? AND id=?', (owner, str(identifier))).fetchone())

    def list(self, owner, *, query='', kind=None, tag='', active=True, folder='', offset=0, limit=20):
        where, values = ['owner=?', 'active=?'], [owner, int(active)]
        if folder == 'unfiled':
            where.append('id NOT IN (SELECT item_id FROM library_placements)')
        elif folder:
            where.append('id IN (SELECT item_id FROM library_placements WHERE folder_id=?)')
            values.append(folder)
        if kind:
            where.append('kind=?'); values.append(kind)
        if tag:
            where.append('EXISTS(SELECT 1 FROM json_each(information_items.tags) WHERE value=?)'); values.append(tag)
        for word in query.casefold().split()[:12]:
            where.append('instr(search_text,?)>0'); values.append(word)
        clause = ' AND '.join(where)
        with self.db() as db:
            total = db.execute('SELECT count(*) FROM information_items WHERE '+clause, values).fetchone()[0]
            rows = db.execute('SELECT * FROM information_items WHERE '+clause+' ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?',
                              [*values, limit, offset]).fetchall()
            tags = [r[0] for r in db.execute('SELECT DISTINCT j.value FROM information_items i,json_each(i.tags) j WHERE i.owner=? AND i.active=1 ORDER BY j.value', (owner,))]
        return Page(items=[public(r, False) for r in rows], total=total, offset=offset, limit=limit, tags=tags)

    def begin_summary(self, owner, payload, *, check_message=None):
        fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM information_summaries WHERE owner=? AND request_id=?',
                             (owner, str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint'] != fingerprint:
                    raise Conflict('LIBRARY_REQUEST_CONFLICT')
                return Summary.model_validate_json(old['body']), False
            active = db.execute("SELECT owner FROM information_summaries WHERE status='running'").fetchall()
            if len(active) >= 20 or sum(row['owner'] == owner for row in active) >= 2:
                raise Conflict('LIBRARY_SUMMARY_LIMIT')
            if db.execute('SELECT count(*) FROM information_summaries WHERE owner=?', (owner,)).fetchone()[0] >= 200:
                raise Conflict('LIBRARY_SUMMARY_LIMIT')
            snapshots, identifiers = [], []
            for selected in payload.items:
                row = db.execute('SELECT * FROM information_items WHERE owner=? AND id=? AND active=1',
                                 (owner, str(selected.id))).fetchone()
                if not row:
                    raise Conflict('LIBRARY_SELECTION_CHANGED')
                snapshot = Snapshot.model_validate_json(row['snapshot'])
                if snapshot.sha256 != selected.snapshot_sha256:
                    raise Conflict('LIBRARY_SELECTION_CHANGED')
                if snapshot.kind == 'message':
                    if check_message:
                        check_message(int(snapshot.key.split(':')[1]))
                    raise Conflict('LIBRARY_PRIVATE_REFERENCE')
                if not snapshot.text.strip():
                    raise Conflict('LIBRARY_BODY_MISSING')
                snapshots.append(snapshot); identifiers.append(str(selected.id))
            if sum(len(source.text) for source in snapshots) > 40000:
                raise Conflict('LIBRARY_SUMMARY_INPUT_LIMIT')
            result = Summary(id=uuid4(), title=payload.title, question=payload.question, status='running',
                             created_at=now(), sources=snapshots, source_ids=identifiers)
            db.execute('INSERT INTO information_summaries VALUES(?,?,?,?,?,?)',
                       (str(result.id), owner, str(payload.request_id), fingerprint, result.status, result.model_dump_json()))
            return result, True

    def save_summary(self, owner, summary):
        with self.db() as db:
            db.execute('UPDATE information_summaries SET status=?,body=? WHERE owner=? AND id=?',
                       (summary.status, summary.model_dump_json(), owner, str(summary.id)))

    def summary(self, owner, identifier):
        with self.db() as db:
            row = db.execute('SELECT body FROM information_summaries WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        return Summary.model_validate_json(row[0]) if row else None

    def summaries(self, owner):
        with self.db() as db:
            rows = db.execute('SELECT body FROM information_summaries WHERE owner=? ORDER BY rowid DESC LIMIT 30', (owner,)).fetchall()
        return [Summary.model_validate_json(row[0]) for row in rows]
