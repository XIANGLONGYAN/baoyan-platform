import json
import time
from datetime import datetime, timezone, timedelta

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


@pytest.mark.parametrize('scenario', [
    'verification', 'quota', 'timeout', 'wrong_name', 'no_result', 'url', 'public_challenge',
])
def test_name_lookup_fallback_requires_exact_original_and_stops_on_verification(tmp_path, monkeypatch, scenario):
    from baoyan.web_sources import WebError
    store = Store(tmp_path / 'lookup.sqlite')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    url = 'https://mp.weixin.qq.com/s/chem'
    account = '化工青年集结地'
    calls = []

    async def search(query, **options):
        calls.append('direct' if options['direct_urls'] else 'primary')
        if scenario == 'verification':
            return WeChatResults(items=[WeChatHit(title='challenge', url=url, read_status='verification_required')])
        if scenario == 'quota':
            raise WebError('MODEL_QUOTA_OR_AUTH')
        if scenario == 'url' or not options['direct_urls']:
            if scenario == 'timeout':
                raise TimeoutError
            raise WebError('WEB_UNAVAILABLE')
        if scenario == 'public_challenge':
            raise WebError('VERIFICATION_REQUIRED')
        hit = WeChatHit(title='新文章', url=url, read_status='readable',
                        publisher=account + ('测试' if scenario == 'wrong_name' else ''))
        hit._publisher_id = 'testbiz01'
        hit._article_key = ('testbiz01', '1', '1')
        return WeChatResults(items=[hit])

    async def references(name, *, publisher_lookup):
        assert publisher_lookup
        calls.append('public')
        return {} if scenario == 'no_result' else {url: ('https://example.edu.cn/', '', account)}

    monkeypatch.setattr(follow_api, 'search_wechat', search)
    monkeypatch.setattr(follow_api, 'university_article_links', references)
    response = client.post('/wechat-account-lookup', json={'query': url if scenario == 'url' else account})
    assert store.list('alice') == []
    if scenario in ('verification', 'public_challenge'):
        assert response.status_code == 422 and response.json()['detail']['code'] == 'VERIFICATION_REQUIRED'
        assert response.json()['detail'].get('verification_url') == (url if scenario == 'verification' else None)
        assert calls == (['primary'] if scenario == 'verification' else ['primary', 'public', 'direct'])
    elif scenario == 'quota':
        assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_QUOTA_OR_AUTH'
        assert calls == ['primary']
    elif scenario == 'timeout':
        assert calls == ['primary', 'public', 'direct']
        assert response.status_code == 200 and [item['label'] for item in response.json()] == [account]
    else:
        assert response.status_code == 503 and response.json()['detail']['code'] == 'WEB_UNAVAILABLE'
        assert calls == {'url':['direct'], 'no_result':['primary', 'public'],
                         'wrong_name':['primary', 'public', 'direct']}[scenario]


@pytest.mark.parametrize('hour,day', [(8, 4), (12, 5), (22, 5)])
def test_follow_by_name_scans_immediately_then_daily_at_shanghai_noon(tmp_path, monkeypatch, hour, day):
    def stamp(day, hour, minute=0):
        return int(datetime(2026, 12, day, hour, minute, tzinfo=timezone(timedelta(hours=8))).timestamp())

    now = stamp(4, hour)
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    publisher = 'publisher01'
    hit = WeChatHit(url='https://mp.weixin.qq.com/s/seed', title='Sample',
                    publisher='保研人', read_status='readable', bucket='unverified')
    hit._publisher_id = publisher
    hit._article_key = (publisher, '1', '1')
    hit._read_text = 'Sample article'

    async def lookup(query, **options):
        return WeChatResults(items=[hit])

    monkeypatch.setattr(follow_api, 'search_wechat', lookup)
    match, = client.post('/wechat-account-lookup', json={'query': '保研人'}).json()
    created = client.post('/wechat-article-follows', json={
        'url': match['url'], 'expected_publisher_id': match['publisher_id'], 'recurring_on_create': True,
    })
    assert created.status_code == 200
    initial = store.claim(now=now)
    assert initial['recurring'] and initial['id'] == created.json()['id']
    store.finish(initial, [], None, now=now)
    saved, = client.get('/follows').json()['follows']
    assert saved['schedule'] == {'interval_minutes': 1440, 'time_of_day': '12:00'}
    assert saved['due'] == stamp(day, 12)
    store = Store(store.path)
    assert store.claim(now=stamp(day, 12) - 1) is None
    late = store.claim(now=stamp(day, 14))
    store.finish(late, [], None, now=stamp(day, 14, 2))
    assert store.list('alice')[0]['due'] == stamp(day + 1, 12)


def test_busy_retry_keeps_weekly_slot_after_restart(tmp_path, monkeypatch):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    store = Store(tmp_path / 'follows.sqlite')
    fid = store.add('alice', 'wechat', 'biz:publisher01', 'Sample', {
        'publisher_id': 'publisher01', 'name': 'Sample', 'unlisted_publisher': True,
    }, enabled=True, recurring_on_create=True)
    assert store.set_schedule('alice', fid, {'interval_minutes': 10080, 'time_of_day': '17:45'})
    slot = store.list('alice')[0]['due']
    first = store.claim(now=slot)
    store.defer_busy(first, now=slot + 4)
    store = Store(store.path)
    retry_at = store.list('alice')[0]['due']
    assert retry_at == slot + 304
    assert store.claim(now=retry_at - 1) is None
    retry = store.claim(now=retry_at)
    store.finish(retry, [], None, now=retry_at + 2)
    assert store.list('alice')[0]['due'] == slot + 7 * 86400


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

def test_user_can_switch_paused_recurring_follow_to_reviewed_public_column(tmp_path, monkeypatch):
    publisher = 'publisher01'
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({publisher: [
        {'url':'https://example.edu.cn/', 'body_selector':'.news', 'public_only':True},
    ]}))
    store = Store(tmp_path/'follows.sqlite')
    identifier = store.add('a', 'wechat', 'biz:'+publisher, 'Test', {
        'publisher_id':publisher, 'name':'Test', 'unlisted_publisher':True,
    }, enabled=True, recurring_on_create=True)
    now = int(time.time())
    claimed = store.claim(now=now)
    claimed['verification_url'] = 'https://mp.weixin.qq.com/s/blocked'
    store.finish(claimed, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    assert store.list('a')[0]['public_column_available']
    assert store.resume_verification('b', identifier, claimed['lease_token'], public_column=True) == 'missing'
    assert store.resume_verification('a', identifier, claimed['lease_token'], public_column=True) == 'ok'
    next_check = store.claim(now=now+1, verification=('a', identifier, claimed['lease_token']))
    assert next_check['recurring'] and next_check['criteria']['public_column_only']
    assert 'verification_retry_url' not in next_check
    assert store.list('a')[0]['public_column_only']
    store.finish(next_check, [], 'FOLLOW_TEMPORARILY_UNAVAILABLE', now=now+2)
    follow, = Store(store.path).list('a')
    assert follow['verification'] is None
    assert follow['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    assert follow['due'] > now + 2 and follow['recurring_enabled']
    assert store.claim(now=follow['due'], verification=('a', identifier, claimed['lease_token'])) is None


def test_verification_resume_is_owner_scoped_idempotent_and_keeps_recurring(tmp_path, monkeypatch):
    from baoyan.modules.information_search.follow_runner import wechat_check_error
    owner = ['alice']
    store = Store(tmp_path / 'follows.sqlite')
    criteria = {'publisher_id': 'publisher01', 'name': 'Test', 'unlisted_publisher': True}
    fid = store.add(owner[0], 'wechat', 'biz:publisher01', 'Test', criteria, enabled=True, recurring_on_create=True)
    app = FastAPI()
    queued = []
    app.include_router(follow_api.create_router(
        store, None, lambda: owner[0], verification_enqueue=lambda *request: queued.append(request),
    ))
    client = TestClient(app)
    route = f'/follows/{fid}/resume-verification'
    now = int(time.time())
    blocked = WeChatHit(title='article', url='https://mp.weixin.qq.com/s/example', read_status='verification_required')
    claim = store.claim(now=now)
    reason = wechat_check_error([blocked], claim)
    store.finish(claim, [], reason, now=now, pause=True)
    assert store.claim(now=now+3600) is None
    resume = client.get('/follows').json()['follows'][0]['verification']
    assert resume['url'] == blocked.url
    body = {'token': resume['token']}
    owner[0] = 'bob'
    assert client.post(route, json=body).status_code == 404
    owner[0] = 'alice'
    assert client.post(route, json=body).status_code == 204
    checking = client.get('/follows').json()['follows'][0]['verification']
    assert checking['rechecking'] and checking['url'] == blocked.url
    assert queued == [('alice', fid, body['token'])]
    assert store.claim(now=now+3, verification=('bob', fid, body['token'])) is None
    assert store.claim(now=now+3, verification=('alice', fid, 'wrong-token')) is None
    queued_other = store.add('bob', 'zhihu', 'q:another', 'Other', {'query':'another'}, enabled=True)
    good = store.claim(now=now+3, verification=queued[0])
    assert good['recurring'] and good['id'] == fid
    assert client.post(route, json=body).status_code == 204
    assert len(queued) == 1
    assert store.claim(now=now+4, verification=queued[0]) is None
    unrelated = store.claim(now=now+4)
    assert unrelated['id'] == queued_other
    store.finish(unrelated, [], 'ZHIHU_NOT_CONFIGURED', now=now+4, pause=True)
    store.finish(good, [], 'FOLLOW_TEMPORARILY_UNAVAILABLE', now=now+4)
    failed = client.get('/follows').json()['follows'][0]
    assert failed['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE' and failed['due'] > now+4
    assert failed['verification'] is None
    assert client.post(route, json=body).status_code == 204
    assert store.claim(now=now+5) is None
    good = store.claim(now=failed['due'])
    assert 'verification_retry_url' not in good
    blocked.url = 'https://example.org/s/not-wechat'
    reason = wechat_check_error([blocked], good)
    store.finish(good, [], reason, now=now+5, pause=True)
    current = client.get('/follows').json()['follows'][0]['verification']
    assert current['url'] is None
    assert client.post(route, json=body).status_code == 409
    assert client.post(route, json={'token': current['token']}).status_code == 204
    last = store.claim(now=now+7)
    store.finish(last, [], None, now=now+7)
    status = client.get('/follows').json()['follows'][0]
    assert status['verification'] is None and status['enabled'] and status['recurring_enabled']
    again = store.claim(now=status['due'])
    store.finish(again, [], reason, now=status['due'], pause=True)
    old = client.get('/follows').json()['follows'][0]['verification']['token']
    assert client.patch('/follows/'+fid,json={'enabled':False}).status_code == 204
    assert client.post(route,json={'token':old}).status_code == 409
    assert client.patch('/follows/'+fid,json={'enabled':True}).status_code == 204
    assert not client.get('/follows').json()['follows'][0]['recurring_enabled']

def test_targeted_scan_stops_at_first_wechat_challenge(monkeypatch):
    import asyncio
    from baoyan.modules.message_sources import wechat_search
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    calls = []
    async def blocked(hit):
        calls.append(hit.url)
        hit.read_status = 'verification_required'
        return '', ''
    monkeypatch.setattr(wechat_search, 'read_hit', blocked)
    urls = ['https://mp.weixin.qq.com/s/first', 'https://mp.weixin.qq.com/s/second']
    result = asyncio.run(wechat_search.search_wechat('', publisher_id='testpublisher', direct_urls=urls))
    assert calls == [urls[0]]
    assert [hit.url for hit in result.items] == [urls[0]]
    assert result.items[0]._pending_urls == (urls[1],)
    assert urls[1] not in result.model_dump_json()


@pytest.mark.parametrize('campus', [False, True])
def test_resume_follows_saved_batch_across_challenges_and_restart(tmp_path, monkeypatch, campus):
    from baoyan.web_sources import NativeSettings, NativeWeb, WebError

    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {})
    monkeypatch.setattr(NativeSettings, 'from_env', lambda: NativeSettings('offline', 'offline'))
    publisher = 'publisher01'
    target = 'tju_yz' if campus else 'biz:' + publisher
    criteria = {'account': target} if campus else {
        'publisher_id': publisher, 'name': 'Research', 'unlisted_publisher': True,
    }
    path = tmp_path / 'follows.sqlite'
    store = Store(path)
    identifier = store.add('alice', 'wechat', target, 'Research', criteria,
                           enabled=True, recurring_on_create=True)
    first, second, duplicate, other, last = [f'https://mp.weixin.qq.com/s/check_{n}' for n in range(5)]
    requests = []
    searches = []
    blocked = {first, second}

    async def search(self, query):
        searches.append(query)
        return [{'url': url, 'title': 'Article'} for url in
                (first, second, second + '?from=share', duplicate, other, last)]

    def read(url, **kwargs):
        requests.append(url)
        if url in blocked:
            raise WebError('VERIFICATION_REQUIRED')
        author = 'publisher02' if url == other else publisher
        alias = target if campus and url != other else ''
        mid = '1' if url == duplicate else url[-1]
        return dict(publisher='Research', publisher_id=author, publisher_alias=alias,
                    article_key=(author, mid, '1'), title='Article', text='Body', published_at=now - 1)

    monkeypatch.setattr(NativeWeb, 'search', search)
    monkeypatch.setattr(wechat, 'read_article', read)

    def run():
        assert follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False,
                                     owner_active=lambda owner: owner == 'alice', clock=lambda: now, wechat_only=True)
        return store.list('alice')[0]['verification']

    def resume(marker):
        token = marker['token']
        assert store.resume_verification('bob', identifier, token) == 'missing'
        assert store.resume_verification('alice', identifier, token) == 'ok'
        assert store.resume_verification('alice', identifier, token, distinguish_replay=True) == 'already'
        assert not store.claim(now=now, verification=('bob', identifier, token))
        return run()

    now += 60
    initial = run()
    assert initial['url'] == first and requests == [first]
    assert second not in json.dumps(store.list('alice'))
    repeated = resume(initial)
    assert repeated['url'] == first and requests == [first, first]
    assert store.resume_verification('alice', identifier, initial['token']) == 'stale'
    blocked.remove(first)
    following = resume(repeated)
    assert following['url'] == second and requests == [first, first, first, second]
    assert last not in json.dumps(store.list('alice'))
    blocked.clear()
    assert resume(following) is None
    assert len(searches) == 1
    assert requests == [first, first, first, second, second, duplicate, other, last]
    with store.database() as db:
        assert [(row['owner'], row['url']) for row in db.execute('SELECT owner,url FROM wechat_inbox ORDER BY id')] == [
            ('alice', first), ('alice', second), ('alice', last),
        ]
        assert not db.execute('SELECT 1 FROM wechat_verification_pending').fetchone()


@pytest.mark.parametrize('action', ['pause', 'remove', 'switch_column'])
def test_abandoning_a_verification_discards_only_its_pending_links(tmp_path, monkeypatch, action):
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    criteria = {'publisher_id': 'publisher01', 'name': 'Research', 'unlisted_publisher': True}
    ids = {}
    for owner in ('alice', 'bob'):
        ids[owner] = store.add(owner, 'wechat', 'biz:publisher01', 'Research', criteria,
                               enabled=True, recurring_on_create=True)
        follow = store.claim(now=int(time.time()))
        follow['verification_url'] = 'https://mp.weixin.qq.com/s/first'
        follow['verification_pending'] = ('https://mp.weixin.qq.com/s/next',)
        store.finish(follow, [], 'VERIFICATION_REQUIRED', now=int(time.time()), pause=True)
    if action == 'pause':
        assert store.toggle('alice', ids['alice'], False)
    elif action == 'remove':
        assert store.remove('alice', ids['alice'])
    else:
        monkeypatch.setattr(store, '_has_reviewed_column', lambda criteria: True)
        token = store.list('alice')[0]['verification']['token']
        assert store.resume_verification('alice', ids['alice'], token, public_column=True) == 'ok'
    with store.database() as db:
        assert [row[0] for row in db.execute('SELECT follow_id FROM wechat_verification_pending')] == [ids['bob']]


@pytest.mark.parametrize('invalid', ['stale_token', 'different_url', 'different_publisher'])
def test_pending_batch_requires_original_challenge_and_verified_identity(tmp_path, monkeypatch, invalid):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    criteria = {'publisher_id': 'publisher01', 'name': 'Research', 'unlisted_publisher': True}
    identifier = store.add('alice', 'wechat', 'biz:publisher01', 'Research', criteria,
                           enabled=True, recurring_on_create=True)
    follow = store.claim(now=now)
    original = 'https://mp.weixin.qq.com/s/challenge'
    follow['verification_url'] = original
    follow['verification_pending'] = ('https://mp.weixin.qq.com/s/not_requested',)
    store.finish(follow, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    with store.database() as db:
        if invalid == 'stale_token':
            db.execute("UPDATE wechat_verification_pending SET token='stale'")
        if invalid == 'different_url':
            db.execute("UPDATE wechat_verification_pending SET url='https://mp.weixin.qq.com/s/other'")
    assert store.resume_verification('alice', identifier, follow['lease_token']) == 'ok'
    calls = []

    def read(url, **kwargs):
        calls.append(url)
        publisher = 'publisher02' if invalid == 'different_publisher' else 'publisher01'
        return dict(publisher='Research', publisher_id=publisher, publisher_alias='',
                    article_key=(publisher, '1', '1'), title='Article', text='Body', published_at=now + 1)

    monkeypatch.setattr(wechat, 'read_article', read)
    assert follow_runner.run_due(store, task_store=None, xhs_enabled=False,
                                 owner_active=lambda owner: owner == 'alice', clock=lambda: now + 2, wechat_only=True)
    assert calls == [original]
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_verification_pending').fetchone()
        if invalid == 'different_publisher':
            assert not db.execute('SELECT 1 FROM wechat_inbox').fetchone()


@pytest.mark.parametrize('state', ['active', 'challenged', 'resuming', 'paused', 'paused_save'])
def test_second_name_lookup_does_not_consume_pending_news(tmp_path, monkeypatch, state):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path/'db.sqlite')
    publisher = 'publisher01'
    url = 'https://mp.weixin.qq.com/s/current'
    hit = WeChatHit(url=url, title='New article', publisher='Research', read_status='readable')
    hit._publisher_id = publisher
    hit._article_key = publisher, '123', '1'
    hit._published_at = now + 2
    hit._read_text = 'Body'

    async def search(query, **options):
        return WeChatResults(items=[hit])

    monkeypatch.setattr(follow_api, 'search_wechat', search)
    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {})
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    save_only = state == 'paused_save'
    seed = ('"/s/previous"', 'Previous', 'https://mp.weixin.qq.com/s/previous', 'Body') if save_only else None
    identifier = store.add('alice','wechat','biz:'+publisher,'Research',
                           dict(publisher_id=publisher,name='Research',unlisted_publisher=True),
                           enabled=True,recurring_on_create=True,seed=seed)
    now += 60
    if state == 'paused' or save_only:
        assert store.toggle('alice', identifier, False)
    elif state != 'active':
        claim = store.claim(now=now)
        claim['verification_url'] = url
        store.finish(claim, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
        if state == 'resuming':
            assert store.resume_verification('alice', identifier, claim['lease_token']) == 'ok'
    before = store.list('alice')
    with TestClient(app) as client:
        matched, = client.post('/wechat-account-lookup', json={'query':'Research'}).json()
        response = client.post('/wechat-article-follows', json={'url':matched['url'],
            'expected_publisher_id':publisher,'enable_on_create':not save_only,'recurring_on_create':not save_only})
        assert response.json()['id'] == identifier
        assert store.list('alice') == before
        assert client.get('/wechat-inbox').json() == []
        if state == 'paused' or save_only:
            assert store.toggle('alice', identifier, True, recurring=True)
        if state == 'challenged':
            assert store.resume_verification('alice', identifier, claim['lease_token']) == 'ok'
        assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False,
                                     owner_active=lambda o:o=='alice', clock=lambda:now, wechat_only=True)
        assert [a['url'] for a in client.get('/wechat-inbox').json()] == [url]


@pytest.mark.parametrize('recurring', [False, True])
def test_repeat_opt_in_for_paused_campus_preserves_history(tmp_path, recurring):
    import json

    store = Store(tmp_path/'db.sqlite')
    args = ('alice', 'wechat', 'tju_yz', '校园号', {'account': 'tju_yz'})
    url = 'https://mp.weixin.qq.com/s/fixture'
    first = (json.dumps(['campus001', '7', '1']), 'First', url, 'Body')
    later = (json.dumps(['campus001', '8', '1']), 'Later', url, 'Body')
    identifier = store.add(*args, enabled=True, seed=first, seed_publisher='campus001')
    assert store.toggle('alice', identifier, False)
    before = store.list('alice')
    assert store.add(*args, enabled=True, seed=later, seed_publisher='campus001',
                     recurring_on_create=recurring) == identifier
    assert store.list('alice') == before


@pytest.mark.parametrize('failure', ['first', 'second', 'single', 'timeout', 'later_challenge', 'restricted', 'cancel'])
def test_interrupted_recheck_preserves_only_unread_articles_for_explicit_resume(tmp_path, monkeypatch, failure):
    from baoyan.web_sources import WebError

    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda:now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    path = tmp_path/'db.sqlite'
    store = Store(path)
    publisher = 'publisher01'
    urls = [f'https://mp.weixin.qq.com/s/article_{n}' for n in range(1,4)]
    identifier = store.add('alice','wechat','biz:'+publisher,'Research',
                           dict(publisher_id=publisher,name='Research',unlisted_publisher=True),
                           enabled=True,recurring_on_create=True)
    now += 180
    claim = store.claim(now=now)
    pending = () if failure == 'single' else tuple(urls[1:])
    claim.update(verification_url=urls[0], verification_pending=pending)
    store.finish(claim, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    calls = []
    interrupted = True

    def read(url, **kwargs):
        calls.append(url)
        if interrupted:
            if failure == 'restricted':
                raise WebError('OFFICIAL_ACCESS_RESTRICTED')
            if failure == 'timeout':
                raise TimeoutError
            if failure == 'later_challenge' and url == urls[2]:
                raise WebError('VERIFICATION_REQUIRED')
            if url == (urls[1] if failure in ('second','later_challenge') else urls[0]):
                raise WebError('OFFICIAL_CONNECTION_FAILED')
        return dict(title='News', text='Body', publisher='Research', publisher_id=publisher,
                    publisher_alias='',article_key=(publisher,url[-1],'1'),published_at=now - 1)

    monkeypatch.setattr(wechat,'read_article',read)

    def resume(token):
        assert store.resume_verification('bob',identifier,token) == 'missing'
        assert store.resume_verification('alice',identifier,token) == 'ok'
        assert store.resume_verification('alice',identifier,token,distinguish_replay=True) == 'already'
        assert follow_runner.run_due(Store(path), task_store=None,xhs_enabled=False,owner_active=lambda o:o=='alice',
                                     clock=lambda:now, verification=('alice',identifier,token), wechat_only=True)
        return store.list('alice')[0]

    waiting = resume(claim['lease_token'])
    if failure == 'restricted':
        assert waiting['error']=='OFFICIAL_ACCESS_RESTRICTED' and waiting['verification'] is None
        assert calls==[urls[0]] and not waiting['enabled']
        return
    assert waiting['error'] == ('VERIFICATION_REQUIRED' if failure == 'later_challenge' else 'FOLLOW_TEMPORARILY_UNAVAILABLE')
    expected = urls[2] if failure == 'later_challenge' else urls[1] if failure == 'second' else urls[0]
    assert waiting['verification']['url'] == expected and not waiting['enabled']
    assert store.claim(now=now + 86400) is None
    assert store.resume_verification('alice',identifier,claim['lease_token']) == 'stale'
    token = waiting['verification']['token']
    if failure == 'cancel':
        assert store.toggle('alice',identifier,False)
        assert store.resume_verification('alice',identifier,token) == 'stale'
        assert not store.list('alice')[0]['verification']
        return
    interrupted = False
    calls.clear()
    now += 60
    after = resume(token)
    assert after['verification'] is None and after['recurring_enabled'] and not after['error']
    assert calls == {'single':urls[:1],'second':[urls[1]],'later_challenge':[urls[2],urls[1]]}.get(failure,urls)
    with store.database() as db:
        existing = db.execute('SELECT owner,url FROM wechat_inbox ORDER BY url').fetchall()
        assert [(r['owner'],r['url']) for r in existing] == [('alice',u) for u in (urls[0],*pending)]
        assert not db.execute('SELECT 1 FROM wechat_verification_pending').fetchone()


def test_paused_wechat_follows_new_cadence_after_verification(tmp_path, monkeypatch):
    store = Store(tmp_path/'follows.sqlite')
    zone = timezone(timedelta(hours=8))
    ts = lambda day, hour, minute: int(datetime(2026,3,day,hour,minute,tzinfo=zone).timestamp())
    clock = [ts(2,13,0)]
    monkeypatch.setattr(time,'time',lambda: clock[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS','{}')
    identifier = store.add('a','wechat','biz:publisher01','sample',
                           {'publisher_id':'publisher01','unlisted_publisher':True,'name':'sample'},
                           enabled=True,recurring_on_create=True)
    store.set_schedule('a',identifier,{'interval_minutes':1440,'time_of_day':'16:00'})
    original = store.claim(now=ts(2,16,0))
    store.finish(original,[],'VERIFICATION_REQUIRED',pause=True,now=ts(2,16,0))
    clock[0] = ts(4,16,2)
    store.set_schedule('a',identifier,{'interval_minutes':1440,'time_of_day':'18:15'})
    assert store.claim(now=clock[0]) is None
    assert store.resume_verification('a',identifier,original['lease_token']) == 'ok'
    attempt = store.claim(now=clock[0])
    store.finish(attempt,[],None,now=clock[0])
    assert store.list('a')[0]['due'] == ts(4,18,15)
    store.set_schedule('a',identifier,{'interval_minutes':720,'time_of_day':'09:10'})
    assert store.list('a')[0]['due'] == ts(4,21,10)


def test_changed_frequency_survives_two_challenges_and_late_resume(tmp_path, monkeypatch):
    zone = timezone(timedelta(hours=8))
    def ts(day, hour, minute):
        return int(datetime(2026, 3, day, hour, minute, tzinfo=zone).timestamp())
    now = [ts(2, 13, 0)]
    monkeypatch.setattr(time, 'time', lambda: now[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    fid = store.add('owner', 'wechat', 'biz:publisher01', 'sample',
                    {'publisher_id':'publisher01','unlisted_publisher':True,'name':'sample'},
                    enabled=True, recurring_on_create=True)
    store.set_schedule('owner', fid, {'interval_minutes':1440,'time_of_day':'16:00'})
    now[0] = ts(2, 16, 0)
    first = store.claim(now=now[0])
    store.finish(first, [], 'VERIFICATION_REQUIRED', now=now[0], pause=True)
    now[0] = ts(4, 16, 2)
    store.set_schedule('owner', fid, {'interval_minutes':720,'time_of_day':'09:10'})
    assert store.resume_verification('owner', fid, first['lease_token']) == 'ok'
    second = store.claim(now=now[0])
    store.finish(second, [], 'VERIFICATION_REQUIRED', now=now[0], pause=True)
    assert store.resume_verification('owner', fid, first['lease_token']) == 'stale'
    now[0] = ts(6, 22, 0)
    assert store.resume_verification('owner', fid, second['lease_token']) == 'ok'
    retry = store.claim(now=now[0])
    store.finish(retry, [], None, now=now[0])
    assert store.list('owner')[0]['due'] == ts(7, 9, 10)
    assert store.claim(now=ts(7, 9, 9)) is None
    scheduled = store.claim(now=ts(7, 9, 10))
    store.finish(scheduled, [], None, now=ts(7, 9, 10))
    assert store.list('owner')[0]['due'] == ts(7, 21, 10)


@pytest.mark.parametrize('worker_claimed', [False, True])
def test_edit_schedule_during_resumed_verification_keeps_immediate_recheck(tmp_path, monkeypatch, worker_claimed):
    zone = timezone(timedelta(hours=8))

    def timestamp(day, hour, minute):
        return int(datetime(2026, 3, day, hour, minute, tzinfo=zone).timestamp())

    current = [timestamp(2, 23, 50)]
    monkeypatch.setattr(time, 'time', lambda: current[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    database = tmp_path / 'follows.sqlite'
    store = Store(database)
    identifier = store.add('alice', 'wechat', 'biz:publisher01', 'sample',
                           {'publisher_id': 'publisher01', 'unlisted_publisher': True},
                           enabled=True, recurring_on_create=True)
    store.set_schedule('alice', identifier, {'interval_minutes': 1440, 'time_of_day': '23:55'})
    current[0] = timestamp(2, 23, 55)
    blocked = store.claim(now=current[0])
    blocked['verification_url'] = 'https://mp.weixin.qq.com/s/challenged'
    store.finish(blocked, [], 'VERIFICATION_REQUIRED', now=current[0], pause=True)

    current[0] = timestamp(3, 0, 2)
    assert store.resume_verification('alice', identifier, blocked['lease_token']) == 'ok'
    older_attempt = store.claim(now=current[0]) if worker_claimed else None
    assert store.set_schedule('alice', identifier, {'interval_minutes': 10080, 'time_of_day': '00:11'})
    reloaded = Store(database)
    if older_attempt:
        reloaded.finish(older_attempt, [], 'FOLLOW_TEMPORARILY_UNAVAILABLE', now=current[0])
    follow, = reloaded.list('alice')
    assert follow['verification']['rechecking']
    assert follow['due'] == current[0]
    retry = reloaded.claim(now=current[0])
    assert retry['verification_retry_url'] == blocked['verification_url']
    reloaded.finish(retry, [], None, now=current[0])
    follow, = reloaded.list('alice')
    assert follow['due'] == timestamp(3, 0, 11)
    assert follow['verification'] is None

    current[0] = timestamp(3, 0, 11)
    scheduled = reloaded.claim(now=current[0])
    reloaded.finish(scheduled, [], None, now=current[0])
    assert reloaded.list('alice')[0]['due'] == timestamp(10, 0, 11)


@pytest.mark.parametrize('outcome', ['success', 'rechallenge', 'busy', 'dead_link'])
def test_resume_reads_exact_challenged_article_then_restores_normal_discovery(tmp_path, monkeypatch, outcome):
    now = [1_800_000_000]
    monkeypatch.setattr(time, 'time', lambda: now[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    publisher = 'publisher01'
    url = 'https://mp.weixin.qq.com/s/challenged'
    follow_id = store.add('alice', 'wechat', 'biz:' + publisher, 'Research',
                          {'publisher_id': publisher, 'name': 'Research', 'unlisted_publisher': True},
                          enabled=True, recurring_on_create=True)
    initial = store.claim(now=now[0])
    initial['verification_url'] = url
    store.finish(initial, [], 'VERIFICATION_REQUIRED', now=now[0], pause=True)
    now[0] += 60
    assert store.resume_verification('alice', follow_id, initial['lease_token']) == 'ok'
    calls = []

    async def search(query, **options):
        urls = options.get('direct_urls', ())
        calls.append((query, urls))
        if not urls:
            return WeChatResults(items=[])
        assert options['publisher_id'] == publisher
        if outcome == 'rechallenge' and len(calls) == 1:
            return WeChatResults(items=[WeChatHit(title='pending', url=url, read_status='verification_required')])
        if outcome == 'dead_link':
            from baoyan.web_sources import WebError
            raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
        hit = WeChatHit(title='new article', url=url, publisher='Research', read_status='readable')
        hit._publisher_id = publisher
        hit._article_key = (publisher, '1', '1')
        hit._published_at = now[0] - 30
        hit._read_text = 'Article body'
        return WeChatResults(items=[hit])

    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    async def no_public_links(*args):
        return []
    monkeypatch.setattr(follow_runner, 'university_article_links', no_public_links)

    def run():
        follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False,
                              owner_active=lambda owner: owner == 'alice', clock=lambda: now[0])

    if outcome == 'busy':
        deferred = store.claim(now=now[0])
        assert deferred['verification_retry_url'] == url
        store.defer_busy(deferred, now=now[0])
        follow, = store.list('alice')
        assert follow['verification']['url'] == url and follow['verification']['rechecking']
        now[0] = follow['due']
    run()
    assert calls[0] == ('', (url,))
    if outcome == 'rechallenge':
        follow, = store.list('alice')
        assert follow['verification']['url'] == url and not follow['verification']['rechecking']
        assert store.resume_verification('alice', follow_id, initial['lease_token']) == 'stale'
        now[0] += 60
        assert store.resume_verification('alice', follow_id, follow['verification']['token']) == 'ok'
        run()
        assert calls[1] == ('', (url,))
    follow, = store.list('alice')
    assert follow['verification'] is None and follow['recurring_enabled']
    assert follow['error'] == ('FOLLOW_TEMPORARILY_UNAVAILABLE' if outcome == 'dead_link' else None)
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    inbox = client.get('/wechat-inbox').json()
    expected = [] if outcome == 'dead_link' else [url]
    assert [record['url'] for record in inbox] == expected
    now[0] = follow['due']
    run()
    assert calls[-1] == ('Research 公众号 最新文章', ())
    assert [record['url'] for record in client.get('/wechat-inbox').json()] == expected


@pytest.mark.parametrize('invalid', ['publisher', 'future', 'undated'])
def test_verification_retry_does_not_deliver_an_unverified_publication(tmp_path, monkeypatch, invalid):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    store = Store(tmp_path / 'follows.sqlite')
    publisher = 'publisher01'
    url = 'https://mp.weixin.qq.com/s/challenged'
    key = store.add('alice', 'wechat', 'biz:' + publisher, 'Research',
                    {'publisher_id': publisher, 'name': 'Research', 'unlisted_publisher': True},
                    enabled=True, recurring_on_create=True)
    initial = store.claim(now=now)
    initial['verification_url'] = url
    store.finish(initial, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    assert store.resume_verification('alice', key, initial['lease_token']) == 'ok'

    async def search(query, **options):
        assert options['direct_urls'] == (url,)
        hit = WeChatHit(title='candidate', url=url, publisher='Research', read_status='readable')
        hit._publisher_id = 'publisher02' if invalid == 'publisher' else publisher
        hit._article_key = (hit._publisher_id, '1', '1')
        hit._published_at = {'publisher': now, 'future': now + 1, 'undated': None}[invalid]
        hit._read_text = 'Article body'
        return WeChatResults(items=[hit])

    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    follow_runner.run_due(store, task_store=None, xhs_enabled=False,
                          owner_active=lambda owner: owner == 'alice', clock=lambda: now)
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    assert TestClient(app).get('/wechat-inbox').json() == []
