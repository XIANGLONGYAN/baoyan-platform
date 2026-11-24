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
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': True}).status_code == 204
    assert store.claim(now=2**32)['id'] == target['id']
    assert client.delete(toggle_url, headers={'user': 'one'}).status_code == 204
    invites.prepare('one', [first])
    assert not first.wechat_invitation.subscribed
    assert client.post(url, headers={'user': 'one'}).status_code == 204
    assert len(store.list('one')) == 1


def test_upgrade_saved_pr84_database(tmp_path, monkeypatch):
    import sqlite3
    from pathlib import Path
    from contextlib import closing
    from baoyan.modules.information_search import follow_runner

    path = tmp_path / 'upgrade.db'
    with closing(sqlite3.connect(path)) as db:
        db.executescript((Path(__file__).parent / 'fixtures/wechat_invitation_pr84.sql').read_text())
        original_id, = db.execute("SELECT id FROM follows WHERE owner='kept'").fetchone()
    store = Store(path)
    saved, = store.list('kept')
    assert saved['id'] == original_id and saved['updates_available'] and not saved['enabled']
    assert not store.list('removed') and store.claim(now=2**32) is None
    assert store.add('kept', 'wechat', 'biz:fixture01', 'fixture', {}, enabled=True) == original_id
    assert not store.list('kept')[0]['enabled']
    assert store.toggle('kept', original_id, True)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    own = WeChatHit(title='基线', url='https://mp.weixin.qq.com/s/baseline',
                    read_status='readable', bucket='selected', follow_account='biz:fixture01')
    new = own.model_copy(update={'title':'新文', 'url':'https://mp.weixin.qq.com/s/new'})
    hits = [own]
    revoke_during_search = False

    async def search(_query, *, publisher_id, short_links=None):
        assert publisher_id == 'fixture01'
        if revoke_during_search:
            monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
        return WeChatResults(items=hits)

    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    def tick():
        now = store.list('kept')[0]['due']
        follow_runner.run_due(store, task_store=None, xhs_enabled=False, clock=lambda: now, owner_active=lambda _: True)
    tick()
    assert len(store.list('kept')[0]['evidence']) == 1 and not store.inbox('kept', False)
    hits.append(new)
    tick()
    tick()
    assert [row['url'] for row in store.inbox('kept', False)] == [new.url]
    assert not store.list('removed') and not store.inbox('removed', False)
    revoke_during_search = True
    hits.append(own.model_copy(update={'url':'https://mp.weixin.qq.com/s/revoked'}))
    tick()
    assert not store.list('kept')[0]['enabled'] and len(store.list('kept')[0]['evidence']) == 2


@pytest.mark.asyncio
async def test_reclassified_publisher_is_excluded_only_for_selected_invitations(monkeypatch):
    from baoyan.modules.information_search import follow_runner
    from baoyan.web_sources import WebError

    criteria = {'name':'fixture', 'publisher_id':'fixture01'}
    selected = {'platform':'wechat', 'criteria':dict(criteria, selected_only=True)}
    hit = WeChatHit(title='通知', url='https://mp.weixin.qq.com/s/sample', read_status='readable',
                    bucket='university', follow_account='biz:fixture01')
    calls = []
    async def search(_query, *, publisher_id, short_links=None):
        calls.append(publisher_id)
        return WeChatResults(items=[hit])
    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    with pytest.raises(WebError, match='FOLLOW_TARGET_INVALID'):
        await follow_runner.collect(selected, task_store=None, xhs_enabled=False)
    assert not calls
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    with pytest.raises(WebError, match='FOLLOW_TARGET_INVALID'):
        await follow_runner.collect(selected, task_store=None, xhs_enabled=False)
    hit.bucket = 'selected'
    hit.follow_account = 'biz:other001'
    with pytest.raises(WebError, match='FOLLOW_TARGET_INVALID'):
        await follow_runner.collect(selected, task_store=None, xhs_enabled=False)
    hit.bucket = 'university'
    hit.follow_account = 'biz:fixture01'
    rows, _ = await follow_runner.collect(dict(selected, criteria=criteria), task_store=None, xhs_enabled=False)
    assert [row[2] for row in rows] == [hit.url]
