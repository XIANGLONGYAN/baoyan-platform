"""Recover a real owner-scoped task without issuing a fresh task ID."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu import api
from baoyan.modules.xiaohongshu.connector.client import ConnectorError, XiaohongshuClient
from baoyan.modules.xiaohongshu.research.engine import run_research
from baoyan.modules.xiaohongshu.schemas import Issue, ResearchRequest, ResearchResult, SourceRecord
from baoyan.modules.xiaohongshu.sessions import owner_client
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.worker import execute_task
from test_web import HEADERS, ORIGIN, signup, web


@pytest.mark.parametrize(("request_fields", "error_code"), [
    ({"mode": "collect", "keywords": ["合成夏令营"]}, "LOGIN_REQUIRED"),
    ({"mode": "research", "question": "合成夏令营如何准备？"}, "VERIFICATION_REQUIRED"),
])
def test_login_recovery_reuses_task_and_limits_enqueue(web, monkeypatch, request_fields, error_code):
    client, store, queued, _, directory, owner = web
    state = "not_logged_in"
    probes = []

    class Probe:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def check_login(self):
            probes.append(state)
            return {"status": state}

    monkeypatch.setattr(XiaohongshuClient, "from_env", Probe)
    request = ResearchRequest.model_validate(request_fields)
    task, _ = store.create(request, owner["id"])
    prior = ResearchResult(coverage="conserved partial evidence")
    store.finish(task.id, "partial", prior, Issue(code=error_code, message="login problem"))
    path = f"/web-api/xhs/tasks/{task.id}"

    with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12344)) as other:
        signup(other, directory, "second-recovery@example.com")
        assert other.post(path + "/retry-login", headers=HEADERS).status_code == 404
    assert not probes
    assert client.get(path, headers=HEADERS).json()["login_retry_available"]
    assert client.post(path + "/retry-login", headers=HEADERS).status_code == 409
    assert not queued
    state = "unknown"
    uncertain = client.post(path + "/retry-login", headers=HEADERS)
    assert uncertain.status_code == 503
    assert uncertain.json()["detail"]["code"] == "LOGIN_CHECK_UNAVAILABLE"
    assert not queued
    state = "logged_in"
    response = client.post(path + "/retry-login", headers=HEADERS)
    assert response.status_code == 202 and response.json()["id"] == task.id
    assert response.json()["status"] == "queued"
    assert queued == [task.id]

    persisted = TaskStore(store.path).get(task.id, owner["id"])
    assert persisted.request == request and persisted.result == prior
    assert client.post(path + "/retry-login", headers=HEADERS).status_code == 202
    assert queued == [task.id] and probes == ["not_logged_in", "unknown", "logged_in"]
    store.finish(task.id, "failed", prior, Issue(code=error_code, message="again"))
    final = client.get(path, headers=HEADERS).json()
    assert not final["login_retry_available"] and final["login_retry_exhausted"]
    assert client.post(path + "/retry-login", headers=HEADERS).status_code == 202
    assert queued == [task.id]

    another, _ = store.create(request, owner["id"])
    store.finish(another.id, "failed", prior, Issue(code=error_code, message="login problem"))
    second_path = f"/web-api/xhs/tasks/{another.id}"
    assert client.post(second_path + "/cancel", headers=HEADERS).json()["status"] == "cancelled"
    assert client.post(second_path + "/retry-login", headers=HEADERS).status_code == 409
    assert queued == [task.id]


@pytest.mark.parametrize("action", ["qr", "status", "task_qr"])
def test_personal_session_rechecks_account_before_reply(web, monkeypatch, action):
    from contextlib import asynccontextmanager

    client, store, queued, _, _, owner = web
    waiting, release = Event(), Event()
    monkeypatch.setenv("XHS_SESSION_SOCKET", "/synthetic")

    @asynccontextmanager
    async def delayed(*args, **kwargs):
        waiting.set()
        assert await asyncio.to_thread(release.wait, 5)
        yield {"image": "synthetic", "qr_id": "synthetic"} if action != "status" else Probe()

    class Probe:
        corroborate_logout = False

        async def check_login(self):
            return {"status": "logged_in"}

    path = f"/web-api/xhs/connection/{action}"
    if action == "task_qr":
        task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), owner["id"])
        store.finish(task.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="logged out"))
        path = f"/web-api/xhs/tasks/{task.id}/demo-login-qr"
    monkeypatch.setattr(api, "owner_client" if action == "status" else "session_request", delayed)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(client.post, path, headers=HEADERS)
        assert waiting.wait(5)
        try:
            assert client.post("/web-api/auth/logout", headers=HEADERS).status_code == 204
        finally:
            release.set()
        result = pending.result()
    assert result.status_code == 401 and "synthetic" not in result.text
    assert not queued and len(store.list(owner["id"])) == int(action == "task_qr")


def test_standalone_connection_never_uses_shared_collector(web, monkeypatch):
    client, store, queued, _, _, owner = web
    monkeypatch.delenv("XHS_SESSION_SOCKET", raising=False)
    for action in ("status", "qr"):
        response = client.post(f"/web-api/xhs/connection/{action}", headers=HEADERS)
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "PERSONAL_SESSIONS_UNAVAILABLE"
    assert not queued and store.list(owner["id"]) == []


def test_login_qr_requires_isolated_endpoint_owner_and_login_failure(web, monkeypatch):
    client, store, _, _, directory, owner = web
    png = b"\x89PNG\r\n\x1a\nimage"
    calls = []
    fail_issuance = False
    now = 10
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: now))

    class Probe:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def login_qr_image(self):
            calls.append(True)
            await asyncio.sleep(0.05)
            if fail_issuance:
                raise TimeoutError
            return png + bytes([len(calls)])

    monkeypatch.setattr(XiaohongshuClient, "from_env", Probe)
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), owner["id"])
    store.finish(task.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="login problem"))
    path = f"/web-api/xhs/tasks/{task.id}/demo-login-qr"
    assert client.post(path, headers=HEADERS).status_code == 404
    assert not calls
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", owner["id"])
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", "http://127.0.0.1:18060/mcp")
    monkeypatch.setenv("XHS_MCP_URL", "http://127.0.0.1:18060/mcp")
    assert client.post(path, headers=HEADERS).status_code == 404
    assert not calls
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", "http://127.0.0.1:18069/mcp")
    monkeypatch.setenv("XHS_MCP_URL", "http://127.0.0.1:18069/mcp")
    with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12344)) as other:
        signup(other, directory, "second-qr@example.com")
        assert other.post(path, headers=HEADERS).status_code == 404
    assert not calls
    second, _ = store.create(task.request, owner["id"])
    store.finish(second.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="login problem"))
    second_path = f"/web-api/xhs/tasks/{second.id}/demo-login-qr"
    with ThreadPoolExecutor(max_workers=2) as pool:
        response, other_tab = pool.map(lambda url: client.post(url, headers=HEADERS), [path, second_path])
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert other_tab.status_code == 200 and other_tab.json() == response.json()
    assert base64.b64decode(response.json()["image"]) == png + b"\x01"
    assert response.json()["expires_at"] == 240 and calls == [True]
    assert client.post(path, headers=HEADERS).json() == response.json()
    replace = {"replace_qr": response.json()["qr_id"]}
    replacement = client.post(path, headers=HEADERS, params=replace).json()
    assert replacement["image"] != response.json()["image"]
    assert client.post(second_path, headers=HEADERS, params=replace).json() == replacement
    assert calls == [True, True]
    fail_issuance = True
    assert client.post(path, headers=HEADERS, params={"replace_qr": replacement["qr_id"]}).status_code == 503
    fail_issuance = False
    reopened = client.post(path, headers=HEADERS).json()
    assert reopened["image"] != replacement["image"] and len(calls) == 4
    now = 241
    refreshed = client.post(second_path, headers=HEADERS).json()
    assert refreshed != response.json() and refreshed["expires_at"] > now
    assert client.post(path, headers=HEADERS).json() == refreshed and len(calls) == 5


def test_restart_and_enqueue_failure_allow_one_successful_retry(tmp_path):
    store = TaskStore(tmp_path / "research.sqlite")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), "owner")
    assert store.claim(task.id) is not None
    failed = store.finish(task.id, "partial", ResearchResult(coverage="old result"),
                          Issue(code="LOGIN_REQUIRED", message="log in again"))
    assert failed.started_at

    updated, scheduled = store.retry_after_login(task.id, "owner")
    assert scheduled and updated.status == "queued"
    store.rollback_login_retry(task.id)
    reopened = TaskStore(store.path)
    recovered = reopened.get(task.id, "owner")
    assert recovered.status == failed.status and recovered.error == failed.error
    assert recovered.started_at == failed.started_at and recovered.finished_at == failed.finished_at
    assert recovered.result == failed.result
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: reopened.retry_after_login(task.id, "owner"), range(2)))
    assert sum(created for _, created in results) == 1
    assert len(reopened.queued_ids()) == 1 and reopened.queued_ids() == [task.id]


@pytest.mark.parametrize("revoke", ["none", "logout", "disable", "reset"])
def test_recheck_session_after_slow_probe_and_limit_tabs(web, monkeypatch, revoke):
    client, store, queued, _, directory, owner = web
    earlier_started, release_earlier = Event(), Event()
    guard = Lock()
    probe_count = 0

    class Probe:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def check_login(self):
            nonlocal probe_count
            with guard:
                probe_count += 1
                first = probe_count == 1
            if first:
                earlier_started.set()
                assert await asyncio.to_thread(release_earlier.wait, 5)
                return {"status": "logged_in"}
            raise AssertionError("duplicate external probe")

    monkeypatch.setattr(XiaohongshuClient, "from_env", Probe)
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), owner["id"])
    store.finish(task.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="old failure"))
    path = f"/web-api/xhs/tasks/{task.id}/retry-login"
    with ThreadPoolExecutor(max_workers=2) as pool:
        earlier = pool.submit(client.post, path, headers=HEADERS)
        assert earlier_started.wait(5)
        try:
            later = client.post(path, headers=HEADERS)
            assert later.status_code == 429 and later.json()["detail"]["code"] == "LOGIN_PROBE_BUSY"
            if revoke == "logout":
                assert client.post("/web-api/auth/logout", headers=HEADERS).status_code == 204
            elif revoke == "disable":
                import sqlite3
                with sqlite3.connect(directory / "accounts.sqlite3") as db:
                    db.execute("UPDATE user SET is_active=0 WHERE id=?", (owner["id"],))
            elif revoke == "reset":
                from test_accounts import mail_token
                assert client.post("/web-api/auth/forgot-password", headers=HEADERS,
                                   json={"email": owner["email"]}).status_code == 202
                token = mail_token(client.app.state.accounts, owner["email"], "reset-password")
                assert client.post("/web-api/auth/reset-password", headers=HEADERS, json={
                    "token": token, "password": "Replacement password for recovery test"
                }).status_code == 200
        finally:
            release_earlier.set()
        replay = earlier.result(timeout=5)
    assert probe_count == 1
    if revoke == "none":
        assert replay.status_code == 202 and replay.json()["id"] == task.id and queued == [task.id]
    else:
        assert replay.status_code == 401 and not queued
        assert store.login_retry_state(task.id, owner["id"])[1:] == (True, False)

def test_warning_only_engine_interruption_recovers_once(web, monkeypatch):
    from baoyan.modules.xiaohongshu.worker import execute_task
    from test_xhs_client import FakeSession, detail, feed, json_result, text_result

    client, store, queued, _, _, owner = web
    search = json_result({"feeds": [feed("A"), feed("B")]})
    fake = FakeSession(text_result("✅ 已登录"), search, json_result(detail("A")),
                       text_result("重定向到登录页", error=True))
    async def enter(self):
        self._session = fake
        return self
    monkeypatch.setattr(XiaohongshuClient, "__aenter__", enter)
    monkeypatch.setenv("XHS_MCP_URL", "http://127.0.0.1:18069/mcp")
    monkeypatch.setenv("XHS_RECOVERY_DEMO_MCP_URL", "http://127.0.0.1:18069/mcp")
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", owner["id"])
    task = client.post("/web-api/xhs/tasks", headers=HEADERS, json={"mode":"collect", "keywords":["面经"]}).json()
    execute_task(queued.pop(), store)
    path = "/web-api/xhs/tasks/" + task["id"]
    response = client.get(path, headers=HEADERS).json()
    assert response["status"] == "partial" and response["error"] is None
    assert response["login_retry_available"] and response["login_demo_qr_available"]
    assert response["result"]["sources"][0]["detail_read"]
    async def qr(self):
        return b"\x89PNG\r\n\x1a\n" + b"mock"
    monkeypatch.setattr(XiaohongshuClient, "login_qr_image", qr)
    assert client.post(path + "/demo-login-qr", headers=HEADERS).json()["image"]
    fake = FakeSession(text_result("✅ 已登录"))
    assert client.post(path + "/retry-login", headers=HEADERS).status_code == 202
    assert client.post(path + "/retry-login", headers=HEADERS).status_code == 202
    assert queued == [task["id"]]
    # Queue handoff failure must exactly restore the legacy null error.
    store.rollback_login_retry(task["id"])
    restored = client.get(path, headers=HEADERS).json()
    assert restored["result"] == response["result"] and restored["error"] is None
    assert restored["login_retry_available"]


def test_parallel_probes_share_capacity_while_worker_runs(web, monkeypatch):
    from contextlib import ExitStack, asynccontextmanager
    from baoyan.modules.xiaohongshu.schemas import ExecutionOutcome
    from baoyan.modules.xiaohongshu.worker import execute_task

    client, store, queued, _, directory, first = web
    peak = 0
    active = set()
    lock = Lock()
    release = Event()
    two_probing = Event()
    worker_running = Event()

    @asynccontextmanager
    async def connector(owner, **_kwargs):
        class Probe:
            async def check_login(self):
                nonlocal peak
                with lock:
                    assert owner not in active
                    active.add(owner)
                    peak = max(peak, len(active))
                    if len(active) == 2:
                        two_probing.set()
                try:
                    assert await asyncio.to_thread(release.wait, 10)
                    return {"status": "not_logged_in"}
                finally:
                    with lock:
                        active.remove(owner)
        yield Probe()

    async def worker_engine(request, *, on_progress):
        worker_running.set()
        assert await asyncio.to_thread(release.wait, 10)
        return ExecutionOutcome(status="succeeded", result=ResearchResult())

    monkeypatch.setattr(api, "owner_client", connector)
    req = ResearchRequest(mode="collect", keywords=["sample"])
    with ExitStack() as stack, ThreadPoolExecutor(4) as pool:
        browsers = [(client, first["id"])]
        for index in (2, 3):
            browser = stack.enter_context(TestClient(client.app, base_url=ORIGIN,
                                          client=("127.0.0.1", 12340 + index)))
            account = signup(browser, directory, f"probe{index}@example.com")
            browsers.append((browser, account["id"]))
        urls = []
        for _, owner in browsers:
            task, _ = store.create(req, owner)
            store.finish(task.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="login"))
            urls.append(f"/web-api/xhs/tasks/{task.id}/retry-login")
        normal, _ = store.create(req, browsers[2][1])
        worker = pool.submit(execute_task, normal.id, TaskStore(store.path), engine=worker_engine)
        assert worker_running.wait(5)
        probes = [pool.submit(b.post, u, headers=HEADERS) for (b, _), u in zip(browsers[:2], urls)]
        try:
            assert two_probing.wait(5)
            assert client.post(urls[0], headers=HEADERS).status_code == 429
            assert browsers[2][0].post(urls[2], headers=HEADERS).status_code == 429
        finally:
            release.set()
        assert [p.result().status_code for p in probes] == [409, 409]
        worker.result()
        assert browsers[2][0].post(urls[2], headers=HEADERS).status_code == 409
    assert peak == 2 and not queued and store.get(normal.id).status == "succeeded"


def _partial_result():
    return ResearchResult(
        sources=[SourceRecord(
            note_id="synthetic1",
            title="合成资料",
            source_url="https://www.xiaohongshu.com/explore/synthetic1",
            fetched_at="2026-10-06T00:00:00Z",
            detail_read=True,
            text="已取得的部分笔记",
        )],
        coverage="conserved partial evidence",
    )


def test_failed_login_retry_keeps_partial_result(tmp_path):
    store = TaskStore(tmp_path / "research.sqlite")
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), "owner")
    assert store.claim(task.id) is not None
    prior = _partial_result()
    store.finish(task.id, "partial", prior, Issue(code="LOGIN_REQUIRED", message="log in again"))
    updated, scheduled = store.retry_after_login(task.id, "owner")
    assert scheduled and updated.status == "queued" and updated.result == prior

    class LoggedOut:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call_tool(self, name, arguments):
            assert name == "xhs_check_login"
            return {"ok": True, "data": {"status": "not_logged_in"}}

    execute_task(task.id, store, engine=lambda request, *, on_progress: run_research(
        request, on_progress=on_progress, connector_factory=LoggedOut,
    ))
    recovered = store.get(task.id, "owner")
    assert recovered.result == prior
    assert recovered.status == "failed"
    assert recovered.error is not None and recovered.error.code == "LOGIN_REQUIRED"


def test_owner_client_isolates_demo_collector_when_bound(monkeypatch):
    calls = []

    class Probe:
        async def __aenter__(self):
            calls.append("from_env")
            return self

        async def __aexit__(self, *args):
            pass

    monkeypatch.delenv("XHS_SESSION_SOCKET", raising=False)
    monkeypatch.setenv("XHS_RECOVERY_DEMO_OWNER_ID", "demo-owner")
    monkeypatch.setattr(XiaohongshuClient, "from_env", Probe)

    async def use(owner):
        async with owner_client(owner) as client:
            return client

    assert asyncio.run(use("demo-owner")) is not None
    assert calls == ["from_env"]
    with pytest.raises(ConnectorError) as error:
        asyncio.run(use("someone-else"))
    assert error.value.code == "DEMO_COLLECTOR_FORBIDDEN"
    assert calls == ["from_env"]
    monkeypatch.delenv("XHS_RECOVERY_DEMO_OWNER_ID", raising=False)
    assert asyncio.run(use("someone-else")) is not None
    assert calls == ["from_env", "from_env"]


def test_missing_personal_socket_transport_fails_closed(web, monkeypatch):
    client, store, queued, *_ = web
    monkeypatch.setenv("XHS_SESSION_SOCKET", "/synthetic")
    monkeypatch.delattr(asyncio, "open_unix_connection", raising=False)
    monkeypatch.setattr(XiaohongshuClient, "from_env", lambda: pytest.fail("shared collector used"))
    for operation, code in [("status", "LOGIN_CHECK_UNAVAILABLE"), ("qr", "LOGIN_QR_UNAVAILABLE")]:
        reply = client.post(f"/web-api/xhs/connection/{operation}", headers=HEADERS)
        assert reply.status_code == 503 and reply.json()["detail"]["code"] == code

    result = client.post("/web-api/xhs/tasks", headers=HEADERS,
                         json={"mode": "collect", "keywords": ["合成夏令营"]})
    assert result.status_code == 202
    task_id = queued.pop()
    execute_task(task_id, store)
    task = client.get(f"/web-api/xhs/tasks/{task_id}", headers=HEADERS).json()
    assert task["error"]["code"] == "CONNECTION_FAILED"
    assert not task["login_demo_qr_available"]
