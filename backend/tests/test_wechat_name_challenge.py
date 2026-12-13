"""A refused article must not mask a different article's genuine verification."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('case', ['refused', 'both', 'blocked', 'interrupted', 'ambiguous', 'ambiguous_first'])
def test_lookup_presents_only_a_real_article_challenge(tmp_path, monkeypatch, case):
    name = '化工青年集结地'
    publisher = 'fixture+01'
    refused = 'https://mp.weixin.qq.com/s/rejected'
    canonical = 'https://mp.weixin.qq.com/s?__biz=fixture%2B01&mid=42&idx=1&sn=foo&chksm=bar'
    target = canonical + '&pass_ticket=private&from=share#fragment'
    if case == 'ambiguous':
        target = canonical + '&mid=56'
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('fixture', 'fixture'))
    calls = []
    returned = False

    async def index(_self, term):
        calls.append(term)
        rows = [] if case == 'blocked' else [dict(title='拒绝访问', url=refused)]
        if case == 'ambiguous_first':
            rows = [dict(title='不明确的链接', url=canonical.replace('mid=42', 'mid=73') + '&sn=conflict')]
        return rows if case == 'refused' else rows + [dict(title='需验证', url=target)]

    def read(url, **kwargs):
        if url == refused or (returned and case == 'interrupted'):
            raise WebError('OFFICIAL_ACCESS_RESTRICTED')
        if not returned:
            raise WebError('VERIFICATION_REQUIRED')
        assert url == canonical
        return dict(title='公开文章', text='已确认的正文。', publisher=name, publisher_id=publisher,
                    publisher_alias='', article_key=(publisher, '42', '1'))

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    store = Store(tmp_path / 'accounts.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    with TestClient(app) as client:
        result = client.post('/wechat-account-lookup', json={'query': name})
        assert len(calls) == 1 and not store.list('alice')
        if case == 'refused':
            assert result.status_code == 503
            assert result.json()['detail'] == {'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'}
            return
        assert result.status_code == 422 and result.json()['detail']['code'] == 'VERIFICATION_REQUIRED'
        if case == 'ambiguous':
            assert 'verification_url' not in result.json()['detail']
            return
        assert result.json()['detail']['verification_url'] == canonical
        returned = True
        result = client.post('/wechat-account-lookup', json={'query': canonical})
        assert len(calls) == 1 and not store.list('alice')
        if case == 'interrupted':
            assert result.status_code == 503
            assert result.json()['detail'] == {'code': 'FOLLOW_TEMPORARILY_UNAVAILABLE'}
            return
        match, = result.json()
        assert (match['publisher_id'], match['label'], match['url']) == (publisher, name, canonical)
        assert not store.lookup_receipt('bob', canonical, publisher)
        payload = dict(url=canonical, expected_publisher_id=publisher, enable_on_create=True, recurring_on_create=True)
        saved = client.post('/wechat-article-follows', json=payload)
        assert saved.status_code == 200 and len(store.list('alice')) == 1 and not store.list('bob')
