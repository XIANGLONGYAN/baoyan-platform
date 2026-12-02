"""Daily Shanghai source batches use a mocked collector and temporary private databases."""
from datetime import datetime, timezone
import json
import pytest
from baoyan.modules.information_search.follows import Store
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.web_sources import WebError

BIZ='MTIzNDU2Nzg='
MP='MP_WXS_12345678'

def stamp(date,hour=4,minute=0):
    return int(datetime.fromisoformat(f'{date}T{hour:02}:{minute:02}:00+00:00').timestamp())

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv('BAOYAN_WERSS_URL','http://private.test/api/v1/wx')
    monkeypatch.setenv('BAOYAN_WERSS_TOKEN','test-only')
    store=Store(tmp_path/'daily.db')
    for owner in ('alice','bob'):
        store.add_provider(owner,BIZ,'publisher',MP)
    state={'calls':0,'new':False,'error':None,'hook':lambda:None}
    def collect(self,criteria):
        state['calls']+=1
        state['hook']()
        if state['error']:raise WebError(state['error'])
        evidence=[(json.dumps('/s/old'),'old','https://mp.weixin.qq.com/s/old','old')]
        if state['new']:evidence.append((json.dumps('/s/new'),'new','https://mp.weixin.qq.com/s/new','new'))
        return evidence,None
    monkeypatch.setattr('baoyan.modules.message_sources.werss.WeRSS.collect',collect)
    def run(now,active=lambda _:True):
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=active)
    return store,state,run


def test_noon_timezone_restart_fanout_and_no_repush(setup):
    store,state,run=setup
    run(stamp('2026-12-02',3,59));assert state['calls']==0
    run(stamp('2026-12-02'));assert state['calls']==1
    run(stamp('2026-12-02',15,59));assert state['calls']==1
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==0
    state['new']=True
    # Shanghai next date at UTC16 still before local noon.
    run(stamp('2026-12-02',16));assert state['calls']==1
    run(stamp('2026-12-03',9));assert state['calls']==2 # late boot catches current date
    with store.database() as db:
        rows=db.execute('SELECT id,owner,url FROM wechat_inbox ORDER BY owner').fetchall()
        assert [(r['owner'],r['url']) for r in rows]==[('alice','https://mp.weixin.qq.com/s/new'),('bob','https://mp.weixin.qq.com/s/new')]
        db.execute('UPDATE wechat_inbox SET is_read=1 WHERE owner=?',('alice',))
    run(stamp('2026-12-04'));assert state['calls']==3
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==2
        assert db.execute("SELECT is_read FROM wechat_inbox WHERE owner='alice'").fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM wechat_daily_batches WHERE complete=1').fetchone()[0]==3


def test_serial_claim_cooling_failure_and_revocation(setup):
    store,state,run=setup
    now=stamp('2026-12-02')
    with store.database() as db:db.execute("INSERT INTO follow_source_cooldowns VALUES('werss',?)",(now+100,))
    run(now);assert state['calls']==0
    batch=store.claim_daily_wechat(now=now+101)
    assert batch and Store(store.path).claim_daily_wechat(now=now+102) is None
    store.defer_daily_wechat(batch)
    state['error']='FOLLOW_SOURCE_BUSY'
    run(now+103);assert state['calls']==1
    state['error']='WERSS_UNAVAILABLE'
    run(now+104);assert state['calls']==2
    run(now+1000);assert state['calls']==2 # one failed attempt consumes today's scan
    state['error']=None
    run(stamp('2026-12-03'))
    state['new']=True
    alice=store.list('alice')[0]['id']
    state['hook']=lambda:store.toggle('alice',alice,False)
    run(stamp('2026-12-04'))
    with store.database() as db:
        assert [r[0] for r in db.execute('SELECT owner FROM wechat_inbox')]==['bob']


def test_owner_disabled_pre_and_post_collection(setup):
    store,state,run=setup
    run(stamp('2026-12-02'),active=lambda _:False)
    assert state['calls']==0
    with store.database() as db:
        assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]==0
