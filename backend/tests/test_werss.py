import base64
import json
import httpx
import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follows import Store, INTERVAL_SECONDS, LEASE_SECONDS
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.message_sources.werss import WeRSS
from baoyan.web_sources import WebError

BIZ = base64.b64encode(b'12345678').decode()
MP = 'MP_WXS_12345678'
URL = 'https://mp.weixin.qq.com/s/sample'

@pytest.fixture
def upstream(monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_URL', 'http://private.test/api/v1/wx')
    monkeypatch.setenv('BAOYAN_WERSS_TOKEN', 'private-token')
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.delenv('MODEL_API_KEY', raising=False)
    state = {'fail': False, 'calls': [], 'articles': [{'mp_id': MP, 'title': '招生', 'url': URL, 'description': '通知'}]}
    def handle(request):
        state['calls'].append(request)
        assert request.url.host == 'private.test'
        assert request.headers['Authorization'] == 'Bearer private-token'
        if state['fail']:
            return httpx.Response(503)
        path = request.url.path.removeprefix('/api/v1/wx')
        if path.startswith('/mps/search/'):
            data = {'list': [{'fakeid': BIZ, 'nickname': '招生办', 'signature': '简介', 'round_head_img': 'http://evil.test'}]}
        elif path == '/articles':
            data = {'list': state['articles']}
        elif path == '/mps/by_article':
            data = {'mp_info': {'biz': BIZ, 'mp_name': '招生办'}}
        elif path == '/mps' and request.method == 'POST':
            body = json.loads(request.content)
            assert 'avatar' not in body
            assert body['mp_id'] == BIZ
            data = {'id': MP, 'faker_id': BIZ}
        elif path == '/mps/' + MP:
            data = {'faker_id': BIZ, 'mp_name': '招生办'}
        elif path == '/mps/update/' + MP:
            data = {'list': []}
        else:
            pytest.fail(str(request.url))
        return httpx.Response(200, json={'code': 0, 'data': data})
    original = httpx.Client
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    return state


def test_contract_discovery_tickets_owner_and_restart(tmp_path, upstream):
    path = tmp_path / 'f.db'
    app = FastAPI()
    app.include_router(create_router(Store(path), None, lambda user=Header(...): user))
    with TestClient(app) as client:
        result = client.post('/wechat-provider/discover', json={'query': '招生'}, headers={'user': 'a'})
        assert result.status_code == 200, result.text
        data = result.json()
        assert data['warning'] == 'MODEL_NOT_CONFIGURED'
        candidate = data['candidates'][0]
        assert set(candidate) == {'id','label','description','article_url','article_title'}
        body = {'candidate_id': candidate['id']}
        assert client.post('/wechat-provider/confirm', json=body, headers={'user': 'b'}).status_code == 404
        created = client.post('/wechat-provider/confirm', json=body, headers={'user': 'a'})
        assert created.status_code == 200, created.text
        assert client.post('/wechat-provider/confirm', json=body, headers={'user': 'a'}).json() == created.json()
    row, = Store(path).list('a')
    assert row['enabled'] and not row['baseline_only'] and row['updates_available']
    assert Store(path).list('b') == []
    assert WeRSS().discover(URL)[0]['biz'] == BIZ
    with pytest.raises(WebError):
        WeRSS().discover('https://evil.test/s/sample')


def test_worker_repeat_failure_recovery_and_lease_restart(tmp_path, upstream, monkeypatch):
    path = tmp_path / 'f.db'
    store = Store(path)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    identifier = store.add('a','wechat','werss:'+BIZ,'招生办',{'werss_biz':BIZ,'werss_id':MP},enabled=True)
    stale = store.claim(now=100)
    assert Store(path).claim(now=100+LEASE_SECONDS-1) is None
    run_due(Store(path), task_store=None, xhs_enabled=False, clock=lambda: 100+LEASE_SECONDS, owner_active=lambda _: True)
    assert len(Store(path).list('a')[0]['evidence']) == 1
    # Expired lease cannot overwrite latest completed result.
    store.finish(stale, [('bad','bad',URL,'bad')],None,now=999)
    assert len(store.list('a')[0]['evidence']) == 1
    upstream['fail'] = True
    now = 100 + LEASE_SECONDS + INTERVAL_SECONDS
    run_due(Store(path),task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=lambda _:True)
    assert store.list('a')[0]['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    upstream['fail'] = False
    upstream['articles'].append({'mp_id':MP,'title':'新公告','url':'https://mp.weixin.qq.com/s/new','description':'新'})
    run_due(Store(path),task_store=None,xhs_enabled=False,clock=lambda:now+INTERVAL_SECONDS,owner_active=lambda _:True)
    row, = store.list('a')
    assert row['error'] is None and row['due'] is not None and len(row['evidence']) == 2
    assert store.list('b') == []


def test_upstream_application_errors_never_success(upstream, monkeypatch):
    upstream['fail'] = True
    with pytest.raises(WebError) as error:
        WeRSS().discover('招生')
    assert error.value.code == 'WERSS_UNAVAILABLE'

def test_real_upstream_auth_error_envelope(upstream, monkeypatch):
    original = httpx.Client
    def auth(request):
        return httpx.Response(201,json={'detail':{'code':50001,'message':'搜索公众号失败,请重新扫码授权。','data':None}})
    # Use the original class behind fixture replacement via a dedicated subclass.
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(auth), **kw))
    with pytest.raises(WebError) as error:
        WeRSS().discover('天津大学')
    assert error.value.code == 'WERSS_AUTH_REQUIRED'

def test_provider_upgrade_retains_identity_history_and_pause(tmp_path, upstream):
    store = Store(tmp_path / 'f.db')
    old = store.add('a', 'wechat', 'biz:' + BIZ, 'old', {'publisher_id': BIZ, 'name': 'old'},
                    seed=('key','history',URL,'excerpt'))
    assert store.add_provider('a', BIZ, 'new', MP) == old
    row, = store.list('a')
    assert not row['enabled'] and row['due'] is None and len(row['evidence']) == 1
    assert not row['baseline_only']
    store.toggle('a', old, True)
    lease = store.claim(now=9999999999)
    assert store.add_provider('a',BIZ,'new',MP) == old
    assert store.claim(now=9999999999) is None
    assert store.add_provider('b',BIZ,'new',MP) != old
    assert len(store.list('a')) == 1

def test_access_key_pair_preferred_over_expiring_token(upstream, monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_ACCESS_KEY', 'WKfixture')
    monkeypatch.setenv('BAOYAN_WERSS_SECRET_KEY', 'secret')
    def handle(request):
        assert request.headers['Authorization'] == 'AK-SK WKfixture:secret'
        return httpx.Response(200,json={'code':0,'data':{'list':[]}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    assert WeRSS().request('GET','/articles') == {'list':[]}

def test_refresh_failure_still_delivers_persisted_articles(upstream, monkeypatch):
    def handle(request):
        if '/mps/update/' in request.url.path:
            assert request.url.params['end_page'] == '1'
            return httpx.Response(200,json={'code':50002,'message':'Cookie expired'})
        return httpx.Response(200,json={'code':0,'data':{'list':upstream['articles']}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    articles, error = WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
    assert error == 'WERSS_AUTH_REQUIRED' and articles[0][2] == URL

def test_upgrade_retains_verified_short_link_identity(tmp_path, upstream, monkeypatch):
    store = Store(tmp_path / 'f.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    key = json.dumps([BIZ, '123', '1'])
    identifier = store.add('a','wechat','biz:'+BIZ,'old',{'publisher_id':BIZ,'name':'old'},
                           enabled=True,seed=(key,'original',URL,'original'),seed_publisher=BIZ)
    assert store.add_provider('a',BIZ,'new',MP) == identifier
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    with store.database() as db:
        rows = db.execute('SELECT source_key FROM follow_evidence WHERE follow_id=?',(identifier,)).fetchall()
    assert [r['source_key'] for r in rows] == [key]

def test_provider_rejects_explicit_conflicting_article_publisher(upstream):
    upstream['articles'].append({'mp_id':MP,'title':'wrong publisher',
        'url':'https://mp.weixin.qq.com/s?__biz=OTk5OTk5OTk=&mid=123&idx=1'})
    articles, error = WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
    assert error is None and len(articles) == 1 and articles[0][2] == URL
