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

        async def login_qr_image(self):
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

        async def login_qr_image(self):
            calls.append('fetch')
            return PRIVATE.encode()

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
