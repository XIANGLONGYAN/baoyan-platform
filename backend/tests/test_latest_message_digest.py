import json
from datetime import datetime
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.message_sources import digest_model
from baoyan.modules.message_sources.latest import SHANGHAI, create_router, latest
from baoyan.modules.official_notices.store import NoticeStore


def test_keyword_digest_merges_platform_aliases_without_merging_same_titles(tmp_path):
    import sqlite3
    from contextlib import closing

    path = tmp_path / 'messages.db'
    note = '0123456789abcdef01234567'
    links = [
        ('web', 'https://zhihu.com/question/123/answer/456?share=1'),
        ('zhihu', 'https://www.zhihu.com/question/123/answer/456'),
        ('zhihu', 'https://www.zhihu.com/question/123/answer/457'),
        ('xiaohongshu', f'https://www.xiaohongshu.com/explore/{note}'),
        ('web', f'https://www.xiaohongshu.com/discovery/item/{note}?from=share'),
        ('web', 'https://example.edu.cn/news?id=1'),
        ('web', 'https://example.edu.cn/news?id=2'),
        ('diandian', f'https://www.xiaohongshu.com/search_result/{note}/detail'),
        ('web', 'https://www.xiaohongshu.com/explore/0123456789abcdef01234568/detail'),
    ]
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE keyword_deliveries(owner TEXT,channel TEXT,received INTEGER,title TEXT,url TEXT)')
        db.executemany("INSERT INTO keyword_deliveries VALUES('a',?,?,'同名通知',?)",
                       [(channel, i, url) for i, (channel, url) in enumerate(links)])
        db.commit()
    feed = latest(None, tmp_path / 'follows.db', 'a', 'wechat', message_path=path)
    assert [i.url for i in feed.items] == [links[i][1] for i in (8, 7, 6, 5, 2, 1)]


def insert_notice(store, owner, identifier, received):
    url = 'https://example.edu/' + identifier
    body = json.dumps({'data': {'title': identifier}, 'source': {'url': url}})
    with store.db() as db:
        db.execute('INSERT INTO notices VALUES(?,?,?,?,?,?)', (identifier, owner, url, 1, 0, body))
        db.execute('INSERT INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                   (identifier, owner, identifier, 1, '大学', '学院', 'new', received))


def test_shanghai_midnight_and_owner(tmp_path):
    store = NoticeStore(tmp_path/'notices.db')
    store.init()
    for identifier, owner, time in [('yesterday','a','2026-12-02T15:59:59Z'),
            ('today','a','2026-12-02T16:00:00Z'),('tomorrow','a','2026-12-03T16:00:00Z'),
            ('other','b','2026-12-02T18:00:00Z')]:
        insert_notice(store, owner, identifier, time)
    result = latest(store,tmp_path/'follows.db','a','official',datetime(2026,12,3,12,tzinfo=SHANGHAI))
    assert [item.title for item in result.items] == ['today']


def test_official_digest_uses_the_last_delivered_revision(tmp_path):
    store = NoticeStore(tmp_path/'notices.db')
    store.init()
    received = datetime(2026,12,3,12,tzinfo=SHANGHAI)
    insert_notice(store, 'a', 'notice', received.isoformat())
    url = 'https://example.edu/notice'

    def body(title):
        return json.dumps({'data': {'title': title}, 'source': {'url': url}})

    with store.db() as db:
        db.executemany('INSERT INTO notice_versions VALUES(?,?,?,?)', [
            ('notice', 'a', 1, body('first delivery')),
            ('notice', 'a', 2, body('second delivery')),
            ('notice', 'a', 3, body('manual edit')),
        ])
        db.execute('UPDATE notices SET revision=3,body=? WHERE id=?', (body('manual edit'), 'notice'))
        db.execute('INSERT INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                   ('second', 'a', 'notice', 2, '大学', '学院', 'updated', received.isoformat()))

    result = latest(store,tmp_path/'follows.db','a','official',received)
    assert [(item.title, item.url) for item in result.items] == [('second delivery', url)]


def test_official_digest_resolves_publication_to_latest_matching_snapshot(tmp_path):
    store = NoticeStore(tmp_path/'notices.db')
    store.init()
    received = datetime(2026, 12, 15, 5, tzinfo=SHANGHAI)
    insert_notice(store, 'a', 'notice', received.isoformat())
    url = 'https://example.edu/notice'
    with store.db() as db:
        for revision, published, title in [(1, 1, '初版'), (2, 1, '补充信息'), (3, 2, '修订版'), (4, 3, '尚未投递')]:
            snapshot = json.dumps({'data': {'title': title}, 'source': {'url': url}})
            db.execute('INSERT INTO notice_versions VALUES(?,?,?,?)', ('notice', 'a', revision, snapshot))
            db.execute('INSERT INTO notice_publications VALUES(?,?,?,?,?)', ('a', 'notice', revision, str(published), published))
        db.execute('UPDATE notices SET revision=4, body=? WHERE id=?', (snapshot, 'notice'))
        db.execute('INSERT INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                   ('update', 'a', 'notice', 2, '大学', '学院', 'updated', received.isoformat()))
    result = latest(store, tmp_path/'follows.db', 'a', 'official', received)
    assert [(item.title, item.url) for item in result.items] == [('修订版', url)]


def test_summary_cache_failure_and_empty(tmp_path, monkeypatch):
    store = NoticeStore(tmp_path/'notices.db')
    store.init()
    app = FastAPI()
    app.include_router(create_router(store,tmp_path/'follows.db',tmp_path/'messages.db',lambda:'a'))
    client = TestClient(app)
    route = '/web-api/information-messages/latest'
    def get():
        return client.get(route,params={'channel':'official'}).json()
    def summarize(version):
        return client.post(route+'/summary',params={'channel':'official','version':version})
    empty = get()
    assert empty['items'] == [] and summarize(empty['version']).json() == {'text':''}
    insert_notice(store,'a','published',datetime.now(SHANGHAI).isoformat())
    assert summarize(empty['version']).status_code == 409
    result = get()
    async def arrives_during_summary(items):
        insert_notice(store,'a','second',datetime.now(SHANGHAI).isoformat())
        return '过时的单条摘要'
    monkeypatch.setattr(digest_model,'summarize',arrives_during_summary)
    stale = summarize(result['version'])
    assert stale.status_code == 409 and stale.json()['detail']['code'] == 'DIGEST_CHANGED'
    result = get()
    assert len(result['items']) == 2
    async def fail(items):
        raise ValueError()
    monkeypatch.setattr(digest_model,'summarize',fail)
    assert summarize(result['version']).status_code == 503
    assert get() == result
    calls = []
    async def succeed(items):
        calls.append(items)
        return '摘要'
    monkeypatch.setattr(digest_model,'summarize',succeed)
    for _ in range(2):
        assert summarize(result['version']).json() == {'text':'摘要'}
    assert len(calls) == 1

def test_followed_originals_are_visible_on_first_visit_without_making_deliveries(tmp_path):
    from baoyan.modules.information_search.wechat_preferences import PersonalStore
    from baoyan.modules.message_sources.wechat_history import follow_history_sql

    path = tmp_path / 'follow.db'
    store = PersonalStore(path)
    with store.database() as db:
        for number, (owner, platform, target) in enumerate([
            ('alice', 'wechat', 'biz:publisher01'), ('bob', 'wechat', 'biz:publisher02'),
            ('alice', 'wechat', 'discovery:public'), ('alice', 'wechat', 'topic-discovery:topic'),
            ('alice', 'zhihu', 'unrelated'), ('alice', 'wechat', 'biz:publisher06'),
        ], start=1):
            db.execute("INSERT INTO follows(id,owner,platform,target,label,criteria) VALUES(?,?,?,?,?,?)",
                       (str(number), owner, platform, target, f'账号{number}', '{}'))
            key = json.dumps([f'publisher0{number}', '12', '1'])
            db.execute("INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)",
                       (str(number), key, f'文章{number}', f'https://mp.weixin.qq.com/s/post{number}', '摘录', 100 + number))
    first = latest(None, path, 'alice', 'wechat')
    assert [(i.title, i.source) for i in first.items] == [('文章6', '账号6'), ('文章1', '账号1')]
    assert all(item.url.endswith('post' + item.title[-1]) for item in first.items)
    assert [i.title for i in latest(None, path, 'bob', 'wechat').items] == ['文章2']
    assert not latest(None, path, 'other', 'wechat').items
    with store.database() as db:
        assert db.execute("SELECT COUNT(*) FROM wechat_inbox").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM personal_wechat_articles").fetchone()[0] == 0
        db.execute("INSERT OR IGNORE INTO personal_wechat_articles(owner,source_key,target,label,title,url,excerpt,found) "
                   + follow_history_sql(), ('alice',))
        assert db.execute("SELECT COUNT(*) FROM personal_wechat_articles").fetchone()[0] == 2
    assert latest(None, path, 'alice', 'wechat') == first
    with store.database() as db:
        assert db.execute("SELECT COUNT(*) FROM wechat_inbox").fetchone()[0] == 0


def test_wechat_history_survives_empty_inbox_and_remains_private(tmp_path):
    import sqlite3
    from contextlib import closing
    follow_path = tmp_path / 'follows.db'
    with closing(sqlite3.connect(follow_path)) as db:
        for table in ('personal_wechat_articles', 'wechat_inbox'):
            db.execute(f'CREATE TABLE {table}(id INTEGER PRIMARY KEY,owner TEXT,found INTEGER,title TEXT,label TEXT,url TEXT)')
        db.execute("INSERT INTO personal_wechat_articles VALUES(1,'a',100,'历史文章','甲公众号','https://example.com/old')")
        db.execute("INSERT INTO personal_wechat_articles VALUES(2,'b',150,'其他用户文章','乙公众号','https://example.com/private')")
        db.commit()
        initial = latest(None,follow_path,'a','wechat')
        assert [item.title for item in initial.items] == ['历史文章']
        db.execute("INSERT INTO wechat_inbox VALUES(1,'a',100,'历史文章','甲公众号','https://example.com/old')")
        db.commit()
    assert latest(None,follow_path,'a','wechat').version == initial.version


def test_wechat_digest_joins_verified_short_and_long_links_without_merging_siblings(tmp_path):
    from contextlib import closing
    import sqlite3

    path = tmp_path/'follows.db'
    first = json.dumps(['publisher01', '123', '1'])
    sibling = json.dumps(['publisher01', '123', '2'])
    other = json.dumps(['publisher02', '123', '1'])
    long = 'https://mp.weixin.qq.com/s?__biz=publisher01&mid=123&idx=1'
    short = 'https://mp.weixin.qq.com/s/first'
    with closing(sqlite3.connect(path)) as db:
        for table in ('personal_wechat_articles', 'wechat_inbox'):
            db.execute(f'CREATE TABLE {table}(id INTEGER PRIMARY KEY,owner TEXT,found INTEGER,title TEXT,label TEXT,url TEXT,source_key TEXT)')
        db.execute('CREATE TABLE wechat_inbox_backfills(inbox_id INTEGER PRIMARY KEY, collected_at INTEGER)')
        db.execute("INSERT INTO wechat_inbox_backfills VALUES(1,300)")
        db.executemany("INSERT INTO personal_wechat_articles VALUES(?,?,?,'通知','同名公众号',?,?)", [
            (1, 'a', 200, long, first),
            (2, 'a', 205, 'https://mp.weixin.qq.com/s/second', sibling),
            (3, 'a', 215, 'https://mp.weixin.qq.com/s/third', other),
            (4, 'b', 400, long, first),
        ])
        db.executemany("INSERT INTO wechat_inbox VALUES(?,'a',?,'通知','同名公众号',?,?)", [
            (1, 100, short, first),
            (2, 110, 'https://mp.weixin.qq.com/s/second', sibling),
            (3, 120, 'https://mp.weixin.qq.com/s/third?scene=1', other),
        ])
        db.commit()
    assert [item.url for item in latest(None,path,'a','wechat').items] == [
        short, 'https://mp.weixin.qq.com/s/third', 'https://mp.weixin.qq.com/s/second',
    ]
    assert [item.url for item in latest(None,path,'b','wechat').items] == [long]


def test_wechat_digest_prefers_verified_identity_over_conflicting_or_legacy_links(tmp_path):
    from contextlib import closing
    import sqlite3

    path = tmp_path/'follows.db'
    first = json.dumps(['publisher01', '123', '1'])
    other = json.dumps(['publisher02', '123', '1'])
    short = 'https://mp.weixin.qq.com/s/first'
    query = '?__biz=publisher01&mid=123&idx=1'
    long = 'https://mp.weixin.qq.com/s' + query
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE personal_wechat_articles(id INTEGER PRIMARY KEY,owner TEXT,found INTEGER,title TEXT,label TEXT,url TEXT,source_key TEXT)')
        db.execute('CREATE TABLE wechat_inbox(id INTEGER PRIMARY KEY,owner TEXT,found INTEGER,title TEXT,label TEXT,url TEXT)')
        db.executemany("INSERT INTO personal_wechat_articles VALUES(?,'a',?,?,'公众号',?,?)", [
            (1, 100, 'first verified', short, first),
            (2, 110, 'other verified', 'https://mp.weixin.qq.com/s/other', other),
            (3, 210, 'conflicting long', long, other),
            (4, 220, 'conflicting short', short + query, other),
            (5, 230, 'different short', 'https://mp.weixin.qq.com/s/different' + query, 'invalid json'),
            (6, 240, 'unbound', 'https://mp.weixin.qq.com/s/unknown', '["publisher01",123,1]'),
        ])
        db.executemany("INSERT INTO wechat_inbox VALUES(?,'a',?,'legacy','公众号',?)", [
            (1, 300, long + '&scene=2'), (2, 310, short + '?scene=3'),
        ])
        db.commit()
    assert [item.title for item in latest(None,path,'a','wechat').items] == [
        'unbound', 'different short', 'other verified', 'first verified',
    ]


def test_existing_article_imports_but_not_pasted_text_are_visible_without_follow_database(tmp_path):
    from baoyan.modules.message_sources.inbox import database
    messages=tmp_path/'messages.db'
    original='https://mp.weixin.qq.com/s/verified_article'
    long='https://mp.weixin.qq.com/s?__biz=abc&mid=123&idx=1'
    with database(messages) as db:
        db.executemany('INSERT INTO alerts(owner,source,event,content) VALUES(?,?,?,?)',[
            ('first','wechat',original,'原文首行标题\n真实导入格式的正文'),
            ('first','wechat',long,'长链接标题\n文章'),
            ('first','wechat',long+'&scene=1','相同文章另一个分享参数\n文章'),
            ('first','wechat','wechat-text:abc:'+original,'粘贴带链接\n不能当作实读原文'),
            ('first','wechat','abc','单纯转录\n文本'),
            ('first','wechat','https://mp.weixin.qq.com/s','不完整原文链接\n没有文章身份'),
            ('second','wechat','https://mp.weixin.qq.com/s/private','另一人的导入文章\n私有'),
            ('first','qq','https://mp.weixin.qq.com/s/qq','其他渠道\n私有')])
    feed=latest(None,tmp_path/'never-created.sqlite','first','wechat',message_path=messages)
    assert len(feed.items)==2
    assert any(item.title=='原文首行标题' and item.url==original for item in feed.items)
    assert all(item.source=='微信原文导入' for item in feed.items)
    assert latest(None,tmp_path/'never-created.sqlite','new','wechat',message_path=messages).items==[]


def test_malformed_original_urls_do_not_break_feed():
    from baoyan.modules.message_sources.latest import original_link
    for bad in ('http://','https://[','https://user@host.example/x','javascript:alert(1)',
                'https://mp.weixin.qq.com/s?scene=1','https://www.example.com/has a space'):
        assert original_link(bad)==''

def test_mixed_wechat_and_diandian_deliveries_keep_owner_and_source_separate(tmp_path):
    from contextlib import closing
    import sqlite3

    messages = tmp_path / 'messages.db'
    follows = tmp_path / 'follows.db'
    with closing(sqlite3.connect(follows)) as db:
        db.execute('CREATE TABLE wechat_inbox(id INTEGER PRIMARY KEY,owner TEXT,found INTEGER,title TEXT,label TEXT,url TEXT)')
        db.execute("INSERT INTO wechat_inbox VALUES(1,'a',100,'article','account','https://mp.weixin.qq.com/s/topic')")
        db.commit()
    with closing(sqlite3.connect(messages)) as db:
        db.execute('CREATE TABLE keyword_deliveries(owner TEXT,channel TEXT,received INTEGER,title TEXT,url TEXT)')
        db.executemany('INSERT INTO keyword_deliveries VALUES(?,?,?,?,?)', [
            ('a','diandian',120,'note','https://www.xiaohongshu.com/explore/abc'),
            ('b','diandian',130,'other account','https://www.xiaohongshu.com/explore/def'),
            ('a','unrelated',140,'other channel','https://example.com/unrelated')])
        db.commit()
    feed = latest(None,follows,'a','wechat',message_path=messages)
    assert [(i.platform,i.title,i.source) for i in feed.items] == [
        ('diandian','note','小红书'),('wechat','article','account')]
    assert [i.title for i in latest(None,follows,'b','wechat',message_path=messages).items] == ['other account']
    with closing(sqlite3.connect(messages)) as db:
        db.execute('DROP TABLE keyword_deliveries')
        db.commit()
    assert [i.title for i in latest(None,follows,'a','wechat',message_path=messages).items] == ['article']
