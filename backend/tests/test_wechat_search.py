import asyncio
from contextlib import contextmanager

import httpx2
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

    @contextmanager
    def stream(method, url, **kwargs):
        article_calls.append(url)
        assert url.startswith('https://mp.weixin.qq.com/')
        assert kwargs['follow_redirects'] is False
        request = httpx2.Request(method, url)
        if url == blocked_url:
            yield httpx2.Response(302, headers={'location': '/mp/wappoc_appmsgcaptcha?token=synthetic'}, request=request)
            return
        publisher = {selected_url: 'selected01', official_url: 'campus001', same_account_unlinked_url: 'campus001'}.get(url, '')
        provider = f'<head><script>var biz = "{publisher}";</script></head>' if publisher else ''
        page = provider + '<h1 id="activity-name">原文标题</h1><a id="js_name">同一个显示名</a>'
        if url == official_url:
            page += profile_field('微信号', 'tju_yz')
        if url == unknown_url:
            page += profile_field('功能介绍', '微信号 tju_yz')
        page += '<div id="js_content">原文写有微信号：tju_yz。<script>var biz = "selected01";</script></div>'
        yield httpx2.Response(200, content=page.encode(), request=request)

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["selected01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(wechat_search, 'NativeWeb', FakeWeb)
    monkeypatch.setattr(wechat.httpx2, 'stream', stream)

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
