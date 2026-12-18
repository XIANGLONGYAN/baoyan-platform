"""Offline, including a real follow receipt, a new article and a subsequent stale scan."""
import time
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_operator as directory, wechat_search as ws
from baoyan.web_sources import WebError


PROFILE = directory.find_publisher('机械自动化保研')
SEED = 'https://mp.weixin.qq.com/s/' + 'a' * 22
NEW = 'https://mp.weixin.qq.com/s/' + 'b' * 22
START = 1_790_000_000


def card(heading=PROFILE.heading, link=SEED):
    return f"""<article class="channel-account-record wechat"><header>
        <div class="channel-account-title"><h3>{heading}</h3></div>
        <a class="channel-home-link" href="{link}">访问账号主页</a></header></article>"""


def article(key='101', stamp=START-50, profile=PROFILE):
    return dict(publisher=profile.name, publisher_id=profile.identifier, publisher_alias='',
                title='夏令营通知', text='正文', article_key=(profile.identifier, key, '1'), published_at=stamp)


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_MESSAGE_DB', str(tmp_path/'messages.db'))
    monkeypatch.setattr(directory, 'download', lambda *a, **k: pytest.fail('unexpected connection'))
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: pytest.fail('unexpected index'))
    monkeypatch.setattr(ws.wechat, 'read_article', lambda *a, **k: pytest.fail('unexpected read'))


@pytest.mark.parametrize('unsafe', [
    card(heading='机械自动化保研经验'), card()+card(link=NEW),
    card(link=SEED+'?x=1'), card(link='https://mp.weixin.qq.com.invalid/s/'+'a'*22),
    card(link=SEED.replace('https:', 'http:')), card(link=SEED+'/login'),
])
def test_directory_is_exact_and_not_an_open_link_resolver(monkeypatch, unsafe):
    def download(url, domains, *, check_redirect, max_bytes):
        assert url == directory.DIRECTORY and domains == ('baoyanxinxi.com',)
        with pytest.raises(WebError):
            check_redirect('https://baoyanxinxi.com.invalid/history/')
        return url, 'text/html; charset=utf-8', unsafe.encode()

    monkeypatch.setattr(directory, 'download', download)
    assert not directory.directory_link(PROFILE)
    assert not directory.find_publisher('机械自动化')
    assert not directory.find_publisher('保研')


@pytest.mark.asyncio
@pytest.mark.parametrize('override', [
    dict(publisher='机械保研'), dict(publisher_id='unrelated'), dict(article_key=('unrelated', '101', '1')),
    dict(published_at=None), dict(published_at=START+5),
])
async def test_wrong_identity_or_date_does_not_prove_publisher(monkeypatch, override):
    monkeypatch.setattr(directory, 'directory_link', lambda _: SEED)
    monkeypatch.setattr(ws.wechat, 'read_article', lambda *a, **k: {**article(), **override})
    assert await directory.original(PROFILE, now=START) is None


@pytest.mark.parametrize('profile', directory.PUBLISHERS)
def test_lookup_uses_current_original_not_a_stored_example(tmp_path, monkeypatch, profile):
    html = (card('其他号', NEW)+card(profile.heading)).encode()
    monkeypatch.setattr(directory, 'download', lambda url, *a, **k: (url, 'text/html', html))
    monkeypatch.setattr(ws.wechat, 'read_article', lambda url, **k: article(profile=profile, stamp=1))
    app = FastAPI()
    store = Store(tmp_path/'f.db')
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))
    with TestClient(app) as client:
        for name in {profile.heading, profile.name}:
            match, = client.post('/wechat-account-lookup', json={'query': name}).raise_for_status().json()
            assert (match['url'], match['label'], match['publisher_id']) == (SEED, profile.name, profile.identifier)
            assert not match['official_evidence_url'] and match['discovery_url'] == directory.DIRECTORY
            proof = store.lookup_receipt('a', SEED, profile.identifier)
            assert proof and not proof['reviewed_lookup']
            assert not store.lookup_receipt('b', SEED, profile.identifier)


def test_missing_directory_uses_index_and_rejects_unrelated_publishers_before_read(tmp_path, monkeypatch):
    monkeypatch.setattr(directory, 'directory_link', lambda _: None)
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    wrong = 'https://mp.weixin.qq.com/s?__biz=wrongaccount&mid=102&idx=1'
    index = AsyncMock(return_value=[dict(url=wrong, title=PROFILE.heading), dict(url=SEED, title='入营公告')])
    monkeypatch.setattr(ws.NativeWeb, 'search', index)

    def read(url, **kwargs):
        assert url == SEED
        return article()

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    app = FastAPI()
    store = Store(tmp_path/'f.db')
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))
    with TestClient(app) as client:
        match, = client.post('/wechat-account-lookup', json={'query': PROFILE.heading}).raise_for_status().json()
        assert match['label'] == PROFILE.name and match['url'] == SEED
        assert not match['discovery_url'] and not match['official_evidence_url']
        index.assert_awaited_once()


@pytest.mark.parametrize('same_id', [False, True])
def test_directory_challenge_retry_keeps_pinned_publisher_id(tmp_path, monkeypatch, same_id):
    monkeypatch.setattr(directory, 'directory_link', lambda _: SEED)
    reads = []

    def read(url, **kwargs):
        reads.append(url)
        if len(reads) == 1:
            raise WebError('VERIFICATION_REQUIRED')
        identity = PROFILE.identifier if same_id else 'otherpublisher'
        return dict(publisher=PROFILE.name, publisher_id=identity, publisher_alias='',
                    title='夏令营通知', text='正文', article_key=(identity, '101', '1'), published_at=START - 50)

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    app = FastAPI()
    store = Store(tmp_path/'f.db')
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))
    with TestClient(app) as client:
        challenge = client.post('/wechat-account-lookup', json={'query': PROFILE.heading})
        assert challenge.status_code == 422
        detail = challenge.json()['detail']
        assert detail['code'] == 'VERIFICATION_REQUIRED' and detail['verification_url'] == SEED
        back = client.post('/wechat-account-lookup', json={'query': SEED, 'original_name': PROFILE.heading})
        assert back.status_code == 200
        if same_id:
            match, = back.json()
            assert (match['label'], match['publisher_id'], match['url']) == (PROFILE.name, PROFILE.identifier, SEED)
            assert store.lookup_receipt('a', SEED, PROFILE.identifier)
        else:
            assert back.json() == []
            assert store.lookup_receipt('a', SEED, 'otherpublisher') is None
            assert store.lookup_receipt('a', SEED, PROFILE.identifier) is None
            assert not store.list('a')


def test_verification_stops_directory_lookup(tmp_path, monkeypatch):
    monkeypatch.setattr(directory, 'directory_link', lambda _: SEED)

    def challenge(*args, **kwargs):
        raise WebError('VERIFICATION_REQUIRED')

    monkeypatch.setattr(ws.wechat, 'read_article', challenge)
    app = FastAPI()
    store = Store(tmp_path/'f.db')
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))
    with TestClient(app) as client:
        response = client.post('/wechat-account-lookup', json={'query': PROFILE.heading})
        assert response.status_code == 422
        detail = response.json()['detail']
        assert detail['code'] == 'VERIFICATION_REQUIRED' and detail['verification_url'] == SEED
        assert not store.lookup_receipt('a', SEED, PROFILE.identifier)


@pytest.mark.parametrize('challenge', [False, True])
def test_recurring_check_uses_live_operator_link_and_preserves_index(tmp_path, monkeypatch, challenge):
    now = START
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setattr(directory, 'directory_link', lambda _: SEED if now == START else NEW)
    index = AsyncMock(return_value=ws.WeChatResults(items=[]))
    index.return_value._matched_history = True
    monkeypatch.setattr(follow_runner, '_search_unlisted_original', index)

    def read(url, **kwargs):
        if url == SEED:
            return article()
        assert url == NEW
        if challenge:
            raise WebError('VERIFICATION_REQUIRED')
        return article('102', START+20)

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    app = FastAPI()
    store = Store(tmp_path/'f.db')
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))

    def tick():
        assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False, wechat_only=True,
                                     clock=lambda: now, owner_active=lambda owner: owner == 'a')
        return store.list('a')[0]

    with TestClient(app) as client:
        match, = client.post('/wechat-account-lookup', json={'query': PROFILE.heading}).raise_for_status().json()
        client.post('/wechat-article-follows', json=dict(
            url=match['url'], expected_publisher_id=PROFILE.identifier, enable_on_create=True,
            recurring_on_create=True)).raise_for_status()
        assert not client.get('/wechat-inbox').json()
        now += 60
        state = tick()
        index.assert_not_awaited()
        if challenge:
            assert state['error'] == 'VERIFICATION_REQUIRED'
            assert state['verification']['url'] == NEW and not client.get('/wechat-inbox').json()
            return
        assert not state['error']
        event, = client.get('/wechat-inbox').json()
        assert event['url'] == NEW and event['label'] == PROFILE.name
        now = state['due']
        assert not tick()['error']
        index.assert_awaited_once()
        assert client.get('/wechat-inbox').json() == [event]
        assert not store.list('other')


@pytest.mark.parametrize('failure,known,continues', [
    ('MODEL_NOT_CONFIGURED', True, True),
    ('MODEL_NOT_CONFIGURED', False, False),
    ('UPSTREAM_RATE_LIMITED', True, False),
    ('MODEL_QUOTA_OR_AUTH', True, False),
    ('VERIFICATION_REQUIRED', True, False),
])
def test_recurring_verified_history_keeps_directory_alive_without_index(
        tmp_path, monkeypatch, failure, known, continues):
    now = START
    current = SEED
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setattr(directory, 'directory_link', lambda _: current)
    monkeypatch.setattr(ws.wechat, 'read_article',
                        lambda url, **kwargs: article() if url == SEED else article('102', START+200))
    index = AsyncMock(side_effect=WebError(failure))
    monkeypatch.setattr(follow_runner, '_search_unlisted_original', index)
    store = Store(tmp_path/'f.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'a'))

    def tick():
        assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False, wechat_only=True,
                                     clock=lambda: now, owner_active=lambda owner: owner == 'a')
        return store.list('a')[0]

    with TestClient(app) as client:
        match, = client.post('/wechat-account-lookup', json={'query': PROFILE.heading}).raise_for_status().json()
        client.post('/wechat-article-follows', json=dict(
            url=match['url'], expected_publisher_id=PROFILE.identifier, enable_on_create=True,
            recurring_on_create=True)).raise_for_status()
        now += 60
        if not known:
            current = None
        state = tick()
        index.assert_awaited_once()
        assert state['error'] == failure
        assert bool(state['enabled']) == continues and bool(state['due']) == continues
        assert not client.get('/wechat-inbox').json()
        if continues:
            now, current = state['due'], NEW
            state = tick()
            assert not state['error']
            event, = client.get('/wechat-inbox').json()
            assert event['url'] == NEW
            now = state['due']
            assert tick()['enabled']
            assert client.get('/wechat-inbox').json() == [event]
            assert not store.list('other')
