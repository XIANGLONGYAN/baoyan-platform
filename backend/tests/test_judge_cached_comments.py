import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def judge(monkeypatch):
    examples = Path(__file__).parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    # Other workflow tests install a minimal model-config stub in sys.modules.
    monkeypatch.delitem(sys.modules, "model_session_config", raising=False)
    spec = importlib.util.spec_from_file_location("tested_judge", examples / "judge_cached_comments.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def judgment(**changes):
    return {"id": 0, "label": "student", "target_match": "confirmed", "quality": 5,
            "quote": "老师每周指导我的实验", "firsthand_quote": "指导我的实验",
            "target_basis": "原帖明确导师，评论自述直接经历", "reason": "指导方式具体",
            "duplicate_of": None, **changes}


def test_candidate_requires_matching_target_and_original_quote(judge):
    threads = [{"id": 0, "texts": ["老师每周指导我的实验"]}]
    valid = judge.checked_result({"items": [judgment()]}, threads)["items"][0]
    assert valid["high_quality_candidate"]
    wrong_target = judge.checked_result({"items": [judgment(target_match="other")]}, threads)["items"][0]
    assert not wrong_target["high_quality_candidate"]
    invented = judge.checked_result({"items": [judgment(quote="编造的内容")]}, threads)["items"][0]
    assert not invented["high_quality_candidate"]


def test_bad_duplicate_reference_rejected(judge):
    with pytest.raises(ValueError, match="duplicate"):
        judge.checked_result({"items": [judgment(duplicate_of=0)]},
                             [{"id": 0, "texts": ["老师每周指导我的实验"]}])


def test_review_page_contains_blinded_order_and_escapes_source_data(judge, tmp_path):
    original = judgment()
    original.update(high_quality_candidate=True, quote_valid=True)
    sample = {"school": "synthetic", "name": "synthetic", "title": "synthetic",
              "body": "</script><script>alert(1)</script>", "deepseek_source": "test",
              "threads": [{"id": 0, "texts": ["老师每周指导我的实验"]}],
              "deepseek": {"items": [judgment()]}}
    result = judge.build_artifacts({"dataset_id": "test", "jobs": {
        "post": {"status": "complete", "sample": sample, "evaluation": {"items": [original]}}}}, tmp_path)
    assert result["high_quality_candidates"] == 1
    page = (tmp_path / "评论金标与偏好复核.html").read_text(encoding="utf-8")
    assert "__REVIEW_DATA__" not in page
    assert "</script><script>alert" not in page
    data = json.loads((tmp_path / "judge-review-data.json").read_text(encoding="utf-8"))
    assert data["rows"][0]["display_order"] == judge.model_order("post:0")


def test_rejected_comments_stay_out_of_human_review_page(judge, tmp_path):
    rejected = judgment(label="other", quality=1, target_match="uncertain")
    rejected.update(high_quality_candidate=False, quote_valid=True)
    sample = {"school": "synthetic", "name": "synthetic", "title": "synthetic",
              "body": "body", "deepseek_source": "test",
              "threads": [{"id": 0, "texts": ["REJECTED_COMMENT_SENTINEL"]}],
              "deepseek": {"items": [judgment(label="other")]}}
    judge.build_artifacts({"dataset_id": "test", "jobs": {
        "post": {"status": "complete", "sample": sample, "evaluation": {"items": [rejected]}}}}, tmp_path)
    page = (tmp_path / "评论金标与偏好复核.html").read_text(encoding="utf-8")
    assert "REJECTED_COMMENT_SENTINEL" not in page
    data = json.loads((tmp_path / "judge-review-data.json").read_text(encoding="utf-8"))
    assert len(data["rows"]) == 1


def test_export_import_uses_stable_blinded_order_and_human_labels(judge, tmp_path):
    rows = [{"record_id": "post:0", "texts": ["synthetic"], "human_status": "pending"},
            {"record_id": "post:1", "texts": ["synthetic2"], "human_status": "pending"}]
    judge.atomic_json(tmp_path / "judge-review-data.json", {"dataset_id": "test", "rows": rows})
    incoming = tmp_path / "incoming.json"
    judge.atomic_json(incoming, {"dataset_id": "test", "decisions": {
        "post:0": {"gold_label": "lead", "preference": "B", "note": "待核实", "model_names_visible": False},
        "post:1": {"gold_label": "pending", "preference": "tie"}}})
    assert judge.import_review(incoming, tmp_path) == {"gold_items": 1, "preferences": 2}
    gold = json.loads((tmp_path / "human-gold.json").read_text(encoding="utf-8"))
    assert gold["items"][0]["gold_label"] == "lead"
    assert gold["items"][0]["human_status"] == "confirmed"
    preferences = json.loads((tmp_path / "human-preferences.json").read_text(encoding="utf-8"))
    assert preferences["items"][0]["preferred_model"] == judge.model_order("post:0")[1]
    judge.atomic_json(incoming, {"dataset_id": "different", "decisions": {}})
    with pytest.raises(ValueError, match="different dataset"):
        judge.import_review(incoming, tmp_path)
