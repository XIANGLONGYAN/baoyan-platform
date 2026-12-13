"""Direct public article, challenge persistence and same-owner recovery without a model."""
import asyncio
import json

import httpx
import pytest

from baoyan.modules.information_search import api
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError
from test_search_workflow import body, setup
from test_workflow_wechat_retry import ARTICLE, OTHER, ChallengeFixture

LONG = 'https://mp.weixin.qq.com/s?__biz=fixture01&mid=8&idx=1&sn=abcdEF01'


@pytest.fixture
def direct(tmp_path, monkeypatch):
    fixture = ChallengeFixture()
    reads = []
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: pytest.fail('no keyword or credentials'))

    def read(url, **kwargs):
        reads.append(url)
        if fixture.mode == 'refused':
            raise WebError('OFFICIAL_ACCESS_RESTRICTED')
        if fixture.mode != 'ready':
            raise WebError('VERIFICATION_REQUIRED')
        return dict(title='原文标题', publisher='测试号', publisher_id='', publisher_alias='', text='可读的公开原文。')

    async def execute(payload, owner, *, authoritative):
        assert payload.sources == ['wechat'] and owner == 'alice' and authoritative
        return api.SearchResponse(blocks=[await api.build_block(owner, None, payload.query, None, payload.sources)])

    async def no_model(*args, **kwargs):
        pytest.fail('no model for direct read')

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    fixture.execute = execute
    fixture.model = no_model
    owner, app, runtime = setup(tmp_path, fixture)
    return owner, app, runtime, fixture, reads


@pytest.mark.asyncio
@pytest.mark.parametrize('question,url', [(ARTICLE, ARTICLE), ('请帮我读取这篇微信公众号原文：' + LONG + '&key=private', LONG),
                                           (ARTICLE + '?pass_ticket=private#fragment 直接阅读这篇文章', ARTICLE)])
async def test_original_can_resume_on_the_same_turn_without_any_model(direct, question, url):
    owner, app, runtime, fixture, reads = direct
    req = body(question=question)
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=req)).json()
        assert initial['state'] == 'completed' and initial['scope_version'] == 1
        challenge = initial['wechat_verification']
        assert challenge['url'] == url and not initial['cards'] and not initial['answer_blocks']
        assert initial['platform_reasons'] == {'wechat': 'verification_required'}
        assert 'private' not in json.dumps(runtime.store.turn('alice', req['task_id'], req['turn_id']))
        assert (await client.get(path)).json() == initial
        assert (await client.post('/w/workflow/turns', json=req)).json() == initial
        retry, token = path + '/wechat/retry', {'token': challenge['token']}
        owner[0] = 'bob'
        assert (await client.get(path)).status_code == 404
        assert (await client.post(retry, json=token)).status_code == 404
        assert reads == [url]
        owner[0] = 'alice'
        again = (await client.post(retry, json=token)).json()
        assert again['wechat_verification']['url'] == url and again['wechat_verification'] != challenge
        assert (await client.post(retry, json=token)).json() == again
        fixture.mode = 'ready'
        token = {'token': again['wechat_verification']['token']}
        result = (await client.post(retry, json=token)).json()
        assert result['platform_status'] == {'wechat': 'completed'} and not result['platform_reasons']
        assert not result['wechat_verification'] and not result['answer_blocks']
        card, = result['cards']
        assert card['read_text'] == '可读的公开原文。' and card['url'] == url and not card['summary']
        assert (await client.post(retry, json=token)).json() == result
        assert reads == [url, url, url]


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['ready', 'refused'])
async def test_plain_article_and_hard_refusal(direct, mode):
    _, app, _, fixture, reads = direct
    fixture.mode = mode
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=body(question='读取原文 ' + ARTICLE))).json()
        assert reads == [ARTICLE] and not initial['wechat_verification'] and not initial['answer_blocks']
        if mode == 'ready':
            card, = initial['cards']
            assert card['read_text'] == '可读的公开原文。' and not card['summary']
        else:
            assert not initial['cards'] and initial['platform_status'] == {'wechat': 'unavailable'}


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['不要打开 ' + ARTICLE, '给我推荐几个导师 ' + ARTICLE, '请总结 ' + ARTICLE,
                                      '查找同名公众号 ' + ARTICLE, '阅读并比较 ' + ARTICLE + ' ' + OTHER,
                                      '结合微信公众号和知乎读 ' + ARTICLE, '读取 ' + ARTICLE + ' 但先别打开'])
async def test_complex_queries_do_not_skip_interpretation(tmp_path, question):
    from test_workflow_source_recovery import request, setup as blocked_setup
    runtime, calls = blocked_setup(tmp_path)
    turn = await runtime.start('student', request(question))
    assert calls == ['interpret'] and turn.state == 'failed' and not turn.wechat_verification


@pytest.mark.asyncio
async def test_cancel_while_reading_direct(direct):
    _, app, runtime, fixture, reads = direct
    started = asyncio.Event()

    async def blocked(*args, **kwargs):
        started.set()
        await asyncio.Event().wait()

    runtime.execute = blocked
    req = body(question=ARTICLE)
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        pending = asyncio.create_task(client.post('/w/workflow/turns', json=req))
        await asyncio.wait_for(started.wait(), 4)
        assert (await client.delete(path)).status_code == 204
        result = (await asyncio.wait_for(pending, 2)).json()
        assert result['state'] == 'cancelled' and not result['cards'] and not result['wechat_verification']
        assert not reads


@pytest.mark.asyncio
async def test_direct_challenge_can_bind_only_the_owners_requested_personal_reading(tmp_path):
    from test_workflow_reading import create, bookmark

    runtime, fixture, owner, client = create(tmp_path)
    req = body(question=ARTICLE)
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with client:
        initial = (await client.post('/w/workflow/turns', json=req)).json()
        assert initial['wechat_verification']['url'] == ARTICLE and not fixture.calls
        for chosen in [bookmark(runtime, OTHER), bookmark(runtime, ARTICLE, owner='bob')]:
            assert (await client.post(path + '/reading', json=chosen)).status_code == 404
        assert not fixture.calls
        chosen = bookmark(runtime, ARTICLE)
        result = await client.post(path + '/reading', json=chosen)
        assert result.status_code == 200 and result.json()['quotes']
        assert (await client.get(path)).json() == initial


@pytest.mark.parametrize('failure', ['wrong', 'title', 'link'])
@pytest.mark.asyncio
async def test_mismatched_challenge_or_title_never_becomes_a_result(direct, failure):
    _, app, runtime, _, _ = direct

    async def wrong(*args, **kwargs):
        source = api.Source(platform='wechat', title='仅标题', url=ARTICLE if failure == 'title' else OTHER,
                            read_status='verification_required' if failure == 'link' else 'readable',
                            read_text='仅标题' if failure == 'title' else '无关正文')
        return api.SearchResponse(blocks=[api.SearchBlock(status='source_blocked',
            blocked_sources=['wechat'], sources=[source], points=[],
            unavailable_reasons={'wechat': 'verification_required'})])

    runtime.execute = wrong
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=body(question=ARTICLE))).json()
        assert not initial['cards'] and not initial['wechat_verification']
        assert initial['platform_reasons'] == {'wechat': 'upstream_unavailable'}
