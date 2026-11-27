"""Exercise the API, durable queue, real engine and persistence with synthetic providers."""

import copy
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu.connector.model import ModelSettings
from baoyan.modules.xiaohongshu.research import engine as engine_module
from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.queue import build_queue
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore


class SyntheticSite:
    calls = None

    def __init__(self):
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def call_tool(self, name, arguments):
        self.calls.append(name)
        if name == "xhs_check_login":
            return {"ok": True, "data": {"status": "logged_in"}}
        if name == "xhs_search":
            return {"ok": True, "data": {"notes": [{"note_id": "synthetic-note", "note_ref": "ephemeral-ref",
                "title": "合成社会学面经", "source_url": "https://www.xiaohongshu.com/explore/synthetic-note",
                "can_read_detail": True}]}}
        return {"ok": True, "data": {"note_id": "synthetic-note", "title": "合成社会学面经",
            "text": "以下为合成测试资料：面试涉及研究方法。", "image_urls": [], "upstream_time": 1}}


class SyntheticModel:
    def __init__(self):
        self.requests = []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        index = len(self.requests)
        name, args = ("xhs_search", {"keyword": "社会学 面经", "limit": 1}) if index == 1 else (
            "xhs_read_note", {"note_ref": "ephemeral-ref"})
        calls = [SimpleNamespace(type="function", id=f"call-{index}", function=SimpleNamespace(
            name=name, arguments=json.dumps(args)))] if index <= 2 else []
        content = None if calls else "合成资料提到研究方法。[source:synthetic-note]"
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason="tool_calls" if calls else "stop",
            message=SimpleNamespace(content=content, tool_calls=calls))])


@pytest.mark.parametrize("mode", ["collect", "research"])
def test_full_api_queue_engine_result_roundtrip(tmp_path, monkeypatch, mode):
    settings = Settings(tmp_path, "synthetic-api-token-for-this-test-only")
    store = TaskStore(settings.database)
    queue, enqueue = build_queue(settings)
    site, model = SyntheticSite(), SyntheticModel()
    actual_engine = engine_module.run_research
    async def injected(request, *, on_progress, connector_factory):
        return await actual_engine(request, on_progress=on_progress, connector_factory=lambda: site,
            model_client=model if mode == "research" else None,
            model_settings=ModelSettings("https://synthetic.invalid/v1", "fake-key", "fake-model") if mode == "research" else None)
    monkeypatch.setattr(engine_module, "run_research", injected)
    monkeypatch.setenv("MODEL_API_BASE", "https://synthetic.invalid/v1")
    monkeypatch.setenv("MODEL_API_KEY", "fake-key")
    monkeypatch.setenv("MODEL_NAME", "fake-model")
    headers = {"Authorization": "Bearer " + settings.api_key}
    payload = {"mode": mode, "limits": {"max_notes": 1}}
    payload.update({"keywords": ["社会学 面经"]} if mode == "collect" else {"question": "总结社会学面经"})
    with TestClient(create_app(settings, store=store, enqueue=enqueue)) as client:
        response = client.post("/api/xhs/tasks", json=payload, headers=headers)
        assert response.status_code == 202
        task_id = response.json()["id"]
        assert site.calls == []  # HTTP submission did not run the task itself.
        reopened_queue, _ = build_queue(settings)
        reopened_queue.execute(reopened_queue.dequeue())
        result = client.get(f"/api/xhs/tasks/{task_id}", headers=headers).json()
    assert result["status"] == "succeeded"
    assert result["result"]["sources"][0]["detail_read"] is True
    assert "ephemeral-ref" not in json.dumps(result)
    assert "fake-key" not in json.dumps(result)
    assert TaskStore(settings.database).get(task_id).status == "succeeded"
    if mode == "research":
        assert len(model.requests) == 3
        assert "小红书保研资料调研" in str(model.requests[0]["messages"])
        assert result["result"]["skill"]["name"] == "xhs-research"
        assert len(result["result"]["skill"]["sha256"]) == 64
        assert "https://www.xiaohongshu.com/explore/synthetic-note" in result["result"]["answer"]
    else:
        assert not model.requests and result["result"]["answer"] is None


def test_cancelled_api_task_never_reaches_external_tools(tmp_path, monkeypatch):
    settings = Settings(tmp_path, "synthetic-api-token-for-this-test-only")
    queue, enqueue = build_queue(settings)
    async def must_not_run(*args, **kwargs):
        pytest.fail("cancelled queue item executed its engine")
    monkeypatch.setattr(engine_module, "run_research", must_not_run)
    headers = {"Authorization": "Bearer " + settings.api_key}
    with TestClient(create_app(settings, enqueue=enqueue)) as client:
        created = client.post("/api/xhs/tasks", headers=headers,
                              json={"mode": "collect", "keywords": ["合成"]}).json()
        client.post(f'/api/xhs/tasks/{created["id"]}/cancel', headers=headers)
        queue.execute(queue.dequeue())
        assert client.get(f'/api/xhs/tasks/{created["id"]}', headers=headers).json()["status"] == "cancelled"
