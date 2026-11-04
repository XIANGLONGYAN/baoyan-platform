from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from modeling_mastery.benchmark import run_benchmark
from modeling_mastery.cli import app
from modeling_mastery.codegen import reproduce_code
from modeling_mastery.config import Settings
from modeling_mastery.evidence import repair_evidence_anchors, stable_evidence_id, verify_quote
from modeling_mastery.indexer import build_index, build_library_index
from modeling_mastery.io_utils import read_json, write_json
from modeling_mastery.pipeline import run_pipeline
from modeling_mastery.quality import assess_ir, audit_ir, fingerprint, review_packet
from modeling_mastery.revisions import apply_revision, revise_file
from modeling_mastery.retriever import search_index
from modeling_mastery.vault import write_obsidian_vault
from modeling_mastery.normalizer import normalize_ir


def test_source_regression_corpus():
    report = run_benchmark()
    assert report["sample_count"] >= 10
    assert report["failed"] == 0


def test_fake_quote_and_superscript_are_not_trusted():
    result = repair_evidence_anchors([{"quote": "not in source", "page": 999,
                                      "provenance": "PAPER_EXPLICIT", "confidence": 0.99}], markdown="source")
    assert result[0]["page"] is None
    assert result[0]["provenance"] == "AI_INFERRED"
    assert result[0]["confidence"] <= 0.3
    assert stable_evidence_id("equation", "x²") != stable_evidence_id("equation", "x2")
    assert verify_quote("x=1.5", None, "x=1.56", [])["status"] == "unmatched"


def test_all_nested_references_are_checked(demo_ir):
    ir = copy.deepcopy(demo_ir)
    ir["models"][0]["parameters"] = [{"name": "x", "value": 1, "provenance": "PAPER_EXPLICIT", "evidence_ids": ["NO-SUCH-ID"]}]
    report = audit_ir(ir)
    assert not report["valid"]
    assert any("NO-SUCH-ID" in e for e in report["errors"])
    with pytest.raises(ValueError, match="invalid IR"):
        write_obsidian_vault(ir, Path("this-must-not-be-created"))


def test_scores_cannot_be_self_certified(demo_ir):
    ir = copy.deepcopy(demo_ir)
    ir["quality"].update(evidence_coverage=1, completeness=1, review_required=False)
    updated, report = assess_ir(ir)
    assert updated["quality"]["evidence_coverage"] == 0
    assert report["review_required"]


def test_claim_review_invalidates_when_text_or_evidence_changes(demo_ir):
    ir = copy.deepcopy(demo_ir)
    claim = audit_ir(ir)["claims"][0]
    ids = claim["evidence_ids"]
    ir["claim_reviews"] = [{"path": claim["path"], "claim_sha256": claim["claim_sha256"],
                            "evidence_sha256": fingerprint([e for e in ir["evidence"] if e["id"] in ids]),
                            "evidence_ids": ids, "verdict": "supported", "reviewer": "fixture-reviewer",
                            "rationale": "Reviewed against this fixture"}]
    assert audit_ir(ir)["claims"][0]["review_status"] == "supported"
    ir["models"][0]["canonical_name"] += " changed"
    assert audit_ir(ir)["claims"][0]["review_status"] == "pending"


def test_revision_history_and_index_refresh(tmp_path, demo_ir):
    ir_path, patch_path = tmp_path / "ir.json", tmp_path / "patch.json"
    write_json(ir_path, demo_ir)
    packet = review_packet(demo_ir)
    packet.update(reviewer="fixture-agent", reason="Add a learning example", changes={"learning_notes": [
        {"target_id": demo_ir["models"][0]["id"], "intuition": "教学示例", "worked_example": "1 + 1 = 2",
         "transfer_conditions": ["重新核对约束"], "self_tests": [{"question": "答案？", "answer": "2"}],
         "provenance": "AI_INFERRED", "evidence_ids": []}]})
    write_json(patch_path, packet)
    result = revise_file(ir_path, patch_path, ir_path, vault_path=tmp_path / "vault")
    updated = read_json(ir_path)
    assert len(updated["revision_history"]) == 1
    assert Path(result["snapshot"]).is_file()
    assert (tmp_path / "vault/.modeling-mastery/index.json").is_file()
    paper_note = next((tmp_path / "vault/50_Papers").glob("*.md"))
    assert "1 + 1 = 2" in paper_note.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Stale"):
        apply_revision(updated, packet)


def test_revision_rejects_invalid_changes_without_writing(tmp_path, demo_ir):
    packet = review_packet(demo_ir)
    packet.update(reviewer="fixture", reason="invalid", changes={"quality": {"evidence_coverage": 1}})
    with pytest.raises(ValueError, match="protected"):
        apply_revision(demo_ir, packet)
    runner = CliRunner()
    ir_path = tmp_path / "ir.json"
    patch_path = tmp_path / "patch.json"
    write_json(ir_path, demo_ir)
    write_json(patch_path, packet)
    result = runner.invoke(app, ["revise", str(ir_path), str(patch_path), "--output", str(tmp_path / "out.json")])
    assert result.exit_code != 0
    assert not (tmp_path / "out.json").exists()


class FixtureLLM:
    provider, model = "fixture", "local"
    def __init__(self, *, bad_test=False, empty=False, fail=False):
        self.bad_test, self.empty, self.fail = bad_test, empty, fail
    def generate_json(self, **kwargs):
        if self.fail:
            raise ValueError("fixture generation failed")
        context = json.loads(kwargs["user"])
        anchors = " ".join(context["required_provenance_comment"])
        return SimpleNamespace(data={
            "python_code": "" if self.empty else f"# Source evidence: {anchors}\ndef solve(x):\n    return x * 2\n",
            "matlab_code": f"% Source evidence: {anchors}\nfunction out = solve(x)\nout=x*2;\nend\n",
            "pytest_code": f"from implementation import solve\ndef test_value():\n    assert solve(2) == {5 if self.bad_test else 4}\n",
            "metadata": {"entrypoint": "solve", "input_contract": ["number"], "output_contract": ["number"]}})


def test_failed_execution_does_not_become_static_pass(tmp_path, demo_ir):
    updated, _ = reproduce_code(demo_ir, tmp_path, llm=FixtureLLM(bad_test=True), max_targets=1)
    py = next(r for r in updated["code_recipes"] if r["language"] == "python")
    assert py["validation_status"] == "tests_failed"
    assert updated["quality"]["code_reproducibility"] == 0


def test_empty_and_failed_generations_keep_denominator(tmp_path, demo_ir):
    updated, report = reproduce_code(demo_ir, tmp_path / "empty", llm=FixtureLLM(empty=True), max_targets=1)
    assert updated["code_recipes"][0]["validation_status"] == "artifact_incomplete"
    updated, report = reproduce_code(demo_ir, tmp_path / "failed", llm=FixtureLLM(fail=True), max_targets=2)
    assert report["metrics"]["requested_recipes"] == 4
    assert report["metrics"]["generation_coverage"] == 0


def test_independent_numeric_oracle_and_hash(tmp_path, demo_ir):
    ir = copy.deepcopy(demo_ir)
    target = {"id": "oracle-1", "target_id": ir["models"][0]["id"], "description": "Hand calculated doubling",
              "entrypoint": "solve", "args": [2], "kwargs": {}, "expected": 4, "rtol": 0, "atol": 0,
              "evidence_ids": ir["models"][0]["evidence_ids"], "oracle_source": "hand_calculation",
              "reviewer": "fixture-maintainer", "rationale": "2 * 2 = 4", "languages": ["python"],
              "data_sha256": fingerprint({"args": [2], "kwargs": {}})}
    ir["reproduction_targets"] = [target]
    updated, _ = reproduce_code(ir, tmp_path / "ok", llm=FixtureLLM(), max_targets=1)
    py = updated["code_recipes"][0]
    assert py["reproduction_results"][0]["status"] == "passed"
    assert py["validation_status"] == "tests_passed"  # Hand arithmetic is not a paper result.
    target["expected"] = 5
    updated, _ = reproduce_code(ir, tmp_path / "wrong", llm=FixtureLLM(), max_targets=1)
    assert updated["code_recipes"][0]["validation_status"] == "results_failed"
    target["data_sha256"] = "0" * 64
    updated, _ = reproduce_code(ir, tmp_path / "hash", llm=FixtureLLM(), max_targets=1)
    assert updated["code_recipes"][0]["reproduction_results"][0]["reason"] == "Oracle input hash mismatch"


def test_configuration_resume_reuses_parse_then_runs_new_stage(tmp_path, demo_markdown):
    path = tmp_path / "paper.md"
    path.write_text(demo_markdown, encoding="utf-8")
    settings = Settings(llm_provider="none", pdf_backend="markdown")
    first = run_pipeline(path, tmp_path / "work", settings=settings, backend="markdown", provider="none")
    second = run_pipeline(path, tmp_path / "work", settings=settings, backend="markdown", provider="none", reproduce=True)
    assert "01_paper_ingest" in second["reused_stages"]
    assert "02_04_analysis" in second["reused_stages"]
    assert "05_code_reproducer" not in second["reused_stages"]
    parsed = tmp_path / "work/parsed/normalized_paper.md"
    parsed.write_text("damaged cached content", encoding="utf-8")
    third = run_pipeline(path, tmp_path / "work", settings=settings, backend="markdown", provider="none")
    assert "01_paper_ingest" not in third["reused_stages"]
    assert "damaged cached content" not in parsed.read_text(encoding="utf-8")


def test_variants_and_federated_index(tmp_path, demo_ir):
    first = copy.deepcopy(demo_ir)
    second = copy.deepcopy(demo_ir)
    second["paper_id"] = "paper-second"
    second["bibliographic"]["title"] = "Second paper"
    second["case"]["id"] = "case-second"
    second["case"]["title"] = "Second paper"
    first["models"][0]["parameters"] = [{"name": "weight", "value": 0.1, "provenance": "AI_INFERRED"}]
    second["models"][0]["parameters"] = [{"name": "weight", "value": 0.9, "provenance": "AI_INFERRED"}]
    shared = tmp_path / "shared"
    write_obsidian_vault(first, shared)
    write_obsidian_vault(second, shared)
    registry = read_json(shared / ".modeling-mastery/registry.json")
    entry = registry["models"][first["models"][0]["id"]]
    assert entry["variants"][first["paper_id"]]["card"]["parameters"][0]["value"] == 0.1
    assert entry["variants"][second["paper_id"]]["card"]["parameters"][0]["value"] == 0.9
    build_index(shared)
    individual = tmp_path / "other"
    write_obsidian_vault(first, individual)
    build_index(individual)
    report = build_library_index(tmp_path)
    assert report["vault_count"] == 2
    results = search_index(tmp_path, "TOPSIS", note_type="model")
    assert len({r["source_vault"] for r in results}) == 2


def test_schema_minimal_cards_render(tmp_path, demo_ir):
    ir = copy.deepcopy(demo_ir)
    for model in ir["models"]:
        model.pop("confidence", None)
        model.pop("complexity", None)
    write_obsidian_vault(ir, tmp_path / "vault")


def test_learning_target_references_and_normalization(demo_ir):
    ir = copy.deepcopy(demo_ir)
    old_id = ir["models"][0]["id"]
    ir["models"][0]["id"] = "local-model-id"
    for step in ir["modeling_chain"]:
        if step["model_id"] == old_id:
            step["model_id"] = "local-model-id"
    ir["learning_notes"] = [{"target_id": "local-model-id", "intuition": "example", "worked_example": "example",
                              "transfer_conditions": [], "self_tests": [], "provenance": "AI_INFERRED", "evidence_ids": []}]
    normalized, _ = normalize_ir(ir)
    assert normalized["learning_notes"][0]["target_id"] == normalized["models"][0]["id"]
    normalized["learning_notes"][0]["target_id"] = "unknown-target"
    assert any("unknown-target" in error for error in audit_ir(normalized)["errors"])


def test_codegen_quality_status_matches_audit(tmp_path, demo_ir):
    ir = copy.deepcopy(demo_ir)
    ir["quality"].update(status="reviewed", review_required=False)
    updated, _ = reproduce_code(ir, tmp_path, llm=FixtureLLM(), max_targets=1)
    assert updated["quality"]["status"] == "review_required"
    assert updated["quality"]["review_required"] == audit_ir(updated)["review_required"]


def test_all_skipped_pytest_is_not_an_execution_pass(tmp_path):
    from modeling_mastery.runner import run_python_tests
    (tmp_path / "python").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_skipped.py").write_text("import pytest\ndef test_skip():\n    pytest.skip('not available')\n", encoding="utf-8")
    result = run_python_tests(tmp_path)
    assert result.skipped
    assert not result.passed


def test_curated_ir_is_protected_even_with_no_resume(tmp_path, demo_markdown):
    source = tmp_path / "paper.md"
    source.write_text(demo_markdown, encoding="utf-8")
    work = tmp_path / "work"
    settings = Settings(llm_provider="none", pdf_backend="markdown")
    report = run_pipeline(source, work, settings=settings, backend="markdown", provider="none")
    path = Path(report["paper_ir"])
    ir = read_json(path)
    ir["revision_history"] = [{"reviewer": "fixture", "reason": "preserve"}]
    write_json(path, ir)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="curation history"):
        run_pipeline(source, work, settings=settings, backend="markdown", provider="none", resume=False)
    assert path.read_bytes() == before
