"""Per-account confirmation of the user's own Zhihu login state."""

from contextlib import contextmanager, closing
import os
from pathlib import Path
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

Status = Literal['logged_in', 'not_logged_in', 'unknown']


class ZhihuPersonalStatus(BaseModel):
    status: Status
    confirmed: bool = False
    updated_at: float | None = None


class ZhihuPersonalStatusUpdate(BaseModel):
    status: Literal['logged_in', 'not_logged_in']


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def database(self):
        if self.path.is_symlink():
            raise ValueError('Invalid Zhihu login status database path')
        descriptor = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS zhihu_personal_status(
                owner TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK(status IN ('logged_in', 'not_logged_in')),
                updated_at REAL NOT NULL)""")
            yield db

    def get(self, owner: str) -> ZhihuPersonalStatus:
        with self.database() as db:
            row = db.execute('SELECT status, updated_at FROM zhihu_personal_status WHERE owner=?',
                             (owner,)).fetchone()
        if row is None:
            return ZhihuPersonalStatus(status='unknown')
        return ZhihuPersonalStatus(status=row['status'], confirmed=True, updated_at=row['updated_at'])

    def set(self, owner: str, status: str) -> ZhihuPersonalStatus:
        updated_at = time.time()
        with self.database() as db:
            db.execute("""INSERT INTO zhihu_personal_status(owner, status, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(owner) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at""",
                       (owner, status, updated_at))
        return ZhihuPersonalStatus(status=status, confirmed=True, updated_at=updated_at)


def create_router(path: Path, owner_dependency):
    store = Store(path)
    router = APIRouter(prefix='/web-api/information-search', tags=['information-search'])

    @router.get('/zhihu-personal-status', response_model=ZhihuPersonalStatus)
    def get_status(owner: str = Depends(owner_dependency)):
        return store.get(owner)

    @router.put('/zhihu-personal-status', response_model=ZhihuPersonalStatus)
    def set_status(payload: ZhihuPersonalStatusUpdate, owner: str = Depends(owner_dependency)):
        return store.set(owner, payload.status)

    return router
