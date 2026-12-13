"""Exercise first scheduled collection from an actual lookup receipt, offline."""
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('case', [
    'only_seed', 'unlisted', 'selected', 'reviewed', 'public_only', 'campus_reference',
    'other_publisher', 'opaque_first', 'same_publisher_challenge', 'other_on_resume',
])
def test_first_check_after_real_router_receipt(tmp_path, monkeypatch, case):
    start = 1_800_000_000
    now = start
    publisher = 'fixture01'
    name = '保研人'
    seed = 'https://mp.weixin.qq.com/s/seed'
    repeated = seed + '?scene=1'
    new = 'https://mp.weixin.qq.com/s?__biz=fixture01&mid=102&idx=1'
    challenge = 'https://mp.weixin.qq.com/s/news'
    if case == 'other_publisher':
        challenge += '?__biz=fixture02'
    if case == 'same_publisher_challenge':
        challenge += '?__biz=fixture01'
    reviewed = case in ('reviewed', 'public_only', 'only_seed')
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', json.dumps([publisher] if case == 'selected' else []))
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {publisher: ['test']} if reviewed else {})
    monkeypatch.setattr(follow_runner, 'reviewed_public_column', lambda pages: reviewed)
    monkeypatch.setattr(follow_runner, 'public_source_article_links', lambda pages, *, skip_keys=(): {repeated: None} if case == 'only_seed' else {repeated: None, new: None})
    pending = case in ('opaque_first', 'same_publisher_challenge', 'other_on_resume')
    calls = []
    answered = False

    async def index(_self, query):
        if now == start:
            rows = [seed]
        elif case == 'campus_reference':
            rows = []
        elif pending or case == 'other_publisher':
            rows = [challenge, new]
        else:
            rows = [repeated, new]
        return [dict(title='文章', url=url) for url in rows]

    async def refs(_query):
        assert case == 'campus_reference'
        return {repeated: None, new: None}

    def read(url, **kwargs):
        calls.append(url)
        if url == repeated or (url == challenge and not answered):
            raise WebError('VERIFICATION_REQUIRED')
        biz = 'fixture02' if case == 'other_on_resume' and url == challenge else publisher
        mid = {seed:'101', new:'102', challenge:'103'}[url]
        return dict(title='合成推文', text='正文', publisher=name, publisher_id=biz, publisher_alias='',
                    article_key=(biz, mid, '1'), published_at=start - 60 if url == seed else start + 20)

    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(follow_runner, 'university_article_links', refs)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    monkeypatch.setattr(follow_api, 'read_article', lambda *a, **kw: pytest.fail('receipt lost'))
    store = Store(tmp_path / 'test.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    match, = client.post('/wechat-account-lookup', json={'query': name}).json()
    assert match['publisher_id'] == publisher and store.lookup_receipt('alice', seed, publisher)
    assert store.lookup_receipt('bob', seed, publisher) is None
    response = client.post('/wechat-article-follows', json=dict(
        url=seed, expected_publisher_id=publisher, enable_on_create=True, recurring_on_create=True))
    assert response.status_code == 200 and calls == [seed]
    identifier = response.json()['id']
    if case in ('public_only', 'only_seed'):
        with store.database() as db:
            db.execute("UPDATE follows SET criteria=json_set(criteria,'$.public_column_only',json('true')) WHERE id=?",
                       (identifier,))
    now += 60

    def tick():
        assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False,
                                     owner_active=lambda user: user == 'alice', clock=lambda: now, wechat_only=True)
        assert not store.list('bob')
        return store.list('alice')[0]

    def delivered():
        return {item['url'] for item in client.get('/wechat-inbox').json()}

    view = tick()
    assert repeated not in calls and calls.count(seed) == 1
    if not pending:
        assert not view['verification'] and not view['error']
        if case == 'only_seed':
            assert calls == [seed] and not delivered()
            with store.database() as db:
                assert db.execute('SELECT 1 FROM wechat_delivery_cursors WHERE follow_id=?', (identifier,)).fetchone()
            return
        assert calls == [seed, new] and delivered() == {new}
        return
    assert view['error'] == 'VERIFICATION_REQUIRED'
    assert view['verification']['url'] == challenge
    if case == 'same_publisher_challenge':
        # Both have the same publisher hint. Preserve index order and wait for verification.
        assert calls == [seed, challenge] and not delivered()
    else:
        # A known publisher URL is checked first. An opaque one can still need verification.
        assert calls == [seed, new, challenge] and delivered() == {new}
    answered = True
    assert store.resume_verification('alice', identifier, view['verification']['token']) == 'ok'
    tick()
    assert delivered() == ({new} if case == 'other_on_resume' else {new, challenge})
    assert calls.count(new) == 1 and calls.count(challenge) == 2
