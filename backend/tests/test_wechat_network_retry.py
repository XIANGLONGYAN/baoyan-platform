"""A temporary transport outage may be retried once without moving the user's clock."""
from datetime import datetime, timedelta, timezone
import time

import pytest

from baoyan.modules.information_search import follow_runner as runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('error,interval,delayed', [
    ('timeout', 1440, False), ('WEB_UNAVAILABLE', 10080, False), ('twice', 10080, False),
    ('OFFICIAL_ACCESS_RESTRICTED', 1440, False), ('UPSTREAM_RATE_LIMITED', 1440, False),
    ('WEB_PAGE_UNAVAILABLE', 1440, False), ('timeout', 1, False), ('timeout', 1440, True),
])
def test_retry_network_outage_once_and_keep_calendar(tmp_path, monkeypatch, error, interval, delayed):
    noon = int(datetime(2026, 12, 13, 12, tzinfo=timezone(timedelta(hours=8))).timestamp())
    now = noon - 90
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    publisher = 'synthetic01'
    path = tmp_path / 'db'
    store = Store(path)
    identifier = store.add('alice', 'wechat', 'biz:' + publisher, '保研人',
                           dict(name='保研人', publisher_id=publisher, unlisted_publisher=True),
                           enabled=True, recurring_on_create=True)
    assert store.set_schedule('alice', identifier, dict(interval_minutes=interval, time_of_day='12:00'))
    url = 'https://mp.weixin.qq.com/s/news'
    calls = []

    async def search(_self, query):
        calls.append(query)
        if len(calls) == 1 or error == 'twice':
            if error in ('timeout', 'twice'):
                raise TimeoutError
            raise WebError(error)
        return [dict(title='文章', url=url)]

    def read(link, **kwargs):
        assert link == url
        return dict(title='模拟新文', text='测试文章', publisher='保研人', publisher_id=publisher,
                    publisher_alias='', article_key=(publisher, '100', '1'), published_at=noon - 1)

    def tick():
        return runner.run_due(Store(path), task_store=None, xhs_enabled=False, owner_active=lambda _: True,
                              clock=lambda: now, wechat_only=True)

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    now = noon if not delayed else noon + 86340
    assert tick()
    view, = store.list('alice')
    if error in ('OFFICIAL_ACCESS_RESTRICTED', 'UPSTREAM_RATE_LIMITED'):
        assert not view['enabled'] and view['due'] is None and view['error'] == error
        return
    regular = noon + interval * 60
    if error == 'WEB_PAGE_UNAVAILABLE' or interval == 1 or delayed:
        assert view['due'] == regular
        return
    assert view['due'] == noon + 300
    now += 299
    assert not tick()
    now += 1
    assert tick()
    view, = store.list('alice')
    assert view['due'] == regular
    now += 300
    assert not tick() and len(calls) == 2
    assert view['error'] == ('FOLLOW_TEMPORARILY_UNAVAILABLE' if error == 'twice' else None)
    with Store(path).database() as db:
        rows = [r['url'] for r in db.execute('SELECT url FROM wechat_inbox')]
        assert rows == ([] if error == 'twice' else [url])
