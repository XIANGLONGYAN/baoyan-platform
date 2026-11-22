from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.schemas import ResearchRequest
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore


KEY = "synthetic-api-key-for-offline-tests-only"
HEADERS = {"Authorization": f"Bearer {KEY}"}
COLLECT = {"mode": "collect", "keywords": ["合成面经"]}


@pytest.fixture
def api(tmp_path, monkeypatch):
    for name in ("MODEL_API_BASE", "MODEL_API_KEY", "MODEL_NAME", "MODEL_PROVIDER",
                 "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "XHS_OPENAI_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    store = TaskStore(tmp_path / "tasks.sqlite3")
    queued = []
    app = create_app(Settings(tmp_path, KEY), store=store, enqueue=queued.append)
    with TestClient(app) as client:
        yield client, store, queued


@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/xhs/tasks", COLLECT),
    ("get", "/api/xhs/tasks", None),
    ("get", "/api/xhs/tasks/unknown", None),
    ("post", "/api/xhs/tasks/unknown/cancel", None),
])
def test_all_task_operations_need_auth(api, method, path, body):
    client, _, queued = api
    kwargs = {"json": body} if body else {}
    assert client.request(method, path, **kwargs).status_code == 401
    assert client.request(method, path, headers={"Authorization": "Bearer wrong"}, **kwargs).status_code == 401
    assert queued == []


def test_collect_enqueues_without_model_and_survives_new_store(api):
    client, store, queued = api
    response = client.post("/api/xhs/tasks", json=COLLECT, headers=HEADERS)
    assert response.status_code == 202
    task = response.json()
    assert task["status"] == "queued"
    assert queued == [task["id"]]
    assert response.headers["location"] == f'/api/xhs/tasks/{task["id"]}'
    assert TaskStore(store.path).get(task["id"], "internal").request.keywords == ["合成面经"]
    assert client.get(response.headers["location"], headers=HEADERS).json() == task


@pytest.mark.parametrize("body", [{"question": "合成查询"}, {**COLLECT, "summarize": True}])
def test_missing_model_is_explicit_and_does_not_enqueue(api, body):
    client, store, queued = api
    response = client.post("/api/xhs/tasks", json=body, headers=HEADERS)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "MODEL_NOT_CONFIGURED"
    assert not queued and not store.list("internal")


def test_research_accepts_valid_server_configuration(api, monkeypatch):
    client, _, queued = api
    for name, value in {"MODEL_API_BASE": "https://model.example/v1", "MODEL_API_KEY": "synthetic-model-key",
                        "MODEL_NAME": "synthetic-model"}.items():
        monkeypatch.setenv(name, value)
    response = client.post("/api/xhs/tasks", json={"question": "合成查询"}, headers=HEADERS)
    assert response.status_code == 202 and queued
    assert "synthetic-model-key" not in response.text


def test_model_picker_lists_only_enabled_providers_and_persists_selection(api, monkeypatch):
    client, store, queued = api
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-deepseek-key")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")
    endpoint = "/api/xhs/capabilities"
    response = client.get(endpoint, headers=HEADERS)
    assert response.json()["model_options"] == ["deepseek-flash"]
    assert response.json()["default_model"] == "deepseek-flash"
    selected = {"question": "面试经验", "model_choice": "gpt-6.2-sol"}
    assert client.post("/api/xhs/tasks", json=selected, headers=HEADERS).status_code == 503
    assert not queued

    monkeypatch.setenv("XHS_OPENAI_ENABLED", "1")
    response = client.get(endpoint, headers=HEADERS)
    assert response.json()["model_options"] == ["deepseek-flash", "gpt-6.2-sol"]
    assert "synthetic-" not in response.text
    task = client.post("/api/xhs/tasks", json=selected, headers=HEADERS)
    assert task.status_code == 202
    assert store.get(queued[0], "internal").request.model_choice == "gpt-6.2-sol"
    assert client.post("/api/xhs/tasks", json={**selected, "model_choice": "unknown"},
                       headers=HEADERS).status_code == 422


def test_idempotency_replay_does_not_enqueue_again(api):
    client, _, queued = api
    headers = {**HEADERS, "Idempotency-Key": "same-offline-request"}
    first = client.post("/api/xhs/tasks", json=COLLECT, headers=headers)
    second = client.post("/api/xhs/tasks", json=COLLECT, headers=headers)
    assert first.json()["id"] == second.json()["id"]
    assert second.headers["idempotency-replayed"] == "true"
    conflict = client.post("/api/xhs/tasks", json={**COLLECT, "keywords": ["不同需求"]}, headers=headers)
    assert conflict.status_code == 409 and len(queued) == 1


def test_foreign_task_invisible_and_uncancellable(api):
    client, store, _ = api
    foreign, _ = store.create(ResearchRequest(**COLLECT), "other-operator")
    assert client.get(f"/api/xhs/tasks/{foreign.id}", headers=HEADERS).status_code == 404
    assert client.post(f"/api/xhs/tasks/{foreign.id}/cancel", headers=HEADERS).status_code == 404
    assert client.get("/api/xhs/tasks", headers=HEADERS).json() == []
    assert store.get(foreign.id).status == "queued"


def test_cancel_queued_task_and_repeat(api):
    client, _, _ = api
    task = client.post("/api/xhs/tasks", json=COLLECT, headers=HEADERS).json()
    url = f'/api/xhs/tasks/{task["id"]}/cancel'
    assert client.post(url, headers=HEADERS).json()["status"] == "cancelled"
    assert client.post(url, headers=HEADERS).json()["status"] == "cancelled"


def test_request_bounds_and_unknown_parameters_are_rejected(api):
    client, _, queued = api
    for body in [
        {**COLLECT, "limits": {"max_notes": 100}},
        {**COLLECT, "connection_url": "https://not-allowed.example"},
        {"mode": "collect", "keywords": []},
        {"mode": "research"},
        {**COLLECT, "limits": {"timeout_seconds": 999999}},
    ]:
        assert client.post("/api/xhs/tasks", json=body, headers=HEADERS).status_code == 422
    assert not queued


def test_validation_does_not_echo_input(api):
    client, _, _ = api
    response = client.post("/api/xhs/tasks", json={**COLLECT, "private-extra": "private input"}, headers=HEADERS)
    assert "private input" not in response.text


def test_openapi_describes_actual_authenticated_routes(api):
    client, _, _ = api
    schema = client.get("/openapi.json").json()
    assert schema["paths"]["/api/xhs/tasks"]["post"]["security"]
    assert "ResearchRequest" in schema["components"]["schemas"]
    assert KEY not in str(schema)
    assert client.get("/docs").status_code == 200
    assert client.get("/health").json()["scope"] == "api_process_only"


def test_enqueue_failure_is_saved_without_exception_details(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    def broken(_id):
        raise RuntimeError("credential-that-must-not-leak")
    with TestClient(create_app(Settings(tmp_path, KEY), store=store, enqueue=broken)) as client:
        response = client.post("/api/xhs/tasks", json=COLLECT, headers=HEADERS)
    assert response.status_code == 503
    assert "credential-that-must-not-leak" not in response.text
    record = store.get(response.json()["detail"]["task_id"])
    assert record.status == "failed" and record.error.code == "QUEUE_UNAVAILABLE"
def test_disabled_collection_rejects_tasks_without_enqueueing(tmp_path):
    queued = []
    settings = Settings(tmp_path / "disabled", "synthetic-service-token-at-least-32-characters", collection_enabled=False)
    app = create_app(settings, enqueue=queued.append)
    headers = {"Authorization": "Bearer " + settings.api_key}
    with TestClient(app) as client:
        assert client.get("/api/xhs/capabilities", headers=headers).json()["collection_enabled"] is False
        response = client.post("/api/xhs/tasks", headers=headers, json={"mode": "collect", "keywords": ["合成测试"]})
        assert response.status_code == 503 and response.json()["detail"]["code"] == "COLLECTION_DISABLED"
        assert not queued and app.state.store.list("internal") == []
