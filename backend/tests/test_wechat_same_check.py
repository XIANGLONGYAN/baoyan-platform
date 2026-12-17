"""Same-check deduplication, without serving historical lookup results."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError

BIZ = 'fixture+01'
SEED = 'https://mp.weixin.qq.com/s/seed'
SHORT = SEED + '?scene=12'
LONG = 'https://mp.weixin.qq.com/s?__biz=fixture%2B01&mid=101&idx=1'
NEW = 'https://mp.weixin.qq.com/s/new'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    app = FastAPI()
    store = Store(tmp_path / 'test.sqlite3')
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    return TestClient(app), store


def article(mid, publisher='Information School'):
    return dict(title='示例文章', text='正文', publisher=publisher, publisher_id=BIZ, publisher_alias='',
                article_key=(BIZ, mid, '1'), published_at=90 if mid == '101' else 110)


@pytest.mark.parametrize('reference', [SHORT, LONG, SEED + '?__biz=fixture%2B01&mid=101&idx=1'])
def test_school_reference_reuses_only_the_current_verified_original(setup, monkeypatch, reference):
    client, store = setup
    query = '样例大学信息学院'
    calls = []

    async def index(_self, term):
        return [dict(url=SEED, title='示例文章')]

    async def refs(name, *, publisher_lookup):
        assert publisher_lookup
        return {reference: ('https://school.example.edu.cn/', '样例大学', '信息学院')}

    def read(url, **kwargs):
        calls.append(url)
        if len(calls) > 1:
            raise WebError('VERIFICATION_REQUIRED')
        return article('101')

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(follow_api, 'university_article_links', refs)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    response = client.post('/wechat-account-lookup', json={'query': query})
    assert response.status_code == 200 and calls == [SEED]
    match, = response.json()
    assert match['url'] == SEED and match['publisher_id'] == BIZ
    assert match['discovery_url'] == 'https://school.example.edu.cn/'
    assert not match['official_evidence_url'] and not store.list('alice')
    assert store.lookup_receipt('alice', SEED, BIZ) and not store.lookup_receipt('alice', reference, BIZ)
    assert not store.lookup_receipt('bob', SEED, BIZ)
    # A fresh request still performs an independent check and can require verification.
    response = client.post('/wechat-account-lookup', json={'query': query})
    assert response.status_code == 422 and calls == [SEED, SEED]


@pytest.mark.parametrize('reference', [SEED + '?__biz=fixture02', SEED + '?mid=999',
                                       SEED + '?idx=2', LONG.replace('101', '102'), NEW])
def test_different_article_must_not_borrow_the_first_identity(setup, monkeypatch, reference):
    client, store = setup

    async def index(_self, term):
        return [dict(url=SEED, title='示例文章')]

    async def refs(name, *, publisher_lookup):
        assert publisher_lookup
        return {reference: ('https://school.example.edu.cn/', '样例大学', '信息学院')}

    def read(url, **kwargs):
        if url != SEED:
            raise WebError('VERIFICATION_REQUIRED')
        return article('101')

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(follow_api, 'university_article_links', refs)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    response = client.post('/wechat-account-lookup', json={'query': '样例大学信息学院'})
    if reference.startswith(SEED + '?'):
        assert response.status_code == 200 and not response.json()
    else:
        assert response.status_code == 422 and response.json()['detail']['verification_url'] == reference
    assert not store.lookup_receipt('alice', SEED, BIZ)


@pytest.mark.parametrize('alias', [SEED, SHORT, LONG])
def test_column_and_index_respect_verified_same_article(setup, monkeypatch, alias):
    calls = []
    queries = []

    async def index(_self, term):
        queries.append(term)
        return [dict(url=url, title='示例') for url in [alias, NEW]]

    def read(url, **kwargs):
        calls.append(url)
        if url != NEW and len(calls) > 1:
            raise WebError('VERIFICATION_REQUIRED')
        return article('102' if url == NEW else '101')

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {BIZ: [{}]})
    monkeypatch.setattr(follow_runner, 'public_source_article_links', lambda pages, *, skip_keys=(): {SEED: None})
    options = {'publisher_id': BIZ, 'short_links': {}}
    result = asyncio.run(follow_runner.search_unlisted_publisher(
        {'publisher_id': BIZ, 'name': '保研人', 'follow_started_at': 100}, options, checked_at=120))
    assert len(queries) == 1 and calls == [SEED, NEW]
    assert {hit.url for hit in result.items if ws.verified_identity(hit)} == {SEED, NEW}
    assert not follow_runner.wechat_check_error(result.items) and not options['short_links']


@pytest.mark.parametrize('query, expected, phrase', [
    ('保研人微信公众号', '保研人', '"保研人" 公众号'), ('保研人 公众号', '保研人', '"保研人" 公众号'),
    ('第六个公众号', '第六个公众号', '第六个公众号'), ('西安交大公众号', '西安交通大学', '西安交通大学'),
])
def test_exact_name_does_not_double_append_platform(setup, monkeypatch, query, expected, phrase):
    client, _ = setup
    queries = []

    async def index(_self, term):
        queries.append(term)
        return [dict(url=SEED, title='示例文章')]

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    async def empty_refs(*args, **kwargs):
        return {}

    monkeypatch.setattr(follow_api, 'university_article_links', empty_refs)
    monkeypatch.setattr(ws.wechat, 'read_article', lambda *a, **kw: article('101', expected))
    result = client.post('/wechat-account-lookup', json={'query': query})
    assert queries == [phrase + ' site:mp.weixin.qq.com']
    assert result.status_code == 200
    if expected.endswith('大学'):
        assert result.json() == []  # No evidence that this is the school's official account.
    else:
        assert result.json()[0]['publisher_id'] == BIZ and result.json()[0]['label'] == expected


def test_school_citations_require_current_identity_and_unambiguous_context():
    hit = ws.WeChatHit(title='示例', url=SEED, publisher='Information School', read_status='readable')
    references = {SHORT: ('https://school.example.edu.cn/', '样例大学', '信息学院'),
                  LONG: ('https://other.example.edu.cn/', '另一大学', '信息学院')}
    assert follow_api._school_references([hit], references) == ({}, references)
    hit._publisher_id = BIZ
    hit._article_key = ('other001', '101', '1')
    assert follow_api._school_references([hit], references) == ({}, references)
    hit._article_key = (BIZ, '101', '1')
    for refs in [references, dict(reversed(list(references.items())))]:
        known, pending = follow_api._school_references([hit], refs)
        assert not pending and not known.get(SEED)
