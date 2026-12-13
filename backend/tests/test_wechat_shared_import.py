"""Offline fixtures for one article arriving via multiple verified links."""
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import api, wechat
from baoyan.modules.message_sources.latest import latest
from baoyan.web_sources import NativeSettings, NativeWeb

BASE = '/web-api/information-messages'
PUBLISHER = 'publisher01'
SHORT = 'https://mp.weixin.qq.com/s/short'
MIRROR = 'https://mp.weixin.qq.com/s/mirror'
LONG = 'https://mp.weixin.qq.com/s?__biz=publisher01&mid=101&idx='
PUBLISHED = 1_800_000_100


@pytest.fixture
def controlled(tmp_path, monkeypatch):
    path = tmp_path / 'messages.db'
    owner = ['alice']
    def recreate():
        app = FastAPI()
        app.include_router(api.create_router(path, lambda: owner[0]))
        return TestClient(app, raise_server_exceptions=False)
    client = recreate()
    assert client.put(BASE+'/subscriptions',json={'source':'wechat','keywords':['报名']}).is_success

    def fetch(url, domains, *, max_bytes, check_redirect):
        idx = str(wechat.link_key(url)[2]) if isinstance(wechat.link_key(url), tuple) else '1'
        title = '首篇' if url == SHORT else '标题调整'
        body = f'''<head><script>var biz = "{PUBLISHER}";
var mid = "101";
var idx = "{idx}";
var ct = "{PUBLISHED}";</script></head>
<span id="js_name">保研人</span><h1 id="activity-name">{title}</h1><div id="js_content">保研报名</div>'''
        return url, 'text/html', body.encode()

    monkeypatch.setattr(wechat, 'download', fetch)
    return path, owner, recreate


def test_import_with_public_time(controlled):
    path, owner, recreate = controlled
    client = recreate()
    url = LONG + '1'
    response = client.post(BASE+'/imports/article', json={'url': url})
    assert response.status_code == 200, (response.status_code, client.get(BASE+'/alerts').json()['total'])
    assert response.json()['created'] == 1 and 'published_at' not in response.json()
    assert 'article_key' not in response.json() and 'publisher_id' not in response.json()


def test_import_shared_aliases_across_restart(controlled):
    path, owner, recreate = controlled
    client = recreate()
    assert client.post(BASE+'/imports/article', json={'url': SHORT}).json()['created'] == 1
    first = client.get(BASE+'/alerts').json()['items'][0]
    assert client.post(BASE+f"/alerts/{first['id']}/read").is_success
    for url in (SHORT+'?scene=2', MIRROR, LONG+'1&scene=3'):
        client = recreate()
        assert client.post(BASE+'/imports/article', json={'url': url}).json()['created'] == 0
        data = client.get(BASE+'/alerts').json()
        assert data['total'] == 1 and not data['unread']
    assert client.post(BASE+'/imports/article', json={'url': LONG+'2'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['unread'] == 1
    owner[0] = 'bob'
    assert client.put(BASE+'/subscriptions', json={'source':'wechat','keywords':['报名']}).is_success
    assert client.post(BASE+'/imports/article', json={'url': MIRROR}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['total'] == 1
    assert len(latest(None, path.with_name('absent'), 'alice', 'wechat', message_path=path).items) == 2


def test_import_and_three_same_second_scheduled_articles(controlled, monkeypatch):
    messages, owner, recreate = controlled
    client = recreate()
    assert client.post(BASE+'/imports/article', json={'url': SHORT}).json()['created'] == 1
    now = PUBLISHED - 60
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {})
    monkeypatch.setattr(NativeSettings, 'from_env', lambda: NativeSettings('offline', 'offline'))
    path = messages.with_name('follows.sqlite')
    store = Store(path)
    criteria = {'publisher_id': PUBLISHER, 'name': '保研人', 'unlisted_publisher': True}
    identifier = store.add('alice', 'wechat', 'biz:' + PUBLISHER, '保研人', criteria,
                           enabled=True, recurring_on_create=True)
    urls = [LONG+'1', LONG+'2', LONG+'3']

    async def search(self, query):
        return [{'url': url, 'title': '报名'} for url in urls]

    monkeypatch.setattr(NativeWeb, 'search', search)
    def check():
        follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False,
                              owner_active=lambda who: who == 'alice', clock=lambda: now, wechat_only=True)
        with store.database() as db:
            return list(db.execute("SELECT source_key FROM wechat_inbox WHERE owner='alice'"))

    now += 90
    assert len(check()) == 3
    assert store.toggle('alice', identifier, False)
    now += 86400
    urls[:] = [MIRROR, SHORT+'?scene=2', LONG+'2&scene=2', LONG+'4']
    assert len(check()) == 3
    assert Store(path).toggle('alice', identifier, True, recurring=True)
    assert len(check()) == 4
    now += 86400
    assert len(check()) == 4
    feed = latest(None, path, 'alice', 'wechat', message_path=messages)
    assert len(feed.items) == 4, [i.url for i in feed.items]


def test_concurrent_article_imports_are_private_and_atomic(controlled):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path, _, recreate = controlled
    clients = [recreate() for _ in range(4)]
    gate = Barrier(len(clients))

    def submit(pair):
        client, link = pair
        gate.wait(timeout=10)
        return client.post(BASE+'/imports/article', json={'url': link}).json()['created']

    with ThreadPoolExecutor(max_workers=4) as pool:
        created = list(pool.map(submit, zip(clients, (SHORT, LONG+'1', MIRROR, SHORT+'?from=share'))))
    assert sorted(created) == [0, 0, 0, 1]
    assert clients[0].get(BASE+'/alerts').json()['total'] == 1


def test_unverified_short_does_not_claim_a_different_path(controlled, monkeypatch):
    path, _, recreate = controlled
    client = recreate()
    def fetch(url, *args, **kwargs):
        return url, 'text/html', '<h1 id="activity-name">同名</h1><div id="js_content">报名</div>'.encode()
    with monkeypatch.context() as patch:
        patch.setattr(wechat, 'download', fetch)
        # Neither same title nor a hand-written query can bind this short link to a verified message.
        for link, expected in ((SHORT, 1), (SHORT+'?scene=99', 0), (MIRROR+'?__biz=publisher01&mid=101&idx=1', 1)):
            assert client.post(BASE+'/imports/article', json={'url':link}).json()['created'] == expected
    assert client.post(BASE+'/imports/article', json={'url': LONG+'1'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['total'] == 3


def test_legacy_replay_does_not_touch_old_content_or_read_state(controlled):
    from baoyan.modules.message_sources.inbox import database
    path, _, recreate = controlled
    with database(path) as db:
        db.execute("INSERT INTO alerts(owner,source,event,content,created) VALUES('alice','wechat',?,?,'2025-05-01')",
                   (SHORT+'?scene=2', '最初标题\n报名'))
        db.execute("INSERT INTO alert_reads(owner,alert_id) VALUES('alice',1)")
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='wechat_alert_originals'").fetchone()
    client = recreate()
    for url in (SHORT, MIRROR, LONG+'1'):
        assert client.post(BASE+'/imports/article', json={'url': url}).json()['created'] == 0
    inbox = client.get(BASE+'/alerts').json()
    assert inbox['total'] == 1 and not inbox['unread']
    assert inbox['items'][0]['created'] == '2025-05-01'
    assert inbox['items'][0]['content'] == '最初标题\n报名'
    with database(path) as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_alert_originals').fetchone()[0] == 1
        db.execute("DELETE FROM alerts WHERE owner='alice'")
        assert not db.execute('SELECT 1 FROM wechat_alert_originals').fetchone()
        assert not db.execute('SELECT 1 FROM alert_reads').fetchone()
    assert client.post(BASE+'/imports/article', json={'url': LONG+'1'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['unread'] == 1


def test_download_and_mapping_failure_never_reserve_unread_rows(controlled, monkeypatch):
    from baoyan.modules.message_sources.inbox import database
    path, _, recreate = controlled
    client = recreate()
    def broken(*args, **kwargs):
        raise OSError('connection lost')
    with monkeypatch.context() as patch:
        patch.setattr(wechat, 'download', broken)
        assert client.post(BASE+'/imports/article', json={'url':SHORT}).status_code == 502
    assert client.get(BASE+'/alerts').json()['total'] == 0
    assert client.post(BASE+'/imports/article', json={'url':SHORT}).json()['created'] == 1
    with database(path) as db:
        db.execute("""CREATE TRIGGER interrupt_write BEFORE INSERT ON wechat_alert_originals
            BEGIN SELECT RAISE(ABORT, 'simulate failed mapping write'); END""")
    assert client.post(BASE+'/imports/article', json={'url':LONG+'2'}).status_code == 500
    assert client.get(BASE+'/alerts').json()['total'] == 1
    with database(path) as db:
        db.execute('DROP TRIGGER interrupt_write')
        assert db.execute('SELECT COUNT(*) FROM wechat_alert_originals').fetchone()[0] == 1
    assert client.post(BASE+'/imports/article', json={'url':LONG+'2'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['total'] == 2


@pytest.mark.parametrize('invalid', ['{', '[]', 'null', '["publisher01","101"]', '["publisher01",101,"1"]'])
def test_corrupt_mapping_is_not_trusted_and_same_path_can_be_reverified(controlled, monkeypatch, invalid):
    from baoyan.modules.message_sources.inbox import database
    path, _, recreate = controlled
    client = recreate()
    assert client.post(BASE+'/imports/article', json={'url':SHORT}).json()['created'] == 1
    with database(path) as db:
        db.execute("UPDATE wechat_alert_originals SET source_key=? WHERE owner='alice'", (invalid,))
    with monkeypatch.context() as patch:
        patch.setattr(wechat, 'download', lambda url,*a,**k: (
            url, 'text/html', '<h1 id="activity-name">原文</h1><div id="js_content">报名</div>'.encode()))
        response = client.post(BASE+'/imports/article', json={'url':SHORT+'?scene=7'})
        assert response.status_code == 200 and response.json()['created'] == 0
    assert client.post(BASE+'/imports/article', json={'url':SHORT+'?scene=8'}).json()['created'] == 0
    assert client.post(BASE+'/imports/article', json={'url':LONG+'1'}).json()['created'] == 0
    assert client.post(BASE+'/imports/article', json={'url':LONG+'2'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['total'] == 2


def test_missing_mapping_column_uses_owner_scoped_legacy_records(controlled):
    from baoyan.modules.message_sources.inbox import database
    path, owner, recreate = controlled
    with database(path) as db:
        db.execute('CREATE TABLE wechat_alert_originals(alert_id INTEGER PRIMARY KEY,owner TEXT)')
        db.execute("INSERT INTO wechat_alert_originals VALUES(1,'bob')")
    client = recreate()
    for link, expected in ((SHORT,1),(SHORT+'?scene=2',0),(LONG+'2',1)):
        response = client.post(BASE+'/imports/article',json={'url':link})
        assert response.status_code == 200 and response.json()['created'] == expected
    assert len(latest(None, path.with_name('empty'), owner[0], 'wechat', message_path=path).items) == 2
    assert not latest(None, path.with_name('empty'), 'bob', 'wechat', message_path=path).items
    with database(path) as db:
        assert tuple(db.execute('SELECT * FROM wechat_alert_originals').fetchone()) == (1, 'bob')


def test_stale_mapping_for_other_article_cannot_hide_a_new_original(controlled):
    from baoyan.modules.message_sources.inbox import database
    path, _, recreate = controlled
    client = recreate()
    assert client.post(BASE+'/imports/article',json={'url':LONG+'1'}).json()['created'] == 1
    with database(path) as db:
        db.execute("""UPDATE wechat_alert_originals SET source_key='["publisher01", "101", "2"]'""")
    assert client.post(BASE+'/imports/article',json={'url':LONG+'2'}).json()['created'] == 1
    assert client.get(BASE+'/alerts').json()['total'] == 2
    assert len(latest(None,path.with_name('empty'),'alice','wechat',message_path=path).items) == 2


def test_two_scheduled_sources_and_manual_import_keep_siblings(controlled, monkeypatch):
    messages, _, recreate = controlled
    client = recreate()
    now = PUBLISHED - 60
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["publisher01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(NativeSettings, 'from_env', lambda: NativeSettings('offline', 'offline'))
    path = messages.with_name('follows.sqlite')
    store = Store(path)
    topic = store.add('alice', 'wechat', 'topic-discovery:报名', '主题', {'topic':'报名'}, enabled=True)
    account = store.add('alice', 'wechat', 'biz:'+PUBLISHER, '保研人',
                        {'publisher_id': PUBLISHER, 'name': '保研人', 'selected_only': True},
                        enabled=True, recurring_on_create=True)
    assert topic and account
    with store.database() as db:
        db.execute('INSERT INTO wechat_delivery_cursors VALUES(?)', (topic,))
    assert client.post(BASE+'/imports/article',json={'url':SHORT}).json()['created'] == 1

    async def search(self, query):
        urls = [MIRROR, LONG+'2'] if '报名' in query else [LONG+'1', LONG+'2', LONG+'3']
        return [{'url': url, 'title': '保研报名'} for url in urls]

    monkeypatch.setattr(NativeWeb, 'search', search)
    now += 90
    for _ in range(4):
        follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False,
                              owner_active=lambda who: who == 'alice', clock=lambda: now, wechat_only=True)
    with store.database() as db:
        assert db.execute("SELECT COUNT(*) FROM wechat_inbox WHERE owner='alice'").fetchone()[0] == 3
        for follow, expected in ((topic, 2), (account, 3)):
            assert db.execute('SELECT COUNT(*) FROM follow_evidence WHERE follow_id=?',(follow,)).fetchone()[0] == expected
    feed = latest(None, path, 'alice', 'wechat', message_path=messages)
    assert len(feed.items) == 3
    assert any(item.url == LONG+'2' for item in feed.items)
    assert any(item.url == LONG+'3' for item in feed.items)
