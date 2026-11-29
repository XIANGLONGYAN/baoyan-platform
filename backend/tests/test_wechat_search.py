import asyncio

import pytest

from baoyan.modules.message_sources import wechat
from baoyan.modules.message_sources import wechat_search
from baoyan.web_sources import WebError
from test_information_messages import BASE
from test_web import HEADERS, web


def profile_field(label, value):
    return (
        '<div id="js_profile_qrcode"><p class="profile_meta">'
        f'<label class="profile_meta_label">{label}</label>'
        f'<span class="profile_meta_value">{value}</span></p></div>'
    )


def test_wechat_discovery_checks_publisher_and_retains_unreadable_candidates(web, monkeypatch):
    client, *_ = web
    host = 'mp.weixin.qq.com'
    school_url = 'https://yzb.tju.edu.cn/xwzx/zxxx/202310/t20231009_323410.htm'
    official_url = 'https://mp.weixin.qq.com/s?__biz=campus001&mid=1&idx=1'
    blocked_url = 'https://mp.weixin.qq.com/s/blocked'
    unknown_url = 'https://mp.weixin.qq.com/s/unknown'
    same_account_unlinked_url = 'https://mp.weixin.qq.com/s/unlinked'
    selected_url = 'https://mp.weixin.qq.com/s/selected'
    search_calls = []
    article_calls = []

    class FakeWeb:
        def __init__(self, settings, *, domains=()):
            assert domains == (host,)

        async def search(self, query):
            search_calls.append(query)
            urls = [
                official_url.replace('https:', 'http:'),
                blocked_url, unknown_url, selected_url, same_account_unlinked_url,
                'http://mp.weixin.qq.com.bad.invalid/s/should-not-fetch',
            ]
            return [{'url': url, 'title': '搜索标题'} for url in urls]

        async def read(self, url):
            raise AssertionError('Arbitrary website links are not publisher verification.')

    def fetch(url, domains, *, max_bytes, check_redirect):
        article_calls.append(url)
        assert domains == (host,) and max_bytes == 6 * 1024 * 1024
        if url == blocked_url:
            check_redirect('https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha?token=synthetic')
        publisher = {selected_url: 'selected01', official_url: 'campus001', same_account_unlinked_url: 'campus001'}.get(url, '')
        mid = 2 if url == same_account_unlinked_url else 1
        provider = f'<head><script>var biz = "{publisher}";\nvar mid = "{mid}";\nvar idx = "1";</script></head>' if publisher else ''
        page = provider + '<h1 id="activity-name">原文标题</h1><a id="js_name">同一个显示名</a>'
        if url == official_url:
            page += profile_field('微信号', 'tju_yz')
        if url == unknown_url:
            page += profile_field('功能介绍', '微信号 tju_yz')
        page += '<div id="js_content">原文写有微信号：tju_yz。<script>var biz = "selected01";</script></div>'
        return url, 'text/html; charset=utf-8', page.encode()

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["selected01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(wechat_search, 'NativeWeb', FakeWeb)
    monkeypatch.setattr(wechat, 'download', fetch)

    response = client.post(BASE+'/wechat/search', headers=HEADERS, json={'query': '某校 夏令营'})
    assert response.status_code == 200, response.text
    hits = {hit['url']: hit for hit in response.json()['items']}
    assert set(hits) == {official_url, blocked_url, unknown_url, selected_url, same_account_unlinked_url}
    assert set(article_calls) == set(hits)
    assert len(search_calls) == 1
    assert hits[official_url]['bucket'] == 'university'
    assert hits[official_url]['evidence_url'] == school_url
    assert hits[official_url]['read_status'] == 'readable'
    assert hits[blocked_url]['bucket'] == 'unverified'
    assert hits[blocked_url]['read_status'] == 'verification_required'
    assert hits[blocked_url]['evidence_url'] is None
    assert hits[blocked_url]['excerpt'] is None
    assert hits[unknown_url]['bucket'] == 'unverified'
    assert hits[same_account_unlinked_url]['bucket'] == 'unverified'
    assert hits[selected_url]['bucket'] == 'selected'
    assert client.get(BASE+'/alerts', headers=HEADERS).json()['items'] == []

    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{"campus001":"https://admissions.example.edu.cn/wechat"}')
    response = client.post(BASE+'/wechat/search', headers=HEADERS, json={'query': '某校 夏令营'})
    latest = {hit['url']: hit for hit in response.json()['items']}
    assert latest[same_account_unlinked_url]['bucket'] == 'university'
    assert latest[same_account_unlinked_url]['evidence_url'] == 'https://admissions.example.edu.cn/wechat'
    assert latest[official_url]['bucket'] == 'unverified'

    # The same proof page can identify multiple accounts, so it alone cannot
    # establish that an unlinked article belongs to the specific account followed.
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{"campus001":"' + school_url + '"}')
    follow = asyncio.run(wechat_search.search_wechat('某校 夏令营', campus_alias='tju_yz'))
    assert official_url in {hit.url for hit in follow.items}
    assert same_account_unlinked_url not in {hit.url for hit in follow.items}


def test_wechat_search_requires_auth_and_surfaces_provider_error(web, monkeypatch):
    client, *_ = web

    async def unavailable(self, query):
        raise WebError('MODEL_QUOTA_OR_AUTH')

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setattr(wechat_search.NativeWeb, 'search', unavailable)
    response = client.post(BASE+'/wechat/search', headers=HEADERS, json={'query': '北科大'})
    assert response.status_code == 503
    assert response.json()['detail']['code'] == 'MODEL_QUOTA_OR_AUTH'
    assert client.post(BASE+'/wechat/search', headers=HEADERS, json={'query': '   '}).status_code == 422
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.post(BASE+'/wechat/search', headers=HEADERS, json={'query': '北科大'}).status_code == 401


@pytest.mark.parametrize('alias', ['tju_yz', 'SJTUME-PG', 'shsmuyzb'])
def test_wechat_publisher_requires_consistent_platform_profile(alias):
    from bs4 import BeautifulSoup

    url = 'https://mp.weixin.qq.com/s?__biz=issuer000&mid=1&idx=1'
    head = f'''<head><script>var biz = "issuer000";
var alias = "{alias}";</script></head>'''
    body = '<h1 id="activity-name">原文标题</h1><div id="js_content">正文与账号无关</div>'
    profile = profile_field('微信号', alias)
    assert wechat.article_identity(BeautifulSoup(head + profile + body, 'html.parser'), url) == ('', 'issuer000', alias)
    conflicting_profile = profile_field('微信号', 'different_id')
    assert wechat.article_identity(BeautifulSoup(head + conflicting_profile + body, 'html.parser'), url) == ('', '', '')
    assert wechat.article_identity(BeautifulSoup(head + profile + body, 'html.parser'), url.replace('issuer000', 'issuer001')) == ('', '', '')


def test_native_body_metadata_and_large_valid_response():
    markup = b'''<html><head></head><body>
    <h1 id="activity-name">Title</h1><a id="js_name">Publisher</a>
    <div id="js_content">Body<script nonce="a" reportloaderror>
    var biz = "WRONG_ID_01";</script></div>
    <script nonce="a" reportloaderror>
    var biz = "REAL_BIZ_01";
    var mid = "123";
    var idx = "2";
    </script></body></html>'''
    url = 'https://mp.weixin.qq.com/s/shortLink'
    result = wechat.parse_article(markup + b' ' * 4_100_000, url, include_publisher=True)
    assert (result['title'], result['text'], result['publisher']) == ('Title', 'Body', 'Publisher')
    assert result['article_key'] == ('REAL_BIZ_01', '123', '2')
    with pytest.raises(ValueError, match='TOO_LARGE'):
        wechat.parse_article(b' ' * (6 * 1024 * 1024 + 1), url)


def test_public_search_deduplicates_two_links_after_reading_same_article(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    short = 'https://mp.weixin.qq.com/s/shortAlias'
    full = 'https://mp.weixin.qq.com/s?__biz=REAL_BIZ_01&mid=123&idx=2'

    async def search(self, query):
        return [dict(url=short, title='search'), dict(url=full, title='other result')]

    async def read(hit):
        hit._article_key = ('REAL_BIZ_01', '123', '2')
        hit.read_status = 'readable'
        return 'REAL_BIZ_01', ''

    monkeypatch.setattr(wechat_search.NativeWeb, 'search', search)
    monkeypatch.setattr(wechat_search, 'read_hit', read)
    assert [hit.url for hit in asyncio.run(wechat_search.search_wechat('test')).items] == [short]

def test_wrong_publishers_do_not_exhaust_budget_or_pause_follow(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    prefix = 'https://mp.weixin.qq.com/s?__biz='
    wrong = [dict(url=f'{prefix}wrong000&mid={mid}&idx=1', title='other') for mid in range(6)]
    target = dict(url=f'{prefix}target001&mid=99&idx=1', title='target')
    rows = wrong.copy()

    async def search(self, query):
        return rows

    async def read(hit):
        assert hit.url == target['url']
        hit.read_status = 'verification_required'
        return '', ''

    monkeypatch.setattr(wechat_search.NativeWeb, 'search', search)
    monkeypatch.setattr(wechat_search, 'read_hit', read)
    with pytest.raises(WebError) as error:
        asyncio.run(wechat_search.search_wechat('test', publisher_id='target001'))
    assert error.value.code == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    rows.append(target)
    result = asyncio.run(wechat_search.search_wechat('test', publisher_id='target001'))
    assert [(hit.url, hit.bucket, hit.read_status) for hit in result.items] == [
        (target['url'], 'unverified', 'verification_required')]
    rows.clear()
    assert asyncio.run(wechat_search.search_wechat('test', publisher_id='target001')).items == []


@pytest.mark.parametrize('variant,allowed', [
    ('https://mp.weixin.qq.com/s?idx=1&mid=7&__biz=selected01&scene=21', True),
    ('https://mp.weixin.qq.com/s?idx=2&mid=7&__biz=selected01', False),
    ('https://mp.weixin.qq.com/s?idx=1&mid=7&mid=9&__biz=selected01', False),
    ('http://mp.weixin.qq.com/s?idx=1&mid=7&__biz=selected01', False),
    ('https://cdn.mp.weixin.qq.com/s?idx=1&mid=7&__biz=selected01', False),
])
def test_public_article_download_keeps_original_identity(monkeypatch, variant, allowed):
    url = 'https://mp.weixin.qq.com/s?__biz=selected01&mid=7&idx=1'
    markup = b'''<head><script>var biz = "selected01";
var mid = "7";
var idx = "1";</script></head><h1 id="activity-name">Title</h1>
<a id="js_name">Publisher</a><div id="js_content">Article text</div>'''
    def fetch(original, domains, *, max_bytes, check_redirect):
        assert original == url and domains == ('mp.weixin.qq.com',)
        check_redirect(variant)
        return variant, 'text/html;charset=utf-8', markup
    monkeypatch.setattr(wechat, 'download', fetch)
    if allowed:
        result = wechat.read_article(url, include_publisher=True)
        assert result['article_key'] == ('selected01', '7', '1') and result['url'] == url
        markup = markup.replace(b'var mid = "7"', b'var mid = "8"')
        with pytest.raises(ValueError, match='MESSAGE_ARTICLE_ID_MISMATCH'):
            wechat.read_article(url)
    else:
        with pytest.raises(ValueError):
            wechat.read_article(url)


def test_public_article_mime_and_size_and_verification(monkeypatch):
    url = 'https://mp.weixin.qq.com/s/fixture'
    def read(mime, content):
        monkeypatch.setattr(wechat, 'download', lambda *args, **kwargs: (url, mime, content))
        return wechat.read_article(url)
    with pytest.raises(ValueError, match='MESSAGE_ARTICLE_UNREADABLE'):
        read('application/json', b'{}')
    with pytest.raises(ValueError, match='MESSAGE_ARTICLE_TOO_LARGE'):
        read('text/html', bytes(6 * 1024 * 1024 + 1))
    with pytest.raises(WebError, match='VERIFICATION_REQUIRED'):
        read('text/html', '<title>环境异常</title>'.encode())


def test_verification_redirect_stops_before_a_second_request(monkeypatch):
    from types import SimpleNamespace
    from baoyan.modules.official_notices import reader

    calls = []
    class Connection:
        def __init__(self, *args, **kwargs):
            pass
        def request(self, method, path, headers):
            assert 'Cookie' not in headers and 'Authorization' not in headers
            calls.append(path)
        def getresponse(self):
            return SimpleNamespace(status=302, getheader=lambda name: '/mp/wappoc_appmsgcaptcha?token=fixture')
        def close(self):
            pass

    monkeypatch.setattr(reader, 'public_addresses', lambda *args: ['93.184.216.34'])
    monkeypatch.setattr(reader.socket, 'create_connection', lambda *args, **kwargs: object())
    monkeypatch.setattr(reader.ssl, 'create_default_context', lambda: SimpleNamespace(wrap_socket=lambda *args, **kwargs: object()))
    monkeypatch.setattr(reader.http.client, 'HTTPConnection', Connection)
    with pytest.raises(WebError, match='VERIFICATION_REQUIRED'):
        wechat.read_article('https://mp.weixin.qq.com/s/fixture')
    assert calls == ['/s/fixture']

@pytest.mark.parametrize('status', [401, 403, 429, 500, 'timeout'])
def test_publisher_follow_http_response_controls_next_check(tmp_path, monkeypatch, status):
    from unittest.mock import Mock
    from baoyan.modules.information_search.follow_runner import run_due
    from baoyan.modules.information_search.follows import Store, INTERVAL_SECONDS
    from baoyan.modules.official_notices import reader

    store = Store(tmp_path/'follow.db')
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS','["fixture01"]')
    store.add('alice','wechat','biz:fixture01','来源',{'publisher_id':'fixture01','name':'来源'},enabled=True)
    calls = []
    async def search(self, query):
        calls.append(query)
        return [{'title':'来源','url':'https://mp.weixin.qq.com/s/fixture'}]
    monkeypatch.setattr(wechat_search.NativeWeb,'search',search)
    connection = Mock()
    connection.getresponse.return_value.status = status
    if status == 'timeout':
        connection.getresponse.side_effect = TimeoutError
    monkeypatch.setattr(reader, 'public_addresses', lambda *args: ['93.184.216.34'])
    monkeypatch.setattr(reader.socket, 'create_connection', Mock())
    monkeypatch.setattr(reader.ssl, 'create_default_context', Mock())
    monkeypatch.setattr(reader.http.client, 'HTTPConnection', Mock(return_value=connection))
    start = 2**32
    def tick(at):
        run_due(Store(store.path),task_store=None,xhs_enabled=False,clock=lambda:at,owner_active=lambda _:True)
    tick(start)
    row, = store.list('alice')
    restricted = status in (401,403,429)
    assert bool(row['enabled']) == (not restricted)
    assert row['due'] == (None if restricted else start + INTERVAL_SECONDS)
    assert row['error'] == ('OFFICIAL_ACCESS_RESTRICTED' if restricted else 'FOLLOW_TEMPORARILY_UNAVAILABLE')
    assert not row['baseline_ready'] and not row['evidence']
    tick(start + INTERVAL_SECONDS)
    assert len(calls) == (1 if restricted else 2)



def test_short_article_cannot_claim_a_different_canonical_link(monkeypatch):
    url = 'https://mp.weixin.qq.com/s/expected'
    page = b'''<head><meta property="og:url" content="https://mp.weixin.qq.com/s/wrong"></head>
               <h1 id="activity-name">title</h1><div id="js_content">body</div>'''
    monkeypatch.setattr(wechat, 'download', lambda *args, **kwargs: (url, 'text/html', page))
    with pytest.raises(ValueError, match='MESSAGE_ARTICLE_ID_MISMATCH'):
        wechat.read_article(url, include_publisher=True)


@pytest.mark.asyncio
async def test_targeted_recall_uses_only_current_owners_matching_original(monkeypatch, tmp_path):
    import json
    from baoyan.modules.information_search.follows import Store

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["selected01"]')
    source = Store(tmp_path/'follows.db')
    target = ('selected01', '123', '1')
    long = 'https://mp.weixin.qq.com/s?__biz=selected01&mid=123&idx=1'
    short = 'https://mp.weixin.qq.com/s/shortSeed'
    other = 'https://mp.weixin.qq.com/s/foreignShort'
    follow = source.add('one','wechat','biz:selected01','精选',{},enabled=True,
                        seed=(json.dumps(target),'title',short,'excerpt'))
    foreign = source.add('two','wechat','biz:selected01','精选',{},enabled=True,
                         seed=(json.dumps(target),'title',other,'excerpt'))
    assert source.publisher_short_links('two',follow) == source.publisher_short_links('one',foreign) == {}
    another = source.add('one','wechat','biz:other001','另一个号',{},enabled=True)
    assert source.publisher_short_links('one',another) == {}
    calls, recalls = [], [long]
    verified = target
    async def search(self, query):
        return [dict(url=url,title='索引') for url in recalls]
    def read(url, *, include_publisher):
        calls.append(url)
        if not verified:
            raise WebError('VERIFICATION_REQUIRED')
        return dict(title='title',text='body',publisher='精选',publisher_id=verified[0],
                    publisher_alias='',article_key=verified)
    monkeypatch.setattr(wechat_search.NativeWeb, 'search', search)
    monkeypatch.setattr(wechat, 'read_article', read)
    async def run(owner, identifier):
        return await wechat_search.search_wechat('query', publisher_id='selected01',
                  short_links=source.publisher_short_links(owner, identifier))
    recalls.append(short)
    result = await run('one', follow)
    assert calls == [short] and [h.source_key() for h in result.items] == [target]
    recalls[:] = [long]
    await run('two', foreign)
    assert calls[-1] == other
    for verified in [('selected01','124','1'), ('other001','123','1'), ('selected01','','')]:
        with pytest.raises(WebError, match='FOLLOW_TEMPORARILY_UNAVAILABLE'):
            await run('one', follow)
    verified = None
    calls.clear()
    result = await run('one', follow)
    assert calls == [short] and result.items[0].read_status == 'verification_required'
    recalls.clear()
    calls.clear()
    assert not (await run('one',follow)).items and not calls
    recalls[:] = [long.replace('selected01','other001')]
    with pytest.raises(WebError, match='FOLLOW_TEMPORARILY_UNAVAILABLE'):
        await run('one', follow)
    assert not calls
    for invalid in (long.replace('mid=123', 'mid=&mid=123'), long.replace('&idx=1', '')):
        recalls[:] = [invalid]
        with pytest.raises(WebError, match='FOLLOW_TEMPORARILY_UNAVAILABLE'):
            await run('one', follow)
        assert not calls


@pytest.mark.parametrize('canonical_mid,success', [('77', True), ('88', False)])
def test_short_original_requires_agreement_with_long_canonical(canonical_mid, success):
    url = 'https://mp.weixin.qq.com/s/short'
    markup = f'''<head><meta property="og:url"
        content="https://mp.weixin.qq.com/s?__biz=selected01&amp;mid={canonical_mid}&amp;idx=1">
        <script>var biz = "selected01";
var mid = "77";
var idx = "1";</script></head><h1 id="activity-name">Title</h1><div id="js_content">Body</div>'''.encode()
    for details in (False, True):
        if success:
            result = wechat.parse_article(markup, url, include_publisher=details)
            assert result['title'] == 'Title' and ('publisher_id' in result) == details
        else:
            with pytest.raises(ValueError, match='MESSAGE_ARTICLE_ID_MISMATCH'):
                wechat.parse_article(markup, url, include_publisher=details)


def test_link_key_preserves_literal_and_percent_encoded_plus_in_biz():
    biz = 'MzA3MzA4+Test/Biz=='
    literal = f'https://mp.weixin.qq.com/s?__biz={biz}&mid=123&idx=1'
    encoded = 'https://mp.weixin.qq.com/s?__biz=MzA3MzA4%2BTest/Biz==&mid=123&idx=1'
    assert wechat.link_key(literal) == wechat.link_key(encoded) == (biz, '123', '1')
    assert wechat_search.article_key(literal) == wechat_search.article_key(encoded) == (biz, '123', '1')
    for invalid in (
        'https://mp.weixin.qq.com/s?__biz=abc%20def&mid=123&idx=1',
        'https://mp.weixin.qq.com/s?__biz=abc def&mid=123&idx=1',
        'https://mp.weixin.qq.com/s?__biz=abc$def&mid=123&idx=1',
    ):
        with pytest.raises(ValueError, match='MESSAGE_ARTICLE_URL_INVALID'):
            wechat.link_key(invalid)


@pytest.mark.parametrize('requested', [
    'https://mp.weixin.qq.com/s?__biz=MzA3MzA4+Test/Biz==&mid=77&idx=1',
    'https://mp.weixin.qq.com/s?__biz=MzA3MzA4%2BTest/Biz==&mid=77&idx=1',
])
def test_parse_and_read_article_accept_unencoded_plus_in_og_url(monkeypatch, requested):
    biz = 'MzA3MzA4+Test/Biz=='
    markup = f"""<head><meta property="og:url"
        content="https://mp.weixin.qq.com/s?__biz={biz}&amp;mid=77&amp;idx=1">
        <link rel="canonical" href="https://mp.weixin.qq.com/s?__biz={biz}&amp;mid=77&amp;idx=1">
        <script>var biz = "{biz}";
var mid = "77";
var idx = "1";</script></head><h1 id="activity-name">Title</h1><div id="js_content">Body</div>""".encode()
    result = wechat.parse_article(markup, requested, include_publisher=True)
    assert result['article_key'] == (biz, '77', '1')
    def fetch(original, domains, *, max_bytes, check_redirect):
        assert original == wechat.article_url(requested)
        check_redirect(original)
        return original, 'text/html', markup
    monkeypatch.setattr(wechat, 'download', fetch)
    read = wechat.read_article(requested, include_publisher=True)
    assert read['article_key'] == (biz, '77', '1') and read['title'] == 'Title'

def test_native_snippet_stays_unverified_after_blocked_wechat_read(monkeypatch):
    from baoyan.web_sources import NativeSettings, NativeWeb

    allowed = 'https://mp.weixin.qq.com/s/readfixture'
    malformed = 'https://mp.weixin.qq.com/s/malformed'

    async def post(self, endpoint, payload):
        assert endpoint == 'search'
        return {'results': [
            {'title': '平台索引标题', 'url': allowed, 'snippet': '招生信息' * 80},
            {'title': '错误摘要格式', 'url': malformed, 'snippet': {'text': '未核实'}},
            {'title': '其他域名', 'url': 'https://example.org/s/other', 'snippet': '忽略'},
        ]}

    async def blocked(hit):
        hit.read_status = 'verification_required'
        return '', ''

    monkeypatch.setattr(NativeWeb, 'post', post)
    monkeypatch.setattr(NativeSettings, 'from_env', lambda: NativeSettings('fixture', 'fixture'))
    monkeypatch.setattr(wechat_search, 'read_hit', blocked)
    hits = asyncio.run(wechat_search.search_wechat('招生')).items
    assert [(hit.url, hit.read_status, hit.excerpt) for hit in hits] == [
        (allowed, 'verification_required', ('招生信息' * 80)[:260]),
        (malformed, 'verification_required', None),
    ]
