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
