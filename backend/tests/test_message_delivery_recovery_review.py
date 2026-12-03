from test_scheduled_message_sources import stores
from baoyan.modules.message_sources.scheduled import Rule, save, dispatch, connect
from baoyan.web_sources import WebError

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
        assert row['cursor']==1
        assert row['checked'] is None
        assert row['due']==401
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
