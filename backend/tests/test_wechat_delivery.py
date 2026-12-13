"""Exercise personal delivery through the registered periodic task and authenticated API."""
from datetime import datetime
from functools import partial
import json

from baoyan.jobs import build_queue
from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults, UNIVERSITY_WECHAT_IDS
from baoyan.modules.xiaohongshu.settings import Settings
from test_web import HEADERS, web, signup


def test_general_account_article_title_lookup(web, monkeypatch):
    from baoyan.modules.information_search import follow_api
    client, *_ = web
    hit = WeChatHit(title='读书方法与学习安排', publisher='日常阅读',
                    url='https://mp.weixin.qq.com/s/general', read_status='readable')
    hit._publisher_id = 'general01'
    hit._article_key = ('general01', '1', '1')

    async def search(query, **kwargs):
        return WeChatResults(items=[hit])

    monkeypatch.setattr(follow_api, 'search_wechat', search)
    monkeypatch.setattr(follow_api, 'university_article_links', lambda query: None)
    response = client.post('/web-api/information-search/wechat-account-lookup',
        json={'query': '读书方法与学习安排', 'mode': 'article'}, headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()[0]['label'] == '日常阅读'
    for short_title in ('读书', '读书会'):
        hit.title = short_title
        response = client.post('/web-api/information-search/wechat-account-lookup',
            json={'query': short_title, 'mode': 'article'}, headers=HEADERS)
        assert response.status_code == 200 and response.json()[0]['label'] == '日常阅读'
    assert client.post('/web-api/information-search/wechat-account-lookup',
        json={'query': '读书', 'mode': 'article'}, headers=HEADERS).json() == []
    hit.title = '读书方法与学习安排'
    hit._article_key = ('other001', '1', '1')
    assert client.post('/web-api/information-search/wechat-account-lookup',
        json={'query': '读书方法与学习安排', 'mode': 'article'}, headers=HEADERS).json() == []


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


def test_verification_confirmation_enqueues_exact_original_for_immediate_worker(web, monkeypatch):
    stamp = 1_780_000_000
    monkeypatch.setattr('time.time', lambda: stamp)
    client, task_store, _, _, account_dir, _ = web
    monkeypatch.setenv('ACCOUNT_DATA_DIR', str(account_dir))
    api = '/web-api/information-search'
    settings = Settings(data_dir=task_store.path.parent, api_key='x' * 32)
    store = Store(settings.data_dir/'information-follows.sqlite3')
    huey, _ = build_queue(settings)
    identifier = client.post(api+'/follows', headers=HEADERS,
                             json={'platform':'wechat','account':'tju_yz'}).json()['id']
    assert client.patch(api+f'/follows/{identifier}',headers=HEADERS,json={'enabled':True}).status_code==204
    first = store.claim(now=stamp)
    blocked = WeChatHit(title='Gate', url='https://mp.weixin.qq.com/s/testgate',
                        read_status='verification_required')
    reason = follow_runner.wechat_check_error([blocked], first)
    store.finish(first, [], reason, now=stamp, pause=True)
    seen = []
    async def read_original(query, **options):
        seen.append(options['direct_urls'])
        return WeChatResults(items=[])
    monkeypatch.setattr(follow_runner, 'search_wechat', read_original)
    endpoint = api+f'/follows/{identifier}/resume-verification'
    confirmation = {'token': first['lease_token']}
    assert client.post(endpoint, headers=HEADERS, json=confirmation).status_code==204
    assert client.post(endpoint, headers=HEADERS, json=confirmation).status_code==204
    task = huey.dequeue()
    assert task and task.name == 'baoyan.information_search.wechat_verification'
    for check in huey.execute(task):
        check.result(timeout=10)
    assert seen == [(blocked.url,)]
    assert huey.dequeue() is None
    assert client.get(api+'/follows',headers=HEADERS).json()['follows'][0]['verification'] is None


def test_personal_delivery_through_huey_and_inbox(web, monkeypatch):
    monkeypatch.setattr('time.time', lambda: 1_780_000_000)
    monkeypatch.setattr(follow_runner, 'run_due', partial(follow_runner.run_due, clock=lambda: 1_780_000_020))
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
        item._publisher_id = 'sample'
        item._published_at = 1_779_999_999 if slug=='old' else 1_780_000_005
        return item
    def tick(items):
        batch[:]=items
        with store.database() as db:
            db.execute('UPDATE follows SET due=0 WHERE id=? AND enabled=1',(store_id,))
        for check in task.execute():
            check.result(timeout=10)
        return client.get(api+'/wechat-inbox', headers=HEADERS).json()
    old, news = article('old','01'), article('new','02')
    news.title = '招生简章：回顾2022年的情况'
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

    monkeypatch.setattr('time.time', lambda: 1_780_000_000)
    monkeypatch.setattr(follow_runner, 'run_due', partial(follow_runner.run_due, clock=lambda: 1_780_000_020))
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
        mid = {'baseline':1,'new':2,'wrong':3,'revoked':4}[slug]
        stamp = 1_779_999_999 if slug=='baseline' else 1_780_000_005
        html = f'<head><script>var biz = "{real_id}";\nvar mid = "{mid}";\nvar idx = "1";\nvar ct = "{stamp}";</script></head><h1 id="activity-name">{slug}</h1><a id="js_name">同名号</a><div id="js_content">夏令营 <script>var biz = "fixture01";</script></div>'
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

def test_unlisted_public_publisher_lookup_confirm_and_recurring_delivery(web, monkeypatch):
    from baoyan.modules.message_sources import wechat, wechat_search
    monkeypatch.setattr('time.time', lambda: 1_780_000_000)
    monkeypatch.setattr(follow_runner, 'run_due', partial(follow_runner.run_due, clock=lambda: 1_780_000_020))

    client, task_store, _, _, accounts, alice = web
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('ACCOUNT_DATA_DIR', str(accounts))
    api = '/web-api/information-search'
    articles = 'https://mp.weixin.qq.com/s/'
    publisher = '样例大学信息学院'
    biz = 'unlisted01'
    sources = {
        'original': (biz, '1', publisher),
        'new': (biz, '2', publisher),
        'impostor': ('unlisted02', '3', '外校转载号'),
        'unproven': ('', '4', publisher),
    }
    search_results = ['impostor', 'original', 'unproven']
    official_url = 'https://grad.example.edu.cn/news/open-day'
    university_pages = []
    university_row = '信息学院'

    async def search(self, query):
        if query.endswith('site:edu.cn'):
            return [{'url': url, 'title': '院校公开汇总'} for url in university_pages]
        assert self.domains == ('mp.weixin.qq.com',) and query.endswith('site:mp.weixin.qq.com')
        return [{'url': articles + slug, 'title': '索引可能错写发布者'} for slug in search_results]

    def download_university(url, domains, **options):
        assert url == official_url
        return url, 'text/html', f'<title>样例大学招生</title><table><tr><td>{university_row}</td><td>{articles}original</td></tr></table>'.encode()

    def download(url, domains, **options):
        assert domains == ('mp.weixin.qq.com',)
        account, mid, name = sources[url.removeprefix(articles)]
        stamp=1_779_999_999 if mid=='1' else 1_780_000_005
        identity = f'var biz = "{account}";\nvar mid = "{mid}";\nvar idx = "1";\nvar ct = "{stamp}";' if account else ''
        return url, 'text/html', (f'<head><script>{identity}</script></head>'
            f'<h1 id="activity-name">{publisher} 招生公告 {mid}</h1>'
            f'<a id="js_name">{name}</a><div id="js_content">可核实的测试原文</div>').encode()

    monkeypatch.setattr(wechat_search.NativeWeb, 'search', search)
    monkeypatch.setattr(wechat, 'download', download)
    monkeypatch.setattr(wechat_search, 'download', download_university)
    lookup = client.post(api + '/wechat-account-lookup', json={'query': '样例大学 信息学院'}, headers=HEADERS)
    assert lookup.status_code == 200, lookup.text
    assert lookup.json() == [{'publisher_id': biz, 'label': publisher, 'title': f'{publisher} 招生公告 1',
                             'url': articles + 'original', 'official_evidence_url': None, 'discovery_url': None}]
    lookup = client.post(api + '/wechat-account-lookup', json={'query': '完全不同学校'}, headers=HEADERS)
    assert lookup.status_code == 200 and lookup.json() == []
    title_lookup = client.post(api + '/wechat-account-lookup',
        json={'query': f'{publisher} 招生公告 1', 'mode': 'article'}, headers=HEADERS)
    assert title_lookup.status_code == 200 and [r['publisher_id'] for r in title_lookup.json()] == [biz]
    wrong_title = client.post(api + '/wechat-account-lookup',
        json={'query': '完全不同的文章标题', 'mode': 'article'}, headers=HEADERS)
    assert wrong_title.status_code == 200 and wrong_title.json() == []
    unverified_title = client.post(api + '/wechat-account-lookup',
        json={'query': f'{publisher} 招生公告 4', 'mode': 'article'}, headers=HEADERS)
    assert unverified_title.status_code == 200 and unverified_title.json() == []
    search_results.clear()
    university_pages.append(official_url)
    university_row = '另一所大学信息学院'
    sources['original'] = (biz, '1', '另一所大学信息学院')
    ambiguous = client.post(api + '/wechat-account-lookup', json={'query': publisher}, headers=HEADERS)
    assert ambiguous.status_code == 200 and ambiguous.json() == []
    university_row = '信息学院'
    sources['original'] = (biz, '1', 'Information School')
    fallback = client.post(api + '/wechat-account-lookup', json={'query': publisher}, headers=HEADERS)
    sources['original'] = (biz, '1', publisher)
    assert fallback.json()[0]['publisher_id'] == biz and fallback.json()[0]['official_evidence_url'] is None
    assert fallback.json()[0]['discovery_url'] == official_url
    original_lookup = client.post(api + '/wechat-account-lookup', json={'query': articles + 'original'}, headers=HEADERS)
    assert original_lookup.status_code == 200 and original_lookup.json()[0]['publisher_id'] == biz
    save = {'url': articles + 'original', 'expected_publisher_id': biz, 'enable_on_create': False}
    assert client.post(api + '/wechat-article-follows', json={**save, 'expected_publisher_id': 'impostor0'}, headers=HEADERS).status_code == 422
    assert client.post(api + '/wechat-article-follows', json={'url': articles + 'original'}, headers=HEADERS).status_code == 422
    assert client.post(api + '/wechat-article-follows', json={**save, 'url': articles + 'unproven'}, headers=HEADERS).status_code == 422
    assert client.get(api + '/follows', headers=HEADERS).json()['follows'] == []
    response = client.post(api + '/wechat-article-follows', json=save, headers=HEADERS)
    assert response.status_code == 200, response.text
    follow_id = response.json()['id']
    assert client.post(api + '/wechat-article-follows', json=save, headers=HEADERS).json() == {'id': follow_id}
    row, = client.get(api + '/follows', headers=HEADERS).json()['follows']
    assert row['label'] == publisher and row['recurring_available'] and not row['enabled']
    assert client.patch(api + '/follows/' + follow_id,
                        json={'enabled': True, 'recurring': True}, headers=HEADERS).status_code == 204

    settings = Settings(task_store.path.parent, 'x' * 32)
    store = Store(settings.data_dir/'information-follows.sqlite3')
    huey, _ = build_queue(settings)
    task, = [item for item in huey.read_periodic(datetime(2026,12,1,10,7))
             if item.name == 'baoyan.information_search.follows']

    def tick(slugs):
        search_results[:] = slugs
        with store.database() as db:
            db.execute('UPDATE follows SET due=0 WHERE id=?', (follow_id,))
        for check in task.execute():
            check.result(timeout=10)
        return client.get(api + '/wechat-inbox', headers=HEADERS).json()

    assert not tick(['impostor'])
    with store.database() as db:
        assert db.execute('SELECT 1 FROM wechat_delivery_cursors WHERE follow_id=?', (follow_id,)).fetchone()
    notice, = tick(['original', 'impostor', 'new'])
    assert notice['url'] == articles + 'new' and not notice['is_read']
    assert tick(['original', 'new']) == [notice]
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'lookup-other@example.com')
    assert client.get(api + '/follows', headers=HEADERS).json()['follows'] == []
    assert client.get(api + '/wechat-inbox', headers=HEADERS).json() == []
    assert client.patch(api + '/follows/' + follow_id,
                        json={'enabled': False, 'recurring': False}, headers=HEADERS).status_code == 404

def test_unlisted_publisher_search_respects_platform_verification(monkeypatch):
    import asyncio

    from baoyan.web_sources import WebError

    options = {'publisher_id': 'unlisted01', 'short_links': {}}
    criteria = {'name': 'Publisher'}

    async def never_search_another_source(*args, **kwargs):
        raise AssertionError('A verification response ends this scheduled check.')

    monkeypatch.setattr(follow_runner, 'university_article_links', never_search_another_source)

    async def restricted(*args, **kwargs):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')

    monkeypatch.setattr(follow_runner, 'search_wechat', restricted)
    try:
        asyncio.run(follow_runner.search_unlisted_publisher(criteria, options))
    except WebError as error:
        assert error.code == 'OFFICIAL_ACCESS_RESTRICTED'
    else:
        raise AssertionError('The platform restriction must be preserved.')

    async def verification(*args, **kwargs):
        return WeChatResults(items=[WeChatHit(title='Verification', url='https://mp.weixin.qq.com/s/testgate',
                                              read_status='verification_required')])

    monkeypatch.setattr(follow_runner, 'search_wechat', verification)
    result = asyncio.run(follow_runner.search_unlisted_publisher(criteria, options))
    assert follow_runner.wechat_check_error(result.items) == 'VERIFICATION_REQUIRED'

    async def one_reference(*args, **kwargs):
        return ['https://mp.weixin.qq.com/s/testgate']

    async def no_primary_hit_then_gate(*args, **kwargs):
        return await verification() if kwargs.get('direct_urls') else WeChatResults(items=[])

    monkeypatch.setattr(follow_runner, 'university_article_links', one_reference)
    monkeypatch.setattr(follow_runner, 'search_wechat', no_primary_hit_then_gate)
    second = asyncio.run(follow_runner.search_unlisted_publisher(criteria, options))
    assert follow_runner.wechat_check_error(second.items) == 'VERIFICATION_REQUIRED'

    async def no_primary_hit_then_restriction(*args, **kwargs):
        return await restricted() if kwargs.get('direct_urls') else WeChatResults(items=[])

    monkeypatch.setattr(follow_runner, 'search_wechat', no_primary_hit_then_restriction)
    try:
        asyncio.run(follow_runner.search_unlisted_publisher(criteria, options))
    except WebError as error:
        assert error.code == 'OFFICIAL_ACCESS_RESTRICTED'
    else:
        raise AssertionError('The restriction of an indexed public reference must be preserved.')
