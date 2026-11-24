import asyncio
import sqlite3

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.model_api import ModelError
from baoyan.modules.information_search import wechat_preferences as prefs
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.wechat_preferences import PersonalStore as Store
from baoyan.modules.message_sources.api import create_router as create_messages
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


def test_feedback_changes_next_search_and_account_suggestions(tmp_path, monkeypatch):
    store = Store(tmp_path / 'information-follows.sqlite3')
    app = FastAPI()
    def owner(user: str = Header()):
        return user
    app.include_router(create_router(store, None, owner))
    message_dir = tmp_path / 'custom-messages'
    message_dir.mkdir()
    app.include_router(create_messages(message_dir / 'messages.sqlite3', owner, follow_path=store.path))
    target = 'biz:camp/us01'
    def hit(title, key):
        return WeChatHit(title=title, url='https://mp.weixin.qq.com/s/' + key, publisher='示例学院',
                         read_status='readable', bucket='selected', follow_account=target)
    candidates = [hit('招生季活动回顾', 'old'), hit('招生报名延期', 'new')]
    queries = []
    async def search(query):
        queries.append(query)
        return WeChatResults(items=candidates.copy())
    monkeypatch.setattr('baoyan.modules.message_sources.api.search_wechat', search)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only')
    ratings = []
    async def completion(config, instructions, samples, schema, **kwargs):
        ratings.append(samples[0]['rating'])
        if samples[0]['rating'] == 'less':
            return prefs.Profile(prefer=['报名'], reduce=['回顾']), {}, 'simulated'
        return prefs.Profile(prefer=['回顾']), {}, 'simulated'
    monkeypatch.setattr(prefs, 'json_completion', completion)
    user = {'user':'alice'}
    bob = {'user':'bob'}
    with TestClient(app) as client:
        route_search = '/web-api/information-messages/wechat/search'
        def request_search(headers, query='招生'):
            result = client.post(route_search, headers=headers, json={'query':query})
            assert result.status_code == 200, result.text
            return [item['title'] for item in result.json()['items']]
        assert client.get('/wechat-articles',headers=user).json()==[]
        assert request_search(user)[0]==candidates[0].title
        rows=client.get('/wechat-articles',headers=user).json()
        assert len(rows)==2
        article=next(r['id'] for r in rows if r['title']==candidates[0].title)
        route=f'/wechat-articles/{article}/rating'
        assert client.put(route, headers=bob,json={'rating':'less'}).status_code==404
        assert client.post('/wechat-articles',headers=user,json={'url':'https://fake.example'}).status_code==405
        assert client.post('/wechat-suggestions/confirm',headers=bob,json={'target':target}).status_code==404
        assert client.put(route, headers=user,json={'rating':'less'}).status_code==204
        assert request_search(user)[0] == candidates[1].title
        assert queries[-1] == '招生 报名'
        assert request_search(bob)[0] == candidates[0].title
        assert queries[-1] == '招生'
        assert request_search(user,'活动回顾')[0] == candidates[0].title
        assert queries[-1] == '活动回顾'
        assert client.put(route, headers=user, json={'rating':'helpful'}).status_code == 204
        assert request_search(user)[0] == candidates[0].title
        assert queries[-1] == '招生 回顾'
        assert ratings == ['less','helpful']
        assert len(client.get('/wechat-suggestions',headers=user).json()) == 1
        assert client.delete('/wechat-suggestions',params={'target':target},headers=user).status_code == 204
        request_search(user)
        assert client.get('/wechat-suggestions',headers=user).json() == []
        assert len(client.get('/wechat-suggestions',headers=bob).json()) == 1
        manual = client.get('/wechat-account-search',params={'q':'示例'},headers=user).json()
        assert manual[0]['target'] == target
        monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["camp/us01"]')
        assert client.post('/wechat-suggestions/confirm',headers=user,json={'target':target}).status_code==200
        assert client.get('/wechat-accounts',headers=user).json()[0]['target']==target
        assert store.list('bob')==[]
        async def fail(*args, **kwargs):
            raise ModelError('MODEL_UNAVAILABLE')
        monkeypatch.setattr(prefs,'json_completion',fail)
        assert client.put(route, headers=user, json={'rating':'neutral'}).status_code == 204
        assert asyncio.run(prefs.refresh(store,'alice')).prefer == ['回顾']



def test_inflight_model_cannot_replace_newer_feedback(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.sqlite3')
    with store.database() as db:
        article = db.execute("""INSERT INTO personal_wechat_articles(target,owner,source_key,label,title,url,excerpt,found)
                                VALUES('account','alice','one','学院','标题','url','摘要',1) RETURNING id""").fetchone()[0]
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only')
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def complete(config, instructions, samples, schema, **kwargs):
            calls.append(samples[0]['rating'])
            started.set()
            await release.wait()
            return prefs.Profile(prefer=[samples[0]['rating']]), {}, 'simulated'
        monkeypatch.setattr(prefs, 'json_completion', complete)
        prefs.rate(store, 'alice', article, 'less')
        first = asyncio.create_task(prefs.refresh(store, 'alice'))
        await started.wait()
        prefs.rate(store, 'alice', article, 'helpful')
        assert await prefs.refresh(store, 'alice') == prefs.Profile()
        release.set()
        assert await first == prefs.Profile()
        assert (await prefs.refresh(store, 'alice')).prefer == ['helpful']
        assert (await prefs.refresh(store, 'alice')).prefer == ['helpful']
        assert calls == ['less', 'helpful']
    asyncio.run(scenario())


def test_verified_publisher_query_precedes_learned_topics():
    profile = prefs.Profile(prefer=['报名'])
    def hit(source, account, title, bucket):
        return WeChatHit(publisher=source, follow_account=account, title=title, bucket=bucket,
                         read_status='readable', url='https://mp.weixin.qq.com/s/article')
    wanted = hit('甲学院','biz:AbCd1234','今日简讯','university')
    other = hit('乙学院招生办','biz:abcd1234','招生报名延期','selected')
    unverified = hit('甲学院','biz:AbCd1234','报名','unverified')
    candidates = [unverified, other, wanted]
    for query in ('甲学院', '甲学院 招生', 'AbCd1234', 'biz:AbCd1234'):
        assert sorted(candidates, key=lambda article: profile.relevance(article, query), reverse=True)[0] is wanted
    assert max(candidates, key=lambda article: profile.relevance(article, 'biz:abcd1234')) is other



def test_legacy_ratings_read_and_profile_version_survive_reopen(tmp_path):
    path = tmp_path/'follow.db'
    store = Store(path)
    # Build a historical fixture before opening either product store.
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        prefs.initialize(db)
        db.execute("""CREATE TABLE wechat_inbox(id INTEGER PRIMARY KEY, owner TEXT,source_key TEXT,
            label TEXT,title TEXT,url TEXT,excerpt TEXT,found INTEGER,is_read INTEGER, UNIQUE(owner,source_key))""")
        db.execute("""INSERT INTO wechat_inbox VALUES(
            42,'alice','key','source','title','https://mp.weixin.qq.com/s/id','text',100,1)""")
        db.execute("""INSERT INTO wechat_profiles VALUES('alice',3,3,NULL,0,'{"prefer":["报名"]}')""")
        prefs.initialize(db)
        assert db.execute('SELECT count(*) FROM personal_wechat_migrations').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM personal_wechat_articles').fetchone()[0] == 0
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_ratings'").fetchone()
        db.execute('CREATE TABLE wechat_ratings(article INTEGER PRIMARY KEY,rating,revision)')
        db.execute("INSERT INTO wechat_ratings VALUES(42,'helpful',3)")
    # Reopen through the application to install shared tables and consume the completed fixture.
    for _ in range(2):
        with store.database() as db:
            assert [tuple(r) for r in db.execute("""SELECT a.owner,a.is_read,r.rating,r.revision
                FROM personal_wechat_articles a JOIN personal_wechat_ratings r ON r.article=a.id""")] == [('alice',1,'helpful',3)]
        assert asyncio.run(prefs.refresh(store,'alice')).prefer == ['报名']


def test_fresh_install_only_records_server_verified_articles(tmp_path):
    store = Store(tmp_path/'fresh.db')
    hit = WeChatHit(title='article',url='https://mp.weixin.qq.com/s/item',bucket='selected',
                    read_status='readable',follow_account='biz:example01',publisher='example')
    with sqlite3.connect(store.path) as db:
        db.row_factory = sqlite3.Row
        prefs.initialize(db)
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not {'wechat_inbox','wechat_ratings','wechat_baselines'} & tables
        assert not db.execute('SELECT 1 FROM personal_wechat_migrations').fetchone()
        db.execute('CREATE TABLE wechat_ratings(article INTEGER PRIMARY KEY,rating,revision)')
        prefs.initialize(db)
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_inbox'").fetchone()
        assert not db.execute('SELECT 1 FROM personal_wechat_migrations').fetchone()
    with store.database() as db:
        for change in ({'bucket':'unverified'},{'read_status':'verification_required'},
                       {'url':'https://unrelated.example/article'},{'follow_account':None}):
            prefs.remember_articles(db,'one',[hit.model_copy(update=change)])
        assert db.execute('SELECT count(*) FROM personal_wechat_articles').fetchone()[0]==0
        prefs.remember_articles(db,'one',[hit])
        article,=db.execute('SELECT id FROM personal_wechat_articles').fetchone()
    assert prefs.rate(store,'one',article,'helpful')
    hit._article_key=('example01','9','1')
    with store.database() as db:
        prefs.remember_articles(db,'one',[hit,hit])
        assert [tuple(r) for r in db.execute("""SELECT a.id,r.rating FROM personal_wechat_articles a
                    JOIN personal_wechat_ratings r ON a.id=r.article""")] == [(article,'helpful')]


def test_delivery_and_article_read_state_survives_reopen_and_is_owner_scoped(tmp_path):
    path = tmp_path/'shared.db'
    hit = WeChatHit(title='verified',url='https://mp.weixin.qq.com/s/sample',bucket='selected',
                    read_status='readable',follow_account='biz:example01',publisher='example')
    hit._article_key=('example01','35','1')
    import json
    key = json.dumps(hit.source_key())
    # Delivery was installed first. Its row IDs are independent from article IDs.
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE wechat_inbox(id INTEGER PRIMARY KEY,owner TEXT,source_key TEXT,label TEXT,
            title TEXT,url TEXT,excerpt TEXT,found INTEGER,is_read INTEGER,UNIQUE(owner,source_key))""")
        db.executemany("INSERT INTO wechat_inbox(id,owner,source_key,is_read) VALUES(?,?,?,?)",
                       [(51,'alice',key,1),(52,'bob',key,0),(53,'bob','another-key',0)])
    def app():
        result=FastAPI()
        result.include_router(create_router(Store(path),None,lambda user=Header(...):user))
        return result
    with Store(path).database() as db:
        for owner in ('alice','bob'):
            prefs.remember_articles(db,owner,[hit])
    with TestClient(app()) as client:
        alice,=client.get('/wechat-articles',headers={'user':'alice'}).json()
        bob,=client.get('/wechat-articles',headers={'user':'bob'}).json()
        assert alice['is_read'] and not bob['is_read']
        assert client.post(f"/wechat-articles/{bob['id']}/read",headers={'user':'alice'}).status_code==404
        assert client.post(f"/wechat-articles/{bob['id']}/read",headers={'user':'bob'}).status_code==204
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT is_read FROM wechat_inbox ORDER BY id").fetchall()==[(1,),(1,),(0,)]
    with TestClient(app()) as client:
        assert client.get('/wechat-articles',headers={'user':'bob'}).json()[0]['is_read']


def test_reader_bound_short_upgrade_preserves_latest_rating_and_read(tmp_path):
    import json
    store=Store(tmp_path/'case.db')
    target='biz:example01'
    hit=WeChatHit(title='new',url='https://mp.weixin.qq.com/s/new?scene=1',
                  read_status='readable',bucket='selected',publisher='Example',follow_account=target)
    identity=('example01','31','2')
    short,canonical=json.dumps('/s/new'),json.dumps(identity)
    with store.database() as db:
        for owner in ('alice','bob'):
            prefs.remember_articles(db,owner,[hit])
        old_id=db.execute("SELECT id FROM personal_wechat_articles WHERE owner='alice'").fetchone()[0]
        # A canonical row may already exist for the same verified article.
        saved=db.execute("""INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
            VALUES(?,?,?,?,?,?,?,1) RETURNING id""",('alice',canonical,target,'Example','new',hit.url,'')).fetchone()[0]
        db.execute('CREATE TABLE IF NOT EXISTS wechat_inbox(id INTEGER PRIMARY KEY,owner,source_key,label,title,url,excerpt,found,is_read,UNIQUE(owner,source_key))')
        db.execute("INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found,is_read) VALUES(?,?,?,?,?,?,1,0)",
                   ('alice',canonical,'Example','title',hit.url,''))
    assert prefs.rate(store,'alice',saved,'less')
    assert prefs.rate(store,'alice',old_id,'helpful')
    with store.database() as db:
        assert prefs.mark_read(db,'alice',old_id)
        hit._article_key=identity
        for bad in (hit.model_copy(update={'follow_account':'biz:example02'}),
                    hit.model_copy(update={'url':'https://mp.weixin.qq.com/s/new?__biz=example02'}),
                    hit.model_copy(update={'read_status':'verification_required'})):
            assert not prefs.reconcile_verified_short_link(db,'alice',bad)
        missing=hit.model_copy()
        missing._article_key=None
        assert not prefs.reconcile_verified_short_link(db,'alice',missing)
        for bad in (('example02','31','2'),('example01','nan','2'),('example01','31','')):
            invalid=hit.model_copy()
            invalid._article_key=bad
            assert not prefs.reconcile_verified_short_link(db,'alice',invalid)
        db.execute("UPDATE personal_wechat_articles SET url=? WHERE id=?",('https://mp.weixin.qq.com/s/clone',old_id))
        prefs.reconcile_verified_short_link(db,'alice',hit)
        assert db.execute("SELECT source_key FROM personal_wechat_articles WHERE id=?",(old_id,)).fetchone()[0]==short
        db.execute("UPDATE personal_wechat_articles SET url=? WHERE id=?",('https://mp.weixin.qq.com/s/new',old_id))
        prefs.remember_articles(db,'alice',[hit])
        prefs.remember_articles(db,'alice',[hit])
    with Store(store.path).database() as db:
        assert [tuple(r) for r in db.execute("""SELECT a.id,a.is_read,r.rating,r.revision FROM personal_wechat_articles a
            JOIN personal_wechat_ratings r ON r.article=a.id WHERE a.owner='alice'""")]==[(saved,1,'helpful',2)]
        assert db.execute("SELECT is_read FROM wechat_inbox WHERE owner='alice' AND source_key=?",(canonical,)).fetchone()[0]==1
        assert tuple(db.execute("SELECT source_key,is_read FROM personal_wechat_articles WHERE owner='bob'").fetchone())==(short,0)


def test_personal_search_before_delivery_upgrades_legacy_read_only_with_publisher_proof(tmp_path):
    import json
    store=Store(tmp_path/'early.db')
    url='https://mp.weixin.qq.com/s/new'
    old=json.dumps('/s/new')
    hit=WeChatHit(title='article',url=url,bucket='selected',read_status='readable',
                  publisher='example',follow_account='biz:example01')
    hit._article_key=('example01','10','1')
    with store.database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS wechat_inbox(id INTEGER PRIMARY KEY,owner,source_key,label,title,url,excerpt,found,is_read,UNIQUE(owner,source_key))""")
    for owner,target,expected in [('alice','biz:example01',1),('bob','biz:other001',0),('unknown','',0),('new-user','biz:example01',1)]:
        follow=store.add(owner,'wechat',target or 'unknown','example',{})
        with store.database() as db:
            db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,1)',(follow,old,'article',url,''))
            db.execute('INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found,is_read) VALUES(?,?,?,?,?,?,1,1)',
                       (owner,old,'example','article',url,''))
            if owner != 'new-user':
                db.execute("""INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
                    VALUES(?,?,?,?,?,?,?,1)""",(owner,old,target,'example','article',url,''))
            prefs.remember_articles(db,owner,[hit])
        with Store(store.path).database() as db:
            assert db.execute("SELECT is_read FROM personal_wechat_articles WHERE owner=? AND source_key=?",
                              (owner,json.dumps(hit.source_key()))).fetchone()[0]==expected
            assert bool(db.execute("SELECT id FROM personal_wechat_articles WHERE owner=? AND source_key=?",
                                    (owner,old)).fetchone()) == (not expected)


def test_campus_short_upgrade_requires_original_alias_publisher_and_mapped_school(tmp_path,monkeypatch):
    import json
    from baoyan.modules.message_sources import wechat_search as search
    from baoyan.modules.message_sources.wechat import parse_article
    alias='tju_yz'
    proof=search.UNIVERSITY_WECHAT_IDS[alias]
    url='https://mp.weixin.qq.com/s/campusExample'
    issuer='issuer001'
    html = b"""<head><script>var biz = "issuer001";
var alias = "tju_yz";
var mid = "51";
var idx = "2";</script></head><h1 id="activity-name">sample</h1>
<a id="js_name">campus</a><div id="js_content">sample</div>"""
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS','{}')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','[]')
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic')
    async def results(self,query):
        return [{'title':'sample','url':url}]
    monkeypatch.setattr(search.NativeWeb,'search',results)
    monkeypatch.setattr(search.wechat,'read_article',lambda url,**kwargs:parse_article(html,url,**kwargs))
    hit,=asyncio.run(search.search_wechat('campus')).items
    assert (hit.follow_account,hit._publisher_alias,hit.verified_publisher_id,hit.evidence_url)==(alias,alias,issuer,proof)
    assert hit._article_key==(issuer,'51','2')
    old=hit.model_copy()
    old._article_key=None
    store=Store(tmp_path/'campus.db')
    with store.database() as db:
        for owner in ('one','two'):
            prefs.remember_articles(db,owner,[old])
        first=db.execute("SELECT id FROM personal_wechat_articles WHERE owner='one'").fetchone()[0]
        assert prefs.mark_read(db,'one',first)
    assert prefs.rate(store,'one',first,'helpful')
    with store.database() as db:
        for field,value in [('_publisher_alias','shsmuyzb'),('_publisher_alias',''),('_publisher_id','other0001'),
                            ('evidence_url','https://other.edu.cn'),('follow_account','shsmuyzb'),('follow_account','biz:issuer001'),
                            ('_article_key',('other0001','51','2'))]:
            bad=hit.model_copy()
            setattr(bad,field,value)
            assert not prefs.reconcile_verified_short_link(db,'one',bad)
        monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS',json.dumps({issuer:'https://other.edu.cn'}))
        assert not prefs.reconcile_verified_short_link(db,'one',hit)
        monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS',json.dumps({issuer:proof}))
        monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS',json.dumps([issuer]))
        assert not prefs.reconcile_verified_short_link(db,'one',hit)
        monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','[]')
        prefs.remember_articles(db,'one',[hit])
        assert tuple(db.execute("""SELECT a.id,a.source_key,a.is_read,r.rating FROM personal_wechat_articles a
            JOIN personal_wechat_ratings r ON r.article=a.id WHERE owner='one'""").fetchone())==(
            first,json.dumps(hit._article_key),1,'helpful')
        assert tuple(db.execute("SELECT source_key,is_read FROM personal_wechat_articles WHERE owner='two'").fetchone())==(
            json.dumps('/s/campusExample'),0)


def add_learning_article(path, owner):
    with Store(path).database() as db:
        return db.execute("""INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
            VALUES(?,'key','account','label','title','url','excerpt',1) RETURNING id""",(owner,)).fetchone()[0]


def test_learning_budget_survives_restarts_feedback_changes_and_failures(tmp_path, monkeypatch):
    path = tmp_path/'usage.db'
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only')
    monkeypatch.setenv('DAILY_AI_CALL_LIMIT','3')
    monkeypatch.setattr(prefs,'OWNER_DAILY_LEARNING_LIMIT',2)
    clock = [1_800_000_000]
    monkeypatch.setattr(prefs.time,'time',lambda:clock[0])
    alice = add_learning_article(path,'alice')
    bob = add_learning_article(path,'bob')
    calls = []
    async def completion(*args, **kwargs):
        # Another connection can already see the charge while the transport is running.
        with Store(path).database() as db:
            used, = db.execute('SELECT SUM(calls) FROM wechat_learning_usage').fetchone()
        calls.append(used)
        if len(calls)==2:
            raise ModelError('MODEL_UNAVAILABLE')
        return prefs.Profile(prefer=['报名']), {'total_tokens':19}, 'controlled'
    monkeypatch.setattr(prefs,'json_completion',completion)
    def change(owner, article, rating):
        assert prefs.rate(Store(path),owner,article,rating)
        return asyncio.run(prefs.refresh(Store(path),owner))
    assert change('alice',alice,'helpful').prefer==['报名']
    assert change('alice',alice,'less').prefer==['报名']
    clock[0] += prefs.LEASE_SECONDS+1
    for r in ['helpful','less','neutral']:
        assert change('alice',alice,r).prefer==['报名']
    assert change('bob',bob,'helpful').prefer==['报名']
    assert change('bob',bob,'less').prefer==['报名']
    assert calls==[1,2,3]
    with Store(path).database() as db:
        assert [tuple(r) for r in db.execute('SELECT owner,calls,reported_tokens FROM wechat_learning_usage ORDER BY owner')]==[
            ('alice',2,19),('bob',1,19)]
        assert db.execute('SELECT rating FROM personal_wechat_ratings WHERE article=?',(alice,)).fetchone()[0]=='neutral'
        revision, version = db.execute("SELECT revision,version FROM wechat_profiles WHERE owner='alice'").fetchone()
        assert revision==5 and version==1
    # A fresh interpreter has no process-local knowledge of any previous calls.
    import subprocess
    import sys
    subprocess.run([sys.executable,'-c',"""
import asyncio,sys
from unittest.mock import AsyncMock, patch
from pathlib import Path
from baoyan.modules.information_search import wechat_preferences as p
with patch.object(p.time,'time',return_value=int(sys.argv[2])), patch.object(p,'json_completion',new_callable=AsyncMock) as send:
    profile=asyncio.run(p.refresh(p.PersonalStore(Path(sys.argv[1])),'bob'))
    assert profile.prefer == ['报名']
    send.assert_not_awaited()
""", str(path),str(clock[0])],check=True)
    clock[0] += 86400
    assert asyncio.run(prefs.refresh(Store(path),'alice')).prefer==['报名']
    assert calls==[1,2,3,4]


def test_global_learning_capacity_is_shared_by_owners_and_connections(tmp_path,monkeypatch):
    path = tmp_path/'concurrency.db'
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only')
    monkeypatch.setenv('DAILY_AI_CALL_LIMIT','20')
    monkeypatch.setattr(prefs,'MAX_CONCURRENT_LEARNING',1)
    for owner in ('alice','bob'):
        assert prefs.rate(Store(path),owner,add_learning_article(path,owner),'helpful')
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def completion(*args,**kwargs):
            calls.append(True)
            if len(calls)==1:
                started.set()
                await release.wait()
                raise ModelError('MODEL_UNAVAILABLE')
            return prefs.Profile(prefer=['报名']),{},'controlled'
        monkeypatch.setattr(prefs,'json_completion',completion)
        first = asyncio.create_task(prefs.refresh(Store(path),'alice'))
        await started.wait()
        assert await prefs.refresh(Store(path),'bob')==prefs.Profile()
        with Store(path).database() as db:
            assert [tuple(r) for r in db.execute('SELECT owner,calls FROM wechat_learning_usage')]==[('alice',1)]
        release.set()
        assert await first==prefs.Profile()
        assert (await prefs.refresh(Store(path),'bob')).prefer==['报名']
        assert len(calls)==2
    asyncio.run(scenario())
