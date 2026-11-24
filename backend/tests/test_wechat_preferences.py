import asyncio
import json

import pytest

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.model_api import ModelError
from baoyan.modules.information_search import wechat_preferences as prefs
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources.api import create_router as create_messages
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


def test_feedback_changes_next_search_and_account_suggestions(tmp_path, monkeypatch):
    store = Store(tmp_path / 'information-follows.sqlite3')
    app = FastAPI()
    def owner(user: str = Header()):
        return user
    app.include_router(create_router(store, None, owner))
    message_dir = tmp_path / 'custom-messages'
    message_dir.mkdir()
    app.include_router(create_messages(message_dir / 'messages.sqlite3', owner, follow_path=store.path))
    target = 'biz:camp/us01'
    def hit(title, key):
        return WeChatHit(title=title, url='https://mp.weixin.qq.com/s/' + key, publisher='示例学院',
                         read_status='readable', bucket='selected', follow_account=target)
    candidates = [hit('招生季活动回顾', 'old'), hit('招生报名延期', 'new')]
    queries = []
    async def search(query):
        queries.append(query)
        return WeChatResults(items=candidates.copy())
    monkeypatch.setattr('baoyan.modules.message_sources.api.search_wechat', search)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only')
    ratings = []
    async def completion(config, instructions, samples, schema, **kwargs):
        ratings.append(samples[0]['rating'])
        if samples[0]['rating'] == 'less':
            return prefs.Profile(prefer=['报名'], reduce=['回顾']), {}, 'simulated'
        return prefs.Profile(prefer=['回顾']), {}, 'simulated'
    monkeypatch.setattr(prefs, 'json_completion', completion)
    user = {'user':'alice'}
    bob = {'user':'bob'}
    with store.database() as db:
        article = db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                                VALUES(?,?,?,?,?,?,1) RETURNING id""", ('alice','old','示例学院',
                                candidates[0].title,candidates[0].url,'回顾')).fetchone()[0]
    with TestClient(app) as client:
        route = f'/wechat-inbox/{article}/rating'
        assert client.put(route, headers=bob, json={'rating':'less'}).status_code == 404
        assert client.put(route, headers=user, json={'rating':'less'}).status_code == 204
        route_search = '/web-api/information-messages/wechat/search'
        def request_search(headers, query='招生'):
            result = client.post(route_search, headers=headers, json={'query':query})
            assert result.status_code == 200, result.text
            return [item['title'] for item in result.json()['items']]
        assert request_search(user)[0] == candidates[1].title
        assert queries[-1] == '招生 报名'
        assert request_search(bob)[0] == candidates[0].title
        assert queries[-1] == '招生'
        assert request_search(user,'活动回顾')[0] == candidates[0].title
        assert queries[-1] == '活动回顾'
        assert client.put(route, headers=user, json={'rating':'helpful'}).status_code == 204
        assert request_search(user)[0] == candidates[0].title
        assert queries[-1] == '招生 回顾'
        assert ratings == ['less','helpful']
        assert len(client.get('/wechat-suggestions',headers=user).json()) == 1
        assert client.delete('/wechat-suggestions',params={'target':target},headers=user).status_code == 204
        request_search(user)
        assert client.get('/wechat-suggestions',headers=user).json() == []
        assert len(client.get('/wechat-suggestions',headers=bob).json()) == 1
        manual = client.get('/wechat-account-search',params={'q':'示例'},headers=user).json()
        assert manual[0]['target'] == target
        monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["camp/us01"]')
        monkeypatch.setattr('baoyan.modules.information_search.follow_api.read_article',
                            lambda url, **kwargs: dict(publisher_id='camp/us01', publisher_alias='', publisher='示例学院',
                                                      url=url, title=candidates[0].title,text='推免'))
        payload={'url':manual[0]['url'],'expected_target':target}
        assert client.post('/wechat-article-follows',headers=user,json=payload).status_code == 200
        assert client.get('/wechat-feeds',headers=user).json()[0]['target'] == target
        assert client.get('/wechat-feeds',headers=bob).json() == []
        async def fail(*args, **kwargs):
            raise ModelError('MODEL_UNAVAILABLE')
        monkeypatch.setattr(prefs,'json_completion',fail)
        assert client.put(route, headers=user, json={'rating':'neutral'}).status_code == 204
        assert asyncio.run(prefs.refresh(store,'alice')).prefer == ['回顾']



def test_inflight_model_cannot_replace_newer_feedback(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.sqlite3')
    with store.database() as db:
        article = db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                                VALUES('alice','one','学院','标题','url','摘要',1) RETURNING id""").fetchone()[0]
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only')
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def complete(config, instructions, samples, schema, **kwargs):
            calls.append(samples[0]['rating'])
            started.set()
            await release.wait()
            return prefs.Profile(prefer=[samples[0]['rating']]), {}, 'simulated'
        monkeypatch.setattr(prefs, 'json_completion', complete)
        prefs.rate(store, 'alice', article, 'less')
        first = asyncio.create_task(prefs.refresh(store, 'alice'))
        await started.wait()
        prefs.rate(store, 'alice', article, 'helpful')
        assert await prefs.refresh(store, 'alice') == prefs.Profile()
        release.set()
        assert await first == prefs.Profile()
        assert (await prefs.refresh(store, 'alice')).prefer == ['helpful']
        assert (await prefs.refresh(store, 'alice')).prefer == ['helpful']
        assert calls == ['less', 'helpful']
    asyncio.run(scenario())


def test_suppressed_articles_remain_seen_when_preferences_change(tmp_path, monkeypatch):
    from baoyan.modules.information_search import follow_runner
    from baoyan.modules.information_search.follows import INTERVAL_SECONDS

    store = Store(tmp_path / 'follow.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 1)
    publisher = 'fixture01'
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    store.add('alice', 'wechat', 'biz:' + publisher, '示例', {
        'name': '示例', 'publisher_id': publisher, 'selected_only': True}, enabled=True)
    profile = prefs.Profile(reduce=['回顾'])
    async def refresh(*args):
        return profile
    queries = []
    batch = []
    async def search(query, *, publisher_id, short_links):
        assert publisher_id == publisher
        queries.append(query)
        return WeChatResults(items=batch.copy())
    def article(key, title, identity=publisher):
        return WeChatHit(title=title, url='https://mp.weixin.qq.com/s/' + key,
                         follow_account='biz:' + identity, read_status='readable', bucket='selected')
    monkeypatch.setattr(follow_runner.preferences, 'refresh', refresh)
    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    def tick(day):
        follow_runner.run_due(store, task_store=None, xhs_enabled=False, clock=lambda:1 + day * INTERVAL_SECONDS,
                              owner_active=lambda _:True)
    batch.append(article('old','历史回顾'))
    tick(0)
    batch.append(article('muted','新回顾'))
    tick(1)
    assert not store.inbox('alice', False)
    profile = prefs.Profile(prefer=['回顾'])
    batch.append(article('new','今天的回顾'))
    tick(2)
    tick(3)
    assert queries[-1].endswith('回顾')
    assert [r['title'] for r in store.inbox('alice', False)] == ['今天的回顾']
    profile = prefs.Profile(reduce=['回顾'])
    batch.append(article('wrong','错来源的回顾','another01'))
    tick(4)
    assert store.list('alice')[0]['error'] == 'FOLLOW_TARGET_INVALID'
    assert len(store.inbox('alice', False)) == 1


def test_verified_publisher_query_precedes_learned_topics():
    profile = prefs.Profile(prefer=['报名'])
    def hit(source, account, title, bucket):
        return WeChatHit(publisher=source, follow_account=account, title=title, bucket=bucket,
                         read_status='readable', url='https://mp.weixin.qq.com/s/article')
    wanted = hit('甲学院','biz:AbCd1234','今日简讯','university')
    other = hit('乙学院招生办','biz:abcd1234','招生报名延期','selected')
    unverified = hit('甲学院','biz:AbCd1234','报名','unverified')
    candidates = [unverified, other, wanted]
    for query in ('甲学院', '甲学院 招生', 'AbCd1234', 'biz:AbCd1234'):
        assert sorted(candidates, key=lambda article: profile.relevance(article, query), reverse=True)[0] is wanted
    assert max(candidates, key=lambda article: profile.relevance(article, 'biz:abcd1234')) is other


@pytest.mark.parametrize('latest_old', [False, True])
def test_alias_consolidation_preserves_latest_owner_feedback(tmp_path, latest_old):
    store = Store(tmp_path / 'follows.db')
    store.add('alice','wechat','source','account',{},enabled=True)
    url = 'https://mp.weixin.qq.com/s/oldShort'
    old, canonical = json.dumps('/s/oldShort'), json.dumps(['verified01','12','1'])
    order = [canonical,old] if latest_old else [old,canonical]
    for owner in ('alice','bob'):
        for key,rating in zip(order, ('helpful','less')):
            with store.database() as db:
                article = db.execute('''INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                    VALUES(?,?,?,?,?,?,1) RETURNING id''',(owner,key,'account','article',url,'')).fetchone()[0]
            assert prefs.rate(store, owner, article, rating)
    store.finish(store.claim(now=2**40), [(canonical,'article',url,'')], None, now=2**40)
    with store.database() as db:
        rows = db.execute('''SELECT owner,source_key,rating FROM wechat_inbox JOIN wechat_ratings
            ON wechat_inbox.id=wechat_ratings.article ORDER BY owner''').fetchall()
        assert [tuple(row) for row in rows if row['owner']=='alice'] == [('alice',canonical,'less')]
        assert len([row for row in rows if row['owner']=='bob']) == 2
