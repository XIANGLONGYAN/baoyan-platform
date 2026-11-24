import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api, follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_invites import Invitations
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


@pytest.mark.asyncio
async def test_selected_invitation_saved_without_scheduling(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.db')
    invites = Invitations(store, None)
    app = FastAPI()
    app.include_router(invites.router(lambda user=Header(...): user))
    app.include_router(follow_api.create_router(store, None, lambda user=Header(...): user))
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
    assert not target['enabled'] and target['updates_available'] and not store.list('two')
    toggle_url = '/follows/' + target['id']
    assert client.patch(toggle_url, headers={'user': 'two'}, json={'enabled': True}).status_code == 404
    assert store.claim(now=2**32) is None
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': True}).status_code == 409
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': True}).status_code == 204
    assert store.claim(now=2**32)['id'] == target['id']
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': False}).status_code == 204
    assert store.claim(now=2**32) is None
    assert client.delete(toggle_url, headers={'user': 'one'}).status_code == 204
    invites.prepare('one', [first])
    assert not first.wechat_invitation.subscribed
    assert client.post(url, headers={'user': 'one'}).status_code == 204
    assert len(store.list('one')) == 1
