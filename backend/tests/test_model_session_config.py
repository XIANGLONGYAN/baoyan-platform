import importlib.util
import io
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    "tested_model_config", Path(__file__).parents[1] / "examples" / "model_session_config.py")
config_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config_module)


@pytest.mark.parametrize(("finish_reason", "content"), [
    ("length", '{"items":['), ("stop", "invalid JSON"),
])
def test_bad_output_preserves_usage_and_finish_reason(monkeypatch, finish_reason, content):
    def response(request, **kwargs):
        payload = json.loads(request.data)
        assert payload["max_tokens"] == 8192
        return io.BytesIO(json.dumps({
            "choices": [{"message": {"content": content}, "finish_reason": finish_reason}],
            "usage": {"total_tokens": 23},
        }).encode())
    monkeypatch.setattr(config_module.urllib.request, "urlopen", response)
    config = {"provider": "DeepSeek", "model": "deepseek-v4-pro",
              "api_key": "synthetic", "base_url": "https://example.test"}
    with pytest.raises(config_module.ModelOutputError) as error:
        config_module.request_json(config, "Return JSON", "test")
    assert error.value.usage["total_tokens"] == 23
    assert error.value.finish_reason == finish_reason


def test_responses_preserves_developer_instruction_and_served_model(monkeypatch):
    def response(request, **kwargs):
        payload = json.loads(request.data)
        assert "instructions" not in payload
        assert payload["input"] == [{"role": "developer", "content": "Judge JSON"},
                                    {"role": "user", "content": "comment"}]
        assert payload["reasoning"]["effort"] == "medium"
        assert payload["store"] is False
        return io.BytesIO(json.dumps({"id": "synthetic", "model": "gpt-6.1-sol", "status": "completed",
            "output": [{"content": [{"type": "output_text", "text": '{"ok":true}'}]}],
            "usage": {"total_tokens": 10}}).encode())
    monkeypatch.setattr(config_module.urllib.request, "urlopen", response)
    metadata = {}
    config = {"provider": "OpenAI", "model": "gpt-6.1-sol", "api_key": "synthetic", "base_url": "https://example.test"}
    result, usage = config_module.request_json(config, "Judge JSON", "comment", response_metadata=metadata)
    assert result == {"ok": True}
    assert usage["total_tokens"] == 10
    assert metadata["model"] == "gpt-6.1-sol"


def test_deepseek_comparison_parameters_are_explicit(monkeypatch):
    def response(request, **kwargs):
        payload = json.loads(request.data)
        assert payload["reasoning_effort"] == "medium"
        assert payload["max_tokens"] == 1234
        return io.BytesIO(json.dumps({"model": "deepseek-v4-pro", "choices": [{
            "message": {"content": '{"ok":true}'}, "finish_reason": "stop"}], "usage": {}}).encode())
    monkeypatch.setattr(config_module.urllib.request, "urlopen", response)
    result, _ = config_module.request_json({"provider": "DeepSeek", "model": "deepseek-v4-pro",
        "base_url": "https://example.test", "api_key": "synthetic", "reasoning_effort": "medium",
        "max_output_tokens": 1234}, "JSON", "test")
    assert result["ok"]
