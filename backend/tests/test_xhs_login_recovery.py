"""Recover a real owner-scoped task without issuing a fresh task ID."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu import api
from baoyan.modules.xiaohongshu.connector.client import XiaohongshuClient
from baoyan.modules.xiaohongshu.schemas import Issue, ResearchRequest, ResearchResult
from baoyan.modules.xiaohongshu.store import TaskStore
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


def test_login_qr_requires_isolated_endpoint_owner_and_login_failure(web, monkeypatch):
    client, store, _, _, directory, owner = web
    png = b"\x89PNG\r\n\x1a\nimage"
    calls = []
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
    now = 241
    refreshed = client.post(second_path, headers=HEADERS).json()
    assert refreshed != response.json() and refreshed["expires_at"] > now
    assert client.post(path, headers=HEADERS).json() == refreshed and calls == [True, True]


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


def test_concurrent_tabs_do_not_replace_resumed_task_with_stale_failure(web, monkeypatch):
    client, store, queued, _, _, owner = web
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
                return {"status": "not_logged_in"}
            return {"status": "logged_in"}

    monkeypatch.setattr(XiaohongshuClient, "from_env", Probe)
    task, _ = store.create(ResearchRequest(mode="collect", keywords=["sample"]), owner["id"])
    store.finish(task.id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="old failure"))
    path = f"/web-api/xhs/tasks/{task.id}/retry-login"
    with ThreadPoolExecutor(max_workers=2) as pool:
        earlier = pool.submit(client.post, path, headers=HEADERS)
        assert earlier_started.wait(5)
        try:
            later = client.post(path, headers=HEADERS)
            assert later.status_code == 202 and later.json()["status"] == "queued"
        finally:
            release_earlier.set()
        replay = earlier.result(timeout=5)
    assert replay.status_code == 202 and replay.json() == later.json()
    assert replay.json()["id"] == task.id and queued == [task.id]
