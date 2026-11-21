import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def replay_module(monkeypatch):
    examples = Path(__file__).parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    monkeypatch.delitem(sys.modules, "model_session_config", raising=False)
    spec = importlib.util.spec_from_file_location("tested_replay_dataset", examples / "xhs_replay_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_case(module, case_id, mentor, note_id):
    payload = {"target": {"school": "school", "name": mentor}, "note_id": note_id,
               "body": "body", "threads": [{"id": 0, "texts": ["原文信息"], "parent_context": ""}]}
    return {"case_id": case_id, "note_id": note_id, "input": payload,
            "input_sha256": module.digest(payload), "reference_event_ids": ["event-" + case_id]}


def make_event(module, case):
    output = {"items": [{"id": 0, "label": "other", "target_match": "uncertain", "quality": 1,
        "quote": "原文信息", "firsthand_quote": "", "target_basis": "", "reason": "归属待核实", "duplicate_of": None}]}
    return {"event_id": "event-" + case["case_id"], "input": case["input"], "output": output,
            "input_sha256": module.digest(case["input"]), "output_sha256": module.digest(output),
            "parent_event_ids": []}


def test_partitions_keep_shared_teacher_and_note_together(replay_module):
    module = replay_module
    cases = [make_case(module, "a", "teacher1", "note1"), make_case(module, "b", "teacher1", "note2"),
             make_case(module, "c", "teacher2", "note2"), make_case(module, "d", "teacher3", "note3")]
    splits = module.grouped_splits(cases)
    assert splits["a"] == splits["b"] == splits["c"]
    assert splits["d"] != splits["a"]


def test_sanitizer_removes_credentials_and_preserves_evidence(replay_module):
    cleaned = replay_module.sanitize({"api_key": "synthetic-secret", "xsecToken": "synthetic-access",
        "body": "原文信息 https://example.test/n?xsec_token=synthetic-access&public=1"})
    text = json.dumps(cleaned, ensure_ascii=False)
    assert "synthetic-secret" not in text and "synthetic-access" not in text
    assert "原文信息" in text and "public=1" in text


def test_frozen_files_detect_tampering_and_support_offline_replay(replay_module, tmp_path):
    module = replay_module
    case = make_case(module, "a", "teacher", "note")
    event = make_event(module, case)
    module.freeze(tmp_path, [case], [event], {}, [])
    summary = module.replay(tmp_path, "all")
    assert summary["completed_cases"] == 1
    assert summary["xhs_requests"] == summary["api_calls"] == 0
    assert summary["human_gold_label_accuracy"] is None
    assert summary["positive_recall"] is None
    assert summary["baseline_label_agreement"] == 1
    with (tmp_path / "cases.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("{}\n")
    with pytest.raises(ValueError, match="Frozen file"):
        module.verify_dataset(tmp_path)


def test_new_evidence_cannot_silently_replace_the_frozen_set(replay_module, tmp_path):
    module = replay_module
    case = make_case(module, "a", "teacher", "note")
    module.freeze(tmp_path, [case], [make_event(module, case)], {}, [])
    other = make_case(module, "b", "other", "othernote")
    with pytest.raises(ValueError, match="frozen set"):
        module.freeze(tmp_path, [other], [make_event(module, other)], {}, [])


def test_predictions_for_different_input_are_rejected(replay_module):
    module = replay_module
    case = make_case(module, "a", "teacher", "note")
    event = make_event(module, case)
    prediction = {"case_id": "a", "input_sha256": "wrong-input", "output": event["output"]}
    with pytest.raises(ValueError, match="different input"):
        module.summarize([case], [prediction], [event])


def test_reject_everything_cannot_score_positive_recall_as_success(replay_module):
    module = replay_module
    case = make_case(module, "a", "teacher", "note")
    event = make_event(module, case)
    result = module.summarize([case], [{"case_id": "a", "input_sha256": case["input_sha256"],
        "output": event["output"]}], [event], [{"case_id": "a", "item_id": 0, "label": "lead"}])
    assert result["baseline_label_agreement"] == 1
    assert result["positive_recall"] == 0
    assert result["human_gold_label_accuracy"] == 0


def test_modified_prediction_cannot_reuse_original_output_hash(replay_module):
    module = replay_module
    case = make_case(module, "a", "teacher", "note")
    event = make_event(module, case)
    modified = {"items": []}
    with pytest.raises(ValueError, match="output hash"):
        module.summarize([case], [{"case_id": "a", "input_sha256": case["input_sha256"],
            "output": modified, "output_sha256": event["output_sha256"]}], [event])


def test_selection_can_be_replayed_from_frozen_search_cards(replay_module):
    events = [{"event_id": "search", "stage": "search", "input": {
        "target": {"id": "M001"}, "strategy": "short"}, "output": {"cards": [
            {"note_id": "a" * 24, "title": "其他", "full_name_in_title": False},
            {"note_id": "b" * 24, "title": "老师求评", "full_name_in_title": True}]}},
        {"event_id": "select", "stage": "select_note", "input": {"query_id": "M001:short"},
         "output": {"note_id": "b" * 24}, "parent_event_ids": ["search"]}]
    assert replay_module.replay_selection(events) == {"recorded_selections": 1, "reproduced_selections": 1}


def test_api_failure_is_checkpointed_and_resume_skips_completed_case(replay_module, monkeypatch, tmp_path):
    import types
    from urllib.error import HTTPError
    module = replay_module
    cases = [make_case(module, key, key, key) for key in ("a", "b")]
    events = [make_event(module, case) for case in cases]
    module.freeze(tmp_path, cases, events, {}, [])
    config = {"provider": "OpenAI", "model": "gpt-6.1-sol", "base_url": "https://example.test", "api_key": "synthetic"}
    monkeypatch.setitem(sys.modules, "local_model_credentials", types.SimpleNamespace(
        config_path=lambda: tmp_path / "config", load_config=lambda path: dict(config)))
    calls = []
    fail = True
    def request(config, system, user, response_metadata):
        nonlocal fail
        payload = json.loads(user)
        key = payload["target"]["name"]
        calls.append(key)
        if key == "b" and fail:
            fail = False
            raise HTTPError("https://example.test", 502, "failed", {}, None)
        response_metadata.update(model="gpt-6.1-sol", id="synthetic-response")
        return events[0]["output"], {"total_tokens": 5}
    monkeypatch.setitem(sys.modules, "model_session_config", types.SimpleNamespace(request_json=request))
    prompt = tmp_path / "candidate.txt"
    prompt.write_text("Judge JSON", encoding="utf-8")
    run_id = "a" * 16
    with pytest.raises(HTTPError):
        module.replay(tmp_path, "all", prompt_file=prompt, resume=run_id)
    saved = module.read_json(tmp_path / "runs" / run_id / "summary.json")
    assert saved["status"] == "needs_attention" and saved["completed_cases"] == 1
    result = module.replay(tmp_path, "all", prompt_file=prompt, resume=run_id)
    assert calls == ["a", "b", "b"]
    assert result["status"] == "complete" and result["total_tokens"] == 10
