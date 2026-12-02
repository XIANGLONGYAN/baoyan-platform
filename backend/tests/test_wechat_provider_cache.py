import time
import httpx
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_provider_api import create_router
from baoyan.modules.message_sources.werss import WeRSS
from baoyan.web_sources import WebError

BIZ = 'MTIzNDU2Nzg='

def test_cache_persists_and_renews_private_tickets(tmp_path, monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_URL', 'http://private.test')
    monkeypatch.setenv('BAOYAN_WERSS_TOKEN', 'test')
    calls = []
    def discover(self, query):
        calls.append(query)
        return [self.candidate(BIZ, 'Publisher', title='Already delivered', url='https://mp.weixin.qq.com/s/sample')]
    monkeypatch.setattr(WeRSS, 'discover', discover)
    path = tmp_path / 'f.db'
    store = Store(path)
    def client_for(store):
        app = FastAPI()
        app.include_router(create_router(store, lambda user=Header(...): user))
        return TestClient(app)
    def search(client, owner='alice', query='Publisher'):
        return client.post('/wechat-provider/discover', json={'query':query}, headers={'user':owner})
    with client_for(store) as client:
        first = search(client).json()['candidates'][0]
    from baoyan.modules.information_search.wechat_preferences import PersonalStore
    with PersonalStore(path).database():
        pass
    with store.database() as db:
        db.execute("INSERT INTO follow_source_cooldowns VALUES ('werss',?)", (int(time.time())+3600,))
        # Existing delivered article is unrelated to the independent search cache.
        db.execute('''INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
            VALUES (?,?,?,?,?,?,?,?)''', ('alice','delivered','biz:'+BIZ,'Publisher','Already delivered',first['article_url'],'',int(time.time())))
    with client_for(Store(path)) as client:
        hit = search(client, query='  Ｐｕｂｌｉｓｈｅｒ  ')
        assert hit.status_code == 200, hit.text
        second = hit.json()['candidates'][0]
        assert second['article_title'] == 'Already delivered'
        assert second['id'] != first['id']
        assert client.post('/wechat-provider/confirm',json={'candidate_id':second['id']},headers={'user':'bob'}).status_code==404
        assert client.post('/wechat-provider/confirm',json={'candidate_id':second['id']},headers={'user':'alice'}).json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert search(client, 'bob').json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert search(client, query='Other').json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert calls == ['Publisher']
        with store.database() as db:
            db.execute('UPDATE wechat_active_search_cache SET expires=0')
        assert search(client).json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert calls == ['Publisher']
        with store.database() as db:
            db.execute('DELETE FROM follow_source_cooldowns')
        assert search(client).status_code == 200
        assert calls == ['Publisher','Publisher']


def test_new_limit_persists_and_prevents_later_remote_or_model(tmp_path, monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_URL','http://private.test')
    monkeypatch.setenv('BAOYAN_WERSS_TOKEN','test')
    calls = []
    def request(self,*args,**kwargs):
        calls.append(args)
        raise WebError('WERSS_RATE_LIMITED')
    monkeypatch.setattr(WeRSS, 'request', request)
    store = Store(tmp_path/'f.db')
    app = FastAPI()
    app.include_router(create_router(store,lambda:'alice'))
    with TestClient(app) as client:
        for query in ('one','two'):
            result=client.post('/wechat-provider/discover',json={'query':query})
            assert result.status_code==503
            assert result.json()['detail']['code']=='WERSS_RATE_LIMITED'
    assert len(calls)==1
    assert store.werss_cooldown_until(int(time.time()))>int(time.time())


def test_guard_checked_before_each_http_request(monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_URL','http://private.test')
    monkeypatch.setenv('BAOYAN_WERSS_TOKEN','test')
    provider=WeRSS()
    def blocked():
        raise WebError('WERSS_RATE_LIMITED')
    provider.before_request=blocked
    def no_http(**kwargs):
        raise AssertionError('HTTP must not start')
    monkeypatch.setattr(httpx,'Client',no_http)
    import pytest
    with pytest.raises(WebError,match='WERSS_RATE_LIMITED'):
        provider.discover('publisher')


def test_message_search_cached_during_cooldown_before_learning(tmp_path, monkeypatch):
    from baoyan.modules.message_sources import api
    from baoyan.modules.message_sources.wechat_search import WeChatResults, WeChatHit
    from baoyan.modules.information_search import wechat_preferences as preferences
    calls=[]
    async def learning(*args):
        calls.append('learning')
        return preferences.Profile()
    async def search(query):
        calls.append(query)
        return WeChatResults(items=[WeChatHit(title='Already delivered',url='https://mp.weixin.qq.com/s/sample')])
    monkeypatch.setattr(preferences,'refresh',learning)
    monkeypatch.setattr(api,'search_wechat',search)
    follows=tmp_path/'f.db'
    store=Store(follows)
    app=FastAPI()
    app.include_router(api.create_router(tmp_path/'inbox.db',lambda user=Header(...):user,follow_path=follows))
    with TestClient(app) as client:
        first=client.post('/web-api/information-messages/wechat/search',json={'query':'article'},headers={'user':'alice'})
        assert first.status_code==200,first.text
        with store.database() as db:
            db.execute("INSERT INTO follow_source_cooldowns VALUES ('werss',?)",(int(time.time())+3600,))
        cached=client.post('/web-api/information-messages/wechat/search',json={'query':'article'},headers={'user':'alice'})
        assert cached.json()==first.json()
        for owner,query in [('bob','article'),('alice','different')]:
            blocked=client.post('/web-api/information-messages/wechat/search',json={'query':query},headers={'user':owner})
            assert blocked.status_code==503
            assert blocked.json()['detail']['code']=='WERSS_RATE_LIMITED'
    assert calls==['learning','article']


def test_active_search_keeps_previously_delivered_and_read_article(tmp_path, monkeypatch):
    from baoyan.modules.message_sources import api
    from baoyan.modules.message_sources.wechat_search import WeChatResults, WeChatHit
    from baoyan.modules.information_search import wechat_preferences as preferences
    import json

    url = 'https://mp.weixin.qq.com/s/sample'
    store = Store(tmp_path / 'f.db')
    with store.database() as db:
        identifier = db.execute('''INSERT INTO wechat_inbox
            (owner,source_key,label,title,url,excerpt,found,is_read)
            VALUES(?,?,?,?,?,?,?,?) RETURNING id''',
            ('alice', json.dumps('/s/sample'), 'Publisher', 'Old article', url, 'Old', 1, 1)).fetchone()[0]

    async def learning(*args):
        return preferences.Profile()

    calls = []
    async def search(query):
        calls.append(query)
        return WeChatResults(items=[WeChatHit(title='Old article', url=url)])

    monkeypatch.setattr(preferences, 'refresh', learning)
    monkeypatch.setattr(api, 'search_wechat', search)
    app = FastAPI()
    app.include_router(api.create_router(tmp_path / 'inbox.db', lambda user=Header(...): user,
                                        follow_path=store.path))
    with TestClient(app) as client:
        response = client.post('/web-api/information-messages/wechat/search',
                               json={'query': 'old article'}, headers={'user': 'alice'})
        assert response.status_code == 200, response.text
        assert [item['url'] for item in response.json()['items']] == [url]
    assert calls == ['old article']
    with store.database() as db:
        assert [tuple(row) for row in db.execute(
            'SELECT id,owner,url,is_read FROM wechat_inbox')] == [(identifier, 'alice', url, 1)]


def test_search_lease_coalesces_and_releases_failure(tmp_path):
    from baoyan.modules.information_search import wechat_search_cache as cache
    import pytest
    store=Store(tmp_path/'f.db')
    with cache.lease(store,'alice','article','Q'):
        with pytest.raises(WebError,match='FOLLOW_SOURCE_BUSY'):
            with cache.lease(Store(store.path),'alice','article','q'):
                pass
        with cache.lease(store,'bob','article','Q'):
            pass
    with pytest.raises(RuntimeError):
        with cache.lease(store,'alice','article','Q'):
            raise RuntimeError()
    with cache.lease(store,'alice','article','Q'):
        pass


def test_lookup_cache_and_cooldown_miss(tmp_path, monkeypatch):
    from baoyan.modules.information_search import follow_api
    from baoyan.modules.message_sources.wechat_search import WeChatResults, WeChatHit
    calls=[]
    hit=WeChatHit(title='Long article title',publisher='Publisher',url='https://mp.weixin.qq.com/s/sample',read_status='readable')
    hit._publisher_id='publisher01'
    hit._article_key=('publisher01','1','1')
    async def search(*args,**kwargs):
        calls.append(args)
        return WeChatResults(items=[hit])
    monkeypatch.setattr(follow_api,'search_wechat',search)
    store=Store(tmp_path/'f.db')
    app=FastAPI()
    app.include_router(follow_api.create_router(store,None,lambda user=Header(...):user))
    with TestClient(app) as client:
        def query(owner='alice',q='Long article title'):
            return client.post('/wechat-account-lookup',json={'query':q,'mode':'article'},headers={'user':owner})
        first=query()
        assert first.status_code==200 and first.json()
        with store.database() as db:
            db.execute("INSERT INTO follow_source_cooldowns VALUES ('werss',?)",(int(time.time())+3600,))
        assert query().json()==first.json()
        assert query('bob').json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert query(q='other title').json()['detail']['code']=='WERSS_RATE_LIMITED'
    assert len(calls)==1


def test_article_follow_rejects_cooldown_without_read(tmp_path, monkeypatch):
    from baoyan.modules.information_search import follow_api
    store=Store(tmp_path/'f.db')
    def no_read(*args,**kwargs):
        raise AssertionError('No remote read during cooldown')
    monkeypatch.setattr(follow_api,'read_article',no_read)
    until=int(time.time())+3600
    with store.database() as db:
        db.execute("INSERT INTO follow_source_cooldowns VALUES ('werss',?)",(until,))
    app=FastAPI()
    app.include_router(follow_api.create_router(store,None,lambda:'alice'))
    with TestClient(app) as client:
        result=client.post('/wechat-article-follows',json={'url':'https://mp.weixin.qq.com/s/sample'})
        assert result.status_code==503,result.text
        assert result.json()['detail']['code']=='WERSS_RATE_LIMITED'
    assert store.werss_cooldown_until(int(time.time()))==until


def test_article_follow_remote_limit_persists(tmp_path, monkeypatch):
    from baoyan.modules.information_search import follow_api
    store=Store(tmp_path/'f.db')
    calls=[]
    def read(*args,**kwargs):
        calls.append(args)
        raise WebError('WERSS_RATE_LIMITED')
    monkeypatch.setattr(follow_api,'read_article',read)
    app=FastAPI()
    app.include_router(follow_api.create_router(store,None,lambda:'alice'))
    with TestClient(app) as client:
        for unused in range(2):
            result=client.post('/wechat-article-follows',json={'url':'https://mp.weixin.qq.com/s/sample'})
            assert result.status_code==503,result.text
    assert len(calls)==1


import pytest

@pytest.mark.parametrize('endpoint',['messages','lookup'])
def test_active_search_real_limit_persists(tmp_path, monkeypatch, endpoint):
    from baoyan.modules.information_search import follow_api,wechat_preferences
    from baoyan.modules.message_sources import api
    store=Store(tmp_path/'f.db')
    calls=[]
    async def search(*args,**kwargs):
        calls.append(args)
        raise WebError('WERSS_RATE_LIMITED')
    async def profile(*args):
        return wechat_preferences.Profile()
    monkeypatch.setattr(wechat_preferences,'refresh',profile)
    app=FastAPI()
    if endpoint=='messages':
        monkeypatch.setattr(api,'search_wechat',search)
        app.include_router(api.create_router(tmp_path/'inbox.db',lambda:'alice',follow_path=store.path))
        route='/web-api/information-messages/wechat/search'
        body={'query':'query'}
    else:
        monkeypatch.setattr(follow_api,'search_wechat',search)
        app.include_router(follow_api.create_router(store,None,lambda:'alice'))
        route='/wechat-account-lookup'
        body={'query':'query','mode':'article'}
    with TestClient(app) as client:
        for unused in range(2):
            result=client.post(route,json=body)
            assert result.status_code==503,result.text
            assert result.json()['detail']['code']=='WERSS_RATE_LIMITED'
    assert len(calls)==1
