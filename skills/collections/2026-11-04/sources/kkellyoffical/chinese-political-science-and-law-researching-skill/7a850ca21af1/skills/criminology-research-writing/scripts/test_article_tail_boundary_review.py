#!/usr/bin/env python3
"""合成测试无独立参考文献结构的 PDF 尾界复核。"""
import copy, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import article_body_integrity as abi  # noqa: E402
import article_tail_boundary_review as tail  # noqa: E402


def payload(source_unit=3, first=999, source_sha="a" * 64, source_map=None):
    units = ["摘要\n关键词\n一、问题\n" + "\n".join("正文。" for _ in range(8)), "".join("正文。\n" for _ in range(8)), "结论\n" + "\n".join("收束。" for _ in range(8))]
    lines = abi.normalized_source_unit_lines(units)
    p = {"schemaVersion": tail.SCHEMA, "status": "complete", "sourceUnit": source_unit, "firstExcludedLineIndex": first, "sourceSha256": source_sha, "sourceLineMapSha256": source_map or abi.source_line_map_sha256_from_lines(lines), "coordinateSystemVersion": tail.COORDINATE_VERSION, "extractorProfile": tail.PDF_PROFILE, "reviewedBy": "tail-reviewer", "reviewedAt": "2026-09-09T14:00:00+08:00", "visualTerminationChecked": True, "reason": "视觉核对终止页无独立文后结构", "reviewSha256": ""}
    p["reviewSha256"] = tail.review_hash(p)
    return units, p


def main():
    units, p = payload(first=9)
    review = tail.parse_review(p); assert review
    lines = abi.normalized_source_unit_lines(units)
    assert tail.binding_error(review, source_sha256="a" * 64, source_line_map_sha256=p["sourceLineMapSha256"], unit_lines=lines, source_format="pdf") is None
    result = abi.segment_article_body(units, source_format="pdf", article_tail_boundary_review=review, source_sha256="a" * 64)
    assert result.status == "pass" and result.tail_start_unit == 3
    # 正文末句必须保留。即使首排除行是已被自动清理的页码，也应按
    # 原始坐标定位；不能把切点提前至正文末句以换取程序通过。
    footer_units = [units[0], units[1], "第三页分析\n" + "\n".join(f"第三页第{i}句。" for i in range(8)), "结论\n" + "\n".join(f"收束段第{i}句。" for i in range(7)) + "\n最后正文句仍应保留。"]
    footer_units = [text + f"\n·{96 + index}·" for index, text in enumerate(footer_units)]
    footer_lines = abi.normalized_source_unit_lines(footer_units)
    assert (4, len(footer_lines[4]) - 1) in abi._repeated_unit_boundary_noise(footer_lines)
    semantic = abi.SemanticBodyReview(
        "complete", "a" * 64, abi.SOURCE_LINE_COORDINATE_VERSION, abi.PDF_EXTRACTOR_PROFILE,
        abi.source_line_map_sha256_from_lines(footer_lines), abi.SEMANTIC_REVIEW_CATEGORIES,
        tuple((name, True) for name in abi.SEMANTIC_PRESERVATION_CHECKS), (),
        "synthetic-reviewer", "2026-01-01T00:00:00+00:00",
    )
    for first_excluded in (len(footer_lines[4]) - 1, len(footer_lines[4])):
        declaration = dict(p, sourceUnit=4, firstExcludedLineIndex=first_excluded, sourceLineMapSha256=abi.source_line_map_sha256_from_lines(footer_lines))
        declaration["reviewSha256"] = tail.review_hash(declaration)
        observed = abi.segment_article_body(footer_units, source_format="pdf", article_tail_boundary_review=tail.parse_review(declaration), semantic_body_review=semantic, source_sha256="a" * 64)
        assert observed.status == "pass", observed.reason
        assert observed.semantic_purity_status == "pass"
        assert observed.body_text.endswith("最后正文句仍应保留。"), observed.body_text
        assert "99" not in observed.body_text
    no_review = abi.segment_article_body(footer_units, source_sha256="a" * 64)
    assert no_review.status != "pass"
    for broken, expected in ((dict(p, sourceUnit=2), "article_tail_boundary_review_not_last_physical_page"), (dict(p, sourceSha256="b" * 64), "article_tail_boundary_review_source_hash_mismatch"), (dict(p, firstExcludedLineIndex=1), "article_tail_boundary_review_body_early_cut"), (dict(p, firstExcludedLineIndex=999), "article_tail_boundary_review_line_index_invalid")):
        broken["reviewSha256"] = tail.review_hash(broken)
        parsed = tail.parse_review(broken); assert parsed
        assert tail.binding_error(parsed, source_sha256="a" * 64, source_line_map_sha256=p["sourceLineMapSha256"], unit_lines=lines, source_format="pdf") == expected
    html = tail.binding_error(review, source_sha256="a" * 64, source_line_map_sha256=p["sourceLineMapSha256"], unit_lines=lines, source_format="html")
    assert html == "article_tail_boundary_review_pdf_only"
    unknown = copy.deepcopy(p); unknown["unexpected"] = True
    try: tail.parse_review(unknown)
    except ValueError: pass
    else: raise AssertionError("unknown tail-review fields must fail closed")
    print("article-tail-boundary-review synthetic tests: PASS")


if __name__ == "__main__": main()
