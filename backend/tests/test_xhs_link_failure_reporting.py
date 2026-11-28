import pytest
from baoyan.modules.information_search import xhs_queue
from baoyan.modules.xiaohongshu.library import xhs_link_body
from baoyan.modules.xiaohongshu.connector import ConnectorError
from baoyan.modules.xiaohongshu.schemas import ResearchRequest
@pytest.mark.asyncio
@pytest.mark.parametrize("code",["LOGIN_REQUIRED","VERIFICATION_REQUIRED","UPSTREAM_TIMEOUT","UPSTREAM_RATE_LIMITED","CONNECTION_FAILED"])
async def test_worker_preserves_link_failure(monkeypatch,code):
 async def bad(*a,**k):raise ConnectorError(code,"safe")
 monkeypatch.setattr(xhs_link_body,"collect_link",bad)
 out=await xhs_queue.run_link_task("https://www.xiaohongshu.com/explore/"+"a"*24,ResearchRequest(mode="collect",keywords=["saved"]),owner="alice",store=None,on_progress=None)
 assert out.status=="failed" and out.error.code==code
def test_link_failure_saves_original_url_and_reports_code(tmp_path,monkeypatch):
 from fastapi import FastAPI
 from fastapi.testclient import TestClient
 from baoyan.modules.xiaohongshu.library.api import create_router
 from baoyan.modules.xiaohongshu.library.store import LibraryStore
 from baoyan.modules.xiaohongshu.store import TaskStore
 from baoyan.modules.information_search.xhs import XhsSearchUnavailable
 async def blocked(*a,**k):
  error=XhsSearchUnavailable("LOGIN_REQUIRED",[]);error.verified_title="verified platform title";raise error
 monkeypatch.setattr(xhs_link_body,"read_public_xhs",lambda url:None)
 store=LibraryStore(tmp_path/"library.sqlite3");tasks=TaskStore(tmp_path/"tasks.sqlite3")
 store.init()
 app=FastAPI();app.include_router(create_router(store,tasks,None,lambda:"alice",xhs_link_reader=blocked))
 with TestClient(app) as c:
  url="https://www.xiaohongshu.com/explore/"+"a"*24+"?xsec_source=pc_share"
  r=c.post("/web-api/information-library/links",json={"url":url})
  assert r.status_code==409,r.text
  assert r.json()["detail"]["code"]=="LOGIN_REQUIRED"
  identifier=r.json()["detail"]["saved_item_id"]
  assert store.get("alice",identifier).url==url
  assert store.get("alice",identifier).snapshot.title=="verified platform title"
  assert not store.get("alice",identifier).snapshot.text

def test_existing_complete_body_is_not_cleared_or_reread(tmp_path):
 from fastapi import FastAPI
 from fastapi.testclient import TestClient
 from baoyan.modules.xiaohongshu.library.api import create_router
 from baoyan.modules.xiaohongshu.library.organization import LinkInput,link_data
 from baoyan.modules.xiaohongshu.library.store import LibraryStore
 from baoyan.modules.xiaohongshu.store import TaskStore
 async def forbidden(*a,**k):raise AssertionError("complete body should not be collected again")
 store=LibraryStore(tmp_path/"library.sqlite3");store.init()
 tasks=TaskStore(tmp_path/"tasks.sqlite3")
 url="https://www.xiaohongshu.com/explore/"+"a"*24+"?xsec_source=pc_share"
 previous=store.capture("alice",link_data(LinkInput(url=url,title="own",text="already saved")))
 app=FastAPI();app.include_router(create_router(store,tasks,None,lambda:"alice",xhs_link_reader=forbidden))
 with TestClient(app) as c:
  r=c.post("/web-api/information-library/links",json={"url":url})
  assert r.status_code==200,r.text
  assert r.json()["id"]==str(previous.id)
  assert r.json()["snapshot"]["text"]=="already saved" and r.json()["url"]==url

@pytest.mark.parametrize('code',['VERIFICATION_REQUIRED','UPSTREAM_TIMEOUT','CONNECTION_FAILED','NOTE_ID_MISMATCH'])
def test_failed_worker_retains_only_matching_platform_title(monkeypatch,code):
 import asyncio
 async def fail(*a,**k):
  error=ConnectorError(code,'controlled');error.verified_title='same note platform title';raise error
 monkeypatch.setattr(xhs_link_body,'collect_link',fail)
 url='https://www.xiaohongshu.com/explore/'+'a'*24+'?xsec_source=pc_share'
 out=asyncio.run(xhs_queue.run_link_task(url,ResearchRequest(mode='collect',keywords=['saved']),owner='alice',store=None,on_progress=None))
 assert out.status=='failed' and out.error.code==code
 if code=='NOTE_ID_MISMATCH':assert not out.result.sources
 else:
  assert out.result.sources[0].title=='same note platform title'
  assert out.result.sources[0].source_url==url and not out.result.sources[0].detail_read

@pytest.mark.parametrize('code',['CONNECTION_FAILED','UPSTREAM_TIMEOUT','LOGIN_REQUIRED','VERIFICATION_REQUIRED','UPSTREAM_RATE_LIMITED','NOTE_NOT_FOUND','NOTE_ID_MISMATCH'])
@pytest.mark.parametrize('public_body',[True,False])
def test_public_same_link_fallback_only_for_transient_collector_failures(monkeypatch,code,public_body):
 import asyncio
 seen=[]
 error=ConnectorError(code,'controlled');error.verified_title='same note title'
 async def fail(*a,**k):raise error
 def public(url):
  seen.append(url)
  return (('verified public title','verified public body') if public_body else None),None
 monkeypatch.setattr(xhs_link_body,'read_xhs_link',fail)
 monkeypatch.setattr(xhs_link_body,'_public_page',public)
 url='https://www.xiaohongshu.com/explore/'+'a'*24+'?xsec_source=pc_share'
 transient=code in {'CONNECTION_FAILED','UPSTREAM_TIMEOUT'}
 if transient and public_body:
  assert asyncio.run(xhs_link_body.collect_link(url,owner='alice'))==('verified public title','verified public body')
 else:
  with pytest.raises(ConnectorError) as caught:asyncio.run(xhs_link_body.collect_link(url,owner='alice'))
  assert caught.value is error and caught.value.verified_title=='same note title'
 assert seen==([url] if transient else [])


@pytest.mark.asyncio
@pytest.mark.parametrize('short,code,private_title', [
    (False, 'CONNECTION_FAILED', ''),
    (False, 'UPSTREAM_TIMEOUT', '同篇采集器已核实标题'),
    (True, 'CONNECTION_FAILED', ''),
    (True, 'VERIFICATION_REQUIRED', ''),
    (True, 'NOTE_ID_MISMATCH', ''),
])
async def test_failed_worker_retains_verified_public_title(monkeypatch, short, code, private_title):
    original = 'https://www.xiaohongshu.com/explore/' + 'a' * 24
    pasted = 'https://xhslink.com/a/synthetic' if short else original + '?xsec_source=pc_share'
    verified_title = '同篇公开页核实标题'
    calls = []

    async def failed(url, **kwargs):
        calls.append(url)
        error = ConnectorError(code, 'fixture')
        if private_title:
            error.verified_title = private_title
        raise error

    def public_page(url):
        assert url == pasted
        return (verified_title, ''), original if short else None

    monkeypatch.setattr(xhs_link_body, 'read_xhs_link', failed)
    monkeypatch.setattr(xhs_link_body, '_public_page', public_page)
    outcome = await xhs_queue.run_link_task(
        pasted, ResearchRequest(mode='collect', keywords=['reference']),
        owner='alice', store=None, on_progress=None,
    )

    assert calls == [original if short else pasted]
    assert outcome.status == 'failed' and outcome.error.code == code
    if code == 'NOTE_ID_MISMATCH':
        assert outcome.result.sources == []
    else:
        source, = outcome.result.sources
        assert source.title == (private_title or verified_title)
        assert source.source_url == pasted
        assert not source.text and not source.detail_read


@pytest.mark.parametrize('short', [False, True])
def test_public_title_reopens_from_saved_bookmark_after_worker_failure(tmp_path, monkeypatch, short):
    import asyncio

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from baoyan.modules.official_notices import reader as public_reader
    from baoyan.modules.xiaohongshu.library.api import create_router
    from baoyan.modules.xiaohongshu.library.store import LibraryStore
    from baoyan.modules.xiaohongshu.store import TaskStore
    from baoyan.modules.xiaohongshu.worker import execute_task_async

    note = 'https://www.xiaohongshu.com/explore/' + 'a' * 24
    pasted = 'https://xhslink.com/a/synthetic' if short else note + '?xsec_source=pc_share'
    title = '同篇公开标题'
    owner = ['alice']
    library = LibraryStore(tmp_path / 'library.sqlite3')
    library.init()
    tasks = TaskStore(tmp_path / 'tasks.sqlite3')

    async def disconnected_collector(url, **kwargs):
        assert url == (note if short else pasted)
        raise ConnectorError('CONNECTION_FAILED', 'fixture')

    async def queued_read(identity, url, *, disconnected):
        workers = []

        def enqueue(task_id):
            workers.append(asyncio.create_task(execute_task_async(task_id, tasks)))

        try:
            return await xhs_queue.read_queued_xhs_link(tasks, enqueue, identity, url, disconnected=disconnected)
        finally:
            await asyncio.gather(*workers)

    def download(url, domains):
        from urllib.parse import urlsplit
        assert url == pasted
        host = urlsplit(url).hostname
        assert any(host == domain or host.endswith('.' + domain) for domain in domains)
        html = f'<link rel="canonical" href="{note}"><h1 id="detail-title">{title}</h1>'
        return note, 'text/html', html.encode('utf-8')

    monkeypatch.setattr(xhs_link_body, 'read_xhs_link', disconnected_collector)
    monkeypatch.setattr(public_reader, 'download', download)
    app = FastAPI()
    app.include_router(create_router(library, tasks, None, lambda: owner[0], xhs_link_reader=queued_read))
    base = '/web-api/information-library'
    with TestClient(app) as client:
        reply = client.post(base + '/links', json={'url': pasted})
        assert reply.status_code == 409
        detail = reply.json()['detail']
        assert detail['code'] == 'CONNECTION_FAILED'
        path = base + '/items/' + detail['saved_item_id']
        saved = client.get(path).json()
        assert saved['url'] == pasted
        assert saved['snapshot']['title'] == title
        assert not saved['snapshot']['text']
        owner[0] = 'bob'
        assert client.get(path).status_code == 404
