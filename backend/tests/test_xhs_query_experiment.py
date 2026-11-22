import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def experiment(monkeypatch):
    examples = Path(__file__).parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    monkeypatch.delitem(sys.modules, "model_session_config", raising=False)
    spec = importlib.util.spec_from_file_location("tested_query_experiment", examples / "xhs_query_experiment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_protocol_pairs_each_target_and_alternates_order(experiment, tmp_path):
    roster = tmp_path / "state.json"
    roster.write_text(json.dumps({"mentors": {key: {"name": key, "institution": "school",
        "department": "department"} for key in ("M001", "M007", "M012")}}), encoding="utf-8")
    plan = experiment.protocol(roster)
    assert len(plan["queries"]) == 6
    assert [query["strategy"] for query in plan["queries"]] == ["short", "context", "context", "short", "short", "context"]
    for target in ("M001", "M007", "M012"):
        rows = [row for row in plan["queries"] if row["target"]["id"] == target]
        assert len(rows) == 2
        assert rows[0]["target"] == rows[1]["target"]


def test_card_metrics_deduplicate_and_exclude_access_tokens(experiment):
    data = {"feeds": [{"id": "a" * 24, "xsecToken": "synthetic-secret",
                        "noteCard": {"displayTitle": "target 导师求评"}},
                       {"id": "a" * 24, "noteCard": {"displayTitle": "duplicate"}},
                       {"id": "b" * 24, "noteCard": {"displayTitle": "院系讨论"}}]}
    result = experiment.measure_cards(data, {"name": "target"})
    assert result["unique_notes"] == 2
    assert result["full_name_title_hits"] == 1
    assert "synthetic-secret" not in json.dumps(result)


def test_failed_query_is_reported_as_missing_pair_not_zero_quality(experiment):
    report = {"protocol": {"queries": [{"target": {"id": "M001"}}]}, "records": {
        "M001:short": {"strategy": "short", "status": "complete", "unique_notes": 2,
            "full_name_title_hits": 1, "elapsed_seconds_including_pacing": 12,
            "cards": [{"note_id": "a" * 24}]}},
        "attempts": [{"status": "verification_required"}]}
    result = experiment.metrics(report)
    assert result["strategies"]["context"]["completed_queries"] == 0
    assert result["strategies"]["context"]["median_elapsed_seconds_including_pacing"] is None
    assert result["complete_pairs"] == []
    assert result["verification_events"] == 1


def test_both_strategies_use_same_candidate_selection_rule(experiment):
    cards = [{"note_id": "a" * 24, "title": "院系求评", "full_name_in_title": False},
             {"note_id": "b" * 24, "title": "target招生", "full_name_in_title": True}]
    report = {"protocol": {"queries": [
        {"id": "short", "target": {"id": "M001"}, "strategy": "short"},
        {"id": "context", "target": {"id": "M001"}, "strategy": "context"}]},
        "records": {key: {"status": "complete", "cards": cards} for key in ("short", "context")}}
    selected = experiment.select_quality_candidates(report)
    assert [row["note_id"] for row in selected] == ["b" * 24, "b" * 24]


def test_quality_counts_unique_approved_items_in_reused_note_once(experiment):
    quality = {"selections": [{"strategy": "short", "target": {"id": "M001"}, "note_id": "post"}] * 2,
               "jobs": {"M001:post": {"status": "complete", "threads": [{"id": 0}],
                                        "evaluation": {"items": [{"id": 0, "model_approved": True}]}}}}
    result = experiment.quality_metrics(quality)
    assert result["short"]["judged_queries"] == 2
    assert result["short"]["comment_exposures"] == 2
    assert result["short"]["unique_model_approved_items"] == 1
