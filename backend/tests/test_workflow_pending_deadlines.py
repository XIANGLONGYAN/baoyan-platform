"""Controlled provider stalls. Never issue public or user queries."""
import asyncio
from uuid import uuid4

import pytest

from baoyan.modules.information_search import workflow_model
from baoyan.modules.information_search.workflow_models import TurnRequest, SteerRequest
from test_search_workflow import body
from test_multichannel_timeouts import scenario


def near(monkeypatch, seconds):
    original = workflow_model.Budget
    active = []

    class NearDeadline(original):
        def __init__(self, data=None, active_seconds=90, *, before_call=None):
            super().__init__(data, active_seconds=seconds if active_seconds == 90 else active_seconds,
                             before_call=before_call)
            active.append(self)

    monkeypatch.setattr(workflow_model, 'Budget', NearDeadline)
    return active


def snapshot(runtime, req):
    return runtime.view(runtime.store.turn('alice', req.task_id, req.turn_id))


@pytest.mark.asyncio
async def test_pending_stall(tmp_path, monkeypatch):
    runtime, _, _ = scenario(tmp_path, monkeypatch, 'xiaohongshu', 'stall')
    active = near(monkeypatch, 3)
    req = TurnRequest(**body())
    task = asyncio.create_task(runtime.start('alice', req))
    async with asyncio.timeout(2.8):
        while not (current := snapshot(runtime, req) if active else None) or current.state != 'composing' or len(current.checked_source_links) != 3:
            await asyncio.sleep(.02)
    assert current.state == 'composing' and len(current.checked_source_links) == 3
    result = await task
    assert result.state == 'completed' and len(result.cards) == 3
    assert len(result.answer_blocks[0].citations) == 3
    assert result.platform_reasons['xiaohongshu'] == 'DIANDIAN_TIMEOUT'
    assert len(active) == 1


@pytest.mark.asyncio
async def test_replaced_while_pending(tmp_path, monkeypatch):
    runtime, _, _ = scenario(tmp_path, monkeypatch, 'xiaohongshu', 'stall')
    active = near(monkeypatch, 3)
    req = TurnRequest(**body())
    task = asyncio.create_task(runtime.start('alice', req))
    async with asyncio.timeout(2.8):
        while not (current := snapshot(runtime, req) if active else None) or current.state != 'composing' or len(current.checked_source_links) != 3:
            await asyncio.sleep(.02)
    correction = SteerRequest(turn_id=uuid4(), question='只看官网，面试安排')
    row, _ = runtime.store.steer('alice', req.task_id, req.turn_id, correction)
    result = await runtime._process('alice', row)
    assert (await task).state == 'cancelled'
    assert result.state == 'completed' and {c.platform for c in result.cards} == {'official'}
    assert not result.diandian_reports and not result.platform_reasons.get('xiaohongshu')


@pytest.mark.asyncio
async def test_last_batch_retains_composition_time(tmp_path, monkeypatch):
    runtime, merged, _ = scenario(tmp_path, monkeypatch)
    original = workflow_model.Budget

    class SimulatedClock(original):
        left = 90

        def remaining(self):
            return self.left

        async def wait(self, awaitable, timeout=25):
            if getattr(awaitable, '__name__', '') == 'execute' and plans == 2:
                # Simulate the provider consuming its entire timeout, without sleeping.
                awaitable.close()
                self.left = max(0, self.left - timeout)
                raise TimeoutError
            return await super().wait(awaitable, timeout)

    monkeypatch.setattr(workflow_model, 'Budget', SimulatedClock)
    saved_run = runtime.runner
    plans = 0

    async def model(stage, data, choice, schema):
        nonlocal plans
        answer = await saved_run(stage, data, choice, schema)
        if stage == 'queries':
            plans += 1
            if plans == 2:
                answer['queries'] = [dict(goal_id='g1', platform='wechat', query='secondary')]
                SimulatedClock.left = 12
        if stage == 'assess':
            for item in answer['items']:
                item['satisfies_goal'] = False
        return answer

    runtime.runner = model
    req = TurnRequest(**body())
    result = await runtime.start('alice', req)
    assert plans == 2
    assert result.state == 'completed' and len(result.cards) == 3
    assert {c.url for b in result.answer_blocks for c in b.citations} >= {c.url for c in result.cards}
    assert result.platform_reasons['wechat'] == 'timeout'
    assert merged == [{'official','wechat','zhihu','xiaohongshu'}]


@pytest.mark.asyncio
async def test_no_synthesis_retry_after_replacement(tmp_path, monkeypatch):
    runtime, _, _ = scenario(tmp_path, monkeypatch)
    request = TurnRequest(**body())
    runner = runtime.runner
    attempts = 0

    async def replace_before_retry(stage, data, choice, schema):
        nonlocal attempts
        if stage == 'compose' and 'existing_cited_answers' in data:
            attempts += 1
            if attempts == 1:
                correction = SteerRequest(turn_id=uuid4(), question='只看官网，面试安排')
                runtime.store.steer('alice', request.task_id, request.turn_id, correction)
                return {'answer_blocks': []}
        return await runner(stage, data, choice, schema)

    runtime.runner = replace_before_retry
    result = await runtime.start('alice', request)
    assert result.state == 'cancelled'
    assert attempts == 1
