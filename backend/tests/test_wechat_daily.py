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

def test_global_lease_blocks_different_source_and_stale_worker_cannot_commit(setup):
    from baoyan.modules.information_search.follows import DAILY_LEASE_SECONDS
    store,state,run=setup
    store.add_provider('carol','ODc2NTQzMjE=','second','MP_WXS_87654321')
    now=stamp('2026-12-02')
    batch=store.claim_daily_wechat(now=now)
    assert batch
    assert Store(store.path).claim_daily_wechat(now=now+300) is None
    assert Store(store.path).claim_daily_wechat(now=now+DAILY_LEASE_SECONDS-1) is None
    replacement=Store(store.path).claim_daily_wechat(now=now+DAILY_LEASE_SECONDS)
    assert replacement and replacement['token']!=batch['token']
    store.finish_daily_wechat(batch,[],now=now+DAILY_LEASE_SECONDS)
    with store.database() as db:
        assert db.execute('SELECT complete FROM wechat_daily_batches WHERE token=?',(replacement['token'],)).fetchone()[0]==0
    store.defer_daily_wechat(replacement)


def test_permission_owner_validity_rechecked_after_external_collection(setup):
    store,state,run=setup
    run(stamp('2026-12-02'))
    state['new']=True
    active={'alice':True,'bob':True}
    state['hook']=lambda:active.update(alice=False)
    run(stamp('2026-12-03'),active=lambda owner:active[owner])
    with store.database() as db:
        assert [r[0] for r in db.execute('SELECT owner FROM wechat_inbox')]==['bob']


def test_legacy_recurring_publisher_uses_noon_batch(monkeypatch,tmp_path):
    store=Store(tmp_path/'legacy-daily.db')
    identifier=store.add('alice','wechat','biz:'+BIZ,'publisher',{'publisher_id':BIZ,'name':'publisher','unlisted_publisher':True})
    store.toggle('alice',identifier,True,recurring=True)
    calls=[]
    async def collect(follow,**kwargs):
        calls.append(follow['id'])
        return [(json.dumps('/s/old'),'old','https://mp.weixin.qq.com/s/old','')],None
    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.collect',collect)
    for now in (stamp('2026-12-02',3),stamp('2026-12-02'),stamp('2026-12-02',8)):
        run_due(store,task_store=None,xhs_enabled=False,clock=lambda:now,owner_active=lambda _:True)
    assert calls==[identifier]

def test_account_status_failure_keeps_subscription_and_no_external_request(setup):
    import sqlite3
    store,state,run=setup
    def unavailable(owner):raise sqlite3.OperationalError('status unavailable')
    run(stamp('2026-12-02'),active=unavailable)
    assert state['calls']==0
    assert all(store.list(owner)[0]['enabled'] and store.list(owner)[0]['error']=='FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
               for owner in ('alice','bob'))


def test_finish_clock_after_midnight_uses_fresh_timestamp(setup,monkeypatch):
    store,state,run=setup
    values=iter([stamp('2026-12-02',15,59),stamp('2026-12-03',0),stamp('2026-12-03',0)])
    run_due(store,task_store=None,xhs_enabled=False,clock=lambda:next(values),owner_active=lambda _:True)
    # The API due projection must observe the same fake completion clock.
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:stamp('2026-12-03',0))
    row=store.list('alice')[0]
    assert row['last_checked']==stamp('2026-12-03',0)
    assert row['due']==stamp('2026-12-03',4)

def test_rate_limit_cools_one_hour_but_does_not_retry_daily_attempt(setup):
    store,state,run=setup
    now=stamp('2026-12-02',9)
    state['error']='WERSS_RATE_LIMITED'
    run(now)
    assert store.werss_cooldown_until(now)==now+3600
    run(now+3601)
    assert state['calls']==1
    state['error']=None
    run(stamp('2026-12-03'))
    assert state['calls']==2

def test_non_wechat_cadence_still_runs_before_noon(setup,monkeypatch):
    store,state,run=setup
    identifier=store.add('carol','zhihu','topic','topic',{'query':'topic'},enabled=True)
    now=stamp('2026-12-02',3)
    with store.database() as db:db.execute('UPDATE follows SET due=? WHERE id=?',(now,identifier))
    calls=[]
    async def collect(follow,**kwargs):
        calls.append(follow['platform'])
        return [],None
    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.collect',collect)
    run(now)
    assert calls==['zhihu'] and state['calls']==0
    assert store.list('carol')[0]['due']==now+86400

def test_new_and_legacy_next_check_times_match_noon_policy(setup,monkeypatch):
    store,state,run=setup
    before=stamp('2026-12-02',2)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:before)
    identifier=store.add_provider('carol','ODc2NTQzMjE=','second','MP_WXS_87654321')
    with store.database() as db:
        assert db.execute('SELECT due FROM follows WHERE id=?',(identifier,)).fetchone()[0]==stamp('2026-12-02')
        # A previously loaded row with a pre-noon due is truthfully projected, not mutated.
        db.execute('UPDATE follows SET due=? WHERE id=?',(before-100,identifier))
    assert store.list('carol')[0]['due']==stamp('2026-12-02')
    assert store.toggle('carol',identifier,False)
    assert store.toggle('carol',identifier,True,recurring=True)
    assert store.list('carol')[0]['due']==stamp('2026-12-02')
    later=stamp('2026-12-02',5)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:later)
    run(later)
    run(later)
    # The source has completed today; another owner cannot schedule a second scan.
    same=store.add_provider('dave','ODc2NTQzMjE=','second','MP_WXS_87654321')
    assert store.list('dave')[0]['due']==stamp('2026-12-03')
    with store.database() as db:
        db.execute("INSERT OR REPLACE INTO follow_source_cooldowns VALUES('werss',?)",(stamp('2026-12-04'),))
    assert store.list('carol')[0]['due']==stamp('2026-12-04')
    # One-check follows retain their immediate due and permission semantics.
    old=store.add('one','wechat','biz:'+BIZ,'one',{'publisher_id':BIZ,'name':'publisher'},enabled=True)
    assert store.list('one')[0]['due']==later
