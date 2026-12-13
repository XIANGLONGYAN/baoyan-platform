"""Malformed model batches must not pollute or indefinitely repeat assessment."""
import asyncio
import json
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from baoyan.modules.information_search import workflow_model as model
from baoyan.modules.information_search.workflow_runtime import Workflow, paragraphs


def documents(platforms=('official', 'wechat'), owner='local'):
    docs = []
    for index, platform in enumerate(platforms):
        body = f'{owner} public research snapshot {index}'
        docs.append(dict(doc_id=f'{owner}-{index}', goal_id='g1', platform=platform, title=body,
                         body=body, paragraphs=paragraphs(body)))
    return docs


def response(data, fault=None):
    items = []
    for doc in data['documents_with_paragraph_ids']:
        part = doc['paragraphs'][0]
        items.append(dict(doc_id=doc['doc_id'], goal_id='g1', decision='keep',
                          hard_match={} if fault == 'missing' else {'content': 'match'},
                          time_basis='unknown', coverage='complete', source_type='unknown',
                          evidence=[dict(evidence_id='e1', paragraph_id=part['paragraph_id'],
                                         quote='invented' if fault == 'quote' else '')],
                          contributions=[dict(text=part['text'], evidence_ids='e1' if fault == 'scalar' else ['e1'])]))
    if fault == 'json':
        return json.loads('{"items":[')
    if fault == 'timeout':
        raise TimeoutError('temporary upstream timeout')
    return dict(items=items)


async def assess(runtime, budget, docs=None, question='research', accepted=None):
    request = SimpleNamespace(question=question, model_choice='deepseek-flash')
    goal = dict(goal_id='g1', content=dict(value='research', status='explicit'))
    return await runtime._assess_documents(request, goal, docs or documents(), budget, accepted=accepted)


@pytest.mark.asyncio
@pytest.mark.parametrize('bad_platform', ['official', 'wechat'])
@pytest.mark.parametrize('failure', ['scalar', 'json', 'missing'])
async def test_assess_isolates_bad_source_and_preserves_verified_quotes(tmp_path, bad_platform, failure):
    observed, accepted = [], []
    async def run(stage, data, choice, schema):
        channels = [d['platform'] for d in data['documents_with_paragraph_ids']]
        observed.append(channels)
        if len(channels) == 1:
            assert 'previous_response_error' not in data
            assert len(data['body_read_status']) == 1
        return response(data, failure if bad_platform in channels else None)
    worker = Workflow(tmp_path / 'isolated.db', None, runner=run)
    budget = model.Budget()
    result = await assess(worker, budget, accepted=lambda doc, _: accepted.append(doc['doc_id']))
    assert observed == [['official', 'wechat']] * 2 + [['official'], ['wechat']]
    assert budget.calls == 4 and budget.retries == 2
    assert len(result) == 1 and result[0][0]['platform'] != bad_platform
    doc, item = result[0]
    assert accepted == [doc['doc_id']]
    assert item.evidence[0].quote == doc['body']
    # A restored request inherits the spent retry allowance.
    restored = model.Budget(budget.record())
    with pytest.raises(HTTPException) as caught:
        await assess(worker, restored)
    assert model.is_response_invalid(caught.value) and restored.calls == 5


@pytest.mark.asyncio
@pytest.mark.parametrize('mode,expected', [
    ('healthy', 1), ('correctable', 2), ('timeout', 2), ('quote', 2),
    ('low_time', 2), ('low_context', 2), ('single', 2), ('original', 2), ('all_invalid', 4),
])
async def test_only_reproducible_shape_failures_with_capacity_split(tmp_path, monkeypatch, mode, expected):
    budget = model.Budget(active_seconds=8 if mode == 'low_time' else 90)
    async def run(stage, data, choice, schema):
        if mode == 'low_context' and budget.calls == 2:
            monkeypatch.setattr(model, 'TOTAL_INPUT_LIMIT', budget.used_chars + 10)
        if mode == 'healthy' or (mode == 'correctable' and budget.calls == 2):
            return response(data)
        return response(data, mode if mode in ('quote', 'timeout') else 'scalar')
    worker = Workflow(tmp_path / 'budget.db', None, runner=run)
    if mode in ('healthy', 'correctable'):
        assert len(await assess(worker, budget)) == 2
    else:
        docs = documents()[:1] if mode == 'single' else documents()
        question = '读取 https://mp.weixin.qq.com/s/SyntheticTestSource123' if mode == 'original' else 'research'
        with pytest.raises(HTTPException) as caught:
            await assess(worker, budget, docs, question)
        assert model.is_response_invalid(caught.value)
    assert budget.calls == expected


@pytest.mark.asyncio
async def test_cancellation_during_split_stops_before_next_source(tmp_path):
    budget = model.Budget()
    entered = asyncio.Event()
    async def run(stage, data, choice, schema):
        if budget.calls > 2:
            entered.set()
            await asyncio.Event().wait()
        return response(data, 'scalar')
    worker = Workflow(tmp_path / 'cancel.db', None, runner=run)
    task = asyncio.create_task(assess(worker, budget))
    await asyncio.wait_for(entered.wait(), 4)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert budget.calls == 3


@pytest.mark.asyncio
async def test_split_bounded_by_platform_does_not_share_state_between_tasks(tmp_path):
    async def run(stage, data, choice, schema):
        docs = data['documents_with_paragraph_ids']
        await asyncio.sleep(0)
        assert all(d['doc_id'].startswith(data['question'] + '-') for d in docs)
        assert set(data['body_read_status']) == {d['doc_id'] for d in docs}
        return response(data, 'scalar' if len({d['platform'] for d in docs}) > 1 else None)
    worker = Workflow(tmp_path / 'separate.db', None, runner=run)
    async def one(owner):
        budget = model.Budget()
        docs = documents(('official', 'wechat', 'official', 'xiaohongshu'), owner)
        result = await assess(worker, budget, docs, owner)
        assert [d['doc_id'] for d, _ in result] == [d['doc_id'] for d in docs]
        assert budget.calls == 5 and budget.retries == 2
    await asyncio.gather(one('alice'), one('bob'))


@pytest.mark.asyncio
async def test_four_sources_keep_good_platforms_and_each_platform_runs_at_most_once_in_split(tmp_path):
    requests = []
    async def run(stage, data, choice, schema):
        batch = [d['platform'] for d in data['documents_with_paragraph_ids']]
        requests.append(batch)
        return response(data, 'missing' if 'wechat' in batch else None)
    platforms = ['wechat', 'zhihu', 'official', 'xiaohongshu', 'official']
    worker = Workflow(tmp_path / 'four.db', None, runner=run)
    budget = model.Budget()
    result = await assess(worker, budget, documents(platforms))
    assert requests == [platforms, platforms, ['wechat'], ['zhihu'], ['official', 'official'], ['xiaohongshu']]
    assert [d['platform'] for d, _ in result] == platforms[1:]
    assert budget.calls == 6 and budget.retries == 2


@pytest.mark.asyncio
async def test_split_preserves_a_checked_document_when_the_remaining_budget_runs_out(tmp_path):
    budget = model.Budget()
    async def run(stage, data, choice, schema):
        if budget.calls <= 2:
            return response(data, 'scalar')
        budget.active_used = budget.active_seconds
        return response(data)
    worker = Workflow(tmp_path / 'partial.db', None, runner=run)
    result = await assess(worker, budget)
    assert [d['platform'] for d, _ in result] == ['official']
    assert budget.calls == 3 and budget.remaining() == 0
