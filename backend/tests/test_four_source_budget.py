"""Offline synthesis. All articles and model replies are synthetic."""
import json
from copy import deepcopy
from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import diandian_turn, workflow_diandian, workflow_model
from baoyan.modules.information_search.workflow_synthesis_sources import facts_for_synthesis
from test_search_workflow import Fixture, body, setup


def size(payload):
    return len(json.dumps(payload, ensure_ascii=False))


def cited(material):
    ev = (material.get('references') or material['evidence'])[0]
    return dict(doc_id=material['doc_id'], evidence_id=ev['evidence_id'])


@pytest.mark.asyncio
async def test_long_full_texts_reach_both_stages_without_losing_a_source(tmp_path, monkeypatch):
    fixture = Fixture()
    fixture.cache_sufficient = True
    original_execute = fixture.execute
    received = []
    proposed = []

    async def execute(payload, owner, **kwargs):
        response = await original_execute(payload, owner, **kwargs)
        for src in response.blocks[0].sources:
            src.read_text = '\n'.join(f'{src.title} {src.platform} {i} ' + '研究计划' * 115 + '。须于九月递交。'
                                      for i in range(3))
        return response

    async def query(*args, **kwargs):
        return dict(status='ready', answer='同学建议提前安排。', references=[
            {'title': '已列笔记', 'url': 'https://www.xiaohongshu.com/explore/verified'}])

    call = workflow_model.call

    async def observe(stage, payload, *args, **kwargs):
        if stage == 'compose':
            proposed.append(deepcopy(payload))
        return await call(stage, payload, *args, **kwargs)

    async def model(stage, payload, choice, schema):
        if stage == 'compose':
            received.append(deepcopy(payload))
            if 'existing_cited_answers' in payload:
                by_platform = {}
                for m in payload['approved_materials']:
                    by_platform.setdefault(m['platform'], cited(m))
                refs = payload['existing_cited_answers'][0]['citations'] + list(by_platform.values())
                return dict(answer_blocks=[dict(goal_id='g1', text='九月提交，可提前安排。', citations=refs)])
        result = await fixture.model(stage, payload, choice, schema)
        if stage == 'assess':
            for item, doc in zip(result['items'], payload['documents_with_paragraph_ids'], strict=True):
                item['evidence'] = [dict(evidence_id=f'e{i}', paragraph_id=p['paragraph_id'], quote=p['text'])
                                    for i, p in enumerate(doc['paragraphs'])]
                item['contributions'] = [dict(text=f"{doc['platform']} 第{i}项须于九月递交。", evidence_ids=[f'e{i}'])
                                         for i, p in enumerate(doc['paragraphs'])]
        return result

    fixture.execute = execute
    _, app, runtime = setup(tmp_path, fixture)
    runtime.runner = model
    monkeypatch.setattr(workflow_model, 'call', observe)
    monkeypatch.setattr(diandian_turn, 'query_for_workflow', query)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question='研究计划安排'))).json()
    assert result['state'] == 'completed'
    assert len(received) == len(proposed) == 2, [size(p) for p in proposed]
    for index, payload in enumerate(received):
        platforms = {'official', 'wechat', 'zhihu'}
        if index:
            platforms.add('xiaohongshu')
        assert size(payload) <= workflow_model.INPUT_LIMITS['compose']
        assert {m['platform'] for m in payload['approved_materials']} == platforms
        for material in payload['approved_materials']:
            if material.get('references'):
                assert material['answer'] == '同学建议提前安排。'
                continue
            assert all(e['quote'].endswith('须于九月递交。') for e in material['evidence'])
            assert {eid for c in material['contributions'] for eid in c['evidence_ids']} <= {
                e['evidence_id'] for e in material['evidence']}
    assert result['answer_blocks'][0]['text'] == '九月提交，可提前安排。'
    urls = {c['url'] for c in result['answer_blocks'][0]['citations']}
    assert all(any(pattern in url for url in urls) for pattern in ['cs.tju.edu.cn', 'wechat', 'zhihu', 'xiaohongshu.com'])


def material(name, goal='g1', platform='official', length=430):
    return dict(goal_id=goal, platform=platform, doc_id=name, title=name, url=f'https://example.org/{name}',
                evidence=[dict(evidence_id=f'e{i}', quote=f'{name}/{i}' + '文' * length + '结尾。') for i in range(5)],
                contributions=[dict(text=f'{name} 的内容。', evidence_ids=['e0', 'e1', 'e2', 'e3'])])


def test_complete_claims_only_and_a_previous_citation_outside_sample():
    docs = {str(i): material(str(i)) for i in range(6)}
    docs['0']['evidence'][1]['quote'] = ' '
    docs['1']['contributions'][0]['evidence_ids'].append('missing')
    data = dict(synthesis_materials=docs, pre_diandian_answers=[
        dict(goal_id='g1', text='旧结论', citations=[dict(doc_id='5', evidence_id='e4')])])
    facts = facts_for_synthesis(data)
    assert [m['doc_id'] for m in facts] == ['2', '3', '4', '5']
    assert [e['evidence_id'] for e in facts[0]['evidence']] == ['e0', 'e1', 'e2', 'e3']
    assert facts[-1]['evidence'][-1]['evidence_id'] == 'e4'
    assert all(e['quote'].endswith('结尾。') for m in facts for e in m['evidence'])


def report(goal):
    return dict(goal_id=goal, status='ready', question=f'{goal} 安排', answer=f'{goal} 提前安排。',
                references=[dict(title=f'{goal} 笔记', url=f'https://www.xiaohongshu.com/explore/{goal}')])


def plentiful_data():
    docs = {}
    for goal in ('g1', 'g2'):
        for platform in ('official', 'wechat', 'zhihu'):
            for i in range(3):
                name = f'{goal}-{platform}-{i}'
                doc = material(name, goal, platform, length=580)
                doc['contributions'] = [dict(text=f'{name} 项目 {k}', evidence_ids=[f'e{k}']) for k in range(5)]
                docs[name] = doc
    goals = [{'goal_id': g} for g in ('g1', 'g2')]
    return dict(scope=dict(goals=goals), synthesis_materials=docs, requested_original_ids=['g2-wechat-2'],
                diandian_reports=[report(g['goal_id']) for g in goals],
                answer_blocks=[dict(goal_id='g1', text='首轮结论', citations=[
                    dict(doc_id='g1-zhihu-2', evidence_id='e4', url=docs['g1-zhihu-2']['url'])])])


@pytest.mark.asyncio
@pytest.mark.parametrize('error', ['wrong_goal', 'omitted_evidence', 'service_name'])
async def test_multi_goal_reject_unseen_ids_and_retry_with_all_channels(error):
    data = plentiful_data()
    originals = deepcopy(data['synthesis_materials'])
    seen = []

    async def runner(stage, payload, choice, schema):
        seen.append(deepcopy(payload))
        docs = payload['approved_materials']
        blocks = [dict(goal_id=goal, text=f'{goal} 按计划准备。', citations=[
            cited(m) for m in docs if m['goal_id'] == goal]) for goal in ['g1', 'g2']]
        if len(seen) == 1:
            if error == 'wrong_goal':
                blocks[0]['citations'].append(blocks[1]['citations'][0])
            if error == 'omitted_evidence':
                dropped = next((m['doc_id'], ev['evidence_id']) for m in docs if m['goal_id'] == 'g1'
                               and 'evidence' in m for ev in originals[m['doc_id']]['evidence']
                               if ev not in m['evidence'])
                blocks[0]['citations'].append(dict(doc_id=dropped[0], evidence_id=dropped[1]))
            if error == 'service_name':
                blocks[0]['text'] = '据小红书点点回答。'
        return dict(answer_blocks=blocks)

    await workflow_diandian.integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='安排'), data)
    assert data['synthesis_materials'] == originals
    assert len(seen) == 2 and 'previous_response_error' in seen[-1]
    for payload in seen:
        assert size(payload) <= workflow_model.INPUT_LIMITS['compose']
        docs = payload['approved_materials']
        assert {(m['goal_id'], m['platform']) for m in docs} == {
            (g, p) for g in ('g1', 'g2') for p in ('official', 'zhihu', 'wechat', 'xiaohongshu')}
        assert any(m['doc_id'] == 'g2-wechat-2' for m in docs)
        assert any(m['doc_id'] == 'g1-zhihu-2' and any(e['evidence_id'] == 'e4' for e in m['evidence']) for m in docs)
    assert [b['text'] for b in data['answer_blocks']] == ['g1 按计划准备。', 'g2 按计划准备。']
    for block in data['answer_blocks']:
        assert all('/' + block['goal_id'] in c['url'] for c in block['citations'])


@pytest.mark.asyncio
async def test_unfit_minimum_uses_only_attributed_complete_facts():
    data = plentiful_data()
    for doc in data['synthesis_materials'].values():
        doc['contributions'] = [dict(text='材料' * 290 + f'第{i}项。', evidence_ids=['e0', 'e1', 'e2', 'e3', 'e4'])
                                for i in range(5)]
    called = []

    async def runner(*args):
        called.append(args)

    await workflow_diandian.integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='安排'), data)
    assert not called
    assert data['answer_blocks'][0]['text'] == '首轮结论'
    assert all(b['text'].endswith('。') and b['citations'] and len(b['text']) <= 2000 for b in data['answer_blocks'][1:])


@pytest.mark.asyncio
async def test_long_report_keeps_qualification_and_reference_on_this_turn():
    data = plentiful_data()
    answer = ('研讨课安排。' * 595) + '最终更正，仅限秋季班。'
    data['diandian_reports'][0]['answer'] = answer
    data['diandian_reports'][1]['status'] = 'unavailable'
    data['diandian_reports'][1]['answer'] = ''
    data['diandian_reports'][1]['references'] = []
    seen = []

    async def runner(stage, payload, choice, schema):
        seen.append(payload)
        return dict(answer_blocks=[dict(goal_id=g, text=f'{g} 研讨课安排。', citations=[
            cited(m) for m in payload['approved_materials'] if m['goal_id'] == g]) for g in ('g1', 'g2')])

    await workflow_diandian.integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='安排'), data)
    assert len(seen) == 1
    reports = [m for m in seen[0]['approved_materials'] if 'references' in m]
    assert len(reports) == 1 and reports[0]['answer'] == answer
    assert all('xiaohongshu' not in c['url'] for b in data['answer_blocks'] if b['goal_id'] == 'g2'
               for c in b['citations'])
