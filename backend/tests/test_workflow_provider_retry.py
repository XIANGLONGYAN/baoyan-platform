"""The workflow owns retry accounting. Never call an external provider here."""
import asyncio
from contextlib import asynccontextmanager
import json
import ssl
from types import SimpleNamespace

import httpx2
import pytest
from fastapi import HTTPException

from baoyan.modules.information_search import workflow_model as model
from baoyan.modules.information_search.workflow_models import QueryPlan
from baoyan.modules.xiaohongshu.connector import model as connector

sdk = pytest.importorskip('openai')
REQUEST = httpx2.Request('POST', 'https://model.invalid/test')


def failure(status=503, headers=None, code='', message='private error'):
    response = httpx2.Response(status, request=REQUEST, headers=headers or {})
    return sdk.APIStatusError(message, response=response, body={'error': {'code': code}})


@pytest.fixture
def invoke(monkeypatch):
    attempts, pauses, outcomes = [], [], []

    @asynccontextmanager
    async def client(*args, **kwargs):
        yield object()

    async def run(payload, *, skill_instructions, **kwargs):
        attempts.append((payload, skill_instructions))
        item = outcomes.pop(0)
        if isinstance(item, BaseException):
            raise item
        return SimpleNamespace(status='completed', answer=item)

    async def pause(seconds):
        pauses.append(seconds)

    settings = SimpleNamespace(model='fixture', thinking_mode=None, uses_responses=False)
    monkeypatch.setattr(connector.ModelSettings, 'for_choice', lambda choice: settings)
    monkeypatch.setattr(connector, 'create_model_client', client)
    monkeypatch.setattr(connector, 'run_model', run)
    monkeypatch.setattr(model, 'asyncio', SimpleNamespace(ensure_future=asyncio.ensure_future,
                                                         wait_for=asyncio.wait_for, sleep=pause))

    async def execute(budget, *responses):
        outcomes.extend(responses)
        return await model.call('queries', {'question': '继续查原问题'}, 'configured', QueryPlan, budget)

    return execute, attempts, pauses


@pytest.mark.asyncio
@pytest.mark.parametrize(('error', 'delay'), [
    (failure(408), 0.4), (failure(500), 0.4), (failure(502), 0.4), (failure(504), 0.4),
    (failure(429, {'retry-after': '2'}), 2), (failure(429, code='rate_limit_exceeded'), 1),
    (failure(503, {'retry-after-ms': '750'}), .75),
    (failure(503, {'retry-after-ms': '750', 'retry-after': '1'}), 1),
    (failure(529), .4),
    (sdk.APITimeoutError(REQUEST), 0.4), (sdk.APIConnectionError(request=REQUEST), 0.4),
    (TimeoutError('private timeout'), None),
])
async def test_exact_same_input_is_retried_once_and_accounted(invoke, error, delay):
    execute, attempts, pauses = invoke
    budget = model.Budget()
    result = await execute(budget, error, '{"queries":[]}')
    assert isinstance(result, QueryPlan)
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert json.loads(attempts[1][0]) == {'question': '继续查原问题'}
    assert budget.calls == 2 and budget.retries == 1 and budget.used_chars == len(attempts[0][0]) * 2
    assert pauses == ([] if delay is None else [delay])


@pytest.mark.asyncio
@pytest.mark.parametrize('error', [
    failure(400), failure(401), failure(402), failure(403), failure(404), failure(409), failure(422),
    failure(429, {'retry-after': '1'}, code='insufficient_quota'),
    failure(429, {'retry-after': '1'}, message='Insufficient balance'),
    failure(429), failure(501), failure(503, {'retry-after': '35'}),
    failure(503, {'x-should-retry': 'false'}), failure(503, code='invalid_api_key'),
    failure(503, {'retry-after-ms': '250', 'retry-after': '60'}),
    failure(503, code='content_policy_violation'),
    failure(503, {'retry-after': 'nan'}), connector.ModelConfigurationError('missing configuration'),
])
async def test_permanent_or_unknown_failure_propagates(invoke, error):
    execute, attempts, pauses = invoke
    budget = model.Budget()
    with pytest.raises(type(error)) as info:
        await execute(budget, error)
    assert info.value is error and budget.calls == 1 and budget.retries == 0
    assert len(attempts) == 1 and not pauses


@pytest.mark.asyncio
async def test_bad_certificate_is_not_a_transient_connection_error(invoke):
    execute, attempts, pauses = invoke
    error = sdk.APIConnectionError(request=REQUEST)
    error.__cause__ = httpx2.ConnectError('TLS')
    error.__cause__.__cause__ = ssl.SSLCertVerificationError()
    with pytest.raises(sdk.APIConnectionError):
        await execute(model.Budget(), error)
    assert len(attempts) == 1 and not pauses


@pytest.mark.asyncio
@pytest.mark.parametrize('stop', ['calls', 'context', 'time'])
async def test_turn_budget_checked_before_backoff(invoke, stop):
    execute, attempts, pauses = invoke
    budget = model.Budget(active_seconds=.2 if stop == 'time' else 90)
    if stop == 'calls':
        budget.retries = 2
    if stop == 'context':
        budget.used_chars = model.TOTAL_INPUT_LIMIT - len(json.dumps({'question': '继续查原问题'}, ensure_ascii=False))
    with pytest.raises(sdk.APIStatusError):
        await execute(budget, failure())
    assert len(attempts) == 1 and not pauses


@pytest.mark.asyncio
async def test_unchanged_failure_propagates_after_single_retry(invoke):
    execute, attempts, pauses = invoke
    budget = model.Budget()
    last = failure(502)
    with pytest.raises(sdk.APIStatusError) as caught:
        await execute(budget, failure(), last)
    assert caught.value is last and budget.calls == 2 and budget.retries == 1
    assert len(attempts) == 2 and len(pauses) == 1


@pytest.mark.asyncio
async def test_transport_retry_cannot_bypass_schema_validation(invoke):
    execute, attempts, pauses = invoke
    budget = model.Budget()
    with pytest.raises(HTTPException) as caught:
        await execute(budget, failure(), '{"queries":false}')
    assert model.is_response_invalid(caught.value)
    assert len(attempts) == 2 and budget.retries == 1


@pytest.mark.asyncio
async def test_recheck_turn_ownership_before_retry(invoke):
    execute, attempts, pauses = invoke

    def guard():
        if attempts:
            raise HTTPException(409, detail={'code': 'SEARCH_TURN_REPLACED'})

    budget = model.Budget(before_call=guard)
    with pytest.raises(HTTPException) as caught:
        await execute(budget, failure())
    assert caught.value.detail['code'] == 'SEARCH_TURN_REPLACED'
    assert len(attempts) == 1 and budget.retries == 0 and budget.calls == 1


@pytest.mark.asyncio
async def test_cancellation_during_backoff_stops_provider(invoke, monkeypatch):
    execute, attempts, _ = invoke
    started = asyncio.Event()

    async def wait(seconds):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(model.asyncio, 'sleep', wait)
    budget = model.Budget()
    task = asyncio.create_task(execute(budget, failure()))
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(attempts) == 1 and budget.calls == 1 and budget.retries == 0


@pytest.mark.asyncio
async def test_budget_spent_by_another_stage_during_backoff(invoke, monkeypatch):
    execute, attempts, _ = invoke
    budget = model.Budget()
    error = failure()

    async def consume(seconds):
        budget.retries = 2

    monkeypatch.setattr(model.asyncio, 'sleep', consume)
    with pytest.raises(sdk.APIStatusError) as caught:
        await execute(budget, error)
    assert caught.value is error and len(attempts) == 1 and budget.calls == 1


@pytest.mark.asyncio
async def test_second_attempt_transient_after_schema_error_is_not_retried(invoke):
    execute, attempts, pauses = invoke
    budget = model.Budget()
    error = failure()
    with pytest.raises(sdk.APIStatusError) as caught:
        await execute(budget, '{"queries":false}', error)
    assert caught.value is error and len(attempts) == 2 and budget.retries == 1 and not pauses
