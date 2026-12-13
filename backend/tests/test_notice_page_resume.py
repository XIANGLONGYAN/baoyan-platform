from datetime import timedelta

import pytest
from baoyan.modules.official_notices import following, reader, service
from test_notice_follow_next import prepare, NEXT, TOP, NEW, LOST, OLD, BASE
from test_notice_quota import host


def test_displaced_second_page_recovers_transport_timeout(host, monkeypatch):
    archives = prepare(host, monkeypatch, 'new')
    original = reader.download
    attempts = []

    def download(url, *args, **kwargs):
        assert url == NEXT
        attempts.append(url)
        if len(attempts) == 1:
            raise TimeoutError
        return original(url, *args, **kwargs)

    monkeypatch.setattr(reader, 'download', download)
    first = host.tick()
    assert 'OFFICIAL_CONNECTION_FAILED' in first['warnings']
    assert {item.url for item in host.daily()} == {TOP, NEW}
    host.clock += timedelta(days=1)
    assert not host.tick()['error']
    assert [item.url for item in host.daily()] == [LOST]
    assert following.feed(host.store, 'one').total == 3
    assert not host.tick()['error']
    assert archives == [NEXT] and attempts == [NEXT, NEXT]
    assert host.calls == [TOP, NEW, LOST]
    assert OLD not in host.reads and BASE not in host.reads



@pytest.mark.parametrize('mode', ['twice', 'changed', 'restricted', 'mismatch', 'revoked'])
def test_recheck_is_bounded_and_reverifies_both_pages(host, monkeypatch, mode):
    archives = prepare(host, monkeypatch, 'wrong_parent' if mode == 'mismatch' else 'new')
    original = reader.download
    attempts = []

    def download(url, *args, **kwargs):
        attempts.append(url)
        if mode == 'restricted':
            raise service.WebError('OFFICIAL_ACCESS_RESTRICTED')
        if len(attempts) == 1 or mode == 'twice':
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        return original(url, *args, **kwargs)

    monkeypatch.setattr(reader, 'download', download)
    assert host.tick()['warnings']
    assert {item.url for item in host.daily()} == {TOP, NEW}
    original_read = host.read

    async def changed(url):
        page = await original_read(url)
        if page['_discovery'].get('second_page'):
            page['_discovery']['second_page'] = NEXT.replace('/8.htm', '/7.htm')
        return page

    if mode == 'changed':
        host.read = changed
    if mode == 'revoked':
        host.active = False
    host.tick()
    host.tick()
    assert attempts == [NEXT] * (2 if mode in ('twice', 'mismatch') else 1)
    assert archives == ([NEXT] if mode == 'mismatch' else [])
    assert LOST not in host.reads and OLD not in host.reads and BASE not in host.reads
    assert following.feed(host.store, 'one').total == 2 and not host.daily('other')
