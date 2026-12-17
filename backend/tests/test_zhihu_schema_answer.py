from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from baoyan.modules.information_search import api, experience_sessions, zhihu_body
from baoyan.modules.xiaohongshu.library import public_article_body
from test_search_workflow import Fixture, body, setup
from test_zhihu_workflow_body import ANSWER, TEXT, block


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['readable', 'hidden', 'locked', 'collapsed', 'wrong', 'comment', 'duplicate', 'title'])
async def test_schema_answer_only_with_verified_body(monkeypatch, mode):
    url = ANSWER + '1' if mode == 'wrong' else ANSWER
    hidden = ' hidden' if mode == 'hidden' else ''
    preview = ' RichText--preview' if mode == 'collapsed' else ''
    body = f'<div itemprop="text" class="RichText{preview}"{hidden}>{TEXT}</div>'
    if mode == 'locked':
        body += '<div class="SignFlowModal"></div>'
    if mode == 'comment':
        body = f'<div itemscope itemtype="https://schema.org/Comment">{body}</div>'
    if mode == 'duplicate':
        body *= 2
    if mode == 'title':
        body = ''
    html = (f'<h1>{TEXT}标题</h1><article itemscope itemtype="https://schema.org/Answer">'
            f'<link itemprop="url" href="{url}">{body}</article>')
    monkeypatch.setattr(public_article_body.reader, 'download', lambda target, domains: (target, 'text/html', html))
    result = block(ANSWER)
    await zhihu_body.read_candidates([result])
    source, = result.sources
    if mode == 'readable':
        assert source.read_text == TEXT and source.read_status == 'readable'
    else:
        assert source.read_status == 'excerpt_only' and not source.read_text


@pytest.mark.asyncio
async def test_schema_answer_cited_only_after_verified_read(tmp_path, monkeypatch):
    monkeypatch.delenv('BAOYAN_ZHIHU_EXPERIENCE_ZHIDA', raising=False)
    hits = [SimpleNamespace(title='候选面经', url=ANSWER, author='', excerpt='候选摘要没有读到',
                            created_at=None, edited_at=None)]
    provider = SimpleNamespace(search=AsyncMock(return_value=hits))
    monkeypatch.setattr(api.ZhihuSearch, 'from_environment', lambda **kwargs: provider)
    html = (f'<h1>面试经验</h1><article itemscope itemtype="https://schema.org/Answer">'
            f'<link itemprop="url" href="{ANSWER}"><div class="RichText" itemprop="text">{TEXT}</div></article>')
    monkeypatch.setattr(public_article_body.reader, 'download', lambda target, domains: (target, 'text/html', html))
    fixture = Fixture()
    monkeypatch.setattr(experience_sessions, 'install',
                        lambda router, path, dep, execute, *a, **kw: setattr(fixture, 'execute', execute))
    api.create_router(tmp_path/'test.sqlite', None, lambda: 'alice')
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = (await client.post('/w/workflow/turns', json=body(question='只查知乎，分享一些面试经验'))).json()
    assert result['state'] == 'completed' and not result['zhihu_candidates']
    assert result['answer_blocks'][0]['citations'][0]['url'] == ANSWER
    assert TEXT in str(fixture.calls) and '候选摘要没有读到' not in str(fixture.calls)
