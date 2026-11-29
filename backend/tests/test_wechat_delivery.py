"""Exercise personal delivery through the registered periodic task and authenticated API."""
from datetime import datetime
import json

from baoyan.jobs import build_queue
from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults, UNIVERSITY_WECHAT_IDS
from baoyan.modules.xiaohongshu.settings import Settings
from test_web import HEADERS, web, signup


def test_legacy_shared_reads_require_unambiguous_owner_publisher_and_original(tmp_path):
    from baoyan.modules.information_search import wechat_preferences as prefs
    store = prefs.PersonalStore(tmp_path/'reads.db')
    key, url = json.dumps('/s/legacy'), 'https://mp.weixin.qq.com/s/legacy'
    target = 'tju_yz'
    source = store.add('alice','wechat',target,'campus',{})
    clone = store.add('alice','wechat','other','other',{})
    with store.database() as db:
        article = db.execute("""INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found)
            VALUES('alice',?,?, 'campus','article',?,'',1) RETURNING id""",(key,target,url)).fetchone()[0]
        db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found)
                      VALUES('alice',?,'campus','article',?,'',1)""",(key,url))
        assert prefs.mark_read(db,'alice',article)
        def inbox_read():
            return db.execute("SELECT is_read FROM wechat_inbox WHERE owner='alice'").fetchone()[0]

        assert not inbox_read()
        for follow in (clone,source):
            db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)', (follow,key,'article',url,'',1))
            prefs.sync_legacy_reads(db,'alice')
            assert not inbox_read()
        db.execute('DELETE FROM follow_evidence WHERE follow_id=?', (clone,))
        db.execute("UPDATE follow_evidence SET url=url||'?__biz=wrong'")
        prefs.sync_legacy_reads(db,'alice')
        assert not inbox_read()
        db.execute('UPDATE follow_evidence SET url=?', (url,))
        prefs.sync_legacy_reads(db,'alice')
        assert inbox_read()


def test_topic_inbox_migration_preserves_personal_source_and_owner_boundaries(tmp_path):
    from baoyan.modules.information_search.wechat_preferences import PersonalStore

    path = tmp_path / 'upgrade.db'
    store = Store(path)
    topic = store.add('alice', 'wechat', 'topic-discovery:招生', '公开发现', {'topic': '招生'})
    alice_source = store.add('alice', 'wechat', 'tju_yz', '天大研招', {'account': 'tju_yz'})
    bob_source = store.add('bob', 'wechat', 'tju_yz', '天大研招', {'account': 'tju_yz'})
    topic_key, personal_key = (json.dumps(path) for path in ('/s/topiconly', '/s/personalandtopic'))

    with store.database() as db:
        db.execute("""CREATE TABLE wechat_ratings(article INTEGER PRIMARY KEY REFERENCES wechat_inbox(id)
            ON DELETE CASCADE,rating TEXT NOT NULL,revision INTEGER NOT NULL)""")
        for owner, key, link, evidence, rating, revision in (
            ('alice', topic_key, 'topiconly', [topic], 'less', 3),
            ('alice', personal_key, 'personalandtopic', [topic, alice_source], 'helpful', 4),
            ('bob', topic_key, 'topiconly', [bob_source], 'neutral', 5),
        ):
            url = 'https://mp.weixin.qq.com/s/' + link
            for follow_id in evidence:
                db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)', (follow_id,key,link,url,'摘要',1))
            article = db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found,is_read)
                VALUES(?,?,?,?,?,?,?,1) RETURNING id""", (owner,key,'来源',link,url,'摘要',1)).fetchone()[0]
            db.execute('INSERT INTO wechat_ratings VALUES(?,?,?)', (article,rating,revision))

    for _ in range(2):
        with PersonalStore(path).database() as db:
            assert [tuple(row) for row in db.execute("""SELECT a.owner,a.source_key,a.target,a.is_read,r.rating,r.revision
                FROM personal_wechat_articles a JOIN personal_wechat_ratings r ON r.article=a.id
                ORDER BY a.owner,a.source_key""")] == [
                    ('alice', personal_key, 'tju_yz', 1, 'helpful', 4),
                    ('bob', topic_key, 'tju_yz', 1, 'neutral', 5),
                ]
            assert db.execute('SELECT count(*) FROM personal_wechat_articles').fetchone()[0] == 2
            assert db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0] == 3
            assert db.execute('SELECT count(*) FROM wechat_ratings').fetchone()[0] == 3


def test_personal_delivery_through_huey_and_inbox(web, monkeypatch):
    client, task_store, _, _, account_dir, alice = web
    monkeypatch.setenv('ACCOUNT_DATA_DIR', str(account_dir))
    api = '/web-api/information-search'
    settings = Settings(data_dir=task_store.path.parent, api_key='x' * 32)
    store = Store(settings.data_dir/'information-follows.sqlite3')
    huey, _ = build_queue(settings)
    task, = [t for t in huey.read_periodic(datetime(2026,11,22,10,7)) if t.name=='baoyan.information_search.follows']
    store_id = client.post(api+'/follows', headers=HEADERS,json={'platform':'wechat','account':'tju_yz'}).json()['id']
    assert client.patch(api+'/follows/'+store_id,headers=HEADERS,json={'enabled':True,'recurring':True}).status_code==204
    batch = []
    calls = []
    async def search(query, *, campus_alias):
        assert campus_alias == 'tju_yz'
        calls.append(query)
        return WeChatResults(items=batch)
    monkeypatch.setattr(follow_runner,'search_wechat',search)
    def article(slug, mid):
        item = WeChatHit(title=slug,url='https://mp.weixin.qq.com/s/'+slug,read_status='readable',
                         bucket='university',follow_account='tju_yz',evidence_url=UNIVERSITY_WECHAT_IDS['tju_yz'])
        item._article_key = ('sample',mid,'1')
        return item
    def tick(items):
        batch[:]=items
        with store.database() as db:
            db.execute('UPDATE follows SET due=0 WHERE id=? AND enabled=1',(store_id,))
        task.execute()
        return client.get(api+'/wechat-inbox', headers=HEADERS).json()
    old, news = article('old','01'), article('new','02')
    news.title = '2022 年已发布的历史招生简章'
    assert not tick([]) and not tick([old])
    assert not tick([old])
    row, = tick([old,news])
    assert row['url']==news.url and not row['is_read']
    assert row['title'] == news.title and row['found'] > 1700000000 and 'published' not in row
    with store.database() as db:
        assert db.execute('SELECT source_key FROM wechat_inbox').fetchone()[0]==json.dumps(news.source_key())
        from baoyan.modules.information_search.wechat_preferences import PersonalStore
        with PersonalStore(store.path).database():
            pass
        owner = db.execute('SELECT owner FROM wechat_inbox').fetchone()[0]
        for person in (owner,'bob'):
            db.execute('INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found,is_read) '
                       'VALUES(?,?,?,?,?,?,?,?,0)',(person,json.dumps(news.source_key()),'tju_yz','学校',news.title,news.url,'',1))
    assert client.post(api+'/wechat-inbox/'+str(row['id'])+'/read',headers=HEADERS).status_code==204
    with store.database() as db:
        assert [tuple(r) for r in db.execute('SELECT owner,is_read FROM personal_wechat_articles ORDER BY is_read DESC')]==[(owner,1),('bob',0)]
    assert tick([news])[0]['is_read'] and client.get(api+'/wechat-inbox?unread=true',headers=HEADERS).json()==[]
    already_read = article('seen-in-account','07')
    with store.database() as db:
        db.execute('INSERT INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found,is_read) '
                   'VALUES(?,?,?,?,?,?,?,?,1)',(owner,json.dumps(already_read.source_key()),'tju_yz','学校',already_read.title,already_read.url,'',1))
    assert all(item['is_read'] for item in tick([already_read,news]))
    client.patch(api+'/follows/'+store_id,headers=HEADERS,json={'enabled':False})
    tick([article('skipped','03')])
    client.delete(api+'/follows/'+store_id,headers=HEADERS)
    tick([article('removed','04')])
    assert len(calls)==6
    signup(client,account_dir,'second@example.com')
    assert client.get(api+'/wechat-inbox',headers=HEADERS).json()==[]
    assert client.post(api+'/wechat-inbox/'+str(row['id'])+'/read',headers=HEADERS).status_code==404


def test_previous_verified_publisher_baseline_can_supply_delivery_cursor(tmp_path, monkeypatch):
    store = Store(tmp_path/'upgrade.sqlite3')
    owner='alice'
    old=('verified','旧文章','https://mp.weixin.qq.com/s/old','摘要')
    news=('new','新文章','https://mp.weixin.qq.com/s/new','摘要')
    identifier=store.add(owner,'wechat','biz:selected01','公众号',{'publisher_id':'selected01'})
    with store.database() as db:
        db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)',(identifier,*old,1))
        db.execute('INSERT INTO wechat_baselines VALUES(?,?)',(identifier,old[0]))
        db.execute('UPDATE follows SET enabled=1,due=NULL,last_checked=1 WHERE id=?',(identifier,))
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["selected01"]')
    assert store.list(owner)[0]['baseline_ready']
    assert not store.list(owner)[0]['recurring_enabled']
    assert store.claim(now=2**32) is None
    with store.database() as db:
        db.execute('UPDATE follows SET due=0 WHERE id=?',(identifier,))
    assert store.claim(now=2**32) is None
    assert not store.toggle('bob',identifier,True,recurring=True)
    assert store.toggle(owner,identifier,True,recurring=True)
    claim = store.claim(now=2**32)
    assert claim and claim['id'] == identifier
    store.finish(claim,[old,news],None,now=5)
    store.finish(claim,[old,news],None,now=6)
    with store.database() as db:
        assert [r[0] for r in db.execute('SELECT title FROM wechat_inbox')]==['新文章']


def test_saved_publisher_requires_original_identity_and_live_permission(tmp_path, monkeypatch):
    from baoyan.modules.message_sources import wechat_search

    store = Store(tmp_path/'publisher.sqlite3')
    target = 'fixture01'
    identifier = store.add('alice', 'wechat', 'biz:'+target, '同名号',
                           {'name':'同名号','publisher_id':target,'selected_only':True})
    assert store.claim(now=2**32) is None
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["fixture01","other0001"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS','{}')
    assert not store.toggle('bob',identifier,True,recurring=True)
    assert store.toggle('alice',identifier,True,recurring=True)
    slugs = []
    requests = []
    revoke = False
    async def search(_web, query):
        assert '同名号' in query
        return [{'title':'同名号发布','url':'https://mp.weixin.qq.com/s/'+slug} for slug in slugs]
    def download(url, domains, *, max_bytes, check_redirect):
        slug=url.rsplit('/',1)[-1]
        requests.append(slug)
        real_id = 'other0001' if slug=='wrong' else 'fixture01'
        if revoke:
            monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["other0001"]')
        html = f'<head><script>var biz = "{real_id}";</script></head><h1 id="activity-name">{slug}</h1><a id="js_name">同名号</a><div id="js_content">夏令营 <script>var biz = "fixture01";</script></div>'
        check_redirect(url)
        return url, 'text/html', html.encode()
    monkeypatch.setattr(wechat_search.NativeWeb,'search',search)
    monkeypatch.setattr(wechat_search.wechat,'download',download)
    def tick(*items):
        slugs[:]=items
        with store.database() as db:
            db.execute('UPDATE follows SET due=0 WHERE id=? AND enabled=1',(identifier,))
        follow_runner.run_due(store,task_store=None,xhs_enabled=False,owner_active=lambda _:True)
    tick('wrong')
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_delivery_cursors').fetchone()
    tick('wrong','baseline')
    tick('wrong','new')
    tick('new')
    revoke=True
    tick('revoked')
    with store.database() as db:
        assert [tuple(row) for row in db.execute('SELECT owner,title FROM wechat_inbox')]==[('alice','new')]
        assert {row[0] for row in db.execute('SELECT title FROM follow_evidence')}=={'baseline','new'}
    assert not store.list('alice')[0]['enabled'] and store.list('alice')[0]['error']=='FOLLOW_TARGET_INVALID'
    count=len(requests)
    tick('inactive')
    assert len(requests)==count


def test_merge_legacy_inbox_keys_preserves_latest_rating_for_later_migration(tmp_path):
    store = Store(tmp_path/'old.sqlite3')
    old_key = json.dumps('/s/short')
    new_key = json.dumps(['fixture01','1','1'])
    url = 'https://mp.weixin.qq.com/s/short'
    identifier = store.add('alice','wechat','tju_yz','高校',{'account':'tju_yz'})
    with store.database() as db:
        db.execute("""CREATE TABLE wechat_ratings(article INTEGER PRIMARY KEY REFERENCES wechat_inbox(id)
                      ON DELETE CASCADE,rating TEXT NOT NULL,revision INTEGER NOT NULL)""")
        for owner in ('alice','bob'):
            for key,score,rev,read in ((new_key,'neutral',1,0),(old_key,'helpful',2,1)):
                article=db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found,is_read)
                    VALUES(?,?,?,?,?,?,?,?) RETURNING id""",(owner,key,'学校','通知',url,'招生',1,read)).fetchone()[0]
                db.execute('INSERT INTO wechat_ratings VALUES(?,?,?)',(article,score,rev))
    store.toggle('alice',identifier,True,recurring=True)
    batch=store.claim(now=2**32)
    with store.database() as db:
        db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)',(identifier,old_key,'通知',url,'招生',1))
    hit=WeChatHit(title='通知',url=url,read_status='readable',bucket='university',follow_account='tju_yz')
    hit._publisher_alias='tju_yz'
    hit.evidence_url=UNIVERSITY_WECHAT_IDS['tju_yz']
    hit._article_key=('fixture01','1','1')
    hit._publisher_id='fixture01'
    from baoyan.modules.information_search import wechat_delivery
    # URL alone, another publisher, or a cloned host cannot upgrade the owner's old read/rating.
    for provided_id, original_key, stored_url in (
            ('fixture01',None,url),('foreign01',('fixture01','1','1'),url),
            ('fixture01',('fixture01','1','1'),'https://example.org/s/short')):
        hit._publisher_id,hit._article_key=provided_id,original_key
        follow_runner.wechat_evidence(batch,[hit])
        with store.database() as db:
            db.execute('UPDATE follow_evidence SET url=? WHERE follow_id=?',(stored_url,identifier))
            wechat_delivery.normalize_key(db,batch,new_key,url)
            assert db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',('alice',)).fetchone()[0]==2
    with store.database() as db:
        db.execute('UPDATE follow_evidence SET url=? WHERE follow_id=?',(url,identifier))
    hit._publisher_id,hit._article_key='fixture01',('fixture01','1','1')
    for alias,proof in (('',hit.evidence_url),('wrong_alias',hit.evidence_url),('tju_yz',None)):
        hit._publisher_alias,hit.evidence_url=alias,proof
        follow_runner.wechat_evidence(batch,[hit])
        with store.database() as db:
            wechat_delivery.normalize_key(db,batch,new_key,url)
            assert db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',('alice',)).fetchone()[0]==2
    hit._publisher_alias,hit.evidence_url='tju_yz',UNIVERSITY_WECHAT_IDS['tju_yz']
    hit.follow_account='biz:fixture01'
    follow_runner.wechat_evidence(batch,[hit])
    with store.database() as db:
        wechat_delivery.normalize_key(db,batch,new_key,url)
        assert db.execute('SELECT count(*) FROM wechat_inbox WHERE owner=?',('alice',)).fetchone()[0]==2
    hit.follow_account='tju_yz'
    evidence=follow_runner.wechat_evidence(batch,[hit])
    store.finish(batch,evidence,None,now=2**32)
    with store.database() as db:
        def ratings(owner):
            return [tuple(r) for r in db.execute("""SELECT source_key,is_read,rating,revision
                    FROM wechat_inbox i JOIN wechat_ratings r ON r.article=i.id WHERE owner=? ORDER BY revision""",(owner,))]
        assert ratings('alice')==[(new_key,1,'helpful',2)]
        assert ratings('bob')==[(new_key,0,'neutral',1),(old_key,1,'helpful',2)]
