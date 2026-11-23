import sqlite3
import os
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .schemas import Card, Today
from .service import draw

SHANGHAI = timezone(timedelta(hours=8))


class CheckinStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def today(self, owner: str, *, checkin=False, now=None) -> Today:
        now = (now or datetime.now(timezone.utc)).astimezone(SHANGHAI)
        today = now.date()
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('打卡数据路径不能是符号链接。')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        self.path.chmod(0o600)
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS daily_checkins '
                       '(owner TEXT NOT NULL, day TEXT NOT NULL, card TEXT NOT NULL, PRIMARY KEY(owner, day))')
            # Serialize read / draw / insert so concurrent devices read the winning snapshot.
            db.execute('BEGIN IMMEDIATE' if checkin else 'BEGIN')
            if checkin:
                row = db.execute('SELECT card FROM daily_checkins WHERE owner=? AND day=?',
                                 (owner, today.isoformat())).fetchone()
                if not row:
                    db.execute('INSERT INTO daily_checkins VALUES (?, ?, ?)',
                               (owner, today.isoformat(), draw(now).model_dump_json()))
            rows = db.execute('SELECT day, card FROM daily_checkins WHERE owner=? AND day<=? ORDER BY day DESC',
                              (owner, today.isoformat())).fetchall()
            card = Card.model_validate_json(rows[0][1]) if rows and rows[0][0] == today.isoformat() else None
            expected = today if card else today - timedelta(days=1)
            streak = 0
            for day, _ in rows:
                if day != expected.isoformat():
                    break
                streak += 1
                expected -= timedelta(days=1)
            reset = datetime.combine(today + timedelta(days=1), datetime.min.time(), SHANGHAI)
            return Today(date=today, next_reset_at=reset, card=card, total_days=len(rows), streak_days=streak)
