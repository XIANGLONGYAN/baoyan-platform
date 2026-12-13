"""Keep retry prompts and identity checks consistent with validated provider requests."""
import json
from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import api, diandian_turn, xhs_queue
from test_search_workflow import Fixture, body, setup


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', ['directory', 'source', 'keyword_conflict'])
async def test_rejected_variants_never_reach_valid_prompt(tmp_path, monkeypatch, bad):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    _, app, runtime = setup(tmp_path, fixture)
    attempts, calls = [], []

    async def runner(stage, payload, *args):
        result = await fixture.model(stage, payload, *args)
        if stage == 'queries':
            attempts.append(True)
            variant = 'discarded-variant' if len(attempts) == 1 else 'approved-variant'
            result['queries'].append(dict(goal_id='g1', platform='xiaohongshu', query=variant))
            if len(attempts) == 1:
                if bad == 'directory':
                    result['follow_link_candidates'] = ['https://example.edu.cn/unverified']
                elif bad == 'source':
                    result['queries'].append(dict(goal_id='g1', platform='official', query='other',
                                                  source_url='https://example.edu.cn/unverified'))
                else:
                    result['queries'].append(dict(goal_id='g1', platform='official', query='other',
                                                  post_filters=['incompatible']))
        return result

    async def ask(owner, task, turn, question, **kwargs):
        calls.append(question)
        return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')

    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    monkeypatch.setattr(diandian_turn, 'query_for_workflow', ask)
    runtime.runner = runner
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body())).json()
    assert result['state'] == 'completed' and len(attempts) == 2
    assert len(calls) == 1 and 'approved-variant' in calls[0]
    assert 'discarded-variant' not in calls[0]


@pytest.mark.asyncio
@pytest.mark.parametrize('keyword', ['推免 student@example.org 面试', '请搜索  今年 小红书  复试？'])
async def test_login_recovery_matches_exact_public_queue_keyword(tmp_path, monkeypatch, keyword):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    fixture = Fixture()
    fixture.bodies = 1
    owner, app, runtime = setup(tmp_path, fixture)
    task_id = 'a' * 32
    actual = []
    record = SimpleNamespace(status='succeeded', error=None, request=SimpleNamespace(keywords=[]))

    async def runner(stage, payload, *args):
        result = await fixture.model(stage, payload, *args)
        if stage == 'queries':
            result['queries'] = [dict(goal_id='g1', platform='xiaohongshu', query=keyword)]
        return result

    async def execute(payload, identity, *, authoritative, xhs_handler=None):
        term = api.active_query(api.normalize(payload.query))
        if xhs_handler:
            assert not await xhs_handler('another-user', term)
            assert not await xhs_handler(identity, 'other-query')
            assert await xhs_handler(identity, term) == ['valid']
            return await fixture.execute(payload, identity)
        actual.append(term)
        return api.SearchResponse(blocks=[api.SearchBlock(
            sources=[], status='source_blocked', blocked_sources=['xiaohongshu'],
            xhs_recovery_task_id=task_id, points=[])])

    runtime.runner = runner
    runtime.execute = execute
    runtime.tasks = SimpleNamespace(get=lambda key, user: record if (key, user) == (task_id, 'alice') else None)
    monkeypatch.setattr(xhs_queue, 'evidence_records', lambda task: ['valid'])
    req = body(question='只查小红书 interview')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}/recover"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=req)).json()
        assert result['recovery_tasks'] == [task_id]
        assert len(actual) == 1 and '@' not in actual[0]
        record.request.keywords = ['other-query']
        payload = {'task_id': task_id}
        assert (await client.post(path, json=payload)).status_code == 409
        owner[0] = 'another-user'
        assert (await client.post(path, json=payload)).status_code == 404
        owner[0] = 'alice'
        record.request.keywords = actual
        restored = await client.post(path, json=payload)
        assert restored.status_code == 200, restored.text
        assert restored.json()['cards'] and not restored.json()['recovery_tasks']
        row = runtime.store.turn('alice', req['task_id'], req['turn_id'])
        assert json.loads(row['data'])['recovery_contexts'][task_id]['query'] == actual[0]
