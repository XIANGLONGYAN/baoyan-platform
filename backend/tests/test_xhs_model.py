"""Offline behavior tests; no live model, MCP server or credentials required."""

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu.connector.model import (
    ModelConfigurationError,
    ModelProtocolError,
    ModelSettings,
    run_model,
)


def tool_call(name="xhs_search", arguments='{"keyword":"测试"}', call_id="call_1"):
    return SimpleNamespace(
        type="function", id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def response(content=None, calls=None, finish_reason="stop"):
    return SimpleNamespace(choices=[SimpleNamespace(
        finish_reason=finish_reason,
        message=SimpleNamespace(content=content, tool_calls=calls),
    )])


class FakeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return next(self.responses)


class FakeConnector:
    def __init__(self):
        self.calls = []
        self.in_flight = False

    def tool_definitions(self):
        return [{"type": "function", "function": {
            "name": name, "description": name,
            "parameters": {"type": "object", "properties": {}},
        }} for name in ("xhs_check_login", "xhs_search", "xhs_read_note")]

    async def call_tool(self, name, arguments):
        assert not self.in_flight, "Tool calls must be sequential"
        self.in_flight = True
        await asyncio.sleep(0)
        self.calls.append((name, arguments))
        self.in_flight = False
        if name not in {"xhs_check_login", "xhs_search", "xhs_read_note"}:
            return {"ok": False, "error": {"code": "UNKNOWN_TOOL", "message": "not allowed"}}
        return {"ok": True, "data": {"title": "untrusted note"}}


def run(responses, connector=None, **kwargs):
    model = FakeModel(responses)
    connector = connector or FakeConnector()
    result = asyncio.run(run_model(
        "用户的实际任务", connector=connector,
        model_client=model, model_name="configured-model", **kwargs,
    ))
    return result, model, connector


def test_tool_results_return_to_model_with_call_ids_and_final_answer():
    result, model, connector = run([
        response(calls=[tool_call(call_id="from_api")]), response("回答"),
    ])
    assert result.status == "completed"
    assert result.answer == "回答"
    assert result.model_rounds == 2
    assert result.tool_calls == 1
    assert connector.calls == [("xhs_search", {"keyword": "测试"})]
    sent = model.requests[1]
    assert sent["model"] == "configured-model"
    assert "parallel_tool_calls" not in sent
    assert sent["messages"][-1]["tool_call_id"] == "from_api"
    assert json.loads(sent["messages"][-1]["content"]) == {
        "ok": True, "data": {"title": "untrusted note"},
    }
    assert "untrusted source material" in sent["messages"][0]["content"]


def test_plain_answer_does_not_call_connector():
    result, _, connector = run([response("你好")])
    assert result.answer == "你好"
    assert result.tool_calls == 0
    assert connector.calls == []


def test_deepseek_thinking_config_and_reasoning_survive_tool_roundtrip():
    first = response(calls=[tool_call()])
    first.choices[0].message.reasoning_content = "private provider context"
    result, model, _ = run([first, response("依据正文整理完成")], thinking_mode="disabled")
    assert result.status == "completed"
    assert all(r["extra_body"] == {"thinking": {"type": "disabled"}} for r in model.requests)
    assert model.requests[1]["messages"][-2]["reasoning_content"] == "private provider context"
    assert "private provider context" not in result.answer
    settings = ModelSettings.from_env({
        "MODEL_API_BASE": "https://api.deepseek.com", "MODEL_API_KEY": "fake-key",
        "MODEL_NAME": "deepseek-flash", "MODEL_THINKING": "disabled",
    })
    assert settings.thinking_mode == "disabled"
    with pytest.raises(ModelConfigurationError):
        ModelSettings.from_env({
            "MODEL_API_BASE": "https://api.deepseek.com", "MODEL_API_KEY": "fake-key",
            "MODEL_NAME": "deepseek-flash", "MODEL_THINKING": "invalid",
        })


@pytest.mark.parametrize("name", ["unknown_tool", "publish_content", "like_feed"])
def test_unknown_and_write_names_are_rejected_by_connector(name):
    result, model, connector = run([
        response(calls=[tool_call(name=name)]), response("工具不支持此操作"),
    ])
    assert connector.calls[0][0] == name
    returned = json.loads(model.requests[1]["messages"][-1]["content"])
    assert returned["error"]["code"] == "UNKNOWN_TOOL"
    assert result.status == "completed"


@pytest.mark.parametrize("raw", [
    "{", "[]", "null", '"text"', '{"x":NaN}', '{"x":Infinity}', '{"x":1e999}',
    '{"x":1,"x":2}', '{"nested":{"x":1,"x":2}}', " " * 16_385,
])
def test_malformed_arguments_never_reach_connector(raw):
    result, model, connector = run([
        response(calls=[tool_call(arguments=raw)]), response("参数有误"),
    ])
    assert connector.calls == []
    returned = json.loads(model.requests[1]["messages"][-1]["content"])
    assert returned["error"]["code"] == "INVALID_ARGUMENTS"
    assert result.tool_calls == 1


def test_calls_are_serial_and_pending_calls_get_budget_error():
    calls = [tool_call(call_id=f"call_{number}") for number in range(3)]
    result, model, connector = run([response(calls=calls)], max_tool_calls=2)
    assert len(connector.calls) == 2
    assert len(model.requests) == 1
    assert result.status == "budget_exhausted"
    assert result.reason == "max_tool_calls"
    assert result.tool_calls == 2
    tool_messages = [message for message in result.messages if message["role"] == "tool"]
    assert [message["tool_call_id"] for message in tool_messages] == ["call_0", "call_1", "call_2"]
    assert json.loads(tool_messages[-1]["content"])["error"]["code"] == "TOOL_BUDGET_EXHAUSTED"


def test_exact_tool_budget_still_allows_final_answer():
    result, _, connector = run([
        response(calls=[tool_call()]), response("依据已读内容回答"),
    ], max_tool_calls=1)
    assert result.status == "completed"
    assert len(connector.calls) == 1


def test_round_budget_returns_explicit_incomplete_result():
    result, model, connector = run([
        response(calls=[tool_call(call_id="call_1")]),
        response(calls=[tool_call(call_id="call_2")]),
    ], max_rounds=2)
    assert len(model.requests) == len(connector.calls) == 2
    assert result.status == "budget_exhausted"
    assert result.reason == "max_rounds"
    assert result.answer is None
    assert result.messages[-1]["tool_call_id"] == "call_2"


def test_zero_tool_budget_executes_nothing():
    result, _, connector = run([response(calls=[tool_call()])], max_tool_calls=0)
    assert result.reason == "max_tool_calls"
    assert result.tool_calls == 0
    assert connector.calls == []


def test_truncated_answer_is_not_marked_complete():
    result, _, _ = run([response("部分回答", finish_reason="length")])
    assert result.status == "budget_exhausted"
    assert result.reason == "model_output_limit"


def test_duplicate_tool_call_ids_fail_before_any_execution():
    connector = FakeConnector()
    with pytest.raises(ModelProtocolError):
        run([response(calls=[tool_call(), tool_call()])], connector=connector)
    assert connector.calls == []


def test_transport_exception_text_is_not_sent_to_model():
    class BrokenConnector(FakeConnector):
        async def call_tool(self, name, arguments):
            raise RuntimeError("cookie=private-value")

    result, model, _ = run([
        response(calls=[tool_call()]), response("连接失败"),
    ], connector=BrokenConnector())
    assert "private-value" not in json.dumps(result.messages)
    assert json.loads(model.requests[1]["messages"][-1]["content"])["error"]["code"] == "TOOL_ERROR"


def test_config_requires_explicit_endpoint_key_and_model():
    with pytest.raises(ModelConfigurationError, match="MODEL_API_BASE, MODEL_API_KEY, MODEL_NAME"):
        ModelSettings.from_env({})
    settings = ModelSettings.from_env({
        "MODEL_API_BASE": "https://example.test/v1", "MODEL_API_KEY": "private-key",
        "MODEL_NAME": "configured-model",
    })
    assert settings.model == "configured-model"
    assert "private-key" not in repr(settings)


@pytest.mark.parametrize("url", [
    "file:///tmp/endpoint", "https://user:password@example.test/v1",
    "https://example.test/v1?api_key=secret", "https://example.test/v1#fragment",
    "http://example.test/v1", "http://192.168.1.2/v1", "http://0.0.0.0/v1",
    "http://[2001:db8::1]/v1", "http://localhost.example.test/v1",
    "https://example.test:99999/v1",
])
def test_invalid_or_credential_bearing_endpoint_rejected(url):
    with pytest.raises(ModelConfigurationError) as error:
        ModelSettings.from_env({
            "MODEL_API_BASE": url, "MODEL_API_KEY": "private-key", "MODEL_NAME": "model",
        })
    assert "private-key" not in str(error.value)
    assert "password" not in str(error.value)


@pytest.mark.parametrize("url", [
    "https://example.test/v1", "http://localhost:8000/v1",
    "http://127.0.0.1:8000/v1", "http://127.0.0.2/v1", "http://[::1]:8000/v1",
])
def test_https_and_loopback_model_endpoints_allowed(url):
    settings = ModelSettings.from_env({
        "MODEL_API_BASE": url, "MODEL_API_KEY": "fake-key", "MODEL_NAME": "model",
    })
    assert settings.api_base == url


@pytest.mark.parametrize("kwargs", [
    {"max_rounds": 0}, {"max_rounds": True}, {"max_tool_calls": -1},
])
def test_invalid_budgets_fail_before_requests(kwargs):
    with pytest.raises(ValueError):
        run([], **kwargs)


def test_installed_openai_sdk_serializes_tool_roundtrip_without_network():
    import httpx2
    from openai import AsyncOpenAI

    requests = []

    def handle(request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        requests.append(body)
        message = {"role": "assistant", "content": "SDK验证完成"}
        finish_reason = "stop"
        if len(requests) == 1:
            message = {
                "role": "assistant", "content": None,
                "tool_calls": [{
                    "id": "sdk_call_1", "type": "function",
                    "function": {"name": "xhs_check_login", "arguments": "{}"},
                }],
            }
            finish_reason = "tool_calls"
        return httpx2.Response(200, json={
            "id": "completion-test", "object": "chat.completion",
            "created": 0, "model": "configured-model",
            "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        })

    async def exercise():
        async with AsyncOpenAI(
            api_key="fake-key", base_url="https://example.test/v1", max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handle)),
        ) as client:
            return await run_model(
                "检查登录", connector=FakeConnector(), model_client=client,
                model_name="configured-model",
            )

    result = asyncio.run(exercise())
    assert result.status == "completed"
    assert result.answer == "SDK验证完成"
    assert len(requests) == 2
    assert requests[1]["messages"][-1]["tool_call_id"] == "sdk_call_1"
    assert "parallel_tool_calls" not in requests[0]
