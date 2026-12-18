"""Fresh public-school references feed the ordinary personal publisher lookup."""
import json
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
    state = SimpleNamespace(owner='alice', pages={}, publishers={}, visits=[], originals=[], blocked=set(),
                            searches=[], stamp=1778900000, published={})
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
                f'var ct = "{state.published.get(slug, state.stamp)}";</script></head><body><h1 id="activity-name">公开推文 {slug}</h1>'
                f'<div id="js_name">{label}</div><div id="js_content">学校公开原文</div></body></html>')
        return url, 'text/html', html.encode()

    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'post', index)
    monkeypatch.setattr(ws, 'download', school)
    monkeypatch.setattr(ws.wechat, 'download', article)
    with TestClient(app) as client:
        yield client, state, store


@pytest.mark.parametrize('query, expected', [
    ('保研人', '"保研人" 公众号'),
    ('微信公众号：保研人', '"保研人" 公众号'),
    ('保研圈', '"保研圈" 公众号'),
    ('保研喵Pro', '"保研喵Pro" 公众号'),
    ('保研', '保研'),
    ('高校 保研', '高校 保研'),
    ('北航', '北京航空航天大学'),
    ('天大', '天津大学'),
    ('上理工公众号', '上海理工大学'),
    ('上海理工', '上海理工大学'),
    ('天大研究生会', '天大研究生会'),
    ('浙江大学化学系', '浙江大学化学系'),
    ('样例大学教育学部', '样例大学教育学部'),
    ('青大', '青大'),
    ('广大', '广大'),
    ('北京大学计算机学院公众号', '北京大学计算机学院'),
])
def test_account_lookup_uses_short_name_with_wechat_domain(source, monkeypatch, query, expected):
    client, state, store = source
    queries = []

    async def search(self, term):
        if self.domains == (ws.WECHAT_DOMAIN,):
            queries.append(term)
        return []

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    response = client.post('/wechat-account-lookup', json={'query': query})
    assert response.status_code == 200
    assert queries == [expected + ' site:' + ws.WECHAT_DOMAIN]
    assert not store.list(state.owner)


def lookup(client):
    return client.post('/wechat-account-lookup', json={'query': NAME})


@pytest.mark.parametrize('short, full', [
    ('厦大化学化工学院', '厦门大学化学化工学院'),
    ('西安交大电气工程学院', '西安交通大学电气工程学院'),
    ('浙大计算机科学与技术学院', '浙江大学计算机科学与技术学院'),
    ('清华计算机系', '清华大学计算机系'),
    ('上海理工机械工程学院', '上海理工大学机械工程学院'),
])
def test_unit_name_suggests_an_exact_verified_label_in_either_direction(source, monkeypatch, short, full):
    client, state, store = source

    async def search(self, term):
        return [dict(url=BASE + slug, title=full + ' 资讯') for slug in state.publishers]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    for query, other in ((short, full), (full, short)):
        state.publishers = {'101': ('其他大学化学化工学院', 'sample001'),
                            '102': (other + '助手', 'sample002'), '103': (other, 'sample003'),
                            '104': (query, 'sample004'), '105': (other, 'sample005')}
        result = client.post('/wechat-account-lookup', json={'query': query})
        assert result.status_code == 200
        assert [m['label'] for m in result.json()] == [query, other, other]
        assert {m['publisher_id'] for m in result.json()} == {'sample003', 'sample004', 'sample005'}
        assert all(not m['official_evidence_url'] for m in result.json())
        assert not store.list('alice')


@pytest.mark.parametrize('query', ['南大商学院', '青大文学院', '复旦大学', '浙大保研圈', '厦大', '保研人'])
def test_no_alias_expansion_for_ambiguous_school_or_brand(query):
    assert follow_api._unit_names(query) == (query,)


def test_short_unit_query_prioritizes_full_name_for_verification(source, monkeypatch):
    client, state, store = source

    async def search(self, term):
        assert term == '武大新闻与传播学院 site:mp.weixin.qq.com'
        return [dict(url=BASE + '101', title='其他大学新闻与传播学院招生'),
                dict(url=BASE + '102', title='武汉大学新闻与传播学院招生')]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    state.blocked = {BASE + '101', BASE + '102'}
    response = client.post('/wechat-account-lookup', json={'query': '武大新闻与传播学院'})
    assert response.status_code == 422
    assert response.json()['detail']['verification_url'] == BASE + '102'
    assert state.originals == [BASE + '102']
    assert not store.list('alice')


@pytest.mark.parametrize('name', ['保研论坛', '示例大学管理学院', '示例大学'])
@pytest.mark.parametrize('restricted', [False, True])
def test_name_probe_only_opens_one_article_if_challenged(source, monkeypatch, name, restricted):
    client, state, store = source

    async def search(self, term):
        return [
            dict(url=BASE + '101', title=name + '相关机构介绍', snippet='| **' + name + '** |'),
            dict(url=BASE + '102', title='会议', snippet='# ' + name),
            dict(url=BASE + '103', title='招生动态', snippet='# 招生动态\n**' + name + '**\n报名须知'),
            *[dict(url=BASE + str(i), title='近期新闻') for i in range(104, 107)],
        ]

    def article(url, **kwargs):
        state.originals.append(url)
        raise WebError('OFFICIAL_ACCESS_RESTRICTED' if restricted else 'VERIFICATION_REQUIRED')

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', article)
    response = client.post('/wechat-account-lookup', json={'query': name})
    assert state.originals == [BASE + '103']
    if restricted:
        assert response.status_code == 503
        assert 'verification_url' not in response.json()['detail']
    else:
        assert response.status_code == 422
        assert response.json()['detail']['verification_url'] == BASE + '103'
    assert not store.list(state.owner)


def test_school_mention_only_ranks_challenges_after_checking_all_publishers(source, monkeypatch):
    client, state, store = source
    school = '西安交通大学'
    async def search(self, term):
        assert term == school + ' site:mp.weixin.qq.com'
        return [dict(url=BASE + '101', title='各校招生'),
                dict(url=BASE + '102', title=school + '招生安排'),
                dict(url=BASE + '103', title='近期消息')]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{"school001":"https://www.xjtu.edu.cn/"}')
    state.blocked = {BASE + str(i) for i in range(101, 104)}
    response = client.post('/wechat-account-lookup', json={'query': '西安交大'})
    assert response.status_code == 422
    assert response.json()['detail']['verification_url'] == BASE + '102'
    assert set(state.originals) == state.blocked
    state.blocked.remove(BASE + '103')
    state.publishers = {'103': (school, 'school001')}
    response = client.post('/wechat-account-lookup', json={'query': '西安交大'})
    assert response.status_code == 200
    assert [m['url'] for m in response.json()] == [BASE + '103']
    assert not store.list(state.owner)


def test_standalone_school_hint_cannot_certify_a_department_or_unreviewed_namesake(source, monkeypatch):
    client, state, store = source
    async def search(self, term):
        if self.domains != (ws.WECHAT_DOMAIN,):
            return []
        return [dict(url=BASE + '101', title='招生季', snippet='**示例大学**'),
                dict(url=BASE + '102', title='其他通知')]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    state.publishers = {'101': ('示例大学化学学院', 'sample001'), '102': ('示例大学', 'sample002')}
    response = client.post('/wechat-account-lookup', json={'query': '示例大学'})
    assert response.status_code == 200 and response.json() == []
    assert state.originals == [BASE + '101', BASE + '102']
    assert not store.list(state.owner)


@pytest.mark.parametrize('query', ['保研论坛', '青年材料社', '样例大学经济学院'])
def test_account_verification_prioritizes_index_clues_but_never_saves_them(source, monkeypatch, query):
    client, state, store = source

    async def search(self, term):
        return [dict(url=BASE + '101', title='不相关的文章'),
                dict(url=BASE + '102', title='最新通知', snippet=f'来自{query}'),
                dict(url=BASE + '103', title=query + '本周汇总')]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    state.blocked = {BASE + str(n) for n in (101, 102, 103)}
    result = client.post('/wechat-account-lookup', json={'query': query})
    assert result.status_code == 422
    assert result.json()['detail']['verification_url'] == BASE + '103'
    assert not store.list('alice')
    state.blocked.remove(BASE + '103')
    result = client.post('/wechat-account-lookup', json={'query': query})
    assert result.status_code == 422
    assert result.json()['detail']['verification_url'] == BASE + '102'
    assert not store.lookup_receipt('alice', BASE + '103', 'another01')
    state.blocked.clear()
    state.originals.clear()
    state.publishers = {'101': (query + '助手', 'sample001'), '102': (query, 'sample002'),
                        '103': (query, 'sample003')}
    result = client.post('/wechat-account-lookup', json={'query': query})
    assert result.status_code == 200
    assert [m['label'] for m in result.json()] == [query, query, query + '助手']
    assert state.originals[0] == BASE + '103'
    assert sorted(state.originals) == [BASE + '101', BASE + '102', BASE + '103']
    assert {m['publisher_id'] for m in result.json()[:2]} == {'sample002', 'sample003'}
    assert not store.list('alice')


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


@pytest.mark.parametrize('case', ['same_name', 'challenge', 'empty', 'invalid'])
def test_name_label_keeps_identity_and_error_boundaries(source, case):
    client, state, store = source
    query = '公众号：' + NAME if case != 'invalid' else '微信公众号：'
    if case == 'same_name':
        state.pages[SITE+'one'] = [(NAME, '101'), (NAME, '102')]
        state.publishers = {'101': (NAME, 'sample001'), '102': (NAME, 'sample002')}
    if case == 'challenge':
        state.pages[SITE+'one'] = [(NAME, '101')]
        state.blocked = {BASE+'101'}
    response = client.post('/wechat-account-lookup', json={'query': query})
    if case == 'same_name':
        assert response.status_code == 200
        assert {m['publisher_id'] for m in response.json()} == {'sample001', 'sample002'}
    elif case == 'challenge':
        assert response.status_code == 422 and response.json()['detail']['code'] == 'VERIFICATION_REQUIRED'
    elif case == 'empty':
        assert response.status_code == 200 and response.json() == []
    else:
        assert response.status_code == 422 and not state.searches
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


@pytest.mark.parametrize('mapped', [False, True])
@pytest.mark.parametrize('via_challenge', [True, False])
def test_school_name_verification_retry_keeps_school_evidence_requirement(source, monkeypatch, mapped, via_challenge):
    client, state, store = source
    url = BASE + '101'

    async def search(self, term):
        return [dict(url=url, title='招生通知')]

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    if mapped:
        monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', json.dumps({'sample001': SITE + 'main'}))
    state.publishers = {'101': ('示例大学', 'sample001')}
    if via_challenge:
        state.blocked = {url}
        first = client.post('/wechat-account-lookup', json={'query': '示例大学'})
        assert first.status_code == 422 and first.json()['detail']['verification_url'] == url
        assert not store.lookup_receipt('alice', url, 'sample001')
        state.blocked.clear()
        # Neither the stored challenge nor a client-supplied retry name may drop the school constraint.
        payload = {'query': url} if mapped else {'query': url, 'original_name': '示例大学'}
    else:
        payload = {'query': url, 'original_name': '示例大学'}
    back = client.post('/wechat-account-lookup', json=payload)
    assert back.status_code == 200
    if not mapped:
        assert back.json() == []
        assert not store.lookup_receipt('alice', url, 'sample001')
        assert not store.list('alice')
        return
    match, = back.json()
    assert (match['label'], match['publisher_id'], match['official_evidence_url']) == (
        '示例大学', 'sample001', SITE + 'main')
    assert store.lookup_receipt('alice', url, 'sample001')
    saved = client.post('/wechat-article-follows', json=dict(
        url=url, expected_publisher_id='sample001', enable_on_create=True, recurring_on_create=True))
    assert saved.status_code == 200
    follow, = store.list('alice')
    assert follow['label'] == '示例大学' and follow['recurring_enabled']
