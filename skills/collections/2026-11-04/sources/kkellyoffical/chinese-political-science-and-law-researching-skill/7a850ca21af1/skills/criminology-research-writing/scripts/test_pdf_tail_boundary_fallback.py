#!/usr/bin/env python3
"""合成测试 PDF 末页明确页下注尾界后备路径。"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import article_body_integrity as abi  # noqa: E402


def fixture(note: str = "① 数据来源：公开判决书，第 1 页。") -> list[str]:
    return [
        "摘要：合成摘要。\n关键词：犯罪学\n一、问题的提出\n" + "\n".join(f"正文材料第{i}句。" for i in range(30)),
        "\n".join(f"正文分析第{i}句。" for i in range(30)),
        "结语\n" + "\n".join(f"结论收束第{i}句。" for i in range(8)) + "\n" + note,
    ]


def run(units: list[str], boundaries):
    return abi.segment_article_body(
        units, source_format="pdf", source_sha256="a" * 64,
        page_note_boundaries=boundaries,
    )


def main() -> None:
    units = fixture()
    lines = abi.normalized_source_unit_lines(units)
    # The final-page footnote starts after the conclusion lines.
    boundary = len(lines[3]) - 1
    passed = run(units, {3: boundary})
    assert passed.status == "pass"
    assert passed.tail_boundary_fallback == (3, boundary)
    assert passed.tail_start_unit == 3
    assert passed.body_text.endswith("结论收束第7句。")

    assert run(units, None).reason == "tail_boundary_not_established"
    assert run(units, {2: boundary}).reason == "tail_boundary_not_established"
    assert run(fixture("1 普通正文编号而无来源提示。"), {3: boundary}).reason == "tail_boundary_not_established"
    assert run(fixture("* p<0.05"), {3: boundary}).reason == "tail_boundary_not_established"
    assert run(units, {3: 999}).reason == "manual_page_note_boundaries_invalid"
    html = abi.segment_article_body(units, source_format="html", source_sha256="a" * 64, page_note_boundaries={3: boundary})
    assert html.reason == "tail_boundary_not_established"
    print("pdf-tail-boundary-fallback synthetic tests: PASS")


if __name__ == "__main__":
    main()
