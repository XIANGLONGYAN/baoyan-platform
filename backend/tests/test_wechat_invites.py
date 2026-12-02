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
    recurring = {'enabled': True, 'recurring': True}
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    assert client.patch(toggle_url, headers={'user': 'one'}, json=recurring).status_code == 409
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    assert client.patch(toggle_url, headers={'user': 'one'}, json=recurring).status_code == 204
    batch = store.claim_daily_wechat(now=1796184000)
    assert batch['follows'][0]['id'] == target['id']
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': False}).status_code == 204
    assert store.claim(now=2**32) is None
    assert client.patch(toggle_url, headers={'user': 'one'}, json={'enabled': True}).status_code == 204
    # A plain re-enable after revocation remains one-check, not a new grant.
    assert store.claim(now=2**32)['id'] == target['id']
    assert client.delete(toggle_url, headers={'user': 'one'}).status_code == 204
    invites.prepare('one', [first])
    assert not first.wechat_invitation.subscribed
    assert client.post(url, headers={'user': 'one'}).status_code == 204
    assert len(store.list('one')) == 1

def test_duplicate_article_supplies_original_for_invited_publisher(tmp_path, monkeypatch):
    from baoyan.modules.information_search import follow_runner
    from baoyan.modules.message_sources import wechat_search

    store = Store(tmp_path/'follow.db')
    invites = Invitations(store,None)
    app = FastAPI()
    app.include_router(invites.router(lambda:'alice'))
    app.include_router(follow_api.create_router(store,None,lambda:'alice'))
    client = TestClient(app)
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["fixture01"]')
    short = 'https://mp.weixin.qq.com/s/verified'
    long = 'https://mp.weixin.qq.com/s?__biz=fixture01&mid=7&idx=1'
    with store.database() as db:
        db.execute("INSERT INTO wechat_invitations VALUES('alice','offer','biz:fixture01','旧名称')")
    assert client.post('/wechat-source-invitations/offer/confirm').status_code == 204
    original, = store.list('alice')
    with store.database() as db:
        criteria, = db.execute('SELECT criteria FROM follows WHERE id=?',(original['id'],)).fetchone()
    def download(url,*args,**kwargs):
        assert url == short
        pages.append(url)
        return url,'text/html',b'<head><script>var biz = "fixture01";\nvar mid = "7";\nvar idx = "1";</script></head><h1 id="activity-name">seed</h1><a id="js_name">verified</a><div id="js_content">body</div>'
    pages = []
    monkeypatch.setattr(wechat_search.wechat,'download',download)
    def submit():
        res=client.post('/wechat-article-follows',json={'url':short})
        assert res.is_success and res.json()['id']==original['id']
    submit()
    submit()
    row, = store.list('alice')
    assert len(row['evidence'])==1 and row['evidence'][0]['url']==short
    assert (row['enabled'],row['due'],row['label'],row['baseline_ready'])==(False,None,original['label'],False)
    assert not store.list('bob')
    assert client.patch('/follows/'+row['id'],json={'enabled':True}).status_code==204
    async def search(self,query):
        return [{'title':'index','url':long}]
    monkeypatch.setattr(wechat_search.NativeWeb,'search',search)
    follow_runner.run_due(store,task_store=None,xhs_enabled=False,clock=lambda:2**32,owner_active=lambda _:True)
    assert pages==[short,short,short]
    submit()
    row, = store.list('alice')
    assert row['baseline_ready'] and row['enabled'] and row['due'] is None and len(row['evidence'])==1
    with store.database() as db:
        assert db.execute('SELECT criteria FROM follows WHERE id=?',(row['id'],)).fetchone()[0]==criteria


def test_duplicate_seed_prefers_verified_short_url_without_resetting_original_evidence(tmp_path):
    store = Store(tmp_path/'follow.db')
    long = 'https://mp.weixin.qq.com/s?__biz=fixture01&mid=7&idx=1'
    short = 'https://mp.weixin.qq.com/s/verified'
    key = '["fixture01", "7", "1"]'
    def save(url, title):
        return store.add('alice','wechat','biz:fixture01','Original',{'publisher_id':'fixture01'},
                         seed=(key,title,url,'body'))
    identifier = save(long, 'Original')
    assert save(short,'Changed') == save(long,'Changed') == identifier
    row, = store.list('alice')
    article, = row['evidence']
    assert article['title'] == 'Original' and article['url'] == short
    assert not row['enabled'] and row['due'] is None and not row['baseline_ready']


def test_newly_verified_tuple_preserves_completed_short_key_baseline(tmp_path):
    store = Store(tmp_path/'completed.db')
    url = 'https://mp.weixin.qq.com/s/fixture'
    args = ('alice','wechat','biz:fixture01','Original',{'publisher_id':'fixture01'})
    identifier = store.add(*args, enabled=True)
    store.finish(store.claim(now=2**32), [('"/s/fixture"','Original',url,'body')], None, now=2**32)
    assert store.add(*args, enabled=True, seed=('["fixture01", "7", "1"]','Article',url,'body')) == identifier
    row, = Store(store.path).list('alice')
    assert row['baseline_ready'] and row['due'] is None and len(row['evidence']) == 1
    assert store.claim(now=2**32 + 86400) is None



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
    completed, = store.list('kept')
    assert completed['baseline_ready'] and completed['due'] is None
    assert [row['url'] for row in completed['evidence']] == [own.url]
    assert not store.list('removed') and store.claim(now=2**32) is None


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
