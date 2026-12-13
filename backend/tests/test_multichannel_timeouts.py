"""Live-channel failures must not hide verified peer evidence. No actual provider calls."""
import asyncio

import pytest

from baoyan.modules.information_search import diandian_turn, workflow_model
from baoyan.modules.information_search.workflow_models import TurnRequest
from test_search_workflow import Fixture, body, setup


CHANNELS = ('official', 'wechat', 'zhihu', 'xiaohongshu')


def scenario(tmp_path, monkeypatch, missing='', failure='os', reversed_order=False):
    fixture = Fixture()
    fixture.bodies = 1
    fixture.cache_sufficient = True
    _, _, runtime = setup(tmp_path, fixture)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    merged = []
    order = []
    index = 0

    async def reply(platform):
        if platform == missing and failure == 'stall':
            await asyncio.sleep(15)
            pytest.fail('slow task outlived its deadline')
        await asyncio.sleep(.01 * (CHANNELS[::-1] if reversed_order else CHANNELS).index(platform))
        order.append(platform)
        if platform == missing:
            if failure == 'timeout':
                raise TimeoutError('private-provider-data')
            raise OSError('private-provider-data')

    async def execute(payload, owner, **kwargs):
        await reply(payload.sources[0])
        result = await fixture.execute(payload, owner, **kwargs)
        source = result.blocks[0].sources[0]
        source.url += '/' + str(index)
        source.read_text = f'本轮公开阅读材料 {index} {source.platform}。'
        return result

    async def notes(owner, task, turn, question, **kwargs):
        await reply('xiaohongshu')
        return dict(status='ready', answer=f'本轮参考资料 {index}。',
                    references=[dict(title='经验记录', url=f'https://www.xiaohongshu.com/explore/sample{index}')])

    async def model(stage, data, choice, schema):
        nonlocal index
        if stage == 'queries':
            index = 2 if data['original_question'] == '再找一些' else 1
        if stage == 'compose':
            facts = data['approved_materials']
            refs = [dict(doc_id=f['doc_id'], evidence_id=f.get('references', f.get('evidence'))[0]['evidence_id'])
                    for f in facts]
            if 'existing_cited_answers' in data:
                merged.append({f['platform'] for f in facts})
            return dict(answer_blocks=[dict(goal_id='g1', text=f'本轮综合结果 {index}。', citations=refs)])
        result = await fixture.model(stage, data, choice, schema)
        if stage == 'queries':
            for q in result['queries']:
                q['query'] += f' {index}'
        return result

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', notes)
    runtime.execute, runtime.runner = execute, model
    return runtime, merged, order


@pytest.mark.asyncio
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize(('missing', 'failure'), [('wechat', 'os'), ('zhihu', 'timeout'),
                                                 ('official', 'os'), ('xiaohongshu', 'os'), ('', '')])
async def test_ready_peer_citations_survive_adapter_failure(tmp_path, monkeypatch, reverse, missing, failure):
    runtime, merged, order = scenario(tmp_path, monkeypatch, missing, failure, reverse)
    first = await runtime.start('alice', TurnRequest(**body()))
    good = set(CHANNELS) - {missing}
    assert first.state == 'completed' and {c.platform for c in first.cards} == good - {'xiaohongshu'}
    assert len(first.answer_blocks) == 1 and len(first.answer_blocks[0].citations) == len(good)
    assert set(order) == set(CHANNELS) and order.count('xiaohongshu') == 1
    if 'xiaohongshu' in good:
        assert merged == [good] and first.diandian_reports[0].status == 'ready'
    if missing:
        assert first.platform_status[missing] == 'unavailable'
    assert 'private-provider-data' not in first.model_dump_json()


@pytest.mark.asyncio
async def test_slow_adapter_does_not_consume_peer_assessment_time(tmp_path, monkeypatch):
    runtime, merged, order = scenario(tmp_path, monkeypatch, 'wechat', 'stall')
    original = workflow_model.Budget

    class NearDeadline(original):
        def __init__(self, data=None, active_seconds=90, *, before_call=None):
            super().__init__(data, active_seconds=1.5 if active_seconds == 90 else active_seconds,
                             before_call=before_call)

    monkeypatch.setattr(workflow_model, 'Budget', NearDeadline)
    result = await runtime.start('alice', TurnRequest(**body()))
    assert set(order) == {'official', 'zhihu', 'xiaohongshu'}
    assert result.state == 'completed' and result.platform_reasons['wechat'] == 'timeout'
    assert merged == [{'official', 'zhihu', 'xiaohongshu'}]
    assert {c.platform for c in result.cards} == {'official', 'zhihu'}
    assert len(result.answer_blocks[0].citations) == 3


@pytest.mark.asyncio
async def test_more_uses_current_citations_only(tmp_path, monkeypatch):
    runtime, merged, order = scenario(tmp_path, monkeypatch, 'official', 'timeout')
    first = await runtime.start('alice', TurnRequest(**body()))
    second = await runtime.start('alice', TurnRequest(**body(first.task_id, first.scope_version, '再找一些')))
    assert second.state == 'completed' and len(merged) == 2
    assert all(c.url.endswith('2') for c in second.answer_blocks[0].citations)
    assert len(second.answer_blocks[0].citations) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('single', [True, False])
async def test_default_search_can_still_use_45_seconds(tmp_path, monkeypatch, single):
    runtime, _, order = scenario(tmp_path, monkeypatch)
    observed = []
    wait = workflow_model.Budget.wait

    async def record(self, coro, timeout=25):
        if getattr(coro, '__name__', '') == 'execute':
            observed.append(timeout)
        return await wait(self, coro, timeout)

    monkeypatch.setattr(workflow_model.Budget, 'wait', record)
    question = '只看官网，面试安排' if single else 'interview'
    result = await runtime.start('alice', TurnRequest(**body(question=question)))
    assert result.state == 'completed' and observed == [45] * (1 if single else 3)
    assert set(order) == ({'official'} if single else set(CHANNELS))
