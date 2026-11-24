import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_invites import Invitations
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


@pytest.mark.asyncio
async def test_selected_invitation_preserves_target_and_partial_evidence(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.db')
    invites = Invitations(store, None)
    app = FastAPI()
    app.include_router(invites.router(lambda user=Header(...): user))
    client = TestClient(app)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    own = WeChatHit(title='夏令营通知', url='https://mp.weixin.qq.com/s/one',
                    bucket='selected', read_status='readable', publisher='示例资讯', follow_account='biz:fixture01')
    blocked = WeChatHit(title='待核', url='https://mp.weixin.qq.com/s/blocked', read_status='verification_required')

    async def search(_query):
        return WeChatResults(items=[own, blocked])

    monkeypatch.setattr(api, 'search_wechat', search)
    rows = await api.wechat_sources('夏令营')
    first, second = [api.Source(**(row | {"excerpt": row["excerpt"] or ""})) for row in rows]
    invites.prepare('one', [first, second])
    assert second.wechat_invitation is None and not store.list('one')
    url = '/wechat-source-invitations/' + first.wechat_invitation.id + '/confirm'
    assert client.post(url, headers={'user': 'two'}).status_code == 404
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    assert client.post(url, headers={'user': 'one'}).status_code == 409
    assert not store.list('one')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    for _ in range(2):
        assert client.post(url, headers={'user': 'one'}).status_code == 204
    target, = store.list('one')
    assert target['enabled'] and not store.list('two')

    async def targeted(_query, *, publisher_id):
        assert publisher_id == 'fixture01'
        return WeChatResults(items=[own, blocked])

    monkeypatch.setattr(follow_runner, 'search_wechat', targeted)
    now = target['due']
    claimed = store.claim(now=now)
    evidence, error = await follow_runner.collect(claimed, task_store=None, xhs_enabled=False)
    assert [row[2] for row in evidence] == [own.url] and error
    store.finish(claimed, evidence, error, now=now)
    assert [row['url'] for row in store.list('one')[0]['evidence']] == [own.url]
    assert not store.inbox('one', False)
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_baselines').fetchone()

    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    with pytest.raises(follow_runner.WebError, match='FOLLOW_TARGET_INVALID'):
        await follow_runner.collect(claimed, task_store=None, xhs_enabled=False)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    own.bucket = 'university'
    with pytest.raises(follow_runner.WebError, match='FOLLOW_TARGET_INVALID'):
        await follow_runner.collect(claimed, task_store=None, xhs_enabled=False)
    manual = dict(claimed, criteria={'publisher_id': 'fixture01', 'name': '示例资讯'})
    retained, _ = await follow_runner.collect(manual, task_store=None, xhs_enabled=False)
    assert [row[2] for row in retained] == [own.url]
