"""Optional, source-bound PDF tail-boundary declarations."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Mapping, Sequence

SCHEMA = "crim-article-tail-boundary-review/1"
COORDINATE_VERSION = "crim-source-lines/1"
PDF_PROFILE = "poppler-pdftotext-default-utf8/1"


@dataclass(frozen=True)
class ArticleTailBoundaryReview:
    status: str
    source_unit: int
    first_excluded_line_index: int
    source_sha256: str
    source_line_map_sha256: str
    coordinate_system_version: str
    extractor_profile: str
    reviewed_by: str
    reviewed_at: str
    visual_termination_checked: bool
    reason: str
    review_sha256: str

    def as_payload(self) -> dict[str, object]:
        return {
            "schemaVersion": SCHEMA,
            "status": self.status,
            "sourceUnit": self.source_unit,
            "firstExcludedLineIndex": self.first_excluded_line_index,
            "sourceSha256": self.source_sha256,
            "sourceLineMapSha256": self.source_line_map_sha256,
            "coordinateSystemVersion": self.coordinate_system_version,
            "extractorProfile": self.extractor_profile,
            "reviewedBy": self.reviewed_by,
            "reviewedAt": self.reviewed_at,
            "visualTerminationChecked": self.visual_termination_checked,
            "reason": self.reason,
            "reviewSha256": self.review_sha256,
        }


def review_hash(payload: Mapping[str, object]) -> str:
    unsigned = dict(payload)
    unsigned.pop("reviewSha256", None)
    encoded = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(SCHEMA.encode("ascii") + b"\n" + encoded).hexdigest()


def parse_review(value: object) -> ArticleTailBoundaryReview | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("article_tail_boundary_review_not_object")
    expected = {"schemaVersion", "status", "sourceUnit", "firstExcludedLineIndex", "sourceSha256", "sourceLineMapSha256", "coordinateSystemVersion", "extractorProfile", "reviewedBy", "reviewedAt", "visualTerminationChecked", "reason", "reviewSha256"}
    if set(value) != expected:
        raise ValueError("article_tail_boundary_review_unknown_or_missing_field")
    if value.get("schemaVersion") != SCHEMA or value.get("status") != "complete":
        raise ValueError("article_tail_boundary_review_contract_invalid")
    for key in ("sourceUnit", "firstExcludedLineIndex"):
        if not isinstance(value.get(key), int) or isinstance(value.get(key), bool) or value[key] < 0:
            raise ValueError("article_tail_boundary_review_coordinate_invalid")
    for key in ("sourceSha256", "sourceLineMapSha256", "coordinateSystemVersion", "extractorProfile", "reviewedBy", "reviewedAt", "reason", "reviewSha256"):
        if not isinstance(value.get(key), str) or not value[key].strip() or len(value[key]) > 1000:
            raise ValueError("article_tail_boundary_review_binding_missing_or_too_long")
    if value.get("coordinateSystemVersion") != COORDINATE_VERSION or value.get("extractorProfile") != PDF_PROFILE:
        raise ValueError("article_tail_boundary_review_profile_invalid")
    if value.get("visualTerminationChecked") is not True:
        raise ValueError("article_tail_boundary_review_visual_check_required")
    if not re.fullmatch(r"[0-9a-f]{64}", value["sourceSha256"]) or not re.fullmatch(r"[0-9a-f]{64}", value["sourceLineMapSha256"]) or not re.fullmatch(r"[0-9a-f]{64}", value["reviewSha256"]):
        raise ValueError("article_tail_boundary_review_hash_invalid")
    try:
        reviewed_at = dt.datetime.fromisoformat(value["reviewedAt"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("article_tail_boundary_review_reviewed_at_invalid") from exc
    if reviewed_at.tzinfo is None or review_hash(value) != value["reviewSha256"]:
        raise ValueError("article_tail_boundary_review_hash_or_time_mismatch")
    return ArticleTailBoundaryReview(value["status"], value["sourceUnit"], value["firstExcludedLineIndex"], value["sourceSha256"], value["sourceLineMapSha256"], value["coordinateSystemVersion"], value["extractorProfile"], value["reviewedBy"], value["reviewedAt"], value["visualTerminationChecked"], value["reason"], value["reviewSha256"])


def binding_error(review: ArticleTailBoundaryReview | None, *, source_sha256: str | None, source_line_map_sha256: str, unit_lines: Mapping[int, Sequence[str]], source_format: str) -> str | None:
    if review is None:
        return None
    try:
        reparsed = parse_review(review.as_payload())
    except ValueError as exc:
        return str(exc)
    if reparsed != review:
        return "article_tail_boundary_review_reparse_mismatch"
    if source_format != "pdf":
        return "article_tail_boundary_review_pdf_only"
    if review.source_unit != max(unit_lines, default=0):
        return "article_tail_boundary_review_not_last_physical_page"
    if review.source_sha256 != source_sha256:
        return "article_tail_boundary_review_source_hash_mismatch"
    if review.source_line_map_sha256 != source_line_map_sha256:
        return "article_tail_boundary_review_line_map_hash_mismatch"
    lines = unit_lines.get(review.source_unit)
    if lines is None or not 0 <= review.first_excluded_line_index <= len(lines):
        return "article_tail_boundary_review_line_index_invalid"
    if review.first_excluded_line_index < max(1, len(lines) // 2):
        return "article_tail_boundary_review_body_early_cut"
    return None
