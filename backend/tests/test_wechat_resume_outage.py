"""Recover an interrupted personal subscription using an offline, two-owner timeline."""
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest

from baoyan.modules.information_search import follow_runner as runner
from baoyan.modules.information_search.follows import BUSY_RETRY_SECONDS, LEASE_SECONDS, Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('retry_failure', [False, True])
def test_crashed_publisher_check_keeps_one_transport_retry(tmp_path, monkeypatch, retry_failure):
    path = tmp_path / 'isolated.db'
    start = int(datetime(2026, 12, 14, 11, 30, tzinfo=timezone(timedelta(hours=8))).timestamp())
    noon = start + 1800
    now = start
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["synthetic01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    store = Store(path)
    store.add('alice', 'wechat', 'biz:synthetic01', '示例', dict(name='示例', publisher_id='synthetic01'),
              enabled=True, recurring_on_create=True)
    calls = []
    url = 'https://mp.weixin.qq.com/s/demo'

    async def search(_self, query):
        calls.append(now)
        if len(calls) == 1 or (retry_failure and len(calls) == 2):
            raise WebError('WEB_UNAVAILABLE')
        return [dict(title='推免', url=url)]

    def read(address, **kwargs):
        assert address == url
        return dict(title='推免', text='内容', publisher='示例', publisher_id='synthetic01',
                    publisher_alias='', article_key=('synthetic01', '1', '1'), published_at=noon - 10)

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)

    def tick():
        return runner.run_due(Store(path), task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                              clock=lambda: now, wechat_only=True)

    now = noon
    original = store.claim(now=now, wechat_only=True)
    assert original
    now += LEASE_SECONDS - 1
    assert not tick()
    now += 1
    assert tick()
    assert store.list('alice')[0]['due'] == now + BUSY_RETRY_SECONDS
    now += BUSY_RETRY_SECONDS
    assert store.claim(now=now, wechat_only=True)
    now += LEASE_SECONDS
    assert tick()
    store.finish(original, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    view, = store.list('alice')
    assert view['due'] == noon + 86400 and not view['verification']
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0] == int(not retry_failure)
    now += BUSY_RETRY_SECONDS
    assert not tick() and len(calls) == 2
    now = noon + 86400
    assert tick()
    with store.database() as db:
        assert [tuple(row) for row in db.execute('SELECT owner,url FROM wechat_inbox')] == [('alice', url)]


@pytest.mark.parametrize('incident', ['before_read', 'after_read', 'disabled', 'normal'])
def test_owner_check_outage_preserves_verified_batch_and_daily_cadence(tmp_path, monkeypatch, incident):
    tz = timezone(timedelta(hours=8))
    start = int(datetime(2026, 12, 13, 11, 30, tzinfo=tz).timestamp())
    noon = start + 1800
    now = start
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    path = tmp_path / 'isolated.db'
    store = Store(path)
    publisher = 'synthetic01'
    name = '保研人'
    criteria = dict(name=name, publisher_id=publisher, unlisted_publisher=True)
    urls = [f'https://mp.weixin.qq.com/s/test_{n}' for n in (1, 2, 3)]
    calls, queries = [], []
    blocked = True
    batch = urls[:2]

    async def search(_self, query):
        assert name in query
        queries.append(query)
        return [{'title': '推免通知', 'url': url} for url in batch]

    def read(url, **kwargs):
        calls.append(url)
        if blocked:
            raise WebError('VERIFICATION_REQUIRED')
        return dict(title='测试文章' + url[-1], text='合成推文正文', publisher=name,
                    publisher_id=publisher, publisher_alias='', article_key=(publisher, url[-1], '1'),
                    published_at=start + (3600 if url == urls[2] else 60))

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)

    def add(owner):
        return store.add(owner, 'wechat', 'biz:' + publisher, name, criteria, enabled=True, recurring_on_create=True)

    def tick(verification=None, active=lambda owner: True):
        return runner.run_due(Store(path), task_store=None, xhs_enabled=False, owner_active=active,
                              clock=lambda: now, verification=verification, wechat_only=True)

    def inbox(owner):
        with Store(path).database() as db:
            return [row['url'] for row in db.execute('SELECT url FROM wechat_inbox WHERE owner=? ORDER BY url', (owner,))]

    identifier = add('alice')
    add('bob')
    now = noon
    assert tick() and tick()
    assert not tick()
    assert not inbox('alice') and not inbox('bob')
    blocked = False
    token = store.list('alice')[0]['verification']['token']
    bob_view = store.list('bob')[0]
    assert store.resume_verification('bob', identifier, token) == 'missing'
    assert store.resume_verification('bob', bob_view['id'], bob_view['verification']['token']) == 'ok'
    assert tick() and inbox('bob') == urls[:2]
    assert not inbox('alice')
    batch = urls[2:]  # the original two links are no longer in the public index
    assert store.resume_verification('alice', identifier, token) == 'ok'
    checks = []

    def active(owner):
        assert owner == 'alice'
        checks.append(owner)
        if incident == 'disabled':
            return False
        if (incident, len(checks)) in (('before_read', 1), ('after_read', 2)):
            raise sqlite3.OperationalError('account store busy')
        return True

    calls.clear()
    queries.clear()
    assert tick(('alice', identifier, token), active)
    view, = Store(path).list('alice')
    if incident == 'disabled':
        assert view['error'] == 'FOLLOW_OWNER_INACTIVE' and not view['enabled']
        assert not calls and not inbox('alice')
        return
    if incident != 'normal':
        assert not inbox('alice') and inbox('bob') == urls[:2]
        assert view['verification'] and view['verification']['rechecking']
        assert view['error'] == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
        assert view['due'] == now + BUSY_RETRY_SECONDS
        now += BUSY_RETRY_SECONDS - 1
        assert not tick()
        now += 1
        calls.clear()
        assert tick()
    assert not queries and calls == urls[:2]
    assert inbox('alice') == inbox('bob') == urls[:2]
    assert not tick(('alice', identifier, token))
    assert Store(path).list('alice')[0]['due'] == noon + 86400
    now = noon + 86400
    assert tick() and tick() and not tick()
    assert inbox('alice') == inbox('bob') == urls
    now += 86400
    assert tick() and tick() and not tick()
    assert inbox('alice') == inbox('bob') == urls
