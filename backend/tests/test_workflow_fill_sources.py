"""One cached source does not fulfill an explicit multi-source request by itself."""
from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import diandian_turn
from baoyan.modules.information_search.api import Source
from test_search_workflow import Fixture, body, setup


@pytest.mark.parametrize('case', [
    'all', 'separate', 'narrow', 'blocked', 'bad_plan', 'bad_assess', 'no_live', 'offline', 'sufficient', 'implicit', 'one',
])
@pytest.mark.asyncio
async def test_only_requested_missing_sources_are_queried_once(tmp_path, monkeypatch, case):
    fixture = Fixture()
    fixture.cache_sufficient = True
    fixture.bodies = 1
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    _, app, runtime = setup(tmp_path, fixture)
    asked, planned = [], []

    async def runner(stage, payload, *args):
        if stage == 'queries':
            planned.append(set(payload['available_platforms']))
            if case == 'bad_plan':
                return dict(queries=None)
        if stage == 'assess' and case == 'bad_assess':
            if any(d['platform'] != 'official' for d in payload['documents_with_paragraph_ids']):
                return dict(items=None)
        return await fixture.model(stage, payload, *args)

    async def ask(owner, task, turn, query, **kwargs):
        asked.append(owner)
        return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')

    async def retrieve(payload, owner, **kwargs):
        result = await fixture.execute(payload, owner, **kwargs)
        if case == 'blocked':
            raise TimeoutError
        return result

    def cache(payload, owner):
        official = Source(platform='official', title='older', url='https://example.edu.cn/old',
                          read_status='readable', read_text='2026-11-20 interview old body')
        sources = [official]
        if case == 'sufficient':
            sources.append(Source(platform='wechat', title='earlier', url='https://mp.weixin.qq.com/s/earlier',
                                  read_status='readable', read_text='2026-11-20 interview earlier body'))
        return SimpleNamespace(cached=[SimpleNamespace(source=s, user_supplied_text=False) for s in sources])

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', ask)
    runtime.cached_plan = cache
    runtime.runner = runner
    runtime.execute = retrieve
    question = dict(separate='请分别查官网、公众号、小红书和知乎的面试情况', offline='不联网，比较官网和知乎上的结果', narrow='只查官网和知乎的面试情况', no_live='请只根据已有官网、公众号的整理结果比较',
                    sufficient='请结合官网和公众号介绍面试', implicit='面试情况', one='只查官网面试情况'
                    ).get(case, '请查官网、公众号、小红书和知乎的面试情况')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question=question))).json()
    assert result['state'] == 'completed'
    assert any(card['title'] == 'older' for card in result['cards'])
    assert result['platform_status']['official'] == 'reused'
    if case in ('no_live', 'offline', 'sufficient', 'implicit', 'one'):
        assert not fixture.searches and not asked and not planned
    elif case == 'bad_plan':
        assert planned and not fixture.searches and not asked
    elif case == 'narrow':
        assert planned == [{'zhihu'}] and not asked
        assert [p for _, _, p in fixture.searches] == [['zhihu']]
    else:
        assert planned == [{'wechat', 'zhihu', 'xiaohongshu'}] and asked == ['alice']
        assert sorted(p[0] for _, _, p in fixture.searches) == ['wechat', 'zhihu']


@pytest.mark.parametrize('platform,label', [
    ('official', '官网'), ('wechat', '公众号'), ('xiaohongshu', '小红书'), ('zhihu', '知乎'),
])
def test_separate_search_is_not_an_exclusion(platform, label):
    from baoyan.modules.information_search.api import source_plan

    other = '公众号' if platform == 'official' else '官网'
    assert platform in source_plan(f'请分别查{label}和{other}')
    assert platform in source_plan(f'分别搜{label}和{other}')
    assert platform not in source_plan(f'请查{other}，别查{label}')
    assert platform not in source_plan(f'请查{other}，不要搜{label}')
