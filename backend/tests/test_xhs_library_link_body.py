import asyncio
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu.connector import ConnectorError, XiaohongshuClient
from baoyan.modules.xiaohongshu.library import xhs_link_body as reader

NOTE = "1234567890abcdef12345678"
OTHER = "0123456789abcdef01234567"
URL = "https://www.xiaohongshu.com/explore/" + NOTE


def read(url):
    return asyncio.run(reader.read_xhs_link(url))


@pytest.fixture
def upstream(monkeypatch):
    calls = []
    async def enter(client):
        return client
    async def request(client, name, args):
        calls.append((name, args))
        result = responses[name]
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(structured_content=result)

    responses = {
        "get_feed_detail": {"data": {"note": {"noteId": NOTE, "title": "title", "desc": "exact body"}}},
        "search_feeds": {"feeds": [{"id": note, "noteCard": {}, "xsecToken": "from-search"} for note in (OTHER, NOTE)]},
    }
    monkeypatch.setattr(XiaohongshuClient, "__aenter__", enter)
    monkeypatch.setattr(XiaohongshuClient, "_request", request)
    return calls, responses


def test_share_reads_only_requested_note_and_uses_decoded_original_token(upstream):
    calls, responses = upstream
    responses["get_feed_detail"]["data"]["note"]["desc"] = "body abc+/="
    assert read(URL + "?xsec_source=pc_share&xsec_token=abc%2B%2F%3D") == ("title", "body [redacted]")
    assert calls == [("get_feed_detail", {"feed_id": NOTE, "xsec_token": "abc+/=", "load_all_comments": False})]


def test_canonical_link_searches_for_exact_id(upstream):
    calls, _ = upstream
    assert read(URL) == ("title", "exact body")
    assert [name for name, _ in calls] == ["search_feeds", "get_feed_detail"]
    assert calls[0][1]["keyword"] == NOTE
    assert calls[1][1]["feed_id"] == NOTE


def test_bookmarked_note_uses_the_authenticated_personal_session(monkeypatch):
    from contextlib import asynccontextmanager

    owners = []
    class PersonalClient:
        async def read_shared_note(self, note_id, token):
            assert note_id == NOTE and token == "shared-token"
            return {"note_id": NOTE, "title": "personal note", "text": "owner body", "text_truncated": False}

    @asynccontextmanager
    async def lease(owner):
        owners.append(owner)
        yield PersonalClient()

    monkeypatch.setenv("XHS_SESSION_SOCKET", "/synthetic/sessions.sock")
    monkeypatch.setattr(reader, "owner_client", lease)
    monkeypatch.setattr(reader, "isolated_demo_owner", lambda: "different-legacy-owner")
    assert asyncio.run(reader.read_xhs_link(URL + "?xsec_token=shared-token", owner="alice")) == ("personal note", "owner body")
    assert owners == ["alice"]


def test_no_match_never_reads_similar_note(upstream):
    calls, responses = upstream
    responses["search_feeds"]["feeds"].pop()
    assert read(URL) is None
    assert [name for name, _ in calls] == ["search_feeds"]


@pytest.mark.parametrize("detail", [
    {"data": {"note": {"noteId": OTHER, "desc": "wrong body"}}},
    {"data": {"note": {"noteId": NOTE, "desc": " "}}},
    {"data": {"note": {"noteId": NOTE, "desc": "x" * 16001}}},
    ConnectorError("VERIFICATION_REQUIRED", "verification"),
])
def test_invalid_and_unavailable_details_keep_existing_snapshot(upstream, detail):
    _, responses = upstream
    responses["get_feed_detail"] = detail
    if isinstance(detail, ConnectorError) or detail['data']['note']['noteId'] != NOTE:
        with pytest.raises(ConnectorError):
            read(URL + "?xsec_token=demo")
    else:
        assert read(URL + "?xsec_token=demo") is None


@pytest.mark.parametrize("url", [URL.replace("www.", "fake."), URL.replace(NOTE, "invalid"), URL+"?xsec_token=x&xsec_token=y"])
def test_invalid_share_does_not_contact_collector(upstream, url):
    assert read(url) is None
    assert not upstream[0]


def test_timeout_stops_collector(monkeypatch, upstream):
    async def wait(*args):
        await asyncio.sleep(3)
    monkeypatch.setattr(XiaohongshuClient, "_request", wait)
    monkeypatch.setattr(reader, "DEADLINE_SECONDS", 0.01)
    with pytest.raises(ConnectorError, match="超时"):
        read(URL + "?xsec_token=demo")

@pytest.mark.parametrize("final,html", [
    (URL.replace(NOTE, OTHER), '<div id="detail-desc">wrong note</div>'),
    (URL, '<title>安全验证</title><div id="detail-desc">gate</div>'),
    (URL, '<div id="detail-desc">preview… 展开全文</div>'),
    (URL, f'<meta property="og:url" content="/explore/{OTHER}"><div id="detail-desc">wrong</div>'),
    (URL, f'<section data-note-id="{OTHER}"><div id="detail-desc">wrong</div></section>'),
    (URL, '<div id="detail-desc">first</div><div id="detail-desc">second</div>'),
    (URL, '<div hidden><div id="detail-desc">old body</div></div>'),
    (URL, f'<link rel="canonical" href="/explore/{OTHER}"><div id="detail-desc">wrong</div>'),
])
def test_static_rejects_mismatch_gate_and_truncated(monkeypatch, final, html):
    from baoyan.modules.official_notices import reader as public
    monkeypatch.setattr(public, "download", lambda *_: (final, "text/html", html))
    assert reader.read_public_xhs(URL) is None


def test_short_share_validates_redirect_and_uses_authorized_collector_only(monkeypatch):
    from baoyan.modules.official_notices import reader as public
    resolved = URL + "?xsec_token=abc%2B"
    short = "https://xhslink.com/a/demo"
    monkeypatch.setattr(public, "download", lambda *_: (resolved, "text/html", "<main/>"))
    calls = []
    async def detail(url, *, owner=None, recovery_hint=None):
        calls.append(url)
        return "heading", "complete"
    monkeypatch.setattr(reader, "read_xhs_link", detail)
    assert reader.read_public_xhs(short) is None
    assert not calls
    assert asyncio.run(reader.collect_link(short)) == ("heading", "complete")
    assert calls == [resolved]


def test_static_short_share_reads_only_note_body(monkeypatch):
    from baoyan.modules.official_notices import reader as public
    monkeypatch.setattr(public, "download", lambda *_: (URL, "text/html", '<nav>skip</nav><h1 id="detail-title">title</h1><div id="detail-desc">complete</div>'))
    assert reader.read_public_xhs("https://xhslink.com/a/demo") == ("title", "complete")


def test_exact_search_card_survives_blocked_detail(upstream):
    calls, responses = upstream
    responses["search_feeds"]["feeds"][1]["noteCard"]["displayTitle"] = "verified platform card"
    responses["get_feed_detail"] = ConnectorError("VERIFICATION_REQUIRED", "verification")
    with pytest.raises(ConnectorError) as error:
        read(URL)
    assert error.value.code == "VERIFICATION_REQUIRED"
    assert error.value.verified_title == "verified platform card"
    assert [name for name, _ in calls] == ["search_feeds", "get_feed_detail"]
    with pytest.raises(ConnectorError):
        read(URL + "?xsec_token=provided")


def test_static_title_only_requires_matching_platform_page(monkeypatch):
    from baoyan.modules.official_notices import reader as public
    title = '<h1 id="detail-title">platform heading</h1>'
    for identity, expected in (
        ("", None),
        (f'<link rel="canonical" href="/explore/{NOTE}">', ("platform heading", "")),
        (f'<link rel="canonical" href="/explore/{OTHER}">', None),
    ):
        monkeypatch.setattr(public, "download", lambda *_: (URL, "text/html", identity + title))
        assert reader.read_public_xhs(URL) == expected


def test_xhs_title_only_persists_without_body_and_upgrades_same_item(tmp_path):
    from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data, with_xhs_read
    from baoyan.modules.xiaohongshu.library.store import LibraryStore, XHS_TITLE_ONLY

    store = LibraryStore(tmp_path / "bookmarks.db")
    store.init()
    url = "https://www.xiaohongshu.com/explore/1234567890abcdef12345678"
    original = link_data(LinkInput(url=url, title="user title"))
    initial = store.capture("alice", original)
    candidate = with_xhs_read(original, ("platform title", ""))
    saved = store.capture("alice", candidate, fill_missing=True, expected_revision=0)
    reopened = store.by_key("alice", original.key)
    assert saved.id == initial.id == reopened.id
    assert reopened.snapshot.title == "platform title" and reopened.snapshot.url == url
    assert reopened.snapshot.warnings == [XHS_TITLE_ONLY]
    assert not reopened.snapshot.text and store.by_key("bob", original.key) is None
    from baoyan.modules.information_search.topic import saved_pages

    assert not list(saved_pages(store, "alice", "platform", ("xiaohongshu",)))


    full = with_xhs_read(original, ("platform title", "verified complete text"))
    complete = store.capture("alice", full, fill_missing=True, expected_revision=reopened.revision)
    assert complete.id == initial.id and complete.snapshot.text == "verified complete text"
    assert XHS_TITLE_ONLY not in complete.snapshot.warnings


@pytest.mark.parametrize("archive", [False, True])
def test_automatic_title_does_not_discard_an_inflight_complete_body(tmp_path, monkeypatch, archive):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from baoyan.modules.xiaohongshu.library import service
    from baoyan.modules.xiaohongshu.library.api import create_router
    from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data
    from baoyan.modules.xiaohongshu.library.store import LibraryStore

    store = LibraryStore(tmp_path / "bookmarks.db")
    store.init()
    previous = store.capture("alice", link_data(LinkInput(url=URL)))
    started, release = Event(), Event()
    reads = []
    monkeypatch.setattr(service, "owned_note_snapshot", lambda *_: None)

    async def fetch(_owner, url, **_kwargs):
        reads.append("detail" if "xsec_token" in url else "title")
        if "xsec_token" in url:
            started.set()
            assert await asyncio.to_thread(release.wait, 10)
            return "platform body title", "complete platform body"
        return "platform candidate", ""

    app = FastAPI()
    app.include_router(create_router(store, None, None, lambda: "alice", xhs_link_reader=fetch))
    base = "/web-api/information-library"
    detail = base + "/items/" + str(previous.id)
    with TestClient(app) as client, ThreadPoolExecutor() as pool:
        pending = pool.submit(client.post, base + "/links", json={"url": URL + "?xsec_token=synthetic"})
        try:
            assert started.wait(10)
            title_only = client.post(base + "/links", json={"url": URL})
            assert title_only.status_code == 200
            updated = title_only.json()
            assert updated["id"] == str(previous.id) and updated["snapshot"]["title"] == "platform candidate"
            assert not updated["snapshot"]["text"]
            if archive:
                edited = client.patch(detail, json={"expected_revision": updated["revision"],
                    "tags": ["private tag"], "note": "private note", "active": False})
                assert edited.status_code == 200
        finally:
            release.set()
        response = pending.result(timeout=10)
        reopened = client.get(detail).json()
        if not archive and response.status_code == 200:
            repeated = client.post(base + "/links", json={"url": URL})
            assert repeated.status_code == 200 and repeated.json() == reopened
    assert reads == ["detail", "title"]
    if archive:
        assert response.status_code == 409
        assert reopened == edited.json() and not reopened["snapshot"]["text"]
    else:
        assert response.status_code == 200, response.text
        assert reopened == response.json()
        assert reopened["id"] == str(previous.id)
        assert reopened["snapshot"]["text"] == "complete platform body"


def test_missing_token_search_uses_owner_hint_and_exact_note(monkeypatch, upstream):
    calls, responses = upstream
    result = asyncio.run(reader.read_xhs_link(URL, owner='alice', recovery_hint=lambda note: 'verified platform title'))
    assert result == ('title', 'exact body')
    assert calls[0][0] == 'search_feeds'
    assert calls[0][1]['keyword'] == 'verified platform title'
    assert calls[-1][1]['feed_id'] == NOTE


def test_hint_uses_only_same_owner_verified_snapshot(tmp_path):
    import json, sqlite3
    from types import SimpleNamespace
    from baoyan.modules.xiaohongshu.library.service import owned_note_search_hint
    tasks = SimpleNamespace(path=tmp_path/'tasks.sqlite3')
    with sqlite3.connect(tasks.path) as db:
        db.executescript('CREATE TABLE research_tasks(id,owner_id,request_json,result_json,created_at); CREATE TABLE research_evidence_tasks(task_id);')
    with sqlite3.connect(tmp_path/'information-library.sqlite3') as db:
        db.execute('CREATE TABLE information_items(owner,source_key,snapshot)')
        for owner,note,title,warnings in [('alice',NOTE,'verified title',['小红书平台标题，正文未读取']),('bob',NOTE,'private renamed title',[]),('alice',OTHER,'other note',['小红书平台标题，正文未读取'])]:
            db.execute('INSERT INTO information_items VALUES(?,?,?)',(owner,'xhs:'+note,json.dumps({'title':title,'warnings':warnings})))
    assert owned_note_search_hint(tasks,'alice',NOTE)=='verified title'
    assert owned_note_search_hint(tasks,'bob',NOTE)==''
    assert owned_note_search_hint(tasks,'carol',NOTE)==''


@pytest.mark.parametrize("case, calls, expected", [
    ("success", ["get_feed_detail", "check_login_status", "search_feeds", "get_feed_detail"], ("detail title", "full body")),
    ("own_hint", ["get_feed_detail", "check_login_status", "search_feeds", "get_feed_detail"], ("detail title", "full body")),
    ("second_blocked", ["get_feed_detail", "check_login_status", "search_feeds", "get_feed_detail"], "VERIFICATION_REQUIRED"),
    ("unchanged", ["get_feed_detail", "check_login_status", "search_feeds"], "NOTE_SHARE_EXPIRED"),
    ("wrong_result", ["get_feed_detail", "check_login_status", "search_feeds"], "NOTE_SHARE_EXPIRED"),
    ("wrong_owner", [], None),
    ("wrong_owner_no_token", [], None),
    ("shared", ["get_feed_detail"], "NOTE_SHARE_EXPIRED"),
    ("logout", ["get_feed_detail", "check_login_status"], "NOTE_SHARE_EXPIRED"),
    ("deleted", ["get_feed_detail"], "NOTE_NOT_FOUND"),
    ("verification", ["get_feed_detail"], "VERIFICATION_REQUIRED"),
    ("ambiguous", ["get_feed_detail"], "NOTE_UNAVAILABLE"),
])
def test_expired_share_can_only_refresh_once_in_current_owners_isolated_session(monkeypatch, case, calls, expected):
    endpoint = "http://127.0.0.1:18189/mcp"
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", "alice")
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", endpoint)
    monkeypatch.setenv("XHS_MCP_URL", "http://127.0.0.1:18060/mcp" if case == "shared" else endpoint)
    seen = []
    instances = []

    async def enter(client):
        instances.append(client)
        return client

    async def request(client, name, args):
        assert instances == [client]
        seen.append(name)
        if name == "check_login_status":
            text = "❌ 未登录" if case == "logout" else "✅ 已登录"
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)])
        if name == "search_feeds":
            assert args["keyword"] == ("保研 夏令营 面试经验" if case == "own_hint" else NOTE)
            return SimpleNamespace(structured_content={"feeds": [
                {"id": OTHER if case == "wrong_result" else NOTE,
                 "noteCard": {"displayTitle": "search title"},
                 "xsecToken": "old" if case == "unchanged" else "updated"},
            ]})
        assert args["feed_id"] == NOTE
        if args["xsec_token"] == "old":
            signals = {"deleted": "NOTE_NOT_FOUND", "verification": "VERIFICATION_REQUIRED",
                       "ambiguous": "NOTE_UNAVAILABLE"}
            raise ConnectorError(signals.get(case, "NOTE_SHARE_EXPIRED"), "upstream")
        assert args["xsec_token"] == "updated"
        if case == "second_blocked":
            raise ConnectorError("VERIFICATION_REQUIRED", "upstream")
        return SimpleNamespace(structured_content={"data": {
            "note": {"noteId": NOTE, "title": "detail title", "desc": "full body"},
        }})

    monkeypatch.setattr(XiaohongshuClient, "__aenter__", enter)
    monkeypatch.setattr(XiaohongshuClient, "_request", request)
    link = URL if case == "wrong_owner_no_token" else URL + "?xsec_token=old"
    def hint(note_id, *, expired=False):
        assert note_id == NOTE and case == "own_hint" and expired
        return "保研 夏令营 面试经验"

    owner = "bob" if case.startswith("wrong_owner") else "alice"
    async def read_link():
        return await reader.read_xhs_link(link, owner=owner, recovery_hint=hint if case == "own_hint" else None)

    if isinstance(expected, str):
        with pytest.raises(ConnectorError) as failure:
            asyncio.run(read_link())
        assert failure.value.code == expected
        title = "search title" if case in {"unchanged", "second_blocked"} else ""
        assert getattr(failure.value, "verified_title", "") == title
    else:
        assert asyncio.run(read_link()) == expected
    if case.startswith("wrong_owner"):
        assert not instances
    assert seen == calls


def test_recovery_hint_uses_only_same_owner_exact_note_and_original_collection_keyword(tmp_path):
    from baoyan.modules.xiaohongshu.library.service import owned_note_search_hint
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord
    from baoyan.modules.xiaohongshu.store import TaskStore

    store = TaskStore(tmp_path / "tasks.sqlite3")

    def remember(owner, keywords, note_id, *, internal=False):
        task, _ = store.create(ResearchRequest(mode="collect", keywords=keywords), owner, evidence_only=internal)
        assert store.claim(task.id)
        source = SourceRecord(note_id=note_id, title="card title",
                              source_url=URL.replace(NOTE, note_id), fetched_at="2026-11-24T00:00:00Z")
        store.finish(task.id, "succeeded", ResearchResult(sources=[source]))

    remember("alice", ["保研    夏令营 面试经验"], NOTE)
    remember("alice", ["irrelevant"], OTHER)
    remember("alice", ["mixed first", "mixed second"], NOTE)
    remember("alice", ["internal"], NOTE, internal=True)
    remember("bob", ["other account"], NOTE)
    assert owned_note_search_hint(store, "alice", NOTE, expired=True) == "保研 夏令营 面试经验"
    assert owned_note_search_hint(store, "bob", NOTE, expired=True) == "other account"
    assert owned_note_search_hint(store, "carol", NOTE, expired=True) == ""

@pytest.mark.parametrize('failure', ['NOTE_SHARE_EXPIRED', 'VERIFICATION_REQUIRED', 'NOTE_NOT_FOUND'])
def test_expired_recovery_uses_personal_owner_lease(monkeypatch, failure):
    from contextlib import asynccontextmanager
    events = []
    class Personal:
        async def read_shared_note(self, note, token):
            events.append(('initial', note))
            raise ConnectorError(failure, 'controlled')
        async def check_login(self):
            events.append(('login',))
            return {'status':'logged_in'}
        async def search(self, args):
            events.append(('search', args.keyword))
            return {'notes':[{'note_id':NOTE,'title':'same note','note_ref':'new-ref'}]}
        def is_fresh_note_reference(self, ref, note, old):
            return ref == 'new-ref' and note == NOTE and old == 'old'
        async def read_note(self, args):
            events.append(('read', args.note_ref))
            return {'note_id':NOTE,'title':'verified title','text':'verified body','text_truncated':False}
    @asynccontextmanager
    async def lease(owner):
        assert owner == 'alice'
        yield Personal()
    monkeypatch.setenv('XHS_SESSION_SOCKET','/synthetic/personal.sock')
    monkeypatch.setattr(reader,'owner_client',lease)
    def hint(note_id, *, expired=False):
        assert note_id == NOTE and expired
        return 'own prior query'

    async def read_link():
        return await reader.read_xhs_link(URL + '?xsec_token=old', owner='alice', recovery_hint=hint)

    if failure == 'NOTE_SHARE_EXPIRED':
        assert asyncio.run(read_link()) == ('verified title','verified body')
        assert events == [('initial',NOTE),('login',),('search','own prior query'),('read','new-ref')]
    else:
        with pytest.raises(ConnectorError) as blocked:
            asyncio.run(read_link())
        assert blocked.value.code == failure
        assert events == [('initial',NOTE)]

@pytest.mark.parametrize("platform_signal, expected_error", [
    ("获取Feed详情失败: 分享链接已过期", None),
    ("获取Feed详情失败: 笔记不可访问: 已失效", "NOTE_UNAVAILABLE"),
])
def test_saved_share_refresh_classifies_platform_signal_in_the_real_queue(tmp_path, monkeypatch, platform_signal, expected_error):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from baoyan.modules.information_search.xhs_queue import read_queued_xhs_link
    from baoyan.modules.xiaohongshu.library.api import create_router
    from baoyan.modules.xiaohongshu.library.store import LibraryStore
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord
    from baoyan.modules.xiaohongshu.store import TaskStore
    from baoyan.modules.xiaohongshu.worker import execute_task_async

    endpoint = "http://127.0.0.1:18189/mcp"
    monkeypatch.delenv("XHS_SESSION_SOCKET", raising=False)
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", "alice")
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", endpoint)
    monkeypatch.setenv("XHS_MCP_URL", endpoint)
    monkeypatch.setattr(reader, "read_public_xhs", lambda url: None)
    calls = []

    async def call_tool(name, args, **kwargs):
        calls.append(name)
        if name == "check_login_status":
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="✅ 已登录")])
        if name == "search_feeds":
            assert args["keyword"] == "本人旧关键词"
            return SimpleNamespace(structured_content={"feeds": [
                {"id": OTHER, "noteCard": {"displayTitle": "same title"}, "xsecToken": "other-note"},
                {"id": NOTE, "noteCard": {"displayTitle": "same title"}, "xsecToken": "fresh-token"},
            ]})
        assert name == "get_feed_detail" and args["feed_id"] == NOTE
        if args["xsec_token"] == "original-token":
            return SimpleNamespace(is_error=True, content=[SimpleNamespace(type="text", text=platform_signal)])
        assert args["xsec_token"] == "fresh-token"
        return SimpleNamespace(structured_content={"data": {
            "note": {"noteId": NOTE, "title": "fresh title", "desc": "same-note full body"},
        }})

    async def enter(client):
        client._session = SimpleNamespace(call_tool=call_tool)
        return client

    monkeypatch.setattr(XiaohongshuClient, "__aenter__", enter)
    tasks = TaskStore(tmp_path / "tasks.sqlite3")
    previous, _ = tasks.create(ResearchRequest(mode="collect", keywords=["本人旧关键词"]), "alice")
    assert tasks.claim(previous.id)
    source = SourceRecord(note_id=NOTE, title="historical title", source_url=URL, fetched_at="2026-11-24T00:00:00Z")
    tasks.finish(previous.id, "succeeded", ResearchResult(sources=[source]))
    library = LibraryStore(tmp_path / "information-library.sqlite3")
    library.init()
    owner = ["alice"]

    async def queued_read(identity, url, *, disconnected):
        workers = []
        def enqueue(task_id):
            workers.append(asyncio.create_task(execute_task_async(task_id, tasks)))
        try:
            return await read_queued_xhs_link(tasks, enqueue, identity, url, disconnected=disconnected)
        finally:
            await asyncio.gather(*workers)

    app = FastAPI()
    app.include_router(create_router(library, tasks, None, lambda: owner[0], xhs_link_reader=queued_read))
    base = "/web-api/information-library"
    pasted = URL + "?xsec_token=original-token"
    with TestClient(app) as client:
        response = client.post(base + "/links", json={"url": pasted})
        if expected_error:
            assert response.status_code == 409 and response.json()["detail"]["code"] == expected_error
            identifier = response.json()["detail"]["saved_item_id"]
            assert calls == ["get_feed_detail"]
        else:
            assert response.status_code == 200
            identifier = response.json()["id"]
            assert calls == ["get_feed_detail", "check_login_status", "search_feeds", "get_feed_detail"]
        item_path = base + "/items/" + identifier
        saved = client.get(item_path).json()
        assert saved["url"] == pasted
        assert saved["snapshot"]["text"] == ("" if expected_error else "same-note full body")
        owner[0] = "bob"
        assert client.get(item_path).status_code == 404
