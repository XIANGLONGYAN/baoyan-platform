"""Verify that the real authenticated route wakes only a missed personal scan."""
from contextlib import asynccontextmanager, closing
import sqlite3
import time

from test_web import HEADERS, web
from baoyan.modules.message_sources import scheduled
from baoyan.modules.xiaohongshu import api
from baoyan.web_sources import WebError


def test_status_confirms_owner_before_waking_watch(web, monkeypatch):
    client, _, _, _, _, user = web
    owner = user['id']
    db = client.app.state.message_path
    endpoint = '/web-api/xhs/connection/status'
    rule = scheduled.Rule(enabled=True, keywords=['招生'], scopes=[scheduled.Scope(school='示例大学')])
    now = int(time.time())
    status = 'not_logged_in'
    calls = []

    class Probe:
        corroborate_logout = False

        async def check_login(self):
            return dict(status=status)

    @asynccontextmanager
    async def fake_client(identity, *, probe):
        assert identity == owner and probe
        yield Probe()

    async def collect(identity, channel, scope, keyword):
        calls.append(identity)
        if len(calls) == 1:
            return []
        if status != 'logged_in':
            raise WebError('DIANDIAN_LOGIN_REQUIRED')
        return [('a' * 24, '招生通知', 'https://www.xiaohongshu.com/explore/' + 'a' * 24, '摘要')]

    def tick(at):
        scheduled.dispatch(db, None, collect, clock=lambda: at, owner_active=lambda _: True, lane='xiaohongshu')

    monkeypatch.setattr(api, 'owner_client', fake_client)
    monkeypatch.setattr(api, 'personal_sessions', lambda: True)
    scheduled.save(db, owner, 'diandian', rule, now - 86460)
    tick(now - 86460)
    tick(now - 60)
    for status in ['unknown', 'not_logged_in']:
        assert client.post(endpoint, headers=HEADERS).json() == {'status':status}
        tick(now)
        assert calls == [owner, owner]

    status = 'logged_in'
    with closing(sqlite3.connect(db)) as lock:
        lock.execute('BEGIN IMMEDIATE')
        assert client.post(endpoint, headers=HEADERS).json() == {'status':'logged_in'}
        lock.rollback()
    tick(now)
    assert len(calls) == 2
    for _ in range(2):
        assert client.post(endpoint, headers=HEADERS).json() == {'status':'logged_in'}
    assert len(calls) == 2
    tick(now + 60)
    tick(now + 120)
    assert calls == [owner] * 3
    with scheduled.connect(db) as conn:
        assert conn.execute('select count(*) from keyword_deliveries where owner=?',(owner,)).fetchone()[0] == 1
        assert conn.execute('select due from keyword_watches where owner=?',(owner,)).fetchone()[0] == now + 86340
