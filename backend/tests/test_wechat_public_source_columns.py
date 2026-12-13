import json
import pytest
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError
PAGE = {'url': 'https://example.edu.cn/list.htm', 'detail_selector': '.list a[href]', 'body_selector': '.body'}

def test_column_schema_is_explicit(monkeypatch):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({'example_biz_01': [PAGE]}))
    assert ws.publisher_public_pages()['example_biz_01'][0] == PAGE
    invalid = dict(PAGE)
    invalid.pop('body_selector')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({'example_biz_01': [invalid]}))
    with pytest.raises(WebError):
        ws.publisher_public_pages()

def test_same_host_selected_links_only_and_cap(monkeypatch):
    html = '<a href="/sidebar.htm">side</a><div class="list"><a href="https://other.edu.cn/x">cross</a><a href="/list.htm">self</a>' + ''.join((f'<a href="/d{i}.htm#anchor">d</a>' for i in range(8))) + '</div>'
    monkeypatch.setattr(ws, 'download', lambda *a, **kw: (PAGE['url'], 'text/html', html))
    assert ws.public_column_details(PAGE) == [f'https://example.edu.cn/d{i}.htm' for i in range(4)]
    assert ws.public_column_details(PAGE, 2) == [f'https://example.edu.cn/d{i}.htm' for i in range(2)]

def test_cross_host_redirect_rejected(monkeypatch):
    monkeypatch.setattr(ws, 'download', lambda *a, **kw: ('https://other.edu.cn/list.htm', 'text/html', '<div class="list"><a href="/x">x</a></div>'))
    assert ws.public_column_details(PAGE) == []
    assert ws.public_article_links('https://example.edu.cn/detail.htm', expected_host='example.edu.cn') == {}

def test_detail_guard_and_global_four_limit(monkeypatch):
    monkeypatch.setattr(ws, 'public_column_details', lambda p, limit: [f'https://example.edu.cn/d{i}.htm' for i in range(limit)])
    calls = []

    def read(url, **kw):
        calls.append((url, kw))
        return {f'https://mp.weixin.qq.com/s/{i}': ('', '', '') for i in range(10)}
    monkeypatch.setattr(ws, 'public_article_links', read)
    links = ws.public_source_article_links([PAGE, PAGE])
    assert len(calls) == 4 and len(links) == 4
    assert all((kw == {'body_selector': '.body', 'expected_host': 'example.edu.cn'} for _, kw in calls))

def test_fixed_details_keep_previous_meaning(monkeypatch):
    calls = []
    monkeypatch.setattr(ws, 'public_article_links', lambda url, **kw: calls.append((url, kw)) or {'https://mp.weixin.qq.com/s/fixed': ('', '', '')})
    assert ws.public_source_article_links([{'url': 'https://example.edu.cn/detail.htm'}])
    assert calls == [('https://example.edu.cn/detail.htm', {'body_selector': None, 'expected_host': None})]
