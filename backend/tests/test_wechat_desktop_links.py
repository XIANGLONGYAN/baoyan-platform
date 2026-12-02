"""Temporary owner databases, canonical metadata only, never external requests."""
import json
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
import pytest
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.wechat_desktop_links import create_router
from baoyan.modules.information_search import wechat_preferences

BIZ='MjM5NjY3NjEyMA=='
REAL={'title':'“巴菲特每天喝5罐可乐”上热搜！三甲医生这样说','url':'https://mp.weixin.qq.com/s?__biz=MjM5NjY3NjEyMA%3D%3D&mid=2653594382&idx=1&sn=2fb158fb285cdfad5bc82de2929579c0'}
FIXTURE={'title':'SYNTHETIC FIXTURE SECOND ARTICLE','url':'https://mp.weixin.qq.com/s?__biz=MjM5NjY3NjEyMA%3D%3D&mid=9999999999&idx=1&sn='+'a'*32}

@pytest.fixture
def app_store(tmp_path):
    store=Store(tmp_path/'desktop.db')
    identifier=store.add_provider('alice',BIZ,'中国青年报','MP_WXS_2396676120')
    app=FastAPI();app.include_router(create_router(store,lambda user=Header(...):user))
    return TestClient(app),store,identifier

def submit(client,identifier,articles,owner='alice',**extra):
    return client.post('/wechat-desktop-links',headers={'user':owner},json={'follow_id':identifier,'articles':articles,**extra})

def test_first_batch_baseline_repeat_and_later_increment_read_state(app_store):
    client,store,identifier=app_store
    first=submit(client,identifier,[REAL]);assert first.status_code==200,first.text
    assert first.json()=={'evidence_added':1,'inbox_added':0,'baseline_established':True,'provenance':'desktop_user_metadata'}
    assert submit(client,identifier,[REAL]).json()['evidence_added']==0
    next_batch=submit(client,identifier,[REAL,FIXTURE]).json()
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
