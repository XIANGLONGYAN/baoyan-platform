#!/usr/bin/env python3
"""Build privacy-preserving aggregate features from a criminology corpus.

The program analyses locally held, lawfully obtained PDF and HTML full text.  It
does not fetch articles or infer that local possession grants redistribution
rights.  Item-level metadata and diagnostics stay in a mode-0700 ``--work-dir``;
``aggregate-public.json`` contains only non-reconstructable aggregate counts.

PDF extraction uses Poppler's ``pdftotext`` and ``pdfinfo``.  HTML extraction
uses only the Python standard library. Recognizable page-note suffixes are
removed before feature calculation; ambiguous note boundaries stop analysis.
Method labels are conservative keyword signals for corpus exploration, not
validated classifications of an article.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Sequence

from article_body_integrity import ALGORITHM_VERSION as TEXT_INTEGRITY_ALGORITHM
from article_body_integrity import (
    HTML_EXTRACTOR_PROFILE,
    SEMANTIC_PRESERVATION_CHECKS,
    SEMANTIC_REVIEW_CATEGORIES,
    SOURCE_LINE_COORDINATE_VERSION,
    segment_article_body,
)
from validate_close_read_corpus import (
    DEFAULT_MAX_EXTRACTED_BYTES,
    DEFAULT_MAX_HTML_BYTES,
    inspect_html_text_integrity,
    inspect_pdf_text_integrity,
    observation_manifest_binding_payload,
)

SCHEMA_VERSION = 4
GATE_REPORT_SCHEMA = "criminology-close-read-gate-report/1.5"
MANIFEST_SCHEMA = "criminology-corpus-manifest/1.5"
PROTOCOL_VERSION = "CRIM-30J-v1"
FULL_CORPUS_SCOPE = "full-corpus"
EXPECTED_CORPUS_JOURNAL_COUNT = 7
EXPECTED_CORPUS_RECORD_COUNT = 210
EXPECTED_PER_JOURNAL = 30
MIN_BODY_CHARS = 3000
MIN_PDF_PAGES = 4
CLASSIFICATION_AGREEMENT_MINIMUM = 0.80
COHENS_KAPPA_MINIMUM = 0.70
SUPPORTED_SUFFIXES = {".pdf", ".html", ".htm"}
ACCEPTED_STATUSES = {"full_text_verified"}
CLASSIFICATION_NOTE = (
    "Method and argument labels are conservative lexical signals, not determinations "
    "of an article's actual design; validate them against the source."
)
CJK_RE = re.compile(
    r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    r"\U00020000-\U0002ebef\U00030000-\U000323af]"
)
SENTENCE_RE = re.compile(r"[^\u3002\uff01\uff1f!?\uff1b;\n]{3,}[\u3002\uff01\uff1f!?\uff1b;]?")
HEADING_RE = re.compile(
    r"^(?:(?:[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e]{1,4}[\u3001.\uff0e])|"
    r"(?:[\uff08(][\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e0-9]{1,4}[\uff09)])|"
    r"(?:\d+(?:\.\d+){0,3}[\u3001.\uff0e]?)|"
    r"(?:\u5f15\u8a00|\u5bfc\u8a00|\u95ee\u9898\u7684\u63d0\u51fa|\u7814\u7a76\u8bbe\u8ba1|\u7814\u7a76\u65b9\u6cd5|\u7ed3\u8bed|\u7ed3\u8bba|\u4f59\u8bba))(?:\s*[:\uff1a].*)?$"
)
CITATION_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-,\uff0c]\s*\d+)*\s*\]|[\u2460-\u2469]|\u53c2\u89c1|\u8be6\u89c1|"
    r"\([^()\n]{1,35}(?:19|20)\d{2}[a-z]?\))"
)

METHOD_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "normative_or_conceptual": tuple(map(re.compile, (
        r"\u89c4\u8303(?:\u5206\u6790|\u7814\u7a76)", r"\u6982\u5ff5(?:\u5206\u6790|\u8fa8\u6790|\u754c\u5b9a)", r"\u7406\u8bba(?:\u5efa\u6784|\u5206\u6790\u6846\u67b6)"))),
    "legal_or_policy_analysis": tuple(map(re.compile, (
        r"\u6cd5\u6559\u4e49\u5b66", r"\u89c4\u8303\u89e3\u91ca", r"\u5211\u4e8b\u653f\u7b56(?:\u5206\u6790|\u8bc4\u4f30)?", r"\u653f\u7b56\u6587\u672c\u5206\u6790"))),
    "case_or_file_study": tuple(map(re.compile, (
        r"(?:\u6848\u4f8b|\u4e2a\u6848|\u6848\u4ef6|\u6848\u5377)(?:\u7814\u7a76|\u5206\u6790|\u6750\u6599|\u6570\u636e)", r"\u6848\u5377\u8c03\u67e5", r"\u6848\u4f8b\u9009\u62e9"))),
    "judgment_document_analysis": tuple(map(re.compile, (
        r"\u88c1\u5224\u6587\u4e66(?:\u7f51|\u6570\u636e|\u5206\u6790|\u6837\u672c)", r"\u5224\u51b3\u4e66(?:\u6837\u672c|\u6587\u672c|\u6570\u636e)", r"\u53f8\u6cd5\u5927\u6570\u636e"))),
    "survey_or_self_report": tuple(map(re.compile, (
        r"\u95ee\u5377(?:\u8c03\u67e5|\u8bbe\u8ba1|\u6570\u636e)", r"\u53d7\u5bb3(?:\u8c03\u67e5|\u7ecf\u5386\u8c03\u67e5)", r"\u81ea\u6211\u62a5\u544a(?:\u8c03\u67e5|\u6570\u636e)", r"\u62bd\u6837\u8c03\u67e5"))),
    "interview_or_fieldwork": tuple(map(re.compile, (
        r"(?:\u6df1\u5ea6|\u534a\u7ed3\u6784|\u7ed3\u6784\u5f0f|\u4e13\u5bb6)\u8bbf\u8c08", r"\u8bbf\u8c08(?:\u8d44\u6599|\u6750\u6599|\u6570\u636e|\u5bf9\u8c61)", r"\u7530\u91ce\u8c03\u67e5", r"\u53c2\u4e0e\u5f0f\u89c2\u5bdf"))),
    "administrative_or_official_data": tuple(map(re.compile, (
        r"(?:\u516c\u5b89|\u68c0\u5bdf|\u6cd5\u9662|\u76d1\u72f1|\u53f8\u6cd5\u884c\u653f)(?:\u673a\u5173|\u90e8\u95e8)?(?:\u7edf\u8ba1|\u6570\u636e|\u8bb0\u5f55)", r"\u884c\u653f\u8bb0\u5f55\u6570\u636e", r"\u8b66\u52a1\u6570\u636e"))),
    "econometric_or_quasi_experimental": tuple(map(re.compile, (
        r"(?:Logit|Probit|\u9762\u677f|\u7a7a\u95f4|\u591a\u5143)\u56de\u5f52", r"\u56de\u5f52(?:\u6a21\u578b|\u5206\u6790|\u7ed3\u679c)", r"\u53cc\u91cd\u5dee\u5206", r"\u65ad\u70b9\u56de\u5f52", r"\u5de5\u5177\u53d8\u91cf", r"\u81ea\u7136\u5b9e\u9a8c"))),
    "experiment": tuple(map(re.compile, (
        r"(?:\u5b9e\u9a8c\u5ba4|\u7530\u91ce|\u8c03\u67e5|\u968f\u673a\u5bf9\u7167)\u5b9e\u9a8c", r"\u5b9e\u9a8c(?:\u8bbe\u8ba1|\u7ec4|\u5904\u7406\u7ec4|\u63a7\u5236\u7ec4)", r"\u968f\u673a(?:\u5206\u914d|\u6307\u6d3e)"))),
    "spatial_or_network_analysis": tuple(map(re.compile, (
        r"\u7a7a\u95f4(?:\u8ba1\u91cf|\u56de\u5f52|\u81ea\u76f8\u5173|\u805a\u96c6)", r"\u5730\u7406\u4fe1\u606f\u7cfb\u7edf", r"\u793e\u4f1a\u7f51\u7edc\u5206\u6790", r"\u5173\u7cfb\u7f51\u7edc\u6570\u636e"))),
    "text_or_content_analysis": tuple(map(re.compile, (
        r"\u6587\u672c\u5206\u6790", r"\u5185\u5bb9\u5206\u6790(?:\u6cd5)?", r"\u8bdd\u8bed\u5206\u6790", r"\u4e3b\u9898\u6a21\u578b", r"\u8bcd\u9891\u5206\u6790", r"\u8bed\u6599\u5e93(?:\u5206\u6790|\u65b9\u6cd5)"))),
    "comparative_or_historical": tuple(map(re.compile, (
        r"\u6bd4\u8f83(?:\u7814\u7a76|\u5206\u6790|\u6848\u4f8b|\u72af\u7f6a\u5b66)", r"\u5386\u53f2(?:\u6bd4\u8f83|\u5206\u6790)\u6cd5", r"\u6863\u6848(?:\u6750\u6599|\u8d44\u6599|\u7814\u7a76)"))),
    "review_or_bibliometrics": tuple(map(re.compile, (
        r"\u7814\u7a76\u8ff0\u8bc4", r"\u7cfb\u7edf\u7efc\u8ff0", r"\u8303\u56f4\u7efc\u8ff0", r"\u5143\u5206\u6790", r"\u6587\u732e\u8ba1\u91cf", r"\u77e5\u8bc6\u56fe\u8c31"))),
    "mixed_methods": tuple(map(re.compile, (
        r"\u6df7\u5408(?:\u7814\u7a76)?\u65b9\u6cd5", r"\u5b9a\u91cf\u4e0e\u5b9a\u6027(?:\u76f8\u7ed3\u5408|\u7ed3\u5408)", r"\u65b9\u6cd5\u4e09\u89d2\u4e92\u8bc1"))),
}

ARGUMENT_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "research_question": tuple(map(re.compile, (r"\u7814\u7a76\u95ee\u9898", r"\u672c\u6587(?:\u8bd5\u56fe|\u65e8\u5728|\u610f\u5728)(?:\u56de\u7b54|\u89e3\u91ca|\u63a2\u8ba8)", r"(?:\u4e3a\u4f55|\u4f55\u4ee5|\u5982\u4f55).{0,30}[\uff1f?]"))),
    "concept_or_typology": tuple(map(re.compile, (r"\u6982\u5ff5(?:\u754c\u5b9a|\u8fa8\u6790)", r"\u5206\u6790\u6846\u67b6", r"\u7c7b\u578b\u5316", r"\u7c7b\u578b\u5b66"))),
    "phenomenon_or_distribution": tuple(map(re.compile, (r"\u72af\u7f6a(?:\u73b0\u8c61|\u6001\u52bf|\u7279\u5f81|\u7ed3\u6784|\u5206\u5e03)", r"\u53d1\u6848(?:\u7387|\u6570|\u7279\u5f81)", r"\u53d7\u5bb3(?:\u7387|\u5206\u5e03|\u7279\u5f81)"))),
    "cause_or_mechanism": tuple(map(re.compile, (r"\u72af\u7f6a\u539f\u56e0", r"(?:\u5f71\u54cd|\u4f5c\u7528|\u751f\u6210|\u4f20\u5bfc)\u673a\u5236", r"\u901a\u8fc7.{0,25}(?:\u8fdb\u800c|\u4ece\u800c|\u5bfc\u81f4|\u5f71\u54cd)"))),
    "prevention_or_governance": tuple(map(re.compile, (r"\u72af\u7f6a(?:\u9884\u9632|\u6cbb\u7406|\u9632\u63a7)", r"\u793e\u4f1a\u6cbb\u7406", r"\u7efc\u5408\u6cbb\u7406", r"\u534f\u540c\u6cbb\u7406"))),
    "evidence": tuple(map(re.compile, (r"\u6570\u636e(?:\u663e\u793a|\u8868\u660e)", r"(?:\u56de\u5f52|\u5b9e\u9a8c|\u8c03\u67e5)\u7ed3\u679c(?:\u663e\u793a|\u8868\u660e)", r"\u7814\u7a76\u53d1\u73b0", r"(?:\u8bbf\u8c08|\u6848\u5377|\u6848\u4f8b)(?:\u6750\u6599|\u8d44\u6599|\u8bc1\u636e)?(?:\u663e\u793a|\u8868\u660e|\u53d1\u73b0)"))),
    "scope_or_limitation": tuple(map(re.compile, (r"(?:\u672c\u6587|\u672c\u7814\u7a76)\u7684(?:\u4e0d\u8db3|\u5c40\u9650)", r"\u53d7\u9650\u4e8e", r"\u9002\u7528\u8303\u56f4", r"\u8fb9\u754c\u6761\u4ef6", r"\u4e0d\u80fd(?:\u636e\u6b64|\u7531\u6b64)\u63a8\u8bba", r"\u4ecd\u9700(?:\u8fdb\u4e00\u6b65|\u540e\u7eed)"))),
    "ethics_or_privacy": tuple(map(re.compile, (r"\u4f26\u7406\u5ba1\u67e5", r"\u77e5\u60c5\u540c\u610f", r"\u533f\u540d\u5316", r"\u53bb\u6807\u8bc6\u5316", r"\u9690\u79c1\u4fdd\u62a4"))),
}

CONNECTOR_GROUPS: dict[str, tuple[str, ...]] = {
    "contrast": ("\u7136\u800c", "\u4f46\u662f", "\u4e0d\u8fc7", "\u76f8\u53cd"),
    "concession": ("\u8bda\u7136", "\u56fa\u7136", "\u5c3d\u7ba1", "\u5373\u4fbf"),
    "causal": ("\u56e0\u6b64", "\u56e0\u800c", "\u7531\u6b64", "\u6545\u800c", "\u5176\u539f\u56e0\u5728\u4e8e"),
    "sequence": ("\u9996\u5148", "\u5176\u6b21", "\u518d\u6b21", "\u6700\u540e", "\u5176\u4e00", "\u5176\u4e8c"),
    "qualification": ("\u53ef\u80fd", "\u6216\u8bb8", "\u672a\u5fc5", "\u4e00\u5b9a\u7a0b\u5ea6\u4e0a", "\u539f\u5219\u4e0a"),
    "summary": ("\u53ef\u89c1", "\u636e\u6b64", "\u7efc\u4e0a", "\u7531\u6b64\u53ef\u77e5"),
}

PRIVATE_CSV_FIELDS = (
    "article_id", "journal_code", "discipline", "format", "title", "source_file",
    "sha256", "bytes", "page_count", "title_qa_status", "body_char_count",
    "body_quantity_status", "sentence_count", "mean_sentence_chars", "heading_count",
    "citation_signal_count", "method_tags",
)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract private item features and a public aggregate from lawful criminology PDF/HTML full text."
    )
    parser.add_argument(
        "--source-dir", "--pdf-dir", dest="source_dir", type=Path,
        help="Corpus root searched recursively for PDF, HTML, and HTM files (--pdf-dir is a compatibility alias).",
    )
    parser.add_argument("--work-dir", type=Path, help="Private output directory (created/chmod 0700).")
    parser.add_argument(
        "--manifest", type=Path,
        help="Optional JSON manifest with records including discipline, status, title, filePath, bytes, and sha256.",
    )
    parser.add_argument(
        "--close-read-gate-report", type=Path,
        help=(
            "Passed full-corpus report from validate_close_read_corpus.py. The report "
            "must bind the same seven-journal/210-record manifest; a journal-diagnostic "
            "report is rejected. Without a current report the aggregate is provisional."
        ),
    )
    parser.add_argument("--discipline", default="criminology", help="Manifest discipline to select (default: criminology).")
    parser.add_argument("--expected-count", type=positive_int, help="Expected selected record count.")
    parser.add_argument(
        "--expected-per-journal",
        type=positive_int,
        help="Expected aggregation-eligible article count for every journal declared in the manifest.",
    )
    parser.add_argument("--include-unlisted", action="store_true", help="Include supported files not represented in the manifest.")
    parser.add_argument(
        "--min-body-chars", type=positive_int, default=MIN_BODY_CHARS,
        help=f"Minimum non-whitespace body characters (minimum/default: {MIN_BODY_CHARS}).",
    )
    parser.add_argument("--timeout", type=positive_int, default=180, help="Per-Poppler-command timeout in seconds (default: 180).")
    parser.add_argument("--strict", action="store_true", help="Return non-zero if any selection, integrity, title, uniqueness, or text diagnostic occurs.")
    parser.add_argument("--self-test", action="store_true", help="Run built-in tests without external PDF tools.")
    args = parser.parse_args(argv)
    if not args.self_test and (args.source_dir is None or args.work_dir is None):
        parser.error("--source-dir and --work-dir are required unless --self-test is used")
    args.discipline = str(args.discipline).strip()
    if not 1 <= len(args.discipline) <= 100:
        parser.error("--discipline must contain 1-100 non-whitespace characters")
    if args.min_body_chars < MIN_BODY_CHARS:
        parser.error(f"--min-body-chars cannot be lower than {MIN_BODY_CHARS}")
    return args


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = re.sub(r"[\t\u00a0\u3000]+", " ", text)
    text = re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])", "", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    text = re.sub(r"\n[ ]+", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def count_chars(text: str) -> int:
    return sum(not character.isspace() for character in text)


def safe_metadata(value: str, fallback: str = "unknown", limit: int = 300) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()[:limit] or fallback


def normalized_title(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", value)).casefold()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_private_directory(path: Path) -> Path:
    if path.is_symlink():
        raise ValueError(f"private output directory must not be a symlink: {path}")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.is_dir():
        raise ValueError(f"not a directory: {path}")
    os.chmod(path, 0o700)
    return path.resolve()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    ensure_private_directory(path.parent)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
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


def write_json(path: Path, value: Any) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    atomic_write_bytes(path, payload + b"\n")


def write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=PRIVATE_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_bytes(path, buffer.getvalue().encode("utf-8"))


def load_manifest(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        records = payload["records"]
    else:
        raise ValueError("manifest must be a JSON list or an object with a records list")
    return [record for record in records if isinstance(record, dict)]


def declared_journal_codes(path: Path | None, discipline: str) -> set[str]:
    """Return journal codes that the manifest declares for this corpus.

    The canonical manifest declares a top-level journal roster. Older or
    diagnostic manifests are supported here by deriving the roster from
    records. The result is used only for completeness checks; it does not make
    a record eligible or satisfy the formal close-read release gate.
    """
    if path is None:
        return set()
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    codes: set[str] = set()
    if isinstance(payload, dict) and isinstance(payload.get("journals"), list):
        for journal in payload["journals"]:
            if not isinstance(journal, dict):
                continue
            code = str(journal.get("journalCode") or journal.get("journal_code") or "").strip()
            if code:
                codes.add(code)
    for record in load_manifest(path):
        if str(record.get("discipline") or "").strip() != discipline:
            continue
        code = str(record.get("journalCode") or record.get("journal_code") or "").strip()
        if code:
            codes.add(code)
    return codes


def close_read_gate_diagnostics(
    gate_path: Path | None,
    manifest_path: Path | None,
) -> list[dict[str, str]]:
    """Require a passed, non-stale close-read gate before public aggregation."""
    stage = "close_read_release_gate"
    if gate_path is None:
        return [{
            "stage": stage,
            "record": "all",
            "error": "no --close-read-gate-report supplied; aggregate remains provisional",
        }]
    if manifest_path is None:
        return [{
            "stage": stage,
            "record": "all",
            "error": "a close-read gate report requires --manifest",
        }]
    try:
        if gate_path.is_symlink() or not gate_path.resolve(strict=True).is_file():
            raise ValueError("gate report must be a regular non-symlink file")
        payload = json.loads(gate_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return [{
            "stage": stage,
            "record": "all",
            "error": f"gate report cannot be verified: {type(exc).__name__}",
        }]
    failures: list[str] = []
    if not isinstance(payload, dict):
        failures.append("JSON root is not an object")
    else:
        if payload.get("schemaVersion") != GATE_REPORT_SCHEMA:
            failures.append(f"schemaVersion is not {GATE_REPORT_SCHEMA}")
        if payload.get("protocolVersion") != PROTOCOL_VERSION:
            failures.append(f"protocolVersion is not {PROTOCOL_VERSION}")
        if payload.get("status") != "passed" or payload.get("validationPassed") is not True:
            failures.append("report did not pass the close-read gate")
        if payload.get("validationScope") != FULL_CORPUS_SCOPE:
            failures.append(f"validationScope is not {FULL_CORPUS_SCOPE}")
        if payload.get("formalAggregationAllowed") is not True:
            failures.append("report does not authorize formal aggregation")
        if payload.get("journalCount") != EXPECTED_CORPUS_JOURNAL_COUNT:
            failures.append(f"journalCount is not {EXPECTED_CORPUS_JOURNAL_COUNT}")
        if payload.get("recordCount") != EXPECTED_CORPUS_RECORD_COUNT:
            failures.append(f"recordCount is not {EXPECTED_CORPUS_RECORD_COUNT}")
        if payload.get("targetRecordCount") != EXPECTED_CORPUS_RECORD_COUNT:
            failures.append(f"targetRecordCount is not {EXPECTED_CORPUS_RECORD_COUNT}")
        if payload.get("selectionBindingVerifiedCount") != EXPECTED_CORPUS_JOURNAL_COUNT:
            failures.append(
                f"selectionBindingVerifiedCount is not {EXPECTED_CORPUS_JOURNAL_COUNT}"
            )
        source_summary = payload.get("sourceIntegritySummary")
        if not isinstance(source_summary, dict):
            failures.append("sourceIntegritySummary is missing")
        else:
            if source_summary.get("ephemerallyInspectedCount") != EXPECTED_CORPUS_RECORD_COUNT:
                failures.append("not all 210 sources were ephemerally inspected")
            if source_summary.get("verifiedCount") != EXPECTED_CORPUS_RECORD_COUNT:
                failures.append("not all 210 sources passed measured integrity")
            if source_summary.get("semanticPurityVerifiedCount") != EXPECTED_CORPUS_RECORD_COUNT:
                failures.append("not all 210 sources passed explicit semantic body review")
            if source_summary.get("algorithmVersion") != TEXT_INTEGRITY_ALGORITHM:
                failures.append("source integrity algorithm is not the required version")
        privacy = payload.get("privacy")
        if not isinstance(privacy, dict):
            failures.append("privacy assertions are missing")
        elif (
            privacy.get("articleTextEphemerallyProcessed") is not True
            or privacy.get("articleTextPersisted") is not False
            or privacy.get("reportContainsArticleText") is not False
            or privacy.get("reportContainsTitlesAuthorsPathsOrExcerpts") is not False
            or privacy.get("sourceIntegrityCheckedByEphemeralExtraction") is not True
        ):
            failures.append("ephemeral-processing privacy assertions are incomplete")
        journal_results = payload.get("journalResults")
        if not isinstance(journal_results, dict) or len(journal_results) != EXPECTED_CORPUS_JOURNAL_COUNT:
            failures.append("journalResults does not contain exactly seven journals")
        else:
            for code, result in journal_results.items():
                if not isinstance(result, dict):
                    failures.append(f"journalResults entry is invalid for {safe_metadata(str(code))}")
                    continue
                if result.get("targetCount") != EXPECTED_PER_JOURNAL:
                    failures.append(f"journal target is not 30 for {safe_metadata(str(code))}")
                if result.get("sourceIntegrityVerifiedCount") != EXPECTED_PER_JOURNAL:
                    failures.append(f"source integrity count is not 30 for {safe_metadata(str(code))}")
                if result.get("semanticPurityVerifiedCount") != EXPECTED_PER_JOURNAL:
                    failures.append(f"semantic body review count is not 30 for {safe_metadata(str(code))}")
                double_coding = result.get("doubleCoding")
                if not isinstance(double_coding, dict) or double_coding.get("passed") is not True:
                    failures.append(f"double-coding gate did not pass for {safe_metadata(str(code))}")
                    continue
                if double_coding.get("validPairCount", 0) < math.ceil(EXPECTED_PER_JOURNAL * 0.20):
                    failures.append(f"fewer than six valid raw coding pairs for {safe_metadata(str(code))}")
                fields = double_coding.get("fields")
                if not isinstance(fields, dict):
                    failures.append(f"double-coding field metrics are missing for {safe_metadata(str(code))}")
                    continue
                for field_name in ("argumentFunctionPrimary", "methodPrimary"):
                    metric = fields.get(field_name)
                    if not isinstance(metric, dict):
                        failures.append(f"{field_name} reliability is missing for {safe_metadata(str(code))}")
                        continue
                    if metric.get("estimable") is not True:
                        failures.append(f"{field_name} kappa is not estimable for {safe_metadata(str(code))}")
                    agreement = metric.get("agreementRate")
                    kappa = metric.get("cohensKappa")
                    if not isinstance(agreement, (int, float)) or isinstance(agreement, bool) or agreement < CLASSIFICATION_AGREEMENT_MINIMUM:
                        failures.append(f"{field_name} agreement is below 0.80 for {safe_metadata(str(code))}")
                    if not isinstance(kappa, (int, float)) or isinstance(kappa, bool) or kappa < COHENS_KAPPA_MINIMUM:
                        failures.append(f"{field_name} kappa is below 0.70 for {safe_metadata(str(code))}")
        manifest_sha = sha256_file(manifest_path)
        if payload.get("manifestSha256") != manifest_sha:
            failures.append("report is stale or belongs to another manifest")
        if payload.get("manifestName") != manifest_path.name:
            failures.append("manifestName does not match")
        try:
            manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
            manifest_payload = None
        if not isinstance(manifest_payload, dict):
            failures.append("manifest cannot be rechecked as a JSON object")
        else:
            journals = manifest_payload.get("journals")
            records = manifest_payload.get("records")
            if manifest_payload.get("schemaVersion") != MANIFEST_SCHEMA:
                failures.append(f"manifest schemaVersion is not {MANIFEST_SCHEMA}")
            if manifest_payload.get("validationScope") != FULL_CORPUS_SCOPE:
                failures.append(f"manifest validationScope is not {FULL_CORPUS_SCOPE}")
            if not isinstance(journals, list) or len(journals) != EXPECTED_CORPUS_JOURNAL_COUNT:
                failures.append(
                    f"manifest does not contain exactly {EXPECTED_CORPUS_JOURNAL_COUNT} journals"
                )
                journal_codes: list[str] = []
            else:
                journal_codes = [
                    str(item.get("journalCode") or "").strip()
                    for item in journals if isinstance(item, dict)
                ]
                if (
                    len(journal_codes) != EXPECTED_CORPUS_JOURNAL_COUNT
                    or len(set(journal_codes)) != EXPECTED_CORPUS_JOURNAL_COUNT
                    or any(not code for code in journal_codes)
                    or any(
                        not isinstance(item, dict)
                        or item.get("targetCount") != EXPECTED_PER_JOURNAL
                        for item in journals
                    )
                ):
                    failures.append("manifest journal roster is not seven unique 30-item targets")
            if not isinstance(records, list) or len(records) != EXPECTED_CORPUS_RECORD_COUNT:
                failures.append(
                    f"manifest does not contain exactly {EXPECTED_CORPUS_RECORD_COUNT} records"
                )
            elif journal_codes:
                counts = Counter(
                    str(record.get("journalCode") or "").strip()
                    for record in records if isinstance(record, dict)
                )
                if any(counts.get(code, 0) != EXPECTED_PER_JOURNAL for code in journal_codes):
                    failures.append("manifest records are not exactly 30 per registered journal")
    return [
        {"stage": stage, "record": "all", "error": failure}
        for failure in failures
    ]


def journal_count_diagnostics(
    records: Sequence[dict[str, Any]],
    expected_codes: set[str],
    expected_per_journal: int | None,
    stage: str,
) -> list[dict[str, str]]:
    if expected_per_journal is None:
        return []
    counts: Counter[str] = Counter()
    for record in records:
        metadata = record.get("metadata", record)
        code = str(metadata.get("journal_code") or metadata.get("journalCode") or "").strip()
        counts[code or "unknown"] += 1
    codes = set(expected_codes) | {code for code in counts if code != "unknown"}
    diagnostics: list[dict[str, str]] = []
    if not codes:
        diagnostics.append({
            "stage": stage,
            "record": "all",
            "error": "--expected-per-journal requires journal codes in a manifest roster or its records",
        })
    if counts.get("unknown"):
        diagnostics.append({
            "stage": stage,
            "record": "unknown",
            "error": f"{counts['unknown']} records have no journal code",
        })
    for code in sorted(codes):
        found = counts.get(code, 0)
        if found != expected_per_journal:
            diagnostics.append({
                "stage": stage,
                "record": safe_metadata(code),
                "error": f"journal has {found} records; expected exactly {expected_per_journal}",
            })
    return diagnostics


def path_is_within(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_manifest_source(raw_path: Any, root: Path, manifest_parent: Path, basename_index: dict[str, list[Path]]) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    supplied = Path(raw_path)
    candidates = [supplied] if supplied.is_absolute() else [manifest_parent / supplied, root / supplied]
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file() and resolved.suffix.lower() in SUPPORTED_SUFFIXES and path_is_within(root, resolved):
            return resolved
    matches = basename_index.get(supplied.name.casefold(), [])
    return matches[0] if len(matches) == 1 else None


def discover_sources(
    root: Path,
    manifest_path: Path | None,
    discipline: str,
    include_unlisted: bool,
    expected_count: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    discovered = {
        path.resolve() for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES and path_is_within(root, path.resolve())
    }
    files = sorted(discovered, key=lambda value: str(value).casefold())
    basename_index: dict[str, list[Path]] = {}
    for path in files:
        basename_index.setdefault(path.name.casefold(), []).append(path)
    records = load_manifest(manifest_path)
    canonical_body_binding_required = False
    if manifest_path is not None:
        manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        canonical_body_binding_required = (
            isinstance(manifest_payload, dict)
            and manifest_payload.get("schemaVersion") == MANIFEST_SCHEMA
        )
    manifest_parent = manifest_path.resolve().parent if manifest_path else root
    diagnostics: list[dict[str, str]] = []
    sources: list[dict[str, Any]] = []
    represented: set[Path] = set()
    claimed_paths: set[Path] = set()
    article_ids: set[str] = set()
    titles: set[str] = set()
    resolved_by_index: dict[int, Path] = {}
    path_keys = ("filePath", "file_path", "localPath", "local_path", "pdfPath", "htmlPath")
    for index, record in enumerate(records):
        raw_path = next((record.get(key) for key in path_keys if record.get(key)), "")
        path = resolve_manifest_source(raw_path, root, manifest_parent, basename_index)
        if path is not None:
            represented.add(path)
            resolved_by_index[index] = path
    selected = [(i, r) for i, r in enumerate(records) if str(r.get("discipline") or "").strip() == discipline]
    if manifest_path and expected_count is not None and len(selected) != expected_count:
        diagnostics.append({"stage": "manifest_selection", "record": "all", "error": f"selected {len(selected)} records for discipline={discipline}; expected {expected_count}"})
    if manifest_path and not selected:
        diagnostics.append({"stage": "manifest_selection", "record": "all", "error": f"no records selected for discipline={discipline}"})

    for index, record in selected:
        label = str(index + 1)
        status = str(record.get("status") or "").strip()
        if status not in ACCEPTED_STATUSES:
            diagnostics.append({"stage": "manifest_status", "record": label, "error": f"status must be one of {sorted(ACCEPTED_STATUSES)}, found {status or 'missing'}"})
            continue
        if record.get("lawfulAccess") is not True or str(record.get("rightsStatus") or "").casefold() in {"unauthorized", "restricted_no_access"}:
            diagnostics.append({"stage": "rights_status", "record": label, "error": "record does not affirm lawful full-text access"})
            continue
        path = resolved_by_index.get(index)
        if path is None:
            diagnostics.append({"stage": "manifest_resolution", "record": label, "error": "source path missing, outside --source-dir, unsupported, or ambiguous by basename"})
            continue
        article_id = str(record.get("articleId") or record.get("article_id") or "").strip()
        title = str(record.get("title") or "").strip()
        title_key = normalized_title(title)
        integrity_errors: list[str] = []
        expected_bytes = record.get("bytes")
        expected_sha = str(record.get("sha256") or "").strip().lower()
        expected_pages = record.get("pageCount", record.get("page_count"))
        if not isinstance(expected_bytes, int) or isinstance(expected_bytes, bool) or expected_bytes <= 0:
            integrity_errors.append("bytes must be a positive integer")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
            integrity_errors.append("sha256 must be a 64-character lowercase hex digest")
        if path.suffix.lower() == ".pdf" and (
            not isinstance(expected_pages, int)
            or isinstance(expected_pages, bool)
            or expected_pages < MIN_PDF_PAGES
        ):
            integrity_errors.append(f"PDF pageCount must be at least {MIN_PDF_PAGES}")
        if not title_key:
            integrity_errors.append("title is required for a manifested source")
        if integrity_errors:
            diagnostics.append({"stage": "manifest_integrity", "record": label, "error": "; ".join(integrity_errors)})
            continue
        if path in claimed_paths:
            diagnostics.append({"stage": "manifest_duplicate", "record": label, "error": "multiple records resolve to the same source file"})
            continue
        if article_id and article_id in article_ids:
            diagnostics.append({"stage": "manifest_duplicate", "record": label, "error": "duplicate article identifier"})
            continue
        if title_key in titles:
            diagnostics.append({"stage": "manifest_duplicate_title", "record": label, "error": "duplicate normalized title"})
            continue
        claimed_paths.add(path)
        titles.add(title_key)
        if article_id:
            article_ids.add(article_id)
        sources.append({
            "path": path,
            "journal_code": str(record.get("journalCode") or record.get("journal_code") or "unknown").strip() or "unknown",
            "discipline": discipline,
            "title": title,
            "title_source": "manifest",
            "expected_bytes": expected_bytes,
            "expected_sha256": expected_sha,
            "expected_page_count": expected_pages if path.suffix.lower() == ".pdf" else None,
            "manifest_body_binding_required": canonical_body_binding_required,
            "expected_body_binding": {
                key: record.get(key)
                for key in (
                    "bodyCharCount", "sourceExtent", "documentCompleteness",
                    "articleBody", "textIntegrity",
                )
            },
        })

    unlisted = [path for path in files if path not in represented]
    if manifest_path and not include_unlisted:
        for position, path in enumerate(unlisted, start=1):
            diagnostics.append({"stage": "unlisted_source", "record": str(position), "error": f"unlisted source excluded: {safe_metadata(path.name)}"})
    if manifest_path is None or include_unlisted:
        candidates = files if manifest_path is None else unlisted
        for path in candidates:
            if path in claimed_paths:
                continue
            sources.append({
                "path": path, "journal_code": "unknown", "discipline": discipline,
                "title": path.stem, "title_source": "filename",
                "expected_bytes": None, "expected_sha256": "", "expected_page_count": None,
                "manifest_body_binding_required": False,
                "expected_body_binding": {},
            })
    if expected_count is not None and len(sources) != expected_count:
        diagnostics.append({"stage": "source_count", "record": "all", "error": f"{len(sources)} verified sources selected; expected {expected_count}"})
    return sources, diagnostics


def sentence_lengths(text: str) -> list[int]:
    return [length for match in SENTENCE_RE.finditer(text) if (length := count_chars(match.group(0).strip("\u3002\uff01\uff1f!?\uff1b; \n"))) >= 3]


def mean(values: Iterable[int | float]) -> float:
    collected = list(values)
    return round(statistics.fmean(collected), 3) if collected else 0.0


def pattern_counts(text: str, patterns: dict[str, tuple[re.Pattern[str], ...]]) -> dict[str, int]:
    return {label: sum(len(pattern.findall(text)) for pattern in group) for label, group in patterns.items()}


def heading_count(text: str) -> int:
    count = 0
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if 2 <= count_chars(line) <= 90 and HEADING_RE.match(line):
            count += 1
    return count


def compute_body_features(
    body_text: str, min_body_chars: int, *,
    document_chars: int, segmentation_status: str,
) -> dict[str, Any]:
    """Compute lexical/style features from article-body prose only."""

    body = normalize_text(body_text)
    body_chars = count_chars(body)
    sentences = sentence_lengths(body)
    method_counts = pattern_counts(body, METHOD_PATTERNS)
    argument_counts = pattern_counts(body, ARGUMENT_PATTERNS)
    connectors = {label: sum(body.count(marker) for marker in markers) for label, markers in CONNECTOR_GROUPS.items()}
    return {
        "text": {
            "document_char_count": document_chars,
            "body_char_count": body_chars,
            "han_char_count": len(CJK_RE.findall(body)),
            "body_quantity_status": "usable" if segmentation_status == "pass" and body_chars >= min_body_chars else "insufficient",
            "article_body_segmentation": segmentation_status,
            "segmentation_algorithm": TEXT_INTEGRITY_ALGORITHM,
        },
        "sentence": {"count": len(sentences), "mean_chars": mean(sentences), "p90_chars": percentile(sentences, 0.9)},
        "heading_count": heading_count(body),
        "citation_signal_count": len(CITATION_RE.findall(body)),
        "connectors": {"counts": connectors, "per_10000_chars": {key: round(value * 10000 / body_chars, 3) if body_chars else 0.0 for key, value in connectors.items()}},
        "method_signals": {"tags": sorted(label for label, count in method_counts.items() if count), "counts": method_counts, "classification_note": CLASSIFICATION_NOTE},
        "argument_signals": {"counts": argument_counts, "present": {label: bool(count) for label, count in argument_counts.items()}},
    }


def compute_features(text: str, title: str, min_body_chars: int) -> dict[str, Any]:
    """Compatibility helper for an in-memory complete text fixture."""

    segmentation = segment_article_body([normalize_text(text)])
    return compute_body_features(
        segmentation.body_text,
        min_body_chars,
        document_chars=segmentation.document_chars,
        segmentation_status=segmentation.status,
    )


def percentile(values: Sequence[int], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def analyse_source(
    source: dict[str, Any], root: Path, timeout: int, min_body_chars: int,
) -> dict[str, Any]:
    """Analyse one source through the validator's exact ephemeral body path."""

    path: Path = source["path"]
    actual_bytes = path.stat().st_size
    if source["expected_bytes"] is not None and actual_bytes != source["expected_bytes"]:
        raise RuntimeError(f"manifest bytes mismatch: expected {source['expected_bytes']}, found {actual_bytes}")
    digest = sha256_file(path)
    if source["expected_sha256"] and digest != source["expected_sha256"]:
        raise RuntimeError("manifest SHA-256 mismatch")
    title = safe_metadata(str(source["title"]), path.stem)
    expected_binding = source.get("expected_body_binding")
    declared_text_integrity = (
        expected_binding.get("textIntegrity")
        if isinstance(expected_binding, dict) else None
    )
    review_arguments: dict[str, Any] = {}
    if isinstance(declared_text_integrity, dict):
        if "articleBodyBoundaryReview" in declared_text_integrity:
            review_arguments["article_body_boundary_review"] = (
                declared_text_integrity["articleBodyBoundaryReview"]
            )
        if "pageNoteBoundaryReview" in declared_text_integrity:
            review_arguments["page_note_boundary_review"] = (
                declared_text_integrity["pageNoteBoundaryReview"]
            )
        if "semanticBodyReview" in declared_text_integrity:
            review_arguments["semantic_body_review"] = (
                declared_text_integrity["semanticBodyReview"]
            )
        if "sourceLineOrderReview" in declared_text_integrity:
            review_arguments["source_line_order_review"] = declared_text_integrity["sourceLineOrderReview"]
        if "pdfTextExtractionReview" in declared_text_integrity:
            review_arguments["pdf_text_extraction_review"] = declared_text_integrity["pdfTextExtractionReview"]
        if "articleTailBoundaryReview" in declared_text_integrity:
            review_arguments["article_tail_boundary_review"] = declared_text_integrity["articleTailBoundaryReview"]
    if path.suffix.lower() == ".pdf":
        observation = inspect_pdf_text_integrity(
            path,
            title,
            pdfinfo_timeout=timeout,
            pdftotext_timeout=timeout,
            max_output_bytes=DEFAULT_MAX_EXTRACTED_BYTES,
            source_sha256=digest,
            **review_arguments,
        )
        pages: int | None = observation.extent_count
    else:
        observation = inspect_html_text_integrity(
            path, title, max_html_bytes=DEFAULT_MAX_HTML_BYTES,
            source_sha256=digest,
            **review_arguments,
        )
        pages = None
    source_format = observation.source_format
    expected_pages = source["expected_page_count"]
    if expected_pages is not None and pages != expected_pages:
        raise RuntimeError(f"manifest pageCount mismatch: expected {expected_pages}, found {pages}")
    if source_format == "pdf" and (pages is None or pages < MIN_PDF_PAGES):
        raise RuntimeError(f"PDF has fewer than {MIN_PDF_PAGES} pages")
    if observation.semantic_purity_status != "pass":
        reason = observation.semantic_purity_reason_code or "semantic_body_review_incomplete"
        raise RuntimeError(
            "explicit source-bound semantic body review is required before aggregation: "
            + reason
        )
    if observation.article_body_sha256 is None:
        raise RuntimeError("reviewed article-body hash is missing")
    if source.get("manifest_body_binding_required") is True:
        actual_binding = observation_manifest_binding_payload(observation)
        if not isinstance(expected_binding, dict):
            raise RuntimeError("canonical manifest body-integrity binding is missing")
        mismatched = [
            key for key, actual in actual_binding.items()
            if expected_binding.get(key) != actual
        ]
        if mismatched:
            raise RuntimeError(
                "canonical manifest body-integrity binding mismatch: "
                + ", ".join(sorted(mismatched))
            )
    qa = (
        "matched_opening_or_document_title"
        if observation.title_match else
        ("manual_review_filename_title" if source["title_source"] == "filename" else "manual_review_required")
    )
    features = compute_body_features(
        observation.body_text,
        min_body_chars,
        document_chars=observation.document_non_whitespace_chars,
        segmentation_status=observation.segmentation_status,
    )
    if features["text"]["body_char_count"] != observation.body_non_whitespace_chars:
        raise RuntimeError("body-only feature count diverges from the validated article body")
    if features["text"]["article_body_segmentation"] != "pass":
        raise RuntimeError("article body boundaries require manual review; abstract/preview is not full text")
    return {
        "schema_version": SCHEMA_VERSION,
        "privacy": {"contains_full_text": False, "contains_abstract_or_excerpt": False, "access": "private_item_features"},
        "metadata": {
            "article_id": digest[:20], "journal_code": safe_metadata(str(source["journal_code"])),
            "discipline": safe_metadata(str(source["discipline"])), "format": source_format,
            "title": title, "title_source": source["title_source"], "title_qa_status": qa,
            "source_file": safe_metadata(path.name),
            "source_relative_path_sha256": hashlib.sha256(str(path.relative_to(root)).encode()).hexdigest(),
            "sha256": digest, "bytes": actual_bytes, "page_count": pages,
        },
        "features": features,
    }


def private_csv_row(record: dict[str, Any]) -> dict[str, Any]:
    metadata, features = record["metadata"], record["features"]
    return {
        "article_id": metadata["article_id"], "journal_code": metadata["journal_code"],
        "discipline": metadata["discipline"], "format": metadata["format"], "title": metadata["title"],
        "source_file": metadata["source_file"], "sha256": metadata["sha256"], "bytes": metadata["bytes"],
        "page_count": metadata["page_count"] or "", "title_qa_status": metadata["title_qa_status"],
        "body_char_count": features["text"]["body_char_count"], "body_quantity_status": features["text"]["body_quantity_status"],
        "sentence_count": features["sentence"]["count"], "mean_sentence_chars": features["sentence"]["mean_chars"],
        "heading_count": features["heading_count"], "citation_signal_count": features["citation_signal_count"],
        "method_tags": "|".join(features["method_signals"]["tags"]),
    }


def aggregate_group(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    method_articles: Counter[str] = Counter()
    method_hits: Counter[str] = Counter()
    argument_articles: Counter[str] = Counter()
    argument_hits: Counter[str] = Counter()
    connectors: Counter[str] = Counter()
    formats: Counter[str] = Counter()
    total_chars = 0
    for record in records:
        metadata, features = record["metadata"], record["features"]
        formats[metadata["format"]] += 1
        total_chars += features["text"]["body_char_count"]
        for label, count in features["method_signals"]["counts"].items():
            method_hits[label] += count
            method_articles[label] += bool(count)
        for label, count in features["argument_signals"]["counts"].items():
            argument_hits[label] += count
            argument_articles[label] += bool(count)
        connectors.update(features["connectors"]["counts"])
    return {
        "article_count": len(records), "formats": dict(sorted(formats.items())),
        "body_quantity": {
            "usable_articles": sum(r["features"]["text"]["body_quantity_status"] == "usable" for r in records),
            "mean_body_chars": mean(r["features"]["text"]["body_char_count"] for r in records),
        },
        "structure": {
            "mean_heading_count": mean(r["features"]["heading_count"] for r in records),
            "mean_sentence_chars": mean(r["features"]["sentence"]["mean_chars"] for r in records),
            "mean_p90_sentence_chars": mean(r["features"]["sentence"]["p90_chars"] for r in records),
            "citation_signal_total": sum(r["features"]["citation_signal_count"] for r in records),
        },
        "connectors": {
            "counts": {key: connectors.get(key, 0) for key in CONNECTOR_GROUPS},
            "per_10000_chars": {key: round(connectors.get(key, 0) * 10000 / total_chars, 3) if total_chars else 0.0 for key in CONNECTOR_GROUPS},
        },
        "lexical_signals": {
            "method": {label: {"articles": method_articles.get(label, 0), "hits": method_hits.get(label, 0)} for label in METHOD_PATTERNS},
            "argument": {label: {"articles": argument_articles.get(label, 0), "hits": argument_hits.get(label, 0)} for label in ARGUMENT_PATTERNS},
            "classification_note": CLASSIFICATION_NOTE,
        },
        "human_coded_distribution": {
            "included": False,
            "reason": "This extractor does not ingest adjudicated close-read card codes.",
        },
    }


def public_aggregate(records: Sequence[dict[str, Any]], min_group_size: int = 3) -> dict[str, Any]:
    journal_groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        journal_groups.setdefault(record["metadata"]["journal_code"], []).append(record)
    visible = {key: value for key, value in journal_groups.items() if len(value) >= min_group_size and key != "unknown"}
    suppressed_articles = sum(len(value) for key, value in journal_groups.items() if key not in visible)
    return {
        "schema_version": SCHEMA_VERSION, "artifact": "public_aggregate_only",
        "privacy": {
            "contains_titles_paths_ids_hashes_or_excerpts": False,
            "minimum_journal_group_size": min_group_size,
            "suppressed_small_group_article_count": suppressed_articles,
        },
        "interpretation": {"lexical_signal_status": CLASSIFICATION_NOTE, "scope": "Lexical signals describe this extraction-visible article body and are not human-coded argument or method distributions."},
        "overall": aggregate_group(records),
        "by_journal_code": {key: aggregate_group(value) for key, value in sorted(visible.items())},
    }


def run_self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="criminology-corpus-self-test-") as temporary:
        root = Path(temporary).resolve()
        html_one = root / "one.html"
        html_two = root / "two.html"
        html_one.write_text("<html><head><title>网络犯罪治理研究</title><script>PRIVATE_SCRIPT</script></head><body><header><h2>一、HEADER_ONLY_FAKE_BODY</h2><p>问卷调查数据 HEADER_ONLY</p><h2>参考文献</h2></header><nav><h2>一、NAV_ONLY_FAKE_BODY</h2><p>实验设计 NAV_ONLY</p></nav><article><h1>网络犯罪治理研究</h1><p>摘要：问卷调查数据 ABSTRACT_ONLY。</p><p>关键词：治理</p><h2>一、问题的提出</h2><p>本文采用裁判文书数据和内容分析。数据表明犯罪治理需要边界条件。</p><h2>结论</h2><p>本文结论仅支持描述。</p><h2>参考文献</h2><p>访谈资料 REFERENCES_ONLY。</p></article><footer><h2>一、FOOTER_ONLY_FAKE_BODY</h2><p>访谈资料 FOOTER_ONLY</p></footer></body></html>", encoding="utf-8")
        html_two.write_text("<html><head><meta charset='gbk'><title>受害调查</title></head><body><h1>受害调查</h1><p>摘要：调查。</p><p>关键词：被害</p><h2>一、研究设计</h2><p>问卷调查数据用于分析犯罪原因。</p><h2>结论</h2><p>只支持描述。</p><h2>参考文献</h2><p>文献二。</p></body></html>", encoding="gbk")
        def manifest_record(path: Path, title: str, article_id: str) -> dict[str, Any]:
            return {"articleId": article_id, "discipline": "criminology", "status": "full_text_verified", "lawfulAccess": True, "filePath": str(path), "bytes": path.stat().st_size, "sha256": sha256_file(path), "title": title, "journalCode": "TEST"}
        manifest = root / "manifest.json"
        manifest.write_text(json.dumps({"records": [manifest_record(html_one, "网络犯罪治理研究", "A1"), manifest_record(html_two, "受害调查", "A2")]}), encoding="utf-8")
        sources, diagnostics = discover_sources(root, manifest, "criminology", False, 2)
        assert len(sources) == 2 and not diagnostics
        denied = manifest_record(html_two, "另一标题", "A3")
        denied["lawfulAccess"] = False
        manifest.write_text(json.dumps({"records": [denied]}), encoding="utf-8")
        selected, denied_diagnostics = discover_sources(root, manifest, "criminology", False, None)
        assert not selected and any(item["stage"] == "rights_status" for item in denied_diagnostics)
        html_preflight = inspect_html_text_integrity(
            html_one, "网络犯罪治理研究", max_html_bytes=DEFAULT_MAX_HTML_BYTES,
        )
        def complete_html_semantic_review(
            path: Path, preflight: Any,
        ) -> dict[str, Any]:
            return {
                "status": "complete",
                "sourceSha256": sha256_file(path),
                "coordinateSystemVersion": SOURCE_LINE_COORDINATE_VERSION,
                "extractorProfile": HTML_EXTRACTOR_PROFILE,
                "sourceLineMapSha256": preflight.source_line_map_sha256,
                "reviewedCategories": list(SEMANTIC_REVIEW_CATEGORIES),
                "preservationChecks": {
                    name: True for name in SEMANTIC_PRESERVATION_CHECKS
                },
                "manualExclusions": [],
                "reviewedBy": "synthetic-reviewer",
                "reviewedAt": "2026-09-03T12:00:00+08:00",
            }
        html_semantic_review = complete_html_semantic_review(html_one, html_preflight)
        html_observation = inspect_html_text_integrity(
            html_one,
            "网络犯罪治理研究",
            max_html_bytes=DEFAULT_MAX_HTML_BYTES,
            semantic_body_review=html_semantic_review,
            source_sha256=sha256_file(html_one),
        )
        assert html_observation.source_format == "html"
        assert html_observation.semantic_purity_status == "pass"
        for excluded in (
            "PRIVATE_SCRIPT", "HEADER_ONLY", "NAV_ONLY", "FOOTER_ONLY",
            "ABSTRACT_ONLY", "REFERENCES_ONLY",
        ):
            assert excluded not in html_observation.body_text
        features = compute_body_features(
            html_observation.body_text,
            min_body_chars=10,
            document_chars=html_observation.document_non_whitespace_chars,
            segmentation_status=html_observation.segmentation_status,
        )
        assert "judgment_document_analysis" in features["method_signals"]["tags"]
        assert features["argument_signals"]["present"]["prevention_or_governance"]
        assert "survey_or_self_report" not in features["method_signals"]["tags"]
        assert "interview_or_fieldwork" not in features["method_signals"]["tags"]
        assert "experiment" not in features["method_signals"]["tags"]
        try:
            analyse_source(sources[0], root, 10, 10)
        except RuntimeError as exc:
            assert "semantic body review is required" in str(exc)
        else:
            raise AssertionError("an unreviewed source was accepted for aggregation")
        bound_source = dict(sources[0])
        bound_source["manifest_body_binding_required"] = True
        bound_source["expected_body_binding"] = observation_manifest_binding_payload(
            html_observation
        )
        assert analyse_source(bound_source, root, 10, 10)["features"] == features
        reviewed_observation = inspect_html_text_integrity(
            html_one,
            "网络犯罪治理研究",
            max_html_bytes=DEFAULT_MAX_HTML_BYTES,
            article_body_boundary_review={
                "status": "complete",
                "start": {"sourceUnit": 4, "firstIncludedLineIndex": 0},
                "reviewedBy": "synthetic-reviewer",
                "reviewedAt": "2026-09-03T12:00:00+08:00",
            },
            semantic_body_review=html_semantic_review,
            source_sha256=sha256_file(html_one),
        )
        reviewed_bound_source = dict(bound_source)
        reviewed_bound_source["expected_body_binding"] = (
            observation_manifest_binding_payload(reviewed_observation)
        )
        reviewed_result = analyse_source(reviewed_bound_source, root, 10, 10)
        assert reviewed_result["features"]["text"]["body_char_count"] == (
            reviewed_observation.body_non_whitespace_chars
        )
        mismatched_source = dict(bound_source)
        mismatched_source["expected_body_binding"] = dict(
            bound_source["expected_body_binding"]
        )
        mismatched_source["expected_body_binding"]["bodyCharCount"] += 1
        try:
            analyse_source(mismatched_source, root, 10, 10)
        except RuntimeError as exc:
            assert "body-integrity binding mismatch" in str(exc)
        else:
            raise AssertionError("stale canonical body binding was accepted")
        repeated_header_pages = [
            "REPEATED_FALSE_HEADER\n摘要：边界。\n关键词：测试\n1. Introduction\n" + ("body evidence " * 300),
            "REPEATED_FALSE_HEADER\n" + ("middle evidence " * 300),
            "REPEATED_FALSE_HEADER\n" + ("more evidence " * 300),
            "REPEATED_FALSE_HEADER\nConclusion\n" + ("ending evidence " * 300) + "\nReferences",
        ]
        cleaned_header_segmentation = segment_article_body(repeated_header_pages)
        assert "REPEATED_FALSE_HEADER" not in cleaned_header_segmentation.body_text
        assert cleaned_header_segmentation.status == "pass"
        page_note_fixture = [
            "摘要：边界。\n关键词：测试\n一、问题的提出\n正文只作概念分析。",
            "正文继续论证〔5〕\n这一段仍属于正文。\n〔5〕详见相关资料，该注提到访谈资料、问卷调查数据和实验设计。",
            "结论\n结论仍属于概念分析。\n注释\n〔5〕注释全文。",
        ]
        page_note_segmentation = segment_article_body(page_note_fixture)
        assert page_note_segmentation.status == "pass"
        assert "访谈资料" not in page_note_segmentation.body_text
        page_note_features = compute_body_features(
            page_note_segmentation.body_text,
            min_body_chars=10,
            document_chars=page_note_segmentation.document_chars,
            segmentation_status=page_note_segmentation.status,
        )
        assert "interview_or_fieldwork" not in page_note_features["method_signals"]["tags"]
        assert "survey_or_self_report" not in page_note_features["method_signals"]["tags"]
        assert "experiment" not in page_note_features["method_signals"]["tags"]
        long_abstract = "摘要：" + ("长摘要不是正文。" * 1000) + "\n关键词：测试"
        rejected = compute_features(long_abstract, "伪造长摘要", min_body_chars=10)
        assert rejected["text"]["article_body_segmentation"] == "manual_review"
        assert rejected["text"]["body_quantity_status"] == "insufficient"
        sources, _ = discover_sources(root, None, "criminology", False, None)
        for source in sources:
            preflight = inspect_html_text_integrity(
                source["path"],
                source["title"],
                max_html_bytes=DEFAULT_MAX_HTML_BYTES,
            )
            semantic_review = complete_html_semantic_review(
                source["path"], preflight,
            )
            reviewed = inspect_html_text_integrity(
                source["path"],
                source["title"],
                max_html_bytes=DEFAULT_MAX_HTML_BYTES,
                semantic_body_review=semantic_review,
                source_sha256=sha256_file(source["path"]),
            )
            source["expected_body_binding"] = observation_manifest_binding_payload(
                reviewed
            )
        records = [analyse_source(source, root, 10, 10) for source in sources]
        aggregate = public_aggregate(records)
        rendered = json.dumps(aggregate, ensure_ascii=False)
        for sentinel in ("网络犯罪治理研究", "受害调查", "one.html", "two.html", records[0]["metadata"]["sha256"]):
            assert sentinel not in rendered
        assert aggregate["overall"]["article_count"] == 2
        assert aggregate["overall"]["human_coded_distribution"]["included"] is False
        assert "lexical_signals" in aggregate["overall"]
        assert "title_statistics" not in aggregate["overall"]
        assert aggregate["privacy"]["suppressed_small_group_article_count"] == 2
        count_records = [
            {"metadata": {"journal_code": "TEST"}},
            {"metadata": {"journal_code": "TEST"}},
        ]
        assert not journal_count_diagnostics(count_records, {"TEST"}, 2, "test")
        shortage = journal_count_diagnostics(count_records, {"TEST", "EMPTY"}, 2, "test")
        assert any(item["record"] == "EMPTY" for item in shortage)
        gate = root / "gate.json"
        full_journals = [
            {"journalCode": f"JOURNAL-{index + 1}", "targetCount": EXPECTED_PER_JOURNAL}
            for index in range(EXPECTED_CORPUS_JOURNAL_COUNT)
        ]
        full_records = [
            {"journalCode": journal["journalCode"], "discipline": "criminology"}
            for journal in full_journals
            for _ in range(EXPECTED_PER_JOURNAL)
        ]
        manifest.write_text(json.dumps({
            "schemaVersion": MANIFEST_SCHEMA,
            "validationScope": FULL_CORPUS_SCOPE,
            "journals": full_journals,
            "records": full_records,
        }), encoding="utf-8")
        manifest_sha = sha256_file(manifest)
        reliability_metric = {
            "n": 6, "agreements": 5, "agreementRate": round(5 / 6, 6),
            "expectedAgreement": round(1 / 3, 6), "cohensKappa": 0.75,
            "estimable": True, "contingency": {},
        }
        journal_results = {
            journal["journalCode"]: {
                "targetCount": EXPECTED_PER_JOURNAL,
                "sourceIntegrityVerifiedCount": EXPECTED_PER_JOURNAL,
                "semanticPurityVerifiedCount": EXPECTED_PER_JOURNAL,
                "doubleCoding": {
                    "validPairCount": 6,
                    "passed": True,
                    "fields": {
                        "argumentFunctionPrimary": reliability_metric,
                        "methodPrimary": reliability_metric,
                    },
                },
            }
            for journal in full_journals
        }
        gate.write_text(json.dumps({
            "schemaVersion": GATE_REPORT_SCHEMA,
            "protocolVersion": PROTOCOL_VERSION,
            "status": "passed",
            "validationScope": FULL_CORPUS_SCOPE,
            "validationPassed": True,
            "formalAggregationAllowed": True,
            "manifestName": manifest.name,
            "manifestSha256": manifest_sha,
            "journalCount": EXPECTED_CORPUS_JOURNAL_COUNT,
            "recordCount": EXPECTED_CORPUS_RECORD_COUNT,
            "targetRecordCount": EXPECTED_CORPUS_RECORD_COUNT,
            "selectionBindingVerifiedCount": EXPECTED_CORPUS_JOURNAL_COUNT,
            "sourceIntegritySummary": {
                "ephemerallyInspectedCount": EXPECTED_CORPUS_RECORD_COUNT,
                "verifiedCount": EXPECTED_CORPUS_RECORD_COUNT,
                "semanticPurityVerifiedCount": EXPECTED_CORPUS_RECORD_COUNT,
                "algorithmVersion": TEXT_INTEGRITY_ALGORITHM,
            },
            "journalResults": journal_results,
            "privacy": {
                "articleTextEphemerallyProcessed": True,
                "articleTextPersisted": False,
                "reportContainsArticleText": False,
                "reportContainsTitlesAuthorsPathsOrExcerpts": False,
                "sourceIntegrityCheckedByEphemeralExtraction": True,
            },
        }), encoding="utf-8")
        assert not close_read_gate_diagnostics(gate, manifest)
        diagnostic = json.loads(gate.read_text(encoding="utf-8"))
        diagnostic["validationScope"] = "journal-diagnostic"
        diagnostic["formalAggregationAllowed"] = False
        gate.write_text(json.dumps(diagnostic), encoding="utf-8")
        assert close_read_gate_diagnostics(gate, manifest)
        gate.write_text(json.dumps({**diagnostic,
            "validationScope": FULL_CORPUS_SCOPE,
            "formalAggregationAllowed": True,
        }), encoding="utf-8")
        stale = json.loads(gate.read_text(encoding="utf-8"))
        stale["manifestSha256"] = "0" * 64
        gate.write_text(json.dumps(stale), encoding="utf-8")
        assert close_read_gate_diagnostics(gate, manifest)
        assert close_read_gate_diagnostics(None, manifest)
    print("aggregate_criminology_corpus.py self-test: OK")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        run_self_test()
        return 0
    root = args.source_dir.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"--source-dir is not a directory: {root}")
    manifest = args.manifest.resolve(strict=True) if args.manifest else None
    work_dir = ensure_private_directory(args.work_dir)
    articles_dir = ensure_private_directory(work_dir / "articles")
    sources, errors = discover_sources(root, manifest, args.discipline, args.include_unlisted, args.expected_count)
    expected_journals = declared_journal_codes(manifest, args.discipline)
    errors.extend(journal_count_diagnostics(sources, expected_journals, args.expected_per_journal, "journal_source_count"))
    if not sources:
        write_json(work_dir / "errors.json", errors)
        raise RuntimeError(f"no verified PDF/HTML sources selected for discipline={args.discipline} under {root}")
    records: list[dict[str, Any]] = []
    aggregation_eligible_records: list[dict[str, Any]] = []
    seen_hashes: dict[str, str] = {}
    seen_titles: dict[str, str] = {}
    for index, source in enumerate(sources, start=1):
        path: Path = source["path"]
        try:
            record = analyse_source(source, root, args.timeout, args.min_body_chars)
            metadata, features = record["metadata"], record["features"]
            digest = metadata["sha256"]
            title_key = normalized_title(metadata["title"])
            if digest in seen_hashes:
                raise RuntimeError(f"duplicate content hash; duplicates private item {seen_hashes[digest]}")
            if title_key and title_key in seen_titles:
                raise RuntimeError(f"duplicate normalized title; duplicates private item {seen_titles[title_key]}")
            seen_hashes[digest] = metadata["article_id"]
            if title_key:
                seen_titles[title_key] = metadata["article_id"]
            records.append(record)
            if metadata["title_qa_status"].startswith("manual_review"):
                errors.append({"stage": "title_qa", "source_file": safe_metadata(path.name), "error_type": "ManualReviewRequired", "error": "title was not matched against opening text or HTML document title"})
            if features["text"]["body_quantity_status"] != "usable":
                errors.append({"stage": "body_quantity", "source_file": safe_metadata(path.name), "error_type": "InsufficientText", "error": f"extracted body has {features['text']['body_char_count']} non-whitespace characters; minimum is {args.min_body_chars}"})
            if (
                not metadata["title_qa_status"].startswith("manual_review")
                and features["text"]["body_quantity_status"] == "usable"
            ):
                aggregation_eligible_records.append(record)
            write_json(articles_dir / f"{metadata['article_id']}.json", record)
            print(f"[{index}/{len(sources)}] analysed {path.name}", file=sys.stderr)
        except (OSError, RuntimeError, subprocess.TimeoutExpired, UnicodeError) as exc:
            errors.append({"stage": "source_analysis", "source_file": safe_metadata(path.name), "error_type": type(exc).__name__, "error": safe_metadata(str(exc), "analysis failed", 500)})
            print(f"[{index}/{len(sources)}] failed {path.name}: {type(exc).__name__}", file=sys.stderr)
    if not records:
        write_json(work_dir / "errors.json", errors)
        raise RuntimeError("no sources were successfully analysed")
    errors.extend(
        journal_count_diagnostics(
            aggregation_eligible_records,
            expected_journals,
            args.expected_per_journal,
            "journal_eligible_count",
        )
    )
    errors.extend(close_read_gate_diagnostics(args.close_read_gate_report, manifest))
    write_csv(work_dir / "article-features.csv", map(private_csv_row, records))
    formal_ready = not errors
    aggregate_name = "aggregate-public.json" if formal_ready else "aggregate-provisional.json"
    aggregate_path = work_dir / aggregate_name
    aggregate = public_aggregate(aggregation_eligible_records)
    aggregate["release_gate"] = {
        "status": "formal" if formal_ready else "provisional",
        "diagnostic_count": len(errors),
        "expected_per_journal": args.expected_per_journal,
        "all_declared_journals_complete": not any(
            item.get("stage") in {"journal_source_count", "journal_eligible_count"}
            for item in errors
        ),
        "close_read_gate_report_supplied": args.close_read_gate_report is not None,
    }
    write_json(aggregate_path, aggregate)
    write_json(work_dir / "errors.json", errors)
    print(json.dumps({
        "discipline": args.discipline,
        "expected_count": args.expected_count,
        "expected_per_journal": args.expected_per_journal,
        "analysed": len(records),
        "aggregation_eligible": len(aggregation_eligible_records),
        "diagnostics": len(errors),
        "release_status": "formal" if formal_ready else "provisional",
        "aggregate": str(aggregate_path),
        "classification_note": CLASSIFICATION_NOTE,
    }, ensure_ascii=False))
    return 1 if args.strict and errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)
