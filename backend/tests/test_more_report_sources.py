"""A request for more must not present already-shown social note references as new."""
import asyncio
import json
from uuid import uuid4

import pytest

from baoyan.modules.information_search import diandian_turn, workflow_diandian
from baoyan.modules.information_search.workflow_models import SteerRequest, TurnRequest
from test_search_workflow import Fixture, body, setup

OLD = 'https://www.xiaohongshu.com/explore/' + 'a' * 24
SAME = OLD.replace('/explore/', '/discovery/item/') + '?xsec_token=newtoken199'
NEW = 'https://www.xiaohongshu.com/explore/' + 'b' * 24
QUESTION = '只看小红书，面试准备'


def sample(urls, answer):
    return dict(status='ready', answer=answer, references=[dict(title='笔记', url=url) for url in urls])


def scenario(tmp_path, monkeypatch, second):
    fixture = Fixture()
    fixture.cache_sufficient = True
    _, _, runtime = setup(tmp_path, fixture)
    runtime.fallback_search = None
    batches, receipts = [], [sample([OLD], '本轮旧建议。[1]'), second]
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')

    async def query(*args, **kwargs):
        return receipts.pop(0)

    async def model(stage, data, choice, schema):
        if stage == 'compose' and 'existing_cited_answers' in data:
            m = data['approved_materials'][0]
            batches.append(m)
            return dict(answer_blocks=[dict(goal_id='g1', text='本轮的经验。', citations=m['references'])])
        return await fixture.model(stage, data, choice, schema)

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', query)
    runtime.runner = model
    return runtime, batches


async def run(runtime, more='再找一些'):
    first = await runtime.start('alice', TurnRequest(**body(question=QUESTION)))
    assert first.state == 'completed' and first.answer_blocks[0].citations[0].url == OLD
    assert not first.cards
    result = await runtime.start('alice', TurnRequest(**body(first.task_id, first.scope_version, more)))
    assert result.state == 'completed'
    assert runtime.view(runtime.store.turn('alice', first.task_id, first.turn_id)) == first
    return result


@pytest.mark.asyncio
async def test_rotated_note_parameters_alone_do_not_make_a_new_result(tmp_path, monkeypatch):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([SAME], '旧建议换说法。'))
    second = await run(runtime)
    assert len(batches) == 1 and not second.answer_blocks
    assert not second.diandian_reports[0].references
    assert second.platform_status['xiaohongshu'] == 'unavailable'


@pytest.mark.asyncio
async def test_more_new_citation_keeps_original_number_without_old_fact(tmp_path, monkeypatch):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([SAME, NEW], '旧建议。[1]\n新建议，准备项目材料。[2]'))
    second = await run(runtime)
    assert len(batches) == 2 and '旧建议' not in batches[-1]['answer']
    assert [c['evidence_id'] for c in batches[-1]['references']] == ['r2']
    assert [c.url for c in second.answer_blocks[0].citations] == [NEW]
    assert [c.url for c in second.diandian_reports[0].references] == [NEW]
    archived = json.loads(runtime.store.turn('alice', second.task_id, second.turn_id)['data'])
    assert len(archived['diandian_reports'][0]['references']) == 2


@pytest.mark.asyncio
async def test_more_unattributed_mixed_sources_show_new_link_only(tmp_path, monkeypatch):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([SAME, NEW], '新旧建议混在一起，无法逐项归属。'))
    second = await run(runtime)
    assert len(batches) == 1 and not second.answer_blocks
    assert [c.url for c in second.diandian_reports[0].references] == [NEW]
    assert not second.diandian_reports[0].answer
    assert second.platform_status['xiaohongshu'] == 'partial'


@pytest.mark.asyncio
@pytest.mark.parametrize('question', [QUESTION, '只看小红书，陈老师面试会问什么？'])
async def test_intentional_rereads_still_allow_the_same_note(tmp_path, monkeypatch, question):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([SAME], '重新核实。[1]'))
    result = await run(runtime, question)
    assert len(batches) == 2 and result.answer_blocks[0].citations[0].url == SAME


@pytest.mark.parametrize('scope', ['different', 'missing_question', 'no_reports', 'not_ready', 'missing_title'])
def test_unrelated_legacy_or_unseen_sources_do_not_block_a_live_receipt(scope):
    report = {**sample([OLD], '参考资料。'), 'goal_id': 'g1'}
    old = dict(diandian_reports=[report], raw_question=QUESTION)
    matching = {'g1': {}}
    if scope == 'different':
        matching.clear()
    elif scope == 'missing_question':
        old.pop('raw_question')
    elif scope == 'no_reports':
        old.pop('diandian_reports')
    elif scope == 'missing_title':
        report['references'][0].pop('title')
    else:
        report['status'] = 'unavailable'
    data = {}
    workflow_diandian.remember_shown(data, old, matching)
    assert not data


def test_other_sites_content_addresses_stay_distinct_and_secrets_are_not_archived_twice():
    one, two = ('https://example.edu.cn/article?paper=' + str(i) for i in (1, 2))
    data = {}
    report = {**sample([SAME, one], '可读链接。'), 'goal_id': 'g1'}
    workflow_diandian.remember_shown(data, dict(diandian_reports=[report], raw_question=QUESTION), {'g1': {}})
    assert 'newtoken' not in json.dumps(data) and 'example.edu' not in json.dumps(data)
    report.update(sample([OLD, two], '本轮新增研究。[2]'))
    _, refs = workflow_diandian._scoped_report(data, report, '再找一些', {})
    assert [(n, ref['url']) for n, ref in refs] == [(2, two)]


@pytest.mark.asyncio
async def test_same_task_different_school_does_not_hide_valid_new_scope(tmp_path, monkeypatch):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([NEW], '换校后的资料。'))
    runner = runtime.runner

    async def change(stage, payload, choice, schema):
        result = await runner(stage, payload, choice, schema)
        if stage == 'interpret':
            school = '南京大学' if '南京大学' in payload['question'] else '浙江大学'
            result['scope_patch']['goals.g1.school'] = dict(value=school, status='explicit',
                                                          source='turn:' + payload['turn_id'])
        return result

    runtime.runner = change
    first = await runtime.start('alice', TurnRequest(**body(question=QUESTION + '，南京大学')))
    second = await runtime.start('alice', TurnRequest(**body(first.task_id, first.scope_version,
                                                            '只看小红书，浙江大学面试准备')))
    assert second.answer_blocks[0].citations[0].url == NEW

    async def again(*args, **kwargs):
        return sample([SAME], '同篇经验也涉及浙江大学。')

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', again)
    third = await runtime.start('alice', TurnRequest(**body(first.task_id, second.scope_version, '再找一些')))
    assert third.answer_blocks[0].citations[0].url == SAME


@pytest.mark.asyncio
async def test_steering_while_notes_are_pending_cannot_cite_replaced_receipt(tmp_path, monkeypatch):
    runtime, batches = scenario(tmp_path, monkeypatch, sample([NEW], '更正方向。'))
    entered, release = asyncio.Event(), asyncio.Event()
    initial = TurnRequest(**body(question=QUESTION))

    async def query(owner, task, turn, question, **kwargs):
        if str(turn) == str(initial.turn_id):
            entered.set()
            await release.wait()
            return sample([OLD], '被取消的一轮。')
        return sample([NEW], '更新后的问题。')

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', query)
    old = asyncio.create_task(runtime.start('alice', initial))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        correction = SteerRequest(turn_id=uuid4(), question='只看小红书，讲讲复试过程')
        current, _ = runtime.store.steer('alice', initial.task_id, initial.turn_id, correction)
    finally:
        release.set()
    assert (await asyncio.wait_for(old, 5)).state == 'cancelled'
    result = await runtime._process('alice', current)
    assert result.state == 'completed' and OLD not in result.model_dump_json()
    assert len(batches) == 1 and result.answer_blocks[0].citations[0].url == NEW


def test_only_explicitly_attributed_new_links_go_into_mixed_synthesis():
    other = NEW.replace('b' * 24, 'c' * 24)
    data = {}
    report = {**sample([OLD], '旧资料。'), 'goal_id': 'g1'}
    workflow_diandian.remember_shown(data, dict(diandian_reports=[report], raw_question=QUESTION), {'g1': {}})
    report.update(sample([SAME.replace('discovery/item', 'search_result'), NEW, other],
                         '旧结论。[1]\n本轮的独立原文。[2]\n第三条不明确。'))
    _, refs = workflow_diandian._scoped_report(data, report, '再找一些', {})
    assert [i for i, _ in refs] == [2]
    _, shown = workflow_diandian._scoped_report(data, report, '再找一些', {}, display=True)
    assert [i for i, _ in shown] == [2, 3]
