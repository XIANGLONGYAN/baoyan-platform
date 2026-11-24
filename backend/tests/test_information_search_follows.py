"""Exercise opt-in, provider bounds, and recovery without making paid requests."""

from contextlib import closing
from datetime import datetime
import sqlite3

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
import pytest

from baoyan.accounts import AccountSettings, can_run_background_job
from baoyan.jobs import build_queue
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.information_search.follows import BUSY_RETRY_SECONDS, INTERVAL_SECONDS, LEASE_SECONDS, Store
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, WeChatHit, WeChatResults
from baoyan.modules.xiaohongshu.schemas import ResearchRequest
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from test_web import web


@pytest.fixture
def task_store(tmp_path):
    return TaskStore(tmp_path / 'tasks.sqlite3')


def test_follow_routes_are_opt_in_and_owned(tmp_path):
    class Discoveries:
        def get(self, identifier, owner):
            assert owner == 'alice'
            return None

    app = FastAPI()
    app.include_router(create_router(Store(tmp_path / 'follows.db'), Discoveries(), lambda user=Header(...): user))
    with TestClient(app) as client:
        alice, bob = {'user': 'alice'}, {'user': 'bob'}
        assert client.post('/follows', headers=alice, json={'platform': 'wechat', 'account': 'unknown'}).status_code == 422
        assert client.post('/follows', headers=alice, json={
            'platform': 'xiaohongshu', 'discovery_id': '687d3684-0e1d-4af7-90cc-8610efb4d453', 'candidate_index': 0,
        }).status_code == 404
        payload = {'platform': 'wechat', 'account': 'tju_yz'}
        created = client.post('/follows', headers=alice, json=payload)
        assert created.status_code == 200
        identifier = created.json()['id']
        assert client.post('/follows', headers=alice, json=payload).json()['id'] == identifier
        row, = client.get('/follows', headers=alice).json()['follows']
        assert row['enabled'] is False and row['due'] is None
        assert client.get('/follows', headers=bob).json()['follows'] == []
        assert client.patch(f'/follows/{identifier}', headers=bob, json={'enabled': True}).status_code == 404
        assert client.patch(f'/follows/{identifier}', headers=alice, json={'enabled': True}).status_code == 204
        assert client.get('/follows', headers=alice).json()['follows'][0]['enabled'] is True
        assert client.delete(f'/follows/{identifier}', headers=bob).status_code == 404
        assert client.delete(f'/follows/{identifier}', headers=alice).status_code == 204


def test_due_watch_recovers_and_stale_claim_cannot_publish(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'wechat', 'tju_yz', 'TJU', {'account': 'tju_yz'})
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    assert store.claim(now=100) is None
    store.toggle('alice', identifier, True)
    original = store.claim(now=100)
    assert store.claim(now=100 + LEASE_SECONDS - 1) is None
    restarted = Store(store.path)
    recovered = restarted.claim(now=500)
    assert original['lease_token'] != recovered['lease_token']
    evidence = [('once', '示例', 'https://mp.weixin.qq.com/s/sample', '摘录')]
    store.finish(original, evidence, None, now=501)
    assert store.list('alice')[0]['evidence'] == []
    restarted.finish(recovered, evidence, None, now=502)
    assert restarted.claim(now=503) is None
    due = 502 + INTERVAL_SECONDS
    assert restarted.list('alice')[0]['due'] == due
    latest = restarted.claim(now=due)
    restarted.finish(latest, evidence, None, now=due)
    assert len(store.list('alice')[0]['evidence']) == 1
    latest = restarted.claim(now=due + INTERVAL_SECONDS)
    store.toggle('alice', identifier, False)
    store.finish(latest, [('other', *evidence[0][1:])], None, now=due + INTERVAL_SECONDS)
    assert len(store.list('alice')[0]['evidence']) == 1


def test_busy_follow_defers_without_claiming_a_completed_check(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', {})
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)
    original = store.claim(now=100)
    store.defer_busy(original, now=100)
    row, = store.list('alice')
    assert row['enabled'] == 1 and row['error'] == 'FOLLOW_SOURCE_BUSY'
    assert row['last_checked'] is None and row['evidence'] == []
    retry_at = 100 + BUSY_RETRY_SECONDS
    assert store.claim(now=retry_at - 1) is None
    retry = store.claim(now=retry_at)
    store.defer_busy(original, now=retry_at + 1)
    assert store.list('alice')[0]['due'] == retry_at
    store.toggle('alice', identifier, False)
    store.defer_busy(retry, now=retry_at + 2)
    row, = store.list('alice')
    assert row['enabled'] == 0 and row['due'] is None


def test_wechat_only_saves_matching_verified_publisher_and_pauses(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'wechat', 'tju_yz', 'TJU', {'account': 'tju_yz'})
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)

    async def search_wechat(query, *, campus_alias):
        assert '天津大学研究生招生' in query and campus_alias == 'tju_yz'
        return WeChatResults(items=[
            WeChatHit(title='已核验', url='https://mp.weixin.qq.com/s/source', read_status='readable',
                      evidence_url=UNIVERSITY_WECHAT_IDS['tju_yz'], excerpt='正文摘录'),
            WeChatHit(title='其他账号', url='https://mp.weixin.qq.com/s/other', read_status='readable',
                      evidence_url=UNIVERSITY_WECHAT_IDS['shsmuyzb']),
            WeChatHit(title='待验证', url='https://mp.weixin.qq.com/s/blocked', read_status='verification_required'),
        ])

    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.search_wechat', search_wechat)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100, owner_active=lambda _: True)
    follow, = store.list('alice')
    assert follow['enabled'] == 0 and follow['error'] == 'VERIFICATION_REQUIRED'
    evidence, = follow['evidence']
    assert evidence['title'] == '已核验'
    assert store.claim(now=100 + INTERVAL_SECONDS) is None


def test_xhs_requires_all_mentor_identity_fields_and_honors_quota(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    criteria = {'name': '张三', 'school': '示例大学', 'department': '示例学院'}
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', criteria)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)

    async def search_xhs(owner, query):
        assert owner == 'worker' and '最新' in query
        return [
            {'url': 'https://www.xiaohongshu.com/explore/same', 'title': '同名', 'match_text': '张三 某大学。'},
            {'url': 'https://www.xiaohongshu.com/explore/match', 'title': '有效',
             'match_text': '示例大学示例学院张三老师招生。'},
        ]

    async def quota(owner, query):
        raise XhsSearchUnavailable('UPSTREAM_RATE_LIMITED', [])

    monkeypatch.setattr('baoyan.modules.information_search.xhs_queue.search_xhs', search_xhs)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100, owner_active=lambda _: True)
    evidence, = store.list('alice')[0]['evidence']
    assert evidence['title'] == '有效'
    assert task_store.list('alice') == []
    with closing(sqlite3.connect(task_store.path)) as db:
        assert db.execute('SELECT count(*) FROM research_tasks').fetchone() == (0,)
    monkeypatch.setattr('baoyan.modules.information_search.xhs_queue.search_xhs', quota)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100 + INTERVAL_SECONDS,
            owner_active=lambda _: True)
    assert store.list('alice')[0]['error'] == 'UPSTREAM_RATE_LIMITED'
    assert store.list('alice')[0]['enabled'] == 0


def test_scheduler_registers_real_huey_periodic_task(tmp_path):
    huey, _ = build_queue(Settings(data_dir=tmp_path, api_key='x' * 32))
    names = [task.name for task in huey.read_periodic(datetime(2026, 11, 22, 10, 7))]
    assert 'baoyan.information_search.follows' in names


def test_disabled_or_missing_account_cannot_make_external_follow_request(web, tmp_path, monkeypatch, task_store):
    _, _, _, _, account_dir, user = web
    settings = AccountSettings(account_dir)
    real_owner = user['id']
    missing_owner = '687d3684-0e1d-4af7-90cc-8610efb4d453'
    store = Store(tmp_path / 'follows.db')
    now = 100
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: now)
    assert can_run_background_job(real_owner, settings)
    with closing(sqlite3.connect(settings.database)) as db, db:
        db.execute('UPDATE "user" SET is_active=0 WHERE id=?', (real_owner,))

    async def never_called(*args, **kwargs):
        raise AssertionError('Inactive or missing accounts must not call external sources')

    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.collect', never_called)
    for owner in (real_owner, missing_owner):
        identifier = store.add(owner, 'wechat', 'tju_yz', 'TJU', {'account': 'tju_yz'})
        store.toggle(owner, identifier, True)
        run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: now,
                owner_active=lambda account: can_run_background_job(account, settings))
        follow, = store.list(owner)
        assert not follow['enabled'] and follow['error'] == 'FOLLOW_OWNER_INACTIVE'


def test_disabling_account_during_request_discards_evidence(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'wechat', 'tju_yz', 'TJU', {'account': 'tju_yz'})
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)
    eligibility = iter((True, False))

    async def collect(*args, **kwargs):
        return [('source', '标题', 'https://mp.weixin.qq.com/s/example', '摘录')], None

    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.collect', collect)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100,
            owner_active=lambda _: next(eligibility))
    row, = store.list('alice')
    assert not row['enabled'] and row['error'] == 'FOLLOW_OWNER_INACTIVE'
    assert row['evidence'] == []


def test_follow_shares_capacity_with_already_queued_user_searches(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    criteria = {'name': '张三', 'school': '示例大学', 'department': '示例学院'}
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', criteria)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)
    task_store.create(ResearchRequest(mode='collect', keywords=['先前检索一']), 'alice', 'prior-1')
    task_store.create(ResearchRequest(mode='collect', keywords=['先前检索二']), 'alice', 'prior-2')
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100, owner_active=lambda _: True)
    remaining = task_store.list('alice')
    assert len(remaining) == 2 and all(task.status == 'queued' for task in remaining)
    follow, = store.list('alice')
    assert follow['enabled'] == 1 and follow['error'] == 'FOLLOW_SOURCE_BUSY'
    assert follow['due'] == 100 + BUSY_RETRY_SECONDS
    assert follow['last_checked'] is None and follow['evidence'] == []

def test_wechat_discovery_inbox_baseline_dedup_isolation_and_paused_lease(tmp_path, monkeypatch):
    store = Store(tmp_path/'follows.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 50)
    def item(key):
        return (key, key, 'https://mp.weixin.qq.com/s/'+key, '推免报名')
    targets = [store.add('alice','wechat',target,target,{'topic':target},enabled=True)
               for target in ('同济大学','化学学院')]
    assert store.add('alice','wechat','同济大学','同济大学',{},enabled=True) == targets[0]
    for i in range(2):
        store.finish(store.claim(now=50), [item('old')], None, now=50)
    assert store.inbox('alice',False) == []
    now = 50 + INTERVAL_SECONDS
    for i in range(2):
        store.finish(store.claim(now=now), [item('old'),item('new')], None, now=now)
    saved, = store.inbox('alice',True)
    assert saved['title'] == 'new' and not store.inbox('bob',False)
    assert not store.read('bob',saved['id']) and store.read('alice',saved['id'])
    assert not store.inbox('alice',True)
    claim = store.claim(now=now+INTERVAL_SECONDS)
    store.toggle('alice',claim['id'],False)
    store.finish(claim, [item('stale')], None, now=now+INTERVAL_SECONDS)
    assert [row['title'] for row in store.inbox('alice',False)] == ['new']

def test_article_follow_requires_verified_identity_and_duplicate_keeps_pause(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(create_router(Store(tmp_path/'f.db'), None, lambda: 'owner'))
    article = {'publisher':'精选保研','publisher_alias':'','publisher_id':'selected01'}
    article.update(url='https://mp.weixin.qq.com/s/example',title='seed article',text='example content')
    monkeypatch.setattr('baoyan.modules.information_search.follow_api.read_article',
                        lambda url, include_publisher: article)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["selected01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS','{}')
    with TestClient(app) as client:
        body = {'url':'https://mp.weixin.qq.com/s/example'}
        identifier = client.post('/wechat-article-follows', json=body).json()['id']
        assert client.get('/follows').json()['follows'][0]['evidence'][0]['title'] == 'seed article'
        client.patch('/follows/'+identifier, json={'enabled':False})
        assert client.post('/wechat-article-follows',json=body).json()['id'] == identifier
        assert not client.get('/follows').json()['follows'][0]['enabled']
        article['publisher_id'] = 'unknown01'
        assert client.post('/wechat-article-follows',json=body).status_code == 422

@pytest.mark.parametrize('legacy_error', [None, 'FOLLOW_TEMPORARILY_UNAVAILABLE'])
def test_old_follow_first_post_upgrade_delivery(tmp_path,monkeypatch,legacy_error):
    store=Store(tmp_path/'old.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time',lambda:1)
    store.add('alice','wechat','tju_yz','TJU',{'account':'tju_yz'},enabled=True)
    old=('old','原有','https://mp.weixin.qq.com/s/old','夏令营')
    added=('new','新增','https://mp.weixin.qq.com/s/new','推免')
    store.finish(store.claim(now=1),[old],legacy_error,now=1)
    if legacy_error:
        store.toggle('alice', store.list('alice')[0]['id'], False)
        store.toggle('alice', store.list('alice')[0]['id'], True)
    with sqlite3.connect(store.path) as db:
        db.execute('DROP TABLE wechat_baselines')
        db.execute('DROP TABLE wechat_inbox')
    reopened=Store(store.path)
    now=1+INTERVAL_SECONDS
    assert [e['title'] for e in reopened.list('alice')[0]['evidence']] == ['原有']
    reopened.finish(reopened.claim(now=now), [old, added], None, now=now)
    assert not reopened.inbox('alice', False)
    later = ('later', '后续新增', 'https://mp.weixin.qq.com/s/later', '招生')
    now += INTERVAL_SECONDS
    reopened.finish(reopened.claim(now=now), [old, added, later], None, now=now)
    assert [row['title'] for row in reopened.inbox('alice', False)] == ['后续新增']

@pytest.mark.parametrize('criteria', [
    {'topic': '天津大学'},
    {'publisher_id': 'selected01', 'name': '测试公众号'},
    {'account': 'tju_yz'},
])
def test_wechat_first_failed_reads_retry_before_delivering_new_items(tmp_path, monkeypatch, criteria):
    from baoyan.web_sources import WebError
    from baoyan.modules.message_sources import wechat_search

    store = Store(tmp_path / 'follow.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.add('alice', 'wechat', 'target', '目标', criteria, enabled=True)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    # Run the real search, publisher checks, scheduler, baseline and inbox.
    candidates = {}

    async def search(self, query):
        return [{'title': '索引摘要', 'url': 'https://mp.weixin.qq.com/s/' + slug} for slug in candidates]

    def read(url, *, include_publisher):
        slug = url.rsplit('/', 1)[-1]
        if candidates[slug] == 'timeout':
            raise WebError('OFFICIAL_CONNECTION_FAILED')
        if candidates[slug] == '500':
            raise WebError('OFFICIAL_HTTP_ERROR')
        return dict(title=slug, text='天津大学夏令营招生', publisher='测试公众号',
                    publisher_id='selected01', publisher_alias='tju_yz')

    monkeypatch.setattr(wechat_search.NativeWeb, 'search', search)
    monkeypatch.setattr(wechat_search.wechat, 'read_article', read)

    def tick(day, batch, *, error, baseline, inbox):
        candidates.clear()
        candidates.update(batch)
        run_due(Store(store.path), task_store=None, xhs_enabled=False, clock=lambda: 100 + day * INTERVAL_SECONDS,
                owner_active=lambda owner: True)
        row, = store.list('alice')
        assert row['enabled'] and row['error'] == error
        with store.database() as db:
            assert bool(db.execute('SELECT 1 FROM wechat_baselines').fetchone()) == baseline
        assert {item['title'] for item in store.inbox('alice', False)} == set(inbox)

    temporary = 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    tick(0, {'old': 'timeout', 'old2': '500'}, error=temporary, baseline=False, inbox=[])
    tick(1, {'old': 'ok', 'old2': '500'}, error=temporary, baseline=False, inbox=[])
    tick(2, {'old': 'ok', 'old2': 'ok'}, error=None, baseline=True, inbox=[])
    tick(3, {'new': 'ok', 'new2': 'timeout'}, error=temporary, baseline=True, inbox=['new'])
    tick(4, {'new': 'ok', 'new2': 'ok'}, error=None, baseline=True, inbox=['new', 'new2'])


def test_no_wechat_candidates_remain_pending(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follow.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.add('alice', 'wechat', 'topic', '夏令营', {'topic':'夏令营'}, enabled=True)

    async def no_candidates(query):
        return WeChatResults(items=[])

    monkeypatch.setattr('baoyan.modules.information_search.follow_runner.search_wechat', no_candidates)
    run_due(store, task_store=None, xhs_enabled=False, clock=lambda: 100, owner_active=lambda owner: True)
    with store.database() as db:
        assert db.execute('SELECT COUNT(*) FROM wechat_baselines').fetchone()[0] == 0
    assert store.list('alice')[0]['error'] == 'FOLLOW_NO_VERIFIED_ARTICLES'


def test_short_link_keys_upgrade_in_place_before_delivery(tmp_path, monkeypatch):
    import json

    store = Store(tmp_path / 'legacy.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 1)
    ident = store.add('alice', 'wechat', 'account', 'account', {}, enabled=True)
    old_url = 'https://mp.weixin.qq.com/s/shortLink'
    legacy = json.dumps('/s/shortLink')
    store.finish(store.claim(now=1), [(legacy, 'existing', old_url, '')], None, now=1)
    with sqlite3.connect(store.path) as db:
        db.execute('DROP TABLE wechat_baselines')
    canonical = json.dumps(['verified-account', '22', '1'])
    updated = (canonical, 'existing', old_url + '?scene=1', '')
    new = (json.dumps(['verified-account', '23', '1']), 'new', 'https://mp.weixin.qq.com/s/new', '')
    for tick, rows in enumerate(([updated], [updated, new], [updated, new]), 1):
        store = Store(store.path)
        now = 1 + tick * INTERVAL_SECONDS
        store.finish(store.claim(now=now), rows, None, now=now)
        assert [r['title'] for r in store.inbox('alice', False)] == ([] if tick == 1 else ['new'])
    with sqlite3.connect(store.path) as db:
        assert dict(db.execute('SELECT source_key,title FROM follow_evidence WHERE follow_id=?', (ident,))) == {
            canonical: 'existing', new[0]: 'new'}


@pytest.mark.parametrize("target_type", ["publisher", "campus"])
@pytest.mark.parametrize("first_result", ["short", "long", "conflict", "empty"])
def test_targeted_wechat_follow_checks_identity_before_baseline(tmp_path, monkeypatch, target_type, first_result):
    import json
    from baoyan.modules.message_sources import wechat_search

    store = Store(tmp_path / "follow.db")
    monkeypatch.setattr("baoyan.modules.information_search.follows.time.time", lambda: 100)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic")
    campus = target_type == "campus"
    selected = "campus-id" if campus else "selected01"
    monkeypatch.setenv("BAOYAN_WECHAT_SELECTED_IDS", "[]" if campus else json.dumps([selected]))
    monkeypatch.setenv("BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS", '{"conflict-id":"https://other.edu.cn/wechat"}')
    criteria = {"account": "tju_yz"} if campus else {"publisher_id": selected, "name": "Target publisher"}
    site = "https://mp.weixin.qq.com/s"
    store.add("alice", "wechat", selected, "Target publisher", criteria, enabled=True,
              seed=(json.dumps("/s/seed"), "Seed article", site + "/seed", "Seed excerpt"))
    wrong = site + ("/wrong" if first_result != "long" else "?__biz=other000&mid=1&idx=1")
    conflicting = site + "/conflicting"
    target_alias = "tju_yz" if campus else ""
    results = []
    read_urls = []

    async def search(self, query):
        return [{"title": "Index title", "url": url} for url in results]

    def read(url, *, include_publisher):
        read_urls.append(url)
        publisher, alias = selected, target_alias
        if url == wrong:
            publisher, alias = "other000", "SJTUME-PG"
        elif url == conflicting:
            publisher, alias = ("conflict-id" if campus else selected), "tju_yz"
        return dict(title=url.rsplit("/", 1)[-1], text="Synthetic article", publisher="Test",
                    publisher_id=publisher, publisher_alias=alias)

    monkeypatch.setattr(wechat_search.NativeWeb, "search", search)
    monkeypatch.setattr(wechat_search.wechat, "read_article", read)

    def tick(day, urls, *, error, baselined, expected):
        results[:] = urls
        reopened = Store(store.path)
        run_due(reopened, task_store=None, xhs_enabled=False, clock=lambda: 100 + day * INTERVAL_SECONDS,
                owner_active=lambda _: True)
        row, = reopened.list("alice")
        assert row["enabled"] and row["error"] == error
        with reopened.database() as db:
            assert bool(db.execute("SELECT 1 FROM wechat_baselines").fetchone()) == baselined
        assert [item["title"] for item in reopened.inbox("alice", False)] == expected

    if first_result == "empty":
        tick(0, [], error='FOLLOW_NO_VERIFIED_ARTICLES', baselined=False, expected=[])
        assert not read_urls
        return
    candidate = conflicting if first_result == "conflict" else wrong
    tick(0, [candidate], error="FOLLOW_TEMPORARILY_UNAVAILABLE", baselined=False, expected=[])
    assert read_urls == ([] if first_result == "long" and not campus else [candidate])
    historical = [wrong, site + "/seed", site + "/old-article"]
    tick(1, historical, error=None, baselined=True, expected=[])
    for day in (2, 3):
        tick(day, historical + [site + "/new-article"], error=None, baselined=True, expected=["new-article"])


def test_legacy_empty_marker_with_seed_does_not_prove_first_verified_baseline(tmp_path, monkeypatch):
    store = Store(tmp_path/'old.db')
    old = ('seed', '原有种子', 'https://mp.weixin.qq.com/s/seed', '')
    added = ('verified', '实际召回', 'https://mp.weixin.qq.com/s/verified', '')
    ident = store.add('alice','wechat','acct','目标',{},enabled=True,seed=old)
    with store.database() as db:
        db.execute('DROP TABLE wechat_baselines')
        db.execute('CREATE TABLE wechat_baselines(follow_id TEXT PRIMARY KEY)')
        db.execute('INSERT INTO wechat_baselines VALUES (?)', (ident,))
        db.execute('UPDATE follows SET due=NULL')
    reopened = Store(store.path)
    kept, = reopened.list('alice')
    assert not kept['baseline_ready'] and kept['evidence'][0]['title'] == '原有种子'
    claim = reopened.claim(now=kept['due'])
    reopened.finish(claim, [added], None, now=kept['due'])
    assert reopened.list('alice')[0]['due'] == kept['due'] + INTERVAL_SECONDS
    with reopened.database() as db:
        assert db.execute('SELECT verified_key FROM wechat_baselines').fetchone()[0] == 'verified'
        assert not db.execute('SELECT 1 FROM wechat_inbox').fetchone()


def test_delivery_upgrade_resumes_only_enabled_verified_sources(tmp_path, monkeypatch):
    import json
    now = 100
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: now)
    old = (json.dumps('/s/baseline'), '基线原文', 'https://mp.weixin.qq.com/s/baseline', '合成原文')
    new = (json.dumps('/s/news'), '后续通知', 'https://mp.weixin.qq.com/s/news', '合成通知')
    path = tmp_path/'upgraded.sqlite3'
    store = Store(path)
    active = store.add('alice','wechat','biz:verified01','公众号',{'publisher_id':'verified01','name':'公众号'},enabled=True)
    paused = store.add('bob','wechat','biz:verified01','公众号',{'publisher_id':'verified01','name':'公众号'},enabled=False)
    # Exact persisted shape after baseline-only has finished and stopped scheduling.
    with store.database() as db:
        for identifier in (active, paused):
            db.execute('INSERT INTO follow_evidence VALUES(?,?,?,?,?,?)', (identifier,*old,now))
            db.execute('INSERT INTO wechat_baselines(follow_id,verified_key) VALUES(?,?)', (identifier,old[0]))
        db.execute('UPDATE follows SET last_checked=?,due=NULL', (now,))
        db.execute('DROP TABLE wechat_inbox')

    upgraded = Store(path)
    first_due = upgraded.list('alice')[0]['due']
    assert first_due == now + INTERVAL_SECONDS
    assert upgraded.list('bob')[0]['due'] is None
    assert upgraded.claim(now=first_due-1) is None
    batch = upgraded.claim(now=first_due)
    assert batch['id'] == active
    upgraded.finish(batch, [old, new], None, now=first_due)
    assert [row['title'] for row in upgraded.inbox('alice', False)] == ['后续通知']
    assert Store(path).inbox('bob', False) == []
    assert upgraded.read('alice',upgraded.inbox('alice',False)[0]['id'])
    later = Store(path)
    due = later.list('alice')[0]['due']
    later.finish(later.claim(now=due), [old,new], None, now=due)
    assert len(later.inbox('alice', False)) == 1 and not later.inbox('alice', True)
    assert later.list('bob')[0]['enabled'] == 0 and later.claim(now=due) is None


@pytest.mark.parametrize('missing_key', [None, '', 'unrelated'])
def test_restart_reschedules_only_unbacked_marker(tmp_path, missing_key, monkeypatch):
    store = Store(tmp_path / 'baseline.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    seed = ('healthy', 'seed', 'https://mp.weixin.qq.com/s/seed', '')
    healthy = store.add('one', 'wechat', 'one', 'one', {}, enabled=True, seed=seed)
    pending = store.add('two', 'wechat', 'two', 'two', {}, enabled=True)
    with store.database() as db:
        db.execute('DROP TABLE wechat_baselines')
        db.execute('CREATE TABLE wechat_baselines(follow_id TEXT PRIMARY KEY, verified_key TEXT)')
        db.executemany('INSERT INTO wechat_baselines VALUES (?,?)', [(healthy, 'healthy'), (pending, missing_key)])
        db.execute('UPDATE follows SET due=NULL,lease_token="stale",lease_until=2000')
    reopened = Store(store.path)
    assert reopened.list('one')[0]['baseline_ready'] and not reopened.list('two')[0]['baseline_ready']
    claim = reopened.claim(now=100)
    assert claim['id'] == pending
    reopened.finish(claim, [('actual', *seed[1:])], None, now=100)
    assert Store(store.path).list('two')[0]['due'] == 100 + INTERVAL_SECONDS


def test_verified_baseline_stays_bound_after_short_link_key_upgrade(tmp_path, monkeypatch):
    import json
    from baoyan.modules.message_sources.wechat_search import article_key

    store = Store(tmp_path / 'verified-short.sqlite3')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    ident = store.add('alice', 'wechat', 'source', '公众号', {}, enabled=True)
    old_url = 'https://mp.weixin.qq.com/s/oldShort'
    old = (json.dumps(article_key(old_url)), '老文', old_url, '')
    store.finish(store.claim(now=100), [old], None, now=100)
    key = json.dumps(['selected01', '31', '1'])
    upgraded = (key, '老文', old_url + '?scene=8', '')
    news = (json.dumps(['selected01', '32', '1']), '新文', 'https://mp.weixin.qq.com/s/newShort', '')
    # Some versions persisted both representations before consolidation.
    with store.database() as db:
        for source_key, read in ((old[0], 1), (key, 0)):
            db.execute("""INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found,is_read)
                          VALUES(?,?,?,?,?,?,?,?)""", ('alice',source_key,'公众号',old[1],old_url,'',100,read))
    now = 100 + INTERVAL_SECONDS
    store.finish(store.claim(now=now), [upgraded, news], None, now=now)
    reopened = Store(store.path)
    assert reopened.list('alice')[0]['baseline_ready']
    with reopened.database() as db:
        assert db.execute('SELECT verified_key FROM wechat_baselines WHERE follow_id=?', (ident,)).fetchone()[0] == key
    assert [row['title'] for row in reopened.inbox('alice', True)] == ['新文']
    assert len(reopened.inbox('alice', False)) == 2


def test_prior_campus_daily_history_and_hidden_topic_resume_without_replay(tmp_path, monkeypatch):
    store = Store(tmp_path/'previous.db')
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 10)
    campus = store.add('alice','wechat','tju_yz','高校',{'account':'tju_yz'},enabled=True)
    topic = store.add('bob','wechat','discovery:招生','公开发现 · 招生',{'topic':'招生'},enabled=True)
    old = ('old','已有证据','https://mp.weixin.qq.com/s/old','招生')
    seed = ('seed','本轮现有原文','https://mp.weixin.qq.com/s/seed','招生')
    new = ('new','新增原文','https://mp.weixin.qq.com/s/new','招生')
    with store.database() as db:
        # Prior version still polled campus aliases, and left preview topic rows dormant and intact.
        for identifier in (campus,topic):
            db.execute('INSERT INTO follow_evidence VALUES (?,?,?,?,?,?)',(identifier,*old,1))
    for tick, expected in enumerate(([], [new[1]], [new[1]])):
        now = 10+tick*INTERVAL_SECONDS
        for _ in range(2):
            claimed = store.claim(now=now)
            store.finish(claimed,[old,seed] if not tick else [old,seed,new],None,now=now)
        for owner in ('alice','bob'):
            [row] = store.list(owner)
            assert row['baseline_ready'] and not row['baseline_only']
            assert row['due'] == now+INTERVAL_SECONDS
            assert [r['title'] for r in store.inbox(owner,False)] == expected
            assert old[1] in [entry['title'] for entry in row['evidence']]
