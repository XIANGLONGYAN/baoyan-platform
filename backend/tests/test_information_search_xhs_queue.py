import asyncio
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from threading import Event
import time

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search.api import build_block
from baoyan.modules.information_search import xhs_queue as queue
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.schemas import ExecutionOutcome, ResearchRequest, ResearchResult, SourceRecord
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import MAX_ACTIVE_TOTAL, TaskStore
from baoyan.modules.xiaohongshu.worker import execute_task, execute_task_async


COLLECT = ResearchRequest(mode="collect", keywords=["合成面经"])
KEY = "synthetic-api-key-for-offline-tests-only"


@pytest.mark.parametrize(('code', 'reason'), [
    ('CONNECTION_FAILED', 'connection_failed'),
    ('LOGIN_REQUIRED', 'login_required'),
])
async def test_collector_transport_and_login_are_distinct(code, reason):
    async def unavailable(owner, query):
        raise XhsSearchUnavailable(code, [])

    block = await build_block('owner', unavailable, '推免', None, ['xiaohongshu'])
    assert block.unavailable_reasons == {'xiaohongshu': reason}
    assert block.blocked_sources == ['xiaohongshu']


def admit(database, owner):
    try:
        return queue._submit(TaskStore(database), owner, "合成面经").id
    except XhsSearchUnavailable as error:
        return error.code


def test_independent_api_processes_share_owner_and_global_capacity(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    ordinary, _ = store.create(COLLECT, "alice")
    with ProcessPoolExecutor(max_workers=4) as processes:
        same_owner = list(processes.map(admit, [store.path] * 4, ["alice"] * 4))
        assert same_owner.count("TASK_LIMIT_REACHED") == 3
        independent = list(processes.map(admit, [store.path] * 22, map(str, range(22))))
        assert independent.count("TASK_LIMIT_REACHED") == 22 - (MAX_ACTIVE_TOTAL - 2)
    assert len(store.queued_ids()) == MAX_ACTIVE_TOTAL
    assert store.get(ordinary.id, "alice") is not None


@pytest.mark.asyncio
async def test_http_waiter_consumes_worker_result_and_hides_internal_history(monkeypatch, tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    worker_store = TaskStore(store.path)
    ordinary, _ = store.create(COLLECT, "alice")
    ids = []
    called = []
    waits = []
    release = asyncio.Event()
    started = asyncio.Event()

    async def ordinary_engine(request, *, on_progress):
        called.append("ordinary")
        started.set()
        await release.wait()
        return ExecutionOutcome(status="succeeded", result=ResearchResult())

    async def adapter(owner, query):
        called.append("evidence")
        return [{"url": "https://www.xiaohongshu.com/explore/synthetic-m", "title": "合成面经",
                 "match_text": "这是一条合成面经。"}]

    monkeypatch.setattr(queue, "search_xhs", adapter)

    async def consume():
        await execute_task_async(ordinary.id, worker_store, engine=ordinary_engine)
        await execute_task_async(ids[0], worker_store)

    def enqueue(identifier):
        ids.append(identifier)
        waits.append(asyncio.create_task(consume()))

    waiting = asyncio.create_task(queue.search_queued_xhs(store, enqueue, "alice", "合成面经"))
    await asyncio.wait_for(started.wait(), timeout=2)
    assert called == ["ordinary"]
    assert store.get(ids[0], "alice") is None
    assert store.request_cancel(ids[0], "alice") is None
    assert [task.id for task in store.list("alice")] == [ordinary.id]
    release.set()
    records = await waiting
    await asyncio.gather(*waits)
    assert called == ["ordinary", "evidence"]
    assert records[0]["url"].endswith("/synthetic-m")
    assert store.get(ids[0]) is None
    assert store.get(ordinary.id, "alice").status == "succeeded"


@pytest.mark.asyncio
async def test_wait_timeout_cancels_only_internal_task_and_busy_keeps_healthy_source(monkeypatch, tmp_path):
    from baoyan.modules.information_search import api

    store = TaskStore(tmp_path / "tasks.sqlite3")
    existing, _ = store.create(COLLECT, "alice")
    ids = []
    monkeypatch.setattr(queue, "WAIT_SECONDS", .01)

    async def search(owner, query):
        return await queue.search_queued_xhs(store, ids.append, owner, query)

    async def wechat(query):
        return [{"platform": "wechat", "title": "合成面经", "url": "https://mp.weixin.qq.com/s/synthetic",
                 "excerpt": "合成面经已更新", "read_status": "readable"}]

    monkeypatch.setattr(api, "wechat_sources", wechat)
    block = await build_block("alice", search, "合成面经", None, ("wechat", "xiaohongshu"))
    assert block.status == "evidence" and block.busy_sources == ["xiaohongshu"] and not block.blocked_sources
    assert block.sources[0].platform == "wechat"
    assert store.get(existing.id).status == "queued"
    assert store.get(ids[0]) is None


@pytest.mark.asyncio
async def test_follow_uses_same_capacity_and_releases_in_worker(monkeypatch, tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    first, _ = store.create(COLLECT, "alice")
    second, _ = store.create(COLLECT, "alice")
    with pytest.raises(XhsSearchUnavailable, match="TASK_LIMIT_REACHED"):
        await queue.search_xhs_in_worker(store, "alice", "合成面经")
    store.request_cancel(second.id, "alice")

    async def adapter(owner, query):
        assert first.id in store.queued_ids()
        return []

    monkeypatch.setattr(queue, "search_xhs", adapter)
    assert await queue.search_xhs_in_worker(store, "alice", "合成面经") == []
    assert store.queued_ids() == [first.id]
    assert {task.id for task in store.list("alice")} == {first.id, second.id}


def test_original_api_rejects_internal_mode_and_hides_internal_id(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    internal = queue._submit(store, "internal", "合成面经")
    headers = {"Authorization": f"Bearer {KEY}"}
    with TestClient(create_app(Settings(tmp_path, KEY), store=store, enqueue=lambda _: None)) as api:
        payload = COLLECT.model_dump()
        assert api.post("/api/xhs/tasks", headers=headers, json={**payload, "evidence_only": True}).status_code == 422
        assert api.get("/api/xhs/tasks", headers=headers).json() == []
        assert api.get(f"/api/xhs/tasks/{internal.id}", headers=headers).status_code == 404
        assert api.post(f"/api/xhs/tasks/{internal.id}/cancel", headers=headers).status_code == 404
        assert api.post("/api/xhs/tasks", headers=headers, json=payload).status_code == 202
        assert api.post("/api/xhs/tasks", headers=headers, json=payload).status_code == 429

    with TestClient(create_app(Settings(tmp_path, KEY, collection_enabled=False),
                               store=store, enqueue=lambda _: None)) as disabled:
        assert disabled.post("/api/xhs/tasks", headers=headers, json=payload).status_code == 503


@pytest.mark.asyncio
async def test_expired_orphan_never_claims_browser_slot(monkeypatch, tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    internal = queue._submit(store, "alice", "合成面经")
    with store._connection(write=True) as conn:
        conn.execute("UPDATE research_tasks SET created_at = ? WHERE id = ?",
                     ((datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), internal.id))

    async def forbidden(owner, query):
        pytest.fail("expired evidence task reached the Xiaohongshu connector")

    monkeypatch.setattr(queue, "search_xhs", forbidden)
    await execute_task_async(internal.id, TaskStore(store.path))
    assert store.get(internal.id) is None
    assert not store.is_evidence_task(internal.id)


def test_library_ignores_newer_internal_duplicate_and_captures_original(tmp_path):
    from baoyan.modules.xiaohongshu.library.service import capture_source, source_search
    from baoyan.modules.xiaohongshu.library.store import LibraryStore

    store = TaskStore(tmp_path / "tasks.sqlite3")
    ordinary, _ = store.create(COLLECT, "alice")

    def publish(job, text):
        store.finish(job.id, "succeeded", ResearchResult(sources=[SourceRecord(
            note_id="duplicate-note", title="合成面经",
            source_url="https://www.xiaohongshu.com/explore/duplicate-note",
            detail_read=True, text=text, fetched_at="2026-11-22T00:00:00+00:00",
        )]))

    publish(ordinary, "普通任务原文")
    internal = queue._submit(store, "alice", "合成面经")
    publish(internal, "内部临时原文")
    library = LibraryStore(tmp_path / "library.sqlite3")
    library.init()
    hits = source_search("alice", store, None, library, kind="xhs").items
    assert len(hits) == 1
    assert hits[0].capture.task_id == ordinary.id
    snapshot = capture_source("alice", hits[0].capture, store, None)
    assert library.capture("alice", snapshot).snapshot.text == "普通任务原文"


@pytest.mark.parametrize("race", ["search", "bookmark", "same", "edit", "archive"])
def test_cookie_requests_share_live_huey_queue_with_ordinary_worker(monkeypatch, tmp_path, race):
    from baoyan.accounts import AccountSettings
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.research import engine
    from baoyan.modules.xiaohongshu.library import xhs_link_body
    from baoyan.web import create_web_app
    from test_web import HEADERS, ORIGIN, signup

    settings = Settings(tmp_path / "xhs", KEY)
    settings.data_dir.mkdir()
    store = TaskStore(settings.database)
    huey, _ = build_queue(settings)
    account_dir = tmp_path / "accounts"
    app = create_web_app(settings, store=store,
                         account_settings=AccountSettings(data_dir=account_dir, public_origin=ORIGIN))
    worker_started = Event()
    release_worker = Event()
    stop = Event()
    active = peak = 0
    evidence_calls = []

    async def ordinary(request, *, on_progress, connector_factory):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        worker_started.set()
        try:
            assert await asyncio.to_thread(release_worker.wait, 8)
            return ExecutionOutcome(status="succeeded", result=ResearchResult())
        finally:
            active -= 1

    async def adapter(owner, query):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            evidence_calls.append(query)
            await asyncio.sleep(.04)
            return []
        finally:
            active -= 1

    async def collect_link(url, *, owner=None, recovery_hint=None):
        await adapter("worker", url)
        return "收藏原文", "收藏正文"

    monkeypatch.setattr(engine, "run_research", ordinary)
    monkeypatch.setattr(queue, "search_xhs", adapter)
    monkeypatch.setattr(xhs_link_body, "collect_link", collect_link)

    def consume():
        while not stop.is_set():
            task = huey.dequeue()
            if task is None:
                stop.wait(.015)
                continue
            huey.execute(task)

    bookmark = race != "search"
    same_source = race in {"same", "edit", "archive"}

    def submit(client, query):
        if bookmark:
            url = 'https://www.xiaohongshu.com/explore/' + ('a' * 23) + query[0]
            return client.post("/web-api/information-library/links", headers=HEADERS, json={"url": url})
        return client.post("/web-api/information-search/search", headers=HEADERS,
                           json={"query": query, "sources": ["xiaohongshu"]})

    with (
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as alice,
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12346)) as bob,
    ):
        alice_user = signup(alice, account_dir, "alice@example.com")
        signup(bob, account_dir, "bob@example.com")
        response = alice.post("/web-api/xhs/tasks", headers=HEADERS, json=COLLECT.model_dump())
        assert response.status_code == 202
        with ThreadPoolExecutor(max_workers=4) as pool:
            consumer = pool.submit(consume)
            try:
                assert worker_started.wait(3)
                requests = [
                    pool.submit(submit, alice, "1 合成面经"), pool.submit(submit, alice, "1 合成面经" if same_source else "2 合成面经"),
                    pool.submit(submit, bob, "3 合成面经"),
                ]
                done, _ = wait(requests, timeout=4, return_when="FIRST_COMPLETED")
                assert len(done) == 1
                denied = done.pop().result()
                assert denied.status_code == (409 if bookmark else 200)
                if bookmark:
                    assert denied.json()["detail"]["code"] == "TASK_LIMIT_REACHED"
                    refused = alice.get("/web-api/information-library/items/" + denied.json()["detail"]["saved_item_id"], headers=HEADERS).json()
                    assert not refused["snapshot"]["text"]
                    library_path = "/web-api/information-library/items/" + refused["id"]
                    assert refused["revision"] == 1
                    if race in {"edit", "archive"}:
                        edited = alice.patch(library_path, headers=HEADERS, json={
                            "expected_revision": 1, "active": race != "archive",
                            "note": "new private note", "tags": ["later"],
                        })
                        assert edited.status_code == 200 and edited.json()["revision"] == 2
                else:
                    assert denied.json()["blocks"][0]["busy_sources"] == ["xiaohongshu"]
                deadline = time.monotonic() + 3
                while huey.pending_count() < 2 and time.monotonic() < deadline:
                    time.sleep(.015)
                assert huey.pending_count() == 2
                assert evidence_calls == []
                release_worker.set()
                responses = [f.result(5) for f in requests]
                if bookmark:
                    responses = [res for res in responses if res is not denied]
            finally:
                release_worker.set()
                stop.set()
                consumer.result(5)
        if race in {"edit", "archive"}:
            failures = [res for res in responses if res.status_code == 409]
            assert len(failures) == 1 and failures[0].json()["detail"]["code"] == "LIBRARY_REVISION_CONFLICT"
            persisted = alice.get(library_path, headers=HEADERS).json()
            assert persisted["revision"] == 2 and persisted["snapshot"]["text"] == ""
            assert persisted["note"] == "new private note" and persisted["tags"] == ["later"]
            assert persisted["active"] == (race != "archive")
        else:
            assert all(res.status_code == 200 for res in responses)
            if bookmark:
                assert sum(res.json()["snapshot"]["text"] == "收藏正文" for res in responses) == 2
            else:
                assert sum(bool(res.json()["blocks"][0]["busy_sources"]) for res in responses) == 1
        if same_source:
            library = app.state.information_library
            active = library.list(alice_user["id"], active=True)
            archived = library.list(alice_user["id"], active=False)
            assert active.total + archived.total == 1
            if race == "same":
                completed = alice.get(library_path, headers=HEADERS).json()
                assert completed["revision"] == 2
                assert completed["snapshot"]["text"] == "收藏正文"
                assert [(res.json()["detail"]["saved_item_id"] if res.status_code == 409 else res.json()["id"]) for res in [f.result() for f in requests[:2]]] == [refused["id"]] * 2
        assert len(evidence_calls) == 2
        assert peak == 1
        assert [task.id for task in store.list(alice_user["id"])] == [response.json()["id"]]


@pytest.mark.asyncio
async def test_link_disconnect_cancels_running_collector_and_hides_task(monkeypatch, tmp_path):
    from baoyan.modules.xiaohongshu.library import xhs_link_body

    store = TaskStore(tmp_path / "tasks.sqlite3")
    ordinary, _ = store.create(COLLECT, "alice")
    started, disconnected, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()
    workers = []

    async def collect_link(url, *, owner=None, recovery_hint=None):
        assert owner == "alice"
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    async def is_disconnected():
        return disconnected.is_set()

    def enqueue(task_id):
        workers.append((task_id, asyncio.create_task(execute_task_async(task_id, store))))

    monkeypatch.setattr(xhs_link_body, "collect_link", collect_link)
    pending = asyncio.create_task(queue.read_queued_xhs_link(
        store, enqueue, "alice", "https://www.xiaohongshu.com/explore/" + ("a" * 24),
        disconnected=is_disconnected,
    ))
    await asyncio.wait_for(started.wait(), timeout=2)
    disconnected.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(pending, timeout=2)
    task_id, worker = workers[0]
    await asyncio.wait_for(worker, timeout=2)
    assert stopped.is_set()
    assert store.get(task_id, "alice") is None
    assert store.get(task_id).status == "cancelled"
    assert store.get(ordinary.id).status == "queued"


@pytest.mark.asyncio
@pytest.mark.parametrize("transitional", [False, True])
async def test_bookmark_metadata_preserves_the_old_evidence_marker(monkeypatch, tmp_path, transitional):
    import sqlite3

    path = tmp_path / "tasks.sqlite3"
    # The main release creates this one-column table before it starts making
    # tasks. The prerelease briefly appended a URL to the same marker.
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE research_evidence_tasks (task_id TEXT PRIMARY KEY)")
        if transitional:
            db.execute("ALTER TABLE research_evidence_tasks ADD COLUMN link_url TEXT")
            db.execute("INSERT INTO research_evidence_tasks VALUES ('old_bookmark', 'https://example.test/bookmark')")
    store = TaskStore(path)
    if transitional:
        assert store.evidence_link("old_bookmark") == "https://example.test/bookmark"
    current = queue._submit(store, "alice", "bookmark", link="https://example.test/current")
    legacy, _ = store.create(COLLECT, "bob")
    with sqlite3.connect(path) as db:
        assert [row[1] for row in db.execute("PRAGMA table_info(research_evidence_tasks)")] == ["task_id"]
        # Exact SQL used by the old store in create(..., evidence_only=True).
        db.execute("INSERT INTO research_evidence_tasks VALUES (?)", (legacy.id,))

    async def search(owner, query):
        assert query == COLLECT.keywords[0]
        return []

    monkeypatch.setattr(queue, "search_xhs", search)
    await execute_task_async(legacy.id, TaskStore(path))
    assert store.get(legacy.id, "bob", include_evidence=True).status == "succeeded"
    assert store.evidence_link(legacy.id) is None
    assert store.evidence_link(current.id) == "https://example.test/current"
    # The previous release only deletes from the marker during evidence cleanup.
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM research_evidence_tasks WHERE task_id = ?", (current.id,))
    assert store.evidence_link(current.id) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["owner", "alias", "base_url_alias", "shared", "no_owner", "invalid_endpoint"])
async def test_dedicated_collector_guard_covers_normal_and_evidence_worker_jobs(monkeypatch, tmp_path, scope):
    from baoyan.modules.xiaohongshu.research import engine

    address = "http://127.0.0.1:18060/mcp" if scope == "invalid_endpoint" else "http://127.0.0.1:18189/mcp"
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", "" if scope == "no_owner" else "alice")
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", address)
    if scope == "base_url_alias":
        monkeypatch.delenv("XHS_MCP_URL", raising=False)
        monkeypatch.setenv("XHS_CONNECTOR_BASE_URL", "http://localhost:18189")
    else:
        current = {"shared": "http://127.0.0.1:18060/mcp", "alias": "http://localhost:18189/mcp"}
        monkeypatch.setenv("XHS_MCP_URL", current.get(scope, address))
    store = TaskStore(tmp_path / "tasks.sqlite3")
    reached = []

    async def ordinary(request, *, on_progress, connector_factory):
        assert connector_factory is not None
        reached.append(("task", request.keywords[0]))
        return ExecutionOutcome(status="succeeded", result=ResearchResult())

    async def evidence(owner, query):
        reached.append(("evidence", owner))
        return []

    monkeypatch.setattr(engine, "run_research", ordinary)
    monkeypatch.setattr(queue, "search_xhs", evidence)
    owner_can_use = scope in {"owner", "alias", "base_url_alias", "shared"}
    for owner in ("alice", "bob"):
        normal, _ = store.create(ResearchRequest(mode="collect", keywords=[owner]), owner)
        internal = queue._submit(store, owner, "query")
        for task in (normal, internal):
            await execute_task_async(task.id, store)
            checked = store.get(task.id, owner, include_evidence=True)
            if scope != "shared" and (not owner_can_use or owner != "alice"):
                assert checked.status == "failed" and checked.error.code == "XHS_PERSONAL_SESSION_REQUIRED"
            else:
                assert checked.status == "succeeded"
    expected = [("task", "alice"), ("evidence", "alice")] if owner_can_use else []
    if scope == "shared":
        expected += [("task", "bob"), ("evidence", "bob")]
    assert reached == expected
