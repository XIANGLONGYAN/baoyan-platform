"""Synthetic end-to-end checks for the official Zhihu follow flow."""

import asyncio
from hashlib import sha256

from fastapi.testclient import TestClient
import httpx2
import pytest

from baoyan.accounts import AccountSettings, can_run_background_job
from baoyan.modules.information_search.follows import INTERVAL_SECONDS, Store
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.zhihu.connector import ZhihuEvidence, ZhihuSearch, ZhihuSearchError
from test_web import HEADERS, ORIGIN, signup, web


BASE = '/web-api/information-search'
QUERY = '示例大学 夏令营'
URL = 'https://www.zhihu.com/question/100/answer/101'


class MockSearch:
    def __init__(self):
        self.calls = []
        self.variant = 'first'

    async def search(self, query, *, count):
        self.calls.append((query, count))
        return [
            ZhihuEvidence('z:answer:101', 'answer', '示例大学夏令营面经', URL + '?ref=' + self.variant,
                          '样例作者', '示例大学夏令营专业面试经验。', 1, 2),
            ZhihuEvidence('z:article:11', 'article', '别校夏令营', 'https://zhuanlan.zhihu.com/p/11',
                          '另校作者', '另一个学校的夏令营，主题不同。', 1, 2),
            ZhihuEvidence('z:question:12', 'question', '示例大学读研', 'https://www.zhihu.com/question/12',
                          '某用户', '示例大学无关内容。', 1, 2),
        ]


def test_cookie_follow_inbox_filters_deduplicates_and_revokes(web, monkeypatch):
    alice, task_store, _, _, account_path, _ = web
    follow_store = Store(task_store.path.with_name('information-follows.sqlite3'))
    now = 100
    mock = MockSearch()
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: now)

    def add(query):
        return alice.post(BASE + '/follows', headers=HEADERS, json={'platform': 'zhihu', 'query': query})

    def tick():
        run_due(follow_store, task_store=task_store, xhs_enabled=False, clock=lambda: now, zhihu_searcher=mock,
                owner_active=lambda owner: can_run_background_job(owner, AccountSettings(account_path)))

    def inbox(client=alice, unread=False):
        return client.get(BASE + '/zhihu-inbox', headers=HEADERS, params={'unread_only': unread}).json()['items']

    assert add('https://example.org/path').status_code == 422
    first = add(QUERY)
    assert first.status_code == 200
    follow_id = first.json()['id']
    assert add('夏令营  示例大学').json()['id'] == follow_id
    tick()
    assert not mock.calls
    path = BASE + '/follows/' + follow_id
    assert alice.patch(path, headers=HEADERS, json={'enabled': True}).status_code == 204
    tick()
    assert mock.calls == [(QUERY, 3)]
    item, = inbox(unread=True)
    assert item['url'] == URL + '?ref=first' and item['found'] == 100 and not item['read']
    reference = sha256(b'www.zhihu.com/question/100/answer/101').hexdigest()
    assert item['id'] == reference
    read_path = f'{BASE}/zhihu-inbox/{reference}/read'
    with TestClient(alice.app, base_url=ORIGIN, client=('127.0.0.1', 12344)) as bob:
        signup(bob, account_path, 'bob-zhihu@example.com')
        assert inbox(bob) == []
        assert bob.post(read_path, headers=HEADERS).status_code == 404
        assert bob.delete(path, headers=HEADERS).status_code == 404
    assert alice.post(read_path, headers=HEADERS).status_code == 204
    assert inbox(unread=True) == [] and inbox()[0]['read']

    # Overlapping personal follows and a changed attribution query collapse to one item.
    second_id = add('示例大学 面试').json()['id']
    now += INTERVAL_SECONDS
    assert alice.patch(BASE + '/follows/' + second_id, headers=HEADERS, json={'enabled': True}).status_code == 204
    mock.variant = 'repeat'
    tick()
    tick()
    only, = inbox()
    assert only == {**item, 'read': True}
    assert alice.patch(path, headers=HEADERS, json={'enabled': False}).status_code == 204
    assert inbox()[0]['read']
    assert alice.delete(path, headers=HEADERS).status_code == 204
    assert inbox()[0]['read']

    # Removing the last follow revokes the claim and excludes the inbox item.
    now += INTERVAL_SECONDS
    claim = follow_store.claim(now=now)
    assert claim['id'] == second_id
    assert alice.delete(BASE + '/follows/' + second_id, headers=HEADERS).status_code == 204
    follow_store.finish(claim, [(reference, '旧任务', URL, '不得写入')], None, now=now)
    assert inbox() == []


def test_follow_missing_key_pauses_and_quota_defers(tmp_path):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('owner', 'zhihu', QUERY, QUERY, {'query': QUERY})
    store.toggle('owner', identifier, True)

    def run(searcher):
        due = store.list('owner')[0]['due']
        run_due(store, task_store=None, xhs_enabled=False, clock=lambda: due,
                owner_active=lambda _: True, zhihu_searcher=searcher)
        return store.list('owner')[0]

    assert run(None)['error'] == 'ZHIHU_NOT_CONFIGURED'
    assert not store.list('owner')[0]['enabled']

    class Quota:
        async def search(self, query, *, count):
            raise ZhihuSearchError('ZHIHU_FREE_QUOTA_UNAVAILABLE')

    store.toggle('owner', identifier, True)
    follow = run(Quota())
    assert follow['enabled'] and follow['error'] == 'ZHIHU_FREE_QUOTA_UNAVAILABLE' and not follow['evidence']
    assert follow['due'] - follow['last_checked'] == INTERVAL_SECONDS


@pytest.mark.parametrize("stage", ["quota", "search"])
@pytest.mark.parametrize("code, expected, enabled", [
    (20001, "ZHIHU_AUTH_REQUIRED", False),
    (99999, "FOLLOW_TEMPORARILY_UNAVAILABLE", True),
])
def test_provider_business_error_controls_follow_retry(tmp_path, stage, code, expected, enabled):
    calls = []

    def send(request):
        calls.append(request.url.path)
        if stage == "search" and request.url.path.endswith("/quota"):
            return httpx2.Response(200, json={"Code": 0, "Data": [
                {"APIID": "zhihu_search", "RemainingQuota": 1},
            ]})
        return httpx2.Response(200, json={"Code": code, "Message": "private provider detail"})

    path = tmp_path / "follows.db"
    store = Store(path)
    identifier = store.add("owner", "zhihu", QUERY, QUERY, {"query": QUERY})
    store.toggle("owner", identifier, True)
    client = ZhihuSearch("synthetic", transport=httpx2.MockTransport(send))
    due = store.list("owner")[0]["due"]
    def tick(now):
        run_due(Store(path), task_store=None, xhs_enabled=False, clock=lambda: now,
                owner_active=lambda _: True, zhihu_searcher=client)

    tick(due)
    follow, = Store(path).list("owner")
    assert follow["enabled"] == enabled and follow["error"] == expected
    assert not follow["evidence"]
    count = len(calls)
    assert count == (2 if stage == "search" else 1)
    tick(due + INTERVAL_SECONDS + 1)
    assert len(calls) == (2 * count if enabled else count)


@pytest.mark.asyncio
async def test_distinct_zhihu_clients_serialize_shared_quota_guard(tmp_path):
    remaining = 1
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def send(request):
        nonlocal remaining
        calls.append(request.url.path)
        if request.url.path.endswith('/quota'):
            return httpx2.Response(200, json={'Code': 0, 'Data': [{'APIID': 'zhihu_search', 'RemainingQuota': remaining}]})
        entered.set()
        await release.wait()
        remaining -= 1
        return httpx2.Response(200, json={'Code': 0, 'Data': {'Items': []}})

    lock = tmp_path / 'guard.sqlite3'
    web_client = ZhihuSearch('synthetic', quota_lock=lock, transport=httpx2.MockTransport(send))
    worker_client = ZhihuSearch('synthetic', quota_lock=lock, transport=httpx2.MockTransport(send))
    first = asyncio.create_task(web_client.search(QUERY))
    await asyncio.wait_for(entered.wait(), 2)
    second = asyncio.create_task(worker_client.search(QUERY))
    await asyncio.sleep(.15)
    assert len(calls) == 2
    release.set()
    assert await first == []
    with pytest.raises(ZhihuSearchError, match='ZHIHU_FREE_QUOTA_UNAVAILABLE'):
        await second
    assert len(calls) == 3 and calls[-1].endswith('/quota')
