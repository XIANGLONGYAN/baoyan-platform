"""A recovery POST already displays page one, even without a subsequent GET."""
import json
from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import api
from test_search_workflow import Fixture, body, setup
from test_workflow_wechat_retry import ARTICLE, ChallengeFixture, start


@pytest.mark.asyncio
async def test_wechat_continue_immediately_after_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    fixture = ChallengeFixture()
    fixture.bodies = 1
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, _, token = await start(client)
        fixture.mode = 'ready'
        restored = (await client.post(path + '/wechat/retry', json=token)).json()
        assert restored['can_continue'] and ARTICLE in [c['url'] for c in restored['cards']]
        follow = body(req['task_id'], restored['scope_version'], '再找一些')
        result = (await client.post('/w/workflow/turns', json=follow)).json()
        assert result['state'] == 'completed'
        assert ARTICLE not in [c['url'] for c in result['cards']]
        saved = json.loads(runtime.store.turn('alice', req['task_id'], req['turn_id'])['data'])
        assert set(saved['displayed_doc_ids']) <= set(saved['exposed_doc_ids'])


@pytest.mark.asyncio
async def test_notes_recovery_enables_continue_after_empty_first_page(tmp_path, monkeypatch):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    fixture = Fixture()
    fixture.bodies = 1
    _, app, runtime = setup(tmp_path, fixture)
    identifier = 'a' * 32
    record = SimpleNamespace(status='succeeded', error=None, request=SimpleNamespace(keywords=[]))

    async def execute(payload, owner, *, authoritative, xhs_handler=None):
        if xhs_handler:
            return await fixture.execute(payload, owner)
        record.request.keywords = [api.active_query(api.normalize(payload.query))]
        return api.SearchResponse(blocks=[api.SearchBlock(
            sources=[], status='source_blocked', blocked_sources=['xiaohongshu'],
            xhs_recovery_task_id=identifier, points=[])])

    runtime.execute = execute
    runtime.tasks = SimpleNamespace(get=lambda key, user: record if (key, user) == (identifier, 'alice') else None)
    req = body(question='只查小红书 interview')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}/recover"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=req)).json()
        assert not initial['cards'] and not initial['can_continue']
        restored = (await client.post(path, json={'task_id': identifier})).json()
        assert restored['cards'] and restored['can_continue']
        saved = json.loads(runtime.store.turn('alice', req['task_id'], req['turn_id'])['data'])
        assert saved['exposed_doc_ids'] == [c['doc_id'] for c in restored['cards']]
