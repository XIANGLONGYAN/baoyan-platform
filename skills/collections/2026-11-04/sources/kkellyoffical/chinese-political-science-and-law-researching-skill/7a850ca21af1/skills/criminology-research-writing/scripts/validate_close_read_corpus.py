#!/usr/bin/env python3
"""Gate a private CRIM-30J-v1 close-read corpus before aggregation.

The validator follows the canonical assets:

* ``criminology-corpus-manifest/1.5``
* ``criminology-close-read-card/1.5``
* protocol ``CRIM-30J-v1``

It checks metadata, rights, file integrity, the two full-reading passes,
evidence locators, raw independent coding, adjudication, and corpus composition.
PDF text is streamed from ``pdftotext`` and HTML is parsed without executing or
fetching anything.  Extracted prose exists only ephemerally in memory: neither
it nor snippets derived from it are written to the report or filesystem.

Any gap produces a ``provisional`` result with
``formalAggregationAllowed=false``.  A formal pass is therefore impossible
for a partial corpus or an unfilled template.
"""

from __future__ import annotations

import argparse
import codecs
import copy
import hashlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from article_body_integrity import (
    ALGORITHM_VERSION as TEXT_INTEGRITY_ALGORITHM,
    HTML_EXTRACTOR_PROFILE,
    PDF_EXTRACTOR_PROFILE,
    SEMANTIC_PRESERVATION_CHECKS,
    SEMANTIC_REVIEW_CATEGORIES,
    SOURCE_LINE_COORDINATE_VERSION,
    SOURCE_LINE_ORDER_REVIEW_SCHEMA,
    ArticleBodySegmentation,
    ManualSemanticExclusion,
    SemanticBodyReview,
    boundary_token_sha256,
    exclusion_range_sha256,
    normalized_source_unit_lines,
    parse_source_line_order_review,
    parse_pdf_text_extraction_review,
    pdf_text_extraction_binding_error,
    PYMuPDF_EXTRACTOR_PROFILE,
    parse_article_tail_boundary_review,
    segment_article_body,
    source_line_map_sha256,
)
import select_criminology_sample as deterministic_selector

MANIFEST_SCHEMA = "criminology-corpus-manifest/1.5"
CARD_SCHEMA = "criminology-close-read-card/1.5"
GATE_REPORT_SCHEMA = "criminology-close-read-gate-report/1.5"
ACQUISITION_LEDGER_SCHEMA = "criminology-acquisition-ledger/1.1"
LEGACY_MANIFEST_SCHEMAS = {
    "criminology-corpus-manifest/1.2",
    "criminology-corpus-manifest/1.3",
    "criminology-corpus-manifest/1.4",
}
COMPATIBLE_CARD_SCHEMAS: set[str] = set()
LEGACY_CARD_SCHEMAS = {
    "criminology-close-read-card/1.4",
    "criminology-close-read-card/1.3",
    "criminology-close-read-card/1.2",
    "criminology-close-read-card/1.1",
    "criminology-close-read-card/1.0",
}
PROTOCOL_VERSION = "CRIM-30J-v1"
FULL_CORPUS_SCOPE = "full-corpus"
JOURNAL_DIAGNOSTIC_SCOPE = "journal-diagnostic"
ALLOWED_VALIDATION_SCOPES = {FULL_CORPUS_SCOPE, JOURNAL_DIAGNOSTIC_SCOPE}
EXPECTED_CORPUS_JOURNAL_COUNT = 7
EXPECTED_CORPUS_RECORD_COUNT = 210
DEFAULT_TARGET_PER_JOURNAL = 30
DEFAULT_SECOND_REVIEW_RATE = 0.20
COMPLETE_PUBLICATION_YEAR_COUNT = 5
TARGET_PER_YEAR = 6
REPRESENTATIVE_PER_YEAR = 4
DIVERSITY_PER_YEAR = 2
REPRESENTATIVE_PER_JOURNAL = 20
DIVERSITY_PER_JOURNAL = 10
MINIMUM_PAGE_COUNT = 4
MINIMUM_BODY_CHAR_COUNT = 3000
MINIMUM_ZONE_CHAR_COUNT = 300
MINIMUM_HTML_BLOCK_COUNT = 8
DEFAULT_PDFTOTEXT_TIMEOUT = 60
DEFAULT_MAX_EXTRACTED_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_HTML_BYTES = 64 * 1024 * 1024
CLASSIFICATION_AGREEMENT_MINIMUM = 0.80
COHENS_KAPPA_MINIMUM = 0.70
MAX_PRIMARY_OR_CORRESPONDING_AUTHOR_COUNT = 3
MAX_FIRST_AUTHOR_INSTITUTION_COUNT = 6
MAX_SPECIAL_ISSUE_COUNT = 6
MAX_YEAR_ISSUE_COUNT = 2
MAX_ACCESS_REPLACEMENT_COUNT = 0
DEFAULT_MAX_SPECIAL_ISSUE_SHARE = MAX_SPECIAL_ISSUE_COUNT / DEFAULT_TARGET_PER_JOURNAL
DEFAULT_MAX_SINGLE_ISSUE_SHARE = MAX_YEAR_ISSUE_COUNT / DEFAULT_TARGET_PER_JOURNAL
DEFAULT_MAX_AUTHOR_SHARE = MAX_PRIMARY_OR_CORRESPONDING_AUTHOR_COUNT / DEFAULT_TARGET_PER_JOURNAL
DEFAULT_MAX_CARD_BYTES = 128 * 1024
MAX_SELECTION_ARTIFACT_BYTES = 32 * 1024 * 1024
SUPPORTED_SUFFIXES = {".pdf", ".html", ".htm"}
PAGE_NOTE_REVIEW_STATUSES = {"not_required", "complete"}
_UNSPECIFIED_PAGE_NOTE_REVIEW = object()
_UNSPECIFIED_BODY_BOUNDARY_REVIEW = object()
_UNSPECIFIED_SEMANTIC_BODY_REVIEW = object()
SHA256_RE = re.compile(r"[0-9a-f]{64}")
URL_RE = re.compile(r"https?://[^\s]+", re.I)
PLACEHOLDER_RE = re.compile(r"^__[^\n]*__$")
ALLOWED_RIGHTS_STATUSES = {
    "authorized",
    "authorized_access",
    "author_provided",
    "institutional_access",
    "institutional_subscription",
    "lawful",
    "lawful_access",
    "licensed",
    "open_access",
    "public_domain",
}
ALLOWED_ISSUE_TYPES = {"regular", "special", "special_issue", "supplement"}
SECOND_REVIEW_COMPLETE = {"complete", "completed", "agreed", "reconciled", "pass", "passed"}
QUALITY_CHECKS = (
    "wholeTextRead",
    "allClaimsPageLocated",
    "recordedDataGenerationAndSelection",
    "separatedDescriptionAssociationMechanismCausalityNormativity",
    "recordedCompetingExplanations",
    "recordedLimitationsAndExternalValidity",
    "checkedEthicsAndReidentificationRisk",
    "didNotInferMethodFromTitleAlone",
    "didNotTreatPolicyIssuanceAsEffect",
    "didNotTreatRecordedCrimeAsTotalCrime",
    "containsNoLongSourceExcerpt",
    "containsNoIdentifiableAuthorStyleFingerprint",
)
ANALYTIC_SCOPE = "article_body_only"
REQUIRED_EXCLUDED_MATERIAL_CATEGORIES = frozenset({
    "title_and_byline",
    "abstract_and_keywords",
    "author_biography",
    "running_headers_and_footers",
    "notes_and_references",
    "separately_hosted_supporting_information",
})
OPTIONAL_EXCLUDED_MATERIAL_CATEGORIES = frozenset({
    "web_navigation_and_page_chrome",
    "database_interface_controls",
    "advertising_and_recommendations",
})
ALLOWED_EXCLUDED_MATERIAL_CATEGORIES = (
    REQUIRED_EXCLUDED_MATERIAL_CATEGORIES | OPTIONAL_EXCLUDED_MATERIAL_CATEGORIES
)
EVIDENCE_MODES = frozenset({
    "empirical_quantitative",
    "empirical_qualitative",
    "mixed_empirical",
    "evidence_synthesis",
    "conceptual_theoretical",
    "normative_institutional",
})
EMPIRICAL_EVIDENCE_MODES = frozenset({
    "empirical_quantitative",
    "empirical_qualitative",
    "mixed_empirical",
})
EMPIRICAL_INFERENCE_CAPABLE_MODES = EMPIRICAL_EVIDENCE_MODES | {
    "evidence_synthesis",
}
MATERIAL_FAMILY_CODES = frozenset({
    "official_statistics",
    "administrative_records",
    "judgments_and_case_files",
    "survey_self_report_victimization",
    "interview_fieldwork_observation",
    "historical_archival_normative_documents",
    "digital_trace_spatial_network",
    "experimental_intervention_records",
    "scholarly_literature_bibliographic",
    "other_specified",
})
ANALYTIC_OPERATION_CODES = frozenset({
    "concept_definition",
    "normative_reasoning",
    "historical_tracing",
    "functional_comparison",
    "classification_content_coding",
    "qualitative_coding",
    "descriptive_estimation",
    "association_modeling",
    "causal_identification",
    "mechanism_process_tracing",
    "prediction_validation",
    "spatial_network_analysis",
    "evidence_synthesis",
    "other_specified",
})
SECTION_FUNCTION_CODES = frozenset({
    "problem_formulation",
    "concept_scope_definition",
    "literature_review_gap",
    "theory_mechanism_building",
    "materials_design",
    "analysis_findings",
    "alternative_explanations",
    "normative_evaluation",
    "institution_policy_development",
    "limitations_scope",
    "conclusion_contribution",
    "other_specified",
})
WRITING_MOVE_CODES = frozenset({
    "state_subclaim",
    "define_scope",
    "introduce_material",
    "present_evidence",
    "interpret_evidence",
    "compare_alternative",
    "calibrate_inference",
    "respond_objection",
    "bridge_sections",
    "derive_implication",
    "state_limit",
    "other_specified",
})
EMPIRICAL_INFERENCE_LEVELS = frozenset({
    "none", "description", "association", "mechanism", "causality",
})
NORMATIVE_CLAIM_STATUSES = frozenset({"none", "present"})
MECHANISM_EVIDENCE_LEVELS = frozenset({
    "none",
    "theoretical_proposition",
    "process_clue",
    "mechanism_explanation",
    "causal_mechanism",
})
TOTAL_EFFECT_IDENTIFICATION_STATUSES = frozenset({
    "not_applicable", "not_identified", "identified",
})
PATH_IDENTIFICATION_STATUSES = frozenset({
    "not_applicable", "not_identified", "partially_identified", "identified",
})
ALTERNATIVE_MECHANISM_HANDLING_STATUSES = frozenset({
    "not_applicable", "not_addressed", "listed", "partially_tested", "distinguished",
})
EVIDENCE_ASSESSMENT_GUIDANCE_FIELDS = frozenset({
    "pathIdentification", "alternativeMechanismHandling",
})
LEGACY_POLICY_CHAIN_CORE_FIELDS = frozenset({
    "evidence", "finding", "mechanism", "institutionalGap",
    "responsibleActor", "tool",
})
LEGACY_POLICY_CHAIN_EXTENDED_FIELDS = LEGACY_POLICY_CHAIN_CORE_FIELDS | {
    "implementationConditions", "evaluationIndicators",
    "sideEffectsOrDisplacementRisks",
}
POLICY_CHAIN_V1 = "criminology-policy-chain/1"
POLICY_CHAIN_V2 = "criminology-policy-chain/2"
POLICY_CHAIN_V2_ARGUMENT_FIELDS = frozenset({
    "priorEvidence", "diagnosis", "reason", "responsibleActor",
    "toolAndProcedure", "implementationConditions", "evaluation", "risks",
    "reviewAndExit",
})
POLICY_CHAIN_V2_REASON_FIELDS = frozenset({"empiricalBasis", "normativeBasis"})
POLICY_CHAIN_V2_EVIDENCE_FIELDS = POLICY_CHAIN_V2_ARGUMENT_FIELDS
POLICY_CHAIN_EVIDENCE_STATUSES = frozenset({"reported", "absent"})
REVIEW_CONTAINER_ABSENCE_CODES = frozenset({
    "not_reported_in_article_body",
    "none_identified_after_review",
    "not_applicable",
})
REVIEW_CONTAINER_ITEM_ORIGINS = frozenset({"article_body", "coder_assessment"})
INDEPENDENT_CODES = (
    "eligibility",
    "argumentFunctionPrimary",
    "methodPrimary",
    "claimLevel",
    "sourceCompleteness",
)
CLASSIFICATION_RELIABILITY_FIELDS = (
    "argumentFunctionPrimary",
    "methodPrimary",
)
CODE_VOCABULARIES: dict[str, set[str]] = {
    "eligibility": {"included", "excluded"},
    "argumentFunctionPrimary": set(deterministic_selector.ARGUMENT_FUNCTION_VALUES),
    "methodPrimary": set(deterministic_selector.METHOD_PRIMARY_VALUES),
    "claimLevel": {"none", "description", "association", "mechanism", "causality", "normativity"},
    "sourceCompleteness": {"pass", "fail"},
}
HTML_ALLOWED_ENCODINGS = {
    "utf-8": "utf-8",
    "utf8": "utf-8",
    "utf-8-sig": "utf-8-sig",
    "gb18030": "gb18030",
    "gbk": "gb18030",
    "gb2312": "gb18030",
    "big5": "big5",
}
HTML_IGNORED_TAGS = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe",
    "object", "embed", "nav", "header", "footer", "form",
}
HTML_BLOCK_TAGS = {
    "address", "blockquote", "dd", "div", "dl", "dt", "figcaption", "h1",
    "h2", "h3", "h4", "h5", "h6", "li", "p", "pre", "section", "td",
    "th",
}
CONCLUSION_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+(?:\.\d+)*[\s、.．]*)?"
    r"(?:结语|结论|余论|结论与讨论|讨论与结论|总结|conclusions?)"
    r"\s*[:：]?",
    re.I,
)
REFERENCES_RE = re.compile(
    r"(?:^|\n)\s*(?:参\s*考\s*文\s*献|注\s*释|references?|bibliography)\s*[:：]?",
    re.I,
)
PAGE_NUMBER_RE = re.compile(r"^(?:[-—–\s]*\d{1,4}[-—–\s]*|[第\s]*\d{1,4}\s*页)$")
PROHIBITED_CARD_KEYS = {
    "excerpt",
    "extractedtext",
    "fulltext",
    "quotation",
    "quote",
    "quotedtext",
    "rawtext",
    "verbatim",
}


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def fraction(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return number


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a canonical CRIM-30J-v1 manifest and close-read cards. "
            "Source prose is processed only ephemerally in memory and is never reported."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Canonical inputs:
  manifest schemaVersion: criminology-corpus-manifest/1.5
  card schemaVersion:     criminology-close-read-card/1.5
  protocolVersion:        CRIM-30J-v1

The manifest must bind every journal to a private candidate frame and complete
deterministic selection report by relative path, SHA-256, selectionId and the
ordered selectedArticleIds.  Its five complete publication years contribute
six records each: four representative plus two diversity records.  A card
passes only after both reading passes, located substantive notes, all quality
checks, and no long excerpt or stored author fingerprint.  At least 20% of
each journal must have a different second reviewer, complete independent
codes, and agreement or reconciliation.  The hard count caps declared in the
canonical manifest cannot be relaxed with command-line share options.  Only
--scope full-corpus can open formal aggregation, and it requires exactly seven
journals and 210 records.  --scope journal-diagnostic validates exactly one
journal but always leaves formalAggregationAllowed=false.

Exit status: 0 passed; 1 provisional; 2 invocation/input failure, also emitted
as provisional.
""",
    )
    parser.add_argument("--manifest", type=Path, help="Private canonical manifest JSON.")
    parser.add_argument("--source-dir", type=Path, help="Private root containing full-text files.")
    parser.add_argument("--cards-dir", type=Path, help="Private root containing close-read card JSON files.")
    parser.add_argument("--output", type=Path, help="Optional private JSON gate report, written mode 0600.")
    parser.add_argument(
        "--scope", choices=sorted(ALLOWED_VALIDATION_SCOPES),
        help=(
            "Required validation scope: full-corpus is the seven-journal/210-record "
            "release gate; journal-diagnostic accepts exactly one journal and can never "
            "authorize formal aggregation."
        ),
    )
    parser.add_argument(
        "--target-per-journal", type=positive_int, default=DEFAULT_TARGET_PER_JOURNAL,
        help=f"Exact target per journal; CRIM-30J-v1 fixes this at {DEFAULT_TARGET_PER_JOURNAL}.",
    )
    parser.add_argument(
        "--second-review-rate", type=fraction, default=DEFAULT_SECOND_REVIEW_RATE,
        help=f"Minimum independently reviewed fraction per journal (default: {DEFAULT_SECOND_REVIEW_RATE:.2f}).",
    )
    parser.add_argument(
        "--max-special-issue-share", type=fraction, default=DEFAULT_MAX_SPECIAL_ISSUE_SHARE,
        help=f"Optional stricter special/supplement share cap (default: {DEFAULT_MAX_SPECIAL_ISSUE_SHARE:.4f}; hard count cap {MAX_SPECIAL_ISSUE_COUNT}).",
    )
    parser.add_argument(
        "--max-single-issue-share", type=fraction, default=DEFAULT_MAX_SINGLE_ISSUE_SHARE,
        help=f"Optional stricter year/issue share cap (default: {DEFAULT_MAX_SINGLE_ISSUE_SHARE:.4f}; hard count cap {MAX_YEAR_ISSUE_COUNT}).",
    )
    parser.add_argument(
        "--max-author-share", type=fraction, default=DEFAULT_MAX_AUTHOR_SHARE,
        help=f"Optional stricter first/corresponding-author share cap (default: {DEFAULT_MAX_AUTHOR_SHARE:.4f}; hard count cap {MAX_PRIMARY_OR_CORRESPONDING_AUTHOR_COUNT}).",
    )
    parser.add_argument(
        "--max-card-bytes", type=positive_int, default=DEFAULT_MAX_CARD_BYTES,
        help=f"Maximum card size to deter embedded source text (default: {DEFAULT_MAX_CARD_BYTES}).",
    )
    parser.add_argument("--pdfinfo-timeout", type=positive_int, default=30, help="Seconds allowed for PDF metadata validation.")
    parser.add_argument(
        "--pdftotext-timeout", type=positive_int, default=DEFAULT_PDFTOTEXT_TIMEOUT,
        help=f"Seconds allowed for ephemeral PDF text streaming (default: {DEFAULT_PDFTOTEXT_TIMEOUT}).",
    )
    parser.add_argument(
        "--max-extracted-bytes", type=positive_int, default=DEFAULT_MAX_EXTRACTED_BYTES,
        help=f"Maximum ephemeral pdftotext stdout bytes (default: {DEFAULT_MAX_EXTRACTED_BYTES}).",
    )
    parser.add_argument(
        "--max-html-bytes", type=positive_int, default=DEFAULT_MAX_HTML_BYTES,
        help=f"Maximum HTML source bytes parsed in memory (default: {DEFAULT_MAX_HTML_BYTES}).",
    )
    parser.add_argument("--self-test", action="store_true", help="Run synthetic/template compatibility tests only.")
    args = parser.parse_args(argv)
    if not args.self_test and (
        args.manifest is None or args.source_dir is None or args.cards_dir is None
        or args.scope is None
    ):
        parser.error("--manifest, --source-dir, --cards-dir and --scope are required unless --self-test is used")
    if args.target_per_journal != DEFAULT_TARGET_PER_JOURNAL:
        parser.error(f"--target-per-journal must equal {DEFAULT_TARGET_PER_JOURNAL} under {PROTOCOL_VERSION}")
    if args.second_review_rate < DEFAULT_SECOND_REVIEW_RATE:
        parser.error(f"--second-review-rate cannot be lower than {DEFAULT_SECOND_REVIEW_RATE:.2f}")
    return args


def filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return False
    if isinstance(value, str):
        stripped = value.strip()
        return bool(stripped) and not PLACEHOLDER_RE.fullmatch(stripped)
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def normalize_token(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def normalize_title(value: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", value).casefold())


def normalized_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON root must be an object")
    return payload


def path_is_within(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_private_file(raw_path: Any, root: Path) -> tuple[Path | None, str | None]:
    if not isinstance(raw_path, str) or not filled(raw_path):
        return None, "path is missing or still a template placeholder"
    supplied = Path(raw_path)
    candidate = supplied if supplied.is_absolute() else root / supplied
    if candidate.is_symlink():
        return None, "symlinks are not accepted"
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None, "path does not resolve to an existing file"
    if not resolved.is_file():
        return None, "path is not a regular file"
    if not path_is_within(root, resolved):
        return None, "path escapes its private root"
    return resolved, None


def resolve_private_relative_json(raw_path: Any, root: Path) -> tuple[Path | None, str | None]:
    """Resolve a manifest-bound JSON artifact without accepting absolute or escaping paths."""

    if not isinstance(raw_path, str) or not filled(raw_path):
        return None, "path is missing or still a template placeholder"
    if "\x00" in raw_path:
        return None, "path contains a NUL byte"
    supplied = Path(raw_path)
    if supplied.is_absolute():
        return None, "path must be relative to the private manifest directory"
    if ".." in supplied.parts:
        return None, "parent traversal is not accepted"
    if supplied.suffix.casefold() != ".json":
        return None, "artifact must be a JSON file"
    cursor = root
    for part in supplied.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return None, "symlinks are not accepted"
    try:
        resolved = (root / supplied).resolve(strict=True)
    except OSError:
        return None, "path does not resolve to an existing file"
    if not resolved.is_file():
        return None, "path is not a regular file"
    if not path_is_within(root, resolved):
        return None, "path escapes the private manifest directory"
    if resolved.stat().st_size > MAX_SELECTION_ARTIFACT_BYTES:
        return None, f"artifact exceeds {MAX_SELECTION_ARTIFACT_BYTES} bytes"
    return resolved, None


def pdf_page_count(path: Path, timeout: int) -> tuple[int | None, str | None]:
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            return None, "file has .pdf suffix but no PDF signature"
    executable = shutil.which("pdfinfo")
    if executable is None:
        return None, "pdfinfo is unavailable, so pageCount cannot be independently checked"
    try:
        result = subprocess.run(
            [executable, str(path)], check=False, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, "pdfinfo timed out"
    if result.returncode:
        return None, f"pdfinfo failed with exit {result.returncode}"
    match = re.search(
        r"(?mi)^Pages:\s*(\d+)\s*$",
        result.stdout.decode("utf-8", errors="replace"),
    )
    return (int(match.group(1)), None) if match else (None, "pdfinfo did not report a page count")


class SourceInspectionError(RuntimeError):
    """A content-safe source inspection failure.

    Messages must never contain a path, title, command stderr, or extracted text.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ArticleBodyBoundaryReview:
    status: str
    start: tuple[int, int] | None
    reviewed_by: str | None
    reviewed_at: str | None

    def as_payload(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "start": (
                {
                    "sourceUnit": self.start[0],
                    "firstIncludedLineIndex": self.start[1],
                }
                if self.start is not None else None
            ),
            "reviewedBy": self.reviewed_by,
            "reviewedAt": self.reviewed_at,
        }


@dataclass(frozen=True)
class PageNoteBoundaryReview:
    status: str
    boundaries: tuple[tuple[int, int], ...]
    keep_source_units: tuple[int, ...]
    reviewed_by: str | None
    reviewed_at: str | None

    def as_payload(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "boundaries": [
                {
                    "sourceUnit": source_unit,
                    "firstExcludedLineIndex": line_index,
                }
                for source_unit, line_index in self.boundaries
            ],
            "keepSourceUnits": list(self.keep_source_units),
            "reviewedBy": self.reviewed_by,
            "reviewedAt": self.reviewed_at,
        }

    def as_mapping(self) -> dict[int, int] | None:
        return dict(self.boundaries) if self.status == "complete" else None


@dataclass(frozen=True)
class SourceTextObservation:
    source_format: str
    extent_unit: str
    extent_count: int
    document_non_whitespace_chars: int
    body_non_whitespace_chars: int
    segmentation_status: str
    segmentation_reason_code: str | None
    body_start_unit: int | None
    body_start_line_index: int | None
    body_end_unit: int | None
    conclusion_start_unit: int | None
    tail_start_unit: int | None
    title_match: bool
    opening_complete: bool
    middle_complete: bool
    ending_complete: bool
    conclusion_or_terminal_complete: bool
    references_or_tail_complete: bool
    page_notes_excluded: bool
    page_note_units: tuple[int, ...]
    manual_page_note_boundaries_used: bool
    manual_body_start_boundary_used: bool
    article_body_boundary_review: ArticleBodyBoundaryReview
    page_note_boundary_review: PageNoteBoundaryReview
    semantic_body_review: SemanticBodyReview
    semantic_purity_status: str
    semantic_purity_reason_code: str | None
    manual_semantic_exclusions: tuple[ManualSemanticExclusion, ...]
    semantic_excluded_line_count: int
    semantic_excluded_visible_chars: int
    source_line_map_sha256: str
    article_body_sha256: str | None
    body_text: str = field(repr=False, compare=False)
    algorithm_version: str = TEXT_INTEGRITY_ALGORITHM
    source_line_order_review: Any = None
    tail_boundary_fallback: tuple[int, int] | None = None
    pdf_text_extraction_review: Any = None
    article_tail_boundary_review: Any = None


@dataclass(frozen=True)
class LocatorContext:
    source_format: str
    extent_count: int
    body_start_unit: int | None = None
    body_end_unit: int | None = None


@dataclass(frozen=True)
class ReviewPair:
    primary: Mapping[str, str]
    independent: Mapping[str, str]


def count_non_whitespace_chars(value: str) -> int:
    """Count normalized visible code points without retaining a normalized copy."""

    count = 0
    for character in unicodedata.normalize("NFKC", value):
        category = unicodedata.category(character)
        if character.isspace() or category in {"Cf", "Cc", "Cs"}:
            continue
        count += 1
    return count


def normalized_boundary_line(value: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", value).casefold())


def _queue_with_stop(
    output: "queue.Queue[bytes | BaseException | None]",
    item: bytes | BaseException | None,
    stop_event: threading.Event,
) -> None:
    while not stop_event.is_set():
        try:
            output.put(item, timeout=0.1)
            return
        except queue.Full:
            continue


def _pdftotext_reader(
    stream: Any, output: "queue.Queue[bytes | BaseException | None]",
    stop_event: threading.Event,
) -> None:
    try:
        while not stop_event.is_set():
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            _queue_with_stop(output, chunk, stop_event)
    except BaseException as exc:  # passed to the controlling thread without source data
        _queue_with_stop(output, exc, stop_event)
    finally:
        _queue_with_stop(output, None, stop_event)


def stream_pdftotext_pages(path: Path, timeout: int, max_output_bytes: int) -> list[str]:
    """Stream Poppler stdout into ephemeral in-memory pages; never create text files."""

    executable = shutil.which("pdftotext")
    if executable is None:
        raise SourceInspectionError("pdftotext_unavailable", "pdftotext is required for PDF text integrity checks")
    try:
        process = subprocess.Popen(
            [executable, "-enc", "UTF-8", str(path), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
            bufsize=0,
        )
    except OSError as exc:
        raise SourceInspectionError("pdftotext_start_failed", "pdftotext could not be started") from exc
    assert process.stdout is not None
    chunks: "queue.Queue[bytes | BaseException | None]" = queue.Queue(maxsize=32)
    stop_event = threading.Event()
    reader = threading.Thread(
        target=_pdftotext_reader, args=(process.stdout, chunks, stop_event), daemon=True,
    )
    reader.start()
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    pages: list[str] = []
    pending = ""
    total_bytes = 0
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SourceInspectionError("pdftotext_timeout", "pdftotext exceeded its time limit")
            try:
                item = chunks.get(timeout=min(0.25, remaining))
            except queue.Empty:
                continue
            if item is None:
                break
            if isinstance(item, BaseException):
                raise SourceInspectionError("pdftotext_stream_failed", "pdftotext stdout could not be read") from item
            total_bytes += len(item)
            if total_bytes > max_output_bytes:
                raise SourceInspectionError("pdftotext_output_too_large", "pdftotext output exceeded the in-memory safety limit")
            pending += decoder.decode(item)
            while "\f" in pending:
                page, pending = pending.split("\f", 1)
                pages.append(page)
        pending += decoder.decode(b"", final=True)
        if pending or not pages:
            pages.append(pending)
        remaining = max(0.01, deadline - time.monotonic())
        return_code = process.wait(timeout=remaining)
        if return_code != 0:
            raise SourceInspectionError("pdftotext_failed", "pdftotext returned a non-zero status")
    except (SourceInspectionError, subprocess.TimeoutExpired):
        process.kill()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        if isinstance(sys.exc_info()[1], subprocess.TimeoutExpired):
            raise SourceInspectionError("pdftotext_timeout", "pdftotext exceeded its time limit")
        raise
    finally:
        stop_event.set()
        try:
            process.stdout.close()
        except OSError:
            pass
        reader.join(timeout=1)
    return pages


def stream_pymupdf_pages(
    path: Path, timeout: int, max_output_bytes: int, expected_engine_version: str,
) -> list[str]:
    """Run the opt-in native-text worker in an isolated interpreter."""

    worker = Path(__file__).resolve().with_name("pdf_native_text_worker.py")
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(worker), "--input", str(path),
             "--expected-engine-version", expected_engine_version,
             "--max-bytes", str(max_output_bytes), "--max-pages", "512",
             "--timeout-seconds", str(timeout)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SourceInspectionError("pymupdf_worker_timeout", "PyMuPDF worker exceeded its time limit") from exc
    if result.returncode == 10:
        raise SourceInspectionError("pymupdf_unavailable", "PyMuPDF is unavailable in the isolated worker")
    if result.returncode == 11:
        raise SourceInspectionError("pymupdf_engine_version_mismatch", "PyMuPDF engine version did not match the review")
    if result.returncode == 13:
        raise SourceInspectionError("pymupdf_output_too_large", "PyMuPDF output exceeded the safety limit")
    if result.returncode != 0:
        raise SourceInspectionError("pymupdf_worker_failed", "PyMuPDF worker failed closed")
    pages = result.stdout.decode("utf-8", errors="strict").split("\f")
    if len(pages) == 1 and not pages[0]:
        pages = []
    return pages


def strip_repeated_pdf_boundaries(pages: Sequence[str]) -> list[str]:
    """Remove only recurring boundary lines and page-number-only lines."""

    page_lines = [[line.strip() for line in page.splitlines() if line.strip()] for page in pages]
    boundary_counts: Counter[str] = Counter()
    for lines in page_lines:
        page_boundary_tokens: set[str] = set()
        for line in [*lines[:2], *lines[-2:]]:
            token = normalized_boundary_line(line)
            if token and len(token) <= 120:
                page_boundary_tokens.add(token)
        boundary_counts.update(page_boundary_tokens)
    repeat_threshold = max(2, math.ceil(len(page_lines) * 0.5))
    repeated = {token for token, count in boundary_counts.items() if count >= repeat_threshold}
    cleaned: list[str] = []
    for lines in page_lines:
        retained: list[str] = []
        for index, line in enumerate(lines):
            boundary = index < 2 or index >= max(0, len(lines) - 2)
            token = normalized_boundary_line(line)
            if boundary and (token in repeated or PAGE_NUMBER_RE.fullmatch(line)):
                continue
            retained.append(line)
        cleaned.append("\n".join(retained))
    return cleaned


def body_before_references(value: str) -> str:
    for match in REFERENCES_RE.finditer(value):
        if match.start() >= int(len(value) * 0.45):
            return value[:match.start()]
    return value


def _three_zone_counts(parts: Sequence[str]) -> tuple[int, int, int]:
    if not parts:
        return 0, 0, 0
    width = max(1, math.ceil(len(parts) / 4))
    middle_start = max(0, len(parts) // 2 - width // 2)
    middle_end = min(len(parts), middle_start + width)
    return (
        sum(count_non_whitespace_chars(part) for part in parts[:width]),
        sum(count_non_whitespace_chars(part) for part in parts[middle_start:middle_end]),
        sum(count_non_whitespace_chars(part) for part in parts[-width:]),
    )


def _segmented_zone_counts(segmentation: ArticleBodySegmentation) -> tuple[int, int, int]:
    """Count body-only source zones while preserving blank/missing units."""

    return _three_zone_counts(segmentation.body_units)


def inspect_pdf_text_integrity(
    path: Path, title: str, *, pdfinfo_timeout: int, pdftotext_timeout: int,
    max_output_bytes: int,
    article_body_boundary_review: Any = _UNSPECIFIED_BODY_BOUNDARY_REVIEW,
    page_note_boundary_review: Any = _UNSPECIFIED_PAGE_NOTE_REVIEW,
    semantic_body_review: Any = _UNSPECIFIED_SEMANTIC_BODY_REVIEW,
    source_line_order_review: Any = None,
    pdf_text_extraction_review: Any = None,
    article_tail_boundary_review: Any = None,
    source_sha256: str | None = None,
) -> SourceTextObservation:
    actual_source_sha256 = sha256_file(path)
    if source_sha256 is not None and source_sha256 != actual_source_sha256:
        raise SourceInspectionError("source_sha256_mismatch", "declared source hash does not match the PDF bytes")
    source_sha256 = actual_source_sha256
    actual_pages, page_error = pdf_page_count(path, pdfinfo_timeout)
    if page_error:
        raise SourceInspectionError("pdf_page_check_failed", page_error)
    assert actual_pages is not None
    try:
        extraction_review = parse_pdf_text_extraction_review(pdf_text_extraction_review)
    except ValueError as exc:
        raise SourceInspectionError(str(exc), "PDF extraction review declaration is invalid") from exc
    if extraction_review is not None:
        if source_sha256 is None:
            raise SourceInspectionError("pdf_text_extraction_source_hash_missing", "native PDF extraction review requires source hash")
        binding = pdf_text_extraction_binding_error(
            extraction_review, source_sha256=source_sha256,
        )
        if binding is not None:
            raise SourceInspectionError(binding, "native PDF extraction review binding is stale")
        pages = stream_pymupdf_pages(
            path, pdftotext_timeout, max_output_bytes,
            extraction_review.engine_version,
        )
    else:
        pages = stream_pdftotext_pages(path, pdftotext_timeout, max_output_bytes)
    while len(pages) > actual_pages and not pages[-1].strip():
        pages.pop()
    if len(pages) != actual_pages:
        raise SourceInspectionError(
            "pdftotext_page_count_mismatch",
            "form-feed page count must equal pdfinfo after trailing empty fragments are removed",
        )
    segmentation, body_boundary_review, page_note_review, semantic_review = segment_with_integrity_reviews(
        pages,
        source_format="pdf",
        article_body_boundary_review=article_body_boundary_review,
        page_note_boundary_review=page_note_boundary_review,
        semantic_body_review=semantic_body_review,
        source_line_order_review=source_line_order_review,
        pdf_text_extraction_review=(
            extraction_review.as_payload() if extraction_review is not None else None
        ),
        article_tail_boundary_review=article_tail_boundary_review,
        source_sha256=source_sha256,
    )
    opening_count, middle_count, ending_count = _segmented_zone_counts(segmentation)
    title_token = normalize_title(title)
    title_haystack = normalize_title("\n".join(pages[:2]))
    title_match = len(title_token) >= 4 and title_token in title_haystack
    ending_complete = ending_count >= MINIMUM_ZONE_CHAR_COUNT
    return SourceTextObservation(
        source_format="pdf",
        extent_unit="page",
        extent_count=actual_pages,
        document_non_whitespace_chars=segmentation.document_chars,
        body_non_whitespace_chars=segmentation.article_body_chars,
        segmentation_status=segmentation.status,
        segmentation_reason_code=segmentation.reason or None,
        body_start_unit=segmentation.body_start_unit,
        body_start_line_index=segmentation.body_start_line_index,
        body_end_unit=segmentation.body_end_unit,
        conclusion_start_unit=segmentation.conclusion_start_unit,
        tail_start_unit=segmentation.tail_start_unit,
        title_match=title_match,
        opening_complete=opening_count >= MINIMUM_ZONE_CHAR_COUNT,
        middle_complete=middle_count >= MINIMUM_ZONE_CHAR_COUNT,
        ending_complete=ending_complete,
        conclusion_or_terminal_complete=segmentation.conclusion_start_unit is not None or ending_complete,
        references_or_tail_complete=segmentation.tail_start_unit is not None,
        page_notes_excluded=segmentation.page_notes_excluded,
        page_note_units=segmentation.page_note_units,
        manual_page_note_boundaries_used=segmentation.manual_page_note_boundaries_used,
        manual_body_start_boundary_used=segmentation.manual_body_start_boundary_used,
        article_body_boundary_review=body_boundary_review,
        page_note_boundary_review=page_note_review,
        semantic_body_review=semantic_review,
        semantic_purity_status=segmentation.semantic_purity_status,
        semantic_purity_reason_code=segmentation.semantic_purity_reason or None,
        manual_semantic_exclusions=segmentation.manual_exclusions,
        semantic_excluded_line_count=segmentation.semantic_excluded_line_count,
        semantic_excluded_visible_chars=segmentation.semantic_excluded_visible_chars,
        source_line_map_sha256=segmentation.source_line_map_sha256,
        article_body_sha256=segmentation.article_body_sha256,
        source_line_order_review=segmentation.source_line_order_review,
        tail_boundary_fallback=getattr(segmentation, "tail_boundary_fallback", None),
        pdf_text_extraction_review=getattr(segmentation, "pdf_text_extraction_review", None),
        article_tail_boundary_review=getattr(segmentation, "article_tail_boundary_review", None),
        body_text=segmentation.body_text,
    )


class SafeVisibleHTMLParser(HTMLParser):
    """Collect visible structural blocks without scripts, embeds, or network access."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ignored_stack: list[str] = []
        self.body_depth = 0
        self.article_depth = 0
        self.main_depth = 0
        self.title_depth = 0
        self.current_tag = ""
        self.current_context = ""
        self.current_parts: list[str] = []
        self.blocks: list[tuple[str, str, str]] = []
        self.title_parts: list[str] = []

    def _flush(self) -> None:
        text_value = re.sub(r"\s+", " ", " ".join(self.current_parts)).strip()
        if text_value and self.current_context:
            self.blocks.append((self.current_context, self.current_tag or "implicit", text_value))
        self.current_parts = []
        self.current_tag = ""
        self.current_context = ""

    def _context(self) -> str:
        if self.article_depth:
            return "article"
        if self.main_depth:
            return "main"
        if self.body_depth:
            return "body"
        return ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        tag = tag.casefold()
        if tag in HTML_IGNORED_TAGS:
            self.ignored_stack.append(tag)
            return
        if self.ignored_stack:
            return
        if tag == "body":
            self.body_depth += 1
        elif tag == "article":
            self.article_depth += 1
        elif tag == "main":
            self.main_depth += 1
        elif tag == "title":
            self.title_depth += 1
        if tag in HTML_BLOCK_TAGS:
            self._flush()
            self.current_tag = tag
            self.current_context = self._context()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.casefold()
        if self.ignored_stack:
            if tag in HTML_IGNORED_TAGS and tag in self.ignored_stack:
                reverse_index = self.ignored_stack[::-1].index(tag)
                del self.ignored_stack[len(self.ignored_stack) - reverse_index - 1:]
            return
        if tag in HTML_BLOCK_TAGS:
            self._flush()
        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        elif tag == "article" and self.article_depth:
            self.article_depth -= 1
        elif tag == "main" and self.main_depth:
            self.main_depth -= 1
        elif tag == "body" and self.body_depth:
            self.body_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.ignored_stack:
            return
        if self.title_depth:
            self.title_parts.append(data)
        context = self._context()
        if not context:
            return
        if not self.current_context:
            self.current_context = context
            self.current_tag = "implicit"
        self.current_parts.append(data)

    def close(self) -> None:
        super().close()
        self._flush()


def sniff_html_encoding(head: bytes) -> str:
    if head.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    ascii_head = head.decode("latin-1", errors="ignore")
    match = re.search(r"(?i)charset\s*=\s*[\"']?\s*([A-Za-z0-9._-]+)", ascii_head)
    if match:
        key = match.group(1).casefold().replace("_", "-")
        if key not in HTML_ALLOWED_ENCODINGS:
            raise SourceInspectionError("html_encoding_unsupported", "HTML declares an unsupported character encoding")
        return HTML_ALLOWED_ENCODINGS[key]
    return "utf-8"


def inspect_html_text_integrity(
    path: Path, title: str, *, max_html_bytes: int,
    article_body_boundary_review: Any = _UNSPECIFIED_BODY_BOUNDARY_REVIEW,
    page_note_boundary_review: Any = _UNSPECIFIED_PAGE_NOTE_REVIEW,
    semantic_body_review: Any = _UNSPECIFIED_SEMANTIC_BODY_REVIEW,
    source_line_order_review: Any = None,
    pdf_text_extraction_review: Any = None,
    article_tail_boundary_review: Any = None,
    source_sha256: str | None = None,
) -> SourceTextObservation:
    if source_line_order_review is not None:
        raise SourceInspectionError(
            "source_line_order_review_pdf_only",
            "source line order review is accepted only for PDF inspection",
        )
    if pdf_text_extraction_review is not None:
        raise SourceInspectionError(
            "pdf_text_extraction_review_pdf_only",
            "native PDF extraction review is accepted only for PDF inspection",
        )
    if article_tail_boundary_review is not None:
        raise SourceInspectionError(
            "article_tail_boundary_review_pdf_only",
            "article tail boundary review is accepted only for PDF inspection",
        )
    size = path.stat().st_size
    if size > max_html_bytes:
        raise SourceInspectionError("html_source_too_large", "HTML exceeds the in-memory safety limit")
    raw = path.read_bytes()
    # Recheck after the read so a concurrently replaced/growing file cannot
    # bypass the pre-read size guard.
    if len(raw) > max_html_bytes:
        raise SourceInspectionError("html_source_too_large", "HTML exceeds the in-memory safety limit")
    encoding = sniff_html_encoding(raw[:4096])
    try:
        decoded = raw.decode(encoding, errors="strict")
    except UnicodeDecodeError:
        if encoding == "utf-8":
            try:
                decoded = raw.decode("gb18030", errors="strict")
            except UnicodeDecodeError as exc:
                raise SourceInspectionError("html_decode_failed", "HTML cannot be decoded with an allowed encoding") from exc
        else:
            raise SourceInspectionError("html_decode_failed", "HTML cannot be decoded with its declared encoding")
    parser = SafeVisibleHTMLParser()
    try:
        for offset in range(0, len(decoded), 64 * 1024):
            parser.feed(decoded[offset:offset + 64 * 1024])
        parser.close()
    except Exception as exc:
        raise SourceInspectionError("html_parse_failed", "HTML visible text could not be parsed") from exc
    contexts = [context for context in ("article", "main", "body") if any(item[0] == context for item in parser.blocks)]
    chosen_context = contexts[0] if contexts else ""
    chosen = [(tag, value) for context, tag, value in parser.blocks if context == chosen_context]
    # Every non-empty visible article/main/body block participates in the
    # extent.  Short headings are structural evidence and must not disappear.
    substantive = [(tag, value) for tag, value in chosen if count_non_whitespace_chars(value) > 0]
    substantive_text = [value for _, value in substantive]
    segmentation, body_boundary_review, page_note_review, semantic_review = segment_with_integrity_reviews(
        substantive_text,
        source_format="html",
        article_body_boundary_review=article_body_boundary_review,
        page_note_boundary_review=page_note_boundary_review,
        semantic_body_review=semantic_body_review,
        source_sha256=source_sha256,
    )
    opening_count, middle_count, ending_count = _segmented_zone_counts(segmentation)
    title_token = normalize_title(title)
    title_candidates = [" ".join(parser.title_parts)]
    title_candidates.extend(value for tag, value in chosen if tag in {"h1", "h2"})
    title_candidates.extend(value for _, value in chosen[:5])
    title_haystack = normalize_title("\n".join(title_candidates))
    ending_complete = ending_count >= MINIMUM_ZONE_CHAR_COUNT
    return SourceTextObservation(
        source_format="html",
        extent_unit="visible_block",
        extent_count=len(substantive),
        document_non_whitespace_chars=segmentation.document_chars,
        body_non_whitespace_chars=segmentation.article_body_chars,
        segmentation_status=segmentation.status,
        segmentation_reason_code=segmentation.reason or None,
        body_start_unit=segmentation.body_start_unit,
        body_start_line_index=segmentation.body_start_line_index,
        body_end_unit=segmentation.body_end_unit,
        conclusion_start_unit=segmentation.conclusion_start_unit,
        tail_start_unit=segmentation.tail_start_unit,
        title_match=len(title_token) >= 4 and title_token in title_haystack,
        opening_complete=opening_count >= MINIMUM_ZONE_CHAR_COUNT,
        middle_complete=middle_count >= MINIMUM_ZONE_CHAR_COUNT,
        ending_complete=ending_complete,
        conclusion_or_terminal_complete=segmentation.conclusion_start_unit is not None or ending_complete,
        references_or_tail_complete=segmentation.tail_start_unit is not None,
        page_notes_excluded=segmentation.page_notes_excluded,
        page_note_units=segmentation.page_note_units,
        manual_page_note_boundaries_used=segmentation.manual_page_note_boundaries_used,
        manual_body_start_boundary_used=segmentation.manual_body_start_boundary_used,
        article_body_boundary_review=body_boundary_review,
        page_note_boundary_review=page_note_review,
        semantic_body_review=semantic_review,
        semantic_purity_status=segmentation.semantic_purity_status,
        semantic_purity_reason_code=segmentation.semantic_purity_reason or None,
        manual_semantic_exclusions=segmentation.manual_exclusions,
        semantic_excluded_line_count=segmentation.semantic_excluded_line_count,
        semantic_excluded_visible_chars=segmentation.semantic_excluded_visible_chars,
        source_line_map_sha256=segmentation.source_line_map_sha256,
        article_body_sha256=segmentation.article_body_sha256,
        body_text=segmentation.body_text,
    )


def validate_source_text_observation(
    observation: SourceTextObservation, record: Mapping[str, Any], report: "GateReport",
    journal_code: str, article_id: str,
) -> None:
    if observation.segmentation_status != "pass":
        if observation.segmentation_reason_code == "page_note_boundary_ambiguous":
            report.gap(
                "page_note_boundary_review_required",
                "page-bottom note evidence is ambiguous; a reviewed per-page boundary is required",
                journal=journal_code, article=article_id,
            )
        elif observation.segmentation_reason_code == "possible_unnumbered_body_before_first_heading":
            report.gap(
                "article_body_start_review_required",
                "substantive unnumbered prose may precede the first numbered heading; a reviewed body start is required",
                journal=journal_code, article=article_id,
            )
        else:
            report.gap(
                "article_body_segmentation_manual_review",
                "article body boundaries are uncertain; long abstracts/trials cannot count as full text",
                journal=journal_code, article=article_id,
            )
    if observation.semantic_purity_status != "pass":
        reason = observation.semantic_purity_reason_code or "semantic_body_review_incomplete"
        report.gap(
            reason,
            "the per-source semantic body review is incomplete, stale or conflicts with structural exclusion",
            journal=journal_code, article=article_id,
        )
    if observation.semantic_purity_status == "pass" and not SHA256_RE.fullmatch(
        observation.article_body_sha256 or ""
    ):
        report.gap(
            "article_body_hash_missing",
            "a semantically verified article body requires articleBodySha256",
            journal=journal_code, article=article_id,
        )
    expected_bindings = observation_manifest_binding_payload(observation)
    declared_extent = record.get("sourceExtent")
    if not isinstance(declared_extent, dict):
        report.gap("source_extent_missing", "sourceExtent must be an object", journal=journal_code, article=article_id)
    else:
        if declared_extent.get("unit") != observation.extent_unit:
            report.gap("source_extent_unit_mismatch", "sourceExtent.unit does not match the source format", journal=journal_code, article=article_id)
        if declared_extent.get("count") != observation.extent_count:
            report.gap("source_extent_count_mismatch", "sourceExtent.count does not match the measured extent", journal=journal_code, article=article_id)
    if observation.source_format == "pdf":
        if observation.extent_count < MINIMUM_PAGE_COUNT:
            report.gap("page_count_below_minimum", f"PDF must contain at least {MINIMUM_PAGE_COUNT} pages", journal=journal_code, article=article_id)
        if record.get("pageCount") != observation.extent_count:
            report.gap("pdf_page_count_mismatch", "PDF page count does not match the manifest", journal=journal_code, article=article_id)
    elif record.get("pageCount") is not None:
        report.gap("html_page_count_forbidden", "HTML pageCount must be null; use sourceExtent visible_block", journal=journal_code, article=article_id)
    if observation.extent_unit == "visible_block" and observation.extent_count < MINIMUM_HTML_BLOCK_COUNT:
        report.gap("html_block_count_below_minimum", f"HTML must contain at least {MINIMUM_HTML_BLOCK_COUNT} substantive visible blocks", journal=journal_code, article=article_id)
    if observation.body_non_whitespace_chars < MINIMUM_BODY_CHAR_COUNT:
        report.gap("source_body_char_count_below_minimum", f"measured body text must contain at least {MINIMUM_BODY_CHAR_COUNT} non-whitespace characters", journal=journal_code, article=article_id)
    if record.get("bodyCharCount") != observation.body_non_whitespace_chars:
        report.gap("source_body_char_count_mismatch", "bodyCharCount does not match the ephemeral measurement", journal=journal_code, article=article_id)
    document_completeness = record.get("documentCompleteness")
    expected_document = expected_bindings["documentCompleteness"]
    if not isinstance(document_completeness, dict):
        report.gap("document_completeness_missing", "documentCompleteness must separately describe the complete source", journal=journal_code, article=article_id)
    elif document_completeness != expected_document:
        report.gap("document_completeness_mismatch", "documentCompleteness does not match the ephemeral complete-document measurement", journal=journal_code, article=article_id)
    article_body = record.get("articleBody")
    expected_article_body = expected_bindings["articleBody"]
    if not isinstance(article_body, dict):
        report.gap("article_body_declaration_missing", "articleBody must separately bind the usable body boundaries", journal=journal_code, article=article_id)
    elif article_body != expected_article_body:
        report.gap("article_body_declaration_mismatch", "articleBody does not match the fail-closed segmentation", journal=journal_code, article=article_id)
    declared_integrity = record.get("textIntegrity")
    expected_integrity = expected_bindings["textIntegrity"]
    if not isinstance(declared_integrity, dict):
        report.gap("text_integrity_missing", "textIntegrity must be an object", journal=journal_code, article=article_id)
    else:
        if set(declared_integrity) != set(expected_integrity):
            report.gap(
                "text_integrity_shape_mismatch",
                "textIntegrity has missing or unexpected fields for the current algorithm",
                journal=journal_code, article=article_id,
            )
        for key, expected in expected_integrity.items():
            if declared_integrity.get(key) != expected:
                report.gap("text_integrity_declaration_mismatch", f"textIntegrity.{key} does not match the ephemeral measurement", journal=journal_code, article=article_id)
    for passed, code, message in (
        (observation.title_match, "source_title_not_matched", "title is not present in the source opening/title structure"),
        (observation.opening_complete, "source_opening_incomplete", "opening source zone is not substantive"),
        (observation.middle_complete, "source_middle_incomplete", "middle source zone is not substantive"),
        (observation.ending_complete, "source_ending_incomplete", "ending source zone is not substantive"),
        (observation.conclusion_or_terminal_complete, "source_conclusion_or_terminal_incomplete", "conclusion or substantive terminal structure is missing"),
        (observation.references_or_tail_complete, "source_references_or_tail_incomplete", "references, notes, or a substantive terminal block is missing"),
    ):
        if not passed:
            report.gap(code, message, journal=journal_code, article=article_id)


@dataclass
class GateReport:
    diagnostics: list[dict[str, str]] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)

    def gap(self, code: str, message: str, *, journal: str = "", article: str = "") -> None:
        item = {"severity": "gap", "code": code, "message": message}
        if journal:
            item["journalCode"] = journal
        if article:
            item["articleId"] = article
        self.diagnostics.append(item)

    def warning(self, code: str, message: str, *, journal: str = "", article: str = "") -> None:
        """Record a compatibility notice without closing the release gate."""

        item = {"severity": "warning", "code": code, "message": message}
        if journal:
            item["journalCode"] = journal
        if article:
            item["articleId"] = article
        self.warnings.append(item)


def prohibited_card_paths(value: Any, prefix: str = "") -> Iterable[str]:
    if isinstance(value, dict):
        for key, nested in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if normalized_key(str(key)) in PROHIBITED_CARD_KEYS:
                yield path
            yield from prohibited_card_paths(nested, path)
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            yield from prohibited_card_paths(nested, f"{prefix}[{index}]")


def valid_locator(locator: Any, context: LocatorContext) -> bool:
    if not isinstance(locator, dict):
        return False
    if context.source_format == "pdf":
        page = locator.get("page", locator.get("pageStart"))
        page_valid = (
            isinstance(page, int) and not isinstance(page, bool)
            and 1 <= page <= context.extent_count
        )
        if page_valid and "pageEnd" in locator:
            page_end = locator["pageEnd"]
            page_valid = (
                isinstance(page_end, int) and not isinstance(page_end, bool)
                and page <= page_end <= context.extent_count
            )
        return page_valid
    block = locator.get("block", locator.get("blockStart"))
    block_valid = (
        isinstance(block, int) and not isinstance(block, bool)
        and 1 <= block <= context.extent_count
    )
    if block_valid and "blockEnd" in locator:
        block_end = locator["blockEnd"]
        block_valid = (
            isinstance(block_end, int) and not isinstance(block_end, bool)
            and block <= block_end <= context.extent_count
        )
    # HTML locators are always numeric block ranges.  Free-text section or
    # paragraph labels may be supplementary anchors, never the locator itself.
    return block_valid


def parse_zoned_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not filled(value):
        return None
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def parse_page_note_boundary_review(
    value: Any, *, source_format: str, extent_count: int,
) -> PageNoteBoundaryReview:
    """Validate the private, text-free input used for reviewed PDF cuts.

    Calls outside the canonical manifest workflow may omit the argument.  The
    canonical validator always passes the manifest declaration explicitly, so
    a missing declaration cannot silently receive this default.
    """

    if value is _UNSPECIFIED_PAGE_NOTE_REVIEW:
        value = {
            "status": "not_required",
            "boundaries": [],
            "keepSourceUnits": [],
            "reviewedBy": None,
            "reviewedAt": None,
        }
    if not isinstance(value, Mapping):
        raise SourceInspectionError(
            "page_note_boundary_review_missing",
            "textIntegrity.pageNoteBoundaryReview must be a structured declaration",
        )
    expected_keys = {
        "status", "boundaries", "keepSourceUnits", "reviewedBy", "reviewedAt",
    }
    if set(value) != expected_keys:
        raise SourceInspectionError(
            "page_note_boundary_review_shape_invalid",
            "pageNoteBoundaryReview has missing or unexpected fields",
        )
    status = value.get("status")
    if status not in PAGE_NOTE_REVIEW_STATUSES:
        raise SourceInspectionError(
            "page_note_boundary_review_status_invalid",
            "pageNoteBoundaryReview.status must be not_required or complete",
        )
    raw_boundaries = value.get("boundaries")
    if not isinstance(raw_boundaries, list):
        raise SourceInspectionError(
            "page_note_boundaries_invalid",
            "pageNoteBoundaryReview.boundaries must be an array",
        )
    boundaries: list[tuple[int, int]] = []
    seen_units: set[int] = set()
    for item in raw_boundaries:
        if not isinstance(item, Mapping) or set(item) != {
            "sourceUnit", "firstExcludedLineIndex",
        }:
            raise SourceInspectionError(
                "page_note_boundary_item_invalid",
                "each page-note boundary must contain only sourceUnit and firstExcludedLineIndex",
            )
        source_unit = item.get("sourceUnit")
        line_index = item.get("firstExcludedLineIndex")
        if (
            not isinstance(source_unit, int) or isinstance(source_unit, bool)
            or not 1 <= source_unit <= extent_count
        ):
            raise SourceInspectionError(
                "page_note_boundary_source_unit_invalid",
                "page-note sourceUnit is outside the measured source extent",
            )
        if (
            not isinstance(line_index, int) or isinstance(line_index, bool)
            or line_index < 0
        ):
            raise SourceInspectionError(
                "page_note_boundary_line_index_invalid",
                "firstExcludedLineIndex must be a non-negative integer",
            )
        if source_unit in seen_units:
            raise SourceInspectionError(
                "page_note_boundary_source_unit_duplicate",
                "page-note sourceUnit values must be unique",
            )
        seen_units.add(source_unit)
        boundaries.append((source_unit, line_index))
    if boundaries != sorted(boundaries):
        raise SourceInspectionError(
            "page_note_boundaries_order_invalid",
            "page-note boundaries must follow source-unit order",
        )

    raw_keep_units = value.get("keepSourceUnits")
    if not isinstance(raw_keep_units, list):
        raise SourceInspectionError(
            "page_note_keep_units_invalid",
            "pageNoteBoundaryReview.keepSourceUnits must be an array",
        )
    keep_units: list[int] = []
    for source_unit in raw_keep_units:
        if (
            not isinstance(source_unit, int) or isinstance(source_unit, bool)
            or not 1 <= source_unit <= extent_count
        ):
            raise SourceInspectionError(
                "page_note_keep_source_unit_invalid",
                "a reviewed keep source unit is outside the measured source extent",
            )
        keep_units.append(source_unit)
    if len(set(keep_units)) != len(keep_units):
        raise SourceInspectionError(
            "page_note_keep_source_unit_duplicate",
            "reviewed keep source units must be unique",
        )
    if keep_units != sorted(keep_units):
        raise SourceInspectionError(
            "page_note_keep_units_order_invalid",
            "reviewed keep source units must follow source-unit order",
        )
    if seen_units & set(keep_units):
        raise SourceInspectionError(
            "page_note_keep_cut_conflict",
            "a source unit cannot be declared as both keep and cut",
        )

    reviewed_by = value.get("reviewedBy")
    reviewed_at = value.get("reviewedAt")
    if status == "not_required":
        if boundaries or keep_units or reviewed_by is not None or reviewed_at is not None:
            raise SourceInspectionError(
                "page_note_review_not_required_payload_invalid",
                "not_required requires empty decisions and null review provenance",
            )
    else:
        if source_format != "pdf":
            raise SourceInspectionError(
                "page_note_boundary_review_not_applicable_to_html",
                "manual page-bottom boundaries are accepted only for PDF source units",
            )
        if not boundaries and not keep_units:
            raise SourceInspectionError(
                "page_note_boundary_review_empty",
                "complete requires at least one reviewed keep or cut decision",
            )
        if not isinstance(reviewed_by, str) or not filled(reviewed_by):
            raise SourceInspectionError(
                "page_note_boundary_reviewer_missing",
                "complete page-note review requires reviewedBy",
            )
        if parse_zoned_timestamp(reviewed_at) is None:
            raise SourceInspectionError(
                "page_note_boundary_reviewed_at_invalid",
                "complete page-note review requires an ISO-8601 reviewedAt with a timezone",
            )
        reviewed_by = reviewed_by.strip()
        assert isinstance(reviewed_at, str)
        reviewed_at = reviewed_at.strip()
    return PageNoteBoundaryReview(
        str(status), tuple(boundaries), tuple(keep_units), reviewed_by, reviewed_at,
    )


def parse_article_body_boundary_review(
    value: Any, *, extent_count: int,
) -> ArticleBodyBoundaryReview:
    """Validate the private, text-free override for the first body line."""

    if value is _UNSPECIFIED_BODY_BOUNDARY_REVIEW:
        value = {
            "status": "not_required",
            "start": None,
            "reviewedBy": None,
            "reviewedAt": None,
        }
    if not isinstance(value, Mapping):
        raise SourceInspectionError(
            "article_body_boundary_review_missing",
            "textIntegrity.articleBodyBoundaryReview must be a structured declaration",
        )
    expected_keys = {"status", "start", "reviewedBy", "reviewedAt"}
    if set(value) != expected_keys:
        raise SourceInspectionError(
            "article_body_boundary_review_shape_invalid",
            "articleBodyBoundaryReview has missing or unexpected fields",
        )
    status = value.get("status")
    if status not in PAGE_NOTE_REVIEW_STATUSES:
        raise SourceInspectionError(
            "article_body_boundary_review_status_invalid",
            "articleBodyBoundaryReview.status must be not_required or complete",
        )
    raw_start = value.get("start")
    reviewed_by = value.get("reviewedBy")
    reviewed_at = value.get("reviewedAt")
    start: tuple[int, int] | None = None
    if status == "not_required":
        if raw_start is not None or reviewed_by is not None or reviewed_at is not None:
            raise SourceInspectionError(
                "article_body_review_not_required_payload_invalid",
                "not_required requires a null start and null review provenance",
            )
    else:
        if not isinstance(raw_start, Mapping) or set(raw_start) != {
            "sourceUnit", "firstIncludedLineIndex",
        }:
            raise SourceInspectionError(
                "article_body_start_boundary_invalid",
                "complete requires sourceUnit and firstIncludedLineIndex",
            )
        source_unit = raw_start.get("sourceUnit")
        line_index = raw_start.get("firstIncludedLineIndex")
        if (
            not isinstance(source_unit, int) or isinstance(source_unit, bool)
            or not 1 <= source_unit <= extent_count
        ):
            raise SourceInspectionError(
                "article_body_start_source_unit_invalid",
                "the reviewed body-start sourceUnit is outside the measured source extent",
            )
        if (
            not isinstance(line_index, int) or isinstance(line_index, bool)
            or line_index < 0
        ):
            raise SourceInspectionError(
                "article_body_start_line_index_invalid",
                "firstIncludedLineIndex must be a non-negative integer",
            )
        if not isinstance(reviewed_by, str) or not filled(reviewed_by):
            raise SourceInspectionError(
                "article_body_boundary_reviewer_missing",
                "complete body-boundary review requires reviewedBy",
            )
        if parse_zoned_timestamp(reviewed_at) is None:
            raise SourceInspectionError(
                "article_body_boundary_reviewed_at_invalid",
                "complete body-boundary review requires an ISO-8601 reviewedAt with a timezone",
            )
        start = (source_unit, line_index)
        reviewed_by = reviewed_by.strip()
        assert isinstance(reviewed_at, str)
        reviewed_at = reviewed_at.strip()
    return ArticleBodyBoundaryReview(
        str(status), start, reviewed_by, reviewed_at,
    )


def parse_semantic_body_review(
    value: Any, *, extent_count: int, source_format: str,
    expected_extractor_profile: str | None = None,
) -> SemanticBodyReview:
    """Validate the text-free, per-source semantic body review declaration."""

    if value is _UNSPECIFIED_SEMANTIC_BODY_REVIEW:
        extractor_profile = (
            PDF_EXTRACTOR_PROFILE if source_format == "pdf" else HTML_EXTRACTOR_PROFILE
        )
        return SemanticBodyReview(
            "pending", None, SOURCE_LINE_COORDINATE_VERSION,
            extractor_profile, None, (),
            tuple((name, False) for name in SEMANTIC_PRESERVATION_CHECKS),
            (), None, None,
        )
    if not isinstance(value, Mapping):
        raise SourceInspectionError(
            "semantic_body_review_missing",
            "textIntegrity.semanticBodyReview must be declared for every source",
        )
    expected_keys = {
        "status", "sourceSha256", "coordinateSystemVersion",
        "extractorProfile", "sourceLineMapSha256", "reviewedCategories", "preservationChecks",
        "manualExclusions", "reviewedBy", "reviewedAt",
    }
    if set(value) != expected_keys:
        raise SourceInspectionError(
            "semantic_body_review_shape_invalid",
            "semanticBodyReview has missing or unexpected fields",
        )
    status = value.get("status")
    if status not in {"pending", "complete"}:
        raise SourceInspectionError(
            "semantic_body_review_status_invalid",
            "semanticBodyReview.status must be pending or complete",
        )
    coordinate_version = value.get("coordinateSystemVersion")
    if coordinate_version != SOURCE_LINE_COORDINATE_VERSION:
        raise SourceInspectionError(
            "semantic_body_review_coordinate_system_invalid",
            f"coordinateSystemVersion must be {SOURCE_LINE_COORDINATE_VERSION}",
        )
    expected_extractor_profile = expected_extractor_profile or (
        PDF_EXTRACTOR_PROFILE if source_format == "pdf" else HTML_EXTRACTOR_PROFILE
    )
    if value.get("extractorProfile") != expected_extractor_profile:
        raise SourceInspectionError(
            "semantic_body_review_extractor_profile_invalid",
            f"extractorProfile must be {expected_extractor_profile} for {source_format}",
        )
    categories = value.get("reviewedCategories")
    checks = value.get("preservationChecks")
    raw_exclusions = value.get("manualExclusions")
    if not isinstance(raw_exclusions, list):
        raise SourceInspectionError(
            "semantic_exclusions_invalid",
            "semanticBodyReview.manualExclusions must be an array",
        )
    if not isinstance(checks, Mapping) or set(checks) != set(
        SEMANTIC_PRESERVATION_CHECKS
    ):
        raise SourceInspectionError(
            "semantic_preservation_checks_shape_invalid",
            "semanticBodyReview.preservationChecks has missing or unexpected fields",
        )
    if status == "pending":
        if (
            value.get("sourceSha256") is not None
            or value.get("sourceLineMapSha256") is not None
            or categories != []
            or any(checks.get(name) is not False for name in SEMANTIC_PRESERVATION_CHECKS)
            or raw_exclusions != []
            or value.get("reviewedBy") is not None
            or value.get("reviewedAt") is not None
        ):
            raise SourceInspectionError(
                "semantic_body_review_pending_payload_invalid",
                "pending requires empty bindings, decisions and provenance",
            )
        return SemanticBodyReview(
            "pending", None, SOURCE_LINE_COORDINATE_VERSION,
            expected_extractor_profile, None, (),
            tuple((name, False) for name in SEMANTIC_PRESERVATION_CHECKS),
            (), None, None,
        )

    source_sha256 = value.get("sourceSha256")
    line_map_sha256 = value.get("sourceLineMapSha256")
    if not isinstance(source_sha256, str) or not SHA256_RE.fullmatch(source_sha256):
        raise SourceInspectionError(
            "semantic_body_review_source_hash_invalid",
            "complete semantic review requires a lowercase sourceSha256",
        )
    if not isinstance(line_map_sha256, str) or not SHA256_RE.fullmatch(line_map_sha256):
        raise SourceInspectionError(
            "semantic_body_review_line_map_hash_invalid",
            "complete semantic review requires a lowercase sourceLineMapSha256",
        )
    if categories != list(SEMANTIC_REVIEW_CATEGORIES):
        raise SourceInspectionError(
            "semantic_body_review_categories_incomplete",
            "complete semantic review must record every required category in canonical order",
        )
    if any(checks.get(name) is not True for name in SEMANTIC_PRESERVATION_CHECKS):
        raise SourceInspectionError(
            "semantic_body_review_preservation_incomplete",
            "complete semantic review requires all preservation checks to be true",
        )

    exclusions: list[ManualSemanticExclusion] = []
    expected_exclusion_keys = {
        "sourceUnit", "startLineIndex", "endLineIndexExclusive", "reasonCode",
        "firstBoundaryTokenSha256", "lastBoundaryTokenSha256", "rangeSha256",
    }
    for item in raw_exclusions:
        if not isinstance(item, Mapping) or set(item) != expected_exclusion_keys:
            raise SourceInspectionError(
                "semantic_exclusion_shape_invalid",
                "each semantic exclusion must contain only coordinates, reason and hashes",
            )
        source_unit = item.get("sourceUnit")
        start = item.get("startLineIndex")
        end = item.get("endLineIndexExclusive")
        reason = item.get("reasonCode")
        if (
            not isinstance(source_unit, int) or isinstance(source_unit, bool)
            or not 1 <= source_unit <= extent_count
        ):
            raise SourceInspectionError(
                "semantic_exclusion_source_unit_out_of_range",
                "semantic exclusion sourceUnit is outside the measured extent",
            )
        if (
            not isinstance(start, int) or isinstance(start, bool)
            or not isinstance(end, int) or isinstance(end, bool)
            or start < 0 or end <= start
        ):
            raise SourceInspectionError(
                "semantic_exclusion_line_range_invalid",
                "semantic exclusion needs a non-empty zero-based half-open line range",
            )
        if reason not in SEMANTIC_REVIEW_CATEGORIES:
            raise SourceInspectionError(
                "semantic_exclusion_reason_invalid",
                "semantic exclusion reasonCode is outside the controlled vocabulary",
            )
        hashes = (
            item.get("firstBoundaryTokenSha256"),
            item.get("lastBoundaryTokenSha256"),
            item.get("rangeSha256"),
        )
        if any(not isinstance(digest, str) or not SHA256_RE.fullmatch(digest) for digest in hashes):
            raise SourceInspectionError(
                "semantic_exclusion_hash_invalid",
                "semantic exclusion boundary and range hashes must be lowercase SHA-256",
            )
        exclusions.append(ManualSemanticExclusion(
            source_unit, start, end, str(reason),
            str(hashes[0]), str(hashes[1]), str(hashes[2]),
        ))
    exclusion_order = [
        (item.source_unit, item.start_line_index, item.end_line_index_exclusive)
        for item in exclusions
    ]
    if exclusion_order != sorted(exclusion_order):
        raise SourceInspectionError(
            "semantic_exclusions_order_invalid",
            "semantic exclusions must follow source-unit and line order",
        )
    for left, right in zip(exclusions, exclusions[1:]):
        if (
            left.source_unit == right.source_unit
            and right.start_line_index < left.end_line_index_exclusive
        ):
            raise SourceInspectionError(
                "semantic_exclusion_ranges_overlap",
                "semantic exclusion ranges must be unique and non-overlapping",
            )
    reviewed_by = value.get("reviewedBy")
    reviewed_at = value.get("reviewedAt")
    if not isinstance(reviewed_by, str) or not filled(reviewed_by):
        raise SourceInspectionError(
            "semantic_body_review_reviewer_missing",
            "complete semantic review requires reviewedBy",
        )
    if parse_zoned_timestamp(reviewed_at) is None:
        raise SourceInspectionError(
            "semantic_body_reviewed_at_invalid",
            "complete semantic review requires a timezone-aware reviewedAt",
        )
    assert isinstance(reviewed_at, str)
    return SemanticBodyReview(
        "complete", source_sha256, SOURCE_LINE_COORDINATE_VERSION,
        expected_extractor_profile, line_map_sha256, SEMANTIC_REVIEW_CATEGORIES,
        tuple((name, True) for name in SEMANTIC_PRESERVATION_CHECKS),
        tuple(exclusions), reviewed_by.strip(), reviewed_at.strip(),
    )


def segment_with_integrity_reviews(
    units: Sequence[str], *, source_format: str,
    article_body_boundary_review: Any = _UNSPECIFIED_BODY_BOUNDARY_REVIEW,
    page_note_boundary_review: Any = _UNSPECIFIED_PAGE_NOTE_REVIEW,
    semantic_body_review: Any = _UNSPECIFIED_SEMANTIC_BODY_REVIEW,
    source_line_order_review: Any = None,
    pdf_text_extraction_review: Any = None,
    article_tail_boundary_review: Any = None,
    source_sha256: str | None = None,
) -> tuple[
    ArticleBodySegmentation, ArticleBodyBoundaryReview, PageNoteBoundaryReview,
    SemanticBodyReview,
]:
    body_review = parse_article_body_boundary_review(
        article_body_boundary_review, extent_count=len(units),
    )
    review = parse_page_note_boundary_review(
        page_note_boundary_review,
        source_format=source_format,
        extent_count=len(units),
    )
    try:
        order_review = parse_source_line_order_review(source_line_order_review)
    except ValueError as exc:
        raise SourceInspectionError(
            str(exc), "source line order review declaration is invalid"
        ) from exc
    extraction_review = parse_pdf_text_extraction_review(pdf_text_extraction_review)
    try:
        tail_review = parse_article_tail_boundary_review(article_tail_boundary_review)
    except ValueError as exc:
        raise SourceInspectionError(str(exc), "article tail boundary review declaration is invalid") from exc
    semantic_review = parse_semantic_body_review(
        semantic_body_review, extent_count=len(units), source_format=source_format,
        expected_extractor_profile=(
            extraction_review.profile if extraction_review is not None else None
        ),
    )
    if extraction_review is not None:
        if semantic_review.extractor_profile != PYMuPDF_EXTRACTOR_PROFILE:
            raise SourceInspectionError(
                "semantic_extractor_profile_mismatch",
                "semanticBodyReview.extractorProfile must match the selected PDF extractor",
            )
    segmentation = segment_article_body(
        units,
        source_format=source_format,
        body_start_boundary=body_review.start,
        page_note_boundaries=review.as_mapping(),
        reviewed_keep_units=(
            set(review.keep_source_units) if review.status == "complete" else None
        ),
        semantic_body_review=semantic_review,
        source_line_order_review=order_review,
        pdf_text_extraction_review=extraction_review,
        article_tail_boundary_review=tail_review,
        source_sha256=source_sha256,
    )
    return segmentation, body_review, review, semantic_review


def segment_with_page_note_review(
    units: Sequence[str], *, source_format: str,
    page_note_boundary_review: Any = _UNSPECIFIED_PAGE_NOTE_REVIEW,
) -> tuple[ArticleBodySegmentation, PageNoteBoundaryReview]:
    """Compatibility wrapper for callers that need only page-note review."""

    segmentation, _, page_review, _ = segment_with_integrity_reviews(
        units,
        source_format=source_format,
        page_note_boundary_review=page_note_boundary_review,
    )
    return segmentation, page_review


def locator_interval(locator: Any, context: LocatorContext) -> tuple[int, int] | None:
    if not valid_locator(locator, context):
        return None
    assert isinstance(locator, dict)
    if context.source_format == "pdf":
        start = locator.get("page", locator.get("pageStart"))
        end = locator.get("pageEnd", start)
    else:
        start = locator.get("block", locator.get("blockStart"))
        end = locator.get("blockEnd", start)
    return int(start), int(end)


def valid_article_body_locator(locator: Any, context: LocatorContext) -> bool:
    """Return true only when a locator stays inside the measured article body."""

    interval = locator_interval(locator, context)
    start, end = context.body_start_unit, context.body_end_unit
    return (
        interval is not None
        and isinstance(start, int) and not isinstance(start, bool)
        and isinstance(end, int) and not isinstance(end, bool)
        and 1 <= start <= interval[0] <= interval[1] <= end <= context.extent_count
    )


def validate_contiguous_coverage(
    locators: Any, label: str, field_name: str, context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str,
    *, expected_start: int, expected_end: int,
) -> None:
    field_path = f"{label}.{field_name}"
    if not isinstance(locators, list) or not locators:
        report.gap("coverage_locator_missing", f"{field_path} must be non-empty", journal=journal_code, article=article_id)
        return
    intervals = [locator_interval(item, context) for item in locators]
    if any(item is None for item in intervals):
        report.gap("coverage_locator_invalid", f"{field_path} has an invalid or out-of-range structured locator", journal=journal_code, article=article_id)
        return
    ordered = [item for item in intervals if item is not None]
    if ordered != sorted(ordered):
        report.gap("coverage_locator_order_invalid", f"{field_path} must be in source order", journal=journal_code, article=article_id)
    cursor = expected_start
    for start, end in ordered:
        if start != cursor:
            report.gap("coverage_locator_not_complete", f"{field_path} must cover its required source units exactly once without gaps or overlap", journal=journal_code, article=article_id)
            return
        cursor = end + 1
    if cursor != expected_end + 1:
        report.gap("coverage_locator_not_complete", f"{field_path} does not reach its required source end", journal=journal_code, article=article_id)


def validate_full_document_coverage(
    locators: Any, label: str, context: LocatorContext, report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    validate_contiguous_coverage(
        locators, label, "documentCoverage", context, report,
        journal_code, article_id, expected_start=1, expected_end=context.extent_count,
    )


def validate_article_body_coverage(
    locators: Any, label: str, context: LocatorContext, report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    start, end = context.body_start_unit, context.body_end_unit
    if (
        not isinstance(start, int) or isinstance(start, bool)
        or not isinstance(end, int) or isinstance(end, bool)
        or not 1 <= start <= end <= context.extent_count
    ):
        report.gap(
            "article_body_boundary_unavailable",
            f"{label}.articleBodyCoverage cannot be checked without valid body boundaries",
            journal=journal_code, article=article_id,
        )
        return
    validate_contiguous_coverage(
        locators, label, "articleBodyCoverage", context, report,
        journal_code, article_id, expected_start=start, expected_end=end,
    )


def validate_pass_timing(
    payload: Mapping[str, Any], label: str, report: GateReport,
    journal_code: str, article_id: str,
) -> tuple[datetime | None, datetime | None]:
    started = parse_zoned_timestamp(payload.get("startedAt"))
    completed = parse_zoned_timestamp(payload.get("completedAt"))
    if started is None or completed is None:
        report.gap("reading_pass_timestamp_invalid", f"{label} needs ISO-8601 startedAt/completedAt with a timezone", journal=journal_code, article=article_id)
    elif completed <= started:
        report.gap("reading_pass_timestamp_order_invalid", f"{label}.completedAt must be after startedAt", journal=journal_code, article=article_id)
    return started, completed


def validate_acquisition_reading_timing(
    record: Mapping[str, Any], card: Mapping[str, Any], report: GateReport,
    journal_code: str, article_id: str,
    *, observed_now: datetime | None = None,
) -> None:
    """阅读不能早于有记录的全文取得时间；不使用复制后文件的mtime代替取得时间。"""
    acquired = parse_zoned_timestamp(record.get("acquiredAt"))
    if acquired is None:
        report.gap("acquisition_timestamp_invalid", "acquiredAt须记录有依据、含时区的真实全文取得时间", journal=journal_code, article=article_id)
        return
    now = observed_now or datetime.now().astimezone()
    # 仅容忍一分钟的机器时钟偏差，不能将未来的计划时间作为已经完成的阅读。
    if acquired.timestamp() > now.timestamp() + 60:
        report.gap("acquisition_timestamp_in_future", "全文取得时间晚于当前校验时刻", journal=journal_code, article=article_id)
    reading = card.get("reading")
    if not isinstance(reading, dict):
        return
    for label, payload in (("reading", reading), ("coveragePass", reading.get("coveragePass")), ("analyticPass", reading.get("analyticPass"))):
        if not isinstance(payload, dict):
            continue
        started = parse_zoned_timestamp(payload.get("startedAt"))
        if started is not None and started < acquired:
            report.gap("reading_before_acquisition", f"{label}开始时间早于所记录的全文取得时间", journal=journal_code, article=article_id)
        for field_name in ("startedAt", "completedAt"):
            value = parse_zoned_timestamp(payload.get(field_name))
            if value is not None and value.timestamp() > now.timestamp() + 60:
                report.gap("reading_timestamp_in_future", f"{label}.{field_name}晚于当前校验时刻，不能作为已完成阅读", journal=journal_code, article=article_id)


def require_locators(
    locators: Any, label: str, context: LocatorContext, report: GateReport,
    journal_code: str, article_id: str,
) -> bool:
    if not isinstance(locators, list) or not locators:
        report.gap("card_locators_missing", f"{label}.locators must be non-empty", journal=journal_code, article=article_id)
        return False
    if any(not valid_locator(locator, context) for locator in locators):
        report.gap("card_locator_invalid", f"{label}.locators contains an empty, placeholder or invalid locator", journal=journal_code, article=article_id)
        return False
    if any(not valid_article_body_locator(locator, context) for locator in locators):
        report.gap(
            "card_locator_outside_article_body",
            f"{label}.locators must remain inside the measured articleBody extent",
            journal=journal_code, article=article_id,
        )
        return False
    return True


def require_located_entry(
    entry: Any, label: str, text_fields: Sequence[str], context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str,
) -> None:
    if not isinstance(entry, dict):
        report.gap("card_entry_missing", f"{label} must be an object", journal=journal_code, article=article_id)
        return
    for key in text_fields:
        if not filled(entry.get(key)):
            report.gap("card_entry_field_missing", f"{label}.{key} is empty or a placeholder", journal=journal_code, article=article_id)
    require_locators(entry.get("locators"), label, context, report, journal_code, article_id)


def require_located_list(
    items: Any, label: str, text_fields: Sequence[str], context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str, *, allow_empty: bool = False,
) -> None:
    if not isinstance(items, list) or (not items and not allow_empty):
        report.gap("card_list_missing", f"{label} must be a non-empty list", journal=journal_code, article=article_id)
        return
    for index, item in enumerate(items, start=1):
        require_located_entry(
            item, f"{label}[{index}]", text_fields, context,
            report, journal_code, article_id,
        )


def require_review_container(
    value: Any, label: str, text_field: str, context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str, *,
    allowed_origins: frozenset[str] = REVIEW_CONTAINER_ITEM_ORIGINS,
) -> None:
    """Validate a completed present-or-absent review with source attribution."""

    expected_keys = {
        "reviewStatus", "absenceCode", "absenceReason", "items",
        "absenceBasisLocators",
    }
    if not isinstance(value, dict) or set(value) != expected_keys:
        report.gap(
            "review_container_shape_invalid",
            f"{label} must use the complete 1.5 review container",
            journal=journal_code, article=article_id,
        )
        return
    if value.get("reviewStatus") != "complete":
        report.gap(
            "review_container_incomplete",
            f"{label}.reviewStatus must be complete",
            journal=journal_code, article=article_id,
        )
    items = value.get("items")
    if not isinstance(items, list):
        report.gap(
            "review_container_items_invalid",
            f"{label}.items must be an array",
            journal=journal_code, article=article_id,
        )
        return
    absence_code = value.get("absenceCode")
    absence_reason = value.get("absenceReason")
    absence_locators = value.get("absenceBasisLocators")
    if items:
        if absence_code is not None or absence_reason is not None or absence_locators != []:
            report.gap(
                "review_container_present_payload_invalid",
                f"{label} must clear absence fields when items are present",
                journal=journal_code, article=article_id,
            )
        for index, item in enumerate(items, start=1):
            item_label = f"{label}.items[{index}]"
            if not isinstance(item, dict) or set(item) != {
                text_field, "origin", "locators",
            }:
                report.gap(
                    "review_container_item_shape_invalid",
                    f"{item_label} must contain {text_field}, origin and locators",
                    journal=journal_code, article=article_id,
                )
                continue
            if not filled(item.get(text_field)):
                report.gap(
                    "review_container_item_text_missing",
                    f"{item_label}.{text_field} is empty or a placeholder",
                    journal=journal_code, article=article_id,
                )
            if item.get("origin") not in allowed_origins:
                report.gap(
                    "review_container_item_origin_invalid",
                    f"{item_label}.origin is not allowed for this reviewed field",
                    journal=journal_code, article=article_id,
                )
            require_locators(
                item.get("locators"), item_label, context, report,
                journal_code, article_id,
            )
    else:
        if absence_code not in REVIEW_CONTAINER_ABSENCE_CODES:
            report.gap(
                "review_container_absence_code_invalid",
                f"{label}.absenceCode must explain an empty items array",
                journal=journal_code, article=article_id,
            )
        if not isinstance(absence_reason, str) or not filled(absence_reason):
            report.gap(
                "review_container_absence_reason_invalid",
                f"{label}.absenceReason must give a concise, non-empty explanation when items is empty",
                journal=journal_code, article=article_id,
            )
        require_locators(
            absence_locators, f"{label}.absenceBasis", context, report,
            journal_code, article_id,
        )


def review_container_has_items(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and value.get("reviewStatus") == "complete"
        and isinstance(value.get("items"), list)
        and bool(value["items"])
    )


def mechanism_trace_has_independent_locations(value: Any) -> bool:
    """Require two separately located traces for an empirical mechanism claim.

    Repeating one broad locator across several prose entries does not create
    independent process evidence.  Each trace therefore needs its own,
    non-empty locator signature, and at least two signatures must be present.
    """

    if not isinstance(value, list) or len(value) < 2:
        return False
    signatures: list[tuple[str, ...]] = []
    for entry in value:
        if not isinstance(entry, dict):
            return False
        locators = entry.get("locators")
        if not isinstance(locators, list) or not locators:
            return False
        signatures.append(tuple(sorted(
            json.dumps(locator, ensure_ascii=False, sort_keys=True)
            for locator in locators
        )))
    return len(set(signatures)) == len(signatures)


def require_filled_string_fields(
    payload: Any, label: str, fields: Sequence[str], report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    """Require human-readable strings where a current schema promises prose."""

    if not isinstance(payload, dict):
        report.gap(
            "card_section_missing", f"{label} must be an object",
            journal=journal_code, article=article_id,
        )
        return
    for key in fields:
        value = payload.get(key)
        if not isinstance(value, str) or not filled(value):
            report.gap(
                "policy_chain_text_missing",
                f"{label}.{key} must be a non-placeholder string",
                journal=journal_code, article=article_id,
            )


def validate_policy_evidence_item(
    value: Any, argument_text: Any, label: str, context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str,
) -> None:
    """Validate one reported-or-absent policy argument against article body."""

    expected_keys = {
        "status", "locators", "absenceCode", "absenceReason",
        "absenceBasisLocators",
    }
    if not isinstance(value, dict) or set(value) != expected_keys:
        report.gap(
            "policy_chain_evidence_item_shape_invalid",
            f"{label} must contain status, locators and the three absence fields",
            journal=journal_code, article=article_id,
        )
        return
    status = value.get("status")
    if status not in POLICY_CHAIN_EVIDENCE_STATUSES:
        report.gap(
            "policy_chain_evidence_status_invalid",
            f"{label}.status must be reported or absent",
            journal=journal_code, article=article_id,
        )
        return
    if status == "reported":
        if (
            value.get("absenceCode") is not None
            or value.get("absenceReason") is not None
            or value.get("absenceBasisLocators") != []
        ):
            report.gap(
                "policy_chain_reported_absence_payload_invalid",
                f"{label} must clear all absence fields when status=reported",
                journal=journal_code, article=article_id,
            )
        require_locators(
            value.get("locators"), label, context,
            report, journal_code, article_id,
        )
        return

    if value.get("locators") != []:
        report.gap(
            "policy_chain_absent_reported_locators_invalid",
            f"{label}.locators must be empty when status=absent",
            journal=journal_code, article=article_id,
        )
    absence_code = value.get("absenceCode")
    if absence_code not in REVIEW_CONTAINER_ABSENCE_CODES:
        report.gap(
            "policy_chain_absence_code_invalid",
            f"{label}.absenceCode must explain the absent policy item",
            journal=journal_code, article=article_id,
        )
    if not isinstance(value.get("absenceReason"), str) or not filled(
        value.get("absenceReason")
    ):
        report.gap(
            "policy_chain_absence_reason_invalid",
            f"{label}.absenceReason must give a concise review conclusion",
            journal=journal_code, article=article_id,
        )
    require_locators(
        value.get("absenceBasisLocators"), f"{label}.absenceBasis",
        context, report, journal_code, article_id,
    )
    normalized_text = normalize_token(str(argument_text or ""))
    required_marker = {
        "not_reported_in_article_body": "正文未报告",
        "none_identified_after_review": "通读正文后未发现",
        "not_applicable": "不适用",
    }.get(absence_code)
    if required_marker is not None and not normalized_text.startswith(
        normalize_token(required_marker)
    ):
        report.gap(
            "policy_chain_absent_text_mismatch",
            f"{label} needs the standard Chinese absence wording that matches absenceCode",
            journal=journal_code, article=article_id,
        )


def validate_policy_chain(
    value: Any, report: GateReport, journal_code: str, article_id: str,
    *, allow_legacy: bool, context: LocatorContext | None = None,
) -> None:
    """Validate the legacy policy fields and the explicit nine-item v2 chain.

    Versionless six-field and extended nine-field objects are recognized as
    legacy v1 payloads.  They remain admissible, but receive a non-blocking
    compatibility notice so that no consumer can mistake them for v2.  The v2
    object keeps every extended legacy field at the top level under its
    original name and adds a separately named nine-item argument review.
    """

    if value is None:
        return
    if not isinstance(value, dict):
        report.gap(
            "policy_chain_shape_invalid",
            "interpretation.policyChain must be null or a policy-chain object",
            journal=journal_code, article=article_id,
        )
        return

    keys = frozenset(value)
    unversioned_legacy_shapes = {
        LEGACY_POLICY_CHAIN_CORE_FIELDS,
        LEGACY_POLICY_CHAIN_EXTENDED_FIELDS,
    }
    if keys in unversioned_legacy_shapes:
        if not allow_legacy:
            report.gap(
                "policy_chain_legacy_shape_forbidden",
                "current-schema cards must use null or the complete policy-chain v2 object",
                journal=journal_code, article=article_id,
            )
            return
        # The three extended fields were optional in historical, unversioned
        # cards.  Requiring text here would force a migration to invent policy
        # content that the article body did not supply.  The six original
        # fields remain mandatory, and the warning below prevents consumers
        # from treating this compatibility shape as the strict v2 argument.
        require_filled_fields(
            value, "interpretation.policyChain",
            tuple(sorted(LEGACY_POLICY_CHAIN_CORE_FIELDS)),
            report, journal_code, article_id,
        )
        report.warning(
            "policy_chain_legacy_unversioned",
            "interpretation.policyChain is recognized as legacy v1; it is not treated as the v2 nine-item argument",
            journal=journal_code, article=article_id,
        )
        return

    version = value.get("policyChainVersion")
    if version == POLICY_CHAIN_V1:
        if not allow_legacy:
            report.gap(
                "policy_chain_legacy_version_forbidden",
                "current-schema cards must not use policy-chain v1",
                journal=journal_code, article=article_id,
            )
            return
        legacy_fields = keys - {"policyChainVersion"}
        if legacy_fields not in unversioned_legacy_shapes:
            report.gap(
                "policy_chain_v1_shape_invalid",
                "policy-chain v1 must keep exactly the legacy six-field or extended nine-field shape",
                journal=journal_code, article=article_id,
            )
            return
        require_filled_fields(
            value, "interpretation.policyChain", tuple(sorted(legacy_fields)),
            report, journal_code, article_id,
        )
        report.warning(
            "policy_chain_legacy_version",
            "interpretation.policyChain explicitly uses legacy v1; it is not treated as the v2 nine-item argument",
            journal=journal_code, article=article_id,
        )
        return

    if version != POLICY_CHAIN_V2:
        report.gap(
            "policy_chain_version_invalid",
            "interpretation.policyChain.policyChainVersion must be a supported value",
            journal=journal_code, article=article_id,
        )
        return

    expected_v2_keys = LEGACY_POLICY_CHAIN_EXTENDED_FIELDS | {
        "policyChainVersion", "nineItemArgument", "nineItemEvidence",
    }
    if keys != expected_v2_keys:
        report.gap(
            "policy_chain_v2_shape_invalid",
            "policy-chain v2 must retain all nine legacy fields and add nineItemArgument plus nineItemEvidence",
            journal=journal_code, article=article_id,
        )
        return
    require_filled_string_fields(
        value, "interpretation.policyChain",
        tuple(sorted(LEGACY_POLICY_CHAIN_EXTENDED_FIELDS)),
        report, journal_code, article_id,
    )

    argument = value.get("nineItemArgument")
    if not isinstance(argument, dict) or frozenset(argument) != POLICY_CHAIN_V2_ARGUMENT_FIELDS:
        report.gap(
            "policy_chain_v2_argument_shape_invalid",
            "policy-chain v2 nineItemArgument must contain the complete nine-item argument",
            journal=journal_code, article=article_id,
        )
        return
    require_filled_string_fields(
        argument, "interpretation.policyChain.nineItemArgument",
        tuple(sorted(POLICY_CHAIN_V2_ARGUMENT_FIELDS - {"reason"})),
        report, journal_code, article_id,
    )
    reason = argument.get("reason")
    if not isinstance(reason, dict) or frozenset(reason) != POLICY_CHAIN_V2_REASON_FIELDS:
        report.gap(
            "policy_chain_v2_reason_shape_invalid",
            "policy-chain v2 reason must separately state empiricalBasis and normativeBasis",
            journal=journal_code, article=article_id,
        )
        return
    require_filled_string_fields(
        reason, "interpretation.policyChain.nineItemArgument.reason",
        tuple(sorted(POLICY_CHAIN_V2_REASON_FIELDS)),
        report, journal_code, article_id,
    )
    evidence = value.get("nineItemEvidence")
    if not isinstance(evidence, dict) or frozenset(evidence) != POLICY_CHAIN_V2_EVIDENCE_FIELDS:
        report.gap(
            "policy_chain_v2_evidence_shape_invalid",
            "policy-chain v2 nineItemEvidence must mirror the complete nine-item argument",
            journal=journal_code, article=article_id,
        )
        return
    evidence_reason = evidence.get("reason")
    if not isinstance(evidence_reason, dict) or frozenset(evidence_reason) != POLICY_CHAIN_V2_REASON_FIELDS:
        report.gap(
            "policy_chain_v2_evidence_reason_shape_invalid",
            "policy-chain v2 evidence must separate empirical and normative reasons",
            journal=journal_code, article=article_id,
        )
        return
    if context is None:
        report.gap(
            "policy_chain_locator_context_missing",
            "policy-chain v2 evidence requires an article-body locator context",
            journal=journal_code, article=article_id,
        )
        return
    for key in sorted(POLICY_CHAIN_V2_ARGUMENT_FIELDS - {"reason"}):
        validate_policy_evidence_item(
            evidence.get(key), argument.get(key),
            f"interpretation.policyChain.nineItemEvidence.{key}", context,
            report, journal_code, article_id,
        )
    for key in sorted(POLICY_CHAIN_V2_REASON_FIELDS):
        validate_policy_evidence_item(
            evidence_reason.get(key), reason.get(key),
            f"interpretation.policyChain.nineItemEvidence.reason.{key}",
            context, report, journal_code, article_id,
        )


def require_filled_fields(
    payload: Any, label: str, fields: Sequence[str], report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    if not isinstance(payload, dict):
        report.gap("card_section_missing", f"{label} must be an object", journal=journal_code, article=article_id)
        return
    for key in fields:
        if not filled(payload.get(key)):
            report.gap("card_field_missing", f"{label}.{key} is empty or a placeholder", journal=journal_code, article=article_id)


def validate_argument_function_fields(
    argument: Mapping[str, Any], report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    """Validate the final, full-text argument coding stored on the reading card."""

    primary = argument.get("argumentFunctionPrimary")
    if not filled(primary):
        report.gap(
            "card_argument_function_missing",
            "argumentMap.argumentFunctionPrimary is empty or a placeholder",
            journal=journal_code, article=article_id,
        )
    elif canonicalize_code("argumentFunctionPrimary", primary) is None:
        report.gap(
            "card_argument_function_invalid",
            "argumentMap.argumentFunctionPrimary is outside the controlled vocabulary",
            journal=journal_code, article=article_id,
        )

    if "argumentFunctionTags" not in argument:
        report.gap(
            "card_argument_function_tags_missing",
            "argumentMap.argumentFunctionTags is required (use [] when there are no secondary tags)",
            journal=journal_code, article=article_id,
        )
        return
    tags = argument.get("argumentFunctionTags")
    if not isinstance(tags, list):
        report.gap(
            "card_argument_function_tags_invalid",
            "argumentMap.argumentFunctionTags must be an array",
            journal=journal_code, article=article_id,
        )
        return
    if any(
        not isinstance(tag, str) or not filled(tag) or not normalize_token(tag)
        for tag in tags
    ):
        report.gap(
            "card_argument_function_tags_invalid",
            "argumentMap.argumentFunctionTags may contain only non-placeholder strings",
            journal=journal_code, article=article_id,
        )
        return
    normalized_tags = [normalize_token(tag) for tag in tags]
    if len(normalized_tags) != len(set(normalized_tags)):
        report.gap(
            "card_argument_function_tags_duplicate",
            "argumentMap.argumentFunctionTags must be unique after normalization",
            journal=journal_code, article=article_id,
        )
    canonical_tags = [
        canonicalize_code("argumentFunctionPrimary", tag) for tag in tags
    ]
    if any(tag is None for tag in canonical_tags):
        report.gap(
            "card_argument_function_tag_invalid",
            "every argumentMap.argumentFunctionTags item must use the same six-value controlled vocabulary as argumentFunctionPrimary",
            journal=journal_code, article=article_id,
        )
    else:
        canonical_primary = canonicalize_code("argumentFunctionPrimary", primary)
        if canonical_primary is not None and canonical_primary in canonical_tags:
            report.gap(
                "card_argument_function_primary_repeated_as_tag",
                "argumentMap.argumentFunctionPrimary cannot also appear as a secondary argumentFunctionTag",
                journal=journal_code, article=article_id,
            )


def legacy_evidence_dimensions(card: Mapping[str, Any]) -> dict[str, str]:
    """Map card 1.3's single claim code into two compatibility dimensions.

    The map deliberately makes no guess about mixed empirical and normative
    claims. Such cards need the 1.5 evidenceAssessment block to preserve both.
    """

    research = card.get("researchContract")
    claim_level = research.get("claimLevel") if isinstance(research, dict) else None
    if claim_level == "normativity":
        return {
            "empiricalInferenceLevel": "none",
            "normativeClaimStatus": "present",
        }
    if claim_level in EMPIRICAL_INFERENCE_LEVELS - {"none"}:
        return {
            "empiricalInferenceLevel": str(claim_level),
            "normativeClaimStatus": "none",
        }
    return {
        "empiricalInferenceLevel": "none",
        "normativeClaimStatus": "none",
    }


def validate_enum_field(
    payload: Mapping[str, Any], field_name: str, allowed: frozenset[str],
    label: str, report: GateReport, journal_code: str, article_id: str,
) -> str | None:
    value = payload.get(field_name)
    if not isinstance(value, str) or value not in allowed:
        report.gap(
            "evidence_assessment_value_invalid",
            f"{label}.{field_name} must use its controlled vocabulary",
            journal=journal_code, article=article_id,
        )
        return None
    return value


def validate_evidence_assessment(
    card: Mapping[str, Any], report: GateReport, journal_code: str, article_id: str,
) -> dict[str, Any]:
    """Validate card 1.5's split claim and mechanism assessment.

    A card 1.3 without the block stays valid in content compatibility mode.
    Its single claimLevel is mapped only for compatibility reporting; no new
    evidence modes or controlled codes are inferred from it.
    """

    assessment = card.get("evidenceAssessment")
    schema_version = card.get("schemaVersion")
    if assessment is None and schema_version in COMPATIBLE_CARD_SCHEMAS:
        return {
            "legacyCompatibility": True,
            "evidenceMode": None,
            "evidenceModeTags": (),
            "activeModes": frozenset(),
            **legacy_evidence_dimensions(card),
            "mechanismEvidence": None,
        }
    if not isinstance(assessment, dict):
        report.gap(
            "evidence_assessment_missing",
            "card 1.5 requires an evidenceAssessment object",
            journal=journal_code, article=article_id,
        )
        return {
            "legacyCompatibility": False,
            "evidenceMode": None,
            "evidenceModeTags": (),
            "activeModes": frozenset(),
            "empiricalInferenceLevel": None,
            "normativeClaimStatus": None,
            "mechanismEvidence": None,
        }

    mode = validate_enum_field(
        assessment, "evidenceMode", EVIDENCE_MODES,
        "evidenceAssessment", report, journal_code, article_id,
    )
    raw_mode_tags = assessment.get("evidenceModeTags")
    mode_tags: list[str] = []
    if not isinstance(raw_mode_tags, list):
        report.gap(
            "evidence_mode_tags_invalid",
            "evidenceAssessment.evidenceModeTags must be an array (use [] when no secondary mode applies)",
            journal=journal_code, article=article_id,
        )
    else:
        invalid_mode_tags = [
            value for value in raw_mode_tags
            if not isinstance(value, str) or value not in EVIDENCE_MODES
        ]
        if invalid_mode_tags:
            report.gap(
                "evidence_mode_tag_invalid",
                "every evidenceModeTags item must use the evidence-mode controlled vocabulary",
                journal=journal_code, article=article_id,
            )
        mode_tags = [
            value for value in raw_mode_tags
            if isinstance(value, str) and value in EVIDENCE_MODES
        ]
        if len(mode_tags) != len(set(mode_tags)):
            report.gap(
                "evidence_mode_tags_duplicate",
                "evidenceAssessment.evidenceModeTags must be unique",
                journal=journal_code, article=article_id,
            )
        if mode is not None and mode in mode_tags:
            report.gap(
                "evidence_mode_primary_repeated_as_tag",
                "evidenceAssessment.evidenceMode cannot also appear in evidenceModeTags",
                journal=journal_code, article=article_id,
            )
    empirical_level = validate_enum_field(
        assessment, "empiricalInferenceLevel", EMPIRICAL_INFERENCE_LEVELS,
        "evidenceAssessment", report, journal_code, article_id,
    )
    normative_status = validate_enum_field(
        assessment, "normativeClaimStatus", NORMATIVE_CLAIM_STATUSES,
        "evidenceAssessment", report, journal_code, article_id,
    )
    field_guidance = assessment.get("fieldGuidance")
    if field_guidance is not None:
        if (
            not isinstance(field_guidance, dict)
            or frozenset(field_guidance) != EVIDENCE_ASSESSMENT_GUIDANCE_FIELDS
            or any(not filled(field_guidance.get(key)) for key in EVIDENCE_ASSESSMENT_GUIDANCE_FIELDS)
        ):
            report.gap(
                "evidence_assessment_guidance_invalid",
                "evidenceAssessment.fieldGuidance must give the two complete Chinese filling rules",
                journal=journal_code, article=article_id,
            )
    mechanism = assessment.get("mechanismEvidence")
    mechanism_state: dict[str, str | None] | None
    if not isinstance(mechanism, dict):
        report.gap(
            "mechanism_evidence_missing",
            "evidenceAssessment.mechanismEvidence must be an object",
            journal=journal_code, article=article_id,
        )
        mechanism_state = None
    else:
        mechanism_state = {
            "level": validate_enum_field(
                mechanism, "level", MECHANISM_EVIDENCE_LEVELS,
                "evidenceAssessment.mechanismEvidence", report, journal_code, article_id,
            ),
            "totalEffectIdentification": validate_enum_field(
                mechanism, "totalEffectIdentification", TOTAL_EFFECT_IDENTIFICATION_STATUSES,
                "evidenceAssessment.mechanismEvidence", report, journal_code, article_id,
            ),
            "pathIdentification": validate_enum_field(
                mechanism, "pathIdentification", PATH_IDENTIFICATION_STATUSES,
                "evidenceAssessment.mechanismEvidence", report, journal_code, article_id,
            ),
            "alternativeMechanismHandling": validate_enum_field(
                mechanism, "alternativeMechanismHandling", ALTERNATIVE_MECHANISM_HANDLING_STATUSES,
                "evidenceAssessment.mechanismEvidence", report, journal_code, article_id,
            ),
        }
    return {
        "legacyCompatibility": False,
        "evidenceMode": mode,
        "evidenceModeTags": tuple(mode_tags),
        "activeModes": frozenset(
            ([mode] if mode is not None else []) + mode_tags
        ),
        "empiricalInferenceLevel": empirical_level,
        "normativeClaimStatus": normative_status,
        "mechanismEvidence": mechanism_state,
    }


def nonempty_string_list(value: Any) -> bool:
    return (
        isinstance(value, list) and bool(value)
        and all(isinstance(item, str) and filled(item) for item in value)
    )


def nonempty_located_text_list(value: Any, text_field: str) -> bool:
    """Return whether every item carries substantive text and locator evidence."""

    return (
        isinstance(value, list) and bool(value)
        and all(
            isinstance(item, dict)
            and filled(item.get(text_field))
            and isinstance(item.get("locators"), list)
            and bool(item.get("locators"))
            for item in value
        )
    )


def validate_controlled_code_list(
    value: Any, allowed: frozenset[str], label: str, report: GateReport,
    journal_code: str, article_id: str,
) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        report.gap(
            "controlled_code_list_missing",
            f"{label} must be a non-empty array",
            journal=journal_code, article=article_id,
        )
        return ()
    valid_codes: list[str] = []
    if any(not isinstance(item, str) or item not in allowed for item in value):
        report.gap(
            "controlled_code_invalid",
            f"{label} contains a value outside its controlled vocabulary",
            journal=journal_code, article=article_id,
        )
    else:
        valid_codes = list(value)
    if len(valid_codes) != len(set(valid_codes)):
        report.gap(
            "controlled_code_duplicate",
            f"{label} must not contain duplicate codes",
            journal=journal_code, article=article_id,
        )
    return tuple(valid_codes)


def validate_controlled_code(
    value: Any, allowed: frozenset[str], label: str, report: GateReport,
    journal_code: str, article_id: str,
) -> str | None:
    if not isinstance(value, str) or value not in allowed:
        report.gap(
            "controlled_code_invalid",
            f"{label} must use its controlled vocabulary",
            journal=journal_code, article=article_id,
        )
        return None
    return value


def validate_other_specified_detail(
    codes: Iterable[str], detail: Any, label: str, report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    if "other_specified" in set(codes):
        if not filled(detail):
            report.gap(
                "controlled_code_other_detail_missing",
                f"{label} must explain other_specified in original wording",
                journal=journal_code, article=article_id,
            )
    elif detail is not None:
        report.gap(
            "controlled_code_other_detail_unexpected",
            f"{label} must be null unless other_specified is selected",
            journal=journal_code, article=article_id,
        )


def validate_synthesis_protocol(
    card: Mapping[str, Any], active_modes: frozenset[str], context: LocatorContext,
    report: GateReport, journal_code: str, article_id: str,
) -> None:
    protocol = card.get("synthesisProtocol")
    if not isinstance(protocol, dict):
        report.gap(
            "synthesis_protocol_missing",
            "card 1.5 requires a synthesisProtocol object",
            journal=journal_code, article=article_id,
        )
        return
    synthesis_active = "evidence_synthesis" in active_modes
    expected_status = "coded" if synthesis_active else "not_applicable"
    if protocol.get("status") != expected_status:
        report.gap(
            "synthesis_protocol_status_mismatch",
            f"synthesisProtocol.status must be {expected_status} for the active evidence modes",
            journal=journal_code, article=article_id,
        )
    if not synthesis_active:
        inactive_scalar_fields = (
            "targetLiteraturePopulation", "searchStrategy", "searchCutoffDate",
            "analysisUnit", "deduplicationAndScreening", "includedStudyCount",
            "codingAndCleaning", "qualityAppraisal", "synthesisMethod",
        )
        inactive_list_fields = (
            "databasesAndOtherSources", "inclusionRules", "exclusionRules",
            "heterogeneityAndConflictingEvidence", "coverageLimits", "locators",
        )
        if (
            any(protocol.get(field_name) is not None for field_name in inactive_scalar_fields)
            or any(protocol.get(field_name) != [] for field_name in inactive_list_fields)
        ):
            report.gap(
                "synthesis_protocol_inactive_content",
                "synthesisProtocol must stay empty when evidence_synthesis is not active",
                journal=journal_code, article=article_id,
            )
        return
    require_filled_fields(
        protocol, "synthesisProtocol",
        (
            "targetLiteraturePopulation", "databasesAndOtherSources",
            "searchStrategy", "searchCutoffDate", "analysisUnit",
            "inclusionRules", "exclusionRules", "deduplicationAndScreening",
            "includedStudyCount", "codingAndCleaning", "qualityAppraisal",
            "synthesisMethod", "heterogeneityAndConflictingEvidence",
            "coverageLimits",
        ),
        report, journal_code, article_id,
    )
    for field_name in (
        "databasesAndOtherSources", "inclusionRules", "exclusionRules",
        "heterogeneityAndConflictingEvidence", "coverageLimits",
    ):
        if not nonempty_string_list(protocol.get(field_name)):
            report.gap(
                "synthesis_protocol_list_invalid",
                f"synthesisProtocol.{field_name} must contain non-placeholder strings",
                journal=journal_code, article=article_id,
            )
    require_locators(
        protocol.get("locators"), "synthesisProtocol", context,
        report, journal_code, article_id,
    )


def validate_evidence_consistency(
    card: Mapping[str, Any], state: Mapping[str, Any], report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    """Check cross-field claims only when the 1.5 assessment is usable."""

    if state.get("legacyCompatibility") is True:
        return
    mode = state.get("evidenceMode")
    active_modes = state.get("activeModes")
    empirical_level = state.get("empiricalInferenceLevel")
    normative_status = state.get("normativeClaimStatus")
    mechanism = state.get("mechanismEvidence")
    if (
        mode not in EVIDENCE_MODES
        or not isinstance(active_modes, frozenset)
        or empirical_level not in EMPIRICAL_INFERENCE_LEVELS
        or normative_status not in NORMATIVE_CLAIM_STATUSES
        or not isinstance(mechanism, dict)
        or any(value is None for value in mechanism.values())
    ):
        return

    if active_modes & EMPIRICAL_EVIDENCE_MODES and empirical_level == "none":
        report.gap(
            "empirical_mode_without_inference_level",
            "an empirical evidenceMode needs an empiricalInferenceLevel above none",
            journal=journal_code, article=article_id,
        )
    if (
        empirical_level != "none"
        and not active_modes & EMPIRICAL_INFERENCE_CAPABLE_MODES
    ):
        report.gap(
            "empirical_inference_without_capable_mode",
            "an empiricalInferenceLevel above none requires an empirical or evidence-synthesis mode",
            journal=journal_code, article=article_id,
        )
    if "normative_institutional" in active_modes and normative_status != "present":
        report.gap(
            "normative_mode_without_normative_claim",
            "normative_institutional requires normativeClaimStatus=present",
            journal=journal_code, article=article_id,
        )

    research = card.get("researchContract")
    claim_level = research.get("claimLevel") if isinstance(research, dict) else None
    if claim_level == "normativity" and normative_status != "present":
        report.gap(
            "legacy_claim_dimension_mismatch",
            "researchContract.claimLevel=normativity requires normativeClaimStatus=present",
            journal=journal_code, article=article_id,
        )
    elif claim_level in EMPIRICAL_INFERENCE_LEVELS - {"none"} and claim_level != empirical_level:
        report.gap(
            "legacy_claim_dimension_mismatch",
            "the legacy empirical claimLevel must match empiricalInferenceLevel",
            journal=journal_code, article=article_id,
        )

    normative_criteria = research.get("normativeCriteria") if isinstance(research, dict) else None
    if normative_status == "present" and not nonempty_string_list(normative_criteria):
        report.gap(
            "normative_criteria_missing",
            "normativeClaimStatus=present requires at least one stated normative criterion",
            journal=journal_code, article=article_id,
        )
    if normative_status == "none" and normative_criteria != []:
        report.gap(
            "normative_criteria_status_mismatch",
            "normativeCriteria must be [] when normativeClaimStatus=none",
            journal=journal_code, article=article_id,
        )

    mechanism_level = mechanism["level"]
    total_effect = mechanism["totalEffectIdentification"]
    path_identification = mechanism["pathIdentification"]
    alternatives = mechanism["alternativeMechanismHandling"]
    findings = card.get("findings")
    mechanism_trace = findings.get("mechanismTrace") if isinstance(findings, dict) else None
    interpretation = card.get("interpretation")
    competing = interpretation.get("strongestCompetingExplanations") if isinstance(interpretation, dict) else None
    responses = interpretation.get("articleResponsesToAlternatives") if isinstance(interpretation, dict) else None
    policy_chain = interpretation.get("policyChain") if isinstance(interpretation, dict) else None

    if policy_chain is not None and normative_status != "present":
        report.gap(
            "policy_chain_without_normative_claim",
            "a policy or governance argument requires normativeClaimStatus=present",
            journal=journal_code, article=article_id,
        )

    if mechanism_level == "none":
        if any(value != "not_applicable" for value in (path_identification, alternatives)):
            report.gap(
                "mechanism_none_status_mismatch",
                "mechanismEvidence.level=none requires not_applicable path and alternative-mechanism statuses; total-effect identification is assessed independently",
                journal=journal_code, article=article_id,
            )
        if mechanism_trace != []:
            report.gap(
                "mechanism_none_trace_mismatch",
                "findings.mechanismTrace must be [] when no mechanism evidence is claimed",
                journal=journal_code, article=article_id,
            )
    else:
        if not isinstance(mechanism_trace, list) or not mechanism_trace:
            report.gap(
                "mechanism_trace_required",
                "a mechanism evidence level above none requires a located mechanismTrace",
                journal=journal_code, article=article_id,
            )

    if empirical_level == "mechanism" and mechanism_level not in {
        "mechanism_explanation", "causal_mechanism",
    }:
        report.gap(
            "mechanism_inference_evidence_mismatch",
            "empiricalInferenceLevel=mechanism requires mechanism_explanation or causal_mechanism evidence",
            journal=journal_code, article=article_id,
        )
    if (
        empirical_level == "mechanism"
        and path_identification not in {"partially_identified", "identified"}
    ):
        report.gap(
            "mechanism_inference_path_unidentified",
            "empiricalInferenceLevel=mechanism requires at least partially identified path evidence",
            journal=journal_code, article=article_id,
        )
    if empirical_level == "causality" and total_effect != "identified":
        report.gap(
            "causal_inference_total_effect_unidentified",
            "empiricalInferenceLevel=causality requires identified total effect",
            journal=journal_code, article=article_id,
        )
    if total_effect == "identified" and empirical_level != "causality":
        report.gap(
            "identified_total_effect_claim_mismatch",
            "identified total effect requires empiricalInferenceLevel=causality",
            journal=journal_code, article=article_id,
        )
    method = card.get("method")
    if total_effect == "identified":
        operation_codes = method.get("analyticOperationCodes") if isinstance(method, dict) else None
        identification_assumptions = method.get("identificationAssumptions") if isinstance(method, dict) else None
        robustness = method.get("robustnessOrTriangulation") if isinstance(method, dict) else None
        if not isinstance(operation_codes, list) or "causal_identification" not in operation_codes:
            report.gap(
                "identified_total_effect_design_missing",
                "identified total effect requires causal_identification in method.analyticOperationCodes",
                journal=journal_code, article=article_id,
            )
        if not review_container_has_items(identification_assumptions):
            report.gap(
                "identified_total_effect_assumptions_missing",
                "identified total effect requires recorded identification assumptions",
                journal=journal_code, article=article_id,
            )
        if not review_container_has_items(robustness):
            report.gap(
                "identified_total_effect_robustness_missing",
                "identified total effect requires a recorded robustness or triangulation strategy from the article body",
                journal=journal_code, article=article_id,
            )
    if mechanism_level != "causal_mechanism" and path_identification == "identified":
        report.gap(
            "mechanism_path_level_mismatch",
            "identified path requires mechanismEvidence.level=causal_mechanism",
            journal=journal_code, article=article_id,
        )
    if mechanism_level == "theoretical_proposition":
        if path_identification != "not_identified":
            report.gap(
                "theoretical_mechanism_path_mismatch",
                "theoretical_proposition requires pathIdentification=not_identified because the proposed path has not been observed empirically",
                journal=journal_code, article=article_id,
            )
        if alternatives not in {"not_applicable", "not_addressed", "listed"}:
            report.gap(
                "theoretical_mechanism_alternatives_overstated",
                "theoretical_proposition cannot claim that competing mechanisms were empirically tested or distinguished",
                journal=journal_code, article=article_id,
            )
    if mechanism_level == "process_clue":
        if path_identification not in {
            "not_identified", "partially_identified",
        }:
            report.gap(
                "process_clue_path_mismatch",
                "process_clue requires an unconfirmed or partially identified path",
                journal=journal_code, article=article_id,
            )
        if alternatives == "distinguished":
            report.gap(
                "process_clue_alternatives_overstated",
                "process_clue cannot claim that the main competing mechanisms were distinguished",
                journal=journal_code, article=article_id,
            )
    if mechanism_level == "mechanism_explanation":
        if empirical_level not in {"mechanism", "causality"}:
            report.gap(
                "mechanism_explanation_claim_mismatch",
                "mechanism_explanation requires a mechanism or causality empirical inference level",
                journal=journal_code, article=article_id,
            )
        if path_identification != "partially_identified":
            report.gap(
                "mechanism_explanation_path_incomplete",
                "mechanism_explanation requires partially_identified path evidence; fully identified paths use causal_mechanism",
                journal=journal_code, article=article_id,
            )
        if not mechanism_trace_has_independent_locations(mechanism_trace):
            report.gap(
                "mechanism_explanation_trace_independence_missing",
                "mechanism_explanation requires at least two mechanism traces with distinct article-body locator signatures",
                journal=journal_code, article=article_id,
            )
        if alternatives not in {"partially_tested", "distinguished"}:
            report.gap(
                "mechanism_explanation_competing_test_missing",
                "mechanism_explanation requires article-body evidence that competing mechanisms were at least partially tested",
                journal=journal_code, article=article_id,
            )
    if mechanism_level == "causal_mechanism" and not (
        empirical_level in {"mechanism", "causality"}
        and path_identification == "identified"
        and alternatives == "distinguished"
    ):
        report.gap(
            "causal_mechanism_identification_incomplete",
            "causal_mechanism requires an identified path and distinguished alternatives; total-effect identification is assessed independently",
            journal=journal_code, article=article_id,
        )
    if (
        mechanism_level == "causal_mechanism"
        and not mechanism_trace_has_independent_locations(mechanism_trace)
    ):
        report.gap(
            "causal_mechanism_trace_independence_missing",
            "causal_mechanism requires at least two mechanism traces with distinct article-body locator signatures",
            journal=journal_code, article=article_id,
        )
    if alternatives in {"listed", "partially_tested", "distinguished"} and not review_container_has_items(competing):
        report.gap(
            "alternative_mechanisms_missing",
            "the stated alternative-mechanism status requires recorded competing explanations",
            journal=journal_code, article=article_id,
        )
    if alternatives in {"partially_tested", "distinguished"} and not review_container_has_items(responses):
        report.gap(
            "alternative_mechanism_response_missing",
            "tested or distinguished alternatives require recorded article responses",
            journal=journal_code, article=article_id,
        )


def validate_card_content(
    card: Mapping[str, Any], context: LocatorContext, report: GateReport,
    journal_code: str, article_id: str,
) -> None:
    evidence_state = validate_evidence_assessment(
        card, report, journal_code, article_id,
    )
    legacy_contract = evidence_state.get("legacyCompatibility") is True
    active_modes = evidence_state.get("activeModes")
    if not isinstance(active_modes, frozenset):
        active_modes = frozenset()
    empirical_level = evidence_state.get("empiricalInferenceLevel")
    requires_empirical_material_reporting = (
        not legacy_contract
        and bool(active_modes & EMPIRICAL_EVIDENCE_MODES)
    )

    research = card.get("researchContract")
    research_fields = [
        "jurisdiction", "timeBoundary", "spatialBoundary", "unitOfAnalysis", "claimLevel",
    ]
    if requires_empirical_material_reporting:
        research_fields.append("targetPopulation")
    require_filled_fields(
        research, "researchContract",
        research_fields,
        report, journal_code, article_id,
    )
    if isinstance(research, dict):
        if canonicalize_code("claimLevel", research.get("claimLevel")) is None:
            report.gap(
                "claim_level_invalid",
                "researchContract.claimLevel is outside the compatibility vocabulary",
                journal=journal_code, article=article_id,
            )
        require_located_entry(
            research.get("researchQuestion"), "researchContract.researchQuestion", ("paraphrase",),
            context, report, journal_code, article_id,
        )
        require_located_entry(
            research.get("researchObjectAndDefinition"), "researchContract.researchObjectAndDefinition", ("paraphrase",),
            context, report, journal_code, article_id,
        )

    concepts = card.get("conceptsAndTheory")
    if not isinstance(concepts, dict):
        report.gap("card_section_missing", "conceptsAndTheory must be an object", journal=journal_code, article=article_id)
    else:
        require_located_list(
            concepts.get("coreConcepts"), "conceptsAndTheory.coreConcepts",
            ("concept", "workingDefinition", "observableMeaning"), context,
            report, journal_code, article_id,
        )
        require_located_entry(
            concepts.get("theoreticalFramework"), "conceptsAndTheory.theoreticalFramework", ("paraphrase",),
            context, report, journal_code, article_id,
        )

    data = card.get("dataAndSelection")
    data_fields = ["sourceTypes"]
    if requires_empirical_material_reporting:
        data_fields.extend([
            "samplingFrame", "sampleSizeAndDenominator", "missingDataTreatment",
            "accessAndAuthorization", "ethicsAndConsent",
        ])
    require_filled_fields(
        data, "dataAndSelection",
        data_fields,
        report, journal_code, article_id,
    )
    if isinstance(data, dict) and requires_empirical_material_reporting:
        require_located_entry(
            data.get("dataGeneratingProcess"), "dataAndSelection.dataGeneratingProcess", ("paraphrase",),
            context, report, journal_code, article_id,
        )
    if isinstance(data, dict) and not legacy_contract:
        material_codes = validate_controlled_code_list(
            data.get("materialFamilyCodes"), MATERIAL_FAMILY_CODES,
            "dataAndSelection.materialFamilyCodes", report,
            journal_code, article_id,
        )
        validate_other_specified_detail(
            material_codes, data.get("materialFamilyOther"),
            "dataAndSelection.materialFamilyOther", report,
            journal_code, article_id,
        )
    if isinstance(data, dict):
        require_review_container(
            data.get("inclusionRules"), "dataAndSelection.inclusionRules",
            "rule", context, report, journal_code, article_id,
            allowed_origins=frozenset({"article_body"}),
        )
        require_review_container(
            data.get("exclusionRules"), "dataAndSelection.exclusionRules",
            "rule", context, report, journal_code, article_id,
            allowed_origins=frozenset({"article_body"}),
        )
        for field_name in (
            "measurementErrorRisks", "selectionBiasRisks",
            "sensitivePopulationRisks",
        ):
            require_review_container(
                data.get(field_name), f"dataAndSelection.{field_name}",
                "risk", context, report, journal_code, article_id,
            )

    if not legacy_contract:
        validate_synthesis_protocol(
            card, active_modes, context, report, journal_code, article_id,
        )

    method = card.get("method")
    method_fields = ["methodPrimary", "methodCanSupport", "methodCannotSupport"]
    if empirical_level == "causality":
        method_fields.append("comparisonOrCounterfactual")
    require_filled_fields(
        method, "method",
        method_fields,
        report, journal_code, article_id,
    )
    if isinstance(method, dict):
        require_located_list(
            method.get("designSteps"), "method.designSteps", ("step",), context,
            report, journal_code, article_id,
        )
        if not legacy_contract:
            operation_codes = validate_controlled_code_list(
                method.get("analyticOperationCodes"), ANALYTIC_OPERATION_CODES,
                "method.analyticOperationCodes", report,
                journal_code, article_id,
            )
            validate_other_specified_detail(
                operation_codes, method.get("analyticOperationOther"),
                "method.analyticOperationOther", report,
                journal_code, article_id,
            )
        require_review_container(
            method.get("identificationAssumptions"),
            "method.identificationAssumptions", "assumption", context,
            report, journal_code, article_id,
        )
        require_review_container(
            method.get("robustnessOrTriangulation"),
            "method.robustnessOrTriangulation", "strategy", context,
            report, journal_code, article_id,
            allowed_origins=frozenset({"article_body"}),
        )
        require_review_container(
            method.get("reportingOmissions"), "method.reportingOmissions",
            "omission", context, report, journal_code, article_id,
            allowed_origins=frozenset({"coder_assessment"}),
        )

    findings = card.get("findings")
    if not isinstance(findings, dict):
        report.gap("card_section_missing", "findings must be an object", journal=journal_code, article=article_id)
    else:
        require_located_list(
            findings.get("centralFindings"), "findings.centralFindings",
            ("claim", "evidenceType", "supportedClaimLevel", "confidenceNote"), context,
            report, journal_code, article_id,
        )
        require_located_list(
            findings.get("mechanismTrace"), "findings.mechanismTrace",
            ("actorOrCondition", "actionOrProcess", "intermediateTrace", "outcome"), context,
            report, journal_code, article_id, allow_empty=True,
        )
        require_review_container(
            findings.get("nullOrUnexpectedFindings"),
            "findings.nullOrUnexpectedFindings", "finding", context,
            report, journal_code, article_id,
        )
        require_review_container(
            findings.get("negativeCasesOrCounterexamples"),
            "findings.negativeCasesOrCounterexamples", "case", context,
            report, journal_code, article_id,
        )

    interpretation = card.get("interpretation")
    interpretation_fields = [
        "remainingUncertainty", "scopeConditions", "externalValidityLimits",
    ]
    require_filled_fields(
        interpretation, "interpretation",
        interpretation_fields,
        report, journal_code, article_id,
    )
    if isinstance(interpretation, dict):
        require_located_entry(
            interpretation.get("authorsInterpretation"), "interpretation.authorsInterpretation", ("paraphrase",),
            context, report, journal_code, article_id,
        )
        for field_name, text_field in (
            ("strongestCompetingExplanations", "explanation"),
            ("articleResponsesToAlternatives", "response"),
            ("remainingUncertainty", "uncertainty"),
            ("scopeConditions", "condition"),
            ("externalValidityLimits", "limit"),
        ):
            require_review_container(
                interpretation.get(field_name), f"interpretation.{field_name}",
                text_field, context, report, journal_code, article_id,
                allowed_origins=(
                    frozenset({"article_body"})
                    if field_name == "articleResponsesToAlternatives"
                    else (
                        frozenset({"coder_assessment"})
                        if field_name == "strongestCompetingExplanations"
                        else REVIEW_CONTAINER_ITEM_ORIGINS
                    )
                ),
            )
        policy = interpretation.get("policyChain")
        validate_policy_chain(
            policy, report, journal_code, article_id,
            allow_legacy=legacy_contract, context=context,
        )

    validate_evidence_consistency(
        card, evidence_state, report, journal_code, article_id,
    )

    argument = card.get("argumentMap")
    require_filled_fields(
        argument, "argumentMap", ("oneSentenceContribution", "logicChain"),
        report, journal_code, article_id,
    )
    if isinstance(argument, dict):
        validate_argument_function_fields(argument, report, journal_code, article_id)
        require_located_list(
            argument.get("sections"), "argumentMap.sections",
            ("sectionLabel", "sectionFunction", "localClaim", "evidenceRole"), context,
            report, journal_code, article_id,
        )
        require_review_container(
            argument.get("claimEvidenceGaps"), "argumentMap.claimEvidenceGaps",
            "gap", context, report, journal_code, article_id,
            allowed_origins=frozenset({"coder_assessment"}),
        )
        if not legacy_contract and isinstance(argument.get("sections"), list):
            for index, section in enumerate(argument["sections"], start=1):
                if not isinstance(section, dict):
                    continue
                section_code = validate_controlled_code(
                    section.get("sectionFunctionCode"), SECTION_FUNCTION_CODES,
                    f"argumentMap.sections[{index}].sectionFunctionCode", report,
                    journal_code, article_id,
                )
                validate_other_specified_detail(
                    (() if section_code is None else (section_code,)),
                    section.get("sectionFunctionOther"),
                    f"argumentMap.sections[{index}].sectionFunctionOther", report,
                    journal_code, article_id,
                )

    writing = card.get("writingActions")
    require_filled_fields(
        writing, "writingActions", ("toneCalibration", "paragraphFunctions"),
        report, journal_code, article_id,
    )
    if isinstance(writing, dict):
        require_located_list(
            writing.get("transferableHighLevelMoves"), "writingActions.transferableHighLevelMoves",
            ("move", "whyItWorks", "safeReuseInstruction"), context,
            report, journal_code, article_id,
        )
        if not legacy_contract and isinstance(writing.get("transferableHighLevelMoves"), list):
            for index, move in enumerate(writing["transferableHighLevelMoves"], start=1):
                if not isinstance(move, dict):
                    continue
                move_code = validate_controlled_code(
                    move.get("writingMoveCode"), WRITING_MOVE_CODES,
                    f"writingActions.transferableHighLevelMoves[{index}].writingMoveCode",
                    report, journal_code, article_id,
                )
                validate_other_specified_detail(
                    (() if move_code is None else (move_code,)),
                    move.get("writingMoveOther"),
                    f"writingActions.transferableHighLevelMoves[{index}].writingMoveOther",
                    report, journal_code, article_id,
                )
        if writing.get("fingerprintsStored") is not False:
            report.gap("author_fingerprint_stored", "writingActions.fingerprintsStored must be false", journal=journal_code, article=article_id)
        if writing.get("longQuotationsStored") is not False:
            report.gap("long_quotation_stored", "writingActions.longQuotationsStored must be false", journal=journal_code, article=article_id)

    checklist = card.get("qualityChecklist")
    if not isinstance(checklist, dict):
        report.gap("quality_checklist_missing", "qualityChecklist must be an object", journal=journal_code, article=article_id)
    else:
        for key in QUALITY_CHECKS:
            if checklist.get(key) is not True:
                report.gap("quality_check_failed", f"qualityChecklist.{key} must be true", journal=journal_code, article=article_id)
    if card.get("cardCompleted") is not True:
        report.gap("card_incomplete", "cardCompleted must be true", journal=journal_code, article=article_id)
    if card.get("exceptions") != []:
        report.gap("card_exceptions_unresolved", "card exceptions must be an empty list before aggregation", journal=journal_code, article=article_id)


def count_substantive_locator_bindings(value: Any) -> tuple[int, int]:
    """Count located analytic entries and their numeric source-unit locators."""

    entry_count = 0
    locator_count = 0
    if isinstance(value, dict):
        for locator_key in ("locators", "absenceBasisLocators"):
            locators = value.get(locator_key)
            if isinstance(locators, list) and locators:
                entry_count += 1
                locator_count += len(locators)
        for key, nested in value.items():
            if key not in {"locators", "absenceBasisLocators", "locatorReview"}:
                nested_entries, nested_locators = count_substantive_locator_bindings(nested)
                entry_count += nested_entries
                locator_count += nested_locators
    elif isinstance(value, list):
        for nested in value:
            nested_entries, nested_locators = count_substantive_locator_bindings(nested)
            entry_count += nested_entries
            locator_count += nested_locators
    return entry_count, locator_count


def validate_two_reading_passes(
    card: Mapping[str, Any], context: LocatorContext, report: GateReport,
    journal_code: str, article_id: str, article_body_sha256: str | None,
) -> str:
    reading = card.get("reading")
    if not isinstance(reading, dict):
        report.gap("reading_section_missing", "reading must be an object", journal=journal_code, article=article_id)
        return ""
    reader_id = str(reading.get("readerId") or "").strip()
    if not filled(reader_id):
        report.gap("reader_id_missing", "reading.readerId is empty or a placeholder", journal=journal_code, article=article_id)
    if reading.get("readingStatus") != "close_read":
        report.gap("card_not_close_read", "reading.readingStatus must be close_read", journal=journal_code, article=article_id)
    reading_started = parse_zoned_timestamp(reading.get("startedAt"))
    reading_completed = parse_zoned_timestamp(reading.get("completedAt"))
    if reading_started is None or reading_completed is None:
        report.gap("reading_timestamps_invalid", "reading timestamps must be ISO-8601 values with a timezone", journal=journal_code, article=article_id)
    coverage = reading.get("coveragePass")
    if not isinstance(coverage, dict):
        report.gap("coverage_pass_missing", "reading.coveragePass must be an object", journal=journal_code, article=article_id)
    else:
        coverage_started, coverage_completed = validate_pass_timing(
            coverage, "reading.coveragePass", report, journal_code, article_id,
        )
        for key in ("completed", "titleAndAbstractRead", "bodyRead", "conclusionRead"):
            if coverage.get(key) is not True:
                report.gap("coverage_pass_incomplete", f"reading.coveragePass.{key} must be true", journal=journal_code, article=article_id)
        for key in ("tablesAndFigures", "notes", "appendices"):
            if coverage.get(key) not in {"read", "not_applicable"}:
                report.gap("coverage_component_unreadable", f"reading.coveragePass.{key} must be read or not_applicable", journal=journal_code, article=article_id)
        validate_full_document_coverage(
            coverage.get("documentCoverage"), "reading.coveragePass", context,
            report, journal_code, article_id,
        )
        if coverage.get("missingOrUnreadableParts") != []:
            report.gap("coverage_has_unreadable_parts", "missingOrUnreadableParts must be empty for a complete full-text pass", journal=journal_code, article=article_id)
    analytic = reading.get("analyticPass")
    if not isinstance(analytic, dict):
        report.gap("analytic_pass_missing", "reading.analyticPass must be an object", journal=journal_code, article=article_id)
    else:
        analytic_started, analytic_completed = validate_pass_timing(
            analytic, "reading.analyticPass", report, journal_code, article_id,
        )
        if analytic.get("completed") is not True:
            report.gap("analytic_pass_incomplete", "reading.analyticPass.completed must be true", journal=journal_code, article=article_id)
        if analytic.get("analysisScope") != ANALYTIC_SCOPE:
            report.gap(
                "analytic_scope_invalid",
                f"reading.analyticPass.analysisScope must be {ANALYTIC_SCOPE}",
                journal=journal_code, article=article_id,
            )
        excluded_categories = analytic.get("excludedMaterialCategories")
        if not isinstance(excluded_categories, list):
            report.gap(
                "analytic_excluded_material_invalid",
                "reading.analyticPass.excludedMaterialCategories must be an array",
                journal=journal_code, article=article_id,
            )
        else:
            canonical_categories = [
                value for value in excluded_categories
                if isinstance(value, str) and value == value.strip().casefold()
            ]
            if len(canonical_categories) != len(excluded_categories):
                report.gap(
                    "analytic_excluded_material_invalid",
                    "excludedMaterialCategories must contain canonical lowercase values",
                    journal=journal_code, article=article_id,
                )
            if len(set(canonical_categories)) != len(canonical_categories):
                report.gap(
                    "analytic_excluded_material_duplicate",
                    "excludedMaterialCategories must not contain duplicate values",
                    journal=journal_code, article=article_id,
                )
            unknown_categories = set(canonical_categories) - ALLOWED_EXCLUDED_MATERIAL_CATEGORIES
            if unknown_categories:
                report.gap(
                    "analytic_excluded_material_unknown",
                    "excludedMaterialCategories contains an unsupported value",
                    journal=journal_code, article=article_id,
                )
            missing_categories = REQUIRED_EXCLUDED_MATERIAL_CATEGORIES - set(canonical_categories)
            if missing_categories:
                report.gap(
                    "analytic_excluded_material_incomplete",
                    "excludedMaterialCategories does not cover every required non-body category",
                    journal=journal_code, article=article_id,
                )
        if analytic.get("allSubstantiveNotesHaveLocators") is not True:
            report.gap("analytic_locators_incomplete", "allSubstantiveNotesHaveLocators must be true", journal=journal_code, article=article_id)
        if analytic.get("automaticSummaryUsedAsSubstitute") is not False:
            report.gap("automatic_summary_substituted", "automaticSummaryUsedAsSubstitute must be false", journal=journal_code, article=article_id)
        validate_article_body_coverage(
            analytic.get("articleBodyCoverage"), "reading.analyticPass", context,
            report, journal_code, article_id,
        )
        locator_review = analytic.get("locatorReview")
        expected_locator_review_keys = {
            "articleBodySha256", "locatedEntryCount", "locatorCount",
            "numericSourceUnitLocatorsChecked", "semanticAnchorsChecked",
            "reviewedBy", "reviewedAt",
        }
        if not isinstance(locator_review, dict) or set(locator_review) != expected_locator_review_keys:
            report.gap(
                "analytic_locator_review_missing",
                "analyticPass.locatorReview must use the complete 1.5 review shape",
                journal=journal_code, article=article_id,
            )
        else:
            located_entry_count, locator_count = count_substantive_locator_bindings(card)
            if locator_review.get("articleBodySha256") != article_body_sha256:
                report.gap(
                    "analytic_locator_review_body_hash_mismatch",
                    "locatorReview.articleBodySha256 must bind the verified final body",
                    journal=journal_code, article=article_id,
                )
            if locator_review.get("locatedEntryCount") != located_entry_count:
                report.gap(
                    "analytic_locator_review_entry_count_mismatch",
                    "locatorReview.locatedEntryCount does not match the card",
                    journal=journal_code, article=article_id,
                )
            if locator_review.get("locatorCount") != locator_count:
                report.gap(
                    "analytic_locator_review_locator_count_mismatch",
                    "locatorReview.locatorCount does not match the card",
                    journal=journal_code, article=article_id,
                )
            if locator_review.get("numericSourceUnitLocatorsChecked") is not True:
                report.gap(
                    "analytic_locator_numeric_review_incomplete",
                    "numericSourceUnitLocatorsChecked must be true",
                    journal=journal_code, article=article_id,
                )
            if locator_review.get("semanticAnchorsChecked") is not True:
                report.gap(
                    "analytic_locator_semantic_review_incomplete",
                    "semanticAnchorsChecked must be true",
                    journal=journal_code, article=article_id,
                )
            if not normalized_equal(locator_review.get("reviewedBy"), reader_id):
                report.gap(
                    "analytic_locator_reviewer_mismatch",
                    "locatorReview.reviewedBy must match reading.readerId",
                    journal=journal_code, article=article_id,
                )
            locator_reviewed_at = parse_zoned_timestamp(locator_review.get("reviewedAt"))
            if locator_reviewed_at is None:
                report.gap(
                    "analytic_locator_reviewed_at_invalid",
                    "locatorReview.reviewedAt must carry an ISO-8601 timezone",
                    journal=journal_code, article=article_id,
                )
            elif (
                analytic_started is not None and analytic_completed is not None
                and not analytic_started <= locator_reviewed_at <= analytic_completed
            ):
                report.gap(
                    "analytic_locator_reviewed_at_outside_pass",
                    "locatorReview.reviewedAt must fall inside the analytic pass",
                    journal=journal_code, article=article_id,
                )
    if isinstance(coverage, dict) and isinstance(analytic, dict):
        coverage_started = parse_zoned_timestamp(coverage.get("startedAt"))
        coverage_completed = parse_zoned_timestamp(coverage.get("completedAt"))
        analytic_started = parse_zoned_timestamp(analytic.get("startedAt"))
        analytic_completed = parse_zoned_timestamp(analytic.get("completedAt"))
        if all((coverage_started, coverage_completed, analytic_started, analytic_completed)):
            assert coverage_started and coverage_completed and analytic_started and analytic_completed
            if not (coverage_started < coverage_completed <= analytic_started < analytic_completed):
                report.gap("reading_pass_sequence_invalid", "coverage pass must finish before the analytic pass starts", journal=journal_code, article=article_id)
            if reading_started and reading_started > coverage_started:
                report.gap("reading_timestamp_bounds_invalid", "reading.startedAt must not be after the coverage pass start", journal=journal_code, article=article_id)
            if reading_completed and reading_completed < analytic_completed:
                report.gap("reading_timestamp_bounds_invalid", "reading.completedAt must not be before the analytic pass completion", journal=journal_code, article=article_id)
    return reader_id


def normalized_equal(left: Any, right: Any) -> bool:
    return filled(left) and filled(right) and normalize_token(str(left)) == normalize_token(str(right))


def canonicalize_code(field_name: str, value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    return candidate if candidate in CODE_VOCABULARIES[field_name] else None


def validate_coding_snapshot(
    snapshot: Any, label: str, report: GateReport, journal_code: str, article_id: str,
) -> tuple[str, dict[str, str] | None]:
    if not isinstance(snapshot, dict):
        report.gap("coding_snapshot_missing", f"{label} must be an object", journal=journal_code, article=article_id)
        return "", None
    coder_id = str(snapshot.get("coderId") or "").strip()
    if not filled(coder_id):
        report.gap("coding_snapshot_coder_missing", f"{label}.coderId is required", journal=journal_code, article=article_id)
    if not filled(snapshot.get("completedAt")):
        report.gap("coding_snapshot_timestamp_missing", f"{label}.completedAt is required", journal=journal_code, article=article_id)
    raw_codes = snapshot.get("codes")
    if not isinstance(raw_codes, dict):
        report.gap("coding_snapshot_codes_missing", f"{label}.codes must be an object", journal=journal_code, article=article_id)
        return coder_id, None
    codes: dict[str, str] = {}
    for field_name in INDEPENDENT_CODES:
        canonical = canonicalize_code(field_name, raw_codes.get(field_name))
        if canonical is None:
            report.gap("raw_code_invalid", f"{label}.codes.{field_name} is outside the controlled vocabulary", journal=journal_code, article=article_id)
        else:
            codes[field_name] = canonical
    return coder_id, codes if len(codes) == len(INDEPENDENT_CODES) else None


def final_review_codes(card: Mapping[str, Any], record: Mapping[str, Any]) -> dict[str, Any]:
    research = card.get("researchContract") if isinstance(card.get("researchContract"), dict) else {}
    argument = card.get("argumentMap") if isinstance(card.get("argumentMap"), dict) else {}
    method = card.get("method") if isinstance(card.get("method"), dict) else {}
    return {
        "eligibility": record.get("eligibilityStatus"),
        "argumentFunctionPrimary": argument.get("argumentFunctionPrimary"),
        "methodPrimary": method.get("methodPrimary"),
        "claimLevel": research.get("claimLevel"),
        "sourceCompleteness": "pass",
    }


def validate_independent_review(
    card: Mapping[str, Any], record: Mapping[str, Any], primary_reader: str,
    report: GateReport, journal_code: str, article_id: str,
) -> ReviewPair | None:
    review = card.get("review")
    if not isinstance(review, dict):
        report.gap("review_section_missing", "review must be an object", journal=journal_code, article=article_id)
        return None
    selected = review.get("selectedForSecondReview")
    record_status = str(record.get("secondReviewStatus") or "").strip().casefold()
    if selected is False:
        if review.get("agreementStatus") != "not_selected":
            report.gap("unselected_review_status_invalid", "unselected card must use agreementStatus=not_selected", journal=journal_code, article=article_id)
        if record_status != "not_selected":
            report.gap("record_second_review_mismatch", "record secondReviewStatus must be not_selected", journal=journal_code, article=article_id)
        return None
    if selected is not True:
        report.gap("second_review_selection_missing", "selectedForSecondReview must be an explicit boolean", journal=journal_code, article=article_id)
        return None

    before = len(report.diagnostics)
    primary_coder, primary_codes = validate_coding_snapshot(
        review.get("primaryCodingSnapshot"), "primaryCodingSnapshot",
        report, journal_code, article_id,
    )
    secondary_coder, independent_codes = validate_coding_snapshot(
        review.get("independentCoding"), "independentCoding",
        report, journal_code, article_id,
    )
    if filled(primary_coder) and not normalized_equal(primary_coder, primary_reader):
        report.gap("primary_coding_snapshot_coder_mismatch", "primary coding snapshot coder must match the primary reader", journal=journal_code, article=article_id)
    if filled(secondary_coder) and normalize_token(secondary_coder) == normalize_token(primary_reader):
        report.gap("second_review_not_independent", "second reviewer must differ from the primary reader", journal=journal_code, article=article_id)
    raw_disagreements = (
        [key for key in INDEPENDENT_CODES if primary_codes[key] != independent_codes[key]]
        if primary_codes is not None and independent_codes is not None else []
    )
    recorded_disagreements = review.get("disagreements")
    agreement = str(review.get("agreementStatus") or "").strip().casefold()
    ledger_fields: list[str] = []
    if not isinstance(recorded_disagreements, list):
        report.gap("review_disagreement_ledger_invalid", "disagreements must be a list", journal=journal_code, article=article_id)
        recorded_disagreements = []
    adjudicated = review.get("adjudicatedCoding")
    adjudicated_codes: dict[str, str] | None = None
    if raw_disagreements:
        if agreement != "reconciled":
            report.gap("review_not_reconciled", "cards with disagreements must use agreementStatus=reconciled", journal=journal_code, article=article_id)
        if not filled(review.get("reconciledBy")) or not filled(review.get("reconciledAt")):
            report.gap("review_reconciliation_missing", "reconciledBy and reconciledAt are required", journal=journal_code, article=article_id)
        if not isinstance(adjudicated, dict):
            report.gap("adjudicated_coding_missing", "reconciled review needs adjudicatedCoding", journal=journal_code, article=article_id)
        else:
            adjudicated_codes = {}
            for field_name in INDEPENDENT_CODES:
                canonical = canonicalize_code(field_name, adjudicated.get(field_name))
                if canonical is None:
                    report.gap("adjudicated_code_invalid", f"adjudicatedCoding.{field_name} is outside the controlled vocabulary", journal=journal_code, article=article_id)
                else:
                    adjudicated_codes[field_name] = canonical
            if len(adjudicated_codes) != len(INDEPENDENT_CODES):
                adjudicated_codes = None
        for item in recorded_disagreements:
            if not isinstance(item, dict):
                report.gap("review_disagreement_ledger_invalid", "each disagreement must be an object", journal=journal_code, article=article_id)
                continue
            field_name = item.get("field")
            if field_name not in INDEPENDENT_CODES or field_name in ledger_fields:
                report.gap("review_disagreement_ledger_invalid", "disagreement field is invalid or duplicated", journal=journal_code, article=article_id)
                continue
            ledger_fields.append(field_name)
            if primary_codes is not None and item.get("primaryValue") != primary_codes[field_name]:
                report.gap("review_disagreement_ledger_mismatch", "disagreement primaryValue does not match the raw snapshot", journal=journal_code, article=article_id)
            if independent_codes is not None and item.get("independentValue") != independent_codes[field_name]:
                report.gap("review_disagreement_ledger_mismatch", "disagreement independentValue does not match the raw snapshot", journal=journal_code, article=article_id)
            if adjudicated_codes is not None and item.get("adjudicatedValue") != adjudicated_codes[field_name]:
                report.gap("review_disagreement_ledger_mismatch", "disagreement adjudicatedValue does not match adjudicatedCoding", journal=journal_code, article=article_id)
            if not filled(item.get("rationale")):
                report.gap("review_disagreement_rationale_missing", "each disagreement needs a rationale", journal=journal_code, article=article_id)
        if set(ledger_fields) != set(raw_disagreements):
            report.gap("review_disagreement_ledger_mismatch", "disagreement ledger fields must exactly match raw coding differences", journal=journal_code, article=article_id)
    else:
        if agreement != "agreed":
            report.gap("review_agreement_incomplete", "matching raw codes must use agreementStatus=agreed", journal=journal_code, article=article_id)
        if recorded_disagreements:
            report.gap("review_disagreement_ledger_mismatch", "agreed raw codes require an empty disagreement ledger", journal=journal_code, article=article_id)
        if adjudicated is not None:
            report.gap("unexpected_adjudicated_coding", "agreed raw codes must not add adjudicatedCoding", journal=journal_code, article=article_id)

    final_codes = final_review_codes(card, record)
    expected_final = adjudicated_codes if raw_disagreements else primary_codes
    if expected_final is not None:
        for field_name in INDEPENDENT_CODES:
            if final_codes.get(field_name) != expected_final[field_name]:
                report.gap("adjudicated_code_mismatch", f"final {field_name} does not match the raw agreement/adjudication", journal=journal_code, article=article_id)
    if record_status not in SECOND_REVIEW_COMPLETE:
        report.gap("record_second_review_incomplete", "record secondReviewStatus must mark the review complete", journal=journal_code, article=article_id)
    if len(report.diagnostics) != before or primary_codes is None or independent_codes is None:
        return None
    return ReviewPair(primary=primary_codes, independent=independent_codes)


def compute_reliability(pairs: Sequence[ReviewPair], field_name: str) -> tuple[dict[str, Any], float | None]:
    n = len(pairs)
    primary_counts = Counter(pair.primary[field_name] for pair in pairs)
    independent_counts = Counter(pair.independent[field_name] for pair in pairs)
    cells = Counter((pair.primary[field_name], pair.independent[field_name]) for pair in pairs)
    agreements = sum(count for (left, right), count in cells.items() if left == right)
    observed = agreements / n if n else 0.0
    expected = (
        sum(primary_counts[label] * independent_counts[label] for label in set(primary_counts) | set(independent_counts)) / (n * n)
        if n else 0.0
    )
    kappa = None if not n or math.isclose(expected, 1.0, abs_tol=1e-12) else (observed - expected) / (1.0 - expected)
    contingency: dict[str, dict[str, int]] = {}
    for (primary_value, independent_value), count in sorted(cells.items()):
        contingency.setdefault(primary_value, {})[independent_value] = count
    return ({
        "n": n,
        "agreements": agreements,
        "agreementRate": round(observed, 6),
        "expectedAgreement": round(expected, 6),
        "cohensKappa": round(kappa, 6) if kappa is not None else None,
        "estimable": kappa is not None,
        "contingency": contingency,
    }, kappa)


def summarize_journal_reliability(
    pairs: Sequence[ReviewPair], agreement_target: float, kappa_target: float,
    report: GateReport, journal_code: str, selected_count: int,
) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    raw_agreements: list[float] = []
    raw_kappas: list[float] = []
    passed = True
    for field_name in CLASSIFICATION_RELIABILITY_FIELDS:
        summary, raw_kappa = compute_reliability(pairs, field_name)
        fields[field_name] = summary
        raw_agreement = summary["agreements"] / summary["n"] if summary["n"] else 0.0
        raw_agreements.append(raw_agreement)
        if raw_agreement + 1e-12 < agreement_target:
            passed = False
            report.gap("journal_classification_agreement_below_threshold", f"{field_name} raw agreement is below the declared threshold", journal=journal_code)
        if raw_kappa is None:
            passed = False
            report.gap("journal_kappa_not_estimable", f"{field_name} Cohen kappa is not estimable from the raw double coding", journal=journal_code)
        else:
            raw_kappas.append(raw_kappa)
            if raw_kappa + 1e-12 < kappa_target:
                passed = False
                report.gap("journal_kappa_below_threshold", f"{field_name} Cohen kappa is below the declared threshold", journal=journal_code)
    return {
        "selectedCount": selected_count,
        "validPairCount": len(pairs),
        "fields": fields,
        "minimumClassificationAgreement": round(min(raw_agreements), 6) if raw_agreements else None,
        "minimumCohensKappa": round(min(raw_kappas), 6) if len(raw_kappas) == len(CLASSIFICATION_RELIABILITY_FIELDS) else None,
        "thresholds": {
            "classificationAgreement": agreement_target,
            "cohensKappa": kappa_target,
        },
        "passed": passed,
    }


def count_completed_journals(journal_results: Mapping[str, Mapping[str, Any]]) -> int:
    """只统计经过派生计算且 complete 严格为真的期刊。"""
    return sum(1 for result in journal_results.values() if result.get("complete") is True)


def validate_card_schema(
    card_schema: Any, report: GateReport, journal_code: str, article_id: str,
) -> None:
    if card_schema != CARD_SCHEMA:
        code = (
            "card_schema_migration_required"
            if card_schema in LEGACY_CARD_SCHEMAS else "card_schema_mismatch"
        )
        report.gap(
            code,
            f"card schemaVersion must be {CARD_SCHEMA}; raw coding snapshots cannot be inferred",
            journal=journal_code, article=article_id,
        )


def validate_reading_card(
    record: Mapping[str, Any], article_id: str, journal_code: str,
    journal_segment_id: str, source_sha: str, observation: SourceTextObservation,
    cards_root: Path, max_card_bytes: int, report: GateReport,
) -> tuple[bool, ReviewPair | None, bool, str | None]:
    card_path, path_error = resolve_private_file(record.get("closeReadCardPath"), cards_root)
    if path_error:
        report.gap("close_read_card_path_invalid", path_error, journal=journal_code, article=article_id)
        return False, None, False, None
    assert card_path is not None
    if card_path.suffix.casefold() != ".json":
        report.gap("close_read_card_format_invalid", "closeReadCardPath must point to JSON", journal=journal_code, article=article_id)
        return False, None, False, str(card_path)
    if card_path.stat().st_size > max_card_bytes:
        report.gap("close_read_card_too_large", "card exceeds the anti-embedding size limit", journal=journal_code, article=article_id)
        return False, None, False, str(card_path)
    expected_card_sha = str(record.get("closeReadCardSha256") or "").strip().casefold()
    if not SHA256_RE.fullmatch(expected_card_sha):
        report.gap("close_read_card_hash_invalid", "closeReadCardSha256 must be a lowercase SHA-256", journal=journal_code, article=article_id)
    actual_card_sha = sha256_file(card_path)
    if expected_card_sha and expected_card_sha != actual_card_sha:
        report.gap("close_read_card_hash_mismatch", "close-read card hash does not match the manifest", journal=journal_code, article=article_id)
    try:
        card = load_json_object(card_path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        report.gap("close_read_card_json_invalid", f"card cannot be parsed: {type(exc).__name__}", journal=journal_code, article=article_id)
        return False, None, False, str(card_path)

    before = len(report.diagnostics)
    card_schema = card.get("schemaVersion")
    validate_card_schema(card_schema, report, journal_code, article_id)
    if card.get("protocolVersion") != PROTOCOL_VERSION:
        report.gap("card_protocol_mismatch", f"card protocolVersion must be {PROTOCOL_VERSION}", journal=journal_code, article=article_id)
    if card.get("articleId") != article_id:
        report.gap("card_article_mismatch", "card articleId does not match the record", journal=journal_code, article=article_id)
    if card.get("journalSegmentId") != journal_segment_id:
        report.gap("card_segment_mismatch", "card journalSegmentId does not match the record", journal=journal_code, article=article_id)
    for path in prohibited_card_paths(card):
        report.gap("card_embedded_text_key", f"card contains a prohibited source-text field: {path}", journal=journal_code, article=article_id)

    integrity = card.get("sourceIntegrity")
    if not isinstance(integrity, dict):
        report.gap("card_source_integrity_missing", "sourceIntegrity must be an object", journal=journal_code, article=article_id)
    else:
        for key in ("manifestSourceSha256", "fullTextSha256"):
            value = str(integrity.get(key) or "").strip().casefold()
            if value != source_sha:
                report.gap("card_source_hash_mismatch", f"sourceIntegrity.{key} must match record sha256", journal=journal_code, article=article_id)
        expected_integrity = {
            "pageCount": record.get("pageCount"),
            "bodyCharCount": observation.body_non_whitespace_chars,
            "sourceExtent": record.get("sourceExtent"),
            "documentCompleteness": record.get("documentCompleteness"),
            "articleBody": record.get("articleBody"),
            "textIntegrity": record.get("textIntegrity"),
            "titleQaStatus": record.get("titleQaStatus"),
            "bodyCompletenessStatus": record.get("bodyCompletenessStatus"),
            "ocrStatus": record.get("ocrStatus"),
            "supplementStatus": record.get("supplementStatus"),
        }
        for key, expected in expected_integrity.items():
            if integrity.get(key) != expected:
                report.gap("card_source_integrity_mismatch", f"sourceIntegrity.{key} does not match the record", journal=journal_code, article=article_id)

    context = LocatorContext(
        observation.source_format, observation.extent_count,
        observation.body_start_unit, observation.body_end_unit,
    )
    primary_reader = validate_two_reading_passes(
        card, context, report, journal_code, article_id,
        observation.article_body_sha256,
    )
    validate_acquisition_reading_timing(record, card, report, journal_code, article_id)
    if not normalized_equal(primary_reader, record.get("closeReadBy")):
        report.gap("primary_reader_mismatch", "reading.readerId must match record closeReadBy", journal=journal_code, article=article_id)
    validate_card_content(card, context, report, journal_code, article_id)
    argument_section = card.get("argumentMap")
    if (
        isinstance(argument_section, dict)
        and argument_section.get("argumentFunctionPrimary")
        != record.get("argumentFunctionPrimary")
    ):
        report.gap(
            "card_argument_record_mismatch",
            "card argumentFunctionPrimary must match the manifest record",
            journal=journal_code, article=article_id,
        )
    if (
        isinstance(argument_section, dict)
        and argument_section.get("argumentFunctionTags")
        != record.get("argumentFunctionTags")
    ):
        report.gap(
            "card_argument_tags_record_mismatch",
            "card argumentFunctionTags must exactly match the manifest record",
            journal=journal_code, article=article_id,
        )
    method_section = card.get("method")
    if isinstance(method_section, dict) and method_section.get("methodPrimary") != record.get("methodPrimary"):
        report.gap("card_method_record_mismatch", "card methodPrimary must match the manifest record", journal=journal_code, article=article_id)
    review_pair = validate_independent_review(card, record, primary_reader, report, journal_code, article_id)
    review = card.get("review")
    review_selected = isinstance(review, dict) and review.get("selectedForSecondReview") is True
    complete = len(report.diagnostics) == before
    return complete, review_pair, review_selected, str(card_path)


def validate_record_qa(
    record: Mapping[str, Any], report: GateReport, journal_code: str, article_id: str,
) -> None:
    if record.get("eligibilityStatus") != "included":
        report.gap("record_not_included", "eligibilityStatus must be included", journal=journal_code, article=article_id)
    if record.get("selectionStatus") != "selected":
        report.gap("record_not_selected", "selectionStatus must be selected", journal=journal_code, article=article_id)
    for key in ("articleType", "argumentFunctionPrimary", "crimeDomainPrimary", "methodPrimary", "selectionLayer"):
        if not filled(record.get(key)):
            report.gap("record_classification_missing", f"{key} is empty or a placeholder", journal=journal_code, article=article_id)
    for key in ("argumentFunctionPrimary", "methodPrimary"):
        if canonicalize_code(key, record.get(key)) is None:
            report.gap("record_classification_invalid", f"{key} is outside the controlled vocabulary", journal=journal_code, article=article_id)
    argument_tags = record.get("argumentFunctionTags")
    if not isinstance(argument_tags, list):
        report.gap(
            "record_argument_function_tags_invalid",
            "argumentFunctionTags must be an array (use [] when there are no secondary functions)",
            journal=journal_code, article=article_id,
        )
    elif any(not isinstance(tag, str) or not filled(tag) or not normalize_token(tag) for tag in argument_tags):
        report.gap(
            "record_argument_function_tags_invalid",
            "argumentFunctionTags may contain only non-placeholder strings",
            journal=journal_code, article=article_id,
        )
    else:
        normalized_argument_tags = [normalize_token(tag) for tag in argument_tags]
        if len(normalized_argument_tags) != len(set(normalized_argument_tags)):
            report.gap(
                "record_argument_function_tags_duplicate",
                "argumentFunctionTags must be unique after normalization",
                journal=journal_code, article=article_id,
            )
        canonical_argument_tags = [
            canonicalize_code("argumentFunctionPrimary", tag) for tag in argument_tags
        ]
        if any(tag is None for tag in canonical_argument_tags):
            report.gap(
                "record_argument_function_tag_invalid",
                "every argumentFunctionTags item must use the same six-value controlled vocabulary as argumentFunctionPrimary",
                journal=journal_code, article=article_id,
            )
        else:
            canonical_argument_primary = canonicalize_code(
                "argumentFunctionPrimary", record.get("argumentFunctionPrimary")
            )
            if canonical_argument_primary is not None and canonical_argument_primary in canonical_argument_tags:
                report.gap(
                    "record_argument_function_primary_repeated_as_tag",
                    "argumentFunctionPrimary cannot also appear in argumentFunctionTags",
                    journal=journal_code, article=article_id,
                )
    if record.get("classificationEvidenceLevel") != "close_read":
        report.gap(
            "classification_not_close_read",
            "classificationEvidenceLevel must be close_read after the two axes are finalized from the close-read card",
            journal=journal_code, article=article_id,
        )
    checks = record.get("duplicateChecks")
    if not isinstance(checks, dict) or not checks or any(value != "pass" for value in checks.values()):
        report.gap("duplicate_checks_incomplete", "all duplicateChecks values must be pass", journal=journal_code, article=article_id)
    for key in ("titleQaStatus", "bodyCompletenessStatus", "firstMiddleLastCheck"):
        if record.get(key) != "pass":
            report.gap("full_text_qa_incomplete", f"{key} must be pass", journal=journal_code, article=article_id)
    if not filled(record.get("ocrStatus")):
        report.gap("ocr_status_missing", "ocrStatus must be populated", journal=journal_code, article=article_id)
    supplement_required = record.get("supplementRequired")
    supplement_status = record.get("supplementStatus")
    if not isinstance(supplement_required, bool):
        report.gap("supplement_requirement_missing", "supplementRequired must be boolean", journal=journal_code, article=article_id)
    elif supplement_required and supplement_status not in {"verified", "complete", "not_available_documented"}:
        report.gap("supplement_incomplete", "required supplement is not verified or documented unavailable", journal=journal_code, article=article_id)
    elif not supplement_required and supplement_status != "not_applicable":
        report.gap("supplement_status_invalid", "non-required supplement must use not_applicable", journal=journal_code, article=article_id)
    if record.get("publicAggregationAllowed") is not True:
        report.gap("public_aggregation_not_allowed", "publicAggregationAllowed must be true", journal=journal_code, article=article_id)
    if record.get("rawTextRedistributionAllowed") is not False:
        report.gap("raw_text_rights_unsafe", "rawTextRedistributionAllowed must be explicitly false", journal=journal_code, article=article_id)
    if record.get("exceptions") != []:
        report.gap("record_exceptions_unresolved", "record exceptions must be empty", journal=journal_code, article=article_id)


def validate_acquisition_binding(
    record: Mapping[str, Any], manifest_root: Path, source_sha: str,
    report: GateReport, journal_code: str, article_id: str,
) -> None:
    """Bind a full-text record to an exact acquisition-ledger observation."""

    binding = record.get("acquisitionBinding")
    if not isinstance(binding, dict):
        report.gap("acquisition_binding_missing", "acquisitionBinding is required by manifest 1.5", journal=journal_code, article=article_id)
        return
    ledger_path_raw = binding.get("ledgerPath")
    if not isinstance(ledger_path_raw, str) or not filled(ledger_path_raw):
        report.gap("acquisition_ledger_path_invalid", "acquisitionBinding.ledgerPath is required", journal=journal_code, article=article_id)
        return
    supplied = Path(ledger_path_raw)
    candidate = supplied if supplied.is_absolute() else manifest_root / supplied
    corpus_root = manifest_root.parent.resolve()
    try:
        ledger_path = candidate.resolve(strict=True)
    except OSError:
        report.gap("acquisition_ledger_path_invalid", "bound acquisition ledger does not exist", journal=journal_code, article=article_id)
        return
    if ledger_path.is_symlink() or not ledger_path.is_file() or not path_is_within(corpus_root, ledger_path):
        report.gap("acquisition_ledger_path_invalid", "bound acquisition ledger must be a regular file inside the private corpus root", journal=journal_code, article=article_id)
        return
    expected_ledger_sha = str(binding.get("ledgerSha256") or "").strip().casefold()
    if not SHA256_RE.fullmatch(expected_ledger_sha) or sha256_file(ledger_path) != expected_ledger_sha:
        report.gap("acquisition_ledger_hash_mismatch", "bound acquisition ledger SHA-256 is missing or stale", journal=journal_code, article=article_id)
        return
    try:
        ledger = load_json_object(ledger_path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        report.gap("acquisition_ledger_invalid", "bound acquisition ledger cannot be parsed", journal=journal_code, article=article_id)
        return
    if ledger.get("schemaVersion") != ACQUISITION_LEDGER_SCHEMA:
        report.gap(
            "acquisition_ledger_schema_mismatch",
            f"bound acquisition ledger schemaVersion must be {ACQUISITION_LEDGER_SCHEMA}",
            journal=journal_code, article=article_id,
        )
    if ledger.get("protocolVersion") != PROTOCOL_VERSION:
        report.gap(
            "acquisition_ledger_protocol_mismatch",
            f"bound acquisition ledger protocolVersion must be {PROTOCOL_VERSION}",
            journal=journal_code, article=article_id,
        )
    if ledger.get("reportType") != "lawful_fulltext_acquisition_ledger":
        report.gap(
            "acquisition_ledger_type_mismatch",
            "bound acquisition ledger reportType is invalid",
            journal=journal_code, article=article_id,
        )
    items = ledger.get("items")
    matching = [item for item in items if isinstance(item, dict) and item.get("articleId") == article_id] if isinstance(items, list) else []
    if len(matching) != 1:
        report.gap("acquisition_record_not_unique", "acquisition ledger must contain exactly one matching articleId", journal=journal_code, article=article_id)
        return
    item = matching[0]
    source_class = binding.get("sourceClass")
    outcome = binding.get("outcome")
    checks = item.get("sourceChecks")
    if not isinstance(source_class, str) or not filled(source_class) or not isinstance(outcome, str) or not filled(outcome):
        report.gap("acquisition_source_observation_missing", "sourceClass and outcome must be populated", journal=journal_code, article=article_id)
    elif not isinstance(checks, list) or not any(
        isinstance(check, dict)
        and check.get("sourceClass") == source_class
        and check.get("fullTextOutcome") == outcome
        for check in checks
    ):
        report.gap("acquisition_source_observation_mismatch", "bound sourceClass/outcome is not present in the acquisition record", journal=journal_code, article=article_id)
    acquired = item.get("acquiredFile")
    acquired_sha = acquired.get("sha256") if isinstance(acquired, dict) else None
    if item.get("status") != "acquired" or outcome != "true_fulltext" or acquired_sha != source_sha or binding.get("sourceSha256") != source_sha:
        report.gap("acquisition_fulltext_binding_mismatch", "ledger outcome and acquired SHA must bind this exact true-fulltext source", journal=journal_code, article=article_id)


def validate_selection_bindings(
    manifest: Mapping[str, Any], manifest_root: Path,
    records: Sequence[Any], journal_targets: Mapping[str, int],
    journal_segments: Mapping[str, str], primary_window: Mapping[str, Any] | None,
    report: GateReport,
) -> tuple[int, set[str]]:
    """Bind every final journal sample to private, replayable selection artifacts."""

    bindings = manifest.get("selectionBindings")
    if not isinstance(bindings, list):
        report.gap("selection_bindings_missing", "selectionBindings must be a per-journal list")
        return 0, set()
    if len(bindings) != len(journal_targets):
        report.gap(
            "selection_binding_count_mismatch",
            f"selectionBindings has {len(bindings)} entries; expected {len(journal_targets)}",
        )

    seen_codes: set[str] = set()
    seen_paths: set[Path] = set()
    verified_codes: set[str] = set()
    manifest_records: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        if isinstance(record, Mapping):
            code = str(record.get("journalCode") or "").strip()
            if code in journal_targets:
                manifest_records[code].append(record)

    def article_ids(value: Any, target: int) -> list[str] | None:
        if (
            not isinstance(value, list)
            or len(value) != target
            or any(not isinstance(item, str) or not filled(item) for item in value)
            or len(set(value)) != target
        ):
            return None
        return list(value)

    for position, binding in enumerate(bindings, start=1):
        binding_start = len(report.diagnostics)
        if not isinstance(binding, Mapping):
            report.gap("selection_binding_invalid", f"selectionBindings[{position}] must be an object")
            continue
        journal_code = str(binding.get("journalCode") or "").strip()
        if journal_code not in journal_targets:
            report.gap("selection_binding_journal_unknown", "binding journalCode is not registered")
            continue
        if journal_code in seen_codes:
            report.gap("selection_binding_duplicate", "journal has more than one selection binding", journal=journal_code)
            verified_codes.discard(journal_code)
            continue
        seen_codes.add(journal_code)
        if binding.get("journalSegmentId") != journal_segments[journal_code]:
            report.gap("selection_binding_segment_mismatch", "binding journalSegmentId does not match the roster", journal=journal_code)

        resolved: dict[str, Path] = {}
        actual_hashes: dict[str, str] = {}
        for kind, path_key, hash_key in (
            ("candidate_frame", "candidateFramePath", "candidateFrameSha256"),
            ("selection_report", "selectionReportPath", "selectionReportSha256"),
        ):
            path, path_error = resolve_private_relative_json(binding.get(path_key), manifest_root)
            if path_error:
                report.gap(f"{kind}_path_invalid", path_error, journal=journal_code)
                continue
            assert path is not None
            if path in seen_paths:
                report.gap("selection_artifact_path_reused", "selection artifact path is reused", journal=journal_code)
                continue
            seen_paths.add(path)
            resolved[kind] = path
            declared_hash = str(binding.get(hash_key) or "").strip().casefold()
            if not SHA256_RE.fullmatch(declared_hash):
                report.gap(f"{kind}_hash_invalid", f"{hash_key} must be a lowercase SHA-256", journal=journal_code)
                continue
            actual_hash = sha256_file(path)
            actual_hashes[kind] = actual_hash
            if actual_hash != declared_hash:
                report.gap(f"{kind}_hash_mismatch", f"{hash_key} does not match the private artifact", journal=journal_code)

        if len(resolved) == 2 and resolved["candidate_frame"] == resolved["selection_report"]:
            report.gap("selection_artifact_paths_identical", "candidate frame and selection report must be different files", journal=journal_code)

        target = journal_targets[journal_code]
        bound_ids = article_ids(binding.get("selectedArticleIds"), target)
        if bound_ids is None:
            report.gap(
                "selection_binding_ids_invalid",
                f"selectedArticleIds must contain exactly {target} unique populated IDs",
                journal=journal_code,
            )
        selection_id = str(binding.get("selectionId") or "").strip().casefold()
        if not SHA256_RE.fullmatch(selection_id):
            report.gap("selection_id_invalid", "selectionId must be a lowercase SHA-256", journal=journal_code)

        candidate_payload: dict[str, Any] | None = None
        selection_payload: dict[str, Any] | None = None
        if "candidate_frame" in resolved and "candidate_frame" in actual_hashes:
            try:
                candidate_payload = load_json_object(resolved["candidate_frame"])
            except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
                report.gap("candidate_frame_json_invalid", "candidate frame is not a valid JSON object", journal=journal_code)
        if "selection_report" in resolved and "selection_report" in actual_hashes:
            try:
                selection_payload = load_json_object(resolved["selection_report"])
            except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
                report.gap("selection_report_json_invalid", "selection report is not a valid JSON object", journal=journal_code)

        report_ids: list[str] | None = None
        report_records_by_id: dict[str, Mapping[str, Any]] = {}
        if selection_payload is not None:
            if selection_payload.get("schemaVersion") != deterministic_selector.OUTPUT_SCHEMA:
                report.gap("selection_report_schema_mismatch", f"selection report schemaVersion must be {deterministic_selector.OUTPUT_SCHEMA}", journal=journal_code)
            if selection_payload.get("protocolVersion") != PROTOCOL_VERSION:
                report.gap("selection_report_protocol_mismatch", "selection report protocolVersion does not match", journal=journal_code)
            if selection_payload.get("selectionStatus") != "complete" or selection_payload.get("formalSelectionAllowed") is not True:
                report.gap("selection_report_not_formal", "selection report must be complete and formally allowed", journal=journal_code)
            if selection_payload.get("candidateFrameSha256") != actual_hashes.get("candidate_frame"):
                report.gap("selection_report_candidate_hash_mismatch", "selection report is not bound to the candidate frame bytes", journal=journal_code)
            if selection_payload.get("selectionId") != selection_id:
                report.gap("selection_report_id_mismatch", "selection report selectionId does not match the manifest binding", journal=journal_code)
            selection_journal = selection_payload.get("journal")
            if not isinstance(selection_journal, Mapping) or (
                selection_journal.get("journalCode") != journal_code
                or selection_journal.get("journalSegmentId") != journal_segments[journal_code]
            ):
                report.gap("selection_report_journal_mismatch", "selection report journal identity does not match the binding", journal=journal_code)
            selection_window = selection_payload.get("primaryWindow")
            if not isinstance(selection_window, Mapping) or not isinstance(primary_window, Mapping) or any(
                selection_window.get(key) != primary_window.get(key)
                for key in ("start", "end", "completePublicationYears")
            ):
                report.gap("selection_report_window_mismatch", "selection report primary window does not match the manifest", journal=journal_code)
            if selection_payload.get("selectedCount") != target:
                report.gap("selection_report_count_mismatch", f"selection report selectedCount must be {target}", journal=journal_code)
            report_ids = article_ids(selection_payload.get("selectedArticleIds"), target)
            if report_ids is None:
                report.gap("selection_report_ids_invalid", f"selection report must contain exactly {target} unique selectedArticleIds", journal=journal_code)
            selected_records = selection_payload.get("selectedRecords")
            if not isinstance(selected_records, list) or len(selected_records) != target:
                report.gap("selection_report_records_invalid", f"selection report selectedRecords must contain exactly {target} entries", journal=journal_code)
            else:
                record_ids: list[str] = []
                records_valid = True
                for selected in selected_records:
                    if not isinstance(selected, Mapping):
                        records_valid = False
                        continue
                    selected_id = selected.get("articleId")
                    if not isinstance(selected_id, str) or not filled(selected_id) or selected_id in report_records_by_id:
                        records_valid = False
                        continue
                    record_ids.append(selected_id)
                    report_records_by_id[selected_id] = selected
                if not records_valid or record_ids != report_ids:
                    report.gap("selection_report_record_ids_mismatch", "selectedRecords must match ordered selectedArticleIds exactly", journal=journal_code)

        replay_payload: dict[str, Any] | None = None
        if candidate_payload is not None and "candidate_frame" in actual_hashes:
            try:
                replay_payload, replay_status = deterministic_selector.select_sample(
                    candidate_payload,
                    actual_hashes["candidate_frame"],
                    deterministic_selector.DEFAULT_MAX_SEARCH_NODES,
                )
            except (KeyError, TypeError, ValueError):
                replay_payload, replay_status = None, 2
            if replay_payload is None or replay_status != 0 or replay_payload.get("formalSelectionAllowed") is not True:
                report.gap("selection_replay_failed", "candidate frame cannot reproduce a complete formal selection", journal=journal_code)
            elif selection_payload is not None:
                if replay_payload.get("selectionId") != selection_payload.get("selectionId"):
                    report.gap("selection_replay_id_mismatch", "replayed selectionId differs from the stored report", journal=journal_code)
                if replay_payload.get("selectedArticleIds") != report_ids:
                    report.gap("selection_replay_ids_mismatch", "replayed selectedArticleIds differ from the stored report", journal=journal_code)
                replay_records = replay_payload.get("selectedRecords")
                stored_records = selection_payload.get("selectedRecords")
                replay_projection = [
                    (item.get("articleId"), item.get("selectionLayer"), item.get("randomRank"), item.get("year"), item.get("issueKey"))
                    for item in replay_records
                ] if isinstance(replay_records, list) else None
                stored_projection = [
                    (item.get("articleId"), item.get("selectionLayer"), item.get("randomRank"), item.get("year"), item.get("issueKey"))
                    for item in stored_records if isinstance(item, Mapping)
                ] if isinstance(stored_records, list) else None
                if replay_projection != stored_projection:
                    report.gap("selection_replay_records_mismatch", "stored selection metadata differs from deterministic replay", journal=journal_code)

        if bound_ids is not None and report_ids is not None and bound_ids != report_ids:
            report.gap("selection_binding_report_ids_mismatch", "manifest binding IDs differ from the selection report", journal=journal_code)
        final_records = manifest_records[journal_code]
        final_ids = [str(item.get("articleId") or "").strip() for item in final_records]
        if bound_ids is not None and (len(final_ids) != target or set(final_ids) != set(bound_ids)):
            report.gap("selection_manifest_ids_mismatch", "final manifest article IDs differ from the bound deterministic selection", journal=journal_code)
        if report_records_by_id:
            seed = ""
            if selection_payload is not None and isinstance(selection_payload.get("randomization"), Mapping):
                seed = str(selection_payload["randomization"].get("seed") or "")
            for final_record in final_records:
                article_id = str(final_record.get("articleId") or "").strip()
                selected = report_records_by_id.get(article_id)
                if selected is None:
                    continue
                if (
                    final_record.get("selectionLayer") != selected.get("selectionLayer")
                    or final_record.get("randomRank") != selected.get("randomRank")
                    or final_record.get("randomSeed") != seed
                    or normalize_title(str(final_record.get("title") or ""))
                    != normalize_title(str(selected.get("title") or ""))
                ):
                    report.gap("selection_manifest_metadata_mismatch", "final manifest selection metadata differs from the bound report", journal=journal_code, article=article_id)

        if len(report.diagnostics) == binding_start:
            verified_codes.add(journal_code)

    missing_codes = set(journal_targets) - seen_codes
    if missing_codes:
        report.gap("selection_binding_journal_missing", f"{len(missing_codes)} registered journals lack a selection binding")
    return len(verified_codes), verified_codes


def parse_iso_date_exact(value: Any) -> date | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def validate_primary_window(
    primary_window: Any, target_per_journal: int, report: GateReport,
) -> tuple[list[int], date | None, date | None]:
    if not isinstance(primary_window, dict):
        report.gap("primary_window_missing", "primaryWindow must be an object")
        return [], None, None
    start = parse_iso_date_exact(primary_window.get("start"))
    end = parse_iso_date_exact(primary_window.get("end"))
    if start is None:
        report.gap("primary_window_date_invalid", "primaryWindow.start must be an exact YYYY-MM-DD date")
    if end is None:
        report.gap("primary_window_date_invalid", "primaryWindow.end must be an exact YYYY-MM-DD date")
    full_year_window = (
        start is not None and end is not None
        and start <= end and start.month == 1 and start.day == 1
        and end.month == 12 and end.day == 31
        and end.year - start.year == COMPLETE_PUBLICATION_YEAR_COUNT - 1
    )
    if start is not None and end is not None and not full_year_window:
        report.gap(
            "primary_window_not_full_years",
            f"primaryWindow must span exactly {COMPLETE_PUBLICATION_YEAR_COUNT} complete calendar years",
        )
    raw_years = primary_window.get("completePublicationYears")
    years_are_integers = (
        isinstance(raw_years, list)
        and len(raw_years) == COMPLETE_PUBLICATION_YEAR_COUNT
        and all(isinstance(year, int) and not isinstance(year, bool) and 1900 <= year <= 2200 for year in raw_years)
    )
    if not years_are_integers:
        report.gap(
            "primary_window_years_invalid",
            f"completePublicationYears must contain exactly {COMPLETE_PUBLICATION_YEAR_COUNT} integer years",
        )
        years: list[int] = []
    else:
        years = list(raw_years)
        consecutive = years == list(range(years[0], years[0] + COMPLETE_PUBLICATION_YEAR_COUNT))
        if not consecutive:
            report.gap(
                "primary_window_years_nonconsecutive",
                "completePublicationYears must be ordered, unique, and consecutive",
            )
        if start is not None and end is not None:
            expected_years = list(range(start.year, end.year + 1))
            if years != expected_years:
                report.gap(
                    "primary_window_years_mismatch",
                    "completePublicationYears must exactly match primaryWindow.start/end",
                )
    expected_window_settings = {
        "targetPerJournal": target_per_journal,
        "targetPerYear": TARGET_PER_YEAR,
        "representativePerYear": REPRESENTATIVE_PER_YEAR,
        "diversityPerYear": DIVERSITY_PER_YEAR,
    }
    for key, expected in expected_window_settings.items():
        if primary_window.get(key) != expected:
            report.gap("primary_window_protocol_mismatch", f"primaryWindow.{key} must be {expected}")
    return years if years_are_integers else [], start, end


def validate_corpus(
    manifest_path: Path, source_dir: Path, cards_dir: Path, *,
    scope: str,
    target_per_journal: int, second_review_rate: float,
    max_special_issue_share: float, max_single_issue_share: float,
    max_author_share: float, max_card_bytes: int, pdfinfo_timeout: int,
    pdftotext_timeout: int, max_extracted_bytes: int, max_html_bytes: int,
) -> dict[str, Any]:
    report = GateReport()
    manifest_path = manifest_path.resolve(strict=True)
    manifest_sha256 = sha256_file(manifest_path)
    source_root = source_dir.resolve(strict=True)
    cards_root = cards_dir.resolve(strict=True)
    if not source_root.is_dir() or not cards_root.is_dir():
        raise ValueError("--source-dir and --cards-dir must be directories")
    manifest = load_json_object(manifest_path)
    if scope not in ALLOWED_VALIDATION_SCOPES:
        raise ValueError(f"scope must be one of {sorted(ALLOWED_VALIDATION_SCOPES)}")
    if manifest.get("schemaVersion") != MANIFEST_SCHEMA:
        code = "manifest_schema_migration_required" if manifest.get("schemaVersion") in LEGACY_MANIFEST_SCHEMAS else "manifest_schema_mismatch"
        report.gap(code, f"schemaVersion must be {MANIFEST_SCHEMA}; legacy manifests cannot authorize formal aggregation")
    if manifest.get("protocolVersion") != PROTOCOL_VERSION:
        report.gap("manifest_protocol_mismatch", f"protocolVersion must be {PROTOCOL_VERSION}")
    if manifest.get("manifestType") != "private_fulltext_corpus":
        report.gap("manifest_type_invalid", "manifestType must be private_fulltext_corpus")
    if manifest.get("validationScope") != scope:
        report.gap("validation_scope_mismatch", "manifest validationScope must match --scope")

    primary_window = manifest.get("primaryWindow")
    complete_years, window_start, window_end = validate_primary_window(
        primary_window, target_per_journal, report,
    )

    hard_gates = manifest.get("hardGates")
    expected_hard_gates = {
        "expectedJournalCount": EXPECTED_CORPUS_JOURNAL_COUNT,
        "expectedRecordCount": EXPECTED_CORPUS_RECORD_COUNT,
        "completePublicationYearCount": COMPLETE_PUBLICATION_YEAR_COUNT,
        "minimumPageCount": MINIMUM_PAGE_COUNT,
        "minimumBodyCharCount": MINIMUM_BODY_CHAR_COUNT,
        "minimumHtmlBlockCount": MINIMUM_HTML_BLOCK_COUNT,
        "minimumZoneCharCount": MINIMUM_ZONE_CHAR_COUNT,
        "textIntegrityAlgorithm": TEXT_INTEGRITY_ALGORITHM,
        "classificationAgreementMinimum": CLASSIFICATION_AGREEMENT_MINIMUM,
        "cohensKappaMinimum": COHENS_KAPPA_MINIMUM,
        "maxPrimaryOrCorrespondingAuthorCount": MAX_PRIMARY_OR_CORRESPONDING_AUTHOR_COUNT,
        "maxFirstAuthorInstitutionCount": MAX_FIRST_AUTHOR_INSTITUTION_COUNT,
        "maxSpecialIssueCount": MAX_SPECIAL_ISSUE_COUNT,
        "maxYearIssueCount": MAX_YEAR_ISSUE_COUNT,
        "maxAccessReplacementCount": MAX_ACCESS_REPLACEMENT_COUNT,
        "representativePerJournal": REPRESENTATIVE_PER_JOURNAL,
        "diversityPerJournal": DIVERSITY_PER_JOURNAL,
    }
    if not isinstance(hard_gates, dict):
        report.gap("hard_gates_missing", "hardGates must be an object")
    else:
        for key, expected in expected_hard_gates.items():
            if hard_gates.get(key) != expected:
                report.gap("hard_gate_protocol_mismatch", f"hardGates.{key} must be {expected}")

    raw_journals = manifest.get("journals")
    if not isinstance(raw_journals, list) or not raw_journals:
        report.gap("journal_registry_missing", "journals must be a non-empty list")
    journal_payload = raw_journals if isinstance(raw_journals, list) else []
    journal_targets: dict[str, int] = {}
    journal_segments: dict[str, str] = {}
    journal_metadata: dict[str, Mapping[str, Any]] = {}
    journal_titles: set[str] = set()
    for position, journal in enumerate(journal_payload, start=1):
        if not isinstance(journal, dict):
            report.gap("journal_invalid", f"journals[{position}] must be an object")
            continue
        code = str(journal.get("journalCode") or "").strip()
        title = str(journal.get("canonicalTitle") or "").strip()
        segment = str(journal.get("journalSegmentId") or "").strip()
        raw_target = journal.get("targetCount", target_per_journal)
        if not filled(code) or not filled(title) or not filled(segment):
            report.gap("journal_identity_missing", f"journals[{position}] needs populated journalCode, canonicalTitle and journalSegmentId")
            continue
        segment_start = parse_iso_date_exact(journal.get("segmentStart"))
        raw_segment_end = journal.get("segmentEnd")
        segment_end = None if raw_segment_end is None else parse_iso_date_exact(raw_segment_end)
        if segment_start is None:
            report.gap("journal_segment_date_invalid", "segmentStart must be an exact YYYY-MM-DD date", journal=code)
        if raw_segment_end is not None and segment_end is None:
            report.gap("journal_segment_date_invalid", "segmentEnd must be null or an exact YYYY-MM-DD date", journal=code)
        if (
            window_start is not None and window_end is not None
            and (
                segment_start is None or segment_start > window_start
                or (raw_segment_end is not None and (segment_end is None or segment_end < window_end))
            )
        ):
            report.gap("journal_segment_does_not_cover_window", "journal segment does not cover the complete primary window", journal=code)
        title_key = normalize_title(title)
        if code in journal_targets:
            report.gap("journal_code_duplicate", "journalCode is duplicated", journal=code)
            continue
        if title_key in journal_titles:
            report.gap("journal_title_duplicate", "canonicalTitle is duplicated", journal=code)
            continue
        if not isinstance(raw_target, int) or isinstance(raw_target, bool) or raw_target != target_per_journal:
            report.gap("journal_target_invalid", f"targetCount must equal {target_per_journal}", journal=code)
            raw_target = target_per_journal
        journal_targets[code] = raw_target
        journal_segments[code] = segment
        journal_metadata[code] = journal
        journal_titles.add(title_key)

    if scope == FULL_CORPUS_SCOPE and len(journal_targets) != EXPECTED_CORPUS_JOURNAL_COUNT:
        report.gap(
            "corpus_journal_count_mismatch",
            f"full-corpus scope requires exactly {EXPECTED_CORPUS_JOURNAL_COUNT} registered journals",
        )
    if scope == JOURNAL_DIAGNOSTIC_SCOPE and len(journal_targets) != 1:
        report.gap(
            "diagnostic_journal_count_mismatch",
            "journal-diagnostic scope requires exactly one registered journal",
        )

    records = manifest.get("records")
    if not isinstance(records, list):
        report.gap("records_invalid", "records must be a list")
        records = []
    if scope == FULL_CORPUS_SCOPE and len(records) != EXPECTED_CORPUS_RECORD_COUNT:
        report.gap(
            "corpus_record_count_mismatch",
            f"full-corpus scope requires exactly {EXPECTED_CORPUS_RECORD_COUNT} records",
        )
    record_counts: Counter[str] = Counter()
    included_counts: Counter[str] = Counter()
    selected_counts: Counter[str] = Counter()
    aggregation_eligible_counts: Counter[str] = Counter()
    full_text_counts: Counter[str] = Counter()
    close_read_counts: Counter[str] = Counter()
    independent_counts: Counter[str] = Counter()
    second_review_selected_counts: Counter[str] = Counter()
    review_pairs: dict[str, list[ReviewPair]] = defaultdict(list)
    source_integrity_verified_counts: Counter[str] = Counter()
    source_format_counts: Counter[str] = Counter()
    special_counts: Counter[str] = Counter()
    representative_counts: Counter[str] = Counter()
    diversity_counts: Counter[str] = Counter()
    replacement_counts: Counter[str] = Counter()
    year_counts: dict[str, Counter[int]] = defaultdict(Counter)
    year_layer_counts: dict[str, dict[int, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    issue_counts: dict[str, Counter[str]] = defaultdict(Counter)
    primary_author_counts: dict[str, Counter[str]] = defaultdict(Counter)
    first_author_institution_counts: dict[str, Counter[str]] = defaultdict(Counter)
    seen_replacement_targets: dict[str, set[str]] = defaultdict(set)
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()
    seen_hashes: set[str] = set()
    seen_source_paths: set[str] = set()
    seen_card_paths: set[str] = set()

    for position, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            report.gap("record_invalid", f"records[{position}] must be an object")
            continue
        article_id = str(record.get("articleId") or "").strip()
        diagnostic_id = article_id if filled(article_id) else f"record-{position}"
        journal_code = str(record.get("journalCode") or "").strip()
        before = len(report.diagnostics)
        if not filled(article_id):
            report.gap("article_id_missing", "articleId is empty or a placeholder", journal=journal_code, article=diagnostic_id)
        elif article_id in seen_ids:
            report.gap("article_id_duplicate", "articleId is duplicated", journal=journal_code, article=diagnostic_id)
        else:
            seen_ids.add(article_id)
        if journal_code not in journal_targets:
            report.gap("journal_unregistered", "record journalCode is not registered", journal=journal_code, article=diagnostic_id)
        else:
            record_counts[journal_code] += 1
            expected_segment = journal_segments[journal_code]
            if record.get("journalSegmentId") != expected_segment:
                report.gap("record_segment_mismatch", "journalSegmentId does not match the roster", journal=journal_code, article=diagnostic_id)
        if record.get("discipline") != "criminology":
            report.gap("discipline_invalid", "discipline must be criminology", journal=journal_code, article=diagnostic_id)

        title = str(record.get("title") or "").strip()
        title_key = normalize_title(title)
        if not filled(title) or not title_key:
            report.gap("title_missing", "title is empty or a placeholder", journal=journal_code, article=diagnostic_id)
        elif title_key in seen_titles:
            report.gap("title_duplicate", "normalized title is duplicated", journal=journal_code, article=diagnostic_id)
        else:
            seen_titles.add(title_key)
        declared_normalized = str(record.get("normalizedTitle") or "").strip()
        if not filled(declared_normalized) or normalize_title(declared_normalized) != title_key:
            report.gap("normalized_title_mismatch", "normalizedTitle does not match title", journal=journal_code, article=diagnostic_id)

        authors = record.get("authors")
        normalized_authors: set[str] = set()
        if not isinstance(authors, list) or not authors or any(not isinstance(author, str) or not filled(author) for author in authors):
            report.gap("authors_invalid", "authors must be a non-empty populated list", journal=journal_code, article=diagnostic_id)
        else:
            normalized_authors = {normalize_token(author) for author in authors}
            if len(normalized_authors) != len(authors):
                report.gap("author_duplicate_within_record", "an author is duplicated within the record", journal=journal_code, article=diagnostic_id)

        primary_authors: set[str] = set()
        first_author = record.get("firstAuthor")
        if not isinstance(first_author, str) or not filled(first_author):
            report.gap("first_author_invalid", "firstAuthor must be populated", journal=journal_code, article=diagnostic_id)
        else:
            first_author_key = normalize_token(first_author)
            primary_authors.add(first_author_key)
            if normalized_authors and first_author_key not in normalized_authors:
                report.gap("first_author_not_listed", "firstAuthor must appear in authors", journal=journal_code, article=diagnostic_id)
        corresponding_author = record.get("correspondingAuthor")
        if corresponding_author is not None:
            if not isinstance(corresponding_author, str) or not filled(corresponding_author):
                report.gap("corresponding_author_invalid", "correspondingAuthor must be null or a populated author name", journal=journal_code, article=diagnostic_id)
            else:
                corresponding_author_key = normalize_token(corresponding_author)
                primary_authors.add(corresponding_author_key)
                if normalized_authors and corresponding_author_key not in normalized_authors:
                    report.gap("corresponding_author_not_listed", "correspondingAuthor must appear in authors", journal=journal_code, article=diagnostic_id)
        first_author_institution = record.get("firstAuthorInstitution")
        if not isinstance(first_author_institution, str) or not filled(first_author_institution):
            report.gap("first_author_institution_invalid", "firstAuthorInstitution must be populated", journal=journal_code, article=diagnostic_id)
            institution_key = ""
        else:
            institution_key = normalize_token(first_author_institution)

        year = record.get("year")
        issue = str(record.get("issue") or "").strip()
        valid_year_issue = (
            isinstance(year, int) and not isinstance(year, bool)
            and 1900 <= year <= 2200 and filled(issue)
        )
        if not valid_year_issue:
            report.gap("year_issue_invalid", "year and issue must be populated", journal=journal_code, article=diagnostic_id)
            issue_key = "unknown"
        else:
            issue_key = f"{year}:{normalize_token(issue)}"
            if complete_years and year not in complete_years:
                report.gap(
                    "record_year_outside_window",
                    "record year is not one of primaryWindow.completePublicationYears",
                    journal=journal_code, article=diagnostic_id,
                )
        print_date = parse_iso_date_exact(record.get("printDate"))
        if print_date is None:
            report.gap("record_print_date_invalid", "printDate must be an exact YYYY-MM-DD date", journal=journal_code, article=diagnostic_id)
        else:
            if isinstance(year, int) and not isinstance(year, bool) and print_date.year != year:
                report.gap("record_print_date_year_mismatch", "printDate year must equal record year", journal=journal_code, article=diagnostic_id)
            if window_start is not None and window_end is not None and not (window_start <= print_date <= window_end):
                report.gap("record_print_date_outside_window", "printDate falls outside the primary window", journal=journal_code, article=diagnostic_id)
        issue_type = str(record.get("issueType") or "").strip().casefold()
        if issue_type not in ALLOWED_ISSUE_TYPES:
            report.gap("issue_type_invalid", f"issueType must be one of {sorted(ALLOWED_ISSUE_TYPES)}", journal=journal_code, article=diagnostic_id)
        special = issue_type in {"special", "special_issue", "supplement"}
        if special and not filled(record.get("specialIssueId")):
            report.gap("special_issue_id_missing", "non-regular issue needs specialIssueId", journal=journal_code, article=diagnostic_id)

        selection_layer = str(record.get("selectionLayer") or "").strip().casefold()
        if selection_layer not in {"representative", "diversity"}:
            report.gap(
                "selection_layer_invalid",
                "selectionLayer must be representative or diversity",
                journal=journal_code, article=diagnostic_id,
            )

        replacement_for = record.get("replacementFor")
        replacement_reason = record.get("replacementReason")
        is_replacement = filled(replacement_for)
        if replacement_for is not None and not is_replacement:
            report.gap("replacement_reference_invalid", "replacementFor must be null or populated", journal=journal_code, article=diagnostic_id)
        if is_replacement:
            replacement_key = normalize_token(str(replacement_for))
            if replacement_key == normalize_token(diagnostic_id):
                report.gap("replacement_self_reference", "replacementFor cannot equal articleId", journal=journal_code, article=diagnostic_id)
            if replacement_key in seen_replacement_targets[journal_code]:
                report.gap("replacement_target_duplicate", "the same replacementFor target is used more than once", journal=journal_code, article=diagnostic_id)
            seen_replacement_targets[journal_code].add(replacement_key)
            if not filled(replacement_reason):
                report.gap("replacement_reason_missing", "replacement records need replacementReason", journal=journal_code, article=diagnostic_id)
        elif filled(replacement_reason):
            report.gap("replacement_reason_orphaned", "replacementReason requires replacementFor", journal=journal_code, article=diagnostic_id)

        if record.get("status") != "full_text_verified":
            report.gap("full_text_not_verified", "status must be full_text_verified", journal=journal_code, article=diagnostic_id)
        else:
            full_text_counts[journal_code] += 1
        if record.get("readingStatus") != "close_read":
            report.gap("record_not_close_read", "readingStatus must be close_read", journal=journal_code, article=diagnostic_id)
        else:
            close_read_counts[journal_code] += 1
        if not filled(record.get("closeReadBy")) or not filled(record.get("closeReadAt")):
            report.gap("close_read_provenance_missing", "closeReadBy and closeReadAt must be populated", journal=journal_code, article=diagnostic_id)
        validate_record_qa(record, report, journal_code, diagnostic_id)

        rights_status = str(record.get("rightsStatus") or "").strip().casefold()
        if record.get("lawfulAccess") is not True:
            report.gap("lawful_access_unconfirmed", "lawfulAccess must be true", journal=journal_code, article=diagnostic_id)
        if rights_status not in ALLOWED_RIGHTS_STATUSES:
            report.gap("rights_status_invalid", "rightsStatus is not an accepted lawful-access status", journal=journal_code, article=diagnostic_id)
        if not filled(record.get("accessBasis")):
            report.gap("access_basis_missing", "accessBasis is empty or a placeholder", journal=journal_code, article=diagnostic_id)
        source_url = str(record.get("sourceUrl") or "").strip()
        if not URL_RE.fullmatch(source_url) or not filled(source_url):
            report.gap("source_url_invalid", "sourceUrl must be a populated http(s) URL", journal=journal_code, article=diagnostic_id)

        source_check_start = len(report.diagnostics)
        expected_bytes = record.get("bytes")
        source_sha = str(record.get("sha256") or "").strip().casefold()
        validate_acquisition_binding(
            record, manifest_path.parent, source_sha, report, journal_code, diagnostic_id,
        )
        page_count = record.get("pageCount")
        body_char_count = record.get("bodyCharCount")
        declared_format = str(record.get("format") or "").strip().casefold()
        if not isinstance(expected_bytes, int) or isinstance(expected_bytes, bool) or expected_bytes <= 0:
            report.gap("bytes_invalid", "bytes must be a positive integer", journal=journal_code, article=diagnostic_id)
        if not SHA256_RE.fullmatch(source_sha):
            report.gap("source_hash_invalid", "sha256 must be a lowercase 64-character digest", journal=journal_code, article=diagnostic_id)
        elif source_sha in seen_hashes:
            report.gap("source_hash_duplicate", "source sha256 is duplicated", journal=journal_code, article=diagnostic_id)
        else:
            seen_hashes.add(source_sha)
        if declared_format == "pdf":
            if not isinstance(page_count, int) or isinstance(page_count, bool) or page_count <= 0:
                report.gap("page_count_invalid", "PDF pageCount must be a positive integer", journal=journal_code, article=diagnostic_id)
            elif page_count < MINIMUM_PAGE_COUNT:
                report.gap("page_count_below_minimum", f"PDF pageCount must be at least {MINIMUM_PAGE_COUNT}", journal=journal_code, article=diagnostic_id)
        if not isinstance(body_char_count, int) or isinstance(body_char_count, bool) or body_char_count <= 0:
            report.gap("body_char_count_invalid", "bodyCharCount must be a positive integer", journal=journal_code, article=diagnostic_id)
        elif body_char_count < MINIMUM_BODY_CHAR_COUNT:
            report.gap(
                "body_char_count_below_minimum",
                f"bodyCharCount must be at least {MINIMUM_BODY_CHAR_COUNT}",
                journal=journal_code, article=diagnostic_id,
            )

        observation: SourceTextObservation | None = None
        declared_text_integrity = record.get("textIntegrity")
        declared_page_note_review = (
            declared_text_integrity.get("pageNoteBoundaryReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        declared_body_boundary_review = (
            declared_text_integrity.get("articleBodyBoundaryReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        declared_semantic_body_review = (
            declared_text_integrity.get("semanticBodyReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        declared_source_line_order_review = (
            declared_text_integrity.get("sourceLineOrderReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        declared_pdf_text_extraction_review = (
            declared_text_integrity.get("pdfTextExtractionReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        declared_article_tail_boundary_review = (
            declared_text_integrity.get("articleTailBoundaryReview")
            if isinstance(declared_text_integrity, Mapping) else None
        )
        source, source_error = resolve_private_file(record.get("filePath"), source_root)
        if source_error:
            report.gap("source_path_invalid", source_error, journal=journal_code, article=diagnostic_id)
        else:
            assert source is not None
            source_key = str(source)
            if source_key in seen_source_paths:
                report.gap("source_path_duplicate", "source path is used by multiple records", journal=journal_code, article=diagnostic_id)
            seen_source_paths.add(source_key)
            if source.suffix.casefold() not in SUPPORTED_SUFFIXES:
                report.gap("source_format_unsupported", "full text must be PDF or HTML", journal=journal_code, article=diagnostic_id)
            actual_format = "pdf" if source.suffix.casefold() == ".pdf" else "html"
            if declared_format != actual_format:
                report.gap("source_format_mismatch", "format does not match file suffix", journal=journal_code, article=diagnostic_id)
            if isinstance(expected_bytes, int) and not isinstance(expected_bytes, bool) and source.stat().st_size != expected_bytes:
                report.gap("source_bytes_mismatch", "source bytes do not match the manifest", journal=journal_code, article=diagnostic_id)
            actual_sha = sha256_file(source)
            if SHA256_RE.fullmatch(source_sha) and actual_sha != source_sha:
                report.gap("source_hash_mismatch", "source sha256 does not match the file", journal=journal_code, article=diagnostic_id)
            try:
                if actual_format == "pdf":
                    observation = inspect_pdf_text_integrity(
                        source, title,
                        pdfinfo_timeout=pdfinfo_timeout,
                        pdftotext_timeout=pdftotext_timeout,
                        max_output_bytes=max_extracted_bytes,
                        article_body_boundary_review=declared_body_boundary_review,
                        page_note_boundary_review=declared_page_note_review,
                        semantic_body_review=declared_semantic_body_review,
                        source_line_order_review=declared_source_line_order_review,
                        pdf_text_extraction_review=declared_pdf_text_extraction_review,
                        article_tail_boundary_review=declared_article_tail_boundary_review,
                        source_sha256=actual_sha,
                    )
                else:
                    observation = inspect_html_text_integrity(
                        source, title, max_html_bytes=max_html_bytes,
                        article_body_boundary_review=declared_body_boundary_review,
                        page_note_boundary_review=declared_page_note_review,
                        semantic_body_review=declared_semantic_body_review,
                        source_line_order_review=declared_source_line_order_review,
                        pdf_text_extraction_review=declared_pdf_text_extraction_review,
                        article_tail_boundary_review=declared_article_tail_boundary_review,
                        source_sha256=actual_sha,
                    )
            except SourceInspectionError as exc:
                report.gap(exc.code, str(exc), journal=journal_code, article=diagnostic_id)
            else:
                validate_source_text_observation(
                    observation, record, report, journal_code, diagnostic_id,
                )
                source_format_counts[actual_format] += 1
                if len(report.diagnostics) == source_check_start:
                    source_integrity_verified_counts[journal_code] += 1

        card_complete = False
        review_pair: ReviewPair | None = None
        review_selected = False
        card_path: str | None = None
        if (
            journal_code in journal_targets and SHA256_RE.fullmatch(source_sha)
            and observation is not None
        ):
            card_complete, review_pair, review_selected, card_path = validate_reading_card(
                record, diagnostic_id, journal_code, journal_segments[journal_code],
                source_sha, observation, cards_root, max_card_bytes, report,
            )
        else:
            report.gap("card_binding_unavailable", "invalid source metadata prevents card binding", journal=journal_code, article=diagnostic_id)
        if card_path:
            if card_path in seen_card_paths:
                report.gap("card_path_duplicate", "close-read card path is used by multiple records", journal=journal_code, article=diagnostic_id)
            seen_card_paths.add(card_path)

        if journal_code in journal_targets:
            if record.get("eligibilityStatus") == "included":
                included_counts[journal_code] += 1
            if record.get("selectionStatus") == "selected":
                selected_counts[journal_code] += 1
            special_counts[journal_code] += int(special)
            if selection_layer == "representative":
                representative_counts[journal_code] += 1
            elif selection_layer == "diversity":
                diversity_counts[journal_code] += 1
            if is_replacement:
                replacement_counts[journal_code] += 1
            if valid_year_issue:
                assert isinstance(year, int)
                year_counts[journal_code][year] += 1
                year_layer_counts[journal_code][year][selection_layer] += 1
                issue_counts[journal_code][issue_key] += 1
            for author in primary_authors:
                primary_author_counts[journal_code][author] += 1
            if institution_key:
                first_author_institution_counts[journal_code][institution_key] += 1
        if review_selected and journal_code in journal_targets:
            second_review_selected_counts[journal_code] += 1
        if review_pair is not None and journal_code in journal_targets:
            review_pairs[journal_code].append(review_pair)
            if card_complete:
                independent_counts[journal_code] += 1
        if card_complete and len(report.diagnostics) == before and journal_code in journal_targets:
            aggregation_eligible_counts[journal_code] += 1

    selection_binding_verified_count, selection_binding_verified_codes = validate_selection_bindings(
        manifest,
        manifest_path.parent,
        records,
        journal_targets,
        journal_segments,
        primary_window if isinstance(primary_window, Mapping) else None,
        report,
    )

    corpus_qa = manifest.get("corpusQa")
    agreement_target = CLASSIFICATION_AGREEMENT_MINIMUM
    kappa_target = COHENS_KAPPA_MINIMUM
    if not isinstance(corpus_qa, dict):
        report.gap("corpus_qa_missing", "corpusQa must be an object")
    else:
        declared_agreement = corpus_qa.get("classificationAgreementTarget")
        if (
            not isinstance(declared_agreement, (int, float))
            or isinstance(declared_agreement, bool)
            or not math.isfinite(float(declared_agreement))
            or not CLASSIFICATION_AGREEMENT_MINIMUM <= float(declared_agreement) <= 1.0
        ):
            report.gap("corpus_qa_agreement_target_invalid", f"classificationAgreementTarget must be between {CLASSIFICATION_AGREEMENT_MINIMUM:.2f} and 1")
        else:
            agreement_target = float(declared_agreement)
        declared_kappa = corpus_qa.get("cohensKappaTarget")
        if (
            not isinstance(declared_kappa, (int, float))
            or isinstance(declared_kappa, bool)
            or not math.isfinite(float(declared_kappa))
            or not COHENS_KAPPA_MINIMUM <= float(declared_kappa) <= 1.0
        ):
            report.gap("corpus_qa_kappa_target_invalid", f"cohensKappaTarget must be between {COHENS_KAPPA_MINIMUM:.2f} and 1")
        else:
            kappa_target = float(declared_kappa)

    journal_results: dict[str, dict[str, Any]] = {}
    total_target = 0
    for code, target in journal_targets.items():
        total_target += target
        count = record_counts.get(code, 0)
        included = included_counts.get(code, 0)
        selected = selected_counts.get(code, 0)
        aggregation_eligible = aggregation_eligible_counts.get(code, 0)
        independent = independent_counts.get(code, 0)
        selected_for_review = second_review_selected_counts.get(code, 0)
        required_independent = math.ceil(target * second_review_rate)
        denominator = count or 1
        special_count = special_counts.get(code, 0)
        largest_issue_count = max(issue_counts.get(code, Counter()).values(), default=0)
        largest_author_count = max(primary_author_counts.get(code, Counter()).values(), default=0)
        largest_institution_count = max(first_author_institution_counts.get(code, Counter()).values(), default=0)
        special_share = special_count / denominator
        issue_share = largest_issue_count / denominator
        author_share = largest_author_count / denominator
        special_cap = min(MAX_SPECIAL_ISSUE_COUNT, math.floor(target * max_special_issue_share + 1e-12))
        issue_cap = min(MAX_YEAR_ISSUE_COUNT, math.floor(target * max_single_issue_share + 1e-12))
        author_cap = min(MAX_PRIMARY_OR_CORRESPONDING_AUTHOR_COUNT, math.floor(target * max_author_share + 1e-12))
        if count != target:
            report.gap("journal_record_count_mismatch", f"journal has {count} records; exact target is {target}", journal=code)
        if included != target:
            report.gap("journal_included_count_mismatch", f"journal has {included} included records; exact target is {target}", journal=code)
        if selected != target:
            report.gap("journal_selected_count_mismatch", f"journal has {selected} selected records; exact target is {target}", journal=code)
        if aggregation_eligible != target:
            report.gap("journal_eligible_count_mismatch", f"journal has {aggregation_eligible} aggregation-eligible records; exact target is {target}", journal=code)
        if source_integrity_verified_counts.get(code, 0) != target:
            report.gap("journal_source_integrity_shortfall", f"journal has {source_integrity_verified_counts.get(code, 0)} ephemerally verified sources; exact target is {target}", journal=code)
        if independent < required_independent:
            report.gap("journal_second_review_shortfall", f"journal has {independent} independent complete reviews; needs {required_independent}", journal=code)
        reliability = summarize_journal_reliability(
            review_pairs.get(code, []), agreement_target, kappa_target,
            report, code, selected_for_review,
        )
        if special_count > special_cap:
            report.gap("journal_special_issue_concentration", f"journal has {special_count} special/supplement records; maximum is {special_cap}", journal=code)
        if largest_issue_count > issue_cap:
            report.gap("journal_single_issue_concentration", f"one year/issue contains {largest_issue_count} records; maximum is {issue_cap}", journal=code)
        if largest_author_count > author_cap:
            report.gap("journal_author_concentration", f"one first/corresponding author occurs in {largest_author_count} records; maximum is {author_cap}", journal=code)
        if largest_institution_count > MAX_FIRST_AUTHOR_INSTITUTION_COUNT:
            report.gap(
                "journal_first_author_institution_concentration",
                f"one first-author institution occurs in {largest_institution_count} records; maximum is {MAX_FIRST_AUTHOR_INSTITUTION_COUNT}",
                journal=code,
            )
        replacement_count = replacement_counts.get(code, 0)
        if replacement_count > MAX_ACCESS_REPLACEMENT_COUNT:
            report.gap(
                "journal_replacement_concentration",
                f"journal has {replacement_count} access replacements; maximum is {MAX_ACCESS_REPLACEMENT_COUNT}",
                journal=code,
            )

        representative_count = representative_counts.get(code, 0)
        diversity_count = diversity_counts.get(code, 0)
        if representative_count != REPRESENTATIVE_PER_JOURNAL or diversity_count != DIVERSITY_PER_JOURNAL:
            report.gap(
                "journal_selection_layer_mismatch",
                f"journal must contain exactly {REPRESENTATIVE_PER_JOURNAL} representative and {DIVERSITY_PER_JOURNAL} diversity records; found {representative_count}+{diversity_count}",
                journal=code,
            )
        year_distribution_ok = True
        for year in complete_years:
            year_count = year_counts.get(code, Counter()).get(year, 0)
            if year_count != TARGET_PER_YEAR:
                year_distribution_ok = False
                report.gap(
                    "journal_year_count_mismatch",
                    f"publication year {year} has {year_count} records; exact target is {TARGET_PER_YEAR}",
                    journal=code,
                )
            layers = year_layer_counts.get(code, {}).get(year, Counter())
            representative_year = layers.get("representative", 0)
            diversity_year = layers.get("diversity", 0)
            if representative_year != REPRESENTATIVE_PER_YEAR or diversity_year != DIVERSITY_PER_YEAR:
                year_distribution_ok = False
                report.gap(
                    "journal_year_layer_mismatch",
                    f"publication year {year} must contain {REPRESENTATIVE_PER_YEAR} representative and {DIVERSITY_PER_YEAR} diversity records; found {representative_year}+{diversity_year}",
                    journal=code,
                )

        roster = journal_metadata[code]
        expected_summary = {
            "eligibleCount": included,
            "selectedCount": selected,
            "fullTextVerifiedCount": full_text_counts.get(code, 0),
            "closeReadCount": close_read_counts.get(code, 0),
            "representativeCount": representative_count,
            "diversityCount": diversity_count,
            "accessReplacementCount": replacement_count,
            "specialIssueCount": special_count,
        }
        roster_summary_ok = True
        for key, expected in expected_summary.items():
            if roster.get(key) != expected:
                roster_summary_ok = False
                report.gap("journal_summary_mismatch", f"{key} must equal computed count {expected}", journal=code)
        roster_status_ok = roster.get("status") in {"complete", "ready", "verified"}
        if not roster_status_ok:
            report.gap("journal_status_incomplete", "journal status must be complete/ready/verified", journal=code)
        access_bias_ok = roster.get("accessBiased") is False
        if not access_bias_ok:
            report.gap("journal_access_bias_unresolved", "accessBiased must be false", journal=code)
        balance_exceptions_ok = roster.get("balanceExceptions") == []
        if not balance_exceptions_ok:
            report.gap("journal_balance_exceptions", "balanceExceptions must be empty for formal aggregation", journal=code)
        journal_complete = all((
            count == target,
            included == target,
            selected == target,
            full_text_counts.get(code, 0) == target,
            close_read_counts.get(code, 0) == target,
            aggregation_eligible == target,
            source_integrity_verified_counts.get(code, 0) == target,
            independent >= required_independent,
            reliability.get("passed") is True,
            special_count <= special_cap,
            largest_issue_count <= issue_cap,
            largest_author_count <= author_cap,
            largest_institution_count <= MAX_FIRST_AUTHOR_INSTITUTION_COUNT,
            replacement_count <= MAX_ACCESS_REPLACEMENT_COUNT,
            representative_count == REPRESENTATIVE_PER_JOURNAL,
            diversity_count == DIVERSITY_PER_JOURNAL,
            year_distribution_ok,
            roster_summary_ok,
            roster_status_ok,
            access_bias_ok,
            balance_exceptions_ok,
            code in selection_binding_verified_codes,
        ))
        journal_results[code] = {
            "complete": journal_complete,
            "targetCount": target,
            "recordCount": count,
            "includedCount": included,
            "selectedCount": selected,
            "fullTextVerifiedCount": full_text_counts.get(code, 0),
            "closeReadCount": close_read_counts.get(code, 0),
            "aggregationEligibleCount": aggregation_eligible,
            "independentCompleteReviewCount": independent,
            "independentCompleteReviewRequired": required_independent,
            "sourceIntegrityVerifiedCount": source_integrity_verified_counts.get(code, 0),
            "semanticPurityVerifiedCount": source_integrity_verified_counts.get(code, 0),
            "selectionBindingVerified": code in selection_binding_verified_codes,
            "doubleCoding": reliability,
            "representativeCount": representative_count,
            "diversityCount": diversity_count,
            "accessReplacementCount": replacement_count,
            "specialIssueCount": special_count,
            "largestYearIssueCount": largest_issue_count,
            "largestPrimaryOrCorrespondingAuthorCount": largest_author_count,
            "largestFirstAuthorInstitutionCount": largest_institution_count,
            "specialIssueShare": round(special_share, 4),
            "largestYearIssueShare": round(issue_share, 4),
            "largestPrimaryOrCorrespondingAuthorShare": round(author_share, 4),
        }

    completed_journal_count = count_completed_journals(journal_results)
    if isinstance(corpus_qa, dict):
        expected_qa = {
            "expectedJournals": len(journal_targets),
            "journalsComplete": completed_journal_count,
            "expectedArticlesPerJournal": target_per_journal,
            "fullTextVerifiedTotal": sum(full_text_counts.values()),
            "closeReadTotal": sum(close_read_counts.values()),
        }
        for key, expected in expected_qa.items():
            if corpus_qa.get(key) != expected:
                report.gap("corpus_qa_count_mismatch", f"corpusQa.{key} must equal {expected}")
        if not isinstance(corpus_qa.get("doubleReviewRateTarget"), (int, float)) or corpus_qa.get("doubleReviewRateTarget") < second_review_rate:
            report.gap("corpus_qa_review_target_low", f"doubleReviewRateTarget must be at least {second_review_rate:.2f}")
        if corpus_qa.get("privacyAudit") not in {"pass", "passed", "complete"}:
            report.gap("privacy_audit_incomplete", "corpusQa.privacyAudit must be pass/passed/complete")
        if corpus_qa.get("releaseGate") not in {"ready", "open", "pass", "passed"}:
            report.gap("declared_release_gate_closed", "corpusQa.releaseGate must be ready/open/pass/passed")

    passed = not report.diagnostics
    formal_aggregation_allowed = passed and scope == FULL_CORPUS_SCOPE
    return {
        "schemaVersion": GATE_REPORT_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "artifact": "close_read_corpus_gate_report",
        "status": "passed" if passed else "provisional",
        "validationScope": scope,
        "validationPassed": passed,
        "formalAggregationAllowed": formal_aggregation_allowed,
        "manifestName": manifest_path.name,
        "manifestSha256": manifest_sha256,
        "journalCount": len(journal_targets),
        "recordCount": len(records),
        "targetRecordCount": total_target,
        "expectedFullCorpusJournalCount": EXPECTED_CORPUS_JOURNAL_COUNT,
        "expectedFullCorpusRecordCount": EXPECTED_CORPUS_RECORD_COUNT,
        "selectionBindingVerifiedCount": selection_binding_verified_count,
        "sourceIntegritySummary": {
            "ephemerallyInspectedCount": sum(source_format_counts.values()),
            "verifiedCount": sum(source_integrity_verified_counts.values()),
            "semanticPurityVerifiedCount": sum(source_integrity_verified_counts.values()),
            "formatCounts": dict(sorted(source_format_counts.items())),
            "algorithmVersion": TEXT_INTEGRITY_ALGORITHM,
        },
        "journalResults": journal_results,
        "diagnosticCount": len(report.diagnostics),
        "diagnostics": report.diagnostics,
        "warningCount": len(report.warnings),
        "warnings": report.warnings,
        "privacy": {
            "articleTextEphemerallyProcessed": True,
            "articleTextPersisted": False,
            "reportContainsArticleText": False,
            "reportContainsTitlesAuthorsPathsOrExcerpts": False,
            "sourceIntegrityCheckedByStreamingHash": True,
            "sourceIntegrityCheckedByEphemeralExtraction": True,
        },
    }


def atomic_write_private_json(path: Path, payload: Mapping[str, Any]) -> None:
    if path.is_symlink():
        raise ValueError("--output must not be a symlink")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        temporary.unlink(missing_ok=True)
        raise


def fill_placeholders(value: Any, replacement: str = "synthetic") -> Any:
    if isinstance(value, dict):
        return {key: fill_placeholders(item, replacement) for key, item in value.items()}
    if isinstance(value, list):
        return [fill_placeholders(item, replacement) for item in value]
    if isinstance(value, str) and PLACEHOLDER_RE.fullmatch(value):
        return replacement
    return value


def set_synthetic_html_locators(value: Any, body_start: int, body_end: int) -> None:
    """Give every located self-test note a machine-checkable HTML block range."""

    if isinstance(value, dict):
        for key, nested in value.items():
            if key == "locators":
                value[key] = [{"block": body_start, "blockEnd": body_end}]
            elif (
                key == "synthesisProtocol"
                and isinstance(nested, dict)
                and nested.get("status") == "not_applicable"
            ):
                continue
            else:
                set_synthetic_html_locators(nested, body_start, body_end)
    elif isinstance(value, list):
        for nested in value:
            set_synthetic_html_locators(nested, body_start, body_end)


def canonical_assets() -> tuple[Path, Path]:
    assets = Path(__file__).resolve().parent.parent / "assets"
    return assets / "criminology-corpus-manifest-template.json", assets / "close-read-card-template.json"


def observation_integrity_payload(observation: SourceTextObservation) -> dict[str, Any]:
    reviewed_units = {
        source_unit for source_unit, _ in observation.page_note_boundary_review.boundaries
    }
    affected_units = set(observation.page_note_units)
    manual_units = sorted(affected_units & reviewed_units)
    automatic_units = sorted(affected_units - reviewed_units)
    if observation.segmentation_status != "pass":
        processing_status = (
            "manual_boundary_review_required"
            if observation.segmentation_reason_code == "page_note_boundary_ambiguous"
            else "not_evaluated_due_to_segmentation_failure"
        )
    elif automatic_units and manual_units:
        processing_status = "automatic_and_manual_exclusion_applied"
    elif automatic_units:
        processing_status = "automatic_exclusion_applied"
    elif manual_units:
        processing_status = "manual_exclusion_applied"
    elif observation.page_note_boundary_review.keep_source_units:
        processing_status = "reviewed_keep_applied"
    else:
        processing_status = "no_exclusion_boundary_detected"
    payload = {
        "algorithmVersion": observation.algorithm_version,
        "documentNonWhitespaceChars": observation.document_non_whitespace_chars,
        "bodyNonWhitespaceChars": observation.body_non_whitespace_chars,
        "segmentationStatus": observation.segmentation_status,
        "segmentationReasonCode": observation.segmentation_reason_code,
        "titleMatchStatus": "pass" if observation.title_match else "fail",
        "openingStatus": "pass" if observation.opening_complete else "fail",
        "middleStatus": "pass" if observation.middle_complete else "fail",
        "endingStatus": "pass" if observation.ending_complete else "fail",
        "conclusionOrTerminalStatus": "pass" if observation.conclusion_or_terminal_complete else "fail",
        "referencesOrTailStatus": "pass" if observation.references_or_tail_complete else "fail",
        "articleBodyBoundaryReview": observation.article_body_boundary_review.as_payload(),
        "articleBodyStartProcessing": {
            "status": (
                (
                    "manual_boundary_review_required"
                    if observation.segmentation_reason_code
                    == "possible_unnumbered_body_before_first_heading"
                    else "not_evaluated_due_to_segmentation_failure"
                )
                if observation.segmentation_status != "pass"
                else (
                    "reviewed_start_used"
                    if observation.manual_body_start_boundary_used
                    else "automatic_start_used"
                )
            ),
            "sourceUnit": observation.body_start_unit,
            "firstIncludedLineIndex": observation.body_start_line_index,
            "manualBoundaryUsed": observation.manual_body_start_boundary_used,
        },
        "pageNoteBoundaryReview": observation.page_note_boundary_review.as_payload(),
        "pageNoteProcessing": {
            "status": processing_status,
            "pageNotesExcluded": observation.page_notes_excluded,
            "pageNoteUnits": sorted(observation.page_note_units),
            "automaticPageNoteUnits": automatic_units,
            "manualPageNoteUnits": manual_units,
            "reviewedKeepSourceUnits": list(
                observation.page_note_boundary_review.keep_source_units
            ),
            "manualPageNoteBoundariesUsed": observation.manual_page_note_boundaries_used,
        },
        "semanticBodyReview": observation.semantic_body_review.as_payload(),
        "semanticPurityStatus": observation.semantic_purity_status,
        "semanticExclusionSummary": {
            "rangeCount": len(observation.manual_semantic_exclusions),
            "excludedLineCount": observation.semantic_excluded_line_count,
            "excludedVisibleCharCount": observation.semantic_excluded_visible_chars,
        },
        "articleBodySha256": observation.article_body_sha256,
    }
    if observation.source_line_order_review is not None:
        payload["sourceLineOrderReview"] = observation.source_line_order_review.as_payload()
    if observation.tail_boundary_fallback is not None:
        payload["tailBoundaryFallback"] = {
            "sourceUnit": observation.tail_boundary_fallback[0],
            "firstExcludedLineIndex": observation.tail_boundary_fallback[1],
        }
    if observation.pdf_text_extraction_review is not None:
        payload["pdfTextExtractionReview"] = observation.pdf_text_extraction_review.as_payload()
    if observation.article_tail_boundary_review is not None:
        payload["articleTailBoundaryReview"] = observation.article_tail_boundary_review.as_payload()
    return payload


def observation_manifest_binding_payload(observation: SourceTextObservation) -> dict[str, Any]:
    """Return declarations that must bind any downstream body-only analysis.

    The payload intentionally excludes ``body_text``.  Both the validator and
    aggregator use these exact derived declarations, while source prose remains
    ephemeral in process memory.
    """

    return {
        "bodyCharCount": observation.body_non_whitespace_chars,
        "sourceExtent": {
            "unit": observation.extent_unit,
            "count": observation.extent_count,
        },
        "documentCompleteness": {
            "status": "pass",
            "extent": {
                "unit": observation.extent_unit,
                "count": observation.extent_count,
            },
            "documentNonWhitespaceChars": observation.document_non_whitespace_chars,
            "frontMatterLocated": observation.segmentation_status == "pass",
            "tailMatterLocated": observation.tail_start_unit is not None,
        },
        "articleBody": {
            "status": observation.segmentation_status,
            "extent": {
                "unit": observation.extent_unit,
                "start": observation.body_start_unit,
                "end": observation.body_end_unit,
            },
            "startLineIndex": observation.body_start_line_index,
            "bodyNonWhitespaceChars": observation.body_non_whitespace_chars,
            "conclusionStart": observation.conclusion_start_unit,
            "tailStart": observation.tail_start_unit,
            "frontMatterExcluded": observation.segmentation_status == "pass",
            "tailMatterExcluded": observation.segmentation_status == "pass",
        },
        "textIntegrity": observation_integrity_payload(observation),
    }


def synthetic_complete_html(title: str, marker: str) -> str:
    paragraphs = []
    for index in range(12):
        sentence = (
            f"合成研究材料{marker}第{index + 1}节说明研究问题、资料生成、分析步骤、"
            "证据边界和可检验的限制条件，每一判断都与责任主体和制度环节分开记录。"
        )
        paragraphs.append(f"<p>{sentence * 7}</p>")
    conclusion = (
        "<h2>结论</h2><p>"
        + (f"合成结论{marker}仅支持描述性判断，不替代因果识别，并明确外推边界与未解释的不确定性。" * 12)
        + "</p>"
    )
    references = "<h2>参考文献</h2><p>" + (f"合成来源{marker}仅用于验证尾部结构。" * 20) + "</p>"
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>"
        + title + "</title><script>" + ("DO_NOT_COUNT" * 500) + "</script></head>"
        "<body><nav>" + ("DO_NOT_COUNT" * 500) + "</nav><article><h1>"
        + title + "</h1><h2>摘要</h2><p>合成摘要仅用于验证前置边界。</p>"
        "<p>关键词：犯罪学</p><h2>一、问题的提出</h2>" + "".join(paragraphs) + conclusion + references
        + "</article></body></html>"
    )


def write_synthetic_pdf(path: Path, title: str, *, page_count: int = 4, blank_page: int | None = None) -> None:
    """Write a small deterministic ASCII PDF used only inside a temporary self-test."""

    def pdf_string(value: str) -> str:
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + index * 2} 0 R" for index in range(page_count))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for page_index in range(page_count):
        page_number = page_index + 1
        page_object = 4 + page_index * 2
        content_object = page_object + 1
        objects.append((
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_object} 0 R >>"
        ).encode("ascii"))
        lines: list[str] = []
        if blank_page != page_number:
            if page_number == 1:
                lines.extend([title, "Abstract", "Synthetic abstract boundary.", "Key words", "1. Introduction"])
            if page_number == page_count:
                lines.extend(["Conclusion", "References"])
            lines.extend(
                f"Synthetic page {page_number} line {line}: evidence design limitation and scope condition remain separately recorded."
                for line in range(1, 46)
            )
        commands = ["BT", "/F1 8 Tf", "40 760 Td", "11 TL"]
        for index, line in enumerate(lines):
            if index:
                commands.append("T*")
            commands.append(f"({pdf_string(line)}) Tj")
        commands.append("ET")
        stream = ("\n".join(commands) + "\n").encode("ascii")
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream + b"endstream"
        )
    payload = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{object_number} 0 obj\n".encode("ascii"))
        payload.extend(body)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    payload.extend((
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii"))
    path.write_bytes(bytes(payload))


def synthetic_present_review_container(
    text_field: str, text_value: str, start: int, end: int, *,
    origin: str = "article_body",
) -> dict[str, Any]:
    """Build one valid review container for isolated synthetic self-tests."""

    return {
        "reviewStatus": "complete",
        "absenceCode": None,
        "absenceReason": None,
        "items": [{
            text_field: text_value,
            "origin": origin,
            "locators": [{"block": start, "blockEnd": end}],
        }],
        "absenceBasisLocators": [],
    }


def synthetic_absent_review_container(
    start: int, end: int, *, absence_code: str = "none_identified_after_review",
) -> dict[str, Any]:
    """Build one source-located absence decision for synthetic self-tests."""

    return {
        "reviewStatus": "complete",
        "absenceCode": absence_code,
        "absenceReason": "已通读正文相关部分，未见可编码事项。",
        "items": [],
        "absenceBasisLocators": [{"block": start, "blockEnd": end}],
    }


def build_synthetic_from_templates(
    root: Path, *, journal_count: int = EXPECTED_CORPUS_JOURNAL_COUNT,
    scope: str = FULL_CORPUS_SCOPE,
) -> tuple[Path, Path, Path]:
    manifest_template_path, card_template_path = canonical_assets()
    manifest = load_json_object(manifest_template_path)
    card_template = load_json_object(card_template_path)
    source_dir = root / "sources"
    cards_dir = root / "cards"
    selection_dir = root / "selection"
    acquisition_dir = root / "acquisition"
    source_dir.mkdir(mode=0o700)
    cards_dir.mkdir(mode=0o700)
    selection_dir.mkdir(mode=0o700)
    acquisition_dir.mkdir(mode=0o700)
    journals: list[dict[str, Any]] = []
    bindings: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []

    for journal_index in range(journal_count):
        journal_code = f"TEST-JOURNAL-{journal_index + 1}"
        segment_id = f"TEST-SEGMENT-{journal_index + 1}"
        lineage_id = f"TEST-LINEAGE-{journal_index + 1}"
        journal = fill_placeholders(copy.deepcopy(manifest["journals"][0]))
        journal.update({
            "journalCode": journal_code,
            "canonicalTitle": f"Synthetic Criminology Journal {journal_index + 1}",
            "journalLineageId": lineage_id,
            "journalSegmentId": segment_id,
            "segmentStart": "2020-01-01",
            "segmentEnd": None,
            "eligibleCount": DEFAULT_TARGET_PER_JOURNAL,
            "targetCount": DEFAULT_TARGET_PER_JOURNAL,
            "selectedCount": DEFAULT_TARGET_PER_JOURNAL,
            "fullTextVerifiedCount": DEFAULT_TARGET_PER_JOURNAL,
            "closeReadCount": DEFAULT_TARGET_PER_JOURNAL,
            "representativeCount": REPRESENTATIVE_PER_JOURNAL,
            "diversityCount": DIVERSITY_PER_JOURNAL,
            "accessReplacementCount": 0,
            "specialIssueCount": 0,
            "status": "complete",
            "accessBiased": False,
            "balanceExceptions": [],
        })
        journals.append(journal)

        candidate_frame = deterministic_selector.synthetic_frame()
        candidate_frame["journal"].update({
            "journalCode": journal_code,
            "canonicalTitle": journal["canonicalTitle"],
            "journalLineageId": lineage_id,
            "journalSegmentId": segment_id,
        })
        for candidate_index, candidate in enumerate(candidate_frame["records"], start=1):
            candidate["articleId"] = f"{journal_code}-CANDIDATE-{candidate_index:03d}"
            candidate["journalSegmentId"] = segment_id
            candidate["title"] = f"Synthetic title {journal_index + 1}-{candidate_index}"
            candidate["authors"] = [f"Synthetic author {journal_index + 1}-{candidate_index}"]
            candidate["firstAuthor"] = candidate["authors"][0]
            candidate["firstAuthorInstitution"] = f"Synthetic institution {journal_index + 1}-{candidate_index}"
        candidate_path = selection_dir / f"journal-{journal_index + 1}-candidate-frame.json"
        candidate_path.write_text(
            json.dumps(candidate_frame, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        candidate_sha = sha256_file(candidate_path)
        selection_report, selection_status = deterministic_selector.select_sample(
            candidate_frame,
            candidate_sha,
            deterministic_selector.DEFAULT_MAX_SEARCH_NODES,
        )
        assert selection_status == 0 and selection_report["formalSelectionAllowed"] is True
        selection_path = selection_dir / f"journal-{journal_index + 1}-selection-report.json"
        selection_path.write_text(
            json.dumps(selection_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        selection_sha = sha256_file(selection_path)
        bindings.append({
            "journalCode": journal_code,
            "journalSegmentId": segment_id,
            "candidateFramePath": candidate_path.relative_to(root).as_posix(),
            "candidateFrameSha256": candidate_sha,
            "selectionReportPath": selection_path.relative_to(root).as_posix(),
            "selectionReportSha256": selection_sha,
            "selectionId": selection_report["selectionId"],
            "selectedArticleIds": selection_report["selectedArticleIds"],
        })
        candidate_by_id = {
            item["articleId"]: item for item in candidate_frame["records"]
        }

        for selected_index, selected_record in enumerate(selection_report["selectedRecords"]):
            article_id = selected_record["articleId"]
            candidate = candidate_by_id[article_id]
            title = selected_record["title"]
            source = source_dir / f"journal-{journal_index + 1}-article-{selected_index + 1:02d}.html"
            source.write_text(
                synthetic_complete_html(title, f"J{journal_index + 1}A{selected_index + 1}"),
                encoding="utf-8",
            )
            source_sha = sha256_file(source)
            preflight_observation = inspect_html_text_integrity(
                source, title, max_html_bytes=DEFAULT_MAX_HTML_BYTES,
            )
            semantic_declaration = {
                "status": "complete",
                "sourceSha256": source_sha,
                "coordinateSystemVersion": SOURCE_LINE_COORDINATE_VERSION,
                "extractorProfile": HTML_EXTRACTOR_PROFILE,
                "sourceLineMapSha256": preflight_observation.source_line_map_sha256,
                "reviewedCategories": list(SEMANTIC_REVIEW_CATEGORIES),
                "preservationChecks": {
                    name: True for name in SEMANTIC_PRESERVATION_CHECKS
                },
                "manualExclusions": [],
                "reviewedBy": "SEMANTIC-REVIEWER",
                "reviewedAt": "2026-09-01T07:30:00+00:00",
            }
            source_observation = inspect_html_text_integrity(
                source, title, max_html_bytes=DEFAULT_MAX_HTML_BYTES,
                semantic_body_review=semantic_declaration,
                source_sha256=source_sha,
            )
            assert source_observation.semantic_purity_status == "pass"
            assert source_observation.body_non_whitespace_chars >= MINIMUM_BODY_CHAR_COUNT
            assert source_observation.extent_count >= MINIMUM_HTML_BLOCK_COUNT
            integrity_payload = observation_integrity_payload(source_observation)
            document_completeness = {
                "status": "pass",
                "extent": {"unit": source_observation.extent_unit, "count": source_observation.extent_count},
                "documentNonWhitespaceChars": source_observation.document_non_whitespace_chars,
                "frontMatterLocated": True,
                "tailMatterLocated": True,
            }
            article_body = {
                "status": source_observation.segmentation_status,
                "extent": {
                    "unit": source_observation.extent_unit,
                    "start": source_observation.body_start_unit,
                    "end": source_observation.body_end_unit,
                },
                "startLineIndex": source_observation.body_start_line_index,
                "bodyNonWhitespaceChars": source_observation.body_non_whitespace_chars,
                "conclusionStart": source_observation.conclusion_start_unit,
                "tailStart": source_observation.tail_start_unit,
                "frontMatterExcluded": True,
                "tailMatterExcluded": True,
            }
            acquisition_path = acquisition_dir / f"{article_id}.json"
            acquisition_path.write_text(json.dumps({
                "schemaVersion": ACQUISITION_LEDGER_SCHEMA,
                "protocolVersion": PROTOCOL_VERSION,
                "reportType": "lawful_fulltext_acquisition_ledger",
                "items": [{
                    "articleId": article_id,
                    "status": "acquired",
                    "sourceChecks": [{"sourceClass": "authorized_html", "fullTextOutcome": "true_fulltext"}],
                    "acquiredFile": {"sha256": source_sha},
                }],
            }), encoding="utf-8")
            argument_pattern = (
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[0],
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[0],
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[1],
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[1],
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[2],
                deterministic_selector.ARGUMENT_FUNCTION_VALUES[2],
            )
            method_pattern = (
                deterministic_selector.METHOD_PRIMARY_VALUES[0],
                deterministic_selector.METHOD_PRIMARY_VALUES[0],
                deterministic_selector.METHOD_PRIMARY_VALUES[1],
                deterministic_selector.METHOD_PRIMARY_VALUES[1],
                deterministic_selector.METHOD_PRIMARY_VALUES[2],
                deterministic_selector.METHOD_PRIMARY_VALUES[2],
            )
            argument_code = argument_pattern[selected_index] if selected_index < 6 else deterministic_selector.ARGUMENT_FUNCTION_VALUES[selected_index % len(deterministic_selector.ARGUMENT_FUNCTION_VALUES)]
            method_code = method_pattern[selected_index] if selected_index < 6 else deterministic_selector.METHOD_PRIMARY_VALUES[selected_index % len(deterministic_selector.METHOD_PRIMARY_VALUES)]
            record = fill_placeholders(copy.deepcopy(manifest["recordTemplate"]))
            record.update({
                "articleId": article_id,
                "discipline": "criminology",
                "journalCode": journal_code,
                "journalLineageId": lineage_id,
                "journalSegmentId": segment_id,
                "title": title,
                "normalizedTitle": normalize_title(title),
                "authors": list(selected_record["authors"]),
                "firstAuthor": candidate["firstAuthor"],
                "correspondingAuthor": candidate["correspondingAuthor"],
                "firstAuthorInstitution": candidate["firstAuthorInstitution"],
                "authorTeamId": f"team-{article_id}",
                "year": selected_record["year"],
                "volume": selected_record["volume"],
                "issue": selected_record["issue"],
                "pages": selected_record["pages"],
                "printDate": candidate["printDate"],
                "articleType": candidate["articleType"],
                "issueType": candidate["issueType"],
                "specialIssueId": None,
                "eligibilityStatus": "included",
                "argumentFunctionPrimary": argument_code,
                "crimeDomainPrimary": "synthetic_crime_domain",
                "methodPrimary": method_code,
                "classificationEvidenceLevel": "close_read",
                "selectionLayer": selected_record["selectionLayer"],
                "selectionYearQuota": TARGET_PER_YEAR,
                "issueQuota": 1,
                "randomSeed": selection_report["randomization"]["seed"],
                "randomRank": selected_record["randomRank"],
                "selectionStatus": "selected",
                "replacementFor": None,
                "replacementReason": None,
                "lawfulAccess": True,
                "rightsStatus": "institutional_subscription",
                "accessBasis": "synthetic self-test fixture",
                "sourceUrl": f"https://example.invalid/fulltext/{article_id}",
                "acquiredAt": "2026-08-31T00:00:00Z",
                "status": "full_text_verified",
                "readingStatus": "close_read",
                "filePath": source.name,
                "format": "html",
                "bytes": source.stat().st_size,
                "sha256": source_sha,
                "acquisitionBinding": {
                    "ledgerPath": acquisition_path.relative_to(root).as_posix(),
                    "ledgerSha256": sha256_file(acquisition_path),
                    "sourceClass": "authorized_html",
                    "outcome": "true_fulltext",
                    "sourceSha256": source_sha,
                },
                "pageCount": None,
                "bodyCharCount": source_observation.body_non_whitespace_chars,
                "sourceExtent": {
                    "unit": source_observation.extent_unit,
                    "count": source_observation.extent_count,
                },
                "documentCompleteness": document_completeness,
                "articleBody": article_body,
                "textIntegrity": integrity_payload,
                "titleQaStatus": "pass",
                "bodyCompletenessStatus": "pass",
                "ocrStatus": "native_text",
                "firstMiddleLastCheck": "pass",
                "supplementRequired": False,
                "supplementStatus": "not_applicable",
                "closeReadBy": "PRIMARY",
                "closeReadAt": "2026-09-02T00:00:00Z",
                "secondReviewStatus": "complete" if selected_index < 6 else "not_selected",
                "publicAggregationAllowed": True,
                "rawTextRedistributionAllowed": False,
                "exceptions": [],
            })
            card = fill_placeholders(copy.deepcopy(card_template))
            assert source_observation.body_start_unit is not None
            assert source_observation.body_end_unit is not None
            set_synthetic_html_locators(
                card, source_observation.body_start_unit,
                source_observation.body_end_unit,
            )
            card["articleId"] = article_id
            card["journalSegmentId"] = segment_id
            card["sourceIntegrity"].update({
                "manifestSourceSha256": source_sha,
                "fullTextSha256": source_sha,
                "pageCount": None,
                "bodyCharCount": source_observation.body_non_whitespace_chars,
                "sourceExtent": record["sourceExtent"],
                "documentCompleteness": document_completeness,
                "articleBody": article_body,
                "textIntegrity": integrity_payload,
                "titleQaStatus": "pass",
                "bodyCompletenessStatus": "pass",
                "ocrStatus": "native_text",
                "supplementStatus": "not_applicable",
            })
            card["reading"].update({
                "readingStatus": "close_read",
                "readerId": "PRIMARY",
                "startedAt": "2026-09-01T00:00:00Z",
                "completedAt": "2026-09-02T00:00:00Z",
            })
            card["reading"]["coveragePass"].update({
                "startedAt": "2026-09-01T00:00:00+00:00",
                "completedAt": "2026-09-01T08:00:00+00:00",
                "completed": True,
                "documentCoverage": [{"blockStart": 1, "blockEnd": source_observation.extent_count}],
                "titleAndAbstractRead": True,
                "bodyRead": True,
                "tablesAndFigures": "read",
                "notes": "read",
                "appendices": "read",
                "conclusionRead": True,
                "missingOrUnreadableParts": [],
            })
            card["reading"]["analyticPass"].update({
                "startedAt": "2026-09-01T08:00:00+00:00",
                "completedAt": "2026-09-02T00:00:00+00:00",
                "completed": True,
                "articleBodyCoverage": [{
                    "blockStart": source_observation.body_start_unit,
                    "blockEnd": source_observation.body_end_unit,
                }],
                "allSubstantiveNotesHaveLocators": True,
                "automaticSummaryUsedAsSubstitute": False,
            })
            card["researchContract"].update({
                "jurisdiction": "not_stated",
                "timeBoundary": "not_stated",
                "spatialBoundary": "not_stated",
                "unitOfAnalysis": "document",
                "targetPopulation": "not_applicable",
                "claimLevel": "description",
            })
            card["dataAndSelection"].update({
                "sourceTypes": ["synthetic_document"],
                "materialFamilyCodes": ["scholarly_literature_bibliographic"],
                "materialFamilyOther": None,
                "samplingFrame": "synthetic frame",
                "sampleSizeAndDenominator": "one synthetic item",
                "missingDataTreatment": "not_applicable",
                "accessAndAuthorization": "synthetic authorization",
                "ethicsAndConsent": "not_applicable",
            })
            card["method"].update({
                "methodPrimary": method_code,
                "analyticOperationCodes": ["descriptive_estimation"],
                "analyticOperationOther": None,
                "comparisonOrCounterfactual": "none",
                "methodCanSupport": ["description"],
                "methodCannotSupport": ["causality"],
            })
            card["argumentMap"].update({
                "argumentFunctionPrimary": argument_code,
                "argumentFunctionTags": [],
            })
            for section in card["argumentMap"]["sections"]:
                section.update({
                    "sectionFunctionCode": "analysis_findings",
                    "sectionFunctionOther": None,
                })
            card["interpretation"].update({
                "remainingUncertainty": synthetic_present_review_container(
                    "uncertainty", "synthetic uncertainty",
                    source_observation.body_start_unit,
                    source_observation.body_end_unit,
                    origin="coder_assessment",
                ),
                "scopeConditions": synthetic_present_review_container(
                    "condition", "synthetic scope",
                    source_observation.body_start_unit,
                    source_observation.body_end_unit,
                    origin="coder_assessment",
                ),
                "externalValidityLimits": synthetic_present_review_container(
                    "limit", "synthetic limit",
                    source_observation.body_start_unit,
                    source_observation.body_end_unit,
                    origin="coder_assessment",
                ),
            })
            card["writingActions"].update({
                "toneCalibration": ["qualified"],
                "paragraphFunctions": ["claim-evidence-limit"],
                "fingerprintsStored": False,
                "longQuotationsStored": False,
            })
            for move in card["writingActions"]["transferableHighLevelMoves"]:
                move.update({
                    "writingMoveCode": "present_evidence",
                    "writingMoveOther": None,
                })
            second_reviewed = selected_index < 6
            primary_codes = {
                "eligibility": "included",
                "argumentFunctionPrimary": argument_code,
                "methodPrimary": method_code,
                "claimLevel": "description",
                "sourceCompleteness": "pass",
            }
            independent_codes = dict(primary_codes)
            disagreements: list[dict[str, str]] = []
            if selected_index == 5:
                independent_codes["argumentFunctionPrimary"] = deterministic_selector.ARGUMENT_FUNCTION_VALUES[1]
                independent_codes["methodPrimary"] = deterministic_selector.METHOD_PRIMARY_VALUES[1]
                for field_name in CLASSIFICATION_RELIABILITY_FIELDS:
                    disagreements.append({
                        "field": field_name,
                        "primaryValue": primary_codes[field_name],
                        "independentValue": independent_codes[field_name],
                        "adjudicatedValue": primary_codes[field_name],
                        "rationale": "synthetic reconciliation fixture",
                    })
            card["review"].update({
                "selectedForSecondReview": second_reviewed,
                "primaryCodingSnapshot": {
                    "coderId": "PRIMARY",
                    "completedAt": "2026-09-02T00:00:00Z",
                    "codes": primary_codes,
                } if second_reviewed else card["review"]["primaryCodingSnapshot"],
                "independentCoding": {
                    "coderId": f"SECONDARY-{journal_index + 1}-{selected_index + 1}",
                    "completedAt": "2026-09-02T01:00:00Z",
                    "codes": independent_codes,
                } if second_reviewed else card["review"]["independentCoding"],
                "adjudicatedCoding": primary_codes if selected_index == 5 else None,
                "disagreements": disagreements,
                "agreementStatus": "reconciled" if selected_index == 5 else ("agreed" if second_reviewed else "not_selected"),
                "reconciledBy": "ADJUDICATOR" if selected_index == 5 else None,
                "reconciledAt": "2026-09-02T02:00:00Z" if selected_index == 5 else None,
            })
            located_entry_count, locator_count = count_substantive_locator_bindings(card)
            card["reading"]["analyticPass"]["locatorReview"] = {
                "articleBodySha256": source_observation.article_body_sha256,
                "locatedEntryCount": located_entry_count,
                "locatorCount": locator_count,
                "numericSourceUnitLocatorsChecked": True,
                "semanticAnchorsChecked": True,
                "reviewedBy": "PRIMARY",
                "reviewedAt": "2026-09-01T23:00:00+00:00",
            }
            card["cardCompleted"] = True
            card["exceptions"] = []
            card_path = cards_dir / f"journal-{journal_index + 1}-card-{selected_index + 1:02d}.json"
            card_path.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
            record["closeReadCardPath"] = card_path.name
            record["closeReadCardSha256"] = sha256_file(card_path)
            records.append(record)

    manifest["validationScope"] = scope
    manifest["frozenAt"] = "2026-09-02T00:00:00Z"
    manifest["cutoffDate"] = "2026-09-02"
    manifest["primaryWindow"].update({
        "start": "2021-01-01",
        "end": "2025-12-31",
        "completePublicationYears": [2021, 2022, 2023, 2024, 2025],
        "targetPerJournal": DEFAULT_TARGET_PER_JOURNAL,
        "targetPerYear": TARGET_PER_YEAR,
        "representativePerYear": REPRESENTATIVE_PER_YEAR,
        "diversityPerYear": DIVERSITY_PER_YEAR,
    })
    manifest["journals"] = journals
    manifest["selectionBindings"] = bindings
    manifest["records"] = records
    manifest["corpusQa"].update({
        "expectedJournals": journal_count,
        "journalsComplete": journal_count,
        "expectedArticlesPerJournal": DEFAULT_TARGET_PER_JOURNAL,
        "fullTextVerifiedTotal": journal_count * DEFAULT_TARGET_PER_JOURNAL,
        "closeReadTotal": journal_count * DEFAULT_TARGET_PER_JOURNAL,
        "doubleReviewRateTarget": DEFAULT_SECOND_REVIEW_RATE,
        "classificationAgreementTarget": CLASSIFICATION_AGREEMENT_MINIMUM,
        "cohensKappaTarget": COHENS_KAPPA_MINIMUM,
        "privacyAudit": "pass",
        "releaseGate": "ready",
    })
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest_path, source_dir, cards_dir


def validation_options(scope: str = FULL_CORPUS_SCOPE) -> dict[str, Any]:
    return {
        "scope": scope,
        "target_per_journal": DEFAULT_TARGET_PER_JOURNAL,
        "second_review_rate": DEFAULT_SECOND_REVIEW_RATE,
        "max_special_issue_share": DEFAULT_MAX_SPECIAL_ISSUE_SHARE,
        "max_single_issue_share": DEFAULT_MAX_SINGLE_ISSUE_SHARE,
        "max_author_share": DEFAULT_MAX_AUTHOR_SHARE,
        "max_card_bytes": DEFAULT_MAX_CARD_BYTES,
        "pdfinfo_timeout": 10,
        "pdftotext_timeout": 10,
        "max_extracted_bytes": DEFAULT_MAX_EXTRACTED_BYTES,
        "max_html_bytes": DEFAULT_MAX_HTML_BYTES,
    }


def run_self_test() -> None:
    manifest_template_path, card_template_path = canonical_assets()
    manifest_template = load_json_object(manifest_template_path)
    card_template = load_json_object(card_template_path)
    test_source_sha256 = "a" * 64

    def complete_semantic_review_payload(
        units: Sequence[str],
        ranges: Sequence[tuple[int, int, int, str]] = (),
        source_format: str = "pdf",
    ) -> dict[str, Any]:
        unit_lines = normalized_source_unit_lines(units)
        exclusions: list[dict[str, Any]] = []
        for source_unit, start, end, reason in ranges:
            selected = unit_lines[source_unit][start:end]
            exclusions.append({
                "sourceUnit": source_unit,
                "startLineIndex": start,
                "endLineIndexExclusive": end,
                "reasonCode": reason,
                "firstBoundaryTokenSha256": boundary_token_sha256(selected[0]),
                "lastBoundaryTokenSha256": boundary_token_sha256(selected[-1]),
                "rangeSha256": exclusion_range_sha256(selected),
            })
        return {
            "status": "complete",
            "sourceSha256": test_source_sha256,
            "coordinateSystemVersion": SOURCE_LINE_COORDINATE_VERSION,
            "extractorProfile": (
                PDF_EXTRACTOR_PROFILE
                if source_format == "pdf" else HTML_EXTRACTOR_PROFILE
            ),
            "sourceLineMapSha256": source_line_map_sha256(units),
            "reviewedCategories": list(SEMANTIC_REVIEW_CATEGORIES),
            "preservationChecks": {
                name: True for name in SEMANTIC_PRESERVATION_CHECKS
            },
            "manualExclusions": exclusions,
            "reviewedBy": "SEMANTIC-REVIEWER",
            "reviewedAt": "2026-09-03T18:00:00+08:00",
        }
    assert manifest_template["recordTemplate"]["classificationEvidenceLevel"] == "close_read"
    assert card_template["schemaVersion"] == CARD_SCHEMA
    assert "argumentFunctionPrimary" in card_template["argumentMap"]
    assert card_template["argumentMap"]["argumentFunctionTags"] == [
        "__OPTIONAL_DISTINCT_SECONDARY_CODE_FROM_SAME_SIX_VALUE_VOCABULARY_EXCLUDING_PRIMARY_REMOVE_IF_NONE__",
    ]
    assert card_template["reading"]["analyticPass"]["analysisScope"] == ANALYTIC_SCOPE
    assert set(card_template["reading"]["analyticPass"]["excludedMaterialCategories"]) == (
        REQUIRED_EXCLUDED_MATERIAL_CATEGORIES
    )
    assert card_template["evidenceAssessment"] == {
        "evidenceMode": "empirical_quantitative",
        "evidenceModeTags": [],
        "empiricalInferenceLevel": "description",
        "normativeClaimStatus": "none",
        "fieldGuidance": {
            "pathIdentification": card_template["evidenceAssessment"]["fieldGuidance"]["pathIdentification"],
            "alternativeMechanismHandling": card_template["evidenceAssessment"]["fieldGuidance"]["alternativeMechanismHandling"],
        },
        "mechanismEvidence": {
            "level": "none",
            "totalEffectIdentification": "not_applicable",
            "pathIdentification": "not_applicable",
            "alternativeMechanismHandling": "not_applicable",
        },
    }
    assert frozenset(card_template["evidenceAssessment"]["fieldGuidance"]) == (
        EVIDENCE_ASSESSMENT_GUIDANCE_FIELDS
    )
    assert all(
        filled(value)
        for value in card_template["evidenceAssessment"]["fieldGuidance"].values()
    )
    assert card_template["interpretation"]["policyChain"] is None
    policy_template = load_json_object(
        card_template_path.parent / "policy-chain-v2-template.json"
    )
    assert isinstance(policy_template, dict)
    assert policy_template["policyChainVersion"] == POLICY_CHAIN_V2
    assert frozenset(policy_template) == (
        LEGACY_POLICY_CHAIN_EXTENDED_FIELDS
        | {"policyChainVersion", "nineItemArgument", "nineItemEvidence"}
    )
    assert frozenset(policy_template["nineItemArgument"]) == (
        POLICY_CHAIN_V2_ARGUMENT_FIELDS
    )
    assert frozenset(policy_template["nineItemArgument"]["reason"]) == (
        POLICY_CHAIN_V2_REASON_FIELDS
    )
    assert frozenset(policy_template["nineItemEvidence"]) == (
        POLICY_CHAIN_V2_EVIDENCE_FIELDS
    )
    assert frozenset(policy_template["nineItemEvidence"]["reason"]) == (
        POLICY_CHAIN_V2_REASON_FIELDS
    )
    assert card_template["synthesisProtocol"]["status"] == "not_applicable"
    assert card_template["dataAndSelection"]["materialFamilyCodes"] == [
        "__MATERIAL_FAMILY_CODE__",
    ]
    assert card_template["method"]["analyticOperationCodes"] == [
        "__ANALYTIC_OPERATION_CODE__",
    ]
    assert card_template["argumentMap"]["sections"][0][
        "sectionFunctionCode"
    ] == "__SECTION_FUNCTION_CODE__"
    assert card_template["writingActions"]["transferableHighLevelMoves"][0][
        "writingMoveCode"
    ] == "__WRITING_MOVE_CODE__"
    review_container_templates = (
        card_template["dataAndSelection"]["inclusionRules"],
        card_template["dataAndSelection"]["exclusionRules"],
        card_template["dataAndSelection"]["measurementErrorRisks"],
        card_template["dataAndSelection"]["selectionBiasRisks"],
        card_template["dataAndSelection"]["sensitivePopulationRisks"],
        card_template["method"]["identificationAssumptions"],
        card_template["method"]["robustnessOrTriangulation"],
        card_template["method"]["reportingOmissions"],
        card_template["findings"]["nullOrUnexpectedFindings"],
        card_template["findings"]["negativeCasesOrCounterexamples"],
        card_template["interpretation"]["strongestCompetingExplanations"],
        card_template["interpretation"]["articleResponsesToAlternatives"],
        card_template["interpretation"]["remainingUncertainty"],
        card_template["interpretation"]["scopeConditions"],
        card_template["interpretation"]["externalValidityLimits"],
        card_template["argumentMap"]["claimEvidenceGaps"],
    )
    assert len(review_container_templates) == 16
    assert all(
        isinstance(container, dict)
        and set(container) == {
            "reviewStatus", "absenceCode", "absenceReason", "items",
            "absenceBasisLocators",
        }
        for container in review_container_templates
    )
    assert TEXT_INTEGRITY_ALGORITHM == "crim-article-body/5"
    assert manifest_template["hardGates"]["textIntegrityAlgorithm"] == TEXT_INTEGRITY_ALGORITHM
    for integrity_template in (
        manifest_template["recordTemplate"]["textIntegrity"],
        card_template["sourceIntegrity"]["textIntegrity"],
    ):
        assert integrity_template["algorithmVersion"] == TEXT_INTEGRITY_ALGORITHM
        assert integrity_template["articleBodyBoundaryReview"] == {
            "status": "not_required",
            "start": None,
            "reviewedBy": None,
            "reviewedAt": None,
        }
        assert integrity_template["pageNoteBoundaryReview"] == {
            "status": "not_required",
            "boundaries": [],
            "keepSourceUnits": [],
            "reviewedBy": None,
            "reviewedAt": None,
        }
        assert integrity_template["semanticBodyReview"]["status"] == "pending"
        assert integrity_template["semanticPurityStatus"] == "manual_review"
        assert integrity_template["articleBodySha256"] is None

    no_body_boundary_review = {
        "status": "not_required",
        "start": None,
        "reviewedBy": None,
        "reviewedAt": None,
    }
    no_page_note_review = {
        "status": "not_required",
        "boundaries": [],
        "keepSourceUnits": [],
        "reviewedBy": None,
        "reviewedAt": None,
    }
    page_note_fixture = [
        "\n".join((
            "摘要：合成页下注边界测试。",
            "关键词：犯罪学；全文",
            "一、问题的提出\n" + ("正文开头说明研究问题、材料范围与推断边界。" * 180),
        )),
        "\n".join((
            "正文中段继续分析制度过程、责任主体与适用条件。" * 180,
            "正文句末已有注码〔1〕",
            "〔1〕参见合成公开材料，第10页。",
        )),
        "结论\n" + ("正文结论回到证据范围，并说明未决问题与外推限制。" * 180),
        "参考文献\n合成文献甲。",
    ]
    automatic_cut, automatic_body_review, automatic_page_review, automatic_semantic_review = (
        segment_with_integrity_reviews(
            page_note_fixture,
            source_format="pdf",
            article_body_boundary_review=no_body_boundary_review,
            page_note_boundary_review=no_page_note_review,
            semantic_body_review=complete_semantic_review_payload(page_note_fixture),
            source_sha256=test_source_sha256,
        )
    )
    assert automatic_cut.status == "pass"
    assert automatic_cut.page_notes_excluded
    assert automatic_cut.page_note_units == (2,)
    assert "合成公开材料" not in automatic_cut.body_text

    ambiguous_fixture = list(page_note_fixture)
    ambiguous_fixture[1] = "\n".join((
        "正文中段继续分析制度过程、责任主体与适用条件。" * 180,
        "本页仍有一项需要保留或排除的实质判断。",
        "〔7〕页底短项缺少足够的自动识别证据。",
    ))
    ambiguous_cut, _, _, _ = segment_with_integrity_reviews(
        ambiguous_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(ambiguous_fixture),
        source_sha256=test_source_sha256,
    )
    assert ambiguous_cut.status == "manual_review"
    assert ambiguous_cut.reason == "page_note_boundary_ambiguous"
    assert ambiguous_cut.body_text == ""

    manual_cut_declaration = {
        "status": "complete",
        "boundaries": [{"sourceUnit": 2, "firstExcludedLineIndex": 2}],
        "keepSourceUnits": [],
        "reviewedBy": "REVIEWER-1",
        "reviewedAt": "2026-09-03T18:30:00+08:00",
    }
    manual_cut, manual_body_review, manual_page_review, manual_semantic_review = segment_with_integrity_reviews(
        ambiguous_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=manual_cut_declaration,
        semantic_body_review=complete_semantic_review_payload(ambiguous_fixture),
        source_sha256=test_source_sha256,
    )
    assert manual_cut.status == "pass"
    assert manual_cut.manual_page_note_boundaries_used
    assert "页底短项" not in manual_cut.body_text

    reviewed_keep_declaration = {
        "status": "complete",
        "boundaries": [],
        "keepSourceUnits": [2],
        "reviewedBy": "REVIEWER-1",
        "reviewedAt": "2026-09-03T18:30:00+08:00",
    }
    reviewed_keep, _, reviewed_keep_input, reviewed_keep_semantic = segment_with_integrity_reviews(
        ambiguous_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=reviewed_keep_declaration,
        semantic_body_review=complete_semantic_review_payload(ambiguous_fixture),
        source_sha256=test_source_sha256,
    )
    assert reviewed_keep.status == "pass"
    assert "页底短项" in reviewed_keep.body_text

    table_fixture = list(page_note_fixture)
    table_fixture[1] = "\n".join((
        "正文中段继续分析模型、控制变量和估计范围。" * 180,
        "回归系数 0.312",
        "* p<0.05",
        "** p<0.01",
        "表后正文继续说明稳健性检验。",
        "（2）该编号属于正文分析步骤。",
    ))
    retained_table, _, _, _ = segment_with_integrity_reviews(
        table_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(table_fixture),
        source_sha256=test_source_sha256,
    )
    assert retained_table.status == "pass"
    assert "p<0.05" in retained_table.body_text
    assert "(2)该编号属于正文分析步骤" in retained_table.body_text

    long_intro_fixture = [
        "\n".join((
            "摘要：合成正文起点测试。",
            "关键词：犯罪学；边界",
            "这里先交代一项足以构成正文问题的制度张力，并说明现有研究在材料范围与解释环节上尚未衔接。",
            "接着限定研究对象、时间范围和分析任务，以便为后文的分类和比较建立一致口径。",
            "这一导入还需说明材料可以回答的问题及其无法覆盖的范围，从而避免结论超出证据边界。",
            "一、问题的提出\n" + ("编号标题后的正文继续展开研究设计。" * 180),
        )),
        "正文中段。" * 800,
        "结论\n" + ("正文结论。" * 800),
        "参考文献\n合成文献甲。",
    ]
    blocked_intro, _, _, _ = segment_with_integrity_reviews(
        long_intro_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(long_intro_fixture),
        source_sha256=test_source_sha256,
    )
    assert blocked_intro.status == "manual_review"
    assert blocked_intro.reason == "possible_unnumbered_body_before_first_heading"
    body_start_declaration = {
        "status": "complete",
        "start": {"sourceUnit": 1, "firstIncludedLineIndex": 2},
        "reviewedBy": "REVIEWER-2",
        "reviewedAt": "2026-09-03T19:00:00+08:00",
    }
    reviewed_intro, reviewed_body_input, _, reviewed_intro_semantic = segment_with_integrity_reviews(
        long_intro_fixture,
        source_format="pdf",
        article_body_boundary_review=body_start_declaration,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(long_intro_fixture),
        source_sha256=test_source_sha256,
    )
    assert reviewed_intro.status == "pass"
    assert reviewed_intro.manual_body_start_boundary_used
    assert reviewed_intro.body_start_line_index == 2
    assert "这里先交代" in reviewed_intro.body_text
    late_body_start = copy.deepcopy(body_start_declaration)
    late_body_start["start"] = {"sourceUnit": 2, "firstIncludedLineIndex": 0}
    rejected_late_intro, _, _, _ = segment_with_integrity_reviews(
        long_intro_fixture,
        source_format="pdf",
        article_body_boundary_review=late_body_start,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(long_intro_fixture),
        source_sha256=test_source_sha256,
    )
    assert rejected_late_intro.status == "manual_review"
    assert rejected_late_intro.reason == "manual_body_start_boundary_later_than_automatic"

    def expect_page_review_error(payload: Any, expected_code: str) -> None:
        try:
            parse_page_note_boundary_review(
                payload, source_format="pdf", extent_count=4,
            )
        except SourceInspectionError as exc:
            assert exc.code == expected_code, (exc.code, expected_code)
        else:
            raise AssertionError(f"expected page-note review failure: {expected_code}")

    missing_reviewer = copy.deepcopy(manual_cut_declaration)
    missing_reviewer["reviewedBy"] = None
    expect_page_review_error(missing_reviewer, "page_note_boundary_reviewer_missing")
    unzoned_review = copy.deepcopy(manual_cut_declaration)
    unzoned_review["reviewedAt"] = "2026-09-03T18:30:00"
    expect_page_review_error(unzoned_review, "page_note_boundary_reviewed_at_invalid")
    duplicate_cut = copy.deepcopy(manual_cut_declaration)
    duplicate_cut["boundaries"].append(
        {"sourceUnit": 2, "firstExcludedLineIndex": 1}
    )
    expect_page_review_error(duplicate_cut, "page_note_boundary_source_unit_duplicate")
    duplicate_keep = copy.deepcopy(reviewed_keep_declaration)
    duplicate_keep["keepSourceUnits"] = [2, 2]
    expect_page_review_error(duplicate_keep, "page_note_keep_source_unit_duplicate")
    cut_keep_conflict = copy.deepcopy(manual_cut_declaration)
    cut_keep_conflict["keepSourceUnits"] = [2]
    expect_page_review_error(cut_keep_conflict, "page_note_keep_cut_conflict")
    out_of_extent = copy.deepcopy(manual_cut_declaration)
    out_of_extent["boundaries"] = [
        {"sourceUnit": 5, "firstExcludedLineIndex": 0},
    ]
    expect_page_review_error(out_of_extent, "page_note_boundary_source_unit_invalid")
    try:
        parse_page_note_boundary_review(
            manual_cut_declaration, source_format="html", extent_count=4,
        )
    except SourceInspectionError as exc:
        assert exc.code == "page_note_boundary_review_not_applicable_to_html"
    else:
        raise AssertionError("HTML must reject physical-page boundary review")
    no_decision = copy.deepcopy(manual_cut_declaration)
    no_decision["boundaries"] = []
    expect_page_review_error(no_decision, "page_note_boundary_review_empty")
    line_out_of_range = copy.deepcopy(manual_cut_declaration)
    line_out_of_range["boundaries"][0]["firstExcludedLineIndex"] = 999
    rejected_line, _, _, _ = segment_with_integrity_reviews(
        ambiguous_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=line_out_of_range,
        semantic_body_review=complete_semantic_review_payload(ambiguous_fixture),
        source_sha256=test_source_sha256,
    )
    assert rejected_line.status == "manual_review"
    assert rejected_line.reason == "manual_page_note_boundaries_invalid"

    missing_body_reviewer = copy.deepcopy(body_start_declaration)
    missing_body_reviewer["reviewedBy"] = None
    try:
        parse_article_body_boundary_review(missing_body_reviewer, extent_count=4)
    except SourceInspectionError as exc:
        assert exc.code == "article_body_boundary_reviewer_missing"
    else:
        raise AssertionError("body-start review without reviewer must fail")
    unzoned_body_review = copy.deepcopy(body_start_declaration)
    unzoned_body_review["reviewedAt"] = "2026-09-03T19:00:00"
    try:
        parse_article_body_boundary_review(unzoned_body_review, extent_count=4)
    except SourceInspectionError as exc:
        assert exc.code == "article_body_boundary_reviewed_at_invalid"
    else:
        raise AssertionError("body-start review without timezone must fail")

    def expect_semantic_review_error(payload: Any, expected_code: str) -> None:
        try:
            parse_semantic_body_review(
                payload, extent_count=4, source_format="pdf",
            )
        except SourceInspectionError as exc:
            assert exc.code == expected_code, (exc.code, expected_code)
        else:
            raise AssertionError(f"expected semantic review failure: {expected_code}")

    expect_semantic_review_error(None, "semantic_body_review_missing")
    wrong_extractor = complete_semantic_review_payload(page_note_fixture)
    wrong_extractor["extractorProfile"] = "poppler-pdftotext-layout-utf8/1"
    expect_semantic_review_error(
        wrong_extractor, "semantic_body_review_extractor_profile_invalid",
    )
    incomplete_categories = complete_semantic_review_payload(page_note_fixture)
    incomplete_categories["reviewedCategories"] = list(
        SEMANTIC_REVIEW_CATEGORIES[:-1]
    )
    expect_semantic_review_error(
        incomplete_categories, "semantic_body_review_categories_incomplete",
    )
    overlapping_semantic = complete_semantic_review_payload(
        page_note_fixture,
        (
            (2, 0, 2, "running_header"),
            (2, 1, 3, "publication_metadata"),
        ),
    )
    expect_semantic_review_error(
        overlapping_semantic, "semantic_exclusion_ranges_overlap",
    )
    source_drift_cut, _, _, _ = segment_with_integrity_reviews(
        page_note_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(page_note_fixture),
        source_sha256="b" * 64,
    )
    assert source_drift_cut.semantic_purity_status == "manual_review"
    assert source_drift_cut.semantic_purity_reason == (
        "semantic_review_source_hash_mismatch"
    )
    page_note_overlap_cut, _, _, _ = segment_with_integrity_reviews(
        page_note_fixture,
        source_format="pdf",
        article_body_boundary_review=no_body_boundary_review,
        page_note_boundary_review=no_page_note_review,
        semantic_body_review=complete_semantic_review_payload(
            page_note_fixture, ((2, 2, 3, "page_note_definition"),),
        ),
        source_sha256=test_source_sha256,
    )
    assert page_note_overlap_cut.semantic_purity_status == "manual_review"
    assert page_note_overlap_cut.semantic_purity_reason == (
        "semantic_exclusion_overlaps_page_note_exclusion"
    )

    def observation_for_binding_test(
        segmentation: ArticleBodySegmentation,
        body_review: ArticleBodyBoundaryReview,
        page_review: PageNoteBoundaryReview,
        semantic_review: SemanticBodyReview,
    ) -> SourceTextObservation:
        return SourceTextObservation(
            source_format="pdf",
            extent_unit="page",
            extent_count=4,
            document_non_whitespace_chars=segmentation.document_chars,
            body_non_whitespace_chars=segmentation.article_body_chars,
            segmentation_status=segmentation.status,
            segmentation_reason_code=segmentation.reason or None,
            body_start_unit=segmentation.body_start_unit,
            body_start_line_index=segmentation.body_start_line_index,
            body_end_unit=segmentation.body_end_unit,
            conclusion_start_unit=segmentation.conclusion_start_unit,
            tail_start_unit=segmentation.tail_start_unit,
            title_match=True,
            opening_complete=True,
            middle_complete=True,
            ending_complete=True,
            conclusion_or_terminal_complete=True,
            references_or_tail_complete=True,
            page_notes_excluded=segmentation.page_notes_excluded,
            page_note_units=segmentation.page_note_units,
            manual_page_note_boundaries_used=segmentation.manual_page_note_boundaries_used,
            manual_body_start_boundary_used=segmentation.manual_body_start_boundary_used,
            article_body_boundary_review=body_review,
            page_note_boundary_review=page_review,
            semantic_body_review=semantic_review,
            semantic_purity_status=segmentation.semantic_purity_status,
            semantic_purity_reason_code=segmentation.semantic_purity_reason or None,
            manual_semantic_exclusions=segmentation.manual_exclusions,
            semantic_excluded_line_count=segmentation.semantic_excluded_line_count,
            semantic_excluded_visible_chars=segmentation.semantic_excluded_visible_chars,
            source_line_map_sha256=segmentation.source_line_map_sha256,
            article_body_sha256=segmentation.article_body_sha256,
            body_text=segmentation.body_text,
        )

    automatic_observation = observation_for_binding_test(
        automatic_cut, automatic_body_review, automatic_page_review,
        automatic_semantic_review,
    )
    automatic_integrity = observation_integrity_payload(automatic_observation)
    assert automatic_integrity["pageNoteProcessing"] == {
        "status": "automatic_exclusion_applied",
        "pageNotesExcluded": True,
        "pageNoteUnits": [2],
        "automaticPageNoteUnits": [2],
        "manualPageNoteUnits": [],
        "reviewedKeepSourceUnits": [],
        "manualPageNoteBoundariesUsed": False,
    }
    manual_observation = observation_for_binding_test(
        manual_cut, manual_body_review, manual_page_review,
        manual_semantic_review,
    )
    assert observation_integrity_payload(manual_observation)["pageNoteProcessing"][
        "manualPageNoteUnits"
    ] == [2]
    keep_observation = observation_for_binding_test(
        reviewed_keep, automatic_body_review, reviewed_keep_input,
        reviewed_keep_semantic,
    )
    keep_processing = observation_integrity_payload(keep_observation)["pageNoteProcessing"]
    assert keep_processing["status"] == "reviewed_keep_applied"
    assert keep_processing["reviewedKeepSourceUnits"] == [2]
    intro_observation = observation_for_binding_test(
        reviewed_intro, reviewed_body_input, automatic_page_review,
        reviewed_intro_semantic,
    )
    intro_integrity = observation_integrity_payload(intro_observation)
    assert intro_integrity["articleBodyStartProcessing"] == {
        "status": "reviewed_start_used",
        "sourceUnit": 1,
        "firstIncludedLineIndex": 2,
        "manualBoundaryUsed": True,
    }

    binding_record = observation_manifest_binding_payload(automatic_observation)
    binding_record["pageCount"] = 4
    binding_report = GateReport()
    validate_source_text_observation(
        automatic_observation, binding_record, binding_report, "TEST", "BINDING",
    )
    assert binding_report.diagnostics == []
    tampered_binding = copy.deepcopy(binding_record)
    tampered_binding["textIntegrity"]["pageNoteProcessing"]["pageNoteUnits"] = []
    tampered_report = GateReport()
    validate_source_text_observation(
        automatic_observation, tampered_binding, tampered_report, "TEST", "TAMPERED",
    )
    assert "text_integrity_declaration_mismatch" in {
        item["code"] for item in tampered_report.diagnostics
    }
    old_algorithm_binding = copy.deepcopy(binding_record)
    old_algorithm_binding["textIntegrity"]["algorithmVersion"] = "crim-article-body/2"
    old_algorithm_report = GateReport()
    validate_source_text_observation(
        automatic_observation, old_algorithm_binding, old_algorithm_report,
        "TEST", "OLD-ALGORITHM",
    )
    assert "text_integrity_declaration_mismatch" in {
        item["code"] for item in old_algorithm_report.diagnostics
    }

    evidence_context = LocatorContext("html", 10, 2, 8)

    def completed_contract_card(
        mode: str, empirical_level: str, normative_status: str, claim_level: str,
        mode_tags: Sequence[str] = (),
    ) -> dict[str, Any]:
        card = fill_placeholders(copy.deepcopy(card_template))
        set_synthetic_html_locators(card, 2, 8)
        card["evidenceAssessment"].update({
            "evidenceMode": mode,
            "evidenceModeTags": list(mode_tags),
            "empiricalInferenceLevel": empirical_level,
            "normativeClaimStatus": normative_status,
        })
        card["researchContract"].update({
            "jurisdiction": "synthetic jurisdiction",
            "timeBoundary": "synthetic period",
            "spatialBoundary": "synthetic place",
            "unitOfAnalysis": "synthetic unit",
            "targetPopulation": "synthetic population",
            "claimLevel": claim_level,
            "normativeCriteria": ["synthetic criterion"] if normative_status == "present" else [],
        })
        card["dataAndSelection"].update({
            "sourceTypes": ["synthetic source"],
            "materialFamilyCodes": ["scholarly_literature_bibliographic"],
            "materialFamilyOther": None,
            "samplingFrame": "synthetic frame",
            "sampleSizeAndDenominator": "synthetic size and denominator",
            "missingDataTreatment": "synthetic missing-data treatment",
            "accessAndAuthorization": "synthetic authorization",
            "ethicsAndConsent": "synthetic ethics basis",
        })
        card["method"].update({
            "methodPrimary": deterministic_selector.METHOD_PRIMARY_VALUES[0],
            "analyticOperationCodes": ["concept_definition"],
            "analyticOperationOther": None,
            "comparisonOrCounterfactual": "synthetic comparison",
            "methodCanSupport": ["synthetic supported claim"],
            "methodCannotSupport": ["synthetic unsupported claim"],
        })
        card["argumentMap"].update({
            "argumentFunctionPrimary": deterministic_selector.ARGUMENT_FUNCTION_VALUES[0],
            "argumentFunctionTags": [],
        })
        for section in card["argumentMap"]["sections"]:
            section.update({
                "sectionFunctionCode": "problem_formulation",
                "sectionFunctionOther": None,
            })
        card["interpretation"].update({
            "remainingUncertainty": synthetic_present_review_container(
                "uncertainty", "synthetic uncertainty", 2, 8,
                origin="coder_assessment",
            ),
            "scopeConditions": synthetic_present_review_container(
                "condition", "synthetic scope", 2, 8,
                origin="coder_assessment",
            ),
            "externalValidityLimits": synthetic_present_review_container(
                "limit", "synthetic limit", 2, 8,
                origin="coder_assessment",
            ),
            "policyChain": None,
        })
        card["writingActions"].update({
            "toneCalibration": ["synthetic calibration"],
            "paragraphFunctions": ["synthetic paragraph function"],
            "fingerprintsStored": False,
            "longQuotationsStored": False,
        })
        for move in card["writingActions"]["transferableHighLevelMoves"]:
            move.update({
                "writingMoveCode": "state_subclaim",
                "writingMoveOther": None,
            })
        active_modes = {mode, *mode_tags}
        if not active_modes & EMPIRICAL_EVIDENCE_MODES:
            card["researchContract"].pop("targetPopulation")
            for field_name in (
                "dataGeneratingProcess", "samplingFrame", "sampleSizeAndDenominator",
                "missingDataTreatment", "accessAndAuthorization", "ethicsAndConsent",
            ):
                card["dataAndSelection"].pop(field_name)
            card["method"].pop("comparisonOrCounterfactual")
        if "evidence_synthesis" in active_modes:
            card["synthesisProtocol"] = {
                "status": "coded",
                "targetLiteraturePopulation": "synthetic literature population",
                "databasesAndOtherSources": ["synthetic database"],
                "searchStrategy": "synthetic search strategy",
                "searchCutoffDate": "2026-09-03",
                "analysisUnit": "synthetic study",
                "inclusionRules": ["synthetic inclusion rule"],
                "exclusionRules": ["synthetic exclusion rule"],
                "deduplicationAndScreening": "synthetic screening process",
                "includedStudyCount": "ten synthetic studies",
                "codingAndCleaning": "synthetic coding process",
                "qualityAppraisal": "synthetic quality appraisal",
                "synthesisMethod": "synthetic synthesis method",
                "heterogeneityAndConflictingEvidence": ["synthetic conflict review"],
                "coverageLimits": ["synthetic coverage limit"],
                "locators": [{"block": 2, "blockEnd": 8}],
            }
        return card

    positive_modes = (
        ("empirical_quantitative", "description", "none", "description"),
        ("empirical_qualitative", "description", "none", "description"),
        ("mixed_empirical", "association", "present", "association"),
        ("evidence_synthesis", "description", "none", "description"),
        ("conceptual_theoretical", "none", "none", "none"),
        ("normative_institutional", "none", "present", "normativity"),
    )
    for mode, empirical_level, normative_status, claim_level in positive_modes:
        candidate = completed_contract_card(
            mode, empirical_level, normative_status, claim_level,
        )
        mode_report = GateReport()
        validate_card_content(candidate, evidence_context, mode_report, "TEST", mode)
        assert mode_report.diagnostics == [], (mode, mode_report.diagnostics)

    conceptual_with_description = completed_contract_card(
        "conceptual_theoretical", "description", "none", "description",
        ("empirical_quantitative",),
    )
    conceptual_description_report = GateReport()
    validate_card_content(
        conceptual_with_description, evidence_context,
        conceptual_description_report, "TEST", "CONCEPTUAL-WITH-EMPIRICAL",
    )
    assert conceptual_description_report.diagnostics == [], (
        conceptual_description_report.diagnostics
    )

    normative_with_association = completed_contract_card(
        "normative_institutional", "association", "present", "association",
        ("empirical_quantitative",),
    )
    normative_association_report = GateReport()
    validate_card_content(
        normative_with_association, evidence_context,
        normative_association_report, "TEST", "NORMATIVE-WITH-EMPIRICAL",
    )
    assert normative_association_report.diagnostics == [], (
        normative_association_report.diagnostics
    )

    conceptual_with_synthesis = completed_contract_card(
        "conceptual_theoretical", "description", "none", "description",
        ("evidence_synthesis",),
    )
    conceptual_synthesis_report = GateReport()
    validate_card_content(
        conceptual_with_synthesis, evidence_context,
        conceptual_synthesis_report, "TEST", "CONCEPTUAL-WITH-SYNTHESIS",
    )
    assert conceptual_synthesis_report.diagnostics == [], (
        conceptual_synthesis_report.diagnostics
    )

    valid_mechanism = completed_contract_card(
        "empirical_qualitative", "mechanism", "none", "mechanism",
    )
    valid_mechanism["evidenceAssessment"]["mechanismEvidence"] = {
        "level": "mechanism_explanation",
        "totalEffectIdentification": "not_identified",
        "pathIdentification": "partially_identified",
        "alternativeMechanismHandling": "partially_tested",
    }
    valid_mechanism["findings"]["mechanismTrace"] = [
        {
            "actorOrCondition": "synthetic first condition",
            "actionOrProcess": "synthetic first process",
            "intermediateTrace": "synthetic first trace",
            "outcome": "synthetic intermediate outcome",
            "locators": [{"block": 2, "blockEnd": 3}],
        },
        {
            "actorOrCondition": "synthetic second condition",
            "actionOrProcess": "synthetic second process",
            "intermediateTrace": "synthetic second trace",
            "outcome": "synthetic outcome",
            "locators": [{"block": 6, "blockEnd": 8}],
        },
    ]
    valid_mechanism["interpretation"]["strongestCompetingExplanations"] = (
        synthetic_present_review_container(
            "explanation", "synthetic alternative", 2, 8,
            origin="coder_assessment",
        )
    )
    valid_mechanism["interpretation"]["articleResponsesToAlternatives"] = (
        synthetic_present_review_container(
            "response", "synthetic partial test", 6, 8,
            origin="article_body",
        )
    )
    valid_mechanism_report = GateReport()
    validate_card_content(
        valid_mechanism, evidence_context, valid_mechanism_report,
        "TEST", "MECHANISM",
    )
    assert valid_mechanism_report.diagnostics == [], valid_mechanism_report.diagnostics

    valid_causal_mechanism = completed_contract_card(
        "empirical_quantitative", "causality", "none", "causality",
    )
    valid_causal_mechanism["evidenceAssessment"]["mechanismEvidence"] = {
        "level": "causal_mechanism",
        "totalEffectIdentification": "identified",
        "pathIdentification": "identified",
        "alternativeMechanismHandling": "distinguished",
    }
    valid_causal_mechanism["method"]["analyticOperationCodes"] = [
        "causal_identification",
    ]
    valid_causal_mechanism["findings"]["mechanismTrace"] = copy.deepcopy(
        valid_mechanism["findings"]["mechanismTrace"]
    )
    valid_causal_mechanism["interpretation"].update({
        "strongestCompetingExplanations": synthetic_present_review_container(
            "explanation", "synthetic alternative", 2, 8,
            origin="coder_assessment",
        ),
        "articleResponsesToAlternatives": synthetic_present_review_container(
            "response", "synthetic distinguishing test", 2, 8,
            origin="article_body",
        ),
    })
    valid_causal_report = GateReport()
    validate_card_content(
        valid_causal_mechanism, evidence_context, valid_causal_report,
        "TEST", "CAUSAL-MECHANISM",
    )
    assert valid_causal_report.diagnostics == [], valid_causal_report.diagnostics

    identified_path_without_total_effect = copy.deepcopy(valid_mechanism)
    identified_path_without_total_effect["evidenceAssessment"][
        "mechanismEvidence"
    ].update({
        "level": "causal_mechanism",
        "totalEffectIdentification": "not_identified",
        "pathIdentification": "identified",
        "alternativeMechanismHandling": "distinguished",
    })
    identified_path_without_total_effect["interpretation"][
        "articleResponsesToAlternatives"
    ] = synthetic_present_review_container(
        "response", "synthetic distinguishing evidence", 2, 8,
        origin="article_body",
    )
    independent_path_report = GateReport()
    validate_card_content(
        identified_path_without_total_effect,
        evidence_context,
        independent_path_report,
        "TEST",
        "IDENTIFIED-PATH-WITHOUT-TOTAL-EFFECT",
    )
    assert independent_path_report.diagnostics == [], (
        independent_path_report.diagnostics
    )

    identified_total_without_mechanism = completed_contract_card(
        "empirical_quantitative", "causality", "none", "causality",
    )
    identified_total_without_mechanism["evidenceAssessment"]["mechanismEvidence"].update({
        "level": "none",
        "totalEffectIdentification": "identified",
        "pathIdentification": "not_applicable",
        "alternativeMechanismHandling": "not_applicable",
    })
    identified_total_without_mechanism["method"]["analyticOperationCodes"] = [
        "causal_identification",
    ]
    independent_total_report = GateReport()
    validate_card_content(
        identified_total_without_mechanism, evidence_context,
        independent_total_report, "TEST", "TOTAL-EFFECT-ONLY",
    )
    assert independent_total_report.diagnostics == [], independent_total_report.diagnostics

    identified_total_with_theory = copy.deepcopy(identified_total_without_mechanism)
    identified_total_with_theory["evidenceAssessment"]["mechanismEvidence"].update({
        "level": "theoretical_proposition",
        "pathIdentification": "not_identified",
        "alternativeMechanismHandling": "not_addressed",
    })
    identified_total_with_theory["findings"]["mechanismTrace"] = copy.deepcopy(
        valid_mechanism["findings"]["mechanismTrace"]
    )
    theory_total_report = GateReport()
    validate_card_content(
        identified_total_with_theory, evidence_context, theory_total_report,
        "TEST", "TOTAL-EFFECT-WITH-THEORY",
    )
    assert theory_total_report.diagnostics == [], theory_total_report.diagnostics

    identified_total_with_process_clue = copy.deepcopy(identified_total_with_theory)
    identified_total_with_process_clue["evidenceAssessment"]["mechanismEvidence"].update({
        "level": "process_clue",
        "pathIdentification": "partially_identified",
    })
    process_total_report = GateReport()
    validate_card_content(
        identified_total_with_process_clue, evidence_context,
        process_total_report, "TEST", "TOTAL-EFFECT-WITH-PROCESS-CLUE",
    )
    assert process_total_report.diagnostics == [], process_total_report.diagnostics

    theory_with_partial_path = copy.deepcopy(identified_total_with_theory)
    theory_with_partial_path["evidenceAssessment"]["mechanismEvidence"].update({
        "pathIdentification": "partially_identified",
        "alternativeMechanismHandling": "distinguished",
    })
    theory_with_partial_path["interpretation"][
        "strongestCompetingExplanations"
    ] = synthetic_present_review_container(
        "explanation", "synthetic alternative", 2, 8,
        origin="coder_assessment",
    )
    theory_with_partial_path["interpretation"][
        "articleResponsesToAlternatives"
    ] = synthetic_present_review_container(
        "response", "synthetic response", 2, 8,
        origin="article_body",
    )
    theoretical_overstatement_report = GateReport()
    validate_card_content(
        theory_with_partial_path,
        evidence_context,
        theoretical_overstatement_report,
        "TEST",
        "THEORETICAL-OVERSTATEMENT",
    )
    theoretical_overstatement_codes = {
        item["code"] for item in theoretical_overstatement_report.diagnostics
    }
    assert "theoretical_mechanism_path_mismatch" in theoretical_overstatement_codes
    assert (
        "theoretical_mechanism_alternatives_overstated"
        in theoretical_overstatement_codes
    )

    process_with_distinguished_alternatives = copy.deepcopy(
        identified_total_with_process_clue
    )
    process_with_distinguished_alternatives["evidenceAssessment"][
        "mechanismEvidence"
    ]["alternativeMechanismHandling"] = "distinguished"
    process_with_distinguished_alternatives["interpretation"][
        "strongestCompetingExplanations"
    ] = synthetic_present_review_container(
        "explanation", "synthetic alternative", 2, 8,
        origin="coder_assessment",
    )
    process_with_distinguished_alternatives["interpretation"][
        "articleResponsesToAlternatives"
    ] = synthetic_present_review_container(
        "response", "synthetic response", 2, 8,
        origin="article_body",
    )
    process_overstatement_report = GateReport()
    validate_card_content(
        process_with_distinguished_alternatives,
        evidence_context,
        process_overstatement_report,
        "TEST",
        "PROCESS-CLUE-OVERSTATEMENT",
    )
    assert "process_clue_alternatives_overstated" in {
        item["code"] for item in process_overstatement_report.diagnostics
    }

    legacy_card = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    legacy_card["schemaVersion"] = "criminology-close-read-card/1.3"
    legacy_card.pop("evidenceAssessment")
    legacy_card["interpretation"]["policyChain"] = {
        "evidence": "synthetic evidence",
        "finding": "synthetic finding",
        "mechanism": "synthetic mechanism",
        "institutionalGap": "synthetic gap",
        "responsibleActor": "synthetic actor",
        "tool": "synthetic tool",
    }
    legacy_report = GateReport()
    validate_card_schema(legacy_card["schemaVersion"], legacy_report, "TEST", "LEGACY")
    assert {item["code"] for item in legacy_report.diagnostics} == {
        "card_schema_migration_required",
    }
    assert legacy_report.warnings == []
    assert legacy_evidence_dimensions(legacy_card) == {
        "empiricalInferenceLevel": "description",
        "normativeClaimStatus": "none",
    }

    legacy_normative_card = completed_contract_card(
        "normative_institutional", "none", "present", "normativity",
    )
    legacy_normative_card["schemaVersion"] = "criminology-close-read-card/1.3"
    legacy_normative_card.pop("evidenceAssessment")
    legacy_normative_card.pop("synthesisProtocol")
    legacy_normative_card["dataAndSelection"].pop("materialFamilyCodes")
    legacy_normative_card["dataAndSelection"].pop("materialFamilyOther")
    legacy_normative_card["method"].pop("analyticOperationCodes")
    legacy_normative_card["method"].pop("analyticOperationOther")
    for section in legacy_normative_card["argumentMap"]["sections"]:
        section.pop("sectionFunctionCode")
        section.pop("sectionFunctionOther")
    for move in legacy_normative_card["writingActions"]["transferableHighLevelMoves"]:
        move.pop("writingMoveCode")
        move.pop("writingMoveOther")
    legacy_normative_report = GateReport()
    validate_card_schema(
        legacy_normative_card["schemaVersion"], legacy_normative_report,
        "TEST", "LEGACY-NORMATIVE",
    )
    assert {item["code"] for item in legacy_normative_report.diagnostics} == {
        "card_schema_migration_required",
    }
    version_14_report = GateReport()
    validate_card_schema(
        "criminology-close-read-card/1.4", version_14_report,
        "TEST", "LEGACY-1.4",
    )
    assert {item["code"] for item in version_14_report.diagnostics} == {
        "card_schema_migration_required",
    }

    def completed_v2_policy() -> dict[str, Any]:
        completed = fill_placeholders(copy.deepcopy(policy_template))
        set_synthetic_html_locators(completed, 2, 8)
        return completed

    v2_policy_report = GateReport()
    validate_policy_chain(
        completed_v2_policy(),
        v2_policy_report, "TEST", "POLICY-V2", allow_legacy=False,
        context=evidence_context,
    )
    assert v2_policy_report.diagnostics == []
    assert v2_policy_report.warnings == []

    legacy_six_policy = {
        key: f"synthetic {key}" for key in LEGACY_POLICY_CHAIN_CORE_FIELDS
    }
    legacy_six_policy_report = GateReport()
    validate_policy_chain(
        legacy_six_policy, legacy_six_policy_report, "TEST", "POLICY-V1-SIX",
        allow_legacy=True,
    )
    assert legacy_six_policy_report.diagnostics == []
    assert {item["code"] for item in legacy_six_policy_report.warnings} == {
        "policy_chain_legacy_unversioned",
    }

    legacy_extended_policy = {
        key: f"synthetic {key}" for key in LEGACY_POLICY_CHAIN_EXTENDED_FIELDS
    }
    legacy_extended_policy_report = GateReport()
    validate_policy_chain(
        legacy_extended_policy, legacy_extended_policy_report,
        "TEST", "POLICY-V1-EXTENDED", allow_legacy=True,
    )
    assert legacy_extended_policy_report.diagnostics == []
    assert {item["code"] for item in legacy_extended_policy_report.warnings} == {
        "policy_chain_legacy_unversioned",
    }

    legacy_extended_policy_with_empty_optionals = dict(legacy_extended_policy)
    for key in LEGACY_POLICY_CHAIN_EXTENDED_FIELDS - LEGACY_POLICY_CHAIN_CORE_FIELDS:
        legacy_extended_policy_with_empty_optionals[key] = ""
    legacy_extended_empty_report = GateReport()
    validate_policy_chain(
        legacy_extended_policy_with_empty_optionals,
        legacy_extended_empty_report,
        "TEST",
        "POLICY-V1-EXTENDED-EMPTY-OPTIONALS",
        allow_legacy=True,
    )
    assert legacy_extended_empty_report.diagnostics == []
    assert {
        item["code"] for item in legacy_extended_empty_report.warnings
    } == {"policy_chain_legacy_unversioned"}

    explicit_v1_policy = dict(legacy_extended_policy)
    explicit_v1_policy["policyChainVersion"] = POLICY_CHAIN_V1
    explicit_v1_policy_report = GateReport()
    validate_policy_chain(
        explicit_v1_policy, explicit_v1_policy_report,
        "TEST", "POLICY-V1-EXPLICIT", allow_legacy=True,
    )
    assert explicit_v1_policy_report.diagnostics == []
    assert {item["code"] for item in explicit_v1_policy_report.warnings} == {
        "policy_chain_legacy_version",
    }

    incomplete_v2_policy = completed_v2_policy()
    incomplete_v2_policy["nineItemArgument"].pop("reviewAndExit")
    incomplete_v2_policy_report = GateReport()
    validate_policy_chain(
        incomplete_v2_policy, incomplete_v2_policy_report,
        "TEST", "POLICY-V2-INCOMPLETE", allow_legacy=False,
        context=evidence_context,
    )
    assert {item["code"] for item in incomplete_v2_policy_report.diagnostics} == {
        "policy_chain_v2_argument_shape_invalid",
    }

    def evidence_codes(candidate: Mapping[str, Any]) -> set[str]:
        candidate_report = GateReport()
        validate_card_content(
            candidate, evidence_context, candidate_report, "TEST", "NEGATIVE",
        )
        return {item["code"] for item in candidate_report.diagnostics}

    v2_policy_card = completed_contract_card(
        "normative_institutional", "none", "present", "normativity",
    )
    v2_policy_card["interpretation"]["policyChain"] = completed_v2_policy()
    v2_policy_card_report = GateReport()
    validate_card_content(
        v2_policy_card, evidence_context, v2_policy_card_report,
        "TEST", "POLICY-V2-CARD",
    )
    assert v2_policy_card_report.diagnostics == []
    assert v2_policy_card_report.warnings == []

    absent_policy_card = copy.deepcopy(v2_policy_card)
    absent_policy_card["interpretation"]["policyChain"]["nineItemArgument"][
        "evaluation"
    ] = "正文未报告政策评价的指标、时点与比较基准"
    absent_policy_card["interpretation"]["policyChain"]["nineItemEvidence"][
        "evaluation"
    ] = {
        "status": "absent",
        "locators": [],
        "absenceCode": "not_reported_in_article_body",
        "absenceReason": "通读政策建议部分后未见评价设计",
        "absenceBasisLocators": [{"block": 2, "blockEnd": 8}],
    }
    absent_policy_report = GateReport()
    validate_card_content(
        absent_policy_card, evidence_context, absent_policy_report,
        "TEST", "POLICY-V2-ABSENT",
    )
    assert absent_policy_report.diagnostics == [], absent_policy_report.diagnostics

    missing_policy_locator = copy.deepcopy(v2_policy_card)
    missing_policy_locator["interpretation"]["policyChain"][
        "nineItemEvidence"
    ]["evaluation"]["locators"] = []
    assert "card_locators_missing" in evidence_codes(missing_policy_locator)

    mismatched_policy_absence = copy.deepcopy(absent_policy_card)
    mismatched_policy_absence["interpretation"]["policyChain"][
        "nineItemArgument"
    ]["evaluation"] = "尚无评价设计"
    assert "policy_chain_absent_text_mismatch" in evidence_codes(
        mismatched_policy_absence
    )

    policy_without_normative_claim = copy.deepcopy(v2_policy_card)
    policy_without_normative_claim["evidenceAssessment"][
        "normativeClaimStatus"
    ] = "none"
    policy_without_normative_claim["researchContract"]["claimLevel"] = "none"
    policy_without_normative_claim["researchContract"]["normativeCriteria"] = []
    assert "policy_chain_without_normative_claim" in evidence_codes(
        policy_without_normative_claim
    )

    legacy_policy_card = copy.deepcopy(v2_policy_card)
    legacy_policy_card["interpretation"]["policyChain"] = copy.deepcopy(
        legacy_extended_policy
    )
    legacy_policy_card_report = GateReport()
    validate_card_content(
        legacy_policy_card, evidence_context, legacy_policy_card_report,
        "TEST", "POLICY-V1-CARD",
    )
    assert {item["code"] for item in legacy_policy_card_report.diagnostics} == {
        "policy_chain_legacy_shape_forbidden",
    }
    assert legacy_policy_card_report.warnings == []

    bare_review_array = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    bare_review_array["method"]["reportingOmissions"] = []
    assert "review_container_shape_invalid" in evidence_codes(bare_review_array)

    located_absence = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    located_absence["dataAndSelection"]["inclusionRules"] = (
        synthetic_absent_review_container(
            2, 8, absence_code="not_reported_in_article_body",
        )
    )
    assert evidence_codes(located_absence) == set()

    unlocated_absence = copy.deepcopy(located_absence)
    unlocated_absence["dataAndSelection"]["inclusionRules"][
        "absenceBasisLocators"
    ] = []
    assert "card_locators_missing" in evidence_codes(unlocated_absence)

    missing_absence_reason = copy.deepcopy(located_absence)
    missing_absence_reason["dataAndSelection"]["inclusionRules"][
        "absenceReason"
    ] = None
    assert "review_container_absence_reason_invalid" in evidence_codes(
        missing_absence_reason
    )

    dual_origin_fields = (
        ("dataAndSelection", "measurementErrorRisks"),
        ("dataAndSelection", "selectionBiasRisks"),
        ("dataAndSelection", "sensitivePopulationRisks"),
        ("method", "identificationAssumptions"),
        ("findings", "nullOrUnexpectedFindings"),
        ("findings", "negativeCasesOrCounterexamples"),
        ("interpretation", "remainingUncertainty"),
        ("interpretation", "scopeConditions"),
        ("interpretation", "externalValidityLimits"),
    )
    for section_name, field_name in dual_origin_fields:
        for origin in ("article_body", "coder_assessment"):
            dual_origin_card = completed_contract_card(
                "empirical_quantitative", "description", "none", "description",
            )
            dual_origin_card[section_name][field_name]["items"][0][
                "origin"
            ] = origin
            assert "review_container_item_origin_invalid" not in evidence_codes(
                dual_origin_card
            )

    invalid_origin = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    invalid_origin["method"]["reportingOmissions"]["items"][0][
        "origin"
    ] = "article_body"
    assert "review_container_item_origin_invalid" in evidence_codes(invalid_origin)

    mixed_presence_absence = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    mixed_presence_absence["argumentMap"]["claimEvidenceGaps"].update({
        "absenceCode": "none_identified_after_review",
        "absenceReason": "synthetic invalid mixed state",
    })
    assert "review_container_present_payload_invalid" in evidence_codes(
        mixed_presence_absence
    )

    missing_assessment = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    missing_assessment.pop("evidenceAssessment")
    assert "evidence_assessment_missing" in evidence_codes(missing_assessment)

    invalid_guidance = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    invalid_guidance["evidenceAssessment"]["fieldGuidance"].pop(
        "pathIdentification"
    )
    assert "evidence_assessment_guidance_invalid" in evidence_codes(
        invalid_guidance
    )

    invalid_mode = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    invalid_mode["evidenceAssessment"]["evidenceMode"] = "historical_guess"
    assert "evidence_assessment_value_invalid" in evidence_codes(invalid_mode)

    missing_mode_tags = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    missing_mode_tags["evidenceAssessment"].pop("evidenceModeTags")
    assert "evidence_mode_tags_invalid" in evidence_codes(missing_mode_tags)

    invalid_mode_tag = completed_contract_card(
        "conceptual_theoretical", "none", "none", "none",
    )
    invalid_mode_tag["evidenceAssessment"]["evidenceModeTags"] = ["historical_guess"]
    assert "evidence_mode_tag_invalid" in evidence_codes(invalid_mode_tag)

    duplicate_mode_tags = completed_contract_card(
        "conceptual_theoretical", "description", "none", "description",
        ("empirical_quantitative",),
    )
    duplicate_mode_tags["evidenceAssessment"]["evidenceModeTags"] = [
        "empirical_quantitative", "empirical_quantitative",
    ]
    assert "evidence_mode_tags_duplicate" in evidence_codes(duplicate_mode_tags)

    primary_repeated_as_mode_tag = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    primary_repeated_as_mode_tag["evidenceAssessment"]["evidenceModeTags"] = [
        "empirical_quantitative",
    ]
    assert "evidence_mode_primary_repeated_as_tag" in evidence_codes(
        primary_repeated_as_mode_tag
    )

    inactive_synthesis_content = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    inactive_synthesis_content["synthesisProtocol"]["searchStrategy"] = (
        "synthetic unused strategy"
    )
    assert "synthesis_protocol_inactive_content" in evidence_codes(
        inactive_synthesis_content
    )

    empirical_without_level = completed_contract_card(
        "empirical_quantitative", "none", "none", "none",
    )
    assert "empirical_mode_without_inference_level" in evidence_codes(empirical_without_level)

    normative_without_claim = completed_contract_card(
        "normative_institutional", "none", "none", "none",
    )
    assert "normative_mode_without_normative_claim" in evidence_codes(normative_without_claim)

    normative_without_criteria = completed_contract_card(
        "normative_institutional", "none", "present", "normativity",
    )
    normative_without_criteria["researchContract"]["normativeCriteria"] = []
    assert "normative_criteria_missing" in evidence_codes(normative_without_criteria)

    empirical_without_denominator = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    empirical_without_denominator["dataAndSelection"].pop("sampleSizeAndDenominator")
    assert "card_field_missing" in evidence_codes(empirical_without_denominator)

    synthesis_without_empirical_fields = completed_contract_card(
        "evidence_synthesis", "description", "none", "description",
    )
    assert "targetPopulation" not in synthesis_without_empirical_fields["researchContract"]
    assert "samplingFrame" not in synthesis_without_empirical_fields["dataAndSelection"]
    assert "missingDataTreatment" not in synthesis_without_empirical_fields["dataAndSelection"]
    assert "ethicsAndConsent" not in synthesis_without_empirical_fields["dataAndSelection"]
    assert evidence_codes(synthesis_without_empirical_fields) == set()

    synthesis_without_method = copy.deepcopy(synthesis_without_empirical_fields)
    synthesis_without_method["synthesisProtocol"].pop("synthesisMethod")
    assert "card_field_missing" in evidence_codes(synthesis_without_method)

    synthesis_wrong_status = copy.deepcopy(synthesis_without_empirical_fields)
    synthesis_wrong_status["synthesisProtocol"]["status"] = "not_applicable"
    assert "synthesis_protocol_status_mismatch" in evidence_codes(
        synthesis_wrong_status
    )

    synthesis_with_empirical_material = completed_contract_card(
        "evidence_synthesis", "association", "none", "association",
        ("empirical_quantitative",),
    )
    synthesis_with_empirical_material["dataAndSelection"].pop("ethicsAndConsent")
    assert "card_field_missing" in evidence_codes(synthesis_with_empirical_material)

    conceptual_empirical_without_reporting = completed_contract_card(
        "conceptual_theoretical", "description", "none", "description",
    )
    conceptual_empirical_codes = evidence_codes(
        conceptual_empirical_without_reporting
    )
    assert "empirical_inference_without_capable_mode" in conceptual_empirical_codes

    normative_empirical_without_reporting = completed_contract_card(
        "normative_institutional", "association", "present", "association",
    )
    normative_empirical_codes = evidence_codes(
        normative_empirical_without_reporting
    )
    assert "empirical_inference_without_capable_mode" in normative_empirical_codes

    missing_material_codes = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    missing_material_codes["dataAndSelection"]["materialFamilyCodes"] = []
    assert "controlled_code_list_missing" in evidence_codes(missing_material_codes)

    invalid_operation_code = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    invalid_operation_code["method"]["analyticOperationCodes"] = ["deep_reading"]
    assert "controlled_code_invalid" in evidence_codes(invalid_operation_code)

    duplicate_operation_codes = completed_contract_card(
        "empirical_quantitative", "description", "none", "description",
    )
    duplicate_operation_codes["method"]["analyticOperationCodes"] = [
        "descriptive_estimation", "descriptive_estimation",
    ]
    assert "controlled_code_duplicate" in evidence_codes(
        duplicate_operation_codes
    )

    invalid_section_code = completed_contract_card(
        "conceptual_theoretical", "none", "none", "none",
    )
    invalid_section_code["argumentMap"]["sections"][0][
        "sectionFunctionCode"
    ] = "background_only"
    assert "controlled_code_invalid" in evidence_codes(invalid_section_code)

    unexplained_other_move = completed_contract_card(
        "conceptual_theoretical", "none", "none", "none",
    )
    unexplained_other_move["writingActions"]["transferableHighLevelMoves"][0].update({
        "writingMoveCode": "other_specified",
        "writingMoveOther": None,
    })
    assert "controlled_code_other_detail_missing" in evidence_codes(
        unexplained_other_move
    )

    explained_other_move = copy.deepcopy(unexplained_other_move)
    explained_other_move["writingActions"]["transferableHighLevelMoves"][0][
        "writingMoveOther"
    ] = "synthetic functional move"
    assert evidence_codes(explained_other_move) == set()

    code_without_original_move = completed_contract_card(
        "conceptual_theoretical", "none", "none", "none",
    )
    code_without_original_move["writingActions"]["transferableHighLevelMoves"][0][
        "move"
    ] = ""
    assert "card_entry_field_missing" in evidence_codes(code_without_original_move)

    causal_without_comparator = completed_contract_card(
        "empirical_quantitative", "causality", "none", "causality",
    )
    causal_without_comparator["method"].pop("comparisonOrCounterfactual")
    assert "card_field_missing" in evidence_codes(causal_without_comparator)

    identified_without_causal_operation = copy.deepcopy(
        identified_total_without_mechanism
    )
    identified_without_causal_operation["method"]["analyticOperationCodes"] = [
        "association_modeling",
    ]
    assert "identified_total_effect_design_missing" in evidence_codes(
        identified_without_causal_operation
    )

    identified_without_assumptions = copy.deepcopy(
        identified_total_without_mechanism
    )
    identified_without_assumptions["method"]["identificationAssumptions"] = (
        synthetic_absent_review_container(
            2, 8, absence_code="not_reported_in_article_body",
        )
    )
    assert "identified_total_effect_assumptions_missing" in evidence_codes(
        identified_without_assumptions
    )

    identified_without_robustness = copy.deepcopy(
        identified_total_without_mechanism
    )
    identified_without_robustness["method"]["robustnessOrTriangulation"] = (
        synthetic_absent_review_container(
            2, 8, absence_code="not_reported_in_article_body",
        )
    )
    assert "identified_total_effect_robustness_missing" in evidence_codes(
        identified_without_robustness
    )

    mechanism_without_path_identification = copy.deepcopy(valid_mechanism)
    mechanism_without_path_identification["evidenceAssessment"][
        "mechanismEvidence"
    ]["pathIdentification"] = "not_identified"
    path_codes = evidence_codes(mechanism_without_path_identification)
    assert "mechanism_inference_path_unidentified" in path_codes
    assert "mechanism_explanation_path_incomplete" in path_codes

    mechanism_with_one_wide_trace = copy.deepcopy(valid_mechanism)
    mechanism_with_one_wide_trace["findings"]["mechanismTrace"] = [{
        "actorOrCondition": "synthetic condition",
        "actionOrProcess": "synthetic process",
        "intermediateTrace": "synthetic trace",
        "outcome": "synthetic outcome",
        "locators": [{"block": 2, "blockEnd": 8}],
    }]
    assert "mechanism_explanation_trace_independence_missing" in evidence_codes(
        mechanism_with_one_wide_trace
    )

    mechanism_with_repeated_wide_trace = copy.deepcopy(valid_mechanism)
    repeated_trace = {
        "actorOrCondition": "synthetic condition",
        "actionOrProcess": "synthetic process",
        "intermediateTrace": "synthetic trace",
        "outcome": "synthetic outcome",
        "locators": [{"block": 2, "blockEnd": 8}],
    }
    mechanism_with_repeated_wide_trace["findings"]["mechanismTrace"] = [
        copy.deepcopy(repeated_trace), copy.deepcopy(repeated_trace),
    ]
    assert "mechanism_explanation_trace_independence_missing" in evidence_codes(
        mechanism_with_repeated_wide_trace
    )

    mechanism_with_reordered_same_trace = copy.deepcopy(valid_mechanism)
    same_locations = [
        {"block": 2, "blockEnd": 3},
        {"block": 6, "blockEnd": 8},
    ]
    mechanism_with_reordered_same_trace["findings"]["mechanismTrace"] = [
        {
            "actorOrCondition": "synthetic first condition",
            "actionOrProcess": "synthetic first process",
            "intermediateTrace": "synthetic first trace",
            "outcome": "synthetic intermediate outcome",
            "locators": copy.deepcopy(same_locations),
        },
        {
            "actorOrCondition": "synthetic second condition",
            "actionOrProcess": "synthetic second process",
            "intermediateTrace": "synthetic second trace",
            "outcome": "synthetic outcome",
            "locators": list(reversed(copy.deepcopy(same_locations))),
        },
    ]
    assert "mechanism_explanation_trace_independence_missing" in evidence_codes(
        mechanism_with_reordered_same_trace
    )

    mechanism_with_listed_alternative = copy.deepcopy(valid_mechanism)
    mechanism_with_listed_alternative["evidenceAssessment"][
        "mechanismEvidence"
    ]["alternativeMechanismHandling"] = "listed"
    mechanism_with_listed_alternative["interpretation"][
        "articleResponsesToAlternatives"
    ] = synthetic_absent_review_container(
        2, 8, absence_code="not_reported_in_article_body",
    )
    assert "mechanism_explanation_competing_test_missing" in evidence_codes(
        mechanism_with_listed_alternative
    )

    incomplete_causal_mechanism = copy.deepcopy(valid_causal_mechanism)
    incomplete_causal_mechanism["evidenceAssessment"]["mechanismEvidence"].update({
        "totalEffectIdentification": "not_identified",
        "pathIdentification": "partially_identified",
        "alternativeMechanismHandling": "listed",
    })
    incomplete_codes = evidence_codes(incomplete_causal_mechanism)
    assert "causal_inference_total_effect_unidentified" in incomplete_codes
    assert "causal_mechanism_identification_incomplete" in incomplete_codes

    none_with_trace = completed_contract_card(
        "empirical_qualitative", "description", "none", "description",
    )
    none_with_trace["findings"]["mechanismTrace"] = copy.deepcopy(
        valid_mechanism["findings"]["mechanismTrace"]
    )
    assert "mechanism_none_trace_mismatch" in evidence_codes(none_with_trace)

    assert count_completed_journals({
        "complete": {"complete": True},
        "pending-1": {"complete": False},
        "pending-2": {"complete": False},
        "pending-3": {"complete": False},
        "pending-4": {"complete": False},
        "pending-5": {"complete": False},
        "pending-6": {"complete": False},
    }) == 1
    with tempfile.TemporaryDirectory(prefix="criminology-close-read-gate-") as temporary:
        root = Path(temporary).resolve()
        empty_sources = root / "empty-sources"
        empty_cards = root / "empty-cards"
        empty_sources.mkdir()
        empty_cards.mkdir()

        base_window = {
            "start": "2021-01-01", "end": "2025-12-31",
            "completePublicationYears": [2021, 2022, 2023, 2024, 2025],
            "targetPerJournal": DEFAULT_TARGET_PER_JOURNAL,
            "targetPerYear": TARGET_PER_YEAR,
            "representativePerYear": REPRESENTATIVE_PER_YEAR,
            "diversityPerYear": DIVERSITY_PER_YEAR,
        }
        window_report = GateReport()
        years, start, end = validate_primary_window(base_window, DEFAULT_TARGET_PER_JOURNAL, window_report)
        assert not window_report.diagnostics and years == [2021, 2022, 2023, 2024, 2025]
        assert start == date(2021, 1, 1) and end == date(2025, 12, 31)
        for mutation, expected_code in (
            ({"completePublicationYears": [2021, 2023, 2022, 2024, 2025]}, "primary_window_years_nonconsecutive"),
            ({"completePublicationYears": [2021, 2022, 2023, 2024, 2024]}, "primary_window_years_nonconsecutive"),
            ({"start": "2021-02-01"}, "primary_window_not_full_years"),
            ({"end": "2025-11-30"}, "primary_window_not_full_years"),
            ({"start": "2020-01-01", "end": "2024-12-31"}, "primary_window_years_mismatch"),
        ):
            candidate_window = dict(base_window)
            candidate_window.update(mutation)
            candidate_report = GateReport()
            validate_primary_window(candidate_window, DEFAULT_TARGET_PER_JOURNAL, candidate_report)
            assert expected_code in {item["code"] for item in candidate_report.diagnostics}

        argument_values = deterministic_selector.ARGUMENT_FUNCTION_VALUES
        method_values = deterministic_selector.METHOD_PRIMARY_VALUES
        card_final_codes = final_review_codes(
            {
                "researchContract": {"claimLevel": "description"},
                "argumentMap": {"argumentFunctionPrimary": argument_values[1]},
                "method": {"methodPrimary": method_values[1]},
            },
            {
                "eligibilityStatus": "included",
                "argumentFunctionPrimary": argument_values[0],
                "methodPrimary": method_values[0],
            },
        )
        assert card_final_codes["argumentFunctionPrimary"] == argument_values[1]
        assert card_final_codes["methodPrimary"] == method_values[1]
        balanced_pairs = [
            ReviewPair(
                primary={"argumentFunctionPrimary": argument_values[index // 2], "methodPrimary": method_values[index // 2]},
                independent={
                    "argumentFunctionPrimary": argument_values[1] if index == 5 else argument_values[index // 2],
                    "methodPrimary": method_values[1] if index == 5 else method_values[index // 2],
                },
            )
            for index in range(6)
        ]
        for field_name in CLASSIFICATION_RELIABILITY_FIELDS:
            metric, kappa = compute_reliability(balanced_pairs, field_name)
            assert metric["agreementRate"] == round(5 / 6, 6)
            assert kappa is not None and math.isclose(kappa, 0.75)

        below_threshold_pairs = copy.deepcopy(balanced_pairs)
        for field_name in CLASSIFICATION_RELIABILITY_FIELDS:
            below_threshold_pairs[4].independent[field_name] = (
                below_threshold_pairs[3].primary[field_name]
            )
        reliability_report = GateReport()
        failed_reliability = summarize_journal_reliability(
            below_threshold_pairs,
            CLASSIFICATION_AGREEMENT_MINIMUM,
            COHENS_KAPPA_MINIMUM,
            reliability_report,
            "TEST-JOURNAL",
            6,
        )
        reliability_codes = {item["code"] for item in reliability_report.diagnostics}
        assert failed_reliability["passed"] is False
        assert failed_reliability["minimumClassificationAgreement"] == round(4 / 6, 6)
        assert failed_reliability["minimumCohensKappa"] == 0.5
        assert "journal_classification_agreement_below_threshold" in reliability_codes
        assert "journal_kappa_below_threshold" in reliability_codes
        degenerate = [ReviewPair(
            primary={"argumentFunctionPrimary": argument_values[0]},
            independent={"argumentFunctionPrimary": argument_values[0]},
        ) for _ in range(6)]
        degenerate_metric, degenerate_kappa = compute_reliability(degenerate, "argumentFunctionPrimary")
        assert degenerate_kappa is None and degenerate_metric["estimable"] is False

        locator_context = LocatorContext("html", 10, 2, 8)
        assert valid_locator("blocks 1-10", locator_context) is False
        assert valid_article_body_locator({"block": 2, "blockEnd": 8}, locator_context) is True
        assert valid_article_body_locator({"block": 1, "blockEnd": 8}, locator_context) is False
        body_coverage_report = GateReport()
        validate_article_body_coverage(
            [{"blockStart": 1, "blockEnd": 10}], "negative", locator_context,
            body_coverage_report, "TEST", "A",
        )
        assert "coverage_locator_not_complete" in {
            item["code"] for item in body_coverage_report.diagnostics
        }
        out_of_bounds_report = GateReport()
        validate_full_document_coverage(
            [{"blockStart": 1, "blockEnd": 11}], "negative", locator_context,
            out_of_bounds_report, "TEST", "A",
        )
        assert "coverage_locator_invalid" in {item["code"] for item in out_of_bounds_report.diagnostics}
        unordered_report = GateReport()
        validate_full_document_coverage(
            [{"blockStart": 6, "blockEnd": 10}, {"blockStart": 1, "blockEnd": 5}],
            "negative", locator_context, unordered_report, "TEST", "A",
        )
        unordered_codes = {item["code"] for item in unordered_report.diagnostics}
        assert "coverage_locator_order_invalid" in unordered_codes
        timing_report = GateReport()
        validate_two_reading_passes({"reading": {
            "readingStatus": "close_read", "readerId": "R",
            "startedAt": "2026-09-01T00:00:00+08:00", "completedAt": "2026-09-01T04:00:00+08:00",
            "coveragePass": {
                "startedAt": "2026-09-01T02:00:00+08:00", "completedAt": "2026-09-01T03:00:00+08:00",
                "completed": True, "documentCoverage": [{"blockStart": 1, "blockEnd": 10}],
                "titleAndAbstractRead": True, "bodyRead": True, "conclusionRead": True,
                "tablesAndFigures": "not_applicable", "notes": "read", "appendices": "not_applicable",
                "missingOrUnreadableParts": [],
            },
            "analyticPass": {
                "startedAt": "2026-09-01T01:00:00+08:00", "completedAt": "2026-09-01T01:30:00+08:00",
                "completed": True, "articleBodyCoverage": [{"blockStart": 2, "blockEnd": 8}],
                "allSubstantiveNotesHaveLocators": True, "automaticSummaryUsedAsSubstitute": False,
            },
        }}, locator_context, timing_report, "TEST", "A", "c" * 64)
        assert "reading_pass_sequence_invalid" in {item["code"] for item in timing_report.diagnostics}

        chronology_card = {"reading": {
            "startedAt": "2026-09-09T10:37:00+08:00",
            "coveragePass": {"startedAt": "2026-09-09T10:37:00+08:00"},
            "analyticPass": {"startedAt": "2026-09-09T10:45:00+08:00"},
        }}
        chronology_report = GateReport()
        validate_acquisition_reading_timing({"acquiredAt": "2026-09-09T02:36:21Z"}, chronology_card, chronology_report, "TEST", "A")
        assert not chronology_report.diagnostics
        invalid_chronology = GateReport()
        validate_acquisition_reading_timing({"acquiredAt": "2026-09-09T10:40:00+08:00"}, chronology_card, invalid_chronology, "TEST", "A")
        assert "reading_before_acquisition" in {item["code"] for item in invalid_chronology.diagnostics}
        missing_acquisition = GateReport()
        validate_acquisition_reading_timing({}, chronology_card, missing_acquisition, "TEST", "A")
        assert "acquisition_timestamp_invalid" in {item["code"] for item in missing_acquisition.diagnostics}
        future_reading = copy.deepcopy(chronology_card)
        future_reading["reading"]["completedAt"] = "2026-09-09T15:21:59+08:00"
        future_report = GateReport()
        validate_acquisition_reading_timing(
            {"acquiredAt": "2026-09-09T02:36:21Z"}, future_reading, future_report, "TEST", "A",
            observed_now=datetime.fromisoformat("2026-09-09T04:45:41+00:00"),
        )
        assert "reading_timestamp_in_future" in {item["code"] for item in future_report.diagnostics}

        def valid_scope_reading() -> dict[str, Any]:
            return {"reading": {
                "readingStatus": "close_read", "readerId": "R",
                "startedAt": "2026-09-01T00:00:00+08:00",
                "completedAt": "2026-09-01T04:00:00+08:00",
                "coveragePass": {
                    "startedAt": "2026-09-01T00:00:00+08:00",
                    "completedAt": "2026-09-01T02:00:00+08:00",
                    "completed": True,
                    "documentCoverage": [{"blockStart": 1, "blockEnd": 10}],
                    "titleAndAbstractRead": True, "bodyRead": True,
                    "conclusionRead": True, "tablesAndFigures": "read",
                    "notes": "read", "appendices": "not_applicable",
                    "missingOrUnreadableParts": [],
                },
                "analyticPass": {
                    "startedAt": "2026-09-01T02:00:00+08:00",
                    "completedAt": "2026-09-01T04:00:00+08:00",
                    "completed": True, "analysisScope": ANALYTIC_SCOPE,
                    "excludedMaterialCategories": sorted(
                        REQUIRED_EXCLUDED_MATERIAL_CATEGORIES
                    ),
                    "articleBodyCoverage": [{"blockStart": 2, "blockEnd": 8}],
                    "allSubstantiveNotesHaveLocators": True,
                    "automaticSummaryUsedAsSubstitute": False,
                    "locatorReview": {
                        "articleBodySha256": "c" * 64,
                        "locatedEntryCount": 0,
                        "locatorCount": 0,
                        "numericSourceUnitLocatorsChecked": True,
                        "semanticAnchorsChecked": True,
                        "reviewedBy": "R",
                        "reviewedAt": "2026-09-01T03:30:00+08:00",
                    },
                },
            }}

        valid_scope_report = GateReport()
        validate_two_reading_passes(
            valid_scope_reading(), locator_context, valid_scope_report, "TEST", "A",
            "c" * 64,
        )
        assert valid_scope_report.diagnostics == []

        scope_mutations = (
            (
                lambda payload: payload["reading"]["analyticPass"].pop("analysisScope"),
                "analytic_scope_invalid",
            ),
            (
                lambda payload: payload["reading"]["analyticPass"].update({
                    "analysisScope": "whole_document",
                }),
                "analytic_scope_invalid",
            ),
            (
                lambda payload: payload["reading"]["analyticPass"].update({
                    "excludedMaterialCategories": sorted(
                        REQUIRED_EXCLUDED_MATERIAL_CATEGORIES
                        - {"abstract_and_keywords"}
                    ),
                }),
                "analytic_excluded_material_incomplete",
            ),
            (
                lambda payload: payload["reading"]["analyticPass"].update({
                    "excludedMaterialCategories": sorted(
                        REQUIRED_EXCLUDED_MATERIAL_CATEGORIES
                    ) + ["title_and_byline"],
                }),
                "analytic_excluded_material_duplicate",
            ),
            (
                lambda payload: payload["reading"]["analyticPass"].update({
                    "excludedMaterialCategories": sorted(
                        REQUIRED_EXCLUDED_MATERIAL_CATEGORIES
                    ) + ["in_body_tables_and_figures"],
                }),
                "analytic_excluded_material_unknown",
            ),
        )
        for mutation, expected_code in scope_mutations:
            payload = valid_scope_reading()
            mutation(payload)
            scope_report = GateReport()
            validate_two_reading_passes(
                payload, locator_context, scope_report, "TEST", "A",
                "c" * 64,
            )
            assert expected_code in {item["code"] for item in scope_report.diagnostics}

        exact_threshold_pairs: list[ReviewPair] = []
        for category_index in range(3):
            for item_index in range(10):
                secondary_index = (category_index + 1) % 3 if item_index < 2 else category_index
                exact_threshold_pairs.append(ReviewPair(
                    primary={"argumentFunctionPrimary": argument_values[category_index]},
                    independent={"argumentFunctionPrimary": argument_values[secondary_index]},
                ))
        exact_metric, exact_kappa = compute_reliability(exact_threshold_pairs, "argumentFunctionPrimary")
        assert exact_metric["agreementRate"] == 0.8
        assert exact_kappa is not None and math.isclose(exact_kappa, 0.7)

        short_html = root / "short.html"
        short_html.write_text(
            "<html><head><title>Wrong title</title><script>" + ("SCRIPT_PADDING" * 1000)
            + "</script></head><body><nav>" + ("NAV_PADDING" * 1000)
            + "</nav><article><h1>Wrong title</h1><p>short body</p></article></body></html>",
            encoding="utf-8",
        )
        short_observation = inspect_html_text_integrity(
            short_html, "Expected title", max_html_bytes=DEFAULT_MAX_HTML_BYTES,
        )
        assert short_observation.body_non_whitespace_chars < MINIMUM_BODY_CHAR_COUNT
        assert short_observation.extent_count < MINIMUM_HTML_BLOCK_COUNT
        assert short_observation.title_match is False
        assert "SCRIPT_PADDING" not in json.dumps(observation_integrity_payload(short_observation))
        missing_card_report = GateReport()
        missing_complete, _, _, _ = validate_reading_card(
            {"closeReadCardPath": "missing-card.json"}, "A", "TEST", "SEG",
            "0" * 64, short_observation, empty_cards, DEFAULT_MAX_CARD_BYTES,
            missing_card_report,
        )
        assert missing_complete is False
        assert "close_read_card_path_invalid" in {item["code"] for item in missing_card_report.diagnostics}
        long_abstract = root / "long-abstract.html"
        long_abstract.write_text(
            "<html><head><title>Long Abstract</title></head><body><article><h1>Long Abstract</h1>"
            "<h2>Abstract</h2><p>" + ("preview only " * 2000) + "</p><p>Key words: test</p>"
            "</article></body></html>", encoding="utf-8",
        )
        long_abstract_observation = inspect_html_text_integrity(
            long_abstract, "Long Abstract", max_html_bytes=DEFAULT_MAX_HTML_BYTES,
        )
        assert long_abstract_observation.document_non_whitespace_chars > MINIMUM_BODY_CHAR_COUNT
        assert long_abstract_observation.body_non_whitespace_chars == 0
        assert long_abstract_observation.segmentation_status == "manual_review"

        numbered_abstract_preview = segment_article_body([
            "摘要：" + ("长摘要材料。" * 350)
            + "\n一、这是摘要内的编号枚举，不是正文起点。",
            "关键词：摘要；试读",
            "参考文献\n[1] Preview-only false tail marker.",
        ])
        assert numbered_abstract_preview.status == "manual_review"
        assert numbered_abstract_preview.body_text == ""
        numbered_preview_without_keywords = segment_article_body([
            "摘要：" + ("长摘要材料。" * 350)
            + "\n一、摘要内枚举\n二、仍是摘要内枚举",
            "参考文献\n[1] Preview-only false tail marker.",
        ])
        assert numbered_preview_without_keywords.status == "manual_review"
        assert numbered_preview_without_keywords.reason == "keyword_boundary_not_established"

        # Real Chinese journal layouts may use bracketed reference headings or
        # a terminal English abstract without a colon.  Both are explicit tail
        # boundaries; neither relaxes the requirement for a real body heading.
        bracketed_tail = segment_article_body([
            "摘要：合成边界。\n关键词：测试。\n一、问题的提出\n" + ("正文材料。" * 300),
            "二、分析\n" + ("分析材料。" * 300),
            "五、结语\n" + ("终篇材料。" * 120),
            "【参考文献】\n[1] Synthetic reference.",
        ])
        assert bracketed_tail.status == "pass" and bracketed_tail.tail_start_unit == 4
        english_tail = segment_article_body([
            "摘要：合成边界。\n关键词：测试。\n一、问题的提出\n" + ("正文材料。" * 300),
            "二、分析\n" + ("分析材料。" * 300),
            "五、结语\n" + ("终篇材料。" * 120),
            "Abstract This is terminal English front matter for the same article.",
        ])
        assert english_tail.status == "pass" and english_tail.tail_start_unit == 4

        if shutil.which("pdfinfo") and shutil.which("pdftotext"):
            pdf_path = root / "synthetic.pdf"
            write_synthetic_pdf(pdf_path, "Synthetic PDF Integrity Study")
            files_before = {item.name for item in root.iterdir()}
            pdf_observation = inspect_pdf_text_integrity(
                pdf_path, "Synthetic PDF Integrity Study",
                pdfinfo_timeout=10, pdftotext_timeout=10,
                max_output_bytes=DEFAULT_MAX_EXTRACTED_BYTES,
            )
            files_after = {item.name for item in root.iterdir()}
            assert files_before == files_after and not any(name.endswith(".txt") for name in files_after)
            assert pdf_observation.extent_count == 4
            assert pdf_observation.body_non_whitespace_chars >= MINIMUM_BODY_CHAR_COUNT
            assert pdf_observation.title_match and pdf_observation.opening_complete
            wrong_title_observation = inspect_pdf_text_integrity(
                pdf_path, "A Title That Is Not Present",
                pdfinfo_timeout=10, pdftotext_timeout=10,
                max_output_bytes=DEFAULT_MAX_EXTRACTED_BYTES,
            )
            assert wrong_title_observation.title_match is False
            blank_middle_pdf = root / "blank-middle.pdf"
            write_synthetic_pdf(blank_middle_pdf, "Synthetic PDF Integrity Study", blank_page=3)
            blank_middle = inspect_pdf_text_integrity(
                blank_middle_pdf, "Synthetic PDF Integrity Study",
                pdfinfo_timeout=10, pdftotext_timeout=10,
                max_output_bytes=DEFAULT_MAX_EXTRACTED_BYTES,
            )
            assert blank_middle.middle_complete is False

        template_result = validate_corpus(
            manifest_template_path, empty_sources, empty_cards, **validation_options(),
        )
        assert template_result["status"] == "provisional"
        assert template_result["formalAggregationAllowed"] is False
        assert template_result["recordCount"] == 0
        assert template_result["manifestSha256"] == sha256_file(manifest_template_path)

        legacy_manifest = load_json_object(manifest_template_path)
        legacy_manifest["schemaVersion"] = "criminology-corpus-manifest/1.2"
        legacy_manifest_path = root / "legacy-manifest.json"
        legacy_manifest_path.write_text(
            json.dumps(legacy_manifest, ensure_ascii=False), encoding="utf-8",
        )
        legacy_result = validate_corpus(
            legacy_manifest_path, empty_sources, empty_cards, **validation_options(),
        )
        legacy_codes = {item["code"] for item in legacy_result["diagnostics"]}
        assert legacy_result["formalAggregationAllowed"] is False
        assert "manifest_schema_migration_required" in legacy_codes

        manifest_path, source_dir, cards_dir = build_synthetic_from_templates(root)
        passed = validate_corpus(manifest_path, source_dir, cards_dir, **validation_options())
        assert passed["status"] == "passed", passed["diagnostics"]
        assert passed["validationScope"] == FULL_CORPUS_SCOPE
        assert passed["validationPassed"] is True
        assert passed["formalAggregationAllowed"] is True
        assert passed["journalCount"] == EXPECTED_CORPUS_JOURNAL_COUNT
        assert passed["targetRecordCount"] == EXPECTED_CORPUS_RECORD_COUNT
        assert passed["selectionBindingVerifiedCount"] == EXPECTED_CORPUS_JOURNAL_COUNT
        assert passed["manifestSha256"] == sha256_file(manifest_path)
        journal = passed["journalResults"]["TEST-JOURNAL-1"]
        assert journal["aggregationEligibleCount"] == 30
        assert journal["independentCompleteReviewCount"] == 6
        assert journal["sourceIntegrityVerifiedCount"] == 30
        assert journal["representativeCount"] == 20
        assert journal["diversityCount"] == 10
        assert journal["doubleCoding"]["validPairCount"] == 6
        assert journal["doubleCoding"]["passed"] is True
        for field_name in CLASSIFICATION_RELIABILITY_FIELDS:
            metric = journal["doubleCoding"]["fields"][field_name]
            assert metric["agreementRate"] == round(5 / 6, 6)
            assert metric["cohensKappa"] == 0.75
        assert passed["sourceIntegritySummary"]["verifiedCount"] == EXPECTED_CORPUS_RECORD_COUNT
        assert passed["privacy"]["articleTextEphemerallyProcessed"] is True
        assert passed["privacy"]["articleTextPersisted"] is False
        assert passed["privacy"]["reportContainsArticleText"] is False
        rendered_passed = json.dumps(passed, ensure_ascii=False)
        for source_sentinel in ("合成研究材", "DO_NOT_COUNT", "synthetic self-test fixture"):
            assert source_sentinel not in rendered_passed

        binding_broken = load_json_object(manifest_path)
        binding_broken["selectionBindings"][0]["candidateFrameSha256"] = "0" * 64
        binding_broken["selectionBindings"][0]["selectionReportSha256"] = "0" * 64
        binding_broken["selectionBindings"][0]["selectedArticleIds"][0] = "MANUAL-SELECTION-BYPASS"
        binding_broken_path = root / "binding-broken-manifest.json"
        binding_broken_path.write_text(json.dumps(binding_broken, ensure_ascii=False), encoding="utf-8")
        binding_failure = validate_corpus(
            binding_broken_path, source_dir, cards_dir, **validation_options(),
        )
        binding_codes = {item["code"] for item in binding_failure["diagnostics"]}
        assert binding_failure["formalAggregationAllowed"] is False
        for expected in (
            "candidate_frame_hash_mismatch",
            "selection_report_hash_mismatch",
            "selection_binding_report_ids_mismatch",
            "selection_manifest_ids_mismatch",
        ):
            assert expected in binding_codes, (expected, sorted(binding_codes))
        assert binding_failure["journalResults"]["TEST-JOURNAL-1"]["complete"] is False
        assert count_completed_journals(binding_failure["journalResults"]) == 6

        diagnostic_root = root / "one-journal-diagnostic"
        diagnostic_root.mkdir()
        diagnostic_manifest, diagnostic_sources, diagnostic_cards = build_synthetic_from_templates(
            diagnostic_root,
            journal_count=1,
            scope=JOURNAL_DIAGNOSTIC_SCOPE,
        )
        diagnostic_payload = load_json_object(diagnostic_manifest)
        frozen_binding = copy.deepcopy(diagnostic_payload["selectionBindings"][0])
        recoded_record = diagnostic_payload["records"][6]
        selection_report_path = (
            diagnostic_root / frozen_binding["selectionReportPath"]
        )
        selection_report = load_json_object(selection_report_path)
        abstract_precode = next(
            item["argumentFunctionPrimary"]
            for item in selection_report["selectedRecords"]
            if item["articleId"] == recoded_record["articleId"]
        )
        full_text_code = next(
            value for value in argument_values if value != abstract_precode
        )
        full_text_secondary_code = next(
            value for value in argument_values if value != full_text_code
        )
        recoded_card_path = diagnostic_cards / recoded_record["closeReadCardPath"]
        recoded_card = load_json_object(recoded_card_path)
        recoded_card["argumentMap"].update({
            "argumentFunctionPrimary": full_text_code,
            "argumentFunctionTags": [full_text_secondary_code],
        })
        recoded_card_path.write_text(
            json.dumps(recoded_card, ensure_ascii=False), encoding="utf-8",
        )
        recoded_record.update({
            "argumentFunctionPrimary": full_text_code,
            "argumentFunctionTags": [full_text_secondary_code],
            "classificationEvidenceLevel": "close_read",
            "closeReadCardSha256": sha256_file(recoded_card_path),
        })
        assert full_text_code != abstract_precode
        assert diagnostic_payload["selectionBindings"][0] == frozen_binding
        diagnostic_manifest.write_text(
            json.dumps(diagnostic_payload, ensure_ascii=False), encoding="utf-8",
        )
        diagnostic = validate_corpus(
            diagnostic_manifest,
            diagnostic_sources,
            diagnostic_cards,
            **validation_options(JOURNAL_DIAGNOSTIC_SCOPE),
        )
        assert diagnostic["status"] == "passed", diagnostic["diagnostics"]
        assert diagnostic["validationPassed"] is True
        assert diagnostic["formalAggregationAllowed"] is False
        assert diagnostic["journalCount"] == 1

        legacy_ledger_manifest = load_json_object(diagnostic_manifest)
        legacy_ledger_record = legacy_ledger_manifest["records"][0]
        legacy_ledger_path = diagnostic_root / legacy_ledger_record["acquisitionBinding"]["ledgerPath"]
        original_ledger_bytes = legacy_ledger_path.read_bytes()
        try:
            legacy_ledger = json.loads(original_ledger_bytes.decode("utf-8"))
            legacy_ledger["schemaVersion"] = "criminology-acquisition-ledger/1.0"
            legacy_ledger_path.write_text(
                json.dumps(legacy_ledger, ensure_ascii=False), encoding="utf-8",
            )
            legacy_ledger_record["acquisitionBinding"]["ledgerSha256"] = sha256_file(
                legacy_ledger_path
            )
            legacy_ledger_manifest_path = diagnostic_root / "legacy-ledger-manifest.json"
            legacy_ledger_manifest_path.write_text(
                json.dumps(legacy_ledger_manifest, ensure_ascii=False), encoding="utf-8",
            )
            legacy_ledger_result = validate_corpus(
                legacy_ledger_manifest_path,
                diagnostic_sources,
                diagnostic_cards,
                **validation_options(JOURNAL_DIAGNOSTIC_SCOPE),
            )
            assert "acquisition_ledger_schema_mismatch" in {
                item["code"] for item in legacy_ledger_result["diagnostics"]
            }
        finally:
            legacy_ledger_path.write_bytes(original_ledger_bytes)
        wrong_scope = validate_corpus(
            diagnostic_manifest,
            diagnostic_sources,
            diagnostic_cards,
            **validation_options(FULL_CORPUS_SCOPE),
        )
        wrong_scope_codes = {item["code"] for item in wrong_scope["diagnostics"]}
        assert wrong_scope["formalAggregationAllowed"] is False
        for expected in (
            "validation_scope_mismatch",
            "corpus_journal_count_mismatch",
            "corpus_record_count_mismatch",
        ):
            assert expected in wrong_scope_codes, (expected, sorted(wrong_scope_codes))

        schema_negative = load_json_object(diagnostic_manifest)

        def mutate_schema_card(index: int, mutation: Any) -> None:
            record = schema_negative["records"][index]
            path = diagnostic_cards / record["closeReadCardPath"]
            card = load_json_object(path)
            mutation(card, record)
            path.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
            record["closeReadCardSha256"] = sha256_file(path)

        mutate_schema_card(
            7,
            lambda card, _record: card["argumentMap"].pop("argumentFunctionPrimary"),
        )
        mutate_schema_card(
            8,
            lambda card, _record: card["argumentMap"].update({
                "argumentFunctionPrimary": "keyword_guessed_argument",
            }),
        )
        mutate_schema_card(
            9,
            lambda card, record: card["argumentMap"].update({
                "argumentFunctionPrimary": next(
                    value for value in argument_values
                    if value != record["argumentFunctionPrimary"]
                ),
            }),
        )
        mutate_schema_card(
            10,
            lambda card, _record: card.update({
                "schemaVersion": "criminology-close-read-card/1.1",
            }),
        )
        mutate_schema_card(
            11,
            lambda card, _record: card["argumentMap"].pop("argumentFunctionTags"),
        )
        mutate_schema_card(
            12,
            lambda card, record: card["argumentMap"].update({
                "argumentFunctionTags": [
                    next(
                        value for value in argument_values
                        if value != record["argumentFunctionPrimary"]
                    ),
                    " " + next(
                        value for value in argument_values
                        if value != record["argumentFunctionPrimary"]
                    ) + " ",
                ],
            }),
        )
        mutate_schema_card(
            13,
            lambda card, _record: card["argumentMap"].update({
                "argumentFunctionTags": ["__UNRESOLVED_TAG__"],
            }),
        )
        mutate_schema_card(
            14,
            lambda card, record: card["argumentMap"].update({
                "argumentFunctionTags": [record["argumentFunctionPrimary"]],
            }),
        )
        mutate_schema_card(
            15,
            lambda card, _record: card["argumentMap"].update({
                "argumentFunctionTags": ["theory_test_integration"],
            }),
        )
        schema_negative["records"][16]["classificationEvidenceLevel"] = "full_text"
        schema_negative["records"][17]["argumentFunctionTags"] = None
        schema_negative["records"][18]["argumentFunctionTags"] = [
            full_text_secondary_code,
            full_text_secondary_code,
        ]
        schema_negative["records"][19]["argumentFunctionTags"] = [
            schema_negative["records"][19]["argumentFunctionPrimary"]
        ]
        schema_negative["records"][20]["argumentFunctionTags"] = [
            "theory_test_integration"
        ]
        schema_negative_path = diagnostic_root / "schema-negative-manifest.json"
        schema_negative_path.write_text(
            json.dumps(schema_negative, ensure_ascii=False), encoding="utf-8",
        )
        schema_failure = validate_corpus(
            schema_negative_path,
            diagnostic_sources,
            diagnostic_cards,
            **validation_options(JOURNAL_DIAGNOSTIC_SCOPE),
        )
        schema_codes = {item["code"] for item in schema_failure["diagnostics"]}
        assert schema_failure["formalAggregationAllowed"] is False
        for expected in (
            "card_argument_function_missing",
            "card_argument_function_invalid",
            "card_argument_record_mismatch",
            "card_schema_migration_required",
            "card_argument_function_tags_missing",
            "card_argument_function_tags_duplicate",
            "card_argument_function_tags_invalid",
            "card_argument_function_tag_invalid",
            "card_argument_function_primary_repeated_as_tag",
            "card_argument_tags_record_mismatch",
            "record_argument_function_tags_invalid",
            "record_argument_function_tags_duplicate",
            "record_argument_function_tag_invalid",
            "record_argument_function_primary_repeated_as_tag",
            "classification_not_close_read",
        ):
            assert expected in schema_codes, (expected, sorted(schema_codes))

        broken = load_json_object(manifest_path)
        for index in range(4):
            broken["records"][index]["authors"] = ["Concentrated author"]
            broken["records"][index]["firstAuthor"] = "Concentrated author"
        for index in range(7):
            broken["records"][index]["firstAuthorInstitution"] = "Concentrated institution"
            broken["records"][index]["replacementFor"] = f"UNAVAILABLE-{index + 1}"
            broken["records"][index]["replacementReason"] = "lawful full text unavailable"
            broken["records"][index]["issueType"] = "special"
            broken["records"][index]["specialIssueId"] = "SPECIAL-ONE"
        broken["journals"][0].update({
            "eligibleCount": 29,
            "accessReplacementCount": 7,
            "specialIssueCount": 7,
        })
        broken["records"][1]["issue"] = broken["records"][0]["issue"]
        broken["records"][2]["issue"] = broken["records"][0]["issue"]
        broken["records"][6]["year"] = 2030
        broken["records"][3]["selectionLayer"] = "diversity"
        broken["journals"][0].update({
            "representativeCount": 19,
            "diversityCount": 11,
        })
        broken["records"][1]["title"] = broken["records"][0]["title"]
        broken["records"][1]["normalizedTitle"] = broken["records"][0]["normalizedTitle"]
        broken["records"][0]["lawfulAccess"] = False
        broken["records"][0]["pageCount"] = MINIMUM_PAGE_COUNT - 1
        broken["records"][0]["bodyCharCount"] = MINIMUM_BODY_CHAR_COUNT - 1
        first_path = cards_dir / broken["records"][0]["closeReadCardPath"]
        first = load_json_object(first_path)
        first["sourceIntegrity"].update({
            "pageCount": MINIMUM_PAGE_COUNT - 1,
            "bodyCharCount": MINIMUM_BODY_CHAR_COUNT - 1,
        })
        first_path.write_text(json.dumps(first, ensure_ascii=False), encoding="utf-8")
        broken["records"][0]["closeReadCardSha256"] = sha256_file(first_path)
        sixth_path = cards_dir / broken["records"][5]["closeReadCardPath"]
        sixth = load_json_object(sixth_path)
        sixth["review"].update({
            "selectedForSecondReview": False,
            "primaryCodingSnapshot": {
                "coderId": None, "completedAt": None,
                "codes": {key: None for key in INDEPENDENT_CODES},
            },
            "independentCoding": {
                "coderId": None, "completedAt": None,
                "codes": {key: None for key in INDEPENDENT_CODES},
            },
            "adjudicatedCoding": None,
            "disagreements": [],
            "agreementStatus": "not_selected",
            "reconciledBy": None,
            "reconciledAt": None,
        })
        broken["records"][5]["secondReviewStatus"] = "not_selected"
        sixth_path.write_text(json.dumps(sixth, ensure_ascii=False), encoding="utf-8")
        broken["records"][5]["closeReadCardSha256"] = sha256_file(sixth_path)
        seventh_path = cards_dir / broken["records"][6]["closeReadCardPath"]
        seventh = load_json_object(seventh_path)
        seventh["writingActions"]["longQuotationsStored"] = True
        seventh_path.write_text(json.dumps(seventh, ensure_ascii=False), encoding="utf-8")
        broken["records"][6]["closeReadCardSha256"] = sha256_file(seventh_path)
        broken_path = root / "broken-manifest.json"
        broken_path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        provisional = validate_corpus(broken_path, source_dir, cards_dir, **validation_options())
        codes = {item["code"] for item in provisional["diagnostics"]}
        assert provisional["status"] == "provisional"
        assert provisional["formalAggregationAllowed"] is False
        assert provisional["manifestSha256"] == sha256_file(broken_path)
        for expected in (
            "title_duplicate",
            "lawful_access_unconfirmed",
            "html_page_count_forbidden",
            "body_char_count_below_minimum",
            "source_body_char_count_mismatch",
            "long_quotation_stored",
            "record_year_outside_window",
            "record_print_date_year_mismatch",
            "journal_year_count_mismatch",
            "journal_selection_layer_mismatch",
            "journal_year_layer_mismatch",
            "journal_second_review_shortfall",
            "journal_special_issue_concentration",
            "journal_single_issue_concentration",
            "journal_author_concentration",
            "journal_first_author_institution_concentration",
            "journal_replacement_concentration",
            "journal_summary_mismatch",
            "journal_eligible_count_mismatch",
        ):
            assert expected in codes, (expected, sorted(codes))
    print("validate_close_read_corpus.py self-test: OK")


def provisional_from_exception(
    exc: BaseException, manifest_path: Path | None = None, scope: str | None = None,
) -> dict[str, Any]:
    manifest_name: str | None = None
    manifest_sha256: str | None = None
    if manifest_path is not None:
        manifest_name = manifest_path.name
        try:
            resolved_manifest = manifest_path.resolve(strict=True)
            if resolved_manifest.is_file():
                manifest_sha256 = sha256_file(resolved_manifest)
        except OSError:
            pass
    return {
        "schemaVersion": GATE_REPORT_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "artifact": "close_read_corpus_gate_report",
        "status": "provisional",
        "validationScope": scope,
        "validationPassed": False,
        "formalAggregationAllowed": False,
        "manifestName": manifest_name,
        "manifestSha256": manifest_sha256,
        "diagnosticCount": 1,
        "diagnostics": [{
            "severity": "gap",
            "code": "input_or_runtime_failure",
            "message": f"{type(exc).__name__}: validation could not complete safely",
        }],
        "warningCount": 0,
        "warnings": [],
        "privacy": {
            "articleTextEphemerallyProcessed": False,
            "articleTextPersisted": False,
            "reportContainsArticleText": False,
            "reportContainsTitlesAuthorsPathsOrExcerpts": False,
            "sourceIntegrityCheckedByEphemeralExtraction": False,
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        run_self_test()
        return 0
    try:
        payload = validate_corpus(
            args.manifest, args.source_dir, args.cards_dir,
            scope=args.scope,
            target_per_journal=args.target_per_journal,
            second_review_rate=args.second_review_rate,
            max_special_issue_share=args.max_special_issue_share,
            max_single_issue_share=args.max_single_issue_share,
            max_author_share=args.max_author_share,
            max_card_bytes=args.max_card_bytes,
            pdfinfo_timeout=args.pdfinfo_timeout,
            pdftotext_timeout=args.pdftotext_timeout,
            max_extracted_bytes=args.max_extracted_bytes,
            max_html_bytes=args.max_html_bytes,
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        payload = provisional_from_exception(exc, args.manifest, args.scope)
        if args.output:
            atomic_write_private_json(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    if args.output:
        atomic_write_private_json(args.output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload["validationPassed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
