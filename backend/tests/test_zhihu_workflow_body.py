import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from baoyan.modules.information_search import api, experience_sessions, zhihu_body
from baoyan.modules.xiaohongshu.library import public_article_body
from test_search_workflow import Fixture, setup, body

ARTICLE = 'https://zhuanlan.zhihu.com/p/100'
ANSWER = 'https://www.zhihu.com/question/100/answer/200'
QUESTION = 'https://www.zhihu.com/question/100'
TEXT = '面试时先介绍一个真实参与过的研究项目，随后老师会问到研究设计和本人承担的任务。'


def block(*urls):
    return api.SearchBlock(status='no_evidence', blocked_sources=[], points=[], sources=[
        api.Source(platform='zhihu', title='线索', read_status='excerpt_only', url=url, excerpt='摘要不能当原文')
        for url in urls
    ])


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['login', 'collapsed', 'other_answer', 'redirect', 'excessive', 'error'])
async def test_invalid_body_keeps_link_only(monkeypatch, scenario):
    def download(url, domains):
        if scenario == 'error':
            raise OSError
        hidden = '<div class="SignFlowModal"></div>' if scenario == 'login' else ''
        aid = '201' if scenario == 'other_answer' else '200'
        more = '<button class="ContentItem-expandButton"></button>' if scenario == 'collapsed' else ''
        text = TEXT * (1500 if scenario == 'excessive' else 1)
        source = (f'<h1>标题</h1>{hidden}<div class="AnswerItem" data-answer-id="{aid}">{more}'
                  f'<div class="RichContent-inner">{text}</div></div>')
        return (ARTICLE if scenario == 'redirect' else url, 'text/html', source)
    monkeypatch.setattr(public_article_body.reader, 'download', download)
    result = block(ANSWER)
    await zhihu_body.read_candidates([result])
    assert result.status == 'no_evidence'
    assert result.sources[0].read_status == 'excerpt_only' and not result.sources[0].read_text


@pytest.mark.asyncio
async def test_verified_answers_and_unique_article_only(monkeypatch):
    calls = []

    def download(url, domains):
        calls.append(url)
        html = ('<h1>回答</h1><div class="AnswerItem" data-answer-id="200">'
                f'<div class="RichContent-inner">{TEXT}</div></div>') if url == ANSWER else (
                f'<article><h1>文章</h1><div class="Post-RichText">{TEXT}</div></article>')
        return url, 'text/html', html
    monkeypatch.setattr(public_article_body.reader, 'download', download)
    result = block(ARTICLE+'?utm_test=signed', ANSWER, QUESTION, ARTICLE, 'https://example.com/p/100')
    await zhihu_body.read_candidates([result])
    assert sorted(calls) == sorted([ARTICLE, ANSWER])
    assert result.status == 'evidence'
    assert [item.read_text for item in result.sources] == [TEXT, TEXT, '', '']
    assert result.sources[0].url == ARTICLE+'?utm_test=signed'


@pytest.mark.asyncio
async def test_workflow_consumes_verified_body_never_excerpt(tmp_path, monkeypatch):
    monkeypatch.delenv('BAOYAN_ZHIHU_EXPERIENCE_ZHIDA', raising=False)
    provider = SimpleNamespace(search=AsyncMock(return_value=[
        SimpleNamespace(title='线索', url=url, author='', excerpt='摘要不能当原文', created_at=None, edited_at=None)
        for url in (ARTICLE, ANSWER)
    ]))
    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', lambda **kwargs: provider)
    downloads = []

    def download(url, domains):
        downloads.append(url)
        html = (f'<article><h1>经验分享</h1><div class="Post-RichText">{TEXT}</div></article>'
                if url == ARTICLE else '<div class="SignFlowModal"></div>')
        return url, 'text/html', html
    monkeypatch.setattr(public_article_body.reader, 'download', download)
    fixture = Fixture()
    monkeypatch.setattr(experience_sessions, 'install',
                        lambda router, path, dep, execute, *a, **kw: setattr(fixture, 'execute', execute))
    api.create_router(tmp_path/'test.sqlite', None, lambda: 'alice')
    payload = api.InformationQuery(query='public interview', sources=['zhihu'])
    plain = await fixture.execute(payload, 'alice')
    assert not downloads and plain.blocks[0].status == 'no_evidence'
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question='只查知乎，分享一些面试经验'))).json()
    assert result['state'] == 'completed'
    assert result['zhihu_candidates'][0]['url'] == ANSWER
    assert [card['url'] for card in result['cards']] == [ARTICLE]
    assert result['answer_blocks'][0]['citations'][0]['url'] == ARTICLE
    assert '摘要不能当原文' not in str(fixture.calls)
    assert TEXT in str(fixture.calls)


@pytest.mark.asyncio
async def test_late_read_does_not_modify_state(monkeypatch):
    from threading import Event
    release, finished = Event(), Event()

    def slow_read(*args):
        try:
            release.wait(2)
            return '迟到的原文', TEXT
        finally:
            finished.set()

    monkeypatch.setattr(zhihu_body, '_READ_SECONDS', 0.05)
    monkeypatch.setattr(zhihu_body, 'read_public_article', slow_read)
    result = block(ANSWER)
    try:
        await asyncio.wait_for(zhihu_body.read_candidates([result]), 1)
        assert result.sources[0].read_status == 'excerpt_only'
    finally:
        release.set()
    assert await asyncio.to_thread(finished.wait, 2)
    assert not result.sources[0].read_text


def test_tied_zhihu_uses_provider_order_without_moving_other_channels():
    def doc(name, platform='zhihu', goal='a'):
        return {'doc_id': name, 'platform': platform, 'goal_id': goal}

    first, second, priority, other = doc('z'), doc('a'), doc('m'), doc('c', goal='b')
    school = doc('b', 'official')
    approved = [(priority, 1), (second, 2), (school, 2), (other, 2), (first, 2)]
    zhihu_body.order_equal_zhihu(approved, [first, other, second, priority, school],
                                 lambda pair: (pair[1], pair[0]['doc_id']))
    assert [pair[0] for pair in approved] == [priority, first, school, other, second]
