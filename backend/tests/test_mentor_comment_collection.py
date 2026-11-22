import importlib.util
import sys
from pathlib import Path

examples = Path(__file__).parents[1] / "examples"
sys.path.insert(0, str(examples))
spec = importlib.util.spec_from_file_location("roster_comments", examples / "collect_mentor_comments.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_publicity_does_not_pass_due_to_group_word():
    title = "清华大学刘强课题组招聘博士后"
    assert module.PUBLICITY.search(title)
    assert not module.REVIEW_SIGNAL.search(title)


def test_review_signal_retained_even_if_mentions_paper():
    assert module.REVIEW_SIGNAL.search("导师要求论文才能毕业，学生评价")


def test_evidence_dedup_preserves_different_posts():
    assert module.evidence_key("note-a", "review") == module.evidence_key("note-a", "review")
    assert module.evidence_key("note-a", "review") != module.evidence_key("note-b", "review")


def test_identity_found_in_middle_of_body():
    body = "a" * 600 + "曲良体老师" + "b" * 600
    context = module.identity_context("导师讨论", body, "曲良体")
    assert "曲良体老师" in context
    assert len(context) < 650


def test_search_variants_keep_comment_sort_as_separate_trial():
    variants = module.search_variants({})
    assert ("导师评价", "综合") in variants
    assert ("导师评价", "最多评论") in variants
    assert len(variants) == len(set(variants))


def test_gap_followup_uses_existing_post_titles():
    variants = module.search_variants({"sources": [{"title": "请问导师组内氛围"}]}, True)
    assert ("请问导师组内氛围", "综合") in variants


def test_unique_surname_attribution_does_not_claim_firsthand_experience():
    item = {"label": "lead", "review_value": True, "quote_valid": True,
            "quote": "王不建议", "target_match": "uncertain"}
    result = module.resolve_unique_surname({"items": [item]}, "王成威，姚雨，陈立锋", "王成威")
    assert result["items"][0]["target_match"] == "confirmed"
    assert result["items"][0]["label"] == "lead"
    assert "unverified" in result["items"][0]["identity_verification"]


def test_multiple_same_surname_preserves_uncertainty():
    item = {"label": "lead", "review_value": True, "quote_valid": True,
            "quote": "王不建议", "target_match": "uncertain"}
    result = module.resolve_unique_surname({"items": [item]}, "王成威和王甲", "王成威")
    assert result["items"][0]["target_match"] == "uncertain"
