"""A missing Zhihu connector can still supply public links in research turns."""
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api, workflow_api, zhihu_body
from baoyan.modules.information_search.official import WORKFLOW_READ_ALL
from baoyan.modules.zhihu.connector import ZhihuSearchError
from baoyan.web_sources import NativeWeb


URL = 'https://www.zhihu.com/question/120/answer/981'
TOPIC = '同济大学 2027年推免面试'


@pytest.fixture
def public_index(monkeypatch):
    monkeypatch.delenv('MODEL_API_KEY', raising=False)
    monkeypatch.delenv('ZHIHU_ACCESS_SECRET', raising=False)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline')
    search = AsyncMock(return_value=[
        dict(url=URL+'?utm=private',title='同济大学推免面试',snippet='2027年。索引内容不应作为答案'),
        dict(url=URL,title='同济大学2027年推免重复结果'),
        dict(url='https://www.zhihu.com/people/4',title=TOPIC),
        dict(url='https://www.zhihu.com.invalid/question/4',title=TOPIC),
        dict(url='https://www.zhihu.com/question/2',title='同济大学2026年推免面试'),
        dict(url='https://www.zhihu.com/question/3',title='东南大学2027年推免面试'),
        dict(url='https://www.zhihu.com/question/4',title='同济大学2027年运动会'),
        dict(url='https://zhuanlan.zhihu.com/p/123',title='同济2027年保研经历'),
    ])
    monkeypatch.setattr(NativeWeb,'search',search)
    monkeypatch.setattr(zhihu_body,'read_candidates',AsyncMock(side_effect=AssertionError('no private or public reads')))
    return search


def install(tmp_path,monkeypatch):
    actual = workflow_api.install
    saved = []
    def capture(*args,**kwargs):
        workflow = actual(*args,**kwargs)
        saved.append(workflow.execute)
        return workflow
    monkeypatch.setattr(workflow_api,'install',capture)
    app = FastAPI()
    app.include_router(api.create_router(tmp_path/'messages.db',None,lambda:'test',collection_enabled=False))
    return app,saved[0]


@pytest.mark.asyncio
async def test_fallback_only_for_research_without_connector(public_index,tmp_path,monkeypatch):
    app,execute = install(tmp_path,monkeypatch)
    with TestClient(app) as client:
        flags = client.get('/web-api/information-search/platform-capabilities').json()
        assert flags['zhihu_public_links'] and not flags['zhihu_search_configured']
    query=api.InformationQuery(query=TOPIC+' 13812345678',sources=['zhihu'])
    normal=await execute(query,'test',authoritative=True)
    assert normal.blocks[0].unavailable_reasons=={'zhihu':'not_configured'}
    public_index.assert_not_awaited()
    token=WORKFLOW_READ_ALL.set(True)
    try:
        await execute(query,'test')
        public_index.assert_not_awaited()
        result=await execute(query,'test',authoritative=True)
    finally:
        WORKFLOW_READ_ALL.reset(token)
    public_index.assert_awaited_once_with(TOPIC+' site:zhihu.com')
    block=result.blocks[0]
    assert not block.points and not block.blocked_sources
    assert {s.url for s in block.sources}=={URL,'https://zhuanlan.zhihu.com/p/123'}
    assert all(s.read_status=='excerpt_only' and not s.read_text and not s.excerpt for s in block.sources)
    assert 'private' not in result.model_dump_json() and '索引内容' not in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize('query',['https://www.zhihu.com/question/1','site:other.cn 2027 推免','13812345678'])
async def test_public_search_rejects_routing_tokens_and_empty_terms(public_index,query):
    assert not await zhihu_body.public_links(query)
    public_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_configured_connector_errors_dont_trigger_public_search(public_index,tmp_path,monkeypatch):
    monkeypatch.setenv('ZHIHU_ACCESS_SECRET','fixture')
    monkeypatch.setattr(api,'zhihu_sources',AsyncMock(side_effect=ZhihuSearchError('ZHIHU_FREE_QUOTA_UNAVAILABLE')))
    reader=AsyncMock()
    monkeypatch.setattr(zhihu_body,'read_candidates',reader)
    app,execute=install(tmp_path,monkeypatch)
    query=api.InformationQuery(query=TOPIC,sources=['zhihu'])
    token=WORKFLOW_READ_ALL.set(True)
    try:
        reply=await execute(query,'test',authoritative=True)
    finally:
        WORKFLOW_READ_ALL.reset(token)
    assert reply.blocks[0].unavailable_reasons=={'zhihu':'quota_unavailable'}
    reader.assert_awaited_once()
    public_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_provider_no_fallback(public_index,tmp_path,monkeypatch):
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    app,execute=install(tmp_path,monkeypatch)
    token=WORKFLOW_READ_ALL.set(True)
    try:
        result=await execute(api.InformationQuery(query=TOPIC,sources=['zhihu']),'test',authoritative=True)
    finally:
        WORKFLOW_READ_ALL.reset(token)
    assert result.blocks[0].unavailable_reasons=={'zhihu':'not_configured'}
    public_index.assert_not_awaited()
