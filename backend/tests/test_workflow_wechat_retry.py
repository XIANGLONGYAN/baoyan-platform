"""Exercise the same-turn WeChat verification API without live requests."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from baoyan.modules.information_search.api import Source, SearchBlock, SearchResponse, verification_article_url
from test_search_workflow import Fixture, body, setup


ARTICLE = 'https://mp.weixin.qq.com/s/testOriginal'
OTHER = 'https://mp.weixin.qq.com/s/testOther'


@pytest.mark.parametrize('url,expected', [
    (ARTICLE + '?pass_ticket=private&from=share#fragment', ARTICLE),
    (ARTICLE + '?title=例，题&from=share#fragment', ARTICLE),
    ('https://mp.weixin.qq.com/s?__biz=example01&mid=7&idx=1&sn=ab&key=private',
     'https://mp.weixin.qq.com/s?__biz=example01&mid=7&idx=1&sn=ab'),
    ('https://mp.weixin.qq.com/s?__biz=example01&mid=7&idx=1&mid=8', None),
    ('https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha?url=test', None),
    ('https://mp.weixin.qq.com@evil.example/s/test', None),
    ('https://mp.weixin.qq.com.evil.example/s/test', None),
    ('https://mp.weixin.qq.com/s?pass_ticket=x', None),
])
def test_verification_only_uses_public_article_parameters(url, expected):
    assert verification_article_url(url) == expected


class ChallengeFixture(Fixture):
    def __init__(self, partial=False):
        super().__init__()
        self.partial = partial
        self.mode = 'blocked'
        self.reads = []
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def execute(self, payload, owner, **kwargs):
        if payload.sources != ['wechat']:
            return await super().execute(payload, owner, **kwargs)
        self.reads.append((payload.query, owner, kwargs.get('authoritative')))
        if self.mode == 'timeout':
            raise TimeoutError
        if self.mode == 'slow':
            self.entered.set()
            await self.release.wait()
        if self.mode in ('ready', 'slow', 'wrong'):
            source = Source(platform='wechat', url=OTHER if self.mode == 'wrong' else ARTICLE,
                            title='新原文', publisher='合成号', read_status='readable',
                            read_text='2026-11-20 interview report. Original verified content.')
            return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source],
                                                       blocked_sources=[], points=[])])
        sources = [Source(platform='wechat', title='待验证', url=ARTICLE + '?pass_ticket=private',
                          read_status='verification_required')]
        if self.partial and payload.query != ARTICLE:
            sources.append(Source(platform='wechat', title='已有材料', url=OTHER, read_status='readable',
                                  read_text='2026-11-20 interview report. Earlier evidence.'))
        return SearchResponse(blocks=[SearchBlock(status='evidence' if self.partial else 'source_blocked',
            sources=sources, blocked_sources=['wechat'], points=[],
            unavailable_reasons={'wechat':'verification_required'})])


async def start(client):
    request = body(question='结合官网、公众号、知乎和小红书查面试经验。')
    path = f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    initial = (await client.post('/w/workflow/turns', json=request)).json()
    assert initial['state'] == 'completed'
    assert initial['wechat_verification']['url'] == ARTICLE and 'private' not in json.dumps(initial)
    assert initial['platform_reasons']['wechat'] == 'verification_required'
    return request, path, initial, {'token': initial['wechat_verification']['token']}


@pytest.mark.asyncio
@pytest.mark.parametrize('partial', [False, True])
async def test_explicit_retry_only_reads_the_challenged_article_and_merges_it(tmp_path, partial):
    fixture = ChallengeFixture(partial)
    owner, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        retry = path + '/wechat/retry'
        assert initial['platform_status']['wechat'] == ('partial' if partial else 'unavailable')
        assert 'private' not in runtime.store.turn('alice', req['task_id'], req['turn_id'])['data']
        original_searches = list(fixture.searches)
        fixture.mode = 'ready'
        assert (await client.get(path)).json() == initial
        assert (await client.post('/w/workflow/turns', json=req)).json() == initial
        owner[0] = 'bob'
        assert (await client.post(retry, json=token)).status_code == 404
        owner[0] = 'alice'
        assert (await client.post(retry, json={'token': uuid4().hex})).status_code == 404
        assert (await client.post(retry, json={**token, 'url': OTHER})).status_code == 422
        assert len(fixture.reads) == 1
        restored = (await client.post(retry, json=token)).json()
        assert restored['turn_id'] == req['turn_id'] and not restored['wechat_verification']
        assert restored['platform_status']['wechat'] == 'completed'
        assert 'wechat' not in restored['platform_reasons']
        assert any(c['url'] == ARTICLE for b in restored['answer_blocks'] for c in b['citations'])
        assert (await client.post(retry, json=token)).json() == restored
        assert fixture.searches == original_searches and len(fixture.reads) == 2
        assert fixture.reads[-1] == (ARTICLE, 'alice', True)
        saved = json.loads(runtime.store.turn('alice', req['task_id'], req['turn_id'])['data'])
        assert sum(c['url'] == ARTICLE for c in saved['cards']) == 1
        assert all(c in saved['cards'] for c in initial['cards'])


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['SEARCH_MODEL_RESPONSE_INVALID', 'SEARCH_CONTEXT_BUDGET', 'SEARCH_ACTIVE_BUDGET'])
async def test_verified_original_survives_model_failure(tmp_path, monkeypatch, failure):
    fixture = ChallengeFixture(partial=True)
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        _, path, initial, token = await start(client)
        fixture.mode = 'ready'

        async def failed_assessment(*args, **kwargs):
            raise HTTPException(502, detail={'code': failure})

        monkeypatch.setattr(runtime, '_assess_documents', failed_assessment)
        retry = path + '/wechat/retry'
        response = await client.post(retry, json=token)
        assert response.status_code == 200
        result = response.json()
        assert result['wechat_verification'] is None
        assert result['platform_status']['wechat'] == 'partial'
        assert result['platform_reasons']['wechat'] == 'assessment_unavailable'
        assert result['answer_blocks'] == initial['answer_blocks']
        assert result['cards'] == initial['cards']
        assert [link['url'] for link in result['checked_source_links']].count(ARTICLE) == 1
        assert (await client.post(retry, json=token)).json() == result
        assert len(fixture.reads) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('first_failure', ['blocked', 'wrong', 'timeout'])
async def test_recovery_defers_blocked_article_without_losing_it(tmp_path, first_failure):
    fixture = ChallengeFixture()
    original_execute = fixture.execute

    async def two_articles(payload, owner, **kwargs):
        response = await original_execute(payload, owner, **kwargs)
        if payload.sources == ['wechat'] and payload.query not in (ARTICLE, OTHER):
            response.blocks[0].sources.append(Source(platform='wechat', title='第二篇', url=OTHER,
                                                     read_status='verification_required'))
        return response

    fixture.execute = two_articles
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        _, path, initial, token = await start(client)
        retry = path + '/wechat/retry'
        fixture.mode = first_failure
        response = await client.post(retry, json=token)
        assert response.status_code == 200
        deferred = response.json()
        assert deferred['wechat_verification']['url'] == OTHER
        assert deferred['platform_reasons']['wechat'] == 'verification_required'
        assert deferred['cards'] == initial['cards'] and deferred['answer_blocks'] == initial['answer_blocks']
        assert (await client.post(retry, json=token)).json() == deferred
        assert len(fixture.reads) == 2

        async def verified_urls(view):
            cards = list(view['cards'])
            page = view
            while page['has_more']:
                page = (await client.get(path + '?offset=' + str(len(cards)))).json()
                assert page['cards']
                cards.extend(page['cards'])
            urls = [c['url'] for c in cards if c['platform'] == 'wechat']
            assert set(urls) <= {c['url'] for b in view['answer_blocks'] for c in b['citations']}
            return urls

        fixture.mode = 'wrong'  # Fixture returns OTHER, now the requested article.
        second = (await client.post(retry, json={'token': deferred['wechat_verification']['token']})).json()
        assert second['wechat_verification']['url'] == ARTICLE
        assert second['wechat_verification']['token'] != token['token']
        assert second['platform_status']['wechat'] == 'partial'
        assert await verified_urls(second) == [OTHER]
        fixture.mode = 'ready'
        final = (await client.post(retry, json={'token': second['wechat_verification']['token']})).json()
        assert not final['wechat_verification'] and final['platform_status']['wechat'] == 'completed'
        assert await verified_urls(final) == [OTHER, ARTICLE]
        assert [q for q, _, _ in fixture.reads[1:]] == [ARTICLE, OTHER, ARTICLE]


@pytest.mark.asyncio
async def test_retry_rechallenge_timeout_wrong_url_and_concurrency(tmp_path):
    fixture = ChallengeFixture()
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        retry = path + '/wechat/retry'
        fixture.mode = 'timeout'
        assert (await client.post(retry, json=token)).status_code == 502
        assert (await client.get(path)).json() == initial
        for fixture.mode in ('blocked', 'wrong'):
            response = (await client.post(retry, json=token)).json()
            assert response['cards'] == initial['cards'] and response['answer_blocks'] == initial['answer_blocks']
            assert response['wechat_verification']['url'] == ARTICLE
            assert response['wechat_verification']['token'] != token['token']
            count = len(fixture.reads)
            assert (await client.post(retry, json=token)).json() == response
            assert len(fixture.reads) == count
            token = {'token': response['wechat_verification']['token']}
        fixture.mode = 'slow'
        active = asyncio.create_task(client.post(retry, json=token))
        await asyncio.wait_for(fixture.entered.wait(), timeout=5)
        try:
            assert (await client.post(retry, json=token)).status_code == 409
        finally:
            fixture.release.set()
        assert (await active).json()['wechat_verification'] is None
        assert len(fixture.reads) == count + 1


@pytest.mark.asyncio
async def test_retry_refuses_superseded_turn(tmp_path):
    fixture = ChallengeFixture()
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        followup = body(task=req['task_id'], version=initial['scope_version'], question='继续看面试安排')
        assert (await client.post('/w/workflow/turns', json=followup)).json()['state'] == 'completed'
        count = len(fixture.reads)
        assert (await client.post(path + '/wechat/retry', json=token)).status_code == 409
        assert len(fixture.reads) == count


@pytest.mark.asyncio
async def test_real_article_adapter_retries_directly_without_a_second_index_query(tmp_path, monkeypatch):
    from baoyan.modules.information_search.api import build_block
    from baoyan.modules.message_sources import wechat_search as ws
    from baoyan.web_sources import WebError

    fixture = Fixture()
    normal = fixture.execute
    index_queries, attempts = [], []

    async def search(_self, query):
        index_queries.append(query)
        return [{'title': '原文', 'url': ARTICLE + '?pass_ticket=private'}]

    def read(url, **kwargs):
        attempts.append(url)
        if len(attempts) == 1:
            raise WebError('VERIFICATION_REQUIRED')
        return dict(title='已核实原文', text='2026-11-20 interview report.', publisher='合成号',
                    publisher_id='synthetic01', publisher_alias='', article_key=('synthetic01', '7', '1'))

    async def execute(payload, owner, **kwargs):
        if payload.sources != ['wechat']:
            return await normal(payload, owner, **kwargs)
        block = await build_block(owner, None, payload.query, None, ['wechat'])
        return SearchResponse(blocks=[block])

    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    fixture.execute = execute
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        _, path, initial, token = await start(client)
        restored = (await client.post(path + '/wechat/retry', json=token)).json()
        assert restored['wechat_verification'] is None and restored['turn_id'] == initial['turn_id']
        assert len(index_queries) == 1 and attempts == [ARTICLE + '?pass_ticket=private', ARTICLE]
        assert any(c['url'] == ARTICLE for b in restored['answer_blocks'] for c in b['citations'])


@pytest.mark.asyncio
async def test_access_refusal_is_not_an_interactive_captcha(monkeypatch):
    from baoyan.modules.information_search.api import build_block
    from baoyan.modules.message_sources import wechat_search as ws
    from baoyan.web_sources import WebError

    def refused(*args, **kwargs):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')

    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.wechat, 'read_article', refused)
    block = await build_block('alice', None, ARTICLE, None, ['wechat'])
    assert block.blocked_sources == ['wechat']
    assert block.unavailable_reasons.get('wechat') != 'verification_required'
    assert block.sources[0].read_status == 'unavailable'


@pytest.mark.parametrize('direct', [None, ARTICLE, 'https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha'])
def test_early_challenge_without_source_only_reuses_explicit_original(direct):
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_runtime import remember_wechat_challenges

    response = SearchResponse(blocks=[SearchBlock(status='source_blocked', sources=[],
        blocked_sources=['wechat'], points=[], unavailable_reasons={'wechat': 'verification_required'})])
    data = {}
    remember_wechat_challenges(data, SimpleNamespace(goal_id='g1', source_url=direct), response)
    assert [c['url'] for c in data['wechat_challenges']] == ([ARTICLE] if direct == ARTICLE else [])


@pytest.mark.asyncio
async def test_crashed_recovery_restores_prior_snapshot_and_rejects_stale_worker(tmp_path):
    fixture = ChallengeFixture()
    _, app, runtime = setup(tmp_path, fixture)
    store = runtime.store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        args = ('alice', req['task_id'], req['turn_id'])
        row = store.claim_current_recovery(*args, store.turn(*args))
        store.write(*args, row['claim'], 'reading', {'cards': [], 'incomplete': True})
        with store.db() as db:
            db.execute('UPDATE search_turns SET started=0 WHERE claim=?', (row['claim'],))
        assert (await client.get(path)).json() == initial
        fixture.mode = 'ready'
        restored = (await client.post(path + '/wechat/retry', json=token)).json()
        assert restored['state'] == 'completed' and restored['wechat_verification'] is None
        with pytest.raises(HTTPException) as stale:
            store.write(*args, row['claim'], 'completed', {'cards': []})
        assert stale.value.status_code == 409
        store.rollback_recovery(row)
        assert (await client.get(path)).json() == restored


@pytest.mark.asyncio
async def test_old_snapshot_cannot_overwrite_a_different_completed_provider(tmp_path):
    fixture = ChallengeFixture()
    _, app, runtime = setup(tmp_path, fixture)
    store = runtime.store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, _, token = await start(client)
        args = ('alice', req['task_id'], req['turn_id'])
        original = store.turn(*args)
        row = store.claim_current_recovery(*args, original)
        updated = json.loads(original['data'])
        updated['platform_reasons']['xiaohongshu'] = 'login_required'
        store.write(*args, row['claim'], 'completed', updated)
        with pytest.raises(HTTPException) as stale:
            store.claim_current_recovery(*args, original)
        assert stale.value.status_code == 409
        fixture.mode = 'ready'
        restored = (await client.post(path + '/wechat/retry', json=token)).json()
        assert restored['platform_reasons']['xiaohongshu'] == 'login_required'
        assert restored['wechat_verification'] is None


@pytest.mark.asyncio
async def test_cancel_stops_pending_original_without_overwriting_owner_decision(tmp_path):
    fixture = ChallengeFixture()
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        fixture.mode = 'slow'
        pending = asyncio.create_task(client.post(path + '/wechat/retry', json=token))
        await asyncio.wait_for(fixture.entered.wait(), timeout=5)
        assert (await client.delete(path)).status_code == 204
        assert (await asyncio.wait_for(pending, timeout=2)).status_code == 409
        row = runtime.store.turn('alice', req['task_id'], req['turn_id'])
        assert row['state'] == 'cancelled'
        assert json.loads(row['data'])['answer_blocks'] == initial['answer_blocks']
        assert (await client.post(path + '/wechat/retry', json=token)).status_code == 409


@pytest.mark.asyncio
async def test_recovery_checks_pending_newer_turn_even_before_scope_version_changes(tmp_path):
    from baoyan.modules.information_search.workflow_models import TurnRequest

    fixture = ChallengeFixture()
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        draft = TurnRequest(**body(task=req['task_id'], version=initial['scope_version']))
        runtime.store.start('alice', draft)
        count = len(fixture.reads)
        assert (await client.post(path + '/wechat/retry', json=token)).status_code == 409
        assert len(fixture.reads) == count and (await client.get(path)).json() == initial


@pytest.mark.asyncio
async def test_equal_task_and_turn_ids_do_not_share_recovery_state(tmp_path):
    fixture = ChallengeFixture()
    owner, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        owner[0] = 'bob'
        second = (await client.post('/w/workflow/turns', json=req)).json()
        assert second['wechat_verification']['token'] != token['token']
        assert (await client.post(path + '/wechat/retry', json=token)).status_code == 404
        fixture.mode = 'ready'
        assert (await client.post(path + '/wechat/retry', json={
            'token': second['wechat_verification']['token'],
        })).json()['wechat_verification'] is None
        owner[0] = 'alice'
        assert (await client.get(path)).json() == initial
