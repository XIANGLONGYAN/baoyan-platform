"""Do not reopen verified pre-subscription originals from the same account lookup."""
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('case', ('same', 'expired', 'undated', 'future', 'changed_publisher', 'second_lookup'))
def test_first_check_companion_receipt(tmp_path, monkeypatch, case):
    start = 1_800_000_000
    now = start
    publisher = 'fixture01'
    name = '保研人'
    seed = 'https://mp.weixin.qq.com/s/seed'
    old = 'https://mp.weixin.qq.com/s/companion'
    new = 'https://mp.weixin.qq.com/s/today'
    calls = []
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))

    async def index(_self, query):
        # Lookup uses the exact account name. Recurring discovery separately
        # asks for recent articles, even when it runs in the same minute.
        lookup = query == f'"{name}" 公众号 site:mp.weixin.qq.com'
        if lookup and case == 'second_lookup' and now == start:
            rows = [seed]
        else:
            rows = [seed, old] if lookup else [old, new]
        return [dict(title='文章', url=url) for url in rows]

    def read(url, **kwargs):
        calls.append(url)
        biz = publisher
        stamp = start - 60 if url != new else start + 20
        if url == old:
            if case == 'same' and now > start:
                raise WebError('VERIFICATION_REQUIRED')
            if case == 'changed_publisher':
                biz = 'fixture02'
            if case in ('second_lookup', 'future'):
                stamp = start + 20
            if case == 'undated' and now == start:
                stamp = None
        return dict(title='合成推文', text='正文', publisher=name if biz == publisher else '不同账号',
                    publisher_id=biz, publisher_alias='', article_key=(biz, {seed: '101', old: '102', new: '103'}[url], '1'),
                    published_at=stamp)

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    store = Store(tmp_path / 'test.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    query = {'query': name}
    assert client.post('/wechat-account-lookup', json=query).json()[0]['url'] == seed
    response = client.post('/wechat-article-follows', json=dict(
        url=seed, expected_publisher_id=publisher, enable_on_create=True, recurring_on_create=True))
    assert response.status_code == 200 and calls.count(seed) == 1
    identifier = response.json()['id']
    now += 600 if case == 'expired' else 60
    if case == 'second_lookup':
        assert client.post('/wechat-account-lookup', json=query).json()[0]['url'] == seed
    assert not store.publisher_recent_links('bob', identifier)
    assert not store.lookup_receipt('alice', old, publisher)
    assert [item['url'] for item in client.get('/wechat-articles').json()] == [seed]
    calls.clear()
    assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False,
                                 owner_active=lambda user: user == 'alice', clock=lambda: now, wechat_only=True)
    assert not store.list('alice')[0]['verification']
    assert calls == ([new] if case == 'same' else [old, new])
    inbox = client.get('/wechat-inbox').json()
    assert {item['url'] for item in inbox} == ({old, new} if case in ('future', 'second_lookup') else {new})
    if case == 'same':
        assert json.dumps([publisher, '102', '1']) not in store.publisher_recent_links('alice', identifier)
