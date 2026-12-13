"""Fresh public-school references feed the ordinary personal publisher lookup."""
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api, follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


NAME = '样例大学材料学院'
BASE = 'https://mp.weixin.qq.com/s/'
SITE = 'https://dept.example.edu.cn/'


@pytest.fixture
def source(tmp_path, monkeypatch):
    for option, value in [('SELECTED_IDS', '[]'), ('UNIVERSITY_ACCOUNTS', '{}'), ('PUBLIC_SOURCE_PAGES', '{}')]:
        monkeypatch.setenv('BAOYAN_WECHAT_' + option, value)
    store = Store(tmp_path / 'isolated.db')
    state = SimpleNamespace(owner='alice', pages={}, publishers={}, visits=[], originals=[], blocked=set(), searches=[], stamp=1778900000)
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: state.owner))

    async def index(self, path, payload):
        assert path == 'search'
        state.searches.append(self.domains)
        if self.domains == (ws.WECHAT_DOMAIN,):
            return {'results': []}
        assert self.domains == ws.DEFAULT_DOMAINS
        return {'results': [{'url': 'https://untrusted.invalid/'}, *({'url': url} for url in state.pages)]}

    def school(url, domains, **opts):
        assert domains == ws.DEFAULT_DOMAINS and url in state.pages
        state.visits.append(url)
        html = ''.join(f'<p>{label}<a href="{BASE}{slug}">推文</a></p>' for label, slug in state.pages[url])
        return url, 'text/html', html

    def article(url, domains, **opts):
        assert domains == ('mp.weixin.qq.com',)
        state.originals.append(url)
        if url in state.blocked:
            raise WebError('VERIFICATION_REQUIRED')
        slug = url.removeprefix(BASE)
        label, publisher = state.publishers.get(slug, ('校园体育', 'another01'))
        html = (f'<html><head><script>var biz = "{publisher}";\nvar mid = "{slug}";\nvar idx = "1";\n'
                f'var ct = "{state.stamp}";</script></head><body><h1 id="activity-name">公开推文 {slug}</h1>'
                f'<div id="js_name">{label}</div><div id="js_content">学校公开原文</div></body></html>')
        return url, 'text/html', html.encode()

    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'post', index)
    monkeypatch.setattr(ws, 'download', school)
    monkeypatch.setattr(ws.wechat, 'download', article)
    with TestClient(app) as client:
        yield client, state, store


def lookup(client):
    return client.post('/wechat-account-lookup', json={'query': NAME})


@pytest.mark.parametrize('location', ['second', 'late'])
def test_live_school_listing_cannot_be_crowded_out(source, location):
    client, state, store = source
    state.pages[SITE + 'general'] = [('体育新闻', str(i)) for i in range(1, 9)]
    page = SITE + ('department' if location == 'second' else 'general')
    for slug in ['101', '102']:
        state.originals.clear()
        if location == 'second':
            state.pages[page] = [('招生通知', slug)]
        else:
            state.pages[page] = state.pages[page][:8] + [(NAME, slug)]
        state.publishers[slug] = (NAME, 'sample001')
        response = lookup(client)
        assert response.status_code == 200
        assert len(state.originals) <= 6
        match, = response.json()
        assert match['label'] == NAME and match['publisher_id'] == 'sample001'
        assert match['url'] == BASE + slug and match['discovery_url'] == page
        assert match['official_evidence_url'] is None
        assert not store.list('alice')
    assert state.visits.count(page) == 2 and len(state.searches) == 4
    payload = {'url': match['url'], 'expected_publisher_id': match['publisher_id'], 'recurring_on_create': True}
    state.blocked.add(match['url'])
    state.owner = 'bob'
    assert client.post('/wechat-article-follows', json=payload).status_code == 422
    assert not store.list('bob')
    state.owner = 'alice'
    assert client.post('/wechat-article-follows', json=payload).status_code == 200
    row, = store.list('alice')
    assert row['label'] == NAME and row['recurring_enabled'] and row['due']
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_inbox').fetchone()

    # No pre-registered publisher, no new user input. The live listing now
    # points to a new original, verified against the same subscription.
    state.pages[page][-1] = (NAME, '103')
    state.publishers['103'] = (NAME, 'sample001')
    state.stamp = int(time.time()) + 60
    now = state.stamp + 60
    for _ in range(2):
        assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)
        now = store.list('alice')[0]['due']
        with store.database() as db:
            row, = db.execute('SELECT owner,url FROM wechat_inbox').fetchall()
            assert tuple(row) == ('alice', BASE + '103')


def test_same_name_publishers_do_not_collapse_across_pages(source):
    client, state, store = source
    state.pages[SITE + 'one'] = [(NAME, '101')] + [('新闻', str(i)) for i in range(1, 7)]
    state.pages[SITE + 'two'] = [(NAME, '102')]
    state.publishers = {'101': (NAME, 'sample001'), '102': (NAME, 'sample002')}
    result = lookup(client)
    assert result.status_code == 200 and len(state.originals) <= 6
    assert {item['publisher_id'] for item in result.json() if item['label'] == NAME} == {'sample001', 'sample002'}
    assert not store.list('alice')


def test_unverified_school_text_does_not_create_an_identity(source):
    client, state, store = source
    state.pages[SITE + 'one'] = [(NAME, '101')]
    state.publishers = {'101': (NAME, '')}
    assert lookup(client).json() == [] and not store.list('alice')
    state.blocked = {BASE + '101'}
    result = lookup(client)
    assert result.status_code == 422 and result.json()['detail']['verification_url'] == BASE + '101'
    assert not store.list('alice')


def test_publisher_only_configuration_cannot_be_used_as_a_name_catalog(source, monkeypatch):
    client, state, store = source
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES',
                       '{"sample001":[{"url":"https://dept.example.edu.cn/one","body_selector":".body","public_only":true}]}')
    state.pages[SITE + 'one'] = [(NAME, '101')]
    state.publishers = {'101': (NAME, 'sample001')}

    def unavailable():
        raise WebError('MODEL_NOT_CONFIGURED')

    monkeypatch.setattr(ws.NativeSettings, 'from_env', unavailable)
    response = lookup(client)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_NOT_CONFIGURED'
    assert not state.visits and not state.originals and not store.list('alice')


def test_target_challenge_precedes_unrelated_challenges(source):
    client, state, store = source
    state.pages[SITE + 'one'] = [('体育新闻', '301')]
    state.pages[SITE + 'two'] = [(NAME, '302')]
    state.blocked = {BASE + '301', BASE + '302'}
    result = lookup(client)
    assert result.status_code == 422 and result.json()['detail']['verification_url'] == BASE + '302'
    assert not store.list('alice')
