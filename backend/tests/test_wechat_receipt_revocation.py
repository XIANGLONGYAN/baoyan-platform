"""A revoked or superseded publisher receipt is not authority for a later follow."""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError

SEED = 'https://mp.weixin.qq.com/s/synthetic'
OTHER = 'https://mp.weixin.qq.com/s/second'
OWNER = 'fixture01'
NEXT = 'fixture02'


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    state = dict(user='alice', publisher=OWNER, alias='school01', title='同名公众号', reads=0)
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: pytest.fail('no keyword search'))

    def read(url, **kwargs):
        state['reads'] += 1
        if state.get('refused'):
            raise WebError('VERIFICATION_REQUIRED')
        publisher = state['publisher']
        return dict(url=url, publisher=state['title'], publisher_id=publisher, publisher_alias=state['alias'],
                    article_key=(publisher, '88' if url.startswith(SEED) else '89', '1'),
                    title='合成推文', text='合成正文')

    monkeypatch.setattr(ws.wechat, 'read_article', read)
    monkeypatch.setattr(follow_api, 'read_article', read)
    store = Store(tmp_path / 'test.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: state['user']))
    with TestClient(app) as client:
        yield store, client, state


def lookup(client, url=SEED):
    match, = client.post('/wechat-account-lookup', json={'query': url}).json()
    return match


def follow(client, match):
    return client.post('/wechat-article-follows', json=dict(url=match['url'],
                       expected_publisher_id=match['publisher_id'], enable_on_create=True, recurring_on_create=True))


@pytest.mark.parametrize('url,alias', [(SEED, 'school02'), (SEED + '?scene=12', 'school02'),
                                       (OTHER, 'school01')])
def test_new_binding_cannot_replay_old_identity(accounts, url, alias):
    store, client, state = accounts
    state['user'] = 'bob'
    lookup(client)
    state['user'] = 'alice'
    old = lookup(client)
    state.update(publisher=NEXT, alias=alias)
    current = lookup(client, url)
    assert follow(client, old).status_code == 422
    assert not store.list('alice')
    assert not store.lookup_receipt('alice', SEED, OWNER)
    assert store.lookup_receipt('bob', SEED, OWNER)
    assert follow(client, current).status_code == 200
    assert store.list('alice')[0]['target'] == 'biz:' + NEXT


@pytest.mark.parametrize('alias', ['school01', 'tju_yz'])
def test_removal_rechecks_article_instead_of_reusing_old_receipt(accounts, alias):
    store, client, state = accounts
    state['alias'] = alias
    state['user'] = 'bob'
    lookup(client)
    state['user'] = 'alice'
    old = lookup(client)
    identifier = follow(client, old).json()['id']
    assert state['reads'] == 2
    state['user'] = 'bob'
    assert client.delete('/follows/' + identifier).status_code == 404
    assert store.lookup_receipt('alice', SEED, OWNER)
    state['user'] = 'alice'
    assert client.delete('/follows/' + identifier).status_code == 204
    state['refused'] = True
    assert follow(client, old).status_code == 422
    assert not store.lookup_receipt('alice', SEED, OWNER)
    assert not store.list('alice') and store.lookup_receipt('bob', SEED, OWNER)


def test_same_name_is_not_an_identity_and_expiry_is_enforced(accounts, monkeypatch):
    store, client, state = accounts
    old = lookup(client)
    state.update(publisher=NEXT, alias='school02')
    current = lookup(client, OTHER)
    assert old['label'] == current['label'] and old['publisher_id'] != current['publisher_id']
    assert store.lookup_receipt('alice', SEED, OWNER) and store.lookup_receipt('alice', OTHER, NEXT)
    expired = time.time() + 601
    monkeypatch.setattr(time, 'time', lambda: expired)
    state.update(refused=True)
    assert not store.lookup_receipt('alice', SEED, OWNER)
    assert follow(client, current).status_code == 422
    assert not store.list('alice')


@pytest.mark.parametrize('race', ['expired', 'revoked', 'reassigned'])
def test_receipt_must_still_be_valid_when_the_follow_is_written(accounts, monkeypatch, race):
    store, client, state = accounts
    old = lookup(client)
    if race == 'revoked':
        identifier = follow(client, old).json()['id']
    original = store.add

    def delayed(*args, **kwargs):
        if race == 'expired':
            future = time.time() + 601
            monkeypatch.setattr(time, 'time', lambda: future)
        elif race == 'revoked':
            assert store.remove('alice', identifier)
        else:
            state.update(publisher=NEXT)
            lookup(client, SEED + '?scene=72')
        return original(*args, **kwargs)

    monkeypatch.setattr(store, 'add', delayed)
    assert follow(client, old).status_code == 422
    assert not store.list('alice')
