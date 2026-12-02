"""One explicit article-follow action opts new sources into recurring delivery."""
import json
import sqlite3
from datetime import datetime
import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follows import Store

BIZ='MTIzNDU2Nzg='
URL='https://mp.weixin.qq.com/s/recurringfixture'

@pytest.fixture
def context(tmp_path,monkeypatch):
    now=int(datetime.fromisoformat('2030-01-01T02:00:00+00:00').timestamp())
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS','{}')
    monkeypatch.setattr('baoyan.modules.information_search.follow_api.read_article',lambda *a,**kw:{
        'publisher':'SYNTHETIC PUBLISHER','publisher_id':BIZ,'publisher_alias':'',
        'article_key':(BIZ,'123','1'),'url':URL,'title':'SYNTHETIC TITLE'})
    store=Store(tmp_path/'follows.db')
    app=FastAPI();app.include_router(create_router(store,None,lambda user=Header(...):user))
    return TestClient(app),store,now

def post(client,owner='alice',**fields):
    return client.post('/wechat-article-follows',headers={'user':owner},json={
        'url':URL,'expected_publisher_id':BIZ,**fields})


def test_new_default_article_follow_is_immediately_recurring_with_noon_due(context):
    client,store,now=context
    first=post(client);assert first.status_code==200,first.text
    identifier=first.json()['id']
    row,=store.list('alice')
    assert row['enabled'] and row['recurring_enabled'] and not row['baseline_only']
    assert row['due']==now+7200
    assert post(client).json()==first.json()
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_delivery_permissions WHERE owner=?',('alice',)).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM follow_evidence').fetchone()[0]==1
    assert post(client,owner='bob').json()['id']!=identifier
    assert len(store.list('bob'))==1


def test_explicit_false_and_repeated_true_preserve_disabled_choice(context):
    client,store,now=context
    response=post(client,enable_on_create=False)
    assert response.status_code==200
    original=store.list('alice')[0]
    assert not original['enabled'] and not original['recurring_enabled'] and original['due'] is None
    assert post(client,enable_on_create=True).json()==response.json()
    current=store.list('alice')[0]
    assert (current['enabled'],current['recurring_enabled'],current['due'])==(False,False,None)


@pytest.mark.parametrize('choice',['paused','one_check','one_check_enabled','completed_one_check'])
def test_existing_follow_repeated_create_does_not_change_selection(context,choice):
    client,store,now=context
    criteria={'publisher_id':BIZ,'name':'ORIGINAL NAME','unlisted_publisher':True}
    if choice=='paused':
        identifier=post(client).json()['id'];store.toggle('alice',identifier,False)
    else:
        identifier=store.add('alice','wechat','biz:'+BIZ,'ORIGINAL LABEL',criteria,enabled=choice in {'one_check_enabled','completed_one_check'})
        if choice=='completed_one_check':
            lease=store.claim(now=now)
            store.finish(lease,[(json.dumps([BIZ,'123','1']),'OLD TITLE',URL,'')],None,now=now)
    with store.database() as db:
        before=tuple(db.execute('SELECT enabled,due,criteria,label FROM follows WHERE id=?',(identifier,)).fetchone())
        permission=db.execute('SELECT count(*) FROM wechat_delivery_permissions WHERE follow_id=?',(identifier,)).fetchone()[0]
    assert post(client,enable_on_create=True).json()['id']==identifier
    with store.database() as db:
        assert tuple(db.execute('SELECT enabled,due,criteria,label FROM follows WHERE id=?',(identifier,)).fetchone())==before
        assert db.execute('SELECT count(*) FROM wechat_delivery_permissions WHERE follow_id=?',(identifier,)).fetchone()[0]==permission


def test_seed_failure_rolls_back_follow_and_recurring_permission(context):
    client,store,now=context
    with store.database() as db:
        db.execute("CREATE TRIGGER reject_seed BEFORE INSERT ON follow_evidence BEGIN SELECT RAISE(ABORT,'synthetic seed failure'); END")
    with pytest.raises(sqlite3.IntegrityError):post(client)
    assert store.list('alice')==[]
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_delivery_permissions').fetchone()[0]==0


def test_unavailable_recurring_policy_returns_fixed_409_without_partial_source(context,monkeypatch):
    client,store,now=context
    monkeypatch.setattr('baoyan.modules.information_search.wechat_delivery.can_enable',lambda _:False)
    response=post(client)
    assert response.status_code==409 and response.json()['detail']['code']=='FOLLOW_TARGET_INVALID'
    assert store.list('alice')==[]
