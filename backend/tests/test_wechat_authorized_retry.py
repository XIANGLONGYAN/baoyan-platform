"""A user-initiated server read can resume one exact, already pending original."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


A, B = ('https://mp.weixin.qq.com/s/' + name for name in ('one', 'two'))
PUBLISHER = 'fixture01'


@pytest.mark.parametrize('case', ['same', 'concurrent', 'old', 'expired', 'other_owner', 'other_url',
                                  'publisher', 'bad_date', 'topic', 'replaced', 'already_seen', 'tail', 'forgery',
                                  'future', 'lease', 'other_follow', 'name_overlap', 'queued_overlap',
                                  'queued_expired', 'different_article', 'interrupted', 'interrupted_expired'])
def test_authorized_retry(tmp_path, monkeypatch, case):
    start = 1_800_000_000
    now = start
    owner = 'alice'
    monkeypatch.setattr(time, 'time', lambda: now)
    for key, value in [('SELECTED_IDS', '[]'), ('UNIVERSITY_ACCOUNTS', '{}'), ('PUBLIC_SOURCE_PAGES', '{}')]:
        monkeypatch.setenv('BAOYAN_WECHAT_' + key, value)
    reads = Counter()

    def read(url, **options):
        reads[url] += 1
        if (case == 'forgery' or reads[url] > 1 or (case == 'other_url' and url == A)
                or (url == B and case == 'tail')):
            raise WebError('VERIFICATION_REQUIRED')
        publisher = 'someone01' if case == 'publisher' else PUBLISHER
        return dict(title='公开文章', text='招生', publisher='保研人', publisher_alias='', publisher_id=publisher,
                    article_key=(publisher, '1' if url == A else '2', '1'),
                    published_at={'bad_date': None, 'already_seen': start - 1, 'future': now + 300}.get(case, start + 20))

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    path = tmp_path / 'follow.sqlite'
    store = Store(path)
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: owner))
    client = TestClient(app)
    criteria = dict(name='保研人', publisher_id=PUBLISHER, unlisted_publisher=True)
    if case == 'topic':
        criteria['publisher_topics'] = ['招生']
    identifier = store.add(owner, 'wechat', 'biz:' + PUBLISHER, '保研人', criteria,
                           enabled=True, recurring_on_create=True)
    now += 60
    lookup = '/wechat-account-lookup'
    resume = f'/follows/{identifier}/resume-verification'

    def pause():
        claim = store.claim(now=now)
        claim['verification_url'] = A
        if case == 'tail':
            claim['verification_pending'] = (B,)
        reason = 'FOLLOW_TEMPORARILY_UNAVAILABLE' if case.startswith('interrupted') else 'VERIFICATION_REQUIRED'
        store.finish(claim, [], reason, now=now, pause=True)
        return store.list(owner)[0]['verification']['token']

    if case == 'old':
        assert client.post(lookup, json={'query': A}).status_code == 200
    token = pause()
    if case == 'other_owner':
        owner = 'bob'
        assert client.post(resume, json={'token': token}).status_code == 404
    if case == 'forgery':
        assert client.post(lookup, json={'query': A, 'verification': [identifier, token]}).status_code == 422
        assert not store.lookup_receipt(owner, A, PUBLISHER)
    elif case != 'old':
        response = client.post(lookup, json={'query': B if case == 'other_url' else A})
        assert response.status_code == 200 and token not in response.text
    owner = 'alice'
    assert not client.get('/wechat-inbox').json()
    if case in ('expired', 'interrupted_expired'):
        now += 600
    if case == 'replaced':
        assert store.resume_verification(owner, identifier, token) == 'ok'
        token = pause()
    if case == 'other_follow':
        assert client.delete(f'/follows/{identifier}').status_code == 204
        identifier = store.add(owner, 'wechat', 'biz:' + PUBLISHER, '保研人', criteria,
                               enabled=True, recurring_on_create=True)
        resume = f'/follows/{identifier}/resume-verification'
        token = pause()
    if case == 'lease':
        delayed = store.lookup_receipt(owner, A, PUBLISHER)
        assert store.resume_verification(owner, identifier, token) == 'ok'
        assert store.claim(now=now)['verified_retry_article']['url'] == A
        # A second read completing after claim must not re-arm that lease.
        store.save_lookup_receipts(owner, [delayed])
        assert 'verification' not in store.lookup_receipt(owner, A, PUBLISHER)
        now += 500

    if case in ('name_overlap', 'queued_overlap', 'queued_expired', 'different_article'):
        # A name lookup can finish while a direct lookup is waiting for
        # confirmation or while its resumed task is waiting for a worker.
        if case != 'name_overlap':
            assert client.post(resume, json={'token': token}).status_code == 204
        now += 30
        ordinary = store.lookup_receipt(owner, A, PUBLISHER)
        ordinary.pop('verification')
        ordinary.pop('published_at')
        if case == 'different_article':
            ordinary['article_key'][1] = '234'
        store.save_lookup_receipts(owner, [ordinary])
        if case == 'queued_expired':
            now += 570
            assert store.lookup_receipt(owner, A, PUBLISHER) is None

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(client.post, resume, json={'token': token}) for _ in range(3 if case == 'concurrent' else 1)]
        assert all(future.result().status_code == 204 for future in futures)

        def tick():
            return follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False,
                                         clock=lambda: now, owner_active=lambda user: user == 'alice', wechat_only=True)

        ticks = [pool.submit(tick) for _ in futures]
        assert sum(bool(t.result()) for t in ticks) == 1
    inbox = client.get('/wechat-inbox').json()
    status = store.list(owner)[0]['verification']
    if case in ('same', 'concurrent', 'tail', 'already_seen', 'name_overlap', 'queued_overlap', 'interrupted'):
        assert reads[A] == 1
        assert 'verification' not in store.lookup_receipt(owner, A, PUBLISHER)
        assert [row['url'] for row in inbox] == ([] if case == 'already_seen' else [A])
        if case == 'tail':
            assert status['url'] == B and status['token'] != token
        else:
            assert not status
    else:
        assert reads[A] == (1 if case == 'other_url' else 2)
        assert not inbox and status['url'] == A and status['token'] != token
    owner = 'bob'
    assert not client.get('/wechat-inbox').json()


@pytest.mark.parametrize('topic, delivered', [('储能', True), ('量子', False)])
def test_topic_added_after_excerpt_claim(tmp_path, monkeypatch, topic, delivered):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    for key in ('SELECTED_IDS', 'UNIVERSITY_ACCOUNTS', 'PUBLIC_SOURCE_PAGES'):
        monkeypatch.setenv('BAOYAN_WECHAT_' + key, '[]' if key == 'SELECTED_IDS' else '{}')
    reads = []

    def read(url, **options):
        reads.append(url)
        return dict(title='招生', text='正文' * 150 + '储能', publisher='保研人', publisher_alias='',
                    publisher_id=PUBLISHER, article_key=(PUBLISHER, '1', '1'), published_at=now - 10)

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    store = Store(tmp_path / 'follow.sqlite')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    identifier = store.add('alice', 'wechat', 'biz:' + PUBLISHER, '保研人',
                           dict(name='保研人', publisher_id=PUBLISHER, unlisted_publisher=True),
                           seed=('["fixture01", "2", "1"]', '旧文章', B, '旧内容'), seed_publisher=PUBLISHER,
                           enabled=True, recurring_on_create=True)
    history = client.get('/wechat-articles').json()
    assert [row['url'] for row in history] == [B]
    now += 60
    claim = store.claim(now=now)
    claim['verification_url'] = A
    store.finish(claim, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    assert client.post('/wechat-account-lookup', json={'query': A}).status_code == 200
    token = store.list('alice')[0]['verification']['token']
    assert store.resume_verification('alice', identifier, token) == 'ok'
    finish = store.finish

    def edit_then_finish(follow, *args, **kwargs):
        assert '储能' not in follow['verified_retry_article']['text']
        assert client.put(f'/follows/{identifier}/topics', json={'topics': [topic]}).status_code == 204
        finish(follow, *args, **kwargs)

    def tick(worker):
        return follow_runner.run_due(worker, task_store=None, xhs_enabled=False, clock=lambda: now,
                                     owner_active=lambda owner: owner == 'alice', wechat_only=True)

    monkeypatch.setattr(store, 'finish', edit_then_finish)
    assert tick(store)
    assert reads == [A]
    assert not client.get('/wechat-inbox').json()
    assert client.get('/wechat-articles').json() == history
    assert tick(Store(store.path))
    assert reads == [A, A]
    assert [row['url'] for row in client.get('/wechat-inbox').json()] == ([A] if delivered else [])
    assert not tick(Store(store.path))
