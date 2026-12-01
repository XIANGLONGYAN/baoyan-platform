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
    assert row['baseline_only'] and not row['recurring_enabled']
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

def test_werss_poll_interval_and_old_daily_due_migration(tmp_path, upstream, monkeypatch):
    from baoyan.modules.information_search.follows import check_interval
    monkeypatch.setenv('BAOYAN_WERSS_POLL_SECONDS', '600')
    assert check_interval({'werss_biz':BIZ}) == 600
    assert check_interval({'account':'tju_yz'}) == INTERVAL_SECONDS
    store = Store(tmp_path / 'poll.db')
    identifier = store.add_provider('a',BIZ,'publisher',MP)
    with store.database() as db:
        db.execute('UPDATE follows SET due=100 WHERE id=?',(identifier,))
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    row, = store.list('a')
    assert row['due'] == 700 and row['check_interval_seconds'] == 600
    # Migrate already persisted daily due values without disabling the source.
    with store.database() as db:
        db.execute('UPDATE follows SET due=?,last_checked=100 WHERE id=?',(100+INTERVAL_SECONDS,identifier))
    upstream['fail'] = True
    run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:700,owner_active=lambda _:True)
    assert store.list('a')[0]['due'] == 1300
    upstream['fail'] = False
    run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:1300,owner_active=lambda _:True)
    assert store.list('a')[0]['error'] is None
    monkeypatch.setenv('BAOYAN_WERSS_POLL_SECONDS', 'bad')
    assert check_interval({'werss_biz':BIZ}) == 900
    monkeypatch.setenv('BAOYAN_WERSS_POLL_SECONDS', '1')
    assert check_interval({'werss_biz':BIZ}) == 300

def test_rate_limit_is_explicit_and_persisted_content_still_available(upstream, monkeypatch):
    def handle(request):
        if '/mps/update/' in request.url.path:
            return httpx.Response(200,json={'code':50002,'message':'WeChat freq control ret=200013'})
        return httpx.Response(200,json={'code':0,'data':{'list':upstream['articles']}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    articles, error = WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
    assert error == 'WERSS_RATE_LIMITED' and len(articles) == 1

def test_rate_limit_waits_one_hour_without_poll_migration_shortening(tmp_path, upstream, monkeypatch):
    from baoyan.modules.information_search.follows import WERSS_RATE_LIMIT_RETRY_SECONDS
    store = Store(tmp_path / 'backoff.db')
    identifier = store.add_provider('a',BIZ,'publisher',MP)
    with store.database() as db:
        db.execute('UPDATE follows SET due=100 WHERE id=?',(identifier,))
    follow = store.claim(now=100)
    store.finish(follow, [], 'WERSS_RATE_LIMITED',now=100)
    assert store.list('a')[0]['due'] == 100 + WERSS_RATE_LIMIT_RETRY_SECONDS
    assert Store(store.path).claim(now=100+900) is None
    retry = Store(store.path).claim(now=100+WERSS_RATE_LIMIT_RETRY_SECONDS)
    assert retry['id'] == identifier
    store.finish(retry, [], None,now=100+WERSS_RATE_LIMIT_RETRY_SECONDS)
    assert store.list('a')[0]['due'] == 100+WERSS_RATE_LIMIT_RETRY_SECONDS+900


def test_shared_werss_cooldown_blocks_other_owners_and_publishers(tmp_path, upstream, monkeypatch):
    from baoyan.modules.information_search.follows import WERSS_RATE_LIMIT_RETRY_SECONDS
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store = Store(tmp_path / 'shared.db')
    first = store.add_provider('alice',BIZ,'first',MP)
    second = store.add_provider('bob',BIZ,'same publisher',MP)
    other_biz = base64.b64encode(b'87654321').decode()
    third = store.add_provider('alice',other_biz,'other publisher','MP_WXS_87654321')
    with store.database() as db:
        db.execute('UPDATE follows SET due=101')
        db.execute('UPDATE follows SET due=100 WHERE id=?',(first,))
    refreshes = []
    def handle(request):
        if '/mps/update/' in request.url.path:
            refreshes.append(str(request.url))
            return httpx.Response(200,json={'code':50002,'message':'WeChat freq control ret=200013'})
        return httpx.Response(200,json={'code':0,'data':{'list':[]}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    for now in (100,101,1000):
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=lambda _:True)
    assert len(refreshes) == 1
    assert Store(store.path).claim(now=100+WERSS_RATE_LIMIT_RETRY_SECONDS-1) is None
    unrelated = store.add('alice','zhihu','topic','topic',{'query':'topic'},enabled=True)
    other = Store(store.path).claim(now=1000)
    assert other['id'] == unrelated
    store.finish(other, [], None, now=1000)
    public = store.add('bob','wechat','tju_yz','public source',{'account':'tju_yz'},enabled=True)
    public_claim = Store(store.path).claim(now=1000)
    assert public_claim['id'] == public
    store.finish(public_claim, [], None, now=1000)
    assert Store(store.path).claim(now=100+WERSS_RATE_LIMIT_RETRY_SECONDS)['id'] in (first,second,third)


def test_local_refresh_gap_does_not_cool_shared_session(tmp_path, upstream, monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store=Store(tmp_path/'local-gap.db')
    first=store.add_provider('alice',BIZ,'first',MP)
    second=store.add_provider('bob',BIZ,'second',MP)
    with store.database() as db:
        db.execute('UPDATE follows SET due=101')
        db.execute('UPDATE follows SET due=100 WHERE id=?',(first,))
    def handle(request):
        if '/mps/update/' in request.url.path:
            return httpx.Response(200,json={'code':40402,'message':'do not refresh this publisher yet'})
        return httpx.Response(200,json={'code':0,'data':{'list':[]}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client', lambda **kw: httpx._client.Client(transport=httpx.MockTransport(handle), **kw))
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    assert store.list('alice')[0]['error'] == 'FOLLOW_SOURCE_BUSY'
    assert Store(store.path).claim(now=101)['id'] == second


def test_cooldown_failure_preserves_articles_reads_and_recovery_dedup(tmp_path, upstream, monkeypatch):
    from baoyan.modules.information_search.follows import WERSS_RATE_LIMIT_RETRY_SECONDS
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store=Store(tmp_path/'retained.db')
    identifier=store.add_provider('alice',BIZ,'publisher',MP)
    app=FastAPI();app.include_router(create_router(store,None,lambda user=Header(...):user))
    phase={'limited':False}
    def handle(request):
        if '/mps/update/' in request.url.path:
            if phase['limited']:
                return httpx.Response(200,json={'code':50002,'message':'freq control ret=200013'})
            return httpx.Response(200,json={'code':0,'data':{'list':[]}})
        return httpx.Response(200,json={'code':0,'data':{'list':upstream['articles']}})
    monkeypatch.setattr('baoyan.modules.message_sources.werss.httpx.Client',lambda **kw:httpx._client.Client(transport=httpx.MockTransport(handle),**kw))
    with TestClient(app) as client:
        run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
        article,=client.get('/wechat-articles',headers={'user':'alice'}).json()
        assert client.post('/wechat-articles/'+str(article['id'])+'/read',headers={'user':'alice'}).status_code==204
        phase['limited']=True
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:1000,owner_active=lambda _:True)
        assert store.list('alice')[0]['error']=='WERSS_RATE_LIMITED'
        old,=client.get('/wechat-articles',headers={'user':'alice'}).json()
        assert old['id']==article['id'] and old['is_read']==1
        assert Store(store.path).claim(now=1000+900) is None
        phase['limited']=False
        upstream['articles'].append({'mp_id':MP,'title':'new','url':'https://mp.weixin.qq.com/s/new','description':'new'})
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:1000+WERSS_RATE_LIMIT_RETRY_SECONDS,owner_active=lambda _:True)
        rows=client.get('/wechat-articles',headers={'user':'alice'}).json()
        assert len(rows)==2
        assert next(r for r in rows if r['id']==article['id'])['is_read']==1
        assert client.get('/wechat-articles',headers={'user':'bob'}).json()==[]
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:1000+WERSS_RATE_LIMIT_RETRY_SECONDS+900,owner_active=lambda _:True)
        assert len(client.get('/wechat-articles',headers={'user':'alice'}).json())==2
        with store.database() as db:
            assert db.execute('SELECT COUNT(*) FROM follow_evidence WHERE follow_id=?',(identifier,)).fetchone()[0]==2
            assert db.execute('SELECT COUNT(*) FROM wechat_baselines').fetchone()[0]==0


def test_upgrade_seeds_shared_cooldown_from_existing_limited_follow(tmp_path, upstream, monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store = Store(tmp_path / 'upgrade.db')
    first = store.add_provider('alice', BIZ, 'first', MP)
    store.add_provider('bob', BIZ, 'other owner', MP)
    with store.database() as db:
        db.execute("UPDATE follows SET error='WERSS_RATE_LIMITED',due=3700 WHERE id=?", (first,))
        db.execute('DELETE FROM follow_source_cooldowns')
    assert Store(store.path).claim(now=200) is None
    with store.database() as db:
        assert db.execute("SELECT until_time FROM follow_source_cooldowns WHERE source='werss'").fetchone()[0] == 3700
    assert Store(store.path).claim(now=3700) is not None


@pytest.mark.parametrize('failure_phase', ['refresh','refresh_timeout','article_list'])
def test_network_failure_phase_logged_without_private_payload_then_recovers(upstream, monkeypatch, caplog, failure_phase):
    import logging
    from baoyan.modules.message_sources import werss
    caplog.set_level(logging.WARNING,logger=werss.__name__)
    private='private-token-cookie-url'
    state={'failed':True}
    target_phase='refresh' if failure_phase.startswith('refresh') else 'article_list'
    def handle(request):
        is_refresh='/mps/update/' in request.url.path
        phase='refresh' if is_refresh else 'article_list'
        if state['failed'] and phase==target_phase:
            if is_refresh:
                return httpx.Response(200,json={'code':50002,'message':('WeRSS upstream request timeout ' if failure_phase=='refresh_timeout' else 'WeRSS upstream network failure ')+private})
            raise httpx.ReadTimeout(private)
        return httpx.Response(200,json={'code':0,'data':{'list':[] if is_refresh else upstream['articles']}})
    monkeypatch.setattr(werss.httpx,'Client',lambda **kw:httpx._client.Client(transport=httpx.MockTransport(handle),**kw))
    if target_phase=='refresh':
        articles,error=WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
        assert error=='WERSS_UNAVAILABLE' and len(articles)==1
    else:
        with pytest.raises(WebError) as failure:
            WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
        assert failure.value.code=='WERSS_UNAVAILABLE'
    events=[json.loads(r.message) for r in caplog.records if r.name==werss.__name__]
    assert events[-1]=={'event':'werss_request','phase':target_phase,'error_type':('UpstreamTimeout' if failure_phase=='refresh_timeout' else 'UpstreamNetworkError') if target_phase=='refresh' else 'TimeoutException'}
    assert private not in caplog.text
    assert all(set(e)=={'event','phase','error_type'} for e in events)
    state['failed']=False
    articles,error=WeRSS().collect({'werss_biz':BIZ,'werss_id':MP})
    assert error is None and len(articles)==1


def test_provider_combines_explicit_permission_baseline_dedup_and_revocation(tmp_path,upstream,monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'combined.db')
    first=store.add_provider('alice',BIZ,'publisher',MP)
    assert store.add_provider('alice',BIZ,'publisher',MP)==first
    assert store.list('alice')[0]['recurring_enabled']
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    with store.database() as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_delivery_cursors').fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM wechat_inbox').fetchone()[0]==0
    upstream['articles'].append({'mp_id':MP,'title':'new','url':'https://mp.weixin.qq.com/s/new','description':'new'})
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:1000,owner_active=lambda _:True)
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:1900,owner_active=lambda _:True)
    stale=store.claim(now=2800)
    assert stale and store.toggle('alice',first,False)
    store.finish(stale,[('late','late','https://mp.weixin.qq.com/s/late','late')],None,now=2801)
    reopened=Store(store.path)
    with reopened.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE follow_id=?',(first,)).fetchone()
        rows=db.execute('SELECT owner,url FROM wechat_inbox').fetchall()
        assert [(r['owner'],r['url']) for r in rows]==[('alice','https://mp.weixin.qq.com/s/new')]
    assert not reopened.list('alice')[0]['enabled'] and reopened.list('bob')==[]


def test_legacy_provider_permission_migrates_once_without_main_one_check(tmp_path,upstream,monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'legacy-provider.db')
    old=store.add_provider('alice',BIZ,'provider',MP)
    main=store.add('bob','wechat','biz:'+BIZ,'one check',{'publisher_id':BIZ,'name':'publisher'},enabled=True)
    with store.database() as db:
        db.execute('DELETE FROM wechat_delivery_permissions')
        db.execute('DELETE FROM follow_schema_migrations')
    reopened=Store(store.path)
    assert reopened.list('alice')[0]['recurring_enabled']
    assert not reopened.list('bob')[0]['recurring_enabled']
    stale=reopened.claim(now=100)
    # Revoke whichever migrated provider lease was active; another owner's lease cannot write it.
    assert reopened.toggle('alice',old,False)
    if stale and stale['id']==old:
        reopened.finish(stale,[('late','late','https://mp.weixin.qq.com/s/late','late')],None,now=101)
    with Store(store.path).database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE follow_id=?',(old,)).fetchone()
    assert store.add_provider('bob',BIZ,'upgraded',MP)==main
    row=store.list('bob')[0]
    assert row['baseline_only'] and not row['recurring_enabled']


def test_main_one_check_upgrade_then_explicit_recurring_keeps_due(tmp_path,upstream,monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'one-check-recurring.db')
    identifier=store.add('alice','wechat','biz:'+BIZ,'one check',{'publisher_id':BIZ,'name':'publisher'})
    assert store.add_provider('alice',BIZ,'provider',MP)==identifier
    assert not store.list('alice')[0]['recurring_enabled']
    assert store.toggle('alice',identifier,True,recurring=True)
    run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    row=store.list('alice')[0]
    assert row['recurring_enabled'] and row['due']==1000 and not row['baseline_only']
    with store.database() as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_delivery_cursors').fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM wechat_inbox').fetchone()[0]==0
    upstream['articles'].append({'mp_id':MP,'title':'new','url':'https://mp.weixin.qq.com/s/new','description':'new'})
    for now in (1000,1900):
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=lambda _:True)
    assert store.list('alice')[0]['due']==2800
    with store.database() as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_inbox').fetchone()[0]==1


def test_completed_main_baseline_upgrade_does_not_notify_same_short_link(tmp_path,upstream,monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'completed-upgrade.db')
    oldkey=json.dumps([BIZ,'123','1'])
    identifier=store.add('alice','wechat','biz:'+BIZ,'old',{'publisher_id':BIZ,'name':'publisher'},enabled=True)
    first=store.claim(now=100)
    store.finish(first,[(oldkey,'old',URL,'old')],None,now=100)
    assert store.list('alice')[0]['baseline_ready']
    assert store.add_provider('alice',BIZ,'provider',MP)==identifier
    assert not store.list('alice')[0]['recurring_enabled']
    store.toggle('alice',identifier,True,recurring=True)
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:100,owner_active=lambda _:True)
    with store.database() as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_inbox').fetchone()[0]==0
        assert [r[0] for r in db.execute('SELECT source_key FROM follow_evidence')]==[oldkey]
    upstream['articles'].append({'mp_id':MP,'title':'new','url':'https://mp.weixin.qq.com/s/new','description':'new'})
    for now in (1000,1900):
        run_due(store,task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=lambda _:True)
    with store.database() as db:
        assert [r[0] for r in db.execute('SELECT url FROM wechat_inbox')]==['https://mp.weixin.qq.com/s/new']
    assert store.list('alice')[0]['due']==2800


def test_provider_short_key_does_not_guess_between_conflicting_verified_tuples(tmp_path):
    from baoyan.modules.information_search.follows import verified_evidence_key
    store=Store(tmp_path/'ambiguous.db')
    identifier=store.add_provider('alice',BIZ,'same display name',MP)
    keys=[json.dumps([BIZ,str(mid),'1']) for mid in (123,456)]
    with store.database() as db:
        for key in keys:
            db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)',(identifier,key,'same title',URL,'',100))
        result=verified_evidence_key(db,identifier,json.dumps('/s/sample'),URL,BIZ)
        assert result==json.dumps('/s/sample')
        assert sorted(r[0] for r in db.execute('SELECT source_key FROM follow_evidence'))==sorted(keys)

def test_confirm_respects_shared_cooldown_and_does_not_resubscribe(tmp_path, upstream, monkeypatch):
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'confirm.db')
    app=FastAPI()
    app.include_router(create_router(store,None,lambda user=Header(...):user))
    with TestClient(app) as client:
        ticket=client.post('/wechat-provider/discover',json={'query':'publisher'},headers={'user':'alice'}).json()['candidates'][0]['id']
        with store.database() as db:
            db.execute("INSERT INTO follow_source_cooldowns VALUES('werss',?)",(9999999999,))
        upstream['calls'].clear()
        blocked=client.post('/wechat-provider/confirm',json={'candidate_id':ticket},headers={'user':'alice'})
        assert blocked.status_code==503 and blocked.json()['detail']['code']=='WERSS_RATE_LIMITED'
        assert not upstream['calls'] and not store.list('alice')
        with store.database() as db:
            db.execute('DELETE FROM follow_source_cooldowns')
        first=client.post('/wechat-provider/confirm',json={'candidate_id':ticket},headers={'user':'alice'})
        assert first.status_code==200
        identifier=first.json()['id']
        assert store.toggle('alice',identifier,False)
        upstream['calls'].clear()
        repeated=client.post('/wechat-provider/confirm',json={'candidate_id':ticket},headers={'user':'alice'})
        assert repeated.json()==first.json() and not upstream['calls']
        assert not store.list('alice')[0]['enabled'] and not store.list('alice')[0]['recurring_enabled']
        # Another owner can follow the recorded source without creating/updating it again.
        bobticket=client.post('/wechat-provider/discover',json={'query':'publisher'},headers={'user':'bob'}).json()['candidates'][0]['id']
        upstream['calls'].clear()
        assert client.post('/wechat-provider/confirm',json={'candidate_id':bobticket},headers={'user':'alice'}).status_code==404
        assert client.post('/wechat-provider/confirm',json={'candidate_id':bobticket},headers={'user':'bob'}).status_code==200
        assert not upstream['calls']


@pytest.mark.parametrize('evidence_already_canonical',[False,True])
@pytest.mark.parametrize('explicit_url_identity',[False,True])
def test_provider_tuple_upgrade_reconciles_personal_and_inbox_keys(tmp_path,monkeypatch,evidence_already_canonical,explicit_url_identity):
    from baoyan.modules.information_search import wechat_preferences as preferences
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:100)
    store=Store(tmp_path/'keys.db')
    identifier=store.add_provider('alice',BIZ,'publisher',MP)
    old=json.dumps('/s/sample');canonical=json.dumps([BIZ,'123','1'])
    with store.database() as db:
        preferences.init(db)
        from baoyan.modules.information_search import wechat_delivery
        wechat_delivery.init(db)
        db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)',(identifier,canonical if evidence_already_canonical else old,'old',URL,'',100))
        db.execute('INSERT INTO wechat_delivery_cursors VALUES(?)',(identifier,))
        pid=db.execute('''INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
            VALUES(?,?,?,?,?,?,?,?) RETURNING id''',('alice',old,'biz:'+BIZ,'publisher','old',URL,'',100)).fetchone()[0]
        iid=db.execute('''INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
            VALUES(?,?,?,?,?,?,?) RETURNING id''',('alice',old,'publisher','old',URL,'',100)).fetchone()[0]
        db.execute('INSERT INTO personal_wechat_ratings VALUES(?,?,?)',(pid,'more',7))
    follow=store.claim(now=100)
    updated_url=URL+'?__biz='+BIZ+'&mid=123&idx=1' if explicit_url_identity else URL
    store.finish(follow,[(canonical,'old',updated_url,'')],None,now=101)
    with Store(store.path).database() as db:
        assert db.execute('SELECT source_key FROM personal_wechat_articles WHERE id=?',(pid,)).fetchone()[0]==canonical
        assert db.execute('SELECT source_key FROM wechat_inbox WHERE id=?',(iid,)).fetchone()[0]==canonical
        assert db.execute('SELECT rating,revision FROM personal_wechat_ratings WHERE article=?',(pid,)).fetchone()[:]==('more',7)
        assert preferences.mark_read(db,'alice',pid)
        assert db.execute('SELECT is_read FROM wechat_inbox WHERE id=?',(iid,)).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==1

def test_confirm_capacity_and_upstream_failure_leave_no_partial_optin(tmp_path):
    from baoyan.modules.information_search.follows import MAX_FOLLOWS
    candidate={'biz':BIZ,'label':'publisher','description':''}
    store=Store(tmp_path/'confirm-atomic.db')
    for i in range(MAX_FOLLOWS):
        assert store.add('full','zhihu',f'target{i}',f'target{i}',{'query':'term'})
    calls=[]
    assert store.confirm_provider('full',candidate,lambda c:calls.append(c)) is None
    assert calls==[]
    def fails(candidate):
        calls.append(candidate)
        raise WebError('WERSS_UNAVAILABLE')
    with pytest.raises(WebError):
        store.confirm_provider('alice',candidate,fails)
    assert store.list('alice')==[]
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE owner=?',('alice',)).fetchone()
    # The rollback does not mark an unsuccessfully registered source as reusable.
    assert store.confirm_provider('alice',candidate,lambda c:MP)
    assert len(store.list('alice'))==1

def test_confirm_http_does_not_lock_other_owners_and_same_source_is_reserved(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    store=Store(tmp_path/'parallel-confirm.db')
    candidate={'biz':BIZ,'label':'publisher','description':''}
    entered,release=Event(),Event()
    def slow_subscribe(candidate):
        entered.set()
        assert release.wait(10)
        return MP
    with ThreadPoolExecutor(max_workers=2) as executor:
        pending=executor.submit(store.confirm_provider,'alice',candidate,slow_subscribe)
        try:
            assert entered.wait(3)
            unrelated=executor.submit(store.add,'bob','zhihu','topic','topic',{'query':'topic'})
            assert unrelated.result(timeout=2)
            with pytest.raises(WebError) as busy:
                store.confirm_provider('bob',candidate,lambda c:pytest.fail('duplicate registration'))
            assert busy.value.code=='FOLLOW_SOURCE_BUSY'
            # A new shared cooldown during HTTP prevents late local opt-in.
            with store.database() as db:
                db.execute("INSERT INTO follow_source_cooldowns VALUES('werss',?)",(9999999999,))
        finally:
            release.set()
        with pytest.raises(WebError) as limited:
            pending.result(timeout=3)
        assert limited.value.code=='WERSS_RATE_LIMITED' and store.list('alice')==[]
    with store.database() as db:
        db.execute('DELETE FROM follow_source_cooldowns')
    assert store.confirm_provider('alice',candidate,lambda c:pytest.fail('successful source was already registered'))

def test_delete_existing_follow_during_provider_upgrade_cancels_late_optin(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    store=Store(tmp_path/'cancel-confirm.db')
    original=store.add('alice','wechat','biz:'+BIZ,'main',{'publisher_id':BIZ,'name':'publisher'})
    candidate={'biz':BIZ,'label':'publisher','description':''}
    entered,release=Event(),Event()
    def slow(candidate):
        entered.set()
        assert release.wait(10)
        return MP
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending=executor.submit(store.confirm_provider,'alice',candidate,slow)
        try:
            assert entered.wait(3)
            assert store.remove('alice',original)
        finally:
            release.set()
        with pytest.raises(WebError) as cancelled:
            pending.result(timeout=3)
        assert cancelled.value.code=='FOLLOW_NOT_FOUND'
    assert store.list('alice')==[]
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE owner=?',('alice',)).fetchone()
    # A later explicit follow can reuse the successful source registration.
    assert store.confirm_provider('alice',candidate,lambda c:pytest.fail('duplicate registration'))
