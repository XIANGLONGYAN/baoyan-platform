"""A deliberate live search must not be silently satisfied by earlier material."""
from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import diandian_turn
from baoyan.modules.information_search.api import Source
from test_search_workflow import Fixture, body, setup


@pytest.mark.asyncio
@pytest.mark.parametrize('question,live', [
    ('重新联网查一下', True), ('我刚登录成功，再帮我搜一次', True),
    ('请重搜', True), ('请分别重新查官网、公众号、小红书和知乎', True), ('不走缓存，给我最新结果', True),
    ('我只想看看之前的结果，不要重新查', False),
    ('无需重新搜索，请总结面试流程', False), ('面试流程呢？', False),
    ('能总结一下查重查询条件吗？', False), ('别再帮我搜索一次', False),
])
async def test_explicit_rerun_bypasses_history_and_user_cache_once(tmp_path, monkeypatch, question, live):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    _, app, runtime = setup(tmp_path, fixture)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    social, cached = [], []

    async def ask(owner, task, turn, query, **kwargs):
        social.append(owner)
        return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')

    def cache(payload, owner):
        cached.append(owner)
        source = Source(platform='official', title='older', url='https://example.edu.cn/old',
                        read_status='readable', read_text='2026-11-20 interview existing body')
        return SimpleNamespace(cached=[SimpleNamespace(source=source, user_supplied_text=False)])

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', ask)
    runtime.cached_plan = cache
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = body(question='面试情况')
        first = (await client.post('/w/workflow/turns', json=initial)).json()
        assert cached == ['alice'] and not fixture.searches and not social
        assert first['cards'][0]['title'] == 'older'
        followup = body(initial['task_id'], first['scope_version'], question)
        second = (await client.post('/w/workflow/turns', json=followup)).json()
        assert second['state'] == 'completed'
        assert (await client.post('/w/workflow/turns', json=followup)).json() == second
    if live:
        assert cached == ['alice'] and social == ['alice']
        assert sorted(p[0] for _, _, p in fixture.searches) == ['official','wechat','zhihu']
        assert all(card['title'] != 'older' for card in second['cards'])
    else:
        assert not social and not fixture.searches
        assert second['platform_status'] == {'official': 'reused'}


@pytest.mark.asyncio
async def test_first_question_can_request_fresh_results_without_widening_platforms(tmp_path, monkeypatch):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    _, app, runtime = setup(tmp_path, fixture)
    cached = []
    runtime.cached_plan = lambda *args: cached.append(True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question='请重新查询，只查官网面试'))).json()
    assert not cached
    assert [p for _, _, p in fixture.searches] == [['official']]
    assert result['state'] == 'completed'
