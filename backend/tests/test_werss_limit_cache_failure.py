"""A known upstream limit must survive subsequent cache-read failures."""
import json

import httpx
import pytest

from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.information_search.follows import Store, WERSS_RATE_LIMIT_RETRY_SECONDS
from baoyan.modules.message_sources.werss import WeRSS
from baoyan.web_sources import WebError
from test_werss import BIZ, MP, URL, upstream, NOON, DAY, daily_follow


def test_refresh_limit_and_cache_failure_still_cools_other_owner(tmp_path, upstream, monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store = Store(tmp_path / 'limit-cache.sqlite3')
    first = store.add_provider('alice', BIZ, 'publisher', MP)
    previous = daily_follow(store, NOON)
    store.finish(previous, [(json.dumps('/s/old'), 'old', 'https://mp.weixin.qq.com/s/old', 'old')], None, now=100)
    store.add_provider('bob', BIZ, 'publisher', MP)
    with store.database() as db:
        db.execute('UPDATE follows SET due=1001 WHERE owner=?', ('bob',))
    refreshes = []

    def handle(request):
        if '/mps/update/' in request.url.path:
            refreshes.append(request.url.path)
            return httpx.Response(200, json={'code': 50002, 'message': 'freq control ret=200013'})
        return httpx.Response(503)

    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client',
                        lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    for now in (NOON+DAY, NOON+DAY+1):
        run_due(Store(store.path), task_store=None, xhs_enabled=False, clock=lambda: now, owner_active=lambda _: True)
    assert len(refreshes) == 1
    assert store.list('alice')[0]['error'] == 'WERSS_RATE_LIMITED'
    assert len(store.list('alice')[0]['evidence']) == 1
    assert store.list('bob')[0]['last_checked'] == NOON+DAY
    assert store.list('bob')[0]['error'] == 'WERSS_RATE_LIMITED'
    with store.database() as db:
        assert db.execute("SELECT until_time FROM follow_source_cooldowns WHERE source='werss'").fetchone()[0] == NOON+DAY + WERSS_RATE_LIMIT_RETRY_SECONDS


def test_limit_preserves_valid_earlier_cache_page(upstream, monkeypatch):
    rows = [{'mp_id': MP, 'title': 'cached', 'url': f'https://mp.weixin.qq.com/s/cache{n}'} for n in range(100)]

    def handle(request):
        if '/mps/update/' in request.url.path:
            return httpx.Response(200, json={'code': 50002, 'message': 'freq control ret=200013'})
        if request.url.params['offset'] == '0':
            return httpx.Response(200, json={'code': 0, 'data': {'list': rows}})
        return httpx.Response(503)

    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client',
                        lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    records, error = WeRSS().collect({'werss_biz': BIZ, 'werss_id': MP})
    assert error == 'WERSS_RATE_LIMITED'
    assert len(records) == 100 and records[0][2] == rows[0]['url']


def test_cache_failure_without_limit_remains_failure(upstream, monkeypatch):
    def handle(request):
        if '/mps/update/' in request.url.path:
            return httpx.Response(200, json={'code': 0, 'data': {'list': []}})
        return httpx.Response(503)

    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client',
                        lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    with pytest.raises(WebError) as failure:
        WeRSS().collect({'werss_biz': BIZ, 'werss_id': MP})
    assert failure.value.code == 'WERSS_UNAVAILABLE'
