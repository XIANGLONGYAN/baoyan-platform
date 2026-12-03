from test_scheduled_message_sources import stores
from baoyan.modules.message_sources.scheduled import Rule, save, dispatch, connect
from baoyan.web_sources import WebError
import pytest


@pytest.mark.parametrize('change',['pause','scopes','lease','inactive'])
def test_retry_cannot_deliver_after_scope_or_permission_changes(stores,change):
    path,notices=stores
    from baoyan.modules.official_notices.following import FollowWrite,save as scopes
    rule=Rule(enabled=True,keywords=['word'])
    save(path,'u','diandian',rule,100)
    async def fail(*args):raise OSError()
    dispatch(path,notices,fail,clock=lambda:100,owner_active=lambda _:True)
    active=[True]
    async def stale(*args):
        if change=='pause':save(path,'u','diandian',Rule(),400)
        elif change=='scopes':scopes(notices,'u',FollowWrite(expected_revision=1,entry_year=2027,targets=[{'school':'新学校'}]))
        elif change=='lease':
            with connect(path) as db:db.execute("UPDATE keyword_watches SET lease='replaced'")
        else:active[0]=False
        return [('stale','stale','https://example.org/stale','')]
    dispatch(path,notices,stale,clock=lambda:400,owner_active=lambda _:active[0])
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM keyword_seen').fetchone()[0]==0
        if change in ('pause','scopes','inactive'):
            assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==0


def test_permanent_first_failure_never_restarts_healthy_cycle_early(stores):
    path,notices=stores
    save(path,'u','diandian',Rule(enabled=True,keywords=['bad','good'],interval_unit='minute'),100)
    calls=[]
    healthy=[0]
    async def scan(owner,channel,scope,word):
        calls.append(word)
        if word=='bad': raise TimeoutError()
        healthy[0]+=1
        records=[('old','old','https://example.org/old','')]
        return records if healthy[0]==1 else records+[('new','new','https://example.org/new','')]
    for stamp in (100,101,159,160):
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert calls==['bad','good','bad']
    with connect(path) as db:
        assert db.execute('SELECT normal_due FROM keyword_retry_schedule').fetchone()[0]==161
        row=db.execute('SELECT * FROM keyword_watches').fetchone()
        assert row['checked'] is None and row['error']=='FOLLOW_TEMPORARILY_UNAVAILABLE'
    for stamp in (161,162,220,221,222,223):
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert calls==['bad','good','bad','bad','good','bad','bad','good']
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==1
        assert db.execute('SELECT error FROM keyword_watches').fetchone()[0]=='FOLLOW_TEMPORARILY_UNAVAILABLE'


def test_retry_survives_restart_then_recovers_without_duplicate(stores):
    path,notices=stores
    save(path,'u','diandian',Rule(enabled=True,keywords=['bad','good']),100)
    fail=[False]
    async def scan(owner,channel,scope,word):
        if word=='bad' and fail[0]: raise OSError()
        return [(word,word,'https://example.org/'+word,'')]
    for stamp in (100,101):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    fail[0]=True
    # Next cycle: establish pending bad, yet good still completes.
    for stamp in (86501,86502):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==1
    fail[0]=False
    dispatch(path,notices,scan,clock=lambda:86801,owner_active=lambda _:True)
    dispatch(path,notices,scan,clock=lambda:86802,owner_active=lambda _:True)
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==0
        assert db.execute('SELECT error FROM keyword_watches').fetchone()[0] is None

def test_source_failure_preserves_pair_and_retries_bounded(stores):
    path,notices=stores
    save(path,'u','diandian',Rule(enabled=True,keywords=['first','second']),100)
    calls=[]
    async def scan(owner,channel,scope,word):
        calls.append(word)
        if len(calls)==2: raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
        return []
    dispatch(path,notices,scan,clock=lambda:100,owner_active=lambda _:True)
    dispatch(path,notices,scan,clock=lambda:101,owner_active=lambda _:True)
    with connect(path) as db:
        row=db.execute('SELECT * FROM keyword_watches').fetchone()
        assert row['cursor']==0
        assert row['checked'] is None
        assert row['due']==401
        assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==1
    dispatch(path,notices,scan,clock=lambda:401,owner_active=lambda _:True)
    assert calls==['first','second','second']
    with connect(path) as db:
        row=db.execute('SELECT * FROM keyword_watches').fetchone()
        assert row['cursor']==0 and row['checked']==401 and row['error'] is None


def test_temporary_failure_releases_lease_and_does_not_starve_other_owner(stores):
    path,notices=stores
    from baoyan.modules.official_notices.following import FollowWrite,save as scopes
    scopes(notices,'other',FollowWrite(expected_revision=0,entry_year=2027,targets=[{'school':'学校'}]))
    rule=Rule(enabled=True,keywords=['word'],interval_unit='minute')
    save(path,'u','diandian',rule,100)
    save(path,'other','diandian',rule,100)
    calls=[]
    async def failing(owner,*args):
        calls.append(owner)
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
    dispatch(path,notices,failing,clock=lambda:100,owner_active=lambda _:True)
    with connect(path) as db:
        row=db.execute("SELECT * FROM keyword_watches WHERE owner='u'").fetchone()
        assert row['lease'] is None and row['expires'] is None
        assert row['due']==160 and row['cursor']==0 and row['checked'] is None
    dispatch(path,notices,failing,clock=lambda:101,owner_active=lambda _:True)
    assert calls==['u','other']
    dispatch(path,notices,failing,clock=lambda:159,owner_active=lambda _:True)
    assert calls==['u','other']
    dispatch(path,notices,failing,clock=lambda:160,owner_active=lambda _:True)
    assert calls==['u','other','u']


def test_retry_success_keeps_normal_due_and_delivers_new_once(stores):
    path,notices=stores
    save(path,'u','diandian',Rule(enabled=True,keywords=['bad','good']),100)
    failing=[False]
    new=[False]
    calls=[]
    async def scan(owner,channel,scope,word):
        calls.append(word)
        if failing[0] and word=='bad':raise OSError()
        records=[(word,word,'https://example.org/'+word,'')]
        if new[0] and word=='bad':records.append(('new','new','https://example.org/new',''))
        return records
    for stamp in (100,101):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    failing[0]=True
    for stamp in (86501,86502):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    with connect(path) as db:
        assert db.execute('SELECT normal_due FROM keyword_retry_schedule').fetchone()[0]==172902
        assert db.execute('SELECT next_at FROM keyword_retry_pairs').fetchone()[0]==86801
    before=len(calls)
    dispatch(path,notices,scan,clock=lambda:86800,owner_active=lambda _:True)
    assert len(calls)==before
    failing[0]=False;new[0]=True
    dispatch(path,notices,scan,clock=lambda:86801,owner_active=lambda _:True)
    dispatch(path,notices,scan,clock=lambda:86802,owner_active=lambda _:True)
    with connect(path) as db:
        assert db.execute('SELECT normal_due FROM keyword_retry_schedule').fetchone()[0]==172902
        assert db.execute('SELECT due FROM keyword_watches').fetchone()[0]==172902
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==1
    for stamp in (172902,172903):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==1


def test_failed_rule_does_not_starve_other_channel(stores):
    path,notices=stores
    for channel in ('diandian','web'):
        save(path,'u',channel,Rule(enabled=True,keywords=['word']),100)
    calls=[]
    async def scan(owner,channel,*args):
        calls.append(channel)
        if channel=='diandian':raise TimeoutError()
        return []
    for stamp in (100,101,102):dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert calls==['diandian','web']


@pytest.mark.parametrize('channel',['web','wechat','zhihu','xiaohongshu','diandian'])
def test_cross_cycle_failure_recovery_is_durable_and_channel_scoped(stores,channel):
    """Same rule remains healthy while one pair fails across a normal cycle."""
    path,notices=stores
    save(path,'u',channel,Rule(enabled=True,keywords=['bad','good'],interval_unit='minute'),100)
    failing=[False];fresh=[False];calls=[]
    async def scan(owner,source,scope,word):
        calls.append((source,word))
        if failing[0] and word=='bad':raise TimeoutError()
        old=[(word,word,'https://example.org/'+word,'')]
        return old+([(word+'-new',word+'-new','https://example.org/'+word+'-new','')] if fresh[0] else [])
    def tick(stamp):
        # dispatch opens fresh connections on every call (no in-memory cursor).
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    tick(100);tick(101)
    failing[0]=fresh[0]=True
    for stamp in (161,162,221,222,223):tick(stamp)
    assert [word for _,word in calls]==['bad','good','bad','good','bad','bad','good']
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0]==1
        assert db.execute('SELECT normal_due FROM keyword_retry_schedule').fetchone()[0]==283
    failing[0]=False
    tick(282)
    with connect(path) as db:
        assert db.execute('SELECT normal_due FROM keyword_retry_schedule').fetchone()[0]==283
        assert db.execute('SELECT count(*) FROM keyword_retry_pairs').fetchone()[0]==0
    for stamp in (283,284,344,345):tick(stamp)
    with connect(path) as db:
        rows=db.execute('SELECT owner,channel,key FROM keyword_deliveries ORDER BY key').fetchall()
        assert [tuple(row) for row in rows]==[('u',channel,'bad-new'),('u',channel,'good-new')]
    from baoyan.modules.message_sources.scheduled import state
    assert state(path,notices,'foreign-owner').items==[]
