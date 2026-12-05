import time
from datetime import datetime, timezone, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


def test_verified_lookup_schedule_restart_and_publication_cutoff(tmp_path, monkeypatch):
    zone = timezone(timedelta(hours=8))
    start = int(datetime(2026, 12, 4, 19, 50, tzinfo=zone).timestamp())
    due = start + 600
    now = [start]
    monkeypatch.setattr(time, 'time', lambda: now[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    owner = ['alice']
    store = Store(tmp_path / 'follows.sqlite')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: owner[0]))
    client = TestClient(app)
    publisher = 'publisher01'

    def article(n, timestamp, title='双主题：储能、电极'):
        hit = WeChatHit(url=f'https://mp.weixin.qq.com/s/paper{n}', title=title,
                        publisher='电池研究', read_status='readable', bucket='unverified')
        hit._publisher_id = publisher
        hit._article_key = (publisher, str(n), '1')
        hit._published_at = timestamp
        hit._read_text = title
        return hit

    seed = article(1, start - 10)
    async def lookup(*args, **kwargs):
        return WeChatResults(items=[seed])
    monkeypatch.setattr(follow_api, 'search_wechat', lookup)
    def cannot_read(*args, **kwargs):
        raise ValueError('no fresh read')
    monkeypatch.setattr(follow_api, 'read_article', cannot_read)
    assert client.post('/wechat-account-lookup', json={'query':'电池研究'}).json()[0]['publisher_id'] == publisher
    selection = {'url':seed.url,'expected_publisher_id':publisher,'recurring_on_create':True}
    owner[0] = 'bob'
    assert client.post('/wechat-article-follows', json=selection).status_code == 422
    owner[0] = 'alice'
    created = client.post('/wechat-article-follows', json=selection)
    assert created.status_code == 200, created.text
    fid = created.json()['id']
    route = '/follows/' + fid
    schedule = {'interval_minutes':720,'time_of_day':'20:00'}
    assert client.put(route+'/topics', json={'topics':['储能','电极']}).status_code == 204
    assert client.put(route+'/schedule', json=schedule).status_code == 204
    owner[0] = 'bob'
    assert client.put(route+'/topics', json={'topics':[]}).status_code == 404
    assert client.put(route+'/schedule', json=schedule).status_code == 404
    owner[0] = 'alice'
    stored, = client.get('/follows').json()['follows']
    assert stored['due'] == due and stored['schedule'] == schedule
    assert stored['publisher_topics'] == ['储能','电极'] and stored['recurring_enabled']
    assert store.claim(now=due-1) is None
    hits = [article(2,start), article(3,None), article(4,due+600), article(5,due-1,'只有储能'),
            article(6,due-2)]
    calls = []
    async def discover(query, **kwargs):
        calls.append(query)
        return WeChatResults(items=hits)
    monkeypatch.setattr(follow_runner, 'search_wechat', discover)
    for scan in (due, due + 720*60):
        now[0] = scan
        follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False,
                              owner_active=lambda account: account=='alice', clock=lambda: scan)
        inbox = client.get('/wechat-inbox').json()
        expected = {hits[4].url} if scan==due else {hits[4].url, hits[2].url}
        assert {item['url'] for item in inbox} == expected and len(inbox)==len(expected)
    assert calls == ['电池研究 储能 电极 公众号 最新文章'] * 2
    assert client.patch(route,json={'enabled':False}).status_code == 204
    assert client.post('/wechat-article-follows', json=selection).status_code == 422  # expired lookup receipt
    assert not client.get('/follows').json()['follows'][0]['enabled']
    assert client.delete(route).status_code == 204


def test_timestamp_only_from_first_party_script_and_identity():
    url = 'https://mp.weixin.qq.com/s/example'
    def parse(metadata):
        source = (f'<head><script>var biz = "publisher01";\nvar mid = "1";\nvar idx = "1";\n{metadata}</script></head>'
                  '<h1 id="activity-name">标题</h1><a id="js_name">电池研究</a>'
                  '<div id="js_content">var ct = "1796350000";</div>')
        return wechat.parse_article(source.encode(), url, include_publisher=True)
    assert parse('var ct = "1796350000";')['published_at'] == 1796350000
    assert 'published_at' not in parse('')
    assert 'published_at' not in parse('var ct = "1796350000";\nvar create_time = 1796360000;')
