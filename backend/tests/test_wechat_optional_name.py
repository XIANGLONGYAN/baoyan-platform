"""Optional publisher-name routing under an unavailable primary index; no real credentials or network."""
import json

import pytest

from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError
from test_wechat_school_lookup import BASE, SITE, NAME, source, lookup


def page(name=NAME, suffix='one'):
    return dict(url=SITE + suffix, publisher_name=name, body_selector='p', public_only=True)


@pytest.fixture
def reviewed(source, monkeypatch):
    client, state, store = source
    state.config = {'sample001': [page()], 'other0001': [page('另一学院', 'two')]}
    state.failure = 'MODEL_NOT_CONFIGURED'
    state.pages[SITE + 'one'] = [(NAME, '101')]
    state.publishers = {'101': (NAME, 'sample001')}

    def configure():
        monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps(state.config))

    def unavailable():
        raise WebError(state.failure)

    configure()
    monkeypatch.setattr(ws.NativeSettings, 'from_env', unavailable)
    return client, state, store, configure


@pytest.mark.parametrize('error', ['MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE', 'WEB_UNAVAILABLE'])
def test_exact_named_reviewed_page_always_rereads_and_is_owner_scoped(reviewed, error):
    client, state, store, _ = reviewed
    state.failure = error
    for slug in ('101', '102'):
        state.pages[SITE + 'one'] = [(NAME, slug)]
        state.publishers[slug] = (NAME, 'sample001')
        result = lookup(client)
        assert result.status_code == 200
        match, = result.json()
        assert match['label'] == NAME and match['publisher_id'] == 'sample001'
        assert match['url'] == BASE + slug and match['discovery_url'] == SITE + 'one'
        assert match['official_evidence_url'] is None and not store.list('alice')
    assert state.visits == [SITE+'one', SITE+'one'] and state.originals == [BASE+'101', BASE+'102']
    state.blocked = {match['url']}
    payload = dict(url=match['url'], expected_publisher_id=match['publisher_id'], recurring_on_create=True)
    state.owner = 'bob'
    assert client.post('/wechat-article-follows', json=payload).status_code == 422
    assert not store.list('bob')
    state.owner = 'alice'
    assert client.post('/wechat-article-follows', json=payload).status_code == 200
    row, = store.list('alice')
    assert row['recurring_enabled'] and not row['public_column_only']
    with store.database() as db:
        assert not db.execute('SELECT 1 FROM wechat_inbox').fetchone()


@pytest.mark.parametrize('problem', ['duplicate', 'changed', 'different_biz', 'no_biz', 'missing_date', 'cross_host'])
def test_ambiguous_or_unproven_identity_cannot_issue_receipt(reviewed, problem, monkeypatch):
    client, state, store, configure = reviewed
    if problem == 'duplicate':
        state.config['sample002'] = [page(suffix='two')]
        configure()
    elif problem == 'cross_host':
        monkeypatch.setattr(ws, 'download', lambda *a, **kw: ('https://other.example.edu.cn/', 'text/html',
                                                             f'<p><a href="{BASE}101">原文</a></p>'))
    elif problem == 'missing_date':
        state.stamp = 0
    else:
        state.publishers['101'] = {'changed': ('其他账号', 'sample001'), 'different_biz': (NAME, 'sample002'),
                                   'no_biz': (NAME, '')}[problem]
    assert lookup(client).status_code in (422, 503)
    if problem == 'duplicate':
        assert not state.visits
    assert not store.lookup_receipt('alice', BASE+'101', 'sample001')
    assert not store.lookup_receipt('alice', BASE+'101', 'sample002')
    assert not store.list('alice')


@pytest.mark.parametrize('query,mode', [(NAME[:-1], 'account'), (NAME, 'article')])
def test_no_fuzzy_or_article_title_routing(reviewed, query, mode):
    client, state, _, _ = reviewed
    response = client.post('/wechat-account-lookup', json=dict(query=query, mode=mode))
    assert response.status_code == 503 and response.json()['detail']['code'] == state.failure
    assert not state.visits and not state.originals


@pytest.mark.parametrize('full', [True,False])
def test_challenge_never_auto_binds_an_unknown_short_link(reviewed, full, monkeypatch):
    client, state, store, _ = reviewed
    url = BASE[:-1]+'?__biz=sample001&mid=101&idx=1' if full else BASE+'101'
    state.blocked.add(url)
    monkeypatch.setattr(ws, 'download', lambda url_, *a, **kw: (url_, 'text/html', f'<p><a href="{url}">原文</a></p>'))
    response = lookup(client)
    assert response.status_code == 422
    detail = response.json()['detail']
    assert detail['code'] == 'VERIFICATION_REQUIRED'
    assert detail.get('verification_url') == (url if full else None)
    assert not store.lookup_receipt('alice', url, 'sample001')


@pytest.mark.parametrize('value', ['', ' 摘要', '长'*97, None, 10, '换\n行'])
def test_named_page_requires_valid_explicit_name(reviewed, value):
    _, state, _, configure = reviewed
    state.config['sample001'][0]['publisher_name'] = value
    configure()
    with pytest.raises(WebError):
        ws.publisher_public_pages()


@pytest.mark.parametrize('code', ['MODEL_QUOTA_OR_AUTH', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED', 'VERIFICATION_REQUIRED'])
def test_no_routing_when_login_or_verification_is_required(reviewed, code):
    client, state, store, _ = reviewed
    state.failure = code
    result = lookup(client)
    assert result.status_code in (422, 503) and result.json()['detail']['code'] == code
    assert not state.visits and not state.originals and not store.list('alice')


def test_revoked_configuration_during_read_cannot_create_a_receipt(reviewed, monkeypatch):
    client, state, store, configure = reviewed
    read = ws.wechat.download

    def revoked(*args, **kwargs):
        doc = read(*args, **kwargs)
        state.config.pop('sample001')
        configure()
        return doc

    monkeypatch.setattr(ws.wechat, 'download', revoked)
    assert lookup(client).status_code == 422
    assert not store.lookup_receipt('alice', BASE+'101', 'sample001')


def test_normal_live_search_is_still_first_choice(source, monkeypatch):
    client, state, _ = source
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({'sample001': [page()]}))
    state.publishers['201'] = (NAME, 'sample002')

    async def online(self, path, payload):
        return {'results': [{'url': BASE + '201'}]}

    monkeypatch.setattr(ws.NativeWeb, 'post', online)
    selected, = lookup(client).json()
    assert selected['url'] == BASE + '201' and selected['publisher_id'] == 'sample002'
    assert not state.visits and state.originals == [BASE + '201']
