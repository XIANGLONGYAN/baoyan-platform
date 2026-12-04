import json
from datetime import datetime
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.message_sources import digest_model
from baoyan.modules.message_sources.latest import SHANGHAI, create_router, latest
from baoyan.modules.official_notices.store import NoticeStore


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
        ('diandian','note','小红书点点'),('wechat','article','account')]
    assert [i.title for i in latest(None,follows,'b','wechat',message_path=messages).items] == ['other account']
    with closing(sqlite3.connect(messages)) as db:
        db.execute('DROP TABLE keyword_deliveries')
        db.commit()
    assert [i.title for i in latest(None,follows,'a','wechat',message_path=messages).items] == ['article']
