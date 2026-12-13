"""Synthetic provider responses only. No network or real credentials."""
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from baoyan import model_api, web_sources
from baoyan.modules.official_notices import following as f, service, store as storage
from test_notice_quota import FIRST, STOP, TAIL, host


@pytest.mark.parametrize('status, headers, body, brief', [
    (401, {}, {}, False), (403, {}, {}, False), (402, {'retry-after': '1'}, {}, False),
    (429, {}, {}, False), (429, {'retry-after': '20'}, {}, True),
    (429, {'retry-after-ms': '500'}, {}, True),
    (429, {'Retry-After': '1'}, {'error': {'code': 'invalid_api_key'}}, False),
    (429, {'Retry-After': '5'}, {}, True),
    (429, {}, {'error': {'code': 'rate_limit_exceeded'}}, True),
    (429, {}, {'type': 'too_many_requests'}, True),
    (429, {'retry-after': '30'}, {'type': 'insufficient_quota'}, False),
    (429, {'retry-after': '5'}, {'error': {'message': '余额不足'}}, False),
    (429, {'retry-after': '5', 'x-should-retry': 'false'}, {}, False),
    (429, {'retry-after': '90'}, {'code': 'rate_limit_exceeded'}, False),
    (429, {'retry-after': 'NaN'}, {}, False),
])
def test_http_hints_do_not_change_shared_codes_or_retain_the_response(monkeypatch, status, headers, body, brief):
    import openai

    secret = 'SYNTHETIC_PRIVATE_MARKER'
    body = dict(body, diagnostic=secret)
    headers = {**headers, 'x-private-marker': secret}

    class ProviderError(Exception):
        pass

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def post(self, *args, **kwargs):
            return SimpleNamespace(status_code=status, headers=headers, json=lambda: body)

        async def create(self, **kwargs):
            exc = ProviderError(secret)
            exc.status_code = status
            exc.response = SimpleNamespace(headers=headers)
            exc.body = body
            raise exc

    monkeypatch.setattr(openai, 'APIError', ProviderError)
    monkeypatch.setattr(openai, 'AsyncOpenAI', Client)
    monkeypatch.setattr(web_sources.httpx2, 'AsyncClient', Client)
    with pytest.raises(model_api.ModelError) as model:
        asyncio.run(model_api.json_completion(model_api.ModelConfig(secret, 'https://example.invalid', 'x'),
                                              'read', {}, SimpleNamespace(model_json_schema=lambda: {})))
    with pytest.raises(web_sources.WebError) as web:
        asyncio.run(web_sources.NativeWeb(web_sources.NativeSettings(secret, 'x')).search('official'))
    assert model.value.code == ('MODEL_QUOTA' if status in (402, 429) else 'MODEL_UNAVAILABLE')
    assert model.value.status == 503
    assert web.value.code == {402: 'MODEL_INSUFFICIENT_BALANCE', 403: 'WEB_PAGE_UNAVAILABLE'}.get(status, 'MODEL_QUOTA_OR_AUTH')
    for error in (model.value, web.value):
        assert error.status_code == status
        assert error.short_rate_limit is brief
        assert secret not in repr(error) + json.dumps(vars(error))


def test_temporary_limit_stops_this_check_only_and_preserves_first_article(host):
    host.prepare()
    original = host.model

    async def limited(config, criteria, page, refs, facts):
        if page['url'] == STOP:
            host.calls.append(STOP)
            raise model_api.provider_status(service.ModelError('MODEL_QUOTA'), 429, {'retry-after': '15'})
        return await original(config, criteria, page, refs, facts)

    host.model = limited
    job = host.tick()
    state = f.read(host.store, 'one')
    assert state['enabled'] and not state['running'] and state['last_error'] == 'MODEL_RATE_LIMITED'
    assert state['targets'][0]['last_success_at'] == host.watermark
    assert host.calls == [FIRST, STOP] and [i.url for i in host.daily()] == [FIRST]
    assert not storage.public_job(job).can_resume
    assert not f.start(host.store, 'one', instant=host.clock + timedelta(seconds=30))[1]
    assert not f.dispatch_due(host.store, lambda _: None, instant=host.clock + timedelta(seconds=30))
    host.limit = None
    host.model = original
    assert not host.tick()['error']
    assert host.calls == [FIRST, STOP, STOP, TAIL]
    assert len(host.daily()) == 3 and {i.url for i in host.daily()} == {FIRST, STOP, TAIL}


@pytest.mark.parametrize('status, error, limited', [
    (401, 'MODEL_QUOTA_OR_AUTH', False), (403, 'MODEL_QUOTA_OR_AUTH', False),
    (402, 'MODEL_QUOTA', False), (429, 'MODEL_QUOTA_OR_AUTH', False), (429, 'MODEL_RATE_LIMITED', True),
])
def test_transport_errors_halt_batch_and_only_brief_rate_limit_keeps_schedule(host, status, error, limited):
    async def fail(job, db):
        code = {402: 'MODEL_INSUFFICIENT_BALANCE', 403: 'WEB_PAGE_UNAVAILABLE'}.get(status, 'MODEL_QUOTA_OR_AUTH')
        raise model_api.provider_status(service.WebError(code), status, {'retry-after': '3'} if limited else {})

    job = host.tick(engine=fail)
    assert job['error'] == error
    assert f.read(host.store, 'one')['enabled'] is limited
    assert not host.daily()
    assert not storage.public_job(job).can_resume


def test_temporary_model_failure_does_not_chain_to_next_college(tmp_path):
    from test_following import configured_store

    store = configured_store(tmp_path)
    _, job_id = f.start(store, 'one')

    async def fail(job, db):
        raise model_api.provider_status(service.ModelError('MODEL_QUOTA'), 429, {'retry-after': '3'})

    service.execute(job_id, store, engine=fail)
    assert f.finish(store, store.get(job_id)) is None
    state = f.read(store, 'one')
    assert state['enabled'] and not state['running'] and state['checked'] == 1
    assert state['last_error'] == 'MODEL_RATE_LIMITED'
    assert all(t['last_success_at'] is None for t in state['targets'])
    assert not any(t['last_job_id'] for t in state['targets'][1:])


@pytest.mark.parametrize('status, expected', [(401, False), (403, False), (402, False), (429, True)])
def test_legacy_watch_stays_on_its_next_slot_only_after_temporary_rate_limit(tmp_path, status, expected):
    from datetime import datetime, timezone
    from uuid import uuid4
    from baoyan.modules.official_notices.schemas import WatchWrite
    from test_official_notices import setup

    store, _, payload = setup(tmp_path)
    watch = store.save_watch('one', WatchWrite(request_id=uuid4(), name='测试订阅', criteria=payload.criteria,
                                               interval_hours=6, enabled=True), None)
    when = datetime.now(timezone.utc) + timedelta(hours=7)
    job, = store.due(when)

    async def fail(job, db):
        raise model_api.provider_status(service.ModelError('MODEL_UNAVAILABLE' if status in (401, 403)
                                                         else 'MODEL_QUOTA'), status, {'retry-after': '23'})

    service.execute(job, store, engine=fail)
    changed, = store.watches('one')
    assert changed['id'] == watch['id'] and changed['enabled'] is expected
    assert not store.due(when + timedelta(minutes=1))
    assert bool(store.due(when + timedelta(hours=6))) is expected
