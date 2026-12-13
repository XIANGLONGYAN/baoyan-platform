"""No real logins, sources, or provider calls."""
import asyncio
import json

import httpx
import pytest

from baoyan.modules.information_search import workflow_diandian
from test_workflow_source_recovery import provider_error
from test_workflow_wechat_retry import ChallengeFixture, ARTICLE, start
from test_search_workflow import body, setup


class Fault(ChallengeFixture):
    fail = False

    async def model(self, stage, *args):
        if self.fail and stage == 'assess':
            self.failures = getattr(self, 'failures', 0) + 1
            raise provider_error()
        return await super().model(stage, *args)


@pytest.mark.asyncio
async def test_verified_wechat_read_is_not_failed_verification_on_provider_error(tmp_path):
    fixture = Fault()
    owner, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        fixture.mode = 'ready'
        fixture.fail = True
        retry = await client.post(path + '/wechat/retry', json=token)
        current = (await client.get(path)).json()
        assert retry.status_code == 200 and not current['wechat_verification']
        assert current['platform_reasons']['model'] == 'quota_unavailable'
        assert current['answer_blocks'] == initial['answer_blocks']
        assert current['platform_status']['wechat'] == 'partial'
        assert not current['platform_reasons'].get('wechat') == 'verification_required'
        assert current['cards'] == initial['cards'] and current['checked_source_links'][0]['url'] == ARTICLE
        assert 'private' not in json.dumps(current)
        assert 'Original verified content.' not in runtime.store.turn('alice', req['task_id'], req['turn_id'])['data']
        owner[0] = 'bob'
        assert (await client.get(path)).status_code == 404
        assert (await client.post(path + '/wechat/retry', json=token)).status_code == 404
        owner[0] = 'alice'
        n = len(fixture.reads)
        duplicate = (await client.post(path + '/wechat/retry', json=token)).json()
        assert duplicate == current and len(fixture.reads) == n and fixture.failures == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('outcome', ['pending', 'login', 'ready'])
async def test_actionable_source_status_kept_after_assess_failure(tmp_path, monkeypatch, outcome):
    fixture = Fault()
    fixture.fail = True
    owner, app, runtime = setup(tmp_path, fixture)
    monkeypatch.setattr(workflow_diandian, 'configured_mode', lambda: 'diandian')
    async def fake_collect(self,row,owner,gid,question,data,**kwargs):
        if outcome == 'pending':
            await asyncio.sleep(20)
        if outcome == 'ready' or kwargs.get('retry'):
            return workflow_diandian.record_report(data,gid,question,dict(status='ready', answer='原文提到面试经验',
                references=[dict(title='面试经验',url='https://www.xiaohongshu.com/explore/1234567890abcdef12345678')]))
        return workflow_diandian.record_report(data,gid,question,dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED'))
    monkeypatch.setattr(workflow_diandian, 'collect', fake_collect)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        q = body(question='结合官网、公众号、知乎和小红书查面试经验。')
        initial = (await client.post('/w/workflow/turns', json=q)).json()
        assert 'searching' not in initial['platform_status'].values()
        assert initial['state'] == 'completed' and initial['wechat_verification']['url'] == ARTICLE
        if outcome == 'ready':
            assert initial['platform_reasons']['xiaohongshu'] == 'assessment_unavailable'
            assert initial['platform_status']['xiaohongshu'] == 'partial'
        if outcome == 'login':
            assert initial['diandian_reports'][0]['reason'] == 'DIANDIAN_LOGIN_REQUIRED'
        fixture.mode = 'ready'
        path = f"/w/workflow/tasks/{q['task_id']}/turns/{q['turn_id']}"
        n = fixture.failures
        result = (await client.post(path + '/wechat/retry', json={'token':initial['wechat_verification']['token']})).json()
        assert not result['wechat_verification'] and fixture.failures == n
        assert result['checked_source_links'][0]['url'] == ARTICLE
        assert not result['cards'] and not result['answer_blocks']
        if outcome == 'login':
            count = len(fixture.calls)
            merged = (await client.post(path + '/diandian/retry')).json()
            assert merged['diandian_reports'][0]['status'] == 'ready'
            assert merged['platform_status']['xiaohongshu'] == 'partial'
            assert merged['platform_reasons']['xiaohongshu'] == 'assessment_unavailable'
            assert len(fixture.calls) == count and not merged['answer_blocks']


@pytest.mark.asyncio
async def test_failed_verification_then_successful_read_during_outage(tmp_path):
    fixture = Fault()
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        _, path, initial, token = await start(client)
        retry = path + '/wechat/retry'
        fixture.fail = True
        first = (await client.post(retry, json=token)).json()
        second = (await client.post(retry, json={'token':first['wechat_verification']['token']})).json()
        assert token['token'] != first['wechat_verification']['token'] != second['wechat_verification']['token']
        assert not getattr(fixture,'failures',0)
        fixture.mode = 'ready'
        final = (await client.post(retry, json={'token':second['wechat_verification']['token']})).json()
        assert final['answer_blocks'] == initial['answer_blocks'] and not final['wechat_verification']
        for old in (token['token'],first['wechat_verification']['token'],second['wechat_verification']['token']):
            assert (await client.post(retry,json={'token':old})).json() == final
        assert fixture.failures == 1 and len(fixture.reads) == 4


@pytest.mark.asyncio
async def test_cancelling_during_assessment_does_not_reveal_unconfirmed_article(tmp_path):
    fixture = Fault()
    _, app, runtime = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        req, path, initial, token = await start(client)
        async def assess(*args,**kwargs):
            runtime.store.cancel('alice', req['task_id'], req['turn_id'])
            raise provider_error()
        runtime._assess_documents = assess
        fixture.mode = 'ready'
        assert (await client.post(path + '/wechat/retry',json=token)).status_code == 409
        current = (await client.get(path)).json()
        assert current['state'] == 'cancelled' and ARTICLE not in json.dumps(current)
        assert (await client.post(path + '/wechat/retry',json=token)).status_code == 409


@pytest.mark.asyncio
async def test_outage_before_planning_cannot_claim_it_searched_other_channels(tmp_path):
    from test_workflow_source_recovery import setup as outage, request
    runtime, calls = outage(tmp_path)
    result = await runtime.start('student', request())
    assert calls == ['interpret', 'direct']
    assert result.platform_status == {'official':'partial'}
    assert not result.diandian_reports and not result.answer_blocks
    for question in ['只看知乎的面试分享','只查微信公众号','只查小红书']:
        result = await runtime.start('student', request(question))
        assert not result.platform_status and not result.cards
    assert calls.count('direct') == 1
