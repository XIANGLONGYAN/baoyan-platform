#!/usr/bin/env python3
"""Shared, fail-closed article-body segmentation for corpus QA and aggregation.

The module never persists source prose.  It separates document completeness
(the complete source, including front and tail matter) from the article body
(the first body heading through the conclusion, excluding references/notes).
"""

from __future__ import annotations

import math
import hashlib
import json
import re
import datetime as dt
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import AbstractSet, Mapping, Sequence

from pdf_text_extraction_review import (
    PROFILE as PYMuPDF_EXTRACTOR_PROFILE,
    PdfTextExtractionReview,
    binding_error as pdf_text_extraction_binding_error,
    parse_review as parse_pdf_text_extraction_review,
)
from article_tail_boundary_review import (
    ArticleTailBoundaryReview,
    binding_error as article_tail_boundary_binding_error,
    parse_review as parse_article_tail_boundary_review,
)


ALGORITHM_VERSION = "crim-article-body/5"
SOURCE_LINE_COORDINATE_VERSION = "crim-source-lines/1"
SOURCE_LINE_ORDER_REVIEW_SCHEMA = "crim-source-line-order-review/1"
PDF_EXTRACTOR_PROFILE = "poppler-pdftotext-default-utf8/1"
HTML_EXTRACTOR_PROFILE = "safe-visible-html-blocks/1"
SEMANTIC_EXTRACTOR_PROFILES = frozenset({
    PDF_EXTRACTOR_PROFILE, HTML_EXTRACTOR_PROFILE,
    PYMuPDF_EXTRACTOR_PROFILE,
})
SEMANTIC_REVIEW_CATEGORIES: tuple[str, ...] = (
    "byline_affiliation",
    "funding_project",
    "publication_metadata",
    "running_header",
    "decorated_page_number",
    "page_note_definition",
    "editor_information",
    "english_tail_metadata",
)
SEMANTIC_EXCLUSION_REASON_CODES = frozenset(SEMANTIC_REVIEW_CATEGORIES)
SEMANTIC_PRESERVATION_CHECKS: tuple[str, ...] = (
    "bodyCitationAnchorsPreserved",
    "tableValuesAndSignificancePreserved",
    "substantiveTableNotesPreserved",
)
FRONT_HEADING_RE = re.compile(
    r"^\s*[【\[]?\s*(?:摘\s*要|内容\s*提\s*要|abstract|"
    r"关\s*键\s*(?:词|字)|key\s*words?|作者\s*简介|作者\s*信息)"
    r"\s*[】\]]?\s*[:：]?",
    re.I,
)
KEYWORD_HEADING_RE = re.compile(
    r"^\s*[【\[]?\s*(?:关\s*键\s*(?:词|字)|key\s*words?)"
    r"\s*[】\]]?\s*[:：]?",
    re.I,
)
BODY_HEADING_RE = re.compile(
    r"^\s*(?:(?:[一二三四五六七八九十]{1,4}[、.．])|"
    r"(?:[（(][一二三四五六七八九十0-9]{1,4}[）)])|"
    r"(?:1(?:\.0){0,2}[\s、.．]+)|"
    r"(?:引言|导言|绪论|问题的提出|研究设计|研究方法))"
)
CONCLUSION_HEADING_RE = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+)[\s、.．]*|"
    r"(?:[（(][一二三四五六七八九十0-9]+[）)])\s*)?"
    r"(?:(?:结语|余论)(?:[与和及](?:讨论|展望|建议|启示))?|"
    r"(?:研究)?结论(?:[与和及](?:讨论|展望|建议|启示))?|"
    r"讨论[与和及]结论|总结(?:[与和及](?:讨论|展望|建议|启示))?|"
    r"conclusions?)"
    r"(?:\s*[:：]\s*[^。！？!?]{0,30})?\s*$",
    re.I,
)
TAIL_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"[【\[]?\s*(?:参\s*考\s*文\s*献|注\s*释|附\s*注)\s*[】\]]?|"
    r"references?|bibliography|"
    r"[（(]?\s*责\s*任\s*编\s*辑(?:\s*[:：])?|"
    r"abstract(?:\s*[:：]|\s+)"
    r")",
    re.I,
)
PAGE_NOTE_RULE_RE = re.compile(r"^\s*[-‐‑‒–—―─━_＿]{5,}\s*$")
PAGE_NOTE_METADATA_RE = re.compile(
    r"^\s*(?:[*＊※†‡]+\s*)?"
    r"(?:作者简介|基金项目|基金资助|项目资助|收稿日期|通讯作者)\s*[:：]"
)
PAGE_NOTE_SOURCE_CUE_RE = re.compile(
    r"(?:参见|详见|转引|同前注|前引|载《|出版社|"
    r"第\s*\d+\s*页|数据来源|资料来源|https?://|doi\s*[:/])",
    re.I,
)
_NUMBERED_NOTE_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("corner", re.compile(r"^\s*〔\s*(\d{1,3})\s*〕")),
    ("square", re.compile(r"^\s*[【\[［]\s*(\d{1,3})\s*[】\]］]")),
    ("paren", re.compile(r"^\s*[（(]\s*(\d{1,3})\s*[）)]")),
)
_CIRCLED_NOTE_RE = re.compile(r"^\s*([①-⑳㉑-㊿])")
_STAR_NOTE_RE = re.compile(r"^\s*([*＊※†‡]{1,4})")
TABLE_SIGNIFICANCE_RE = re.compile(
    r"^[\s*＊pP<=>≤≥0-9.,，;；:+\-()（）[\]]{2,}$"
)
DECORATED_PAGE_NUMBER_RE = re.compile(
    r"^\s*[·•・⋅∙]\s*(\d{1,4})\s*[·•・⋅∙]\s*$"
)
BOUNDARY_PAGE_NUMBER_RE = re.compile(
    r"^(?:[-—–\s]*\d{1,4}[-—–\s]*|[第\s]*\d{1,4}\s*页)$"
)
REPEATED_HEADER_DATA_CUE_RE = re.compile(
    r"^\s*(?:"
    r"n\s*[:=]|p\s*[<=>≤≥]|r\s*[:=]|"
    r"样本(?:量|数)?|观测值|观察值|频数|频率|百分比|"
    r"均值|平均值|中位数|标准差|标准误|系数|"
    r"置信区间|最小值|最大值|合计|总计"
    r")(?=\s|[:：=,，;；]|$|\d)",
    re.I,
)
REPEATED_HEADER_SCAN_DEPTH = 3


def visible_chars(value: str) -> int:
    return sum(
        1 for character in unicodedata.normalize("NFKC", value)
        if not character.isspace() and unicodedata.category(character) not in {"Cf", "Cc", "Cs"}
    )


def _boundary_token(value: str) -> str:
    return re.sub(
        r"[^0-9a-z\u3400-\u9fff]+", "",
        unicodedata.normalize("NFKC", value).casefold(),
    )


def normalized_source_unit_lines(units: Sequence[str]) -> dict[int, list[str]]:
    """Build the immutable ``crim-source-lines/1`` coordinate map.

    PDF units are the physical pages emitted by
    ``pdftotext -enc UTF-8 SOURCE -`` without ``-layout``. HTML units are the
    visible blocks selected by the caller. Each unit is normalized with NFKC,
    split into lines, collapsed to single ASCII spaces, stripped, and emptied
    lines are discarded. Unit numbers are one-based and line indexes are
    zero-based. No boundary removal may run before this function.
    """

    result: dict[int, list[str]] = {}
    for unit_index, value in enumerate(units, start=1):
        normalized = unicodedata.normalize("NFKC", value or "")
        retained: list[str] = []
        for line in normalized.splitlines() or [normalized]:
            line = re.sub(r"\s+", " ", line).strip()
            if line:
                retained.append(line)
        result[unit_index] = retained
    return result


def source_line_map_sha256_from_lines(
    unit_lines: Mapping[int, Sequence[str]],
) -> str:
    """Hash the full source-line map without returning source prose."""

    if (any(not isinstance(key, int) or isinstance(key, bool) for key in unit_lines)
            or set(unit_lines) != set(range(1, len(unit_lines) + 1))):
        raise ValueError("source_line_map_unit_sequence_invalid")
    ordered = [list(unit_lines[index]) for index in range(1, len(unit_lines) + 1)]
    encoded = json.dumps(
        ordered, ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(
        SOURCE_LINE_COORDINATE_VERSION.encode("ascii") + b"\n" + encoded
    ).hexdigest()


def source_line_map_sha256(units: Sequence[str]) -> str:
    return source_line_map_sha256_from_lines(normalized_source_unit_lines(units))


def boundary_token_sha256(value: str) -> str:
    """Hash one normalized boundary line; the digest stores no source prose."""

    normalized = re.sub(
        r"\s+", " ", unicodedata.normalize("NFKC", value or ""),
    ).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def exclusion_range_sha256(lines: Sequence[str]) -> str:
    """Hash an ordered, normalized exclusion range with LF separators."""

    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _eligible_repeated_header_line(value: str) -> bool:
    """Return whether a line may participate in a repeated page-header cluster.

    The eventual frequency test is intentionally much stronger than this
    per-line screen.  Here we only reject structures that may be substantive:
    body/tail headings, table significance legends, numeric-only material,
    and common statistical rows.
    """

    count = visible_chars(value)
    if count < 2 or count > 120:
        return False
    if not re.search(r"[A-Za-z\u3400-\u9fff]", value):
        return False
    if (
        FRONT_HEADING_RE.match(value)
        or BODY_HEADING_RE.match(value)
        or CONCLUSION_HEADING_RE.match(value)
        or TAIL_HEADING_RE.match(value)
        or REPEATED_HEADER_DATA_CUE_RE.match(value)
        or TABLE_SIGNIFICANCE_RE.fullmatch(value)
    ):
        return False
    return True


def _longest_consecutive_run(values: Sequence[int]) -> int:
    longest = 0
    current = 0
    previous: int | None = None
    for value in sorted(set(values)):
        if previous is not None and value == previous + 1:
            current += 1
        else:
            current = 1
        longest = max(longest, current)
        previous = value
    return longest


def _repeated_unit_boundary_noise(
    unit_lines: Mapping[int, Sequence[str]],
) -> set[tuple[int, int]]:
    """Find only high-confidence repeated headers and page-number sequences.

    PDF text extraction may place a third header line after an upstream
    two-line boundary cleaner, or insert a page number between two columns.
    Coordinates returned here refer to the original non-empty line indexes;
    recorded human boundaries therefore remain stable.  A repeated textual
    line is removable only when it occupies the first three lines of all but
    at most one non-empty unit.  Short header fragments are removed only as
    part of the same unit-for-unit cluster as a longer header line, and only
    when the fragment itself is among the first two original non-empty lines.

    Decorated numbers are removable only when at least half of the source
    units form a consistent page-number sequence, with a run of three or
    more consecutive units.  Lone decorated numbers, ordinary standalone
    numbers, parenthesized enumerations, statistics, and table cells remain.
    """

    nonempty_units = [unit for unit, lines in unit_lines.items() if lines]
    if len(nonempty_units) < 4:
        return set()

    noise: set[tuple[int, int]] = set()

    # The legacy ``/4`` pipeline removed these lines before segmentation, which changed every
    # subsequent page-local index. ``/5`` performs the same high-confidence
    # cleanup inside the raw coordinate map so review coordinates stay stable.
    boundary_counts: Counter[str] = Counter()
    for unit in nonempty_units:
        lines = unit_lines[unit]
        per_unit_tokens = {
            token for line in [*lines[:2], *lines[-2:]]
            if (
                (token := _boundary_token(line))
                and len(token) <= 120
                and visible_chars(line) >= 6
                and _eligible_repeated_header_line(line)
            )
        }
        boundary_counts.update(per_unit_tokens)
    repeated_boundary_threshold = max(2, math.ceil(len(nonempty_units) * 0.5))
    repeated_boundaries = {
        token for token, count in boundary_counts.items()
        if count >= repeated_boundary_threshold
    }
    for unit in nonempty_units:
        lines = unit_lines[unit]
        for local_index, line in enumerate(lines):
            at_boundary = local_index < 2 or local_index >= max(0, len(lines) - 2)
            if not at_boundary:
                continue
            token = _boundary_token(line)
            if token in repeated_boundaries:
                noise.add((unit, local_index))

    header_threshold = max(3, len(nonempty_units) - 1)
    header_occurrences: dict[str, list[tuple[int, int, str]]] = {}
    all_positions: dict[str, list[tuple[int, int]]] = {}
    for unit in nonempty_units:
        lines = unit_lines[unit]
        for local_index, line in enumerate(lines):
            token = _boundary_token(line)
            if token:
                all_positions.setdefault(token, []).append((unit, local_index))
            if (
                local_index < REPEATED_HEADER_SCAN_DEPTH
                and token
                and _eligible_repeated_header_line(line)
            ):
                header_occurrences.setdefault(token, []).append(
                    (unit, local_index, line)
                )

    repeated_headers: list[tuple[list[tuple[int, int, str]], set[int], bool]] = []
    for token, occurrences in header_occurrences.items():
        units = [unit for unit, _, _ in occurrences]
        unit_set = set(units)
        if len(units) != len(unit_set) or len(unit_set) < header_threshold:
            continue
        if any(
            local_index >= REPEATED_HEADER_SCAN_DEPTH
            for _, local_index in all_positions.get(token, [])
        ):
            continue
        is_long = max(visible_chars(line) for _, _, line in occurrences) >= 6
        repeated_headers.append((occurrences, unit_set, is_long))

    strong_unit_sets = [units for _, units, is_long in repeated_headers if is_long]
    for occurrences, unit_set, is_long in repeated_headers:
        if not is_long and unit_set not in strong_unit_sets:
            continue
        if is_long:
            noise.update((unit, local_index) for unit, local_index, _ in occurrences)
            continue
        noise.update(
            (unit, local_index)
            for unit, local_index, _ in occurrences
            if local_index < 2
        )

    page_number_occurrences: dict[int, dict[int, list[tuple[int, int]]]] = {}
    for unit in nonempty_units:
        for local_index, line in enumerate(unit_lines[unit]):
            match = DECORATED_PAGE_NUMBER_RE.fullmatch(line)
            boundary_match = BOUNDARY_PAGE_NUMBER_RE.fullmatch(line)
            if not match and not boundary_match:
                continue
            page_number_match = re.search(r"\d{1,4}", line)
            if page_number_match is None:
                continue
            offset = int(page_number_match.group(0)) - unit
            page_number_occurrences.setdefault(offset, {}).setdefault(unit, []).append(
                (unit, local_index)
            )
    page_threshold = max(3, math.ceil(len(nonempty_units) * 0.5))
    qualifying_sequences: list[tuple[int, list[tuple[int, int]]]] = []
    for offset, per_unit in page_number_occurrences.items():
        unambiguous = {
            unit: positions[0]
            for unit, positions in per_unit.items()
            if len(positions) == 1
        }
        units = sorted(unambiguous)
        if (
            len(units) >= page_threshold
            and _longest_consecutive_run(units) >= 3
        ):
            qualifying_sequences.append((offset, [unambiguous[unit] for unit in units]))
    if qualifying_sequences:
        sequence_sizes = Counter(
            len(positions) for _, positions in qualifying_sequences
        )
        largest_size = max(sequence_sizes)
        winners = [
            positions for _, positions in qualifying_sequences
            if len(positions) == largest_size
        ]
        if len(winners) == 1:
            noise.update(winners[0])
    return noise


@dataclass(frozen=True)
class ManualSemanticExclusion:
    source_unit: int
    start_line_index: int
    end_line_index_exclusive: int
    reason_code: str
    first_boundary_token_sha256: str
    last_boundary_token_sha256: str
    range_sha256: str

    def as_payload(self) -> dict[str, object]:
        return {
            "sourceUnit": self.source_unit,
            "startLineIndex": self.start_line_index,
            "endLineIndexExclusive": self.end_line_index_exclusive,
            "reasonCode": self.reason_code,
            "firstBoundaryTokenSha256": self.first_boundary_token_sha256,
            "lastBoundaryTokenSha256": self.last_boundary_token_sha256,
            "rangeSha256": self.range_sha256,
        }


@dataclass(frozen=True)
class SemanticBodyReview:
    status: str
    source_sha256: str | None
    coordinate_system_version: str | None
    extractor_profile: str | None
    source_line_map_sha256: str | None
    reviewed_categories: tuple[str, ...]
    preservation_checks: tuple[tuple[str, bool], ...]
    manual_exclusions: tuple[ManualSemanticExclusion, ...]
    reviewed_by: str | None
    reviewed_at: str | None

    def as_payload(self) -> dict[str, object]:
        return {
            "status": self.status,
            "sourceSha256": self.source_sha256,
            "coordinateSystemVersion": self.coordinate_system_version,
            "extractorProfile": self.extractor_profile,
            "sourceLineMapSha256": self.source_line_map_sha256,
            "reviewedCategories": list(self.reviewed_categories),
            "preservationChecks": dict(self.preservation_checks),
            "manualExclusions": [
                exclusion.as_payload() for exclusion in self.manual_exclusions
            ],
            "reviewedBy": self.reviewed_by,
            "reviewedAt": self.reviewed_at,
        }


@dataclass(frozen=True)
class SourceLineOrderReview:
    """Optional, page-local visual-order review over immutable source lines."""

    status: str
    source_sha256: str
    coordinate_system_version: str
    extractor_profile: str
    source_line_map_sha256: str
    reviewed_by: str
    reviewed_at: str
    unit_orders: Mapping[int, tuple[int, ...]]
    keep_source_units: tuple[int, ...]
    review_sha256: str

    def as_payload(self) -> dict[str, object]:
        return {
            "schemaVersion": SOURCE_LINE_ORDER_REVIEW_SCHEMA,
            "status": self.status,
            "sourceSha256": self.source_sha256,
            "coordinateSystemVersion": self.coordinate_system_version,
            "extractorProfile": self.extractor_profile,
            "sourceLineMapSha256": self.source_line_map_sha256,
            "reviewedBy": self.reviewed_by,
            "reviewedAt": self.reviewed_at,
            "unitOrders": {
                str(unit): list(order) for unit, order in sorted(self.unit_orders.items())
            },
            "keepSourceUnits": list(self.keep_source_units),
            "reviewSha256": self.review_sha256,
        }


def source_line_order_review_hash(payload: Mapping[str, object]) -> str:
    """Hash a review declaration excluding its self-binding hash."""

    unsigned = dict(payload)
    unsigned.pop("reviewSha256", None)
    encoded = json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(
        SOURCE_LINE_ORDER_REVIEW_SCHEMA.encode("ascii") + b"\n" + encoded
    ).hexdigest()


def parse_source_line_order_review(value: object) -> SourceLineOrderReview | None:
    """读取规范复核声明；排版提案须先经审查，不能作为声明的别名输入。"""

    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("source_line_order_review_not_object")
    if value.get("schemaVersion") != SOURCE_LINE_ORDER_REVIEW_SCHEMA:
        raise ValueError("source_line_order_review_schema_mismatch")
    if value.get("status") != "complete":
        raise ValueError("source_line_order_review_incomplete")
    source_sha = value.get("sourceSha256")
    coordinate = value.get("coordinateSystemVersion")
    extractor = value.get("extractorProfile")
    line_map = value.get("sourceLineMapSha256")
    reviewed_by = value.get("reviewedBy")
    reviewed_at = value.get("reviewedAt")
    review_sha = value.get("reviewSha256")
    if not all(isinstance(item, str) and item for item in (source_sha, coordinate, extractor, line_map, reviewed_by, reviewed_at, review_sha)):
        raise ValueError("source_line_order_review_binding_missing")
    try:
        parsed_reviewed_at = dt.datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("source_line_order_review_reviewed_at_invalid") from exc
    if parsed_reviewed_at.tzinfo is None:
        raise ValueError("source_line_order_review_reviewed_at_timezone_missing")
    allowed = {
        "schemaVersion", "status", "sourceSha256", "coordinateSystemVersion",
        "extractorProfile", "sourceLineMapSha256", "reviewedBy", "reviewedAt",
        "unitOrders", "keepSourceUnits", "reviewSha256",
    }
    if set(value) != allowed:
        raise ValueError("source_line_order_review_unknown_or_missing_field")
    orders_value = value.get("unitOrders")
    if not isinstance(orders_value, Mapping) or not orders_value:
        raise ValueError("source_line_order_review_orders_missing")
    unit_orders: dict[int, tuple[int, ...]] = {}
    for raw_unit, raw_order in orders_value.items():
        if not isinstance(raw_unit, str) or not re.fullmatch(r"[1-9][0-9]*", raw_unit):
            raise ValueError("source_line_order_review_unit_invalid")
        unit = int(raw_unit)
        if not isinstance(raw_order, (list, tuple)):
            raise ValueError("source_line_order_review_order_invalid")
        order: list[int] = []
        for index in raw_order:
            if not isinstance(index, int) or isinstance(index, bool):
                raise ValueError("source_line_order_review_index_invalid")
            order.append(index)
        unit_orders[unit] = tuple(order)
    keep_value = value.get("keepSourceUnits")
    if not isinstance(keep_value, list) or any(
        not isinstance(item, int) or isinstance(item, bool) for item in keep_value
    ) or len(set(keep_value)) != len(keep_value):
        raise ValueError("source_line_order_review_keep_units_invalid")
    if keep_value != sorted(unit_orders):
        raise ValueError("source_line_order_review_keep_units_incomplete")
    declared_hash = review_sha.casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", declared_hash) or source_line_order_review_hash(value) != declared_hash:
        raise ValueError("source_line_order_review_hash_mismatch")
    return SourceLineOrderReview(
        "complete", source_sha, coordinate, extractor, line_map,
        reviewed_by, reviewed_at, unit_orders, tuple(keep_value), declared_hash,
    )


def source_line_order_review_binding_error(
    review: SourceLineOrderReview | None,
    *, source_sha256: str | None,
    unit_lines: Mapping[int, Sequence[str]],
    extractor_profile: str,
) -> str | None:
    """Validate source-bound, page-local permutations fail closed."""

    if review is None:
        return None
    # 内部调用者也可能直接构造 dataclass，仍须经过同一套类型与完整字段校验。
    try:
        parse_source_line_order_review(review.as_payload())
    except ValueError as exc:
        return str(exc)
    except (AttributeError, TypeError, OverflowError):
        return "source_line_order_review_declaration_invalid"
    if review.status != "complete" or not review.reviewed_by or not review.reviewed_at:
        return "source_line_order_review_provenance_incomplete"
    if not re.fullmatch(r"[0-9a-f]{64}", review.source_sha256):
        return "source_line_order_review_source_hash_invalid"
    if not re.fullmatch(r"[0-9a-f]{64}", review.source_line_map_sha256):
        return "source_line_order_review_line_map_hash_invalid"
    try:
        reviewed_at = dt.datetime.fromisoformat(review.reviewed_at.replace("Z", "+00:00"))
    except ValueError:
        return "source_line_order_review_reviewed_at_invalid"
    if reviewed_at.tzinfo is None:
        return "source_line_order_review_reviewed_at_timezone_missing"
    if not re.fullmatch(r"[0-9a-f]{64}", review.review_sha256):
        return "source_line_order_review_hash_invalid"
    if source_line_order_review_hash(review.as_payload()) != review.review_sha256:
        return "source_line_order_review_hash_mismatch"
    if review.source_sha256 != source_sha256:
        return "source_line_order_review_source_hash_mismatch"
    if review.coordinate_system_version != SOURCE_LINE_COORDINATE_VERSION:
        return "source_line_order_review_coordinate_system_mismatch"
    if review.extractor_profile != extractor_profile:
        return "source_line_order_review_extractor_profile_mismatch"
    if review.source_line_map_sha256 != source_line_map_sha256_from_lines(unit_lines):
        return "source_line_order_review_source_line_map_drift"
    if any(unit not in review.keep_source_units for unit in review.unit_orders):
        return "source_line_order_review_keep_units_incomplete"
    if any(unit < 1 or unit > len(unit_lines) for unit in review.keep_source_units):
        return "source_line_order_review_keep_unit_out_of_range"
    for unit, order in review.unit_orders.items():
        lines = unit_lines.get(unit)
        if lines is None:
            return "source_line_order_review_unit_out_of_range"
        expected = list(range(len(lines)))
        if len(order) != len(lines):
            return "source_line_order_review_line_count_mismatch"
        if sorted(order) != expected:
            return "source_line_order_review_not_a_permutation"
    return None


def semantic_review_binding_error(
    review: SemanticBodyReview | None,
    *,
    source_sha256: str | None,
    unit_lines: Mapping[int, Sequence[str]],
) -> str | None:
    """Return a fail-closed reason when a semantic review binding has drifted."""

    if review is None or review.status != "complete":
        return "semantic_body_review_incomplete"
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha256 or ""):
        return "semantic_review_actual_source_hash_invalid"
    if review.source_sha256 != source_sha256:
        return "semantic_review_source_hash_mismatch"
    if review.coordinate_system_version != SOURCE_LINE_COORDINATE_VERSION:
        return "semantic_review_coordinate_system_mismatch"
    if review.extractor_profile not in SEMANTIC_EXTRACTOR_PROFILES:
        return "semantic_review_extractor_profile_mismatch"
    actual_line_map_sha256 = source_line_map_sha256_from_lines(unit_lines)
    if review.source_line_map_sha256 != actual_line_map_sha256:
        return "semantic_review_source_line_map_drift"
    if review.reviewed_categories != SEMANTIC_REVIEW_CATEGORIES:
        return "semantic_review_categories_incomplete"
    if review.preservation_checks != tuple(
        (name, True) for name in SEMANTIC_PRESERVATION_CHECKS
    ):
        return "semantic_review_preservation_checks_incomplete"
    if not review.reviewed_by or not review.reviewed_at:
        return "semantic_review_provenance_incomplete"

    ordered = sorted(
        review.manual_exclusions,
        key=lambda item: (
            item.source_unit,
            item.start_line_index,
            item.end_line_index_exclusive,
            item.reason_code,
        ),
    )
    if list(review.manual_exclusions) != ordered:
        return "semantic_exclusions_order_invalid"
    previous_unit = -1
    previous_end = -1
    for exclusion in review.manual_exclusions:
        if exclusion.reason_code not in SEMANTIC_EXCLUSION_REASON_CODES:
            return "semantic_exclusion_reason_invalid"
        lines = unit_lines.get(exclusion.source_unit)
        if lines is None:
            return "semantic_exclusion_source_unit_out_of_range"
        if (
            not 0 <= exclusion.start_line_index
            < exclusion.end_line_index_exclusive <= len(lines)
        ):
            return "semantic_exclusion_line_range_out_of_range"
        if exclusion.source_unit == previous_unit and exclusion.start_line_index < previous_end:
            return "semantic_exclusion_ranges_overlap"
        selected = list(lines[
            exclusion.start_line_index:exclusion.end_line_index_exclusive
        ])
        if (
            exclusion.first_boundary_token_sha256
            != boundary_token_sha256(selected[0])
            or exclusion.last_boundary_token_sha256
            != boundary_token_sha256(selected[-1])
            or exclusion.range_sha256 != exclusion_range_sha256(selected)
        ):
            return "semantic_exclusion_hash_mismatch"
        previous_unit = exclusion.source_unit
        previous_end = exclusion.end_line_index_exclusive
    return None


@dataclass(frozen=True)
class ArticleBodySegmentation:
    status: str
    reason: str
    document_chars: int
    article_body_chars: int
    body_start_unit: int | None
    body_start_line_index: int | None
    body_end_unit: int | None
    conclusion_start_unit: int | None
    tail_start_unit: int | None
    front_matter_excluded: bool
    tail_matter_excluded: bool
    page_notes_excluded: bool
    page_note_units: tuple[int, ...]
    manual_page_note_boundaries_used: bool
    manual_body_start_boundary_used: bool
    body_text: str
    body_units: tuple[str, ...]
    semantic_purity_status: str = "manual_review"
    semantic_purity_reason: str = "semantic_body_review_incomplete"
    manual_exclusions: tuple[ManualSemanticExclusion, ...] = ()
    semantic_excluded_line_count: int = 0
    semantic_excluded_visible_chars: int = 0
    source_line_map_sha256: str = ""
    article_body_sha256: str | None = None
    source_line_order_review: SourceLineOrderReview | None = None
    tail_boundary_fallback: tuple[int, int] | None = None
    pdf_text_extraction_review: PdfTextExtractionReview | None = None
    article_tail_boundary_review: ArticleTailBoundaryReview | None = None


def _starting_note_marker(line: str) -> tuple[str, str, int] | None:
    for family, pattern in _NUMBERED_NOTE_MARKERS:
        match = pattern.match(line)
        if match:
            return family, str(int(match.group(1))), match.end()
    match = _CIRCLED_NOTE_RE.match(line)
    if match:
        return "circled", match.group(1), match.end()
    match = _STAR_NOTE_RE.match(line)
    if match:
        return "star", unicodedata.normalize("NFKC", match.group(1)), match.end()
    return None


def _contains_note_marker(line: str, family: str, value: str) -> bool:
    if family in {"corner", "square", "paren"}:
        number = re.escape(value)
        patterns = {
            "corner": rf"〔\s*{number}\s*〕",
            "square": rf"[【\[［]\s*{number}\s*[】\]］]",
            "paren": rf"[（(]\s*{number}\s*[）)]",
        }
        return re.search(patterns[family], line) is not None
    if family == "circled":
        return value in line
    normalized = unicodedata.normalize("NFKC", line)
    return value in normalized


def _looks_like_note_definition(line: str, marker_end: int) -> bool:
    return visible_chars(line[marker_end:]) >= 4


def _looks_like_table_significance(line: str, marker_end: int) -> bool:
    """Identify star-prefixed numeric cells and significance legends.

    These strings often appear near the bottom of a regression table.  They
    must remain in the article body and must not be treated as page notes.
    The check is deliberately narrow: source cues or CJK prose keep the line
    available to the ordinary page-note review logic.
    """

    remainder = unicodedata.normalize("NFKC", line[marker_end:]).strip()
    if not remainder or PAGE_NOTE_SOURCE_CUE_RE.search(remainder):
        return False
    if re.search(r"[\u3400-\u9fff]", remainder):
        return False
    normalized_line = unicodedata.normalize("NFKC", line).strip()
    return TABLE_SIGNIFICANCE_RE.fullmatch(normalized_line) is not None


def _looks_like_substantive_unnumbered_intro(lines: Sequence[str]) -> bool:
    """Flag likely body prose between keywords and the first body heading.

    The heuristic only blocks silent automatic truncation.  It never promotes
    the candidate prose into the body without a recorded human boundary.
    """

    text = "\n".join(lines)
    visible = visible_chars(text)
    if visible < 100:
        return False
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    if cjk / visible < 0.40:
        return False
    sentence_ends = len(re.findall(r"[。！？!?]", text))
    return sentence_ends >= 2


def segment_article_body(
    units: Sequence[str], *,
    source_format: str = "pdf",
    body_start_boundary: tuple[int, int] | None = None,
    page_note_boundaries: Mapping[int, int] | None = None,
    reviewed_keep_units: AbstractSet[int] | None = None,
    semantic_body_review: SemanticBodyReview | None = None,
    source_line_order_review: SourceLineOrderReview | None = None,
    pdf_text_extraction_review: PdfTextExtractionReview | None = None,
    article_tail_boundary_review: ArticleTailBoundaryReview | None = None,
    source_sha256: str | None = None,
) -> ArticleBodySegmentation:
    """Return a conservative segmentation using one-based source-unit locators.

    A unit is a PDF page or a substantive HTML visible block.  Boundary
    detection uses individual lines inside units, while locators remain bound
    to the source units. ``page_note_boundaries`` may supply reviewed,
    one-based unit numbers mapped to the zero-based index of the first
    page-note line among that unit's non-empty lines. Missing or ambiguous
    body, tail, or page-note boundaries fail closed. ``reviewed_keep_units``
    contains one-based units that a recorded human review has confirmed must
    remain intact. A unit cannot be both retained and cut.
    ``body_start_boundary`` may supply a reviewed one-based unit number and
    zero-based first-included non-empty line index. It is used only after the
    abstract/keyword boundary has independently been established.

    All three kinds of reviewed coordinates refer to ``crim-source-lines/1``:
    the raw source units normalized into non-empty lines before any header,
    page-number, front-matter, tail-matter, or page-note removal. Formal
    segmentation runs first. A complete semantic review is then verified
    against the source hash and raw line-map hash; its non-overlapping ranges
    may remove only lines that remain in the formally segmented body. This
    order prevents duplicate deletion and keeps existing boundary coordinates
    stable. Form segmentation and semantic purity are reported separately.
    """

    cleaned = [unicodedata.normalize("NFKC", value or "") for value in units]
    document_chars = sum(visible_chars(value) for value in cleaned)
    unit_lines = normalized_source_unit_lines(cleaned)
    line_map_sha256 = source_line_map_sha256_from_lines(unit_lines)
    semantic_binding_error = semantic_review_binding_error(
        semantic_body_review,
        source_sha256=source_sha256,
        unit_lines=unit_lines,
    )
    order_binding_error = source_line_order_review_binding_error(
        source_line_order_review,
        source_sha256=source_sha256,
        unit_lines=unit_lines,
        extractor_profile=(
            pdf_text_extraction_review.profile
            if pdf_text_extraction_review is not None
            else (PDF_EXTRACTOR_PROFILE if source_format == "pdf" else HTML_EXTRACTOR_PROFILE)
        ),
    )
    if pdf_text_extraction_review is not None:
        try:
            parsed_extraction_review = parse_pdf_text_extraction_review(pdf_text_extraction_review.as_payload() if isinstance(pdf_text_extraction_review, PdfTextExtractionReview) else pdf_text_extraction_review)
        except ValueError as exc:
            parsed_extraction_review = None
            order_binding_error = str(exc)
        if parsed_extraction_review is not None:
            if pdf_text_extraction_binding_error(
                parsed_extraction_review, source_sha256=source_sha256 or ""
            ) is not None:
                order_binding_error = "pdf_text_extraction_review_binding_invalid"
            pdf_text_extraction_review = parsed_extraction_review
    tail_parse_error = None
    if article_tail_boundary_review is not None:
        try:
            parsed_tail_review = parse_article_tail_boundary_review(
                article_tail_boundary_review.as_payload()
                if isinstance(article_tail_boundary_review, ArticleTailBoundaryReview)
                else article_tail_boundary_review
            )
        except ValueError as exc:
            parsed_tail_review = None
            tail_parse_error = str(exc)
        else:
            article_tail_boundary_review = parsed_tail_review
    tail_review_error = tail_parse_error or article_tail_boundary_binding_error(
        article_tail_boundary_review,
        source_sha256=source_sha256,
        source_line_map_sha256=line_map_sha256,
        unit_lines=unit_lines,
        source_format=source_format,
    )
    if source_line_order_review is not None and source_format != "pdf":
        order_binding_error = "source_line_order_review_pdf_only"
    if (
        source_line_order_review is not None
        and source_line_order_review.extractor_profile == PYMuPDF_EXTRACTOR_PROFILE
        and pdf_text_extraction_review is None
    ):
        order_binding_error = "source_line_order_review_requires_pdf_extraction_review"
    if (
        pdf_text_extraction_review is not None
        and semantic_body_review is not None
        and semantic_body_review.extractor_profile != pdf_text_extraction_review.profile
    ):
        semantic_binding_error = "semantic_extractor_profile_mismatch"
    if order_binding_error is not None:
        source_line_order_review = None
    boundary_noise = _repeated_unit_boundary_noise(unit_lines)
    order_by_unit = (
        {unit: list(order) for unit, order in source_line_order_review.unit_orders.items()}
        if source_line_order_review is not None else {}
    )
    lines: list[tuple[int, int, str]] = [
        (unit_index, local_index, unit_lines[unit_index][local_index])
        for unit_index in unit_lines
        for local_index in order_by_unit.get(unit_index, list(range(len(unit_lines[unit_index]))))
        if (unit_index, local_index) not in boundary_noise
    ]
    front_candidates = [
        offset for offset, (_, _, line) in enumerate(lines)
        if FRONT_HEADING_RE.match(line)
    ]
    keyword_candidates = [
        offset for offset, (_, _, line) in enumerate(lines)
        if KEYWORD_HEADING_RE.match(line)
    ]
    body_candidates = [(unit, offset) for offset, (unit, _, line) in enumerate(lines) if BODY_HEADING_RE.match(line)]
    tail_candidates = [(unit, offset) for offset, (unit, _, line) in enumerate(lines) if TAIL_HEADING_RE.match(line)]

    def failed(reason: str) -> ArticleBodySegmentation:
        return ArticleBodySegmentation(
            "manual_review", reason, document_chars, 0, None, None, None, None,
            None, False, False, False, (), False, False, "", (),
            (
                "manual_review"
                if semantic_binding_error is not None else "not_evaluated"
            ),
            semantic_binding_error or "article_body_segmentation_not_passed",
            (), 0, 0, line_map_sha256, None,
        )

    if order_binding_error is not None:
        return failed(order_binding_error)
    if tail_review_error is not None:
        return failed(tail_review_error)

    reviewed_body_start: tuple[int, int] | None = None
    if body_start_boundary is not None:
        if (
            not isinstance(body_start_boundary, tuple)
            or len(body_start_boundary) != 2
        ):
            return failed("manual_body_start_boundary_invalid")
        raw_unit, raw_line = body_start_boundary
        if (
            not isinstance(raw_unit, int) or isinstance(raw_unit, bool)
            or not isinstance(raw_line, int) or isinstance(raw_line, bool)
            or raw_unit < 1 or raw_unit > len(cleaned)
            or raw_line < 0 or raw_line >= len(unit_lines[raw_unit])
        ):
            return failed("manual_body_start_boundary_invalid")
        reviewed_body_start = (raw_unit, raw_line)

    reviewed_boundaries: dict[int, int] = {}
    if page_note_boundaries is not None:
        if not isinstance(page_note_boundaries, Mapping):
            return failed("manual_page_note_boundaries_invalid")
        for raw_unit, raw_line in page_note_boundaries.items():
            if (
                not isinstance(raw_unit, int) or isinstance(raw_unit, bool)
                or not isinstance(raw_line, int) or isinstance(raw_line, bool)
                or raw_unit < 1 or raw_unit > len(cleaned)
                or raw_line < 0 or raw_line > len(unit_lines[raw_unit])
            ):
                return failed("manual_page_note_boundaries_invalid")
            reviewed_boundaries[raw_unit] = raw_line
    reviewed_keeps: set[int] = set()
    if reviewed_keep_units is not None:
        if not isinstance(reviewed_keep_units, AbstractSet):
            return failed("manual_page_note_keep_units_invalid")
        for raw_unit in reviewed_keep_units:
            if (
                not isinstance(raw_unit, int) or isinstance(raw_unit, bool)
                or raw_unit < 1 or raw_unit > len(cleaned)
            ):
                return failed("manual_page_note_keep_units_invalid")
            reviewed_keeps.add(raw_unit)
    if source_line_order_review is not None:
        reviewed_keeps.update(source_line_order_review.keep_source_units)
    if set(reviewed_boundaries) & reviewed_keeps:
        return failed("manual_page_note_review_conflict")

    if not lines or not front_candidates:
        return failed("front_matter_boundary_not_established")
    # A numbered list inside an abstract is not a body heading.  Require an
    # early keyword marker as the end of front matter before accepting any
    # numbered body start.  A source without that observable boundary stays in
    # manual review rather than guessing.  Late English abstracts/keywords are
    # tail matter and must not move the body start past the actual paper.
    early_limit = max(1, math.ceil(len(lines) * 0.45))
    early_front = [offset for offset in front_candidates if offset < early_limit]
    if not early_front:
        return failed("front_matter_boundary_implausibly_late")
    early_keywords = [
        offset for offset in keyword_candidates
        if early_front[0] <= offset < early_limit
    ]
    if not early_keywords:
        return failed("keyword_boundary_not_established")
    front_boundary = early_keywords[0]
    body_candidates = [
        (unit, offset) for unit, offset in body_candidates
        if offset > front_boundary
    ]
    if reviewed_body_start is not None:
        matching_offsets = [
            offset for offset, (unit, local, _) in enumerate(lines)
            if (unit, local) == reviewed_body_start
        ]
        if len(matching_offsets) != 1:
            return failed("manual_body_start_boundary_invalid")
        body_line = matching_offsets[0]
        body_unit = reviewed_body_start[0]
        if body_line <= front_boundary:
            return failed("manual_body_start_boundary_not_after_front_matter")
        if body_candidates and body_line > body_candidates[0][1]:
            return failed("manual_body_start_boundary_later_than_automatic")
    else:
        if not body_candidates:
            return failed("article_body_start_not_established")
        body_unit, body_line = body_candidates[0]
        interstitial = [line for _, _, line in lines[front_boundary + 1:body_line]]
        if _looks_like_substantive_unnumbered_intro(interstitial):
            return failed("possible_unnumbered_body_before_first_heading")
    # Body must start after identified front matter and in the first 45% of
    # the source.  This rejects abstract-only exports padded to a large size.
    if body_line >= early_limit:
        return failed("article_body_start_implausibly_late")
    later_tails = [(unit, offset) for unit, offset in tail_candidates if offset > body_line]
    if later_tails and article_tail_boundary_review is not None:
        return failed("article_tail_boundary_review_conflicts_with_detected_tail")
    tail_boundary_fallback: tuple[int, int] | None = None
    if not later_tails and article_tail_boundary_review is not None:
        tail_unit = article_tail_boundary_review.source_unit
        tail_raw_line = article_tail_boundary_review.first_excluded_line_index
        # 尾界使用未清理的原始坐标。页码已从 lines 排除时，不能要求
        # 首排除行仍存在，更不能通过提前删掉正文末句来寻找有效坐标。
        raw_order = order_by_unit.get(tail_unit, list(range(len(unit_lines[tail_unit]))))
        if tail_raw_line == len(unit_lines[tail_unit]):
            tail_line = len(lines)
        else:
            position = raw_order.index(tail_raw_line)
            retained_prefix = set(raw_order[:position])
            tail_line = sum(
                1 for unit, local, _ in lines
                if unit < tail_unit or (unit == tail_unit and local in retained_prefix)
            )
        if tail_line < 0 or tail_unit != len(cleaned) or tail_line <= body_line or tail_line <= math.floor(len(lines) * 0.45):
            return failed("article_tail_boundary_review_body_early_cut")
        tail_boundary_fallback = None
    elif not later_tails:
        # Narrow fallback: a complete, reviewed final-page page-note cut may
        # establish the tail only for PDFs.  It must look like a real source
        # footnote definition (or explicit metadata), and must occur late.
        fallback_unit = len(cleaned)
        fallback_raw_line = (
            reviewed_boundaries.get(fallback_unit)
            if source_format == "pdf" else None
        )
        fallback_line_offset = None
        if fallback_raw_line is not None:
            fallback_candidates = [
                offset for offset, (unit, local, _) in enumerate(lines)
                if unit == fallback_unit and local == fallback_raw_line
            ]
            if len(fallback_candidates) == 1:
                candidate_line = unit_lines[fallback_unit][fallback_raw_line]
                marker = _starting_note_marker(candidate_line)
                plain_marker = re.match(r"^\s*\d{1,3}\s+", candidate_line)
                remainder = candidate_line[marker[2]:] if marker else candidate_line
                if marker is None and plain_marker is not None:
                    remainder = candidate_line[plain_marker.end():]
                source_cue = PAGE_NOTE_SOURCE_CUE_RE.search(remainder) is not None
                metadata_note = PAGE_NOTE_METADATA_RE.match(candidate_line) is not None
                late_enough = fallback_candidates[0] > math.floor(len(lines) * 0.45)
                if metadata_note or ((marker is not None or plain_marker is not None) and source_cue):
                    if late_enough:
                        fallback_line_offset = fallback_candidates[0]
        if fallback_line_offset is None:
            return failed("tail_boundary_not_established")
        tail_unit, tail_line = fallback_unit, fallback_line_offset
        tail_boundary_fallback = (fallback_unit, fallback_raw_line)
    elif article_tail_boundary_review is None:
        tail_unit, tail_line = later_tails[0]
    if tail_line <= math.floor(len(lines) * 0.45):
        return failed("tail_boundary_implausibly_early")
    body_pairs = lines[body_line:tail_line]
    body_unit_indices = {unit for unit, _, _ in body_pairs}
    if (set(reviewed_boundaries) | reviewed_keeps) - body_unit_indices:
        return failed("manual_page_note_boundary_outside_article_body")
    detected_boundaries: dict[int, int] = {}
    if tail_boundary_fallback is not None:
        detected_boundaries[tail_boundary_fallback[0]] = tail_boundary_fallback[1]
    fallback_boundary_unit = tail_boundary_fallback[0] if tail_boundary_fallback else None
    ambiguous_units: set[int] = set()
    for unit_index in sorted(body_unit_indices):
        all_unit_lines = unit_lines[unit_index]
        active = [(local, line) for unit, local, line in body_pairs if unit == unit_index]
        if not active:
            continue
        first_active = active[0][0]
        last_active = active[-1][0]
        if unit_index in reviewed_keeps:
            continue
        if unit_index == fallback_boundary_unit:
            # The fallback point already served as the tail boundary.  Do not
            # re-enter it as an in-body cut, which would be outside body_pairs.
            continue
        if unit_index in reviewed_boundaries:
            boundary = reviewed_boundaries[unit_index]
            if boundary < first_active or boundary > last_active:
                return failed("manual_page_note_boundary_outside_article_body")
            detected_boundaries[unit_index] = boundary
            continue
        footer_floor = max(1, math.ceil(len(all_unit_lines) * 0.35))
        automatic: list[int] = []
        marker_candidates: list[tuple[int, str, str, bool, bool]] = []
        for local_index, line in active:
            if local_index < footer_floor:
                continue
            if PAGE_NOTE_RULE_RE.fullmatch(line) or PAGE_NOTE_METADATA_RE.match(line):
                automatic.append(local_index)
                continue
            marker = _starting_note_marker(line)
            if marker is None:
                continue
            family, value, marker_end = marker
            if family == "star" and _looks_like_table_significance(line, marker_end):
                continue
            prior_occurrence = any(
                _contains_note_marker(previous, family, value)
                for previous in all_unit_lines[:local_index]
            )
            has_definition_text = _looks_like_note_definition(line, marker_end)
            # Some PDF fonts place the marker and its note text on adjacent
            # extraction lines. A repeated marker still identifies the later
            # page-bottom occurrence; a lone marker-only line may be an inline
            # anchor and is left untouched.
            if not has_definition_text and not prior_occurrence:
                continue
            source_cue = PAGE_NOTE_SOURCE_CUE_RE.search(line[marker_end:]) is not None
            # Parenthesized numbers are common in tables and ordinary
            # paragraph-level enumerations. Without an earlier inline marker
            # or a recognizable source cue they do not justify page-note
            # review or exclusion.
            if family == "paren" and not prior_occurrence and not source_cue:
                continue
            marker_candidates.append((local_index, family, value, prior_occurrence, source_cue))
            if prior_occurrence or (source_cue and family != "paren"):
                automatic.append(local_index)
        # Two or more consecutively ordered bracket/circled definitions form
        # a page-note suffix even when an inline anchor was lost in extraction.
        numbered = [
            candidate for candidate in marker_candidates
            if candidate[1] in {"corner", "square", "circled"}
        ]
        numeric_values: list[int] = []
        for _, family, value, _, _ in numbered:
            if family == "circled":
                numeric_values.append(ord(value))
            else:
                numeric_values.append(int(value))
        if (
            len(numbered) >= 2
            and all(right > left for left, right in zip(numeric_values, numeric_values[1:]))
        ):
            automatic.append(numbered[0][0])
        star_candidates = [candidate for candidate in marker_candidates if candidate[1] == "star"]
        if len(star_candidates) >= 2:
            automatic.append(star_candidates[0][0])
        if automatic:
            boundary = min(automatic)
            # A later substantive heading makes a purely typographic cut
            # unsafe. Keep the source out of aggregation for human review.
            if any(
                local > boundary and BODY_HEADING_RE.match(line)
                for local, line in active
            ):
                ambiguous_units.add(unit_index)
            else:
                detected_boundaries[unit_index] = boundary
        elif marker_candidates:
            ambiguous_units.add(unit_index)
    if ambiguous_units:
        return failed("page_note_boundary_ambiguous")

    structurally_retained_pairs = [
        pair for pair in body_pairs
        if pair[0] not in detected_boundaries or pair[1] < detected_boundaries[pair[0]]
    ]
    if not structurally_retained_pairs:
        return failed("article_body_empty_after_page_note_exclusion")

    applied_exclusions: tuple[ManualSemanticExclusion, ...] = ()
    semantic_excluded_coordinates: set[tuple[int, int]] = set()
    semantic_excluded_visible_chars = 0
    if semantic_binding_error is None:
        assert semantic_body_review is not None
        applied_exclusions = semantic_body_review.manual_exclusions
        for exclusion in applied_exclusions:
            for line_index in range(
                exclusion.start_line_index,
                exclusion.end_line_index_exclusive,
            ):
                semantic_excluded_coordinates.add(
                    (exclusion.source_unit, line_index)
                )
                semantic_excluded_visible_chars += visible_chars(
                    unit_lines[exclusion.source_unit][line_index]
                )
        structural_coordinates = {
            (unit, local) for unit, local, _ in structurally_retained_pairs
        }
        page_note_coordinates = {
            (unit, local) for unit, local, _ in body_pairs
            if (unit, local) not in structural_coordinates
        }
        structural_boundary_coordinates = {
            (lines[body_line][0], lines[body_line][1]),
            *(
                (unit, local)
                for unit, local, line in structurally_retained_pairs
                if CONCLUSION_HEADING_RE.match(line)
            ),
        }
        if tail_line < len(lines):
            structural_boundary_coordinates.add((lines[tail_line][0], lines[tail_line][1]))
        if semantic_excluded_coordinates & boundary_noise:
            semantic_binding_error = (
                "semantic_exclusion_overlaps_automatic_boundary_noise"
            )
        elif semantic_excluded_coordinates & page_note_coordinates:
            semantic_binding_error = (
                "semantic_exclusion_overlaps_page_note_exclusion"
            )
        elif semantic_excluded_coordinates & structural_boundary_coordinates:
            semantic_binding_error = "semantic_exclusion_hits_structural_boundary"
        elif not semantic_excluded_coordinates <= structural_coordinates:
            semantic_binding_error = (
                "semantic_exclusion_outside_structurally_segmented_body"
            )
        if semantic_binding_error is not None:
            applied_exclusions = ()
            semantic_excluded_coordinates.clear()
            semantic_excluded_visible_chars = 0

    retained_pairs = [
        pair for pair in structurally_retained_pairs
        if (pair[0], pair[1]) not in semantic_excluded_coordinates
    ]
    if not retained_pairs:
        return failed("article_body_empty_after_semantic_exclusion")
    later_conclusions = [
        unit for unit, _, line in retained_pairs
        if CONCLUSION_HEADING_RE.match(line)
    ]
    conclusion_unit = later_conclusions[-1] if later_conclusions else None

    body_lines = [line for _, _, line in retained_pairs]
    body_text = "\n".join(body_lines)
    body_chars = visible_chars(body_text)
    if body_chars <= 0:
        return failed("article_body_empty")
    # A tail heading may occupy its own HTML block or page.  The body extent
    # therefore ends at the last unit that actually contributed a body line,
    # not automatically at the unit where the tail begins.  When body and tail
    # share a PDF page, both values correctly remain the same page number.
    final_body_unit = retained_pairs[0][0]
    final_body_start_line_index = retained_pairs[0][1]
    body_end_unit = retained_pairs[-1][0]
    body_units = tuple(
        "\n".join(line for unit, _, line in retained_pairs if unit == unit_index)
        for unit_index in range(final_body_unit, body_end_unit + 1)
    )
    semantic_purity_status = (
        "pass" if semantic_binding_error is None else "manual_review"
    )
    article_body_digest = (
        hashlib.sha256(body_text.encode("utf-8")).hexdigest()
        if semantic_purity_status == "pass" else None
    )
    return ArticleBodySegmentation(
        "pass", "", document_chars, body_chars, final_body_unit,
        final_body_start_line_index, body_end_unit,
        conclusion_unit, tail_unit, True, True, bool(detected_boundaries),
        tuple(sorted(detected_boundaries)), bool(reviewed_boundaries),
        reviewed_body_start is not None, body_text, body_units,
        semantic_purity_status, semantic_binding_error or "",
        applied_exclusions,
        len(semantic_excluded_coordinates), semantic_excluded_visible_chars,
        line_map_sha256, article_body_digest, source_line_order_review,
        tail_boundary_fallback, pdf_text_extraction_review,
        article_tail_boundary_review,
    )


def run_self_test() -> None:
    assert ALGORITHM_VERSION == "crim-article-body/5"
    test_source_sha256 = "a" * 64

    def complete_semantic_review(
        units: Sequence[str],
        ranges: Sequence[tuple[int, int, int, str]] = (),
    ) -> SemanticBodyReview:
        unit_lines = normalized_source_unit_lines(units)
        exclusions: list[ManualSemanticExclusion] = []
        for source_unit, start, end, reason in ranges:
            selected = unit_lines[source_unit][start:end]
            exclusions.append(ManualSemanticExclusion(
                source_unit,
                start,
                end,
                reason,
                boundary_token_sha256(selected[0]),
                boundary_token_sha256(selected[-1]),
                exclusion_range_sha256(selected),
            ))
        return SemanticBodyReview(
            "complete",
            test_source_sha256,
            SOURCE_LINE_COORDINATE_VERSION,
            PDF_EXTRACTOR_PROFILE,
            source_line_map_sha256_from_lines(unit_lines),
            SEMANTIC_REVIEW_CATEGORIES,
            tuple((name, True) for name in SEMANTIC_PRESERVATION_CHECKS),
            tuple(exclusions),
            "self-test",
            "2026-09-03T00:00:00Z",
        )

    def reviewed_segment(
        units: Sequence[str], **kwargs: object,
    ) -> ArticleBodySegmentation:
        return segment_article_body(
            units,
            semantic_body_review=complete_semantic_review(units),
            source_sha256=test_source_sha256,
            **kwargs,
        )

    base = [
        "摘要：测试。\n关键词：犯罪学\n一、问题的提出\n正文第1段，含有2024年、3个样本和（1）一般论述。",
        "正文第2段。\n引用句末〔1〕\n〔1〕参见某项已公开材料，第10页。",
        "结论\n正文结论。\n参考文献\n文献甲。",
    ]
    unreviewed = segment_article_body(base, source_sha256=test_source_sha256)
    assert unreviewed.status == "pass"
    assert unreviewed.semantic_purity_status == "manual_review"
    assert unreviewed.article_body_sha256 is None
    segmented = reviewed_segment(base)
    assert segmented.status == "pass"
    assert segmented.semantic_purity_status == "pass"
    assert re.fullmatch(r"[0-9a-f]{64}", segmented.article_body_sha256 or "")
    assert "正文第1段" in segmented.body_text
    assert "2024年" in segmented.body_text and "(1)一般论述" in segmented.body_text
    assert "某项已公开材料" not in segmented.body_text
    assert segmented.page_notes_excluded and segmented.page_note_units == (2,)

    expanded_conclusion_heading = [
        "摘要：测试。\n关键词：犯罪学\n一、问题的提出\n正文第1段。",
        "三、研究结论与展望\n正文结论。",
        "结论的时效性仍然有限。\n参考文献\n文献甲。",
    ]
    expanded = reviewed_segment(expanded_conclusion_heading)
    assert expanded.status == "pass"
    assert expanded.conclusion_start_unit == 2

    discussion_heading = list(base)
    discussion_heading[1] = "五、总结与讨论\n正文结论。"
    discussion_heading[2] = "结论的外推范围仍需讨论。\n参考文献\n文献甲。"
    discussion = reviewed_segment(discussion_heading)
    assert discussion.status == "pass"
    assert discussion.conclusion_start_unit == 2
    assert CONCLUSION_HEADING_RE.match("五、结语与启示")
    assert not CONCLUSION_HEADING_RE.match("结论的时效性仍然有限。")

    ambiguous = list(base)
    ambiguous[1] = "正文第2段。\n正文仍在展开。\n〔7〕页底短注无法自动确认。"
    rejected = reviewed_segment(ambiguous)
    assert rejected.status == "manual_review"
    assert rejected.reason == "page_note_boundary_ambiguous"
    assert rejected.body_text == ""
    reviewed = reviewed_segment(ambiguous, page_note_boundaries={2: 2})
    assert reviewed.status == "pass"
    assert reviewed.manual_page_note_boundaries_used
    assert "页底短注" not in reviewed.body_text

    retained_after_review = reviewed_segment(ambiguous, reviewed_keep_units={2})
    assert retained_after_review.status == "pass"
    assert "页底短注" in retained_after_review.body_text
    conflicting_review = reviewed_segment(
        ambiguous, page_note_boundaries={2: 2}, reviewed_keep_units={2},
    )
    assert conflicting_review.status == "manual_review"
    assert conflicting_review.reason == "manual_page_note_review_conflict"

    ordinary = list(base)
    ordinary[1] = "正文第2段。\n（1）常规分析步骤。\n短段仍属于正文。"
    kept = reviewed_segment(ordinary)
    assert kept.status == "pass"
    assert "(1)常规分析步骤" in kept.body_text

    table_fixture = list(base)
    table_fixture[1] = (
        "正文第2段。\n表内数值 0.312\n* p<0.05\n** p<0.01\n"
        "表后正文继续。\n（2）本项仍属正文分析。"
    )
    retained_table = reviewed_segment(table_fixture)
    assert retained_table.status == "pass"
    assert "p<0.05" in retained_table.body_text
    assert "(2)本项仍属正文" in retained_table.body_text

    unnumbered_intro = [
        "摘要：测试。\n关键词：犯罪学\n正文导入段先提出具体疑问。\n一、问题的提出\n正文第1段。",
        "正文第2段。",
        "结论\n正文结论。\n参考文献\n文献甲。",
    ]
    automatic_intro = reviewed_segment(unnumbered_intro)
    assert automatic_intro.status == "pass"
    assert "正文导入段" not in automatic_intro.body_text
    reviewed_intro = reviewed_segment(
        unnumbered_intro, body_start_boundary=(1, 2),
    )
    assert reviewed_intro.status == "pass"
    assert reviewed_intro.body_start_unit == 1
    assert reviewed_intro.body_start_line_index == 2
    assert reviewed_intro.manual_body_start_boundary_used
    assert "正文导入段" in reviewed_intro.body_text
    rejected_intro = reviewed_segment(
        unnumbered_intro, body_start_boundary=(1, 1),
    )
    assert rejected_intro.status == "manual_review"
    assert rejected_intro.reason == "manual_body_start_boundary_not_after_front_matter"

    long_unnumbered_intro = [
        "摘要：测试。\n关键词：犯罪学\n"
        "这里先交代一项足以构成正文问题的制度张力，并说明现有研究在材料范围与解释环节上尚未衔接。\n"
        "接着限定研究对象、时间范围和分析任务，以便为后文的分类和比较建立一致口径。\n"
        "这一导入还需交代材料可以回答的问题及其无法覆盖的范围，从而避免后文超出证据边界。\n"
        "一、问题的提出\n正文第1段。",
        "正文第2段。",
        "结论\n正文结论。\n参考文献\n文献甲。",
    ]
    blocked_intro = reviewed_segment(long_unnumbered_intro)
    assert blocked_intro.status == "manual_review"
    assert blocked_intro.reason == "possible_unnumbered_body_before_first_heading"
    accepted_intro = reviewed_segment(
        long_unnumbered_intro, body_start_boundary=(1, 2),
    )
    assert accepted_intro.status == "pass"
    assert "这里先交代" in accepted_intro.body_text

    repeated_three_line_header = [
        "某期刊\n测试文章\n摘要：测试。\n关键词：犯罪学\n"
        "一、问题的提出\n正文开头含有2024年和（1）常规编号。\n·1·",
        "甲作者\n乙作者\n年度犯罪形势观察\n"
        "正文第二页包含0.312和67.1%。\n* p<0.05\n42\n·2·",
        "甲作者\n乙作者\n年度犯罪形势观察\n"
        "正文第三页上段。\n·3·\n正文第三页下段。\n"
        "〔1〕参见某项已公开材料，第10页。",
        "甲作者\n乙作者\n年度犯罪形势观察\n"
        "正文第四页保留表格数0.412。\n·4·",
        "甲作者\n乙作者\n年度犯罪形势观察\n"
        "五、结语\n正文结论。\n参考文献\n文献甲。\n·5·",
    ]
    stripped_boundaries = reviewed_segment(
        repeated_three_line_header,
        page_note_boundaries={3: 6},
    )
    assert stripped_boundaries.status == "pass"
    assert stripped_boundaries.manual_page_note_boundaries_used
    assert stripped_boundaries.page_note_units == (3,)
    assert "甲作者" not in stripped_boundaries.body_text
    assert "乙作者" not in stripped_boundaries.body_text
    assert "年度犯罪形势观察" not in stripped_boundaries.body_text
    assert not DECORATED_PAGE_NUMBER_RE.search(stripped_boundaries.body_text)
    assert "2024年" in stripped_boundaries.body_text
    assert "(1)常规编号" in stripped_boundaries.body_text
    assert "0.312" in stripped_boundaries.body_text
    assert "67.1%" in stripped_boundaries.body_text
    assert "p<0.05" in stripped_boundaries.body_text
    assert "\n42\n" in f"\n{stripped_boundaries.body_text}\n"
    assert "0.412" in stripped_boundaries.body_text
    assert "正文第三页下段" in stripped_boundaries.body_text
    assert "已公开材料" not in stripped_boundaries.body_text

    short_header_depth_fixture = [
        "摘要：测试。\n关键词：犯罪学\n一、问题的提出\n正文开头。",
        "某刊\n犯罪学研究年度观察\n正文第二页。",
        "某刊\n犯罪学研究年度观察\n正文第三页。",
        "犯罪学研究年度观察\n正文第四页。\n某刊",
        "某刊\n犯罪学研究年度观察\n四、结论\n正文结论。\n参考文献\n文献甲。",
    ]
    short_header_lines = normalized_source_unit_lines(short_header_depth_fixture)
    short_header_noise = _repeated_unit_boundary_noise(short_header_lines)
    assert {(2, 0), (3, 0), (5, 0)} <= short_header_noise
    assert (4, 2) not in short_header_noise
    short_header_depth = reviewed_segment(short_header_depth_fixture)
    assert short_header_depth.status == "pass"
    assert short_header_depth.body_text.count("某刊") == 1
    assert "犯罪学研究年度观察" not in short_header_depth.body_text

    repeated_substantive_lines = [
        "摘要：测试。\n关键词：犯罪学\n一、研究设计\n正文开头。",
        "（一）分组结果\n样本量 100，均值 3.20，标准差 0.50\n结果\n"
        "·42·\n2024\n（2）常规分析步骤。",
        "（一）分组结果\n样本量 100，均值 3.20，标准差 0.50\n结果\n"
        "表内数值 1.25 0.30\n正文继续。",
        "（一）分组结果\n样本量 100，均值 3.20，标准差 0.50\n结果\n"
        "四、结论\n正文结论。\n参考文献\n文献甲。",
    ]
    retained_substantive = reviewed_segment(repeated_substantive_lines)
    assert retained_substantive.status == "pass"
    assert retained_substantive.body_text.count("(一)分组结果") == 3
    assert retained_substantive.body_text.count("样本量 100") == 3
    assert retained_substantive.body_text.count("\n结果\n") == 3
    assert "·42·" in retained_substantive.body_text
    assert "\n2024\n" in f"\n{retained_substantive.body_text}\n"
    assert "(2)常规分析步骤" in retained_substantive.body_text
    assert "1.25 0.30" in retained_substantive.body_text

    semantic_fixture = [
        "摘要：测试。\n关键词：犯罪学\n一、研究设计\n"
        "正文保留句末引注〔1〕。",
        "年度犯罪学研究\n表内数值 0.312\n* p<0.05\n"
        "方法性表注：模型控制地区固定效应。\n正文继续。",
        "四、结论\n正文结论。\n参考文献\n文献甲。",
    ]
    semantic_review = complete_semantic_review(
        semantic_fixture, ((2, 0, 1, "running_header"),),
    )
    semantic_clean = segment_article_body(
        semantic_fixture,
        semantic_body_review=semantic_review,
        source_sha256=test_source_sha256,
    )
    assert semantic_clean.status == "pass"
    assert semantic_clean.semantic_purity_status == "pass"
    assert semantic_clean.semantic_excluded_line_count == 1
    assert "年度犯罪学研究" not in semantic_clean.body_text
    assert "〔1〕" in semantic_clean.body_text
    assert "0.312" in semantic_clean.body_text
    assert "p<0.05" in semantic_clean.body_text
    assert "方法性表注" in semantic_clean.body_text

    source_drift = segment_article_body(
        semantic_fixture,
        semantic_body_review=semantic_review,
        source_sha256="b" * 64,
    )
    assert source_drift.semantic_purity_status == "manual_review"
    assert source_drift.semantic_purity_reason == "semantic_review_source_hash_mismatch"

    bad_line_map_review = SemanticBodyReview(
        semantic_review.status,
        semantic_review.source_sha256,
        semantic_review.coordinate_system_version,
        semantic_review.extractor_profile,
        "b" * 64,
        semantic_review.reviewed_categories,
        semantic_review.preservation_checks,
        semantic_review.manual_exclusions,
        semantic_review.reviewed_by,
        semantic_review.reviewed_at,
    )
    line_map_drift = segment_article_body(
        semantic_fixture,
        semantic_body_review=bad_line_map_review,
        source_sha256=test_source_sha256,
    )
    assert line_map_drift.semantic_purity_status == "manual_review"
    assert line_map_drift.semantic_purity_reason == "semantic_review_source_line_map_drift"

    bad_extractor_review = SemanticBodyReview(
        semantic_review.status,
        semantic_review.source_sha256,
        semantic_review.coordinate_system_version,
        "poppler-pdftotext-layout-utf8/1",
        semantic_review.source_line_map_sha256,
        semantic_review.reviewed_categories,
        semantic_review.preservation_checks,
        semantic_review.manual_exclusions,
        semantic_review.reviewed_by,
        semantic_review.reviewed_at,
    )
    extractor_drift = segment_article_body(
        semantic_fixture,
        semantic_body_review=bad_extractor_review,
        source_sha256=test_source_sha256,
    )
    assert extractor_drift.semantic_purity_status == "manual_review"
    assert extractor_drift.semantic_purity_reason == (
        "semantic_review_extractor_profile_mismatch"
    )

    overlapping_review = complete_semantic_review(
        semantic_fixture,
        (
            (2, 0, 2, "running_header"),
            (2, 1, 3, "publication_metadata"),
        ),
    )
    overlap = segment_article_body(
        semantic_fixture,
        semantic_body_review=overlapping_review,
        source_sha256=test_source_sha256,
    )
    assert overlap.semantic_purity_status == "manual_review"
    assert overlap.semantic_purity_reason == "semantic_exclusion_ranges_overlap"

    out_of_range_exclusion = ManualSemanticExclusion(
        2, 0, 99, "running_header", "0" * 64, "0" * 64, "0" * 64,
    )
    out_of_range_review = SemanticBodyReview(
        "complete",
        test_source_sha256,
        SOURCE_LINE_COORDINATE_VERSION,
        PDF_EXTRACTOR_PROFILE,
        source_line_map_sha256(semantic_fixture),
        SEMANTIC_REVIEW_CATEGORIES,
        tuple((name, True) for name in SEMANTIC_PRESERVATION_CHECKS),
        (out_of_range_exclusion,),
        "self-test",
        "2026-09-03T00:00:00Z",
    )
    out_of_range = segment_article_body(
        semantic_fixture,
        semantic_body_review=out_of_range_review,
        source_sha256=test_source_sha256,
    )
    assert out_of_range.semantic_purity_status == "manual_review"
    assert out_of_range.semantic_purity_reason == "semantic_exclusion_line_range_out_of_range"

    valid_exclusion = semantic_review.manual_exclusions[0]
    bad_hash_exclusion = ManualSemanticExclusion(
        valid_exclusion.source_unit,
        valid_exclusion.start_line_index,
        valid_exclusion.end_line_index_exclusive,
        valid_exclusion.reason_code,
        "0" * 64,
        valid_exclusion.last_boundary_token_sha256,
        valid_exclusion.range_sha256,
    )
    bad_hash_review = SemanticBodyReview(
        "complete",
        test_source_sha256,
        SOURCE_LINE_COORDINATE_VERSION,
        PDF_EXTRACTOR_PROFILE,
        source_line_map_sha256(semantic_fixture),
        SEMANTIC_REVIEW_CATEGORIES,
        tuple((name, True) for name in SEMANTIC_PRESERVATION_CHECKS),
        (bad_hash_exclusion,),
        "self-test",
        "2026-09-03T00:00:00Z",
    )
    bad_hash = segment_article_body(
        semantic_fixture,
        semantic_body_review=bad_hash_review,
        source_sha256=test_source_sha256,
    )
    assert bad_hash.semantic_purity_status == "manual_review"
    assert bad_hash.semantic_purity_reason == "semantic_exclusion_hash_mismatch"

    page_note_overlap = segment_article_body(
        base,
        semantic_body_review=complete_semantic_review(
            base, ((2, 2, 3, "page_note_definition"),),
        ),
        source_sha256=test_source_sha256,
    )
    assert page_note_overlap.semantic_purity_status == "manual_review"
    assert page_note_overlap.semantic_purity_reason == (
        "semantic_exclusion_overlaps_page_note_exclusion"
    )
    for boundary_range in (
        (1, 2, 3, "publication_metadata"),
        (3, 0, 1, "running_header"),
        (3, 2, 3, "english_tail_metadata"),
    ):
        boundary_hit = segment_article_body(
            base,
            semantic_body_review=complete_semantic_review(
                base, (boundary_range,),
            ),
            source_sha256=test_source_sha256,
        )
        assert boundary_hit.semantic_purity_status == "manual_review"
        assert boundary_hit.semantic_purity_reason == (
            "semantic_exclusion_hits_structural_boundary"
        )

    for ordinary_number in ("42", "2024", "0.312", "3.14%", "(42)"):
        assert DECORATED_PAGE_NUMBER_RE.fullmatch(ordinary_number) is None
    assert DECORATED_PAGE_NUMBER_RE.fullmatch("·3·") is not None


if __name__ == "__main__":
    run_self_test()
    print("article_body_integrity.py self-test: OK")
