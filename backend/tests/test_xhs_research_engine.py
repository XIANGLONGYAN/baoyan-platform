"""Bounded execution and real tool-loop tests; never contact a site or model API."""

import asyncio
import copy
from hashlib import sha256
from importlib.resources import files
import json
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu.connector.model import ModelConfigurationError, ModelSettings, SYSTEM_PROMPT
from baoyan.modules.xiaohongshu.note_url import note_page_url
from baoyan.modules.xiaohongshu.research.engine import run_research
from baoyan.modules.xiaohongshu.schemas import ResearchRequest
from baoyan.modules.xiaohongshu.research.skill import load_research_skill


SETTINGS = ModelSettings("https://example.test/v1", "test-key-not-a-secret", "test-model")


def response(content=None, calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(
        finish_reason="tool_calls" if calls else "stop",
        message=SimpleNamespace(content=content, tool_calls=calls),
    )])


def call(name, arguments, identifier):
    return SimpleNamespace(type="function", id=identifier, function=SimpleNamespace(
        name=name, arguments=json.dumps(arguments),
    ))


class FakeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class FakeConnector:
    def __init__(self, searches=None, failures=(), login="logged_in", open_token=None, detail_token=None):
        self.searches = searches or {"新闻传播": ["note-a", "note-b"]}
        self.failures = set(failures)
        self.calls = []
        self.login = login
        self.open_token = open_token
        self.detail_token = detail_token
        self.entered = False
        self.closed = False

    async def __aenter__(self):
        self.entered = True
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def call_tool(self, name, arguments):
        self.calls.append((name, copy.deepcopy(arguments)))
        if name == "xhs_check_login":
            return {"ok": True, "data": {"status": self.login}}
        if name == "xhs_search":
            return {"ok": True, "data": {"notes": [{
                "note_id": note_id, "note_ref": "ref-" + note_id,
                "title": "标题" + note_id,
                "source_url": note_page_url(note_id, self.open_token) if self.open_token else "https://untrusted.example/ignored",
            } for note_id in self.searches.get(arguments["keyword"], [])]}}
        assert name == "xhs_read_note"
        note_id = arguments["note_ref"].removeprefix("ref-")
        if note_id in self.failures:
            return {"ok": False, "error": {"code": "UPSTREAM_FAILURE", "message": "secret=do-not-echo"}}
        detail = {
            "note_id": note_id, "title": "详情" + note_id,
            "text": "这是作者记录的 2025 年专业面试经历。", "upstream_time": 1750000000000,
            "image_urls": ["https://images.example/a.png?format=webp&xsec_token=do-not-save"],
            "images_read": True,
        }
        refreshed = self.detail_token or self.open_token
        if refreshed:
            detail["source_url"] = note_page_url(note_id, refreshed)
        return {"ok": True, "data": detail}


def request(**kwargs):
    return ResearchRequest(mode="collect", keywords=["新闻传播"], **kwargs)


def execute(req, connector=None, model=None, **kwargs):
    connector = connector or FakeConnector()
    outcome = asyncio.run(run_research(
        req, connector_factory=lambda: connector,
        model_client=model, model_settings=SETTINGS if model else None, **kwargs,
    ))
    return outcome, connector


def response_message(text, phase="final_answer"):
    return SimpleNamespace(type="message", phase=phase, content=[
        SimpleNamespace(type="output_text", text=text),
    ])


def test_openai_responses_reuses_research_tools_and_citations(monkeypatch):
    monkeypatch.setenv("XHS_OPENAI_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    reasoning = SimpleNamespace(type="reasoning", encrypted_content="synthetic")

    def tool_item(name, arguments, call_id):
        return SimpleNamespace(type="function_call", call_id=call_id, name=name,
                               arguments=json.dumps(arguments))

    def round_response(output):
        return SimpleNamespace(status="completed", output=output)

    model = FakeModel([
        round_response([reasoning, tool_item("xhs_search", {"keyword": "新闻传播"}, "search")]),
        round_response([tool_item("xhs_read_note", {"note_ref": "ref-note-a"}, "read")]),
        round_response([
            response_message("正在核对来源。[source:preliminary]", phase="commentary"),
            response_message("作者记录了专业面试经历。[source:note-a]"),
        ]),
    ])
    client = SimpleNamespace(responses=SimpleNamespace(create=model.create))
    connector = FakeConnector()
    outcome = asyncio.run(run_research(
        ResearchRequest(mode="research", question="新闻传播面试", model_choice="gpt-6.2-sol"),
        connector_factory=lambda: connector, model_client=client,
    ))
    assert outcome.status == "succeeded"
    assert outcome.result.counts.model_rounds == 3
    assert outcome.result.counts.notes_read == 1
    assert "[来源：note-a]" in outcome.result.answer
    assert "正在核对来源" not in outcome.result.answer
    first, second, final = model.requests
    assert first["model"] == "gpt-6.2-sol"
    assert first["store"] is False and first["parallel_tool_calls"] is False
    assert first["include"] == ["reasoning.encrypted_content"]
    assert first["input"][0]["role"] == "developer"
    assert any(tool["name"] == "xhs_search" for tool in first["tools"])
    assert second["input"][2].encrypted_content == reasoning.encrypted_content
    assert second["input"][-1]["call_id"] == "search"
    assert final["input"][-1]["call_id"] == "read"


def test_openai_responses_collect_summary_keeps_sources_and_tools_disabled(monkeypatch):
    monkeypatch.setenv("XHS_OPENAI_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    model = FakeModel([SimpleNamespace(status="completed", output=[
        response_message("作者记录了一次面试。[source:note-a]"),
    ])])
    client = SimpleNamespace(responses=SimpleNamespace(create=model.create))
    connector = FakeConnector()
    outcome = asyncio.run(run_research(
        request(summarize=True, model_choice="gpt-6.2-sol"), connector_factory=lambda: connector, model_client=client,
    ))
    assert outcome.status == "succeeded"
    assert outcome.result.counts.model_rounds == 1
    assert model.requests[0]["tools"] == []
    assert any(source.note_id == "note-a" and source.detail_read for source in outcome.result.sources)


def test_collect_deduplicates_stable_sources_and_retains_each_query():
    connector = FakeConnector(searches={"新闻传播": ["note-a", "note-b"], "面经": ["note-b", "note-c"]})
    snapshots = []

    async def progress(stage, result):
        snapshots.append((stage, result))

    req = ResearchRequest(mode="collect", keywords=["新闻传播", "面经"], limits={"max_notes": 3})
    outcome, _ = execute(req, connector, on_progress=progress)
    assert outcome.status == "succeeded"
    assert connector.entered and connector.closed
    assert len(outcome.result.sources) == outcome.result.counts.notes_read == 3
    assert outcome.result.sources[1].queries == ["新闻传播", "面经"]
    assert [name for name, _ in connector.calls].count("xhs_read_note") == 3
    assert "ref-note" not in outcome.result.model_dump_json()
    assert outcome.result.sources[0].source_url == "https://www.xiaohongshu.com/explore/note-a"
    assert outcome.result.sources[0].images_read is False
    assert outcome.result.sources[0].image_urls == ["https://images.example/a.png?format=webp"]
    assert outcome.result.sources[0].published_at_raw == 1750000000000
    # Old snapshots stay unchanged even as later reads mutate the active result.
    first_candidate = next(result for _, result in snapshots if result.sources)
    assert len(first_candidate.sources) == 1
    assert first_candidate.sources[0].detail_read is False
    assert any(sum(source.detail_read for source in result.sources) == 1 for _, result in snapshots)


def test_collect_never_needs_model_configuration(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("collect must not look up model settings")
    monkeypatch.setattr(ModelSettings, "from_env", fail)
    outcome, _ = execute(request())
    assert outcome.status == "succeeded"
    assert outcome.result.skill is None


def test_missing_model_configuration_fails_before_connecting(monkeypatch):
    def missing(*args, **kwargs):
        raise ModelConfigurationError("缺少模型配置：MODEL_NAME")
    monkeypatch.setattr(ModelSettings, "from_env", missing)
    outcome, connector = execute(ResearchRequest(question="查面经"))
    assert outcome.status == "failed"
    assert outcome.error.code == "MODEL_CONFIGURATION"
    assert not connector.entered


def test_logged_out_does_not_search():
    outcome, connector = execute(request(), FakeConnector(login="not_logged_in"))
    assert outcome.status == "failed" and outcome.error.code == "LOGIN_REQUIRED"
    assert [name for name, _ in connector.calls] == ["xhs_check_login"]


def test_partial_read_failure_preserves_success_and_hides_upstream_message():
    outcome, _ = execute(request(), FakeConnector(failures=["note-b"]))
    assert outcome.status == "partial"
    assert outcome.result.counts.notes_read == 1
    assert outcome.result.sources[1].detail_error == "UPSTREAM_FAILURE"
    assert "do-not-echo" not in outcome.model_dump_json()


def test_empty_collect_search_is_successful_empty_query_not_research_evidence():
    outcome, _ = execute(request(), FakeConnector(searches={"新闻传播": []}))
    assert outcome.status == "succeeded"
    assert outcome.error is None
    assert outcome.result.answer is None
    assert outcome.result.sources == []
    assert [warning.code for warning in outcome.result.warnings] == ["NO_RESULTS"]


@pytest.mark.parametrize("login_behavior", ["unknown", "transport-error"])
def test_login_check_uncertainty_does_not_prevent_bounded_search(login_behavior):
    class UncertainLogin(FakeConnector):
        async def call_tool(self, name, arguments):
            if name == "xhs_check_login" and login_behavior == "transport-error":
                self.calls.append((name, arguments))
                return {"ok": False, "error": {"code": "UPSTREAM_FAILURE", "message": "MustWaitLoad"}}
            return await super().call_tool(name, arguments)

    outcome, connector = execute(request(), UncertainLogin(login="unknown"))
    assert outcome.status == "partial"
    assert outcome.error is None
    assert outcome.result.counts.notes_read == 2
    assert any(name == "xhs_search" for name, _ in connector.calls)
    assert "LOGIN_CHECK_UNAVAILABLE" in {warning.code for warning in outcome.result.warnings}
    assert "LOGIN_REQUIRED" not in outcome.model_dump_json()


def test_empty_research_query_keeps_no_claimed_answer():
    model = FakeModel([
        response(calls=[call("xhs_search", {"keyword": "新闻传播"}, "s1")]),
        response("本次搜索未取得匹配资料。"),
    ])
    outcome, _ = execute(ResearchRequest(question="查面经"),
                         FakeConnector(searches={"新闻传播": []}), model=model)
    assert outcome.status == "partial"
    assert outcome.error is None
    assert outcome.result.answer is None
    assert "NO_RESULTS" in {warning.code for warning in outcome.result.warnings}


def test_failed_search_does_not_become_successful_empty_result():
    class BrokenSearch(FakeConnector):
        async def call_tool(self, name, arguments):
            if name == "xhs_search":
                return {"ok": False, "error": {"code": "UPSTREAM_FAILURE", "message": "failed"}}
            return await super().call_tool(name, arguments)

    outcome, _ = execute(request(), BrokenSearch())
    assert outcome.status == "failed"
    assert outcome.error.code == "UPSTREAM_FAILURE"
    assert "NO_RESULTS" not in {warning.code for warning in outcome.result.warnings}


def research_model(answer="准备专业面试。[source:note-a]"):
    return FakeModel([
        response(calls=[call("xhs_search", {"keyword": "新闻传播"}, "search")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-a"}, "read")]),
        response(answer),
    ])


def test_research_runs_real_loop_with_bundled_skill_and_checked_citations():
    model = research_model()
    outcome, connector = execute(ResearchRequest(question="整理新闻传播面经"), model=model)
    assert outcome.status == "succeeded"
    system = model.requests[0]["messages"][0]["content"]
    assert system.startswith(SYSTEM_PROMPT)
    assert load_research_skill().instructions in system
    assert outcome.result.skill == load_research_skill().version
    assert outcome.result.answer == "准备专业面试。[来源：note-a](https://www.xiaohongshu.com/explore/note-a)"
    assert outcome.result.counts.model_rounds == 3
    assert outcome.result.counts.tool_calls == len(connector.calls) == 3
    assert json.loads(model.requests[2]["messages"][-1]["content"])["data"]["detail_read"] is True


def test_research_citation_uses_the_openable_note_link():
    token = "CITETOKENCITETOKENCITETOKENCITETOKEN="
    outcome, _ = execute(
        ResearchRequest(question="整理新闻传播面经"),
        FakeConnector(open_token=token),
        model=research_model(),
    )
    assert outcome.status == "succeeded"
    assert outcome.result.answer == "准备专业面试。[来源：note-a](" + note_page_url("note-a", token) + ")"
    assert "do-not-save" not in outcome.result.model_dump_json()


def test_detail_refreshes_the_stored_note_link():
    search_token = "SEARCHTOKENSEARCHTOKENSEARCHTOKENSEARCH="
    detail_token = "DETAILTOKENDETAILTOKENDETAILTOKENDETAIL="
    outcome, _ = execute(request(), FakeConnector(open_token=search_token, detail_token=detail_token))
    assert outcome.result.sources[0].source_url == note_page_url("note-a", detail_token)
    assert search_token not in outcome.result.sources[0].source_url


@pytest.mark.parametrize("answer", [
    "具体结论，没有引用。",
    "编造引用。[source:not-read]",
    "只在搜索列表出现。[source:note-b]",
    "引用有效但夹带另一引用。[source:note-a] [source:bad/id]",
    "引用有效但链接未核验。[source:note-a] https://outside.example/admission",
    "引用有效但假冒帖子链接。[source:note-a] https://www.xiaohongshu.com/explore/other",
])
def test_fabricated_or_unread_citations_and_urls_are_not_published(answer):
    outcome, _ = execute(ResearchRequest(question="查面经"), model=research_model(answer))
    assert outcome.status == "partial"
    assert outcome.result.answer is None
    assert outcome.result.counts.notes_read == 1


def test_model_claiming_to_search_without_evidence_fails():
    model = FakeModel([response("查到面经了。[source:imaginary]")])
    outcome, _ = execute(ResearchRequest(question="查面经"), model=model)
    assert outcome.status == "failed"
    assert not outcome.result.sources
    assert outcome.result.answer is None


def test_research_search_and_read_budgets_are_enforced_before_connector():
    model = FakeModel([
        response(calls=[call("xhs_search", {"keyword": "新闻传播", "limit": 20}, "s1")]),
        response(calls=[call("xhs_search", {"keyword": "more"}, "s2")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-a"}, "r1")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-b"}, "r2")]),
        response("内容。[source:note-a]"),
    ])
    outcome, connector = execute(ResearchRequest(question="查面经", limits={
        "max_searches": 1, "max_notes": 1,
    }), model=model)
    assert outcome.status == "partial"
    assert outcome.result.counts.searches == outcome.result.counts.notes_read == 1
    assert len(connector.calls) == 3
    assert connector.calls[1][1]["limit"] == 1
    assert "SEARCH_BUDGET_EXHAUSTED" in {warning.code for warning in outcome.result.warnings}


def test_note_read_attempt_budget_counts_failed_reads():
    model = FakeModel([
        response(calls=[call("xhs_search", {"keyword": "新闻传播"}, "s1")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-a"}, "r1")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-a"}, "r2")]),
        response("没有可读结果"),
    ])
    outcome, connector = execute(ResearchRequest(question="查面经", limits={"max_notes": 1}),
                                 FakeConnector(failures=["note-a"]), model=model)
    assert outcome.status == "failed"
    assert [name for name, _ in connector.calls].count("xhs_read_note") == 1
    assert "NOTE_BUDGET_EXHAUSTED" in {warning.code for warning in outcome.result.warnings}


def test_collect_tool_budget_is_a_hard_limit():
    outcome, connector = execute(request(limits={"max_tool_calls": 2}))
    assert len(connector.calls) == 2
    assert outcome.status == "failed"
    assert outcome.result.counts.tool_calls == 2


def test_model_cannot_read_arbitrary_reference_or_call_write_tools():
    model = FakeModel([
        response(calls=[call("xhs_read_note", {"note_ref": "invented"}, "bad-ref")]),
        response(calls=[call("publish_content", {"text": "do not publish"}, "write")]),
        response("失败"),
    ])
    outcome, connector = execute(ResearchRequest(question="查面经"), model=model)
    assert outcome.status == "failed"
    assert [name for name, _ in connector.calls] == ["xhs_check_login"]


def test_collect_summary_uses_only_saved_evidence_without_exposing_tools():
    model = FakeModel([response("已有资料。[source:note-a]")])
    outcome, connector = execute(request(summarize=True), model=model)
    assert outcome.status == "succeeded"
    assert "tools" not in model.requests[0]
    assert "仅总结" in model.requests[0]["messages"][1]["content"]
    assert "detail_read" in model.requests[0]["messages"][1]["content"]
    assert len(connector.calls) == 4


def test_summary_failure_keeps_acquired_sources_as_partial():
    model = FakeModel([RuntimeError("api-key=private-provider-text")])
    outcome, _ = execute(request(summarize=True), model=model)
    assert outcome.status == "partial"
    assert outcome.result.counts.notes_read == 2
    assert outcome.result.answer is None
    assert outcome.error.code == "EXECUTION_FAILURE"
    assert "private-provider-text" not in outcome.model_dump_json()


def test_mismatched_detail_identity_cannot_be_saved_or_cited():
    class WrongNote(FakeConnector):
        async def call_tool(self, name, arguments):
            response = await super().call_tool(name, arguments)
            if name == "xhs_read_note":
                response["data"]["note_id"] = "different-note"
            return response

    outcome, _ = execute(ResearchRequest(question="查面经"), WrongNote(), model=research_model())
    assert outcome.status == "failed"
    assert outcome.result.answer is None
    assert not any(source.detail_read for source in outcome.result.sources)
    assert outcome.result.sources[0].detail_error == "INVALID_TOOL_RESPONSE"


def test_summary_cannot_acquire_more_even_if_model_asks():
    model = FakeModel([response(calls=[call("xhs_search", {"keyword": "new"}, "s1")])])
    outcome, connector = execute(request(summarize=True), model=model)
    assert outcome.status == "partial"
    assert [name for name, _ in connector.calls].count("xhs_search") == 1
    assert outcome.result.counts.notes_read == 2
    assert outcome.result.answer is None


def test_model_invalid_json_attempts_consume_total_tool_budget():
    malformed = call("xhs_search", {}, "invalid")
    malformed.function.arguments = "not json"
    model = FakeModel([
        response(calls=[malformed]),
        response(calls=[call("xhs_search", {"keyword": "新闻传播"}, "too-many")]),
    ])
    outcome, connector = execute(ResearchRequest(question="查面经", limits={"max_tool_calls": 2}), model=model)
    assert outcome.status == "failed"
    assert len(connector.calls) == 1  # Only initial login; JSON failure used remaining budget.
    assert outcome.result.counts.tool_calls == 2


def test_comment_acquisition_is_not_advertised_or_executed():
    model = FakeModel([
        response(calls=[call("xhs_search", {"keyword": "新闻传播"}, "s1")]),
        response(calls=[call("xhs_read_note", {"note_ref": "ref-note-a", "include_comments": True}, "r1")]),
        response("没读到"),
    ])
    outcome, connector = execute(ResearchRequest(question="查面经"), model=model)
    read_tool = next(tool for tool in model.requests[0]["tools"] if tool["function"]["name"] == "xhs_read_note")
    assert set(read_tool["function"]["parameters"]["properties"]) == {"note_ref"}
    assert [name for name, _ in connector.calls].count("xhs_read_note") == 0
    assert outcome.status == "failed"


def test_cancellation_propagates_after_source_snapshot_and_closes_connector():
    connector = FakeConnector()
    snapshots = []

    async def progress(stage, result):
        snapshots.append(result)
        if any(source.detail_read for source in result.sources):
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        execute(request(), connector, on_progress=progress)
    assert connector.closed
    assert snapshots[-1].sources[0].detail_read is True
    assert snapshots[-1].counts.notes_read == 1


def test_provider_failure_on_second_request_keeps_attempt_counters():
    model = FakeModel([
        response(calls=[
            call("xhs_search", {"keyword": "新闻传播"}, "s1"),
            call("xhs_read_note", {"note_ref": "ref-note-a"}, "r1"),
        ]),
        RuntimeError("provider failed with api-key=private"),
    ])
    snapshots = []

    async def progress(stage, result):
        snapshots.append(result)

    outcome, connector = execute(ResearchRequest(question="查面经"), model=model, on_progress=progress)
    assert outcome.status == "partial"
    assert outcome.error.code == "EXECUTION_FAILURE"
    assert outcome.result.counts.model_rounds == 2
    assert outcome.result.counts.tool_calls == len(connector.calls) == 3
    assert snapshots[-1].counts.model_rounds == 2
    assert snapshots[-1].counts.tool_calls == 3
    assert snapshots[-1].counts.notes_read == 1
    assert "api-key" not in outcome.model_dump_json()


def test_cancellation_during_first_provider_request_persists_round_attempt():
    async def exercise():
        provider_entered = asyncio.Event()
        snapshots = []
        connector = FakeConnector()

        class PendingModel:
            def __init__(self):
                self.chat = SimpleNamespace(completions=self)

            async def create(self, **kwargs):
                provider_entered.set()
                await asyncio.Future()

        async def progress(stage, result):
            snapshots.append(result)

        task = asyncio.create_task(run_research(
            ResearchRequest(question="查面经"), connector_factory=lambda: connector,
            model_client=PendingModel(), model_settings=SETTINGS, on_progress=progress,
        ))
        await asyncio.wait_for(provider_entered.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert connector.closed
        assert snapshots[-1].counts.model_rounds == 1
        assert snapshots[-1].counts.tool_calls == 1  # Login check was already attempted.

    asyncio.run(exercise())


def test_malformed_tool_attempt_is_persisted_before_next_provider_failure():
    malformed = call("xhs_search", {}, "malformed")
    malformed.function.arguments = "not-json"
    model = FakeModel([
        response(calls=[malformed]),
        RuntimeError("provider failed"),
    ])
    snapshots = []

    async def progress(stage, result):
        snapshots.append(result)

    outcome, connector = execute(ResearchRequest(question="查面经"), model=model, on_progress=progress)
    assert outcome.status == "failed"
    assert outcome.error.code == "EXECUTION_FAILURE"
    assert outcome.result.counts.model_rounds == 2
    assert outcome.result.counts.tool_calls == 2
    assert len(connector.calls) == 1
    assert any(snapshot.counts.model_rounds == 1 and snapshot.counts.tool_calls == 2
               for snapshot in snapshots)


def test_collect_summary_provider_attempt_preserves_existing_tool_counts():
    model = FakeModel([RuntimeError("provider failed")])
    outcome, connector = execute(request(summarize=True), model=model)
    assert outcome.status == "partial"
    assert outcome.result.counts.model_rounds == 1
    assert outcome.result.counts.tool_calls == len(connector.calls) == 4


def test_bundled_skill_is_loaded_from_package_not_current_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    skill = load_research_skill()
    source = files("baoyan.modules.xiaohongshu").joinpath("skills/xhs-research/SKILL.md").read_bytes()
    assert skill.version.name == "xhs-research"
    assert skill.version.sha256 == sha256(source).hexdigest()
    assert skill.instructions.encode("utf-8") == source


@pytest.mark.parametrize('code',['VERIFICATION_REQUIRED','UPSTREAM_TIMEOUT','UPSTREAM_RATE_LIMITED'])
def test_blocked_search_stops_further_keywords_and_reports_the_actual_cause(code):
    class BlockedSearch(FakeConnector):
        async def call_tool(self,name,args):
            if name=='xhs_search':
                self.calls.append((name,args));return {'ok':False,'error':{'code':code,'message':'private-token-not-for-output'}}
            return await super().call_tool(name,args)
    connector=BlockedSearch()
    req=ResearchRequest(mode='collect',keywords=['新闻传播','法学'],limits={'max_searches':2})
    outcome,_=execute(req,connector)
    assert outcome.status=='failed' and outcome.error.code==code
    assert sum(name=='xhs_search' for name,_ in connector.calls)==1
    assert 'NO_RESULTS' not in {w.code for w in outcome.result.warnings}
    assert 'private-token-not-for-output' not in outcome.model_dump_json()


def test_login_check_timeout_still_allows_one_bounded_successful_search():
    class SlowStatus(FakeConnector):
        async def call_tool(self,name,args):
            if name=='xhs_check_login':return {'ok':False,'error':{'code':'UPSTREAM_TIMEOUT','message':'safe'}}
            return await super().call_tool(name,args)
    outcome,connector=execute(request(),SlowStatus())
    assert outcome.result.counts.notes_read==2 and outcome.error is None
    assert any(name=='xhs_search' for name,_ in connector.calls)


@pytest.mark.parametrize("mode", ["collect", "research"])
def test_model_sees_bare_urls_in_prompt_and_tool_results(mode):
    signed = note_page_url("note-a", "fixture_access_token", "pc_feed")

    class LinkedText(FakeConnector):
        async def call_tool(self, name, arguments):
            result = await super().call_tool(name, arguments)
            if name == "xhs_search":
                result["data"]["notes"][0]["title"] += " " + signed
            elif name == "xhs_read_note":
                result["data"]["text"] += " fixture_access_token " + signed
            return result

    if mode == "collect":
        req = request(summarize=True)
        model = FakeModel([response("摘要 " + note_page_url("note-a", None) + " [source:note-a]")])
    else:
        req = ResearchRequest(question="研究 " + signed)
        model = research_model()
    outcome, _ = execute(req, LinkedText(open_token="fixture_access_token"), model=model)
    assert outcome.status == "succeeded"
    payload = json.dumps(model.requests)
    assert "xsec_token" not in payload
    assert "fixture_access_token" not in payload
    assert note_page_url("note-a", None) in payload
    assert note_page_url("note-a", "fixture_access_token") in outcome.result.answer
    if mode == "collect":
        assert outcome.result.answer.count(note_page_url("note-a", "fixture_access_token")) == 2
