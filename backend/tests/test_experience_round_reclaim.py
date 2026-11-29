import asyncio
import sqlite3

import httpx
import pytest
from fastapi import APIRouter, FastAPI

from baoyan.modules.information_search import experience_sessions as sessions
from baoyan.modules.information_search.api import SearchResponse, SearchBlock, Source


def response(platform, title):
    return SearchResponse(blocks=[SearchBlock(status='evidence', blocked_sources=[], points=[], sources=[
        Source(platform=platform, title=title, url=f'https://example.org/{platform}/{title}', read_status='readable')])])


def app_for(path, execute):
    app = FastAPI()
    router = APIRouter()
    sessions.install(router, path, lambda: 'alice', execute)
    app.include_router(router)
    return app


BODY = {'session_id': '00000000-0000-4000-8000-000000000001', 'query': 'interview'}


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['timeout', 'exception'])
async def test_one_source_failure_preserves_other_results(tmp_path, monkeypatch, failure):
    async def terms(*args): return 'interview'
    async def execute(payload, owner, **kwargs):
        platform = payload.sources[0]
        if platform == 'wechat':
            if failure == 'exception': raise OSError('offline')
            await asyncio.sleep(1)
        return response(platform, 'healthy')
    monkeypatch.setattr(sessions, 'search_terms', terms)
    monkeypatch.setattr(sessions, 'SOURCE_TIMEOUT_SECONDS', .02)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_for(tmp_path/'rounds.sqlite', execute)), base_url='http://test') as client:
        result = await client.post('/experience-round', json=BODY)
        assert result.status_code == 200
        assert {s['platform'] for s in result.json()['sources']} == {'official', 'zhihu', 'xiaohongshu'}
        assert result.json()['blocked_sources'] == ['wechat']
        assert (await client.get('/experience-sessions/'+BODY['session_id'])).json()['rounds'][0] == result.json()


@pytest.mark.asyncio
@pytest.mark.parametrize('old_failure', [False, True])
async def test_reclaimed_round_rejects_stale_progress_and_completion(tmp_path, monkeypatch, old_failure):
    entered = asyncio.Event()
    release = asyncio.Event()
    path = tmp_path/'rounds.sqlite'
    calls = 0
    async def terms(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await release.wait()
            if old_failure: raise OSError('old worker failed')
            return 'old'
        return 'new'
    async def execute(payload, owner, **kwargs):
        return response(payload.sources[0], payload.query)
    monkeypatch.setattr(sessions, 'search_terms', terms)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_for(path, execute)), base_url='http://test') as client:
        old = asyncio.create_task(client.post('/experience-round', json=BODY))
        await entered.wait()
        with sqlite3.connect(path) as db:
            db.execute('UPDATE experience_rounds SET started=0')
        latest = await client.post('/experience-round', json=BODY)
        assert latest.status_code == 200
        release.set()
        if old_failure:
            with pytest.raises(OSError): await old
        else:
            assert (await old).status_code == 409
        reopened = (await client.get('/experience-sessions/'+BODY['session_id'])).json()['rounds']
        assert reopened == [latest.json()]
        assert reopened[0]['search_query'] == 'new'
