"""Optional, source-bound PyMuPDF extraction review declarations."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping

SCHEMA = "crim-pdf-text-extraction-review/1"
PROFILE = "pymupdf-native-text-utf8/1"


@dataclass(frozen=True)
class PdfTextExtractionReview:
    status: str
    profile: str
    engine_version: str
    source_sha256: str
    reviewed_by: str
    reviewed_at: str
    reason: str
    all_pages_visually_compared: bool
    review_sha256: str

    def as_payload(self) -> dict[str, object]:
        return {
            "schemaVersion": SCHEMA, "status": self.status,
            "profile": self.profile, "engineVersion": self.engine_version,
            "sourceSha256": self.source_sha256,
            "reviewedBy": self.reviewed_by, "reviewedAt": self.reviewed_at,
            "reason": self.reason,
            "allPagesVisuallyCompared": self.all_pages_visually_compared,
            "reviewSha256": self.review_sha256,
        }


def review_hash(payload: Mapping[str, object]) -> str:
    unsigned = dict(payload)
    unsigned.pop("reviewSha256", None)
    encoded = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(SCHEMA.encode("ascii") + b"\n" + encoded).hexdigest()


def parse_review(value: object) -> PdfTextExtractionReview | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("pdf_text_extraction_review_not_object")
    expected = {"schemaVersion", "status", "profile", "engineVersion", "sourceSha256", "reviewedBy", "reviewedAt", "reason", "allPagesVisuallyCompared", "reviewSha256"}
    if set(value) != expected:
        raise ValueError("pdf_text_extraction_review_unknown_or_missing_field")
    strings = [value.get(key) for key in ("profile", "engineVersion", "sourceSha256", "reviewedBy", "reviewedAt", "reason", "reviewSha256")]
    if any(not isinstance(item, str) or not item.strip() for item in strings):
        raise ValueError("pdf_text_extraction_review_binding_missing")
    if len(value["engineVersion"]) > 64 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value["engineVersion"]):
        raise ValueError("pdf_text_extraction_review_engine_version_invalid")
    if len(value["reviewedBy"]) > 200 or len(value["reason"]) > 1000:
        raise ValueError("pdf_text_extraction_review_field_too_long")
    if value.get("schemaVersion") != SCHEMA or value.get("status") != "complete" or value.get("profile") != PROFILE:
        raise ValueError("pdf_text_extraction_review_contract_invalid")
    if value.get("allPagesVisuallyCompared") is not True:
        raise ValueError("pdf_text_extraction_review_visual_check_required")
    if not re.fullmatch(r"[0-9a-f]{64}", value["sourceSha256"]) or not re.fullmatch(r"[0-9a-f]{64}", value["reviewSha256"]):
        raise ValueError("pdf_text_extraction_review_hash_invalid")
    try:
        reviewed_at = dt.datetime.fromisoformat(value["reviewedAt"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("pdf_text_extraction_review_reviewed_at_invalid") from exc
    if reviewed_at.tzinfo is None or review_hash(value) != value["reviewSha256"]:
        raise ValueError("pdf_text_extraction_review_hash_or_time_mismatch")
    return PdfTextExtractionReview(value["status"], value["profile"], value["engineVersion"], value["sourceSha256"], value["reviewedBy"], value["reviewedAt"], value["reason"], value["allPagesVisuallyCompared"], value["reviewSha256"])


def binding_error(review: PdfTextExtractionReview | None, *, source_sha256: str, expected_engine_version: str | None = None) -> str | None:
    if review is None:
        return None
    try:
        reparsed = parse_review(review.as_payload())
    except ValueError as exc:
        return str(exc)
    if reparsed != review:
        return "pdf_text_extraction_review_reparse_mismatch"
    if not re.fullmatch(r"[0-9a-f]{64}", review.source_sha256) or review.source_sha256 != source_sha256:
        return "pdf_text_extraction_review_source_hash_mismatch"
    if expected_engine_version is not None and review.engine_version != expected_engine_version:
        return "pdf_text_extraction_review_engine_version_mismatch"
    try:
        reviewed_at = dt.datetime.fromisoformat(review.reviewed_at.replace("Z", "+00:00"))
    except ValueError:
        return "pdf_text_extraction_review_reviewed_at_invalid"
    if reviewed_at.tzinfo is None or not review.reviewed_by or not review.reason:
        return "pdf_text_extraction_review_provenance_incomplete"
    if review.review_sha256 != review_hash(review.as_payload()):
        return "pdf_text_extraction_review_hash_mismatch"
    return None
