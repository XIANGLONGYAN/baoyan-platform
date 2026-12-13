"""Exercise real broker handling with private sentinel inputs and controlled MCP."""
import asyncio
import json
import logging
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu import session_service as service

PRIVATE = 'private-owner-token-cookie-url-qr-sentinel'


class Reader:
    async def readline(self):
        return json.dumps({'owner': PRIVATE, 'action': 'qr'}).encode()

    async def read(self, size):
        return b''


class Writer:
    def __init__(self):
        self.data = b''
        self.closed = False

    def write(self, value):
        self.data += value

    async def drain(self):
        pass

    def close(self):
        self.closed = True


def records(caplog):
    events = [json.loads(row.message) for row in caplog.records if row.name == service.__name__]
    assert events
    assert PRIVATE not in caplog.text
    assert len({event['request_id'] for event in events}) == 1
    for event in events:
        assert set(event) <= {'event', 'request_id', 'phase', 'outcome', 'elapsed_ms', 'error_type', 'owner_ref', 'instance_id', 'scan_id'}
        assert isinstance(event['elapsed_ms'], int) and event['elapsed_ms'] >= 0
    return events


@pytest.mark.parametrize('failure,expected_phase,error_type', [
    ('acquire', 'acquire', 'OSError'),
    ('ready', 'collector_ready', 'TimeoutError'),
    ('connect', 'mcp_connect', 'ConnectorError'),
    ('fetch', 'qr_fetch', 'ConnectorError'),
])
def test_failed_stage_is_visible_without_private_payload(tmp_path, monkeypatch, caplog, failure, expected_phase, error_type):
    caplog.set_level(logging.INFO, logger=service.__name__)
    pool = service.Pool(tmp_path, 'unused', 1)
    item = service.Instance(SimpleNamespace(poll=lambda: None), 12345, PRIVATE, tmp_path, leases=1)

    def acquire(*args, **kwargs):
        if failure == 'acquire':
            raise OSError(PRIVATE)
        return item

    async def connect(*args):
        if failure == 'ready':
            raise TimeoutError(PRIVATE)
        return None, SimpleNamespace(close=lambda: None)

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            if failure == 'connect':
                raise service.ConnectorError(PRIVATE, PRIVATE)
            return self

        async def __aexit__(self, *args):
            pass

        async def local_login_qr_challenge(self):
            raise service.ConnectorError(PRIVATE, PRIVATE)

    monkeypatch.setattr(pool, 'acquire', acquire)
    monkeypatch.setattr(service.asyncio, 'open_connection', connect)
    monkeypatch.setattr(service, 'XiaohongshuClient', Client)
    writer = Writer()
    asyncio.run(pool.handle(Reader(), writer))
    events = records(caplog)
    assert events[-1]['phase'] == expected_phase
    assert events[-1]['outcome'] == 'failed'
    assert events[-1]['error_type'] == error_type
    assert writer.closed and not writer.data
    assert not item.qr
    if failure != 'acquire':
        assert item.leases == 0


def test_success_and_cache_keep_same_qr_without_logging_it(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=service.__name__)
    calls = []

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            calls.append('connect')
            return self

        async def __aexit__(self, *args):
            pass

        async def local_login_qr_challenge(self):
            calls.append('fetch')
            return PRIVATE.encode(), int(service.time.time()) + 240

    monkeypatch.setattr(service, 'XiaohongshuClient', Client)
    item = service.Instance(None, 12345, PRIVATE, tmp_path)

    async def exercise():
        diagnostic = service.SessionDiagnostics()
        first = await item.get_qr(diagnostic=diagnostic)
        second = await item.get_qr(diagnostic=diagnostic)
        assert first == second and first['image']
        assert calls == ['connect', 'fetch']

    asyncio.run(exercise())
    events = records(caplog)
    assert [event['phase'] for event in events] == ['qr_lock', 'mcp_connect', 'qr_fetch', 'qr_encode', 'qr_lock', 'qr_cache']


def test_broker_success_response_is_unchanged(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=service.__name__)
    pool = service.Pool(tmp_path, 'unused', 1)
    cached = {'qr_id': PRIVATE, 'image': PRIVATE, 'expires_at': 4102444800}
    item = service.Instance(SimpleNamespace(poll=lambda: None), 12345, PRIVATE, tmp_path, leases=1, qr=cached)
    monkeypatch.setattr(pool, 'acquire', lambda *args, **kwargs: item)

    async def connect(*args):
        return None, SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(service.asyncio, 'open_connection', connect)
    writer = Writer()
    asyncio.run(pool.handle(Reader(), writer))
    assert json.loads(writer.data) == cached
    assert item.leases == 0 and writer.closed
    events = records(caplog)
    assert any(event['phase'] == 'qr_cache' for event in events)
    assert any(event['phase'] == 'response' and event['outcome'] == 'succeeded' for event in events)

def test_personal_qr_deadline_and_repeated_image(tmp_path, monkeypatch):
    import base64
    from datetime import datetime
    now = 1800000000
    monkeypatch.setattr(service.time, 'time', lambda: now)
    png = b'\x89PNG\r\n\x1a\n'
    future = datetime.fromtimestamp(now+18).strftime('%Y-%m-%d %H:%M:%S')
    past = datetime.fromtimestamp(now-5).strftime('%Y-%m-%d %H:%M:%S')
    replies = iter([(b'a',future),(b'a',future),(b'a',future),(b'b',past),(b'c',None)])
    async def request(self,tool,args):
        suffix,deadline=next(replies)
        blocks=[SimpleNamespace(type='image',mime_type='image/png',data=base64.b64encode(png+suffix).decode())]
        if deadline:
            blocks.insert(0,SimpleNamespace(type='text',text=f'请用小红书 App 在 {deadline} 前扫码登录 👇'))
        return SimpleNamespace(content=blocks)
    async def enter(self): return self
    async def exit_client(self,*_): pass
    monkeypatch.setattr(service.XiaohongshuClient,'_request',request)
    monkeypatch.setattr(service.XiaohongshuClient,'__aenter__',enter)
    monkeypatch.setattr(service.XiaohongshuClient,'__aexit__',exit_client)
    item=service.Instance(None,12345,PRIVATE,tmp_path)
    async def exercise():
        first=await item.get_qr()
        assert first['expires_at']==now+18 and await item.get_qr()==first
        for old in (first['qr_id'],None,None):
            with pytest.raises(service.ConnectorError):
                await item.get_qr(old)
            assert not item.qr
        legacy=await item.get_qr()
        assert legacy['qr_id']!=first['qr_id'] and legacy['expires_at']==now+60
    asyncio.run(exercise())

@pytest.mark.parametrize('replacement_lifetime', [90, 1])
def test_personal_qr_leaves_time_to_scan(tmp_path, monkeypatch, replacement_lifetime):
    now = 1800000000
    monkeypatch.setattr(service.time, 'time', lambda: now)

    class Collector:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def local_login_qr_challenge(self):
            return b'replacement', now + replacement_lifetime

    monkeypatch.setattr(service, 'XiaohongshuClient', Collector)
    cached = {'qr_id': PRIVATE, 'image': PRIVATE, 'expires_at': now + 1}
    item = service.Instance(None, 12345, PRIVATE, tmp_path, qr=cached)

    if replacement_lifetime == 1:
        with pytest.raises(service.ConnectorError, match='有效二维码'):
            asyncio.run(item.get_qr())
        assert not item.qr
    else:
        received = asyncio.run(item.get_qr())
        assert received['qr_id'] != cached['qr_id']
        assert received['expires_at'] == now + replacement_lifetime


def test_concurrent_replacement_of_same_qr_fetches_once(tmp_path, monkeypatch):
    calls = []

    class Collector:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def local_login_qr_challenge(self):
            calls.append(True)
            await asyncio.sleep(0)
            return bytes([len(calls)]), int(service.time.time()) + 45

    monkeypatch.setattr(service, 'XiaohongshuClient', Collector)
    item = service.Instance(None, 12345, PRIVATE, tmp_path)

    async def run():
        original = await item.get_qr()
        a, b = await asyncio.gather(item.get_qr(original['qr_id']), item.get_qr(original['qr_id']))
        assert a == b and a['qr_id'] != original['qr_id']
        assert len(calls) == 2

    asyncio.run(run())

@pytest.mark.parametrize('expects_details', [False, True])
def test_stale_challenge_reports_only_negotiated_error(tmp_path, monkeypatch, expects_details):
    pool = service.Pool(tmp_path, 'unused', 1)
    item = service.Instance(SimpleNamespace(poll=lambda: None), 12345, PRIVATE, tmp_path, leases=1)
    monkeypatch.setattr(pool, 'acquire', lambda *_args, **_kwargs: item)

    async def stale(*args, **kwargs):
        raise service.ConnectorError('LOGIN_QR_STALE', 'private test text')

    async def connect(*args):
        return None, SimpleNamespace(close=lambda: None)

    class Request(Reader):
        async def readline(self):
            payload = {'owner': PRIVATE, 'action': 'qr'}
            if expects_details:
                payload['qr_error_details'] = True
            return json.dumps(payload).encode()

    monkeypatch.setattr(item, 'get_qr', stale)
    monkeypatch.setattr(service.asyncio, 'open_connection', connect)
    writer = Writer()
    asyncio.run(pool.handle(Request(), writer))
    assert writer.closed and item.leases == 0
    if expects_details:
        assert json.loads(writer.data) == {'qr_unavailable': 'stale'}
    else:
        assert writer.data == b''
