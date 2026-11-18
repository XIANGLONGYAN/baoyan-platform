"""Platform announcements, separate from extracted university evidence."""
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from .store import now


class BulletinWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]


class Bulletin(BaseModel):
    id: UUID
    title: str
    content: str
    published_at: str
    read_at: str | None


class BulletinPage(BaseModel):
    items: list[Bulletin]
    total: int
    unread: int
    can_publish: bool


def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS platform_bulletins(
        id TEXT PRIMARY KEY,author TEXT NOT NULL,request_id TEXT NOT NULL,title TEXT NOT NULL,
        content TEXT NOT NULL,published_at TEXT NOT NULL,withdrawn INTEGER NOT NULL DEFAULT 0,
        UNIQUE(author,request_id));
        CREATE TABLE IF NOT EXISTS platform_bulletin_reads(
        bulletin_id TEXT NOT NULL,owner TEXT NOT NULL,read_at TEXT NOT NULL,PRIMARY KEY(bulletin_id,owner));''')


def create_router(store, user_dependency):
    router = APIRouter(prefix='/platform', tags=['platform-notices'])

    def administrator(user=Depends(user_dependency)):
        if not user.is_superuser: raise HTTPException(403, detail={'code': 'ADMIN_REQUIRED'})
        return user

    @router.get('', response_model=BulletinPage)
    def listing(user=Depends(user_dependency), offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), unread_only: bool = False):
        with store.db() as db:
            args = (str(user.id),)
            join = ' FROM platform_bulletins b LEFT JOIN platform_bulletin_reads r ON r.bulletin_id=b.id AND r.owner=? WHERE b.withdrawn=0'
            total = db.execute('SELECT count(*)' + join, args).fetchone()[0]
            unread = db.execute('SELECT count(*)' + join + ' AND r.read_at IS NULL', args).fetchone()[0]
            rows = db.execute('SELECT b.*,r.read_at' + join + (' AND r.read_at IS NULL' if unread_only else '') + ' ORDER BY b.rowid DESC LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
        return BulletinPage(items=[Bulletin(**dict(r)) for r in rows], total=total, unread=unread, can_publish=user.is_superuser)

    @router.post('', response_model=Bulletin, status_code=201)
    def publish(payload: BulletinWrite, user=Depends(administrator)):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM platform_bulletins WHERE author=? AND request_id=?', (str(user.id), str(payload.request_id))).fetchone()
            if row:
                if row['title'] != payload.title or row['content'] != payload.content:
                    raise HTTPException(409, detail={'code': 'BULLETIN_REQUEST_CONFLICT'})
            else:
                identifier = str(uuid4())
                db.execute('INSERT INTO platform_bulletins(id,author,request_id,title,content,published_at) VALUES(?,?,?,?,?,?)',
                           (identifier, str(user.id), str(payload.request_id), payload.title, payload.content, now()))
                row = db.execute('SELECT * FROM platform_bulletins WHERE id=?', (identifier,)).fetchone()
        return Bulletin(**dict(row), read_at=None)

    @router.post('/{identifier}/read', status_code=204)
    def read(identifier: UUID, user=Depends(user_dependency)):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM platform_bulletins WHERE id=? AND withdrawn=0', (str(identifier),)).fetchone():
                raise HTTPException(404, detail={'code': 'BULLETIN_NOT_FOUND'})
            db.execute('INSERT OR IGNORE INTO platform_bulletin_reads VALUES(?,?,?)', (str(identifier), str(user.id), now()))

    @router.delete('/{identifier}', status_code=204)
    def withdraw(identifier: UUID, user=Depends(administrator)):
        with store.db() as db:
            if not db.execute('UPDATE platform_bulletins SET withdrawn=1 WHERE id=? AND withdrawn=0', (str(identifier),)).rowcount:
                raise HTTPException(404, detail={'code': 'BULLETIN_NOT_FOUND'})

    return router
