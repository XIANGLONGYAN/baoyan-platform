"""Temporary failures while verifying a publisher must not look like a name mismatch."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('failure', [
    'OFFICIAL_DNS_FAILED', 'OFFICIAL_CONNECTION_FAILED', 'WEB_UNAVAILABLE',
    'WEB_PAGE_UNAVAILABLE', 'invalid', 'verification',
])
def test_name_verification_return_handles_interrupted_read(tmp_path, monkeypatch, failure):
    name = '化工青年集结地'
    url = 'https://mp.weixin.qq.com/s/fixture'
    publisher = 'fixture01'
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    queries = []
    reads = []

    async def index(_self, query):
        queries.append(query)
        return [dict(title='候选', url=url)]

    def read(target, **options):
        reads.append(target)
        if len(reads) == 1 or failure == 'verification':
            raise WebError('VERIFICATION_REQUIRED')
        if failure == 'invalid':
            raise ValueError('not an article')
        if len(reads) == 2:
            raise WebError(failure)
        return dict(publisher=name, publisher_id=publisher, publisher_alias='', article_key=(publisher, '1', '1'),
                    title='测试原文', text='合成正文')

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    monkeypatch.setattr(follow_api, 'read_article', lambda *a, **kw: pytest.fail('verified receipt lost'))
    store = Store(tmp_path / 'test.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    with TestClient(app) as client:
        challenge = client.post('/wechat-account-lookup', json={'query': name})
        assert challenge.status_code == 422 and challenge.json()['detail']['verification_url'] == url
        back = client.post('/wechat-account-lookup', json={'query': url})
        assert reads == [url, url] and len(queries) == 1
        assert not store.list('alice') and store.lookup_receipt('alice', url, publisher) is None
        if failure == 'verification':
            assert back.status_code == 422 and back.json() == challenge.json()
            return
        if failure == 'invalid':
            assert back.status_code == 200 and back.json() == []
            return
        assert back.status_code == 503 and back.json()['detail']['code'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
        match, = client.post('/wechat-account-lookup', json={'query': url}).json()
        assert (match['label'], match['publisher_id'], match['url']) == (name, publisher, url)
        assert store.lookup_receipt('bob', url, publisher) is None
        payload = dict(url=url, expected_publisher_id=publisher, enable_on_create=True, recurring_on_create=True)
        first = client.post('/wechat-article-follows', json=payload)
        again = client.post('/wechat-article-follows', json=payload)
        assert first.status_code == again.status_code == 200 and first.json() == again.json()
        follow, = store.list('alice')
        assert follow['recurring_enabled'] and not store.list('bob')
        assert reads == [url] * 3 and len(queries) == 1
