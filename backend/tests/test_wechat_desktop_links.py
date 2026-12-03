"""Temporary owner databases, canonical metadata only, never external requests."""
import json
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
import pytest
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_desktop_links import create_router
from baoyan.modules.information_search import wechat_preferences, wechat_delivery

BIZ='MjM5NjY3NjEyMA=='
REAL={'title':'“巴菲特每天喝5罐可乐”上热搜！三甲医生这样说','url':'https://mp.weixin.qq.com/s?__biz=MjM5NjY3NjEyMA%3D%3D&mid=2653594382&idx=1&sn=2fb158fb285cdfad5bc82de2929579c0'}
FIXTURE={'title':'SYNTHETIC FIXTURE SECOND ARTICLE','url':'https://mp.weixin.qq.com/s?__biz=MjM5NjY3NjEyMA%3D%3D&mid=9999999999&idx=1&sn='+'a'*32}

@pytest.fixture
def app_store(tmp_path):
    store=Store(tmp_path/'desktop.db')
    identifier=store.add_provider('alice',BIZ,'中国青年报','MP_WXS_2396676120')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user))
    return TestClient(app),store,identifier

def submit(client,identifier,articles,owner='alice',**extra):
    return client.post('/wechat-desktop-links',headers={'user':owner},json={'follow_id':identifier,'articles':articles,**extra})

def test_first_batch_baseline_repeat_and_later_increment_read_state(app_store,monkeypatch):
    client,store,identifier=app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    first=submit(client,identifier,[REAL]);assert first.status_code==200,first.text
    assert first.json()=={'evidence_added':1,'inbox_added':0,'baseline_established':True,'provenance':'desktop_user_metadata'}
    assert submit(client,identifier,[REAL]).json()['evidence_added']==0
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:200)
    next_batch=submit(client,identifier,[REAL,{**FIXTURE,'published_at':150}]).json()
    assert next_batch['evidence_added']==1 and next_batch['inbox_added']==1
    with store.database() as db:
        article=db.execute('SELECT id FROM personal_wechat_articles WHERE title=?',(FIXTURE['title'],)).fetchone()[0]
        assert wechat_preferences.mark_read(db,'alice',article)
        db.execute('INSERT INTO personal_wechat_ratings VALUES(?,?,?)',(article,'helpful',1))
    assert submit(client,identifier,[FIXTURE]).json()['inbox_added']==0
    with store.database() as db:
        assert db.execute('SELECT is_read FROM wechat_inbox').fetchone()[0]==1
        assert db.execute('SELECT rating FROM personal_wechat_ratings').fetchone()[0]=='helpful'
        assert db.execute('SELECT count(*) FROM wechat_desktop_receipts').fetchone()[0]==2
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_daily_batches'").fetchone()


def test_first_desktop_batch_is_baseline_even_with_prior_collector_cursor(app_store):
    client,store,identifier=app_store
    with store.database() as db:db.execute('INSERT INTO wechat_delivery_cursors VALUES(?)',(identifier,))
    response=submit(client,identifier,[REAL,FIXTURE]).json()
    assert response['baseline_established'] and response['evidence_added']==2 and response['inbox_added']==0


def test_owner_permission_identity_and_atomic_batch(app_store):
    client,store,identifier=app_store
    assert submit(client,identifier,[REAL],owner='bob').status_code==404
    invalid={**FIXTURE,'url':FIXTURE['url'].replace('MjM5NjY3NjEyMA%3D%3D','MTIzNDU2Nzg%3D')}
    assert submit(client,identifier,[REAL,invalid]).status_code==422
    with store.database() as db:assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0
    store.toggle('alice',identifier,False)
    assert submit(client,identifier,[REAL]).status_code==409
    with store.database() as db:assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0

@pytest.mark.parametrize('suffix',['&uin=secret','&key=secret','&exportkey=secret','&pass_ticket=secret','&mid=123','#fragment'])
def test_session_fields_and_duplicate_identity_rejected(app_store,suffix):
    client,store,identifier=app_store
    assert submit(client,identifier,[{**REAL,'url':REAL['url']+suffix}]).status_code==422
    with store.database() as db:assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0


def test_body_and_unknown_fields_forbidden(app_store):
    client,store,identifier=app_store
    assert submit(client,identifier,[{**REAL,'body':'not accepted'}]).status_code==422
    assert submit(client,identifier,[REAL],raw_url='secret').status_code==422
    assert submit(client,identifier,[{**REAL,'title':' '*3}]).status_code==422

PROFILE='gh_8bba5f4e6454'

def register(client,articles,owner='alice',**changes):
    payload={'profile_id':PROFILE,'publisher_name':'中国青年报','enable':True,'articles':articles,**changes}
    return client.post('/wechat-desktop-sources',headers={'user':owner},json=payload)


def test_desktop_registration_no_external_call_and_excluded_from_workers(tmp_path,monkeypatch):
    from datetime import datetime
    from baoyan.modules.information_search.follow_runner import run_due
    store=Store(tmp_path/'new-desktop.db')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user));client=TestClient(app)
    monkeypatch.setattr('baoyan.modules.message_sources.werss.WeRSS.subscribe',lambda *a:pytest.fail('no external registration'))
    monkeypatch.setattr('baoyan.modules.message_sources.werss.WeRSS.collect',lambda *a:pytest.fail('desktop must not run through WeRSS'))
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    result=register(client,[REAL])
    assert result.status_code==200,result.text
    data=result.json();assert data['baseline_established'] and data['inbox_added']==0
    identifier=data['id']
    with store.database() as db:
        row=db.execute('SELECT * FROM follows WHERE id=?',(identifier,)).fetchone()
        criteria=json.loads(row['criteria'])
        assert criteria['collector']=='desktop' and criteria['desktop_profile_id']==PROFILE
        assert row['last_checked'] and row['due'] and row['error'] is None
        # A distinct owner's WeRSS source with the same biz must not fan out to this desktop follow.
    other=store.add_provider('bob',BIZ,'same','MP_WXS_2396676120')
    noon=int(datetime.fromisoformat('2030-01-01T04:00:00+00:00').timestamp())
    batch=store.claim_daily_wechat(now=noon)
    assert batch and [f['id'] for f in batch['follows']]==[other]
    store.defer_daily_wechat(batch)
    store.toggle('bob',other,False)
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:noon,owner_active=lambda _:True)
    assert store.claim(now=noon) is None and store.claim_daily_wechat(now=noon) is None
    repeat=register(client,[REAL]);assert repeat.json()['id']==identifier and repeat.json()['evidence_added']==0
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:200)
    assert register(client,[REAL,{**FIXTURE,'published_at':150}]).json()['inbox_added']==1
    store.toggle('alice',identifier,False)
    assert register(client,[REAL]).status_code==409
    assert not store.list('alice')[0]['enabled']


def test_registration_permission_profile_binding_and_atomic_rollback(tmp_path):
    store=Store(tmp_path/'registration.db')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user));client=TestClient(app)
    assert register(client,[REAL],enable=False).status_code==409
    assert store.list('alice')==[]
    assert register(client,[{**REAL,'title':' '}]).status_code==422
    assert store.list('alice')==[]
    first=register(client,[REAL]);assert first.status_code==200
    assert register(client,[REAL],profile_id='gh_aaaaaaaaaaaa').status_code==422
    other={**REAL,'url':REAL['url'].replace('MjM5NjY3NjEyMA%3D%3D','MTIzNDU2Nzg%3D')}
    assert register(client,[other]).status_code==422
    # Untrusted profile claims are isolated between owners.
    assert register(client,[other],owner='bob').status_code==200
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_desktop_profiles').fetchone()[0]==2


def test_existing_werss_channel_and_paused_state_are_preserved(app_store):
    client,store,identifier=app_store
    first=register(client,[REAL]);assert first.status_code==200 and first.json()['id']==identifier
    with store.database() as db:
        assert 'collector' not in json.loads(db.execute('SELECT criteria FROM follows WHERE id=?',(identifier,)).fetchone()[0])
    store.toggle('alice',identifier,False)
    assert register(client,[REAL]).status_code==409
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_permissions WHERE follow_id=?',(identifier,)).fetchone()

def test_registration_limit_and_storage_failure_roll_back_source_and_permission(tmp_path):
    from baoyan.modules.information_search.follows import MAX_FOLLOWS
    import sqlite3
    store=Store(tmp_path/'registration-rollback.db')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user));client=TestClient(app)
    for i in range(MAX_FOLLOWS):store.add('full','zhihu',str(i),str(i),{'query':'fixture'})
    limited=register(client,[REAL],owner='full')
    assert limited.status_code==409 and limited.json()['detail']['code']=='FOLLOW_LIMIT_REACHED'
    with store.database() as db:
        db.execute("""CREATE TRIGGER fail_fixture BEFORE INSERT ON follow_evidence
            WHEN NEW.title='SYNTHETIC FIXTURE SECOND ARTICLE'
            BEGIN SELECT RAISE(ABORT,'synthetic write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):register(client,[REAL,FIXTURE])
    assert store.list('alice')==[]
    with store.database() as db:
        assert not db.execute("SELECT 1 FROM wechat_delivery_permissions WHERE owner='alice'").fetchone()
        assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_desktop_profiles'").fetchone():
            assert not db.execute("SELECT 1 FROM wechat_desktop_profiles WHERE owner='alice'").fetchone()

def test_local_desktop_source_is_not_proof_of_upstream_werss_registration(tmp_path):
    store=Store(tmp_path/'separate-channels.db')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user));client=TestClient(app)
    assert register(client,[REAL]).status_code==200
    calls=[]
    def upstream(candidate):
        calls.append(candidate['biz'])
        return 'MP_WXS_2396676120'
    store.confirm_provider('bob',{'biz':BIZ,'label':'publisher','description':''},upstream)
    assert calls==[BIZ]

@pytest.mark.parametrize('published',[None,50,100])
def test_visible_subset_old_or_unknown_articles_stay_silent_even_after_time_added(app_store,monkeypatch,published):
    client,store,identifier=app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    assert submit(client,identifier,[REAL]).json()['baseline_established']
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:200)
    unseen={**FIXTURE,'published_at':published}
    result=submit(client,identifier,[unseen]).json()
    assert result['evidence_added']==1 and result['inbox_added']==0
    # A later header cannot turn a conservatively accepted personal article into a push.
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:400)
    assert submit(client,identifier,[{**FIXTURE,'published_at':350}]).json()['inbox_added']==0
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM personal_wechat_articles').fetchone()[0]==2
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==0
        assert db.execute('SELECT baseline_at FROM wechat_desktop_baselines').fetchone()[0]==100


def test_old_receipts_migrate_once_and_survive_restart(app_store,monkeypatch):
    client,store,identifier=app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    submit(client,identifier,[REAL])
    with store.database() as db:db.execute('DROP TABLE wechat_desktop_baselines')
    reopened=Store(store.path)
    app=FastAPI();app.include_router(create_router(reopened,lambda user=Header(...):user));again=TestClient(app)
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:300)
    result=submit(again,identifier,[{**FIXTURE,'published_at':200}]).json()
    assert result['inbox_added']==1 and not result['baseline_established']
    with reopened.database() as db:
        assert db.execute('SELECT baseline_at FROM wechat_desktop_baselines').fetchone()[0]==100
        # Even changes to the old evidence used for migration cannot move the fixed gate.
        db.execute('UPDATE wechat_desktop_receipts SET received=250')
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:500)
    assert submit(again,identifier,[REAL]).json()['inbox_added']==0
    with reopened.database() as db:
        assert db.execute('SELECT baseline_at FROM wechat_desktop_baselines').fetchone()[0]==100


def test_future_timestamp_in_mixed_batch_rolls_back_all_metadata(app_store,monkeypatch):
    client,store,identifier=app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    submit(client,identifier,[REAL])
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:200)
    future={**FIXTURE,'title':'SYNTHETIC FUTURE','url':FIXTURE['url'].replace('9999999999','8888888888'),'published_at':201}
    response=submit(client,identifier,[{**FIXTURE,'published_at':150},future])
    assert response.status_code==422 and response.json()['detail']['code']=='DESKTOP_PUBLISHED_AT_FUTURE'
    with store.database() as db:
        for table in ('follow_evidence','personal_wechat_articles','wechat_desktop_receipts'):
            assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==0
        assert db.execute('SELECT baseline_at FROM wechat_desktop_baselines').fetchone()[0]==100


@pytest.mark.parametrize('published',[True,False,150.0,'150',-1])
def test_published_at_is_optional_but_strict_nonnegative_integer(app_store,published):
    client,store,identifier=app_store
    assert submit(client,identifier,[{**REAL,'published_at':published}]).status_code==422
    with store.database() as db:assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0

def test_mixed_unknown_and_known_time_for_same_article_is_conservatively_silent(app_store,monkeypatch):
    client,store,identifier=app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    submit(client,identifier,[REAL])
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:200)
    result=submit(client,identifier,[FIXTURE,{**FIXTURE,'published_at':150}]).json()
    assert result['evidence_added']==1 and result['inbox_added']==0


def test_future_first_source_batch_does_not_leave_registration(tmp_path,monkeypatch):
    store=Store(tmp_path/'future-register.db')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    app.include_router(wechat_delivery.create_router(store,lambda user=Header(...):user));client=TestClient(app)
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time',lambda:100)
    assert register(client,[REAL,{**FIXTURE,'published_at':101}]).status_code==422
    assert store.list('alice')==[]
    with store.database() as db:
        assert not db.execute("SELECT 1 FROM wechat_delivery_permissions WHERE owner='alice'").fetchone()
        assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==0


def test_backfill_existing_article_is_private_idempotent_and_does_not_change_baseline(app_store, monkeypatch):
    client, store, follow = app_store
    monkeypatch.setattr('baoyan.modules.information_search.wechat_desktop_links.time.time', lambda: 100)
    assert submit(client, follow, [REAL]).json()['inbox_added'] == 0
    with store.database() as db:
        article = db.execute('SELECT id FROM personal_wechat_articles WHERE owner=?', ('alice',)).fetchone()[0]
    route = f'/wechat-articles/{article}/inbox'
    own = {'user': 'alice'}
    other = {'user': 'bob'}
    assert client.post(route, headers=other).status_code == 404
    monkeypatch.setattr('baoyan.modules.information_search.wechat_delivery.time.time', lambda: 200)
    assert client.post(route, headers=own).json() == {'added': True}
    assert client.post(route, headers=own).json() == {'added': False}
    rows = client.get('/wechat-inbox',headers=own).json()
    assert len(rows) == 1 and rows[0]['title'] == REAL['title'] and rows[0]['delivery'] == 'manual'
    assert rows[0]['found'] == 200 and rows[0]['collected_at'] == 100
    assert client.get('/wechat-inbox',headers=other).json() == []
    assert submit(client,follow,[REAL,{**FIXTURE,'published_at':150}]).json()['inbox_added'] == 1
    assert [r['delivery'] for r in client.get('/wechat-inbox',headers=own).json()] == ['automatic','manual']
