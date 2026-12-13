"""Keyword-only emergency links, using the real connector over an offline transport."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import httpx2
import pytest
from fastapi import FastAPI, HTTPException

from baoyan.modules.information_search import api, workflow_model, workflow_reading, zhihu_links
from baoyan.modules.zhihu.connector import ZhihuSearch
from test_workflow_source_recovery import provider_error, request, setup

ASK = '只查知乎：上海交通大学 机械与动力工程学院 夏令营面试经验'
KEYS = '上海交通大学机械与动力工程学院 夏令营 面经'
TITLE = '上海交通大学机械与动力工程学院夏令营面试经历'
LINK = 'https://www.zhihu.com/question/11/answer/22'


def item(link=LINK, title=TITLE, kind='answer', key='22'):
    return dict(ContentType=kind, ContentID=key, Url=link, Title=title, ContentText='excerpt-never-export',
                AuthorName='author-never-export')


def connector(tmp_path, hits, quota=1, gate=None, on_quota=None):
    sent = []

    async def reply(req):
        assert req.method == 'GET' and req.url.host == 'developer.zhihu.com'
        sent.append((req.url.path, dict(req.url.params)))
        if req.url.path == '/api/v1/quota':
            if on_quota:
                on_quota()
            data = [dict(APIID='zhihu_search', RemainingQuota=quota)]
        else:
            assert req.url.path == '/api/v1/content/zhihu_search'
            if gate:
                await gate()
            data = dict(Items=hits)
        return httpx2.Response(200, json=dict(Code=0, Data=data))

    return ZhihuSearch('offline', transport=httpx2.MockTransport(reply), quota_lock=tmp_path/'lock.db'), sent


@pytest.mark.asyncio
async def test_keyword_links_in_actual_router_no_new_login_or_body(tmp_path, monkeypatch):
    searcher, sent = connector(tmp_path, [item(LINK+'?source=private#fragment'),
        item('https://www.zhihu.com/question/11', kind='question', key='11'),
        item('https://zhuanlan.zhihu.com/p/23', kind='article', key='23')])
    monkeypatch.setattr(ZhihuSearch, 'from_environment', lambda **kw: searcher)
    monkeypatch.setenv('BAOYAN_ZHIHU_EXPERIENCE_ZHIDA', '1')
    async def failure(*args, **kwargs):
        raise provider_error()

    monkeypatch.setattr(workflow_model, 'model_json', failure)
    user = ['owner']
    app = FastAPI()
    def owner():
        if not user[0]:
            raise HTTPException(403)
        return user[0]
    app.include_router(api.create_router(tmp_path/'messages.db', None, owner))
    req = request(ASK)
    root = '/web-api/information-search/workflow'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        user[0] = None
        assert (await client.post(root+'/turns', json=req.model_dump(mode='json'))).status_code == 403
        assert not sent
        user[0] = 'owner'
        first = await client.post(root+'/turns', json=req.model_dump(mode='json'))
        assert first.status_code == 200 and first.json()['state'] == 'completed'
        view = first.json()
        assert view['platform_status'] == {'zhihu': 'partial'}
        assert not view['cards'] and not view['answer_blocks'] and not view['checked_source_links']
        assert view['zhihu_candidates'] == [dict(title=TITLE, url=u, read_status='excerpt_only')
                                          for u in (LINK, 'https://zhuanlan.zhihu.com/p/23')]
        assert 'never-export' not in first.text and 'source=private' not in first.text
        assert (await client.post(root+'/turns', json=req.model_dump(mode='json'))).json() == view
        user[0] = 'other'
        assert (await client.get(f'{root}/tasks/{req.task_id}/turns/{req.turn_id}')).status_code == 404
    assert sent == [('/api/v1/quota', {'APIIDs': 'zhihu_search'}),
                    ('/api/v1/content/zhihu_search', {'Query': KEYS, 'Count': '8'})]


@pytest.mark.asyncio
async def test_owner_can_select_only_returned_canonical_answer(tmp_path):
    runtime, calls = setup(tmp_path)
    runtime.zhihu_searcher, sent = connector(tmp_path, [item()])
    view = await runtime.start('student', request(ASK.replace('只查知乎：', '知乎')))
    data = json.loads(runtime.store.current_completed('student', view.task_id, view.turn_id)['data'])
    assert calls == ['interpret'] and len(sent) == 2 and view.scope_version == 1
    assert data['scope']['goals'][0]['platforms']['value'] == ['zhihu']
    assert workflow_reading._article_goal(data, SimpleNamespace(kind='zhihu', url=LINK)) == (LINK, 'g1')
    with pytest.raises(HTTPException):
        workflow_reading._article_goal(data, SimpleNamespace(kind='zhihu', url=LINK+'9'))
    second = await runtime.start('student', request(ASK, view))
    assert not second.zhihu_candidates and len(sent) == 2


@pytest.mark.parametrize('q', [
    '只查知乎', ASK + '，我叫张三', ASK + '，我的背景比较一般', ASK + ' 1234', ASK + ' https://example.org',
    ASK.replace('上海交通大学', '王甲大学'), ASK.replace('机械与动力工程学院', '私密资料学院'),
    ASK.replace('只查知乎', '不查知乎'), ASK.replace('只查知乎', '知乎和公众号'),
    ASK.replace('只查知乎：', ''), ASK.replace('夏令营', '2027年夏令营'), ASK.replace('经验', '报名通知')])
def test_free_text_and_extra_requirements_never_become_keywords(q):
    assert zhihu_links.target(q) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(('status', 'quota', 'calls'), [(401, 1, 0), (403, 1, 0), (402, 0, 1), (402, 1, 2)])
async def test_fail_closed_when_unavailable_or_unrelated(tmp_path, status, quota, calls):
    runtime, _ = setup(tmp_path, status=status)
    runtime.zhihu_searcher, sent = connector(tmp_path, [
        item(title='其他大学夏令营面试经验分享'),
        item(LINK+'1', TITLE+'，私人手机号 13800000000', key='21'),
        item('https://evil.example/question/11/answer/22', key='23')], quota=quota)
    result = await runtime.start('student', request(ASK))
    assert len(sent) == calls and not result.zhihu_candidates and not result.cards
    assert result.state == 'failed'
    if not quota:
        assert result.platform_reasons['zhihu'] == 'quota_unavailable'


@pytest.mark.asyncio
async def test_cancellation_during_lookup_stops_provider(tmp_path):
    started, stopped = asyncio.Event(), asyncio.Event()

    async def stall():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    runtime, _ = setup(tmp_path)
    runtime.zhihu_searcher, sent = connector(tmp_path, [item()], gate=stall)
    payload = request(ASK)
    pending = asyncio.create_task(runtime.start('student', payload))
    await asyncio.wait_for(started.wait(), 3)
    runtime.store.cancel('student', payload.task_id, payload.turn_id)
    result = await asyncio.wait_for(pending, 3)
    assert stopped.is_set() and result.state == 'cancelled'
    assert not result.zhihu_candidates and len(sent) == 2


@pytest.mark.asyncio
async def test_cancelled_during_preflight_does_not_debit_search(tmp_path):
    runtime, _ = setup(tmp_path)
    req = request(ASK)
    runtime.zhihu_searcher, sent = connector(tmp_path, [item()],
        on_quota=lambda: runtime.store.cancel('student', req.task_id, req.turn_id))
    result = await runtime.start('student', req)
    assert result.state == 'cancelled' and not result.zhihu_candidates
    assert [path for path, _ in sent] == ['/api/v1/quota']


@pytest.mark.asyncio
@pytest.mark.parametrize(('fault', 'expected'), [(403, 'not_configured'), (429, 'rate_limited'),
                                                 ('lost', 'upstream_unavailable'), ('timeout', 'timeout')])
async def test_outage_during_provider_lookup_has_no_second_search(tmp_path, fault, expected, monkeypatch):
    count = 0

    async def reply(req):
        nonlocal count
        if req.url.path == '/api/v1/quota':
            return httpx2.Response(200, json=dict(Code=0, Data=[dict(APIID='zhihu_search', RemainingQuota=1)]))
        count += 1
        if fault == 'lost':
            raise httpx2.ConnectError('private-transport', request=req)
        if fault == 'timeout':
            await asyncio.Event().wait()
        return httpx2.Response(fault)

    wait = workflow_model.Budget.wait
    async def shorten(self, awaitable, timeout=25):
        return await wait(self, awaitable, timeout=.5 if timeout == 8 else timeout)

    monkeypatch.setattr(workflow_model.Budget, 'wait', shorten)
    runtime, _ = setup(tmp_path)
    runtime.zhihu_searcher = ZhihuSearch('offline', transport=httpx2.MockTransport(reply))
    req = request(ASK)
    result = await runtime.start('student', req)
    assert await runtime.start('student', req) == result
    assert result.state == 'failed' and count == 1 and result.platform_reasons['zhihu'] == expected
    assert not result.zhihu_candidates and 'private-transport' not in result.model_dump_json()


@pytest.mark.asyncio
async def test_provider_type_error_is_not_retried(tmp_path):
    calls = []

    async def reject(*args, **kwargs):
        calls.append('started')
        raise TypeError('provider-internal-details')

    runtime, _ = setup(tmp_path)
    runtime.zhihu_searcher = SimpleNamespace(search=reject)
    result = await runtime.start('student', request(ASK))
    assert result.state == 'failed' and calls == ['started']
    assert 'provider-internal-details' not in result.model_dump_json()


def test_candidate_requires_coherent_scope_even_with_spacing():
    school, unit = zhihu_links.target(ASK)
    title = ASK.removeprefix('只查知乎：')
    leads = zhihu_links._leads([SimpleNamespace(title=title, url=LINK, excerpt='')], school, unit)
    assert leads == [dict(title=title, url=LINK, read_status='excerpt_only')]
    for rejected in ['未参加' + title, title + '，没有面试', title + '转考研复试', title + '和其他大学',
                     title + '，材料学院', title.replace('夏令营', '。夏令营')]:
        assert not zhihu_links._leads([SimpleNamespace(title=rejected, url=LINK, excerpt='')], school, unit)


@pytest.mark.parametrize(('school', 'unit', 'title', 'excerpt', 'match'), [
    ('上海交通大学', '机械与动力工程学院', '上交机械与动力工程学院夏令营面试经历', '', True),
    ('上海交通大学', '机械与动力工程学院', '上交大机械与动力工程学院夏令营面经', '', True),
    ('上海交通大学', '机械与动力工程学院', '上交机械学院夏令营面试经历', '', False),
    ('上海交通大学', '机械与动力工程学院', '上交机械与动力工程学院夏令营面试经历', '没参加面试', False),
    ('南京大学', '计算机学院', '2023南大CS夏令营面试准备', '面试问我为何来南京/南大', True),
    ('南京大学', '计算机学院', '2023南大CS夏令营面试准备', '南大', False),
    ('南京大学', '计算机学院', '2023中南大学计算机学院夏令营面试准备', '南京/南大', False),
    ('南京大学', '计算机学院', '2023南大CS夏令营面经', '南昌大学。南京/南大。', False),
    ('复旦大学', '管理学院', '我在复旦管院的经历', '复旦大学管理学院的夏令营\n我参加了面试', True),
    ('复旦大学', '管理学院', '复旦管院的经历', '复旦大学管理学院夏令营，其他大学面试', False),
    ('复旦大学', '管理学院', '复旦管院的经历', '没有参加复旦大学管理学院夏令营的面试', False),
    ('复旦大学', '管理学院', '夏令营面试分享', '复旦大学管理学院的夏令营\n\n面试', False),
    ('复旦大学', '管理学院', '复旦大学管理学院夏令营面试参考答案', '', False),
])
def test_only_corroborated_scope_and_stage_in_public_result(school, unit, title, excerpt, match):
    result = zhihu_links._leads([SimpleNamespace(title=title, url=LINK, excerpt=excerpt)], school, unit)
    assert bool(result) is match
    if result:
        assert result == [dict(title=title, url=LINK, read_status='excerpt_only')]


def test_wider_first_page_does_not_send_more_than_three_links():
    rows = [SimpleNamespace(url=LINK, title='另一个学院', excerpt='') for _ in range(4)]
    rows += [SimpleNamespace(url=LINK+str(i), title=TITLE, excerpt='') for i in range(6)]
    assert [c['url'] for c in zhihu_links._leads(rows, *zhihu_links.target(ASK))] == [
        LINK+'0', LINK+'1', LINK+'2']
