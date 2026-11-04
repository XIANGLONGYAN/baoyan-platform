#!/usr/bin/env python3
"""Independently verify a Math Model Agent Plus project and emit audit reports."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from _common import (
    append_command,
    atomic_write_json,
    atomic_write_text,
    load_json,
    load_manifest,
    manifest_basis_sha256,
    sha256_file,
)
from compile_paper import compile_to, infer_engine_and_entry, pdf_metadata
from results_ledger import (
    LedgerError,
    render_latex,
    render_typst,
    source_sha256,
    validate_ledger,
)


PHASES = ("intake", "analysis", "implementation", "visualization", "writing", "audit")
REFERENCE_STATUSES = {"verified", "partially_verified", "unverifiable", "rejected"}
REQUIRED_REFERENCE_FIELDS = {
    "cite_key", "title", "authors", "year", "venue", "doi", "url",
    "discovery_source", "verification_source", "verification_status",
}
REVIEW_FILES = {
    "mathematics": "reports/review-mathematics.md",
    "reproducibility": "reports/review-reproducibility.md",
    "readability": "reports/review-readability.md",
}
PLACEHOLDERS = [
    re.compile(pattern, re.I)
    for pattern in (
        r"\[(?:paper title|team number|school name|keyword\d|a/b(?:/c(?:/d)?)?)\]",
        r"\[(?:\u8bba\u6587\u6807\u9898|\u8bba\u6587\u9898\u76ee|\u961f\u4f0d\u7f16\u53f7|\u62a5\u540d\u5e8f\u53f7|\u53c2\u8d5b\u961f\u53f7|\u5b66\u6821\u540d\u79f0|\u6210\u5458\s*[abc]|\u5173\u952e\u8bcd\d|\u7ade\u8d5b\u5e74\u4efd|\u5c4a\u6570)\]",
        r"\u5728\u6b64\u5904|(?:\u4e2d\u6587)?\u6458\u8981\u5185\u5bb9|\u6a21\u578b\u5047\u8bbe\u4e8c|\u8bba\u6587\u7684\u9898\u76ee\uff08\u4e09\u53f7\u9ed1\u4f53\uff09",
        r"Team\s*\\?#\s*(?:20\d{10,}|0{4,})",
        r"\b(?:0\.896|0\.923)\b|Random Forest achieves the best|\u968f\u673a\u68ee\u6797\u7684\u6d4b\u8bd5\u96c6",
        r"summary content\s*--\s*this is the most important part",
        r"summary:\s*problem overview\s*\+",
        r"author\s+[a-z]\.|example\.com|journal name|title of the paper",
        r"\u4f5c\u8005(?:\u4e00|\u4e8c|\u4e09|\u56db|\u4e94|\u516d|\u4e03|\u516b|\u4e5d|\u5341)|\u9898\u540d\[[jmd]\]|\u8bba\u6587\u9898\u76ee\u4e00",
        r"\b(?:todo|tbd|fixme|lorem ipsum|author_input_needed)\b",
    )
]
PRIVATE_PATH = re.compile(r"(?:/Users/[^/\s]+|/home/[^/\s]+|[A-Za-z]:\\Users\\[^\\\s]+)")
INTERNAL_LEAK = re.compile(r"(?:1start-mathmodel|2analysis-modeling|3coding-visual|4drawio|5writing|6verity|\.cc-switch|\.codex/skills|run-manifest\.json|ANALYSIS_MODELING_REPORT|CLAIM_EVIDENCE_LEDGER|\b(?:main|sub|coding|review)\s+agent\b|\b(?:system|developer)\s+prompt\b)", re.I)


@dataclass
class Check:
    check_id: str
    category: str
    status: str
    severity: str
    message: str
    evidence: list[str]
    remediation: str
    required: bool = True


def check(check_id: str, category: str, status: str, severity: str, message: str, evidence: list[str] | None = None, remediation: str = "", required: bool = True) -> Check:
    if status not in {"pass", "fail", "warning", "not_checked"}:
        raise ValueError(f"invalid check status: {status}")
    return Check(check_id, category, status, severity, message, evidence or [], remediation, required)


def safe_path(root: Path, raw: str, label: str) -> Path:
    if not isinstance(raw, str) or "\\" in raw:
        raise ValueError(f"{label} must use a project-relative POSIX path")
    pure = PurePosixPath(raw)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
        raise ValueError(f"{label} must be normalized and project-relative: {raw!r}")
    path = (root / pure).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes the project: {raw!r}") from exc
    return path


def run(command: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        completed = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, check=False)
        return completed.returncode, completed.stdout
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return 124, output + f"\nTIMEOUT after {timeout}s"


def check_manifest(root: Path, rows: list[Check]) -> dict[str, Any] | None:
    path = root / "run-manifest.json"
    if not path.is_file():
        rows.append(check("MANIFEST-EXISTS", "structure", "fail", "hard", "run-manifest.json is missing", remediation="Initialize or reconstruct the project manifest."))
        return None
    try:
        manifest = load_manifest(root)
    except ValueError as exc:
        rows.append(check("MANIFEST-SCHEMA", "structure", "fail", "hard", str(exc)))
        return None
    required = {"schema_version", "skill_version", "project_status", "profile", "inputs", "phases", "decision_log", "commands", "open_issues"}
    missing = sorted(required - set(manifest))
    rows.append(check("MANIFEST-SCHEMA", "structure", "pass" if not missing else "fail", "hard", "Manifest has required top-level fields" if not missing else "Manifest is missing required fields", missing))
    phases = manifest.get("phases")
    phase_ok = isinstance(phases, dict) and tuple(phases) == PHASES
    rows.append(check("MANIFEST-PHASE-IDS", "workflow", "pass" if phase_ok else "fail", "hard", "Canonical phase IDs and order are present" if phase_ok else "Manifest phase IDs/order are invalid", [str(list(phases) if isinstance(phases, dict) else phases)]))
    if isinstance(phases, dict):
        bad: list[str] = []
        for phase in PHASES[:-1]:
            if not isinstance(phases.get(phase), dict) or phases[phase].get("status") != "approved":
                bad.append(f"{phase}={phases.get(phase, {}).get('status') if isinstance(phases.get(phase), dict) else 'missing'}")
        audit_status = phases.get("audit", {}).get("status") if isinstance(phases.get("audit"), dict) else None
        if audit_status not in {"in_progress", "awaiting_approval", "approved"}:
            bad.append(f"audit={audit_status}")
        rows.append(check("WORKFLOW-READY", "workflow", "pass" if not bad else "fail", "hard", "All upstream phases are approved and audit is active" if not bad else "Project phases are not ready for audit", bad))
    open_issues = [item for item in manifest.get("open_issues", []) if isinstance(item, dict) and item.get("status") not in {"resolved", "closed"}]
    rows.append(check("OPEN-ISSUES", "workflow", "pass" if not open_issues else "fail", "hard", "No unresolved open issues" if not open_issues else "Unresolved project issues remain", [str(item.get("id", item)) for item in open_issues]))

    changed: list[str] = []
    for item in manifest.get("inputs", []):
        try:
            path = safe_path(root, item["path"], "input path")
            if not path.is_file() or sha256_file(path) != item.get("sha256"):
                changed.append(str(item.get("path")))
        except (OSError, ValueError, KeyError) as exc:
            changed.append(str(exc))
    rows.append(check("INPUT-HASHES", "provenance", "pass" if not changed else "fail", "hard", "All registered inputs match SHA-256" if not changed else "Registered inputs changed or disappeared", changed))

    changed_artifacts: list[str] = []
    for phase in PHASES[:-1]:
        record = phases.get(phase, {}) if isinstance(phases, dict) else {}
        if record.get("status") != "approved":
            continue
        approval = record.get("approval")
        if not isinstance(approval, dict):
            changed_artifacts.append(f"{phase}:missing approval record")
            continue
        snapshots = approval.get("artifacts")
        basis = approval.get("manifest_basis_sha256")
        if not isinstance(snapshots, list) or not isinstance(basis, str):
            changed_artifacts.append(f"{phase}:legacy approval lacks integrity bindings")
            continue
        for snapshot in snapshots:
            try:
                path = safe_path(root, snapshot["path"], "approved artifact")
                if (
                    not path.is_file()
                    or sha256_file(path) != snapshot.get("sha256")
                    or path.stat().st_size != snapshot.get("size")
                ):
                    changed_artifacts.append(f"{phase}:{snapshot.get('path')}")
            except (OSError, ValueError, KeyError, TypeError) as exc:
                changed_artifacts.append(f"{phase}:{exc}")
        try:
            if manifest_basis_sha256(manifest, phase) != basis:
                changed_artifacts.append(f"{phase}:manifest basis changed")
        except (ValueError, TypeError) as exc:
            changed_artifacts.append(f"{phase}:{exc}")
    rows.append(check("APPROVED-ARTIFACTS", "provenance", "pass" if not changed_artifacts else "fail", "hard", "Approved artifacts match recorded hashes" if not changed_artifacts else "Approved artifacts changed after approval", changed_artifacts))
    return manifest


def check_required_files(root: Path, rows: list[Check]) -> None:
    required = [
        "plan.md", "todo.md", "reports/ANALYSIS_MODELING_REPORT.md",
        "reports/CLAIM_EVIDENCE_LEDGER.md", "code/run_all.py",
        "results/results.json", "reports/RESULTS_REPORT.md",
        "figures/manifest.json", "reports/FIGURE_REPORT.md",
        "references/references.json", "paper/submission.pdf",
    ]
    missing = []
    for relative in required:
        path = root / relative
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(relative)
    rows.append(check("REQUIRED-ARTIFACTS", "structure", "pass" if not missing else "fail", "hard", "All contracted artifacts exist and are non-empty" if not missing else "Required artifacts are missing or empty", missing))


def check_results(root: Path, rows: list[Check]) -> list[dict[str, Any]]:
    ledger_path = root / "results" / "results.json"
    if not ledger_path.is_file():
        return []
    try:
        payload = load_json(ledger_path)
        records = validate_ledger(payload, project=root)
        rows.append(check("RESULTS-SCHEMA", "numeric", "pass", "hard", f"Results ledger validates ({len(records)} records)"))
    except (LedgerError, ValueError, OSError) as exc:
        rows.append(check("RESULTS-SCHEMA", "numeric", "fail", "hard", str(exc)))
        return []
    digest = source_sha256(ledger_path)
    expected = {
        root / "paper" / "generated" / "results.typ": render_typst(records, digest),
        root / "paper" / "generated" / "results.tex": render_latex(records, digest),
    }
    mismatches: list[str] = []
    for path, content in expected.items():
        try:
            if path.read_bytes() != content.encode("utf-8"):
                mismatches.append(f"{path.relative_to(root).as_posix()}: content differs")
        except FileNotFoundError:
            mismatches.append(f"{path.relative_to(root).as_posix()}: missing")
        except OSError as exc:
            mismatches.append(f"{path.relative_to(root).as_posix()}: {exc}")
    rows.append(check("RESULT-MACROS", "numeric", "pass" if not mismatches else "fail", "hard", "Typst and LaTeX macros exactly match deterministic regeneration" if not mismatches else "Generated numeric macros are missing or differ from deterministic regeneration", mismatches, "Run results_ledger.py render --force after reviewing the ledger."))

    paper_sources = source_documents(root)
    typst_include = any(
        resolves_generated_include(path, text, root / "paper" / "generated" / "results.typ", "typst")
        for path, text in paper_sources.items()
        if path.suffix.lower() == ".typ"
    )
    latex_include = any(
        resolves_generated_include(path, text, root / "paper" / "generated" / "results.tex", "latex")
        for path, text in paper_sources.items()
        if path.suffix.lower() == ".tex"
    )
    typst_uses: set[str] = set()
    latex_uses: set[str] = set()
    for path, text in paper_sources.items():
        if path.suffix.lower() == ".typ":
            typst_uses.update(re.findall(r'#(?:[A-Za-z][\w-]*\.)?mma-result(?:-with-unit|-unit)?\s*\(\s*"([A-Za-z][A-Za-z0-9_.-]*)"', text))
        elif path.suffix.lower() == ".tex":
            latex_uses.update(re.findall(r"\\MMAResult(?:WithUnit|Unit)?\s*\{\s*([A-Za-z][A-Za-z0-9_.-]*)\s*\}", text))
    known_keys = {record["key"] for record in records}
    active_engines = {path.suffix.lower() for path in paper_sources}
    include_ok = (".typ" not in active_engines or typst_include) and (".tex" not in active_engines or latex_include)
    used_keys = typst_uses | latex_uses
    unknown_keys = sorted(used_keys - known_keys)
    use_ok = bool(used_keys) and not unknown_keys
    evidence = [
        f"typst_include={typst_include}",
        f"latex_include={latex_include}",
        f"used_keys={sorted(used_keys)}",
    ]
    evidence.extend(f"unknown macro key: {key}" for key in unknown_keys)
    rows.append(check("RESULT-MACRO-USE", "numeric", "pass" if include_ok and use_ok else "fail", "hard", "Paper sources include generated macros and call a ledger accessor" if include_ok and use_ok else "Paper sources do not verifiably include and use generated result macros", evidence, "Include the generated file through a real Typst/LaTeX directive and call its accessor with a ledger key."))

    hard_coded: list[str] = []
    for record in records:
        display = record["display_value"].strip()
        # Once a single-digit key is consumed through a macro, unrelated equation and
        # heading digits are too ambiguous to treat as evidence of hard-coding.
        if re.fullmatch(r"[+-]?\d", display) and record["key"] in used_keys:
            continue
        pattern = re.compile(
            rf"(?<![0-9A-Za-z_])(?<!\d\.){re.escape(display)}(?![0-9A-Za-z_]|\.\d)"
        )
        for path, text in paper_sources.items():
            if pattern.search(text):
                hard_coded.append(f"{path.relative_to(root).as_posix()}:{record['key']}={display}")
    rows.append(check("RESULT-HARD-CODED", "numeric", "pass" if not hard_coded else "fail", "hard", "No ledger display value is hard-coded in paper sources" if not hard_coded else "Paper source hard-codes values that must come from generated result macros", hard_coded, "Replace each literal with mma-result/MMAResult accessors."))
    return records


def strip_typst_comments(text: str) -> str:
    """Remove line and nested block comments while preserving strings."""
    output: list[str] = []
    index = 0
    block_depth = 0
    quote = False
    escaped = False
    while index < len(text):
        pair = text[index:index + 2]
        char = text[index]
        if block_depth:
            if pair == "/*":
                block_depth += 1
                index += 2
            elif pair == "*/":
                block_depth -= 1
                index += 2
            else:
                if char == "\n":
                    output.append("\n")
                index += 1
            continue
        if not quote and pair == "//":
            newline = text.find("\n", index + 2)
            if newline < 0:
                break
            output.append("\n")
            index = newline + 1
            continue
        if not quote and pair == "/*":
            block_depth = 1
            index += 2
            continue
        output.append(char)
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quote = False
        elif char == '"':
            quote = True
        index += 1
    return "".join(output)


def strip_latex_comments(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        index = 0
        while True:
            index = line.find("%", index)
            if index < 0:
                break
            backslashes = 0
            cursor = index - 1
            while cursor >= 0 and line[cursor] == "\\":
                backslashes += 1
                cursor -= 1
            if backslashes % 2 == 0:
                line = line[:index] + ("\n" if line.endswith("\n") else "")
                break
            index += 1
        lines.append(line)
    return "".join(lines)


def source_documents(root: Path) -> dict[Path, str]:
    documents: dict[Path, str] = {}
    generated = (root / "paper" / "generated").resolve()
    for path in (root / "paper").rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".typ", ".tex"}:
            continue
        try:
            path.resolve().relative_to(generated)
            continue
        except ValueError:
            pass
        text = path.read_text(encoding="utf-8", errors="replace")
        documents[path] = strip_typst_comments(text) if path.suffix.lower() == ".typ" else strip_latex_comments(text)
    return documents


def resolves_generated_include(source: Path, text: str, expected: Path, engine: str) -> bool:
    if engine == "typst":
        candidates = re.findall(r'#(?:import|include)\s+"([^"]+)"', text)
    else:
        candidates = re.findall(r"\\(?:input|include)\s*\{([^}]+)\}", text)
    for raw in candidates:
        variants = [raw]
        if engine == "latex" and not Path(raw).suffix:
            variants.append(raw + ".tex")
        for value in variants:
            for base in (source.parent, expected.parent.parent):
                if (base / value).resolve() == expected.resolve():
                    return True
    return False


def check_figures(root: Path, rows: list[Check], timeout: int) -> None:
    script = Path(__file__).resolve().parent / "validate_figure.py"
    code, output = run([sys.executable, str(script), "--project", str(root), "--strict", "--json"], root, timeout)
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        rows.append(check("FIGURE-VALIDATION", "figures", "fail", "hard", "Figure validator did not emit JSON", [output[-2000:]]))
        return
    findings = payload.get("findings", [])
    failures = [f"{item.get('check_id')}:{item.get('message')}" for item in findings if item.get("level") == "fail"]
    warnings = [f"{item.get('check_id')}:{item.get('message')}" for item in findings if item.get("level") == "warning"]
    rows.append(check("FIGURE-VALIDATION", "figures", "pass" if not failures and code == 0 else "fail", "hard", "Figure manifest and provenance validate" if not failures and code == 0 else "Figure validation failed", failures))
    if warnings:
        rows.append(check("FIGURE-WARNINGS", "figures", "warning", "warning", "Figure validation emitted warnings", warnings, required=False))


def citation_keys_from_paper(root: Path) -> set[str]:
    keys: set[str] = set()
    typst_sources: list[str] = []
    latex_sources: list[str] = []
    for path in (root / "paper").rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".typ", ".tex"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix.lower() == ".typ":
            typst_sources.append(strip_typst_comments(text))
        else:
            latex_sources.append(strip_latex_comments(text))
    key_pattern = r"[A-Za-z][A-Za-z0-9:_-]*(?:\.[A-Za-z0-9:_-]+)*"
    declared: set[str] = set()
    found: set[str] = set()
    for text in typst_sources:
        declared.update(re.findall(rf"<({key_pattern})>", text))
        declared.update(re.findall(r'#label\s*\(\s*"([^"]+)"', text))
        found.update(re.findall(rf"(?<![\w@])@({key_pattern})", text))
    keys.update(found - declared)
    for text in latex_sources:
        for group in re.findall(r"\\cite\w*\s*\{([^}]+)\}", text):
            keys.update(item.strip() for item in group.split(",") if item.strip())
    return keys


def check_references(root: Path, rows: list[Check]) -> None:
    path = root / "references" / "references.json"
    if not path.is_file():
        return
    try:
        payload = load_json(path)
    except ValueError as exc:
        rows.append(check("REFERENCE-SCHEMA", "references", "fail", "hard", str(exc)))
        return
    records = payload.get("references") if isinstance(payload, dict) else None
    errors: list[str] = []
    known: dict[str, dict[str, Any]] = {}
    if not isinstance(records, list):
        errors.append("root.references must be an array")
        records = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append(f"references[{index}] is not an object")
            continue
        missing = sorted(REQUIRED_REFERENCE_FIELDS - set(record))
        if missing:
            errors.append(f"references[{index}] missing {missing}")
            continue
        key = record.get("cite_key")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9:._-]*", key) or key in known:
            errors.append(f"references[{index}] has invalid/duplicate cite_key")
            continue
        if record.get("verification_status") not in REFERENCE_STATUSES:
            errors.append(f"{key} has invalid verification_status")
        if not record.get("doi") and not record.get("url"):
            errors.append(f"{key} has neither DOI nor URL")
        known[key] = record
    rows.append(check("REFERENCE-SCHEMA", "references", "pass" if not errors else "fail", "hard", "Reference ledger validates" if not errors else "Reference ledger is invalid", errors))
    cited = citation_keys_from_paper(root)
    missing_keys = sorted(cited - set(known))
    disallowed = sorted(key for key in cited & set(known) if known[key].get("verification_status") in {"unverifiable", "rejected"})
    rows.append(check("CITATION-KEYS", "references", "pass" if not missing_keys else "fail", "hard", "Every paper citation key exists" if not missing_keys else "Paper has unresolved citation keys", missing_keys))
    rows.append(check("CITATION-STATUS", "references", "pass" if not disallowed else "fail", "hard", "Cited references have an eligible verification status" if not disallowed else "Paper cites rejected or unverifiable references", disallowed))
    bib = root / "references" / "references.bib"
    if cited:
        bib_keys = set(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)", bib.read_text(encoding="utf-8", errors="replace"))) if bib.is_file() else set()
        absent = sorted(cited - bib_keys)
        rows.append(check("BIBTEX-KEYS", "references", "pass" if not absent else "fail", "hard", "Cited keys resolve in references.bib" if not absent else "references.bib is missing cited keys", absent))


def check_paper_text(root: Path, rows: list[Check]) -> None:
    placeholder_hits: list[str] = []
    private_hits: list[str] = []
    internal_hits: list[str] = []
    for path in (root / "paper").rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".typ", ".tex", ".bib", ".md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        relative = path.relative_to(root).as_posix()
        for pattern in PLACEHOLDERS:
            match = pattern.search(text)
            if match:
                placeholder_hits.append(f"{relative}:{match.group(0)[:80]}")
        match = PRIVATE_PATH.search(text)
        if match:
            private_hits.append(f"{relative}:{match.group(0)}")
        match = INTERNAL_LEAK.search(text)
        if match:
            internal_hits.append(f"{relative}:{match.group(0)}")
    rows.append(check("PAPER-PLACEHOLDERS", "submission", "pass" if not placeholder_hits else "fail", "hard", "No placeholders or sample bibliography entries detected" if not placeholder_hits else "Paper contains placeholders or sample content", placeholder_hits))
    rows.append(check("PRIVATE-PATHS", "submission", "pass" if not private_hits else "fail", "hard", "No private absolute paths detected" if not private_hits else "Paper leaks private paths", private_hits))
    rows.append(check("INTERNAL-LEAKS", "submission", "pass" if not internal_hits else "fail", "hard", "No internal workflow or skill names detected" if not internal_hits else "Paper leaks internal workflow terminology", internal_hits))


def compare_ledgers(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    before_artifacts: dict[str, str] | None = None,
    after_root: Path | None = None,
) -> list[str]:
    right = {record["key"]: record for record in after}
    errors: list[str] = []
    exact_fields = (
        "question_id", "metric", "display_value", "unit", "source_run",
        "source_artifact", "tolerance",
    )
    for record in before:
        other = right.get(record["key"])
        if other is None:
            errors.append(f"missing result after rerun: {record['key']}")
            continue
        for field in exact_fields:
            if other.get(field) != record.get(field):
                errors.append(f"{record['key']}.{field} changed: {record.get(field)!r} -> {other.get(field)!r}")
        tolerance = Decimal(str(record["tolerance"]))
        difference = abs(Decimal(str(record["raw_value"])) - Decimal(str(other["raw_value"])))
        if difference > tolerance:
            errors.append(f"{record['key']}.raw_value changed beyond original tolerance {tolerance}")
    errors.extend(f"new result after rerun: {key}" for key in sorted(set(right) - {record["key"] for record in before}))
    if before_artifacts is not None and after_root is not None:
        for relative, expected_hash in sorted(before_artifacts.items()):
            try:
                path = safe_path(after_root, relative, "rerun source artifact")
                actual_hash = sha256_file(path)
                if actual_hash != expected_hash:
                    errors.append(f"source artifact changed after rerun: {relative}")
            except (OSError, ValueError) as exc:
                errors.append(f"source artifact was not regenerated: {relative}: {exc}")
    return errors


def copy_project(root: Path, target: Path) -> None:
    ignored = shutil.ignore_patterns(".git", "__pycache__", "paper-backups", "audit-history", "rendered-pages")
    shutil.copytree(root, target, ignore=ignored)


def check_rerun(root: Path, rows: list[Check], current: list[dict[str, Any]], timeout: int, skip: bool) -> None:
    if skip:
        rows.append(check("CLEAN-RERUN", "reproducibility", "not_checked", "hard", "Clean rerun was explicitly skipped", remediation="Run verification without --skip-rerun."))
        return
    entry = root / "code" / "run_all.py"
    if not entry.is_file() or not current:
        rows.append(check("CLEAN-RERUN", "reproducibility", "fail", "hard", "Cannot rerun without code/run_all.py and a valid ledger"))
        return
    original_artifacts: dict[str, str] = {}
    try:
        original_payload = load_json(root / "results" / "results.json")
        if not isinstance(original_payload, dict):
            raise ValueError("results ledger root is not an object")
        original_schema = original_payload.get("schema_version")
        for record in current:
            relative = record["source_artifact"]
            original_artifacts[relative] = sha256_file(safe_path(root, relative, "result source artifact"))
    except (OSError, ValueError, KeyError) as exc:
        rows.append(check("CLEAN-RERUN", "reproducibility", "fail", "hard", f"Cannot snapshot contracted generated artifacts: {exc}"))
        return
    with tempfile.TemporaryDirectory(prefix="mma-rerun-") as raw_temp:
        copied = (Path(raw_temp) / "project").resolve()
        copy_project(root, copied)
        contracted = {"results/results.json", *original_artifacts}
        try:
            for relative in sorted(contracted):
                path = safe_path(copied, relative, "contracted generated output")
                if path.is_symlink() or path.is_file():
                    path.unlink()
                elif path.exists():
                    raise ValueError(f"contracted output is not a file: {relative}")
        except (OSError, ValueError) as exc:
            rows.append(check("CLEAN-RERUN", "reproducibility", "fail", "hard", f"Could not clean copied generated outputs: {exc}"))
            return
        code, output = run([sys.executable, "code/run_all.py"], copied, timeout)
        if code:
            rows.append(check("CLEAN-RERUN", "reproducibility", "fail", "hard", f"code/run_all.py exited {code}", [output[-3000:]]))
            return
        try:
            rerun_payload = load_json(copied / "results" / "results.json")
            after = validate_ledger(rerun_payload, project=copied)
            differences = compare_ledgers(current, after, original_artifacts, copied)
            if rerun_payload.get("schema_version") != original_schema:
                differences.append(f"ledger schema_version changed: {original_schema!r} -> {rerun_payload.get('schema_version')!r}")
        except (LedgerError, ValueError, OSError) as exc:
            differences = [str(exc)]
        rows.append(check("CLEAN-RERUN", "reproducibility", "pass" if not differences else "fail", "hard", "Clean-copy rerun reproduces the results ledger" if not differences else "Clean-copy rerun changed or invalidated results", differences))


def check_compile(root: Path, rows: list[Check], timeout: int, skip: bool) -> None:
    if skip:
        rows.append(check("FRESH-COMPILE", "submission", "not_checked", "hard", "Fresh paper compilation was explicitly skipped", remediation="Run verification without --skip-compile."))
        return
    try:
        engine, entry = infer_engine_and_entry(root, "auto", None)
        with tempfile.TemporaryDirectory(prefix="mma-paper-check-") as raw_temp:
            output = Path(raw_temp) / ("main.pdf" if engine == "typst" else f"{entry.stem}.pdf")
            runs, _ = compile_to(engine, entry, output, timeout)
            metadata = pdf_metadata(output)
            submission = root / "paper" / "submission.pdf"
            submitted_hash = sha256_file(submission) if submission.is_file() else None
            fresh_hash = metadata.get("sha256")
        matched = isinstance(fresh_hash, str) and fresh_hash == submitted_hash
        evidence = [json.dumps({"runs": runs, "fresh_pdf": metadata, "submission_sha256": submitted_hash}, ensure_ascii=False)]
        rows.append(check("FRESH-COMPILE", "submission", "pass" if matched else "fail", "hard", f"Fresh {engine} compilation exactly matches paper/submission.pdf" if matched else "Fresh compilation does not match paper/submission.pdf", evidence, "Recompile and explicitly replace submission.pdf, then repeat visual QA."))
    except (ValueError, OSError) as exc:
        rows.append(check("FRESH-COMPILE", "submission", "fail", "hard", str(exc)))


def submission_pdf_info(root: Path, rows: list[Check], timeout: int) -> dict[str, Any] | None:
    pdf = root / "paper" / "submission.pdf"
    if not pdf.is_file() or pdf.stat().st_size < 1000:
        rows.append(check("SUBMISSION-PDF", "submission", "fail", "hard", "paper/submission.pdf is missing or empty"))
        return None
    try:
        metadata = pdf_metadata(pdf)
        pages = int(metadata.get("pages", 0))
        if pages < 1:
            raise ValueError("pdfinfo is required to verify a positive submission page count")
        rows.append(check("SUBMISSION-PDF", "submission", "pass", "hard", f"Submission PDF is readable ({pages} pages, {metadata['size']} bytes)"))
    except (ValueError, OSError) as exc:
        rows.append(check("SUBMISSION-PDF", "submission", "fail", "hard", str(exc)))
        return None
    renderer = shutil.which("pdftoppm")
    if not renderer:
        rows.append(check("PDF-RENDER", "visual", "not_checked", "hard", "pdftoppm is unavailable"))
        return metadata
    with tempfile.TemporaryDirectory(prefix="mma-render-") as raw_temp:
        prefix = Path(raw_temp) / "page"
        code, output = run([renderer, "-png", "-r", "96", str(pdf), str(prefix)], root, timeout)
        rendered = sorted(Path(raw_temp).glob("page-*.png"))
        good = code == 0 and len(rendered) == pages and all(path.stat().st_size > 100 for path in rendered)
    rows.append(check("PDF-RENDER", "visual", "pass" if good else "fail", "hard", "Every PDF page rendered to a non-empty image" if good else "PDF page rendering failed or page count differed", [] if good else [output[-2000:], f"rendered={len(rendered)}, expected={pages}"]))
    return metadata


def check_visual_qa(root: Path, rows: list[Check], pdf_info: dict[str, Any] | None, raw_path: str) -> bool:
    try:
        path = safe_path(root, raw_path, "visual QA path")
        payload = load_json(path)
        reviewed = payload.get("reviewed_pages") if isinstance(payload, dict) else None
        issues = payload.get("issues") if isinstance(payload, dict) else None
        passed = isinstance(payload, dict) and payload.get("passed") is True and isinstance(reviewed, list) and isinstance(issues, list) and not issues
        pages = int(pdf_info["pages"]) if pdf_info is not None else None
        pdf_hash = str(pdf_info["sha256"]) if pdf_info is not None else None
        qa_hash = payload.get("pdf_sha256") if isinstance(payload, dict) else None
        qa_pages = payload.get("page_count") if isinstance(payload, dict) else None
        if pages is None or pdf_hash is None:
            passed = False
        else:
            try:
                if isinstance(reviewed, list) and any(isinstance(value, bool) for value in reviewed):
                    raise ValueError("reviewed_pages must contain page numbers")
                reviewed_ints = [int(value) for value in reviewed] if isinstance(reviewed, list) else []
                if isinstance(qa_pages, bool):
                    raise ValueError("page_count must be an integer")
                qa_pages_int = int(qa_pages)
            except (TypeError, ValueError):
                reviewed_ints = []
                qa_pages_int = -1
            current_pdf = root / "paper" / "submission.pdf"
            current_hash = sha256_file(current_pdf)
            passed = passed and current_hash == pdf_hash
            pdf_hash = current_hash
            passed = passed and sorted(reviewed_ints) == list(range(1, pages + 1))
            passed = passed and qa_hash == pdf_hash and qa_pages_int == pages
        evidence = [
            f"reviewed_pages={reviewed}", f"issues={issues}",
            f"qa_pdf_sha256={qa_hash}", f"current_pdf_sha256={pdf_hash}",
            f"qa_page_count={qa_pages}", f"current_page_count={pages}",
        ]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        passed = False
        evidence = [str(exc)]
    rows.append(check("VISUAL-QA", "visual", "pass" if passed else "not_checked", "hard", "Visual QA covers every page and is bound to the current submission SHA-256" if passed else "A complete visual review bound to the current PDF SHA-256 and page count is missing", evidence, "Render every current page, inspect it, and record pdf_sha256, page_count, reviewed_pages, issues, and passed in paper/visual-qa.json."))
    return passed


def build_provenance(
    root: Path,
    manifest: dict[str, Any] | None,
    pdf_info: dict[str, Any] | None,
    raw_visual_qa: str,
) -> dict[str, Any]:
    qa_path = safe_path(root, raw_visual_qa, "visual QA path")
    return {
        "manifest_basis_phase": "audit",
        "manifest_basis_sha256": manifest_basis_sha256(manifest, "audit") if manifest else None,
        "submission_path": "paper/submission.pdf",
        "submission_sha256": pdf_info.get("sha256") if pdf_info else None,
        "submission_page_count": pdf_info.get("pages") if pdf_info else None,
        "visual_qa_path": qa_path.relative_to(root).as_posix(),
        "visual_qa_sha256": sha256_file(qa_path) if qa_path.is_file() else None,
    }


def check_independent_reviews(root: Path, rows: list[Check]) -> None:
    for lens, relative in REVIEW_FILES.items():
        category = f"review-{lens}"
        path = root / relative
        if not path.is_file():
            rows.append(check(f"REVIEW-{lens.upper()}", category, "not_checked", "hard", f"Independent {lens} review is missing", [relative]))
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        verdicts = re.findall(r"^\s*VERDICT\s*:\s*(PASS|FAIL)\s*$", text, re.I | re.M)
        if len(verdicts) != 1:
            rows.append(check(f"REVIEW-{lens.upper()}", category, "fail", "hard", f"{relative} must contain exactly one VERDICT: PASS or FAIL"))
        elif verdicts[0].upper() == "PASS" and len(text.strip()) >= 120:
            rows.append(check(f"REVIEW-{lens.upper()}", category, "pass", "hard", f"Independent {lens} review passed", [relative]))
        else:
            rows.append(check(f"REVIEW-{lens.upper()}", category, "fail", "hard", f"Independent {lens} review failed or lacks evidence", [relative]))


def summarize(rows: list[Check], visual_qa_passed: bool, strict_warnings: bool) -> dict[str, Any]:
    hard_errors = sum(item.status == "fail" and item.severity == "hard" for item in rows)
    warnings = sum(item.status == "warning" for item in rows)
    required_not_checked = sum(item.status == "not_checked" and item.required for item in rows)
    conclusion = "PASS" if hard_errors == 0 and required_not_checked == 0 and visual_qa_passed and (not strict_warnings or warnings == 0) else "FAIL"
    return {
        "checks": len(rows),
        "hard_errors": hard_errors,
        "warnings": warnings,
        "required_not_checked": required_not_checked,
        "visual_qa_passed": visual_qa_passed,
        "conclusion": conclusion,
    }


def markdown_report(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Independent Verification Report", "",
    ]
    sections = [
        ("Inputs And Environment", {"structure", "workflow", "provenance"}),
        ("Automated Check Summary", {"numeric", "figures", "references"}),
        ("Mathematical Correctness Review", {"review-mathematics"}),
        ("Computational Robustness And Reproducibility", {"reproducibility", "review-reproducibility"}),
        ("Judge Readability And Submission", {"submission", "review-readability"}),
        ("PDF Visual Inspection", {"visual"}),
    ]
    findings = payload["checks"]
    emitted: set[str] = set()
    for title, categories_for_section in sections:
        lines.extend([f"## {title}", ""])
        if title == "Automated Check Summary":
            lines.extend([
                f"- Hard errors: {summary['hard_errors']}",
                f"- Warnings: {summary['warnings']}",
                f"- Required checks not completed: {summary['required_not_checked']}",
                f"- Visual QA passed: {str(summary['visual_qa_passed']).lower()}",
                "",
            ])
        section = [item for item in findings if item["category"] in categories_for_section and item["check_id"] not in emitted]
        if not section:
            lines.append("No checks recorded.")
        for item in section:
            emitted.add(item["check_id"])
            lines.append(f"- [{item['status'].upper()}] `{item['check_id']}`: {item['message']}")
            lines.extend(f"  Evidence: {value}" for value in item["evidence"][:5])
            if item["remediation"]:
                lines.append(f"  Remediation: {item['remediation']}")
        lines.append("")
    hard = [item for item in findings if item["status"] == "fail" and item["severity"] == "hard"]
    warnings = [item for item in findings if item["status"] == "warning"]
    outstanding = [item for item in findings if item["status"] in {"fail", "warning", "not_checked"}]
    lines.extend(["## Hard Errors", ""])
    lines.extend(["None."] if not hard else [f"- `{item['check_id']}`: {item['message']}" for item in hard])
    lines.extend(["", "## Warnings", ""])
    lines.extend(["None."] if not warnings else [f"- `{item['check_id']}`: {item['message']}" for item in warnings])
    lines.extend(["", "## Outstanding Issues", ""])
    lines.extend(["None."] if not outstanding else [f"- `{item['check_id']}` ({item['status']}): {item['message']}" for item in outstanding])
    lines.extend(["", "## Final Conclusion", "", payload["conclusion"], ""])
    return "\n".join(lines)


def backup_report(path: Path) -> None:
    if not path.is_file():
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    history = path.parent / "audit-history" / stamp
    serial = 1
    while history.exists():
        history = path.parent / "audit-history" / f"{stamp}-{serial}"
        serial += 1
    history.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, history / path.name)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("--output-json", default="reports/verify.json")
    parser.add_argument("--output-md", default="reports/VERIFY_REPORT.md")
    parser.add_argument("--visual-qa", default="paper/visual-qa.json")
    parser.add_argument("--skip-rerun", action="store_true")
    parser.add_argument("--skip-compile", action="store_true")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--strict-warnings", action="store_true")
    parser.add_argument("--replace-reports", action="store_true", help="replace previous reports without archiving them")
    parser.add_argument("--json", action="store_true", help="also print the report JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project = args.project.expanduser().resolve()
    command = ["verify_project.py", *(argv if argv is not None else sys.argv[1:])]
    exit_code = 2
    artifacts: list[str] = []
    try:
        if not project.is_dir():
            raise ValueError(f"project directory not found: {project}")
        if args.timeout < 1:
            raise ValueError("--timeout must be positive")
        rows: list[Check] = []
        manifest = check_manifest(project, rows)
        check_required_files(project, rows)
        results = check_results(project, rows)
        check_figures(project, rows, args.timeout)
        check_references(project, rows)
        check_paper_text(project, rows)
        check_rerun(project, rows, results, args.timeout, args.skip_rerun)
        check_compile(project, rows, args.timeout, args.skip_compile)
        pdf_info = submission_pdf_info(project, rows, args.timeout)
        visual_qa_passed = check_visual_qa(project, rows, pdf_info, args.visual_qa)
        check_independent_reviews(project, rows)
        summary = summarize(rows, visual_qa_passed, args.strict_warnings)
        payload = {
            "schema_version": "1.0",
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "project": ".",
            "summary": summary,
            "conclusion": summary["conclusion"],
            "provenance": build_provenance(project, manifest, pdf_info, args.visual_qa),
            "checks": [asdict(item) for item in rows],
        }
        output_json = safe_path(project, args.output_json, "output JSON")
        output_md = safe_path(project, args.output_md, "output Markdown")
        if not args.replace_reports:
            backup_report(output_json)
            backup_report(output_md)
        atomic_write_json(output_json, payload)
        atomic_write_text(output_md, markdown_report(payload))
        artifacts = [output_json.relative_to(project).as_posix(), output_md.relative_to(project).as_posix()]
        exit_code = 0 if summary["conclusion"] == "PASS" else 1
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"{summary['conclusion']}: {summary['hard_errors']} hard error(s), {summary['warnings']} warning(s), {summary['required_not_checked']} required not checked")
        return exit_code
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exit_code
    finally:
        try:
            append_command(project, command, exit_code, artifacts, project, "audit")
        except (OSError, ValueError, KeyError):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
