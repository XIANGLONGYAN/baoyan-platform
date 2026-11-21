import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def explorer(monkeypatch):
    examples = Path(__file__).parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    monkeypatch.delitem(sys.modules, "model_session_config", raising=False)
    spec = importlib.util.spec_from_file_location("tested_explorer", examples / "gpt_comment_explorer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_specific_report_can_be_retained_without_student_identity(explorer):
    item = {"target_match": "confirmed", "quality": 3, "label": "lead", "quote_valid": True,
            "quote": "每周讨论一次实验", "target_basis": "唯一全名与院系匹配", "duplicate_of": None}
    assert explorer.confirmed_useful(item)
    assert not explorer.confirmed_useful({**item, "target_match": "uncertain"})
    assert not explorer.confirmed_useful({**item, "quality": 1})
    assert not explorer.confirmed_useful({**item, "quote_valid": False})


def test_search_profile_keeps_department_and_direction(explorer, tmp_path):
    roster = tmp_path / "roster.json"
    roster.write_text(json.dumps({"mentors": {"M001": {
        "id": "M001", "name": "synthetic", "institution": "school", "department": "chemistry",
        "directions": "catalysis", "sources": [{"name_in_body": True, "title": "review", "text_excerpt": "quote"}]}}}), encoding="utf-8")
    profile = explorer.profiles(roster)[0]
    assert profile["department"] == "chemistry"
    assert profile["directions"] == "catalysis"
    assert profile["sources"][0]["excerpt"] == "quote"


def test_no_approved_candidates_means_no_human_delivery_or_comparison_call(explorer, monkeypatch, tmp_path):
    session = tmp_path / "session"
    folder = session / "gpt-exploration"
    folder.mkdir(parents=True)
    (folder / "status.json").write_text(json.dumps({"accepted": []}), encoding="utf-8")
    def unexpected_call(*args, **kwargs):
        raise AssertionError("No comparison calls for rejected samples")
    monkeypatch.setattr(explorer, "load_config", unexpected_call)
    output = tmp_path / "review"
    explorer.publish_candidates(session, output)
    assert not output.exists()


def test_approved_specific_report_reaches_comparison_page(explorer, monkeypatch, tmp_path):
    session = tmp_path / "session"
    folder = session / "gpt-exploration"
    folder.mkdir(parents=True)
    item = {"id": 0, "label": "lead", "target_match": "confirmed", "quality": 3,
            "quote": "每周讨论一次实验", "firsthand_quote": "", "target_basis": "姓名院系对应",
            "reason": "具体指导信息，身份待核实", "duplicate_of": None,
            "quote_valid": True, "high_quality_candidate": False}
    target = {"id": "M001", "school": "school", "name": "name"}
    thread = {"id": 0, "texts": ["每周讨论一次实验"], "parent_context": ""}
    record = {"target": target, "note_id": "a" * 24, "thread": thread}
    note = {"title": "title", "body": "body", "threads": [thread], "judge": {"items": [item]}}
    (folder / "status.json").write_text(json.dumps({"accepted": [record], "notes": {
        "M001:" + "a" * 24: note}}), encoding="utf-8")
    monkeypatch.setattr(explorer, "load_config", lambda: {"provider": "DeepSeek"})
    monkeypatch.setattr(explorer, "request_json", lambda *args, **kwargs: (
        {"items": [dict(item)]}, {"total_tokens": 1}))
    output = tmp_path / "review"
    explorer.publish_candidates(session, output)
    data = json.loads((output / "judge-review-data.json").read_text(encoding="utf-8"))
    assert data["rows"][0]["high_quality_candidate"]
    assert data["rows"][0]["note_id"] == "a" * 24
    page = (output / "评论金标与偏好复核.html").read_text(encoding="utf-8")
    assert "每周讨论一次实验" in page
    assert "至少 3/5" in (output / "GPT高质量候选人工复核.md").read_text(encoding="utf-8")
