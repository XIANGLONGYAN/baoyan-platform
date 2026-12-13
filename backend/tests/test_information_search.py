from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
from baoyan.modules.zhihu.connector import ZhihuEvidence, ZhihuSearchError

URL = '/web-api/information-search/search'


@pytest.fixture(autouse=True)
def offline_school_adapter(monkeypatch):
    async def empty(owner, query):
        return []

    monkeypatch.setattr(api, 'official_sources', empty)


def result(platform, url, text='', **extra):
    return {'platform': platform, 'url': url, 'title': '来源标题', 'excerpt': text,
            'read_status': 'readable', **extra}


class Discoveries:
    def __init__(self, identifier, candidates):
        self.identifier = identifier
        self.candidates = candidates

    def get(self, identifier, owner):
        if identifier != self.identifier or owner != 'account':
            return None
        return {'status': 'succeeded', 'stage': 'complete',
                'result': {'candidates': self.candidates, 'sources': [{'id': 'proof'}]}}


def workbench(xhs, discoveries=None, *, enabled=True, owner='account'):
    app = FastAPI()

    def current_owner():
        if not owner:
            raise HTTPException(401)
        return owner

    app.include_router(api.create_router('private.sqlite3', discoveries, current_owner,
                                         xhs_search=xhs, collection_enabled=enabled))
    return TestClient(app)


ZH_URL = 'https://www.zhihu.com/question/123/answer/456?utm_medium=openapi_platform'


class ZhihuStub:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    async def search(self, term):
        self.calls.append(term)
        if self.error:
            raise ZhihuSearchError(self.error)
        return [ZhihuEvidence('zhihu:answer:456', 'answer', '招生与面试', ZH_URL, '示例作者',
                              '某大学化学学院林老师近期招生，面试包含自我介绍。',
                              1720000000, 1730000000)]


async def unexpected_source(*args):
    pytest.fail('不应请求这里的来源')


@pytest.mark.parametrize('payload', [
    {'query': '某大学招生面经', 'sources': ['zhihu']},
    {'query': '只查知乎 某大学招生面经'},
])
def test_zhihu_explicit_selection_or_intent_returns_only_marked_excerpts(monkeypatch, payload):
    source = ZhihuStub()
    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', lambda *, quota_lock: source)
    monkeypatch.setattr(api, 'wechat_sources', unexpected_source)
    block = workbench(unexpected_source).post(URL, json=payload).json()['blocks'][0]
    assert source.calls == ['某大学招生面经']
    assert block['status'] == 'no_evidence' and block['points'] == [] and block['blocked_sources'] == []
    assert block['sources'][0]['read_status'] == 'excerpt_only'
    assert block['sources'][0]['url'] == ZH_URL
    assert block['sources'][0]['publisher'] == '示例作者'
    assert block['sources'][0]['excerpt'].endswith('面试包含自我介绍。')
    assert block['sources'][0]['created_at'] == 1720000000
    assert block['sources'][0]['edited_at'] == 1730000000


def test_default_search_does_not_use_zhihu(monkeypatch):
    source = ZhihuStub()
    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', lambda *, quota_lock: source)
    response = workbench(unexpected_source).post(
        URL, json={'query': '某大学招生面经', 'sources': ['official']})
    assert response.status_code == 200 and source.calls == []
    assert api.source_plan('某大学招生面经') == ('official', 'wechat', 'xiaohongshu')
    assert 'zhihu' not in api.source_plan('某大学招生面经，不查知乎')
    assert 'zhihu' not in api.source_plan('某大学招生面经，不要在知乎找')


def test_zhihu_excerpt_does_not_enter_mentor_sources_even_with_exact_identity(monkeypatch):
    identifier = uuid4()
    discoveries = Discoveries(identifier, [{
        'name': '林老师', 'school': '某大学', 'department': '化学学院',
        'identity_evidence': [{'source_id': 'proof', 'quote': '曾核验导师身份'}],
    }])
    source = ZhihuStub()
    search = source.search

    async def with_other_mentor(term):
        matching = await search(term)
        return [
            *matching,
            ZhihuEvidence('zhihu:answer:457', 'answer', '某大学化学学院林老师',
                          'https://www.zhihu.com/question/123/answer/457', '示例作者',
                          '另一大学化学学院林老师近期招生。', None, None),
            ZhihuEvidence('zhihu:answer:458', 'answer', '某大学化学学院林老师',
                          'https://www.zhihu.com/question/123/answer/458', '示例作者',
                          '某大学化学学院唐老师近期招生。林老师来自另一大学。', None, None),
        ]

    monkeypatch.setattr(source, 'search', with_other_mentor)
    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', lambda *, quota_lock: source)
    response = workbench(unexpected_source, discoveries).post(URL, json={
        'query': '招生面经', 'discovery_id': str(identifier), 'candidate_indices': [0], 'sources': ['zhihu'],
    })
    assert response.status_code == 200
    block = response.json()['blocks'][0]
    assert source.calls == ['林老师 某大学 化学学院 面经 招生']
    assert block['sources'] == block['points'] == []
    assert [item['url'] for item in block['unattributed_sources']] == [ZH_URL]
    assert block['unattributed_sources'][0]['read_status'] == 'excerpt_only'


@pytest.mark.parametrize('source,reason', [
    (None, 'not_configured'),
    (ZhihuStub('ZHIHU_FREE_QUOTA_UNAVAILABLE'), 'quota_unavailable'),
])
def test_disabled_zhihu_explains_blocked_source(monkeypatch, source, reason):
    lock_paths = []

    def configured_source(*, quota_lock):
        lock_paths.append(quota_lock)
        return source

    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', configured_source)
    block = workbench(unexpected_source).post(URL, json={
        'query': '某大学招生面经', 'sources': ['zhihu'],
    }).json()['blocks'][0]
    assert [path.name for path in lock_paths] == ['zhihu-quota.sqlite3']
    assert block['status'] == 'source_blocked'
    assert block['blocked_sources'] == ['zhihu']
    assert block['unavailable_reasons'] == {'zhihu': reason}
    assert block['sources'] == block['points'] == []


def test_retired_qq_request_never_reaches_another_source(monkeypatch):
    async def unexpected(*args):
        raise AssertionError('Private query was forwarded outside QQ.')

    monkeypatch.setattr(api, 'wechat_sources', unexpected)
    monkeypatch.setattr(api, 'official_sources', unexpected)
    client = workbench(unexpected)
    for suffix, sources in [('search', {}), ('topic-plan', {}), ('topic-source', {'sources': ['official']}), ('experience-recommendations', {})]:
        response = client.post(URL.rsplit('/', 1)[0] + '/' + suffix, json={
            'query': '只查QQ群里有没有微信公众号的转发', **sources,
        })
        assert response.status_code == 422
        assert response.json()['detail']['code'] == 'INFORMATION_SEARCH_SOURCE_CONFLICT'
    assert client.post(URL, json={'query': '在QQ群里搜夏令营'}).status_code == 422
    response = client.post(URL, json={'query': '夏令营', 'sources': ['qq']})
    assert response.status_code == 422
    assert api.source_plan('仅在微信公众号和QQ群查找') == ('wechat',)


def test_normalized_results_round_robin_keep_sources_and_evidence(monkeypatch):
    async def wechat(query):
        rows = [result('wechat', f'https://mp.weixin.qq.com/s/article{i}', '某校2026年招生通知',
                       bucket='university', publisher='学校研招办',
                       evidence_url='https://admissions.school.edu.cn') for i in range(6)]
        rows.append(result('wechat', 'https://mp.weixin.qq.com/s/old', '2024年旧公告'))
        return rows

    async def xhs(*args):
        return [result('xiaohongshu', 'https://www.xiaohongshu.com/explore/source',
                       '2026年学生亲历：指导有耐心')]

    monkeypatch.setattr(api, 'wechat_sources', wechat)
    block = workbench(xhs).post(URL, json={'query':'2026年招生和学生评价'}).json()['blocks'][0]
    assert block['status'] == 'evidence'
    assert {source['platform'] for source in block['sources']} == {'wechat', 'xiaohongshu'}
    assert len({source['url'] for source in block['sources']}) == len(block['sources']) == 6
    assert [point['topic'] for point in block['points']] == ['招生', '评价']
    assert block['sources'][0]['bucket'] == 'university'


def test_scoped_search_uses_owned_identity_and_never_returns_ambiguous_mentor_evidence(monkeypatch):
    identifier = uuid4()
    candidates = [{'name': '林老师', 'school': '某大学', 'department': department,
                   'identity_evidence': [{'source_id': 'proof', 'quote': '曾核验导师身份'}]}
                  for department in ('计算机学院', '化学学院')]
    discoveries = Discoveries(identifier, candidates)
    calls = []

    async def wechat(query):
        calls.append(query)
        first = result('wechat', 'https://mp.weixin.qq.com/s/uncertain',
                       '某大学计算机学院周老师主持。化学学院同名林老师正在招生。')
        first['title'] = '某大学计算机学院林老师'
        return [
            first,
            result('wechat', 'https://mp.weixin.qq.com/s/identity-only',
                   '某大学计算机学院林老师 2026 年主持组会'),
            result('wechat', 'https://mp.weixin.qq.com/s/chemistry', '某大学化学学院林老师 2026 年招生方向 AI'),
        ]

    async def no_xhs(*args):
        return []

    monkeypatch.setattr(api, 'wechat_sources', wechat)
    query = {'query': '搜某位其他导师和 2026年招生', 'discovery_id': str(identifier), 'candidate_indices': [0, 1]}
    response = workbench(no_xhs, discoveries).post(URL, json=query)
    assert response.status_code == 200
    first, second = response.json()['blocks']
    assert first['status'] == 'no_evidence' and first['sources'] == []
    assert second['status'] == 'evidence'
    assert second['sources'][0]['excerpt'] == '某大学化学学院林老师 2026 年招生方向 AI'
    assert all('某位其他导师' not in call for call in calls)
    with workbench(no_xhs, discoveries, owner='other-account') as client:
        assert client.post(URL, json=query).status_code == 404
    assert len(calls) == 2
    assert workbench(no_xhs, discoveries, owner=None).post(URL, json=query).status_code == 401
    assert workbench(no_xhs, discoveries).post(URL, json={**query, 'candidate_indices': [False]}).status_code == 422


def test_source_unavailable_preserves_other_evidence_and_collection_switch(monkeypatch):
    async def wechat(query):
        item = result('wechat', 'https://mp.weixin.qq.com/s/manual-check')
        item['read_status'] = 'verification_required'
        return [item]

    calls = []

    async def xhs(*args):
        calls.append(args)
        raise XhsSearchUnavailable('VERIFICATION_REQUIRED', [
            result('xiaohongshu', 'https://www.xiaohongshu.com/explore/verified', '面试经历'),
        ])

    monkeypatch.setattr(api, 'wechat_sources', wechat)
    enabled = workbench(xhs).post(URL, json={'query':'面经'}).json()['blocks'][0]
    disabled = workbench(xhs, enabled=False).post(URL, json={'query':'面经'}).json()['blocks'][0]
    assert enabled['status'] == 'evidence'
    assert enabled['blocked_sources'] == ['wechat', 'xiaohongshu']
    assert disabled['status'] == 'source_blocked'
    assert disabled['sources'][0]['read_status'] == 'verification_required'
    assert len(calls) == 1


def test_explicit_official_search_does_not_call_social_channels(monkeypatch):
    calls = []

    async def official(owner, query):
        calls.append((owner, query))
        return [
            result('official', 'https://admissions.target.edu.cn/notice', '南京大学2026年夏令营报名',
                   retrieval_method='browser'),
            result('official', 'https://admissions.other.edu.cn/notice', '其他大学2026年夏令营报名',
                   retrieval_method='official_reader'),
            result('official', 'https://admissions.target.edu.cn/old', '南京大学2024年夏令营报名',
                   retrieval_method='official_reader'),
            result('official', 'https://target.edu.cn.evil.invalid/notice', '南京大学2026年夏令营报名',
                   retrieval_method='official_reader'),
        ]

    async def unexpected(*args):
        raise AssertionError('The query explicitly requested university websites only.')

    monkeypatch.setattr(api, 'official_sources', official)
    monkeypatch.setattr(api, 'wechat_sources', unexpected)
    response = workbench(unexpected).post(URL, json={'query': '只查学校官网 南京大学2026年夏令营'})
    assert response.status_code == 200
    block = response.json()['blocks'][0]
    assert [(item['url'], item['retrieval_method']) for item in block['sources']] == [
        ('https://admissions.target.edu.cn/notice', 'browser'),
    ]
    assert calls == [('account', '南京大学2026年夏令营')]
    assert api.explicit_schools('南京大学、复旦大学夏令营') == ('南京大学', '复旦大学')


def test_official_failure_does_not_hide_wechat(monkeypatch):
    async def unavailable(*args):
        raise api.WebError('WEB_UNAVAILABLE')

    async def wechat(*args):
        return [result('wechat', 'https://mp.weixin.qq.com/s/notice', '招生通知', bucket='university')]

    async def no_xhs(*args):
        return []

    monkeypatch.setattr(api, 'official_sources', unavailable)
    monkeypatch.setattr(api, 'wechat_sources', wechat)
    block = workbench(no_xhs).post(URL, json={'query': '招生通知'}).json()['blocks'][0]
    assert block['status'] == 'evidence'
    assert block['blocked_sources'] == ['official']
    assert block['sources'][0]['platform'] == 'wechat'
    assert block['sources'][0]['bucket'] == 'university'


def test_source_choices_intersect_with_hard_routing_and_keep_bare_url_intact(monkeypatch):
    calls = []
    original = 'https://admissions.target.edu.cn/research/2026/' + ('event-info-' * 12) + '?page=2'

    async def official(owner, query):
        calls.append((owner, query))
        return [result('official', original, '正文没有年份字段', retrieval_method='browser')]

    async def unexpected(*args):
        raise AssertionError('Only the official adapter should be called.')

    monkeypatch.setattr(api, 'official_sources', official)
    monkeypatch.setattr(api, 'wechat_sources', unexpected)
    client = workbench(unexpected)
    assert client.post(URL, json={'query':original}).json()['blocks'][0]['status'] == 'evidence'
    assert calls == [('account', original)]
    mixed = '请核对原文 ' + original
    assert client.post(URL, json={'query':mixed}).json()['blocks'][0]['status'] == 'evidence'
    assert calls[-1] == ('account', mixed)
    conflict = client.post(URL, json={'query':'只查QQ群 招生', 'sources':['official']})
    assert conflict.status_code == 422
    assert conflict.json()['detail']['code'] == 'INFORMATION_SEARCH_SOURCE_CONFLICT'
    for invalid_sources in ([], ['official', 'official'], ['unknown']):
        assert client.post(URL, json={'query':'招生', 'sources':invalid_sources}).status_code == 422
    assert client.post(URL, json={'query':'招生', 'sources':['official']}).status_code == 200
    assert calls[-1] == ('account', '招生')


def test_notice_only_route_preserves_topic_and_separates_no_match_from_unavailable(monkeypatch):
    from baoyan.modules.information_search import official
    from baoyan.web_sources import WebError

    async def search(owner, query, *, notices_only):
        assert owner == 'account' and notices_only
        if query == '奖学金':
            return [result('official', 'https://cs.tju.edu.cn/1.html', '评选结果',
                           title='研究生奖学金公示')]
        if query == '不可用':
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        return []

    monkeypatch.setattr(official, 'search_official', search)
    client = workbench(unexpected_source)
    for query, expected in [('奖学金', 'evidence'), ('其他关键词', 'no_evidence'), ('不可用', 'source_blocked')]:
        response = client.post(URL, json={'query': query, 'sources': ['official'], 'official_notices_only': True})
        assert response.status_code == 200
        assert response.json()['blocks'][0]['status'] == expected
    assert client.post(URL, json={'query': '奖学金', 'sources': ['wechat'], 'official_notices_only': True}).status_code == 422

def test_platform_capabilities_report_configuration_for_authenticated_accounts(monkeypatch):
    path = '/web-api/information-search/platform-capabilities'
    monkeypatch.delenv('ZHIHU_ACCESS_SECRET', raising=False)
    with workbench(None, enabled=False) as client:
        assert client.get(path).json() == {'zhihu_search_configured': False, 'xhs_collection_enabled': False}
    monkeypatch.setenv('ZHIHU_ACCESS_SECRET', 'fixture')
    with workbench(None) as client:
        assert client.get(path).json() == {'zhihu_search_configured': True, 'xhs_collection_enabled': True}
    with workbench(None, owner=None) as client:
        assert client.get(path).status_code == 401


def test_local_login_state_is_private_to_preview_owner(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock
    from baoyan.modules.information_search import diandian
    path = '/web-api/information-search/platform-capabilities'
    monkeypatch.setenv('BAOYAN_LOCAL_DIANDIAN_OWNER', 'alice')
    monkeypatch.setenv('XHS_DIANDIAN_PROFILE_ROOT', str(tmp_path))
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(diandian, 'authorization_state', check)
    with workbench(None, owner='bob') as client:
        assert {'xhs_window_confirmed', 'xhs_window_open'}.isdisjoint(client.get(path).json())
        check.assert_not_called()
    with workbench(None, owner='alice') as client:
        result = client.get(path).json()
        assert result['xhs_window_confirmed'] and result['xhs_local_login']
        check.assert_awaited_once_with(str(tmp_path), 'alice')
        check.return_value = False
        monkeypatch.setattr(diandian, 'visible_profile_in_use', lambda directory: False)
        assert client.get(path).json()['xhs_window_open'] is False
        from types import SimpleNamespace
        pages = [SimpleNamespace(is_closed=lambda: False)]
        window = diandian._LoginWindow(None, SimpleNamespace(pages=pages))
        monkeypatch.setitem(diandian._visible_contexts, diandian.owner_directory(tmp_path, 'alice'), window)
        waiting = client.get(path).json()
        assert waiting['xhs_window_open'] and not waiting['xhs_window_confirmed']
        pages.clear()
        assert client.get(path).json()['xhs_window_open'] is False


@pytest.mark.parametrize('code', ['ZHIHU_API_20001', 'ZHIHU_HTTP_401', 'ZHIHU_HTTP_403'])
def test_zhihu_service_credentials_do_not_require_student_login(code):
    assert api.unavailable_reason(code) == 'not_configured'
    assert api.unavailable_reason('LOGIN_REQUIRED') == 'login_required'
