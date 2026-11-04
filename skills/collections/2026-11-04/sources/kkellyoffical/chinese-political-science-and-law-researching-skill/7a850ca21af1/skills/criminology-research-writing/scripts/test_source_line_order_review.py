#!/usr/bin/env python3
"""合成测试：页内整行顺序复核必须绑定且 fail closed。"""

from __future__ import annotations

import copy
from dataclasses import replace
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import article_body_integrity as abi  # noqa: E402
import pdf_text_extraction_review as native_review


def valid_payload(units: list[str]) -> dict[str, object]:
    lines = abi.normalized_source_unit_lines(units)
    payload: dict[str, object] = {
        "schemaVersion": abi.SOURCE_LINE_ORDER_REVIEW_SCHEMA,
        "status": "complete",
        "sourceSha256": "a" * 64,
        "coordinateSystemVersion": abi.SOURCE_LINE_COORDINATE_VERSION,
        "extractorProfile": abi.PDF_EXTRACTOR_PROFILE,
        "sourceLineMapSha256": abi.source_line_map_sha256_from_lines(lines),
        "reviewedBy": "synthetic-reviewer",
        "reviewedAt": "2026-09-09T12:00:00+08:00",
        "unitOrders": {"2": list(reversed(range(len(lines[2]))))},
        "keepSourceUnits": [2],
    }
    payload["reviewSha256"] = abi.source_line_order_review_hash(payload)
    return payload


def main() -> None:
    for sparse in ({2: ["合成行"]}, {1: ["合成行"], 3: ["另一行"]}, {True: ["合成行"]}):
        try:
            abi.source_line_map_sha256_from_lines(sparse)
        except ValueError as exc:
            assert str(exc) == "source_line_map_unit_sequence_invalid"
        else:
            raise AssertionError("非连续或非整数原页编号必须显式拒绝")
    units = ["摘要\n关键词\n一、问题的提出\n正文", "左一\n左二\n左三"]
    original_lines = abi.normalized_source_unit_lines(units)
    original_map_hash = abi.source_line_map_sha256_from_lines(original_lines)
    payload = valid_payload(units)
    review = abi.parse_source_line_order_review(payload)
    assert review is not None
    assert abi.source_line_order_review_binding_error(
        review, source_sha256="a" * 64, unit_lines=original_lines,
        extractor_profile=abi.PDF_EXTRACTOR_PROFILE,
    ) is None
    assert abi.source_line_map_sha256_from_lines(original_lines) == original_map_hash

    for mutate in (
        lambda p: p["unitOrders"].update({"2": [0, 0, 2]}),
        lambda p: p["unitOrders"].update({"2": [0, 1]}),
        lambda p: p["unitOrders"].update({"2": [0, 1, True]}),
        lambda p: p["unitOrders"].update({"3": [0]}),
    ):
        broken = copy.deepcopy(payload)
        mutate(broken)
        broken["reviewSha256"] = abi.source_line_order_review_hash(broken)
        try:
            parsed = abi.parse_source_line_order_review(broken)
        except ValueError:
            continue
        assert parsed is not None
        assert abi.source_line_order_review_binding_error(
            parsed, source_sha256="a" * 64, unit_lines=original_lines,
            extractor_profile=abi.PDF_EXTRACTOR_PROFILE,
        ) is not None

    drifted = copy.deepcopy(payload)
    drifted["reviewSha256"] = abi.source_line_order_review_hash(drifted)
    parsed = abi.parse_source_line_order_review(drifted)
    assert parsed is not None
    assert abi.source_line_order_review_binding_error(
        parsed, source_sha256="b" * 64, unit_lines=original_lines,
        extractor_profile=abi.PDF_EXTRACTOR_PROFILE,
    ) == "source_line_order_review_source_hash_mismatch"
    html_review = abi.parse_source_line_order_review(payload)
    assert html_review is not None
    assert abi.source_line_order_review_binding_error(
        html_review, source_sha256="a" * 64, unit_lines=original_lines,
        extractor_profile=abi.HTML_EXTRACTOR_PROFILE,
    ) == "source_line_order_review_extractor_profile_mismatch"
    unknown = copy.deepcopy(payload)
    unknown["unexpected"] = True
    try:
        abi.parse_source_line_order_review(unknown)
    except ValueError as exc:
        assert str(exc) == "source_line_order_review_unknown_or_missing_field"
    else:
        raise AssertionError("unknown review fields must fail closed")
    direct = abi.SourceLineOrderReview(
        "complete", "a" * 64, abi.SOURCE_LINE_COORDINATE_VERSION,
        abi.PDF_EXTRACTOR_PROFILE, payload["sourceLineMapSha256"],
        "synthetic-reviewer", "2026-09-09T12:00:00+08:00", {2: (0, 1, 2)},
        (2,), "b" * 64,
    )
    assert abi.source_line_order_review_binding_error(
        direct, source_sha256="a" * 64, unit_lines=original_lines,
        extractor_profile=abi.PDF_EXTRACTOR_PROFILE,
    ) == "source_line_order_review_hash_mismatch"
    direct_bool = replace(direct, unit_orders={2: (0, True, 2)})
    direct_bool = replace(direct_bool, review_sha256=abi.source_line_order_review_hash(direct_bool.as_payload()))
    assert abi.source_line_order_review_binding_error(
        direct_bool, source_sha256="a" * 64, unit_lines=original_lines,
        extractor_profile=abi.PDF_EXTRACTOR_PROFILE,
    ) == "source_line_order_review_index_invalid"

    # 文后标题被交错输出到左栏末句之前：只能调序，不能添加或删除原始行。
    article = ["摘要：合成摘要\n关键词：合成测试\n一、问题的提出\n研究对象\n材料范围\n资料单位\n概念说明\n比较条件\n初步判断",
               "正文甲\n参考文献\n正文乙\n书目甲\n书目乙", "书目丙\n英文文后信息"]
    raw_lines = abi.normalized_source_unit_lines(article)
    semantic = abi.SemanticBodyReview(
        "complete", "a" * 64, abi.SOURCE_LINE_COORDINATE_VERSION, abi.PDF_EXTRACTOR_PROFILE,
        abi.source_line_map_sha256_from_lines(raw_lines), abi.SEMANTIC_REVIEW_CATEGORIES,
        tuple((name, True) for name in abi.SEMANTIC_PRESERVATION_CHECKS), (),
        "synthetic-reviewer", "2026-09-09T12:00:00+08:00",
    )
    ordered_payload = valid_payload(article)
    ordered_payload["unitOrders"] = {"2": [0, 2, 1, 3, 4]}
    ordered_payload["reviewSha256"] = abi.source_line_order_review_hash(ordered_payload)
    ordered_review = abi.parse_source_line_order_review(ordered_payload)
    args = dict(semantic_body_review=semantic, source_sha256="a" * 64)
    original = abi.segment_article_body(article, **args)
    ordered = abi.segment_article_body(article, source_line_order_review=ordered_review, **args)
    assert original.status == ordered.status == "pass"
    assert "正文乙" not in original.body_text and "正文乙" in ordered.body_text
    assert "参考文献" not in ordered.body_text and "书目甲" not in ordered.body_text
    assert ordered.article_body_sha256 != original.article_body_sha256
    assert ordered.source_line_map_sha256 == original.source_line_map_sha256
    assert "\n".join(ordered.body_units) == ordered.body_text
    assert abi.segment_article_body(article, source_format="html", source_line_order_review=ordered_review, **args).reason == "source_line_order_review_pdf_only"
    assert abi.segment_article_body(article, page_note_boundaries={2: 2}, source_line_order_review=ordered_review, **args).reason == "manual_page_note_review_conflict"
    bad_map = copy.deepcopy(ordered_payload)
    bad_map["sourceLineMapSha256"] = "f" * 64
    bad_map["reviewSha256"] = abi.source_line_order_review_hash(bad_map)
    assert abi.segment_article_body(article, source_line_order_review=abi.parse_source_line_order_review(bad_map), **args).reason == "source_line_order_review_source_line_map_drift"

    # 替代提取器仍可能先输出另一栏的书目：提取器切换不能代替栏序复核。
    native_article = [article[0], "正文甲\n书目乙\n书目丙\n表内数值0.05\n正文末句\n参考文献\n书目甲"]
    native_lines = abi.normalized_source_unit_lines(native_article)
    declaration = {
        "schemaVersion": native_review.SCHEMA, "status": "complete",
        "profile": native_review.PROFILE, "engineVersion": "1.28.2",
        "sourceSha256": "a" * 64, "reviewedBy": "synthetic-reviewer",
        "reviewedAt": "2026-01-01T00:00:00+00:00",
        "reason": "原创合成页内书目交错测试，不代表真实文献验收。",
        "allPagesVisuallyCompared": True,
    }
    declaration["reviewSha256"] = native_review.review_hash(declaration)
    native_order = valid_payload(native_article)
    native_order["extractorProfile"] = native_review.PROFILE
    native_order["unitOrders"] = {"2": [0, 3, 4, 5, 6, 1, 2]}
    native_order["reviewSha256"] = abi.source_line_order_review_hash(native_order)
    native_semantic = replace(semantic, extractor_profile=native_review.PROFILE,
                              source_line_map_sha256=abi.source_line_map_sha256_from_lines(native_lines))
    native_args = dict(source_sha256="a" * 64, semantic_body_review=native_semantic,
                       pdf_text_extraction_review=native_review.parse_review(declaration))
    unsorted_native = abi.segment_article_body(native_article, **native_args)
    sorted_native = abi.segment_article_body(native_article,
        source_line_order_review=abi.parse_source_line_order_review(native_order), **native_args)
    assert unsorted_native.status == sorted_native.status == "pass"
    assert "书目乙" in unsorted_native.body_text
    assert all(word not in sorted_native.body_text for word in ("书目甲", "书目乙", "书目丙"))
    assert "表内数值0.05" in sorted_native.body_text and "正文末句" in sorted_native.body_text
    assert unsorted_native.source_line_map_sha256 == sorted_native.source_line_map_sha256
    assert unsorted_native.article_body_sha256 != sorted_native.article_body_sha256
    stale_profile = copy.deepcopy(native_order)
    stale_profile["extractorProfile"] = abi.PDF_EXTRACTOR_PROFILE
    stale_profile["reviewSha256"] = abi.source_line_order_review_hash(stale_profile)
    assert abi.segment_article_body(native_article,
        source_line_order_review=abi.parse_source_line_order_review(stale_profile), **native_args).reason == "source_line_order_review_extractor_profile_mismatch"
    print("source-line-order-review synthetic tests: PASS")


if __name__ == "__main__":
    main()
