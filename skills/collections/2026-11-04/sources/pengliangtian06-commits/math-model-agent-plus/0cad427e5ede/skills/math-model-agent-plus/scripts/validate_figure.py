#!/usr/bin/env python3
"""Validate competition-figure generators and figure-manifest records.

This standard-library preflight validates provenance, production/demo
separation, portable plotting source, output structure, and QA records. PDF
structure is parsed with ``pdfinfo`` when PDF outputs are present. It does not
replace statistical review or inspection of the rendered figure.

Adapted and substantially modified from nature-skills commit
17a8b719963b6fa92351ebb27d039a2714fa1b29 under Apache-2.0. See
THIRD_PARTY_NOTICES.md and licenses/nature-skills-Apache-2.0.txt.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


LEVELS = ("pass", "warning", "fail", "not_checked")
BACKEND_SUFFIXES = {
    ".py": "python",
    ".r": "r",
    ".rmd": "r",
    ".qmd": "r",
}
FIGURE_KINDS = {
    "prediction",
    "residual",
    "convergence",
    "stability",
    "sensitivity",
    "model-comparison",
    "ranking-contribution",
    "pareto-constraint",
    "data",
    "diagram",
    "concept",
    "flowchart",
}
OLD_SKILL_PATTERN = re.compile(
    r"(?:\b[1-6](?:start|analysis|coding|drawio|writing|verity)-mathmodel\b|"
    r"\bnature-[a-z0-9-]+\b|\.cc-switch|\.codex/skills)",
    re.IGNORECASE,
)
PRIVATE_PATH_PATTERN = re.compile(
    r"(?:/Users/[^/\s]+|/home/[^/\s]+|[A-Za-z]:\\Users\\[^\\\s]+)"
)


@dataclass(frozen=True)
class Finding:
    check_id: str
    level: str
    message: str
    evidence: list[str]
    figure_id: str | None = None


def finding(
    check_id: str,
    level: str,
    message: str,
    evidence: Iterable[str] = (),
    figure_id: str | None = None,
) -> Finding:
    if level not in LEVELS:
        raise ValueError(f"unknown finding level: {level}")
    return Finding(check_id, level, message, list(evidence), figure_id)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_vector_file(path: Path, strict: bool, figure_id: str | None) -> Finding:
    """Parse a vector file instead of trusting its suffix."""
    relative = path.name
    if path.suffix.lower() == ".svg":
        try:
            data = path.read_bytes()
            prefix = data[:4096]
            if re.search(br"<!ENTITY\b", prefix, re.IGNORECASE):
                raise ValueError("SVG entity declarations are not allowed")
            doctypes = re.findall(br"<!DOCTYPE[^>]*>", prefix, re.IGNORECASE | re.DOTALL)
            if doctypes:
                allowed = re.fullmatch(
                    br'''<!DOCTYPE\s+svg\s+PUBLIC\s+["']-//W3C//DTD\s+SVG\s+1\.1//EN["']\s+["']https?://www\.w3\.org/Graphics/SVG/1\.1/DTD/svg11\.dtd["']\s*>''',
                    doctypes[0],
                    re.IGNORECASE | re.DOTALL,
                )
                if len(doctypes) != 1 or not allowed or b"[" in doctypes[0]:
                    raise ValueError("only the standard SVG 1.1 public DOCTYPE is allowed")
                data = data.replace(doctypes[0], b"", 1)
            root = ET.fromstring(data)
            if root.tag.rsplit("}", 1)[-1].lower() != "svg":
                raise ValueError(f"root element is {root.tag!r}, not svg")
            return finding("FIGURE-FILE-CONTENT", "pass", f"SVG parses as XML with an svg root: {relative}", figure_id=figure_id)
        except (ET.ParseError, OSError, ValueError) as exc:
            return finding("FIGURE-FILE-CONTENT", "fail", f"Invalid SVG content: {relative}", [str(exc)], figure_id)

    if path.suffix.lower() == ".pdf":
        try:
            data = path.read_bytes()
        except OSError as exc:
            return finding("FIGURE-FILE-CONTENT", "fail", f"Cannot read PDF: {relative}", [str(exc)], figure_id)
        if not data[:1024].lstrip().startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
            return finding("FIGURE-FILE-CONTENT", "fail", f"Invalid PDF structure markers: {relative}", figure_id=figure_id)
        pdfinfo = shutil.which("pdfinfo")
        if not pdfinfo:
            level = "fail" if strict else "warning"
            return finding("FIGURE-FILE-CONTENT", level, f"PDF markers exist but pdfinfo is unavailable for structural parsing: {relative}", figure_id=figure_id)
        try:
            completed = subprocess.run(
                [pdfinfo, str(path)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return finding("FIGURE-FILE-CONTENT", "fail", f"Could not parse figure PDF: {relative}", [str(exc)], figure_id)
        pages = re.search(r"^Pages:\s+(\d+)", completed.stdout, re.MULTILINE)
        if completed.returncode or not pages or int(pages.group(1)) < 1:
            return finding("FIGURE-FILE-CONTENT", "fail", f"pdfinfo rejected figure PDF: {relative}", [completed.stdout[-1000:]], figure_id)
        return finding("FIGURE-FILE-CONTENT", "pass", f"PDF parses with {pages.group(1)} page(s): {relative}", figure_id=figure_id)

    return finding("FIGURE-FILE-CONTENT", "not_checked", f"No vector parser applies to: {relative}", figure_id=figure_id)


def normalize_sha_bindings(value: Any, expected_paths: list[str], label: str) -> tuple[dict[str, str], list[str]]:
    """Normalize one-file shorthand and path-to-SHA mappings used by QA records."""
    bindings: dict[str, str] = {}
    errors: list[str] = []
    if isinstance(value, str) and len(expected_paths) == 1:
        bindings[expected_paths[0]] = value
    elif isinstance(value, dict):
        for raw_path, digest in value.items():
            if isinstance(raw_path, str) and isinstance(digest, str):
                bindings[raw_path] = digest
            else:
                errors.append(f"{label} mapping keys and values must be strings")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("sha256"), str):
                errors.append(f"{label}[{index}] must contain string path and sha256 fields")
            else:
                bindings[item["path"]] = item["sha256"]
    else:
        errors.append(f"{label} must be a path-to-SHA mapping" + (" or a SHA string for one path" if len(expected_paths) == 1 else ""))
    if set(bindings) != set(expected_paths):
        missing = sorted(set(expected_paths) - set(bindings))
        extra = sorted(set(bindings) - set(expected_paths))
        if missing:
            errors.append(f"{label} missing paths: {missing}")
        if extra:
            errors.append(f"{label} has unexpected paths: {extra}")
    for raw_path, digest in bindings.items():
        if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            errors.append(f"{label}[{raw_path!r}] is not a SHA-256 digest")
    return {path: digest.lower() for path, digest in bindings.items()}, errors


def detect_backend(path: Path, requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        return BACKEND_SUFFIXES[path.suffix.lower()]
    except KeyError as exc:
        raise ValueError(f"cannot infer plotting backend from: {path.name}") from exc


def regex_hits(pattern: str, source: str, flags: int = re.IGNORECASE) -> list[str]:
    return [match.group(0).strip() for match in re.finditer(pattern, source, flags)][:8]


def check_source(path: Path, backend: str) -> list[Finding]:
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return [finding("SOURCE-READ", "fail", str(exc), [str(path)])]

    rows: list[Finding] = []
    if backend == "python":
        try:
            ast.parse(source)
            rows.append(finding("SOURCE-SYNTAX", "pass", "Python source parses"))
        except SyntaxError as exc:
            rows.append(
                finding(
                    "SOURCE-SYNTAX",
                    "fail",
                    f"Python syntax error on line {exc.lineno}: {exc.msg}",
                )
            )
    else:
        # A full R parser is not part of the Python standard library.
        pairs = {"(": ")", "[": "]", "{": "}"}
        stack: list[str] = []
        quote: str | None = None
        escaped = False
        broken = False
        for char in source:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif quote:
                if char == quote:
                    quote = None
            elif char in {'"', "'"}:
                quote = char
            elif char in pairs:
                stack.append(char)
            elif char in pairs.values() and (not stack or pairs[stack.pop()] != char):
                broken = True
                break
        level = "fail" if broken or stack or quote else "warning"
        message = "R delimiters are unbalanced" if level == "fail" else "Basic R delimiter check passed; use Rscript parse() for full validation"
        rows.append(finding("SOURCE-SYNTAX", level, message))

    old_hits = regex_hits(OLD_SKILL_PATTERN.pattern, source)
    rows.append(
        finding(
            "SOURCE-INDEPENDENCE",
            "fail" if old_hits else "pass",
            "Generator contains a dependency on an old or sibling skill" if old_hits else "No old/sibling skill dependency detected",
            old_hits,
        )
    )
    private_hits = regex_hits(PRIVATE_PATH_PATTERN.pattern, source, 0)
    rows.append(
        finding(
            "SOURCE-PORTABILITY",
            "fail" if private_hits else "pass",
            "Private absolute path embedded in generator" if private_hits else "No private absolute path detected",
            private_hits,
        )
    )

    random_hits = regex_hits(
        r"(?:np\.random\.|default_rng\s*\(|random\.(?:random|uniform|gauss|choice)\s*\(|\b(?:rnorm|runif|rpois)\s*\()",
        source,
    )
    demo_gate = bool(re.search(r"--demo|\bdemo_rows\b|\bargs\.demo\b|\bdemo_mode\b", source, re.IGNORECASE))
    if random_hits and not demo_gate:
        rows.append(finding("SYNTHETIC-GATE", "fail", "Synthetic/random data lacks an explicit demo gate", random_hits))
    elif random_hits:
        rows.append(finding("SYNTHETIC-GATE", "pass", "Synthetic data is isolated behind an explicit demo path", random_hits))
    else:
        rows.append(finding("SYNTHETIC-GATE", "pass", "No synthetic-data generator detected"))

    if random_hits:
        seeded = bool(re.search(r"(?:default_rng|seed|set\.seed)\s*\(\s*\d+", source, re.IGNORECASE))
        rows.append(
            finding(
                "RANDOM-SEED",
                "pass" if seeded else "fail",
                "Random demo generation has a fixed seed" if seeded else "Random generation lacks a fixed seed",
            )
        )

    has_input = bool(re.search(r"--input|read_csv|read\.csv|DictReader|loadtxt|genfromtxt", source, re.IGNORECASE))
    rows.append(
        finding(
            "REAL-DATA-INPUT",
            "pass" if has_input else "warning",
            "A real-data input path is present" if has_input else "No obvious real-data input operation found; confirm data is passed by the caller",
        )
    )

    rainbow = regex_hits(r"(?:\bjet\b|\brainbow\b|\bhsv\b)", source)
    rows.append(
        finding(
            "COLOR-ACCESSIBILITY",
            "fail" if rainbow else "pass",
            "Rainbow/jet/hsv palette detected" if rainbow else "No rainbow/jet/hsv palette detected",
            rainbow,
        )
    )
    font_sizes = [
        float(value)
        for value in re.findall(
            r"(?:font\.size|fontsize|labelsize|titlesize|legend\.fontsize|base_size)\s*['\"]?\s*[:=]\s*(\d+(?:\.\d+)?)",
            source,
            re.IGNORECASE,
        )
    ]
    if font_sizes and min(font_sizes) < 5:
        rows.append(finding("TEXT-SIZE", "fail", f"Detected text below 5 pt ({min(font_sizes):g} pt)"))
    elif font_sizes:
        rows.append(finding("TEXT-SIZE", "pass", f"Detected text sizes are at least 5 pt ({min(font_sizes):g} pt minimum)"))
    else:
        rows.append(finding("TEXT-SIZE", "warning", "No explicit font size detected; inspect at final insertion size"))

    has_labels = bool(
        re.search(
            r"set_(?:x|y)label\s*\(|\b(?:xlabel|ylabel)\s*=|\blabs\s*\(|\b[xy]lab\s*\(",
            source,
            re.IGNORECASE,
        )
    )
    rows.append(
        finding(
            "AXIS-LABELS",
            "pass" if has_labels else "warning",
            "Axis-labelling code detected" if has_labels else "No axis-labelling code detected; confirm axes and units are defined",
        )
    )

    has_vector = bool(re.search(r"\.pdf\b|\.svg\b|cairo_pdf\s*\(|svglite\s*\(", source, re.IGNORECASE))
    rows.append(
        finding(
            "VECTOR-EXPORT",
            "pass" if has_vector else "fail",
            "Vector export is configured" if has_vector else "No PDF or SVG export detected",
        )
    )
    tight = bool(re.search(r"bbox_inches\s*=\s*['\"]tight['\"]|tight_layout\s*\(|constrained_layout", source, re.IGNORECASE))
    rows.append(
        finding(
            "CROP-SAFETY",
            "pass" if tight else "warning",
            "Automatic crop/layout protection detected" if tight else "No crop/layout guard detected; inspect labels for clipping",
        )
    )

    exclusions = regex_hits(r"\.dropna\s*\(|\bna\.omit\s*\(|drop_na\s*\(|--drop-incomplete", source)
    if exclusions:
        tracked = bool(re.search(r"excluded|invalid|rows_(?:input|plotted)|n_before|n_after", source, re.IGNORECASE))
        rows.append(
            finding(
                "DATA-EXCLUSIONS",
                "pass" if tracked else "warning",
                "Exclusions appear to be counted" if tracked else "Possible row exclusions lack count tracking",
                exclusions,
            )
        )
    else:
        rows.append(finding("DATA-EXCLUSIONS", "pass", "No obvious silent row exclusion detected"))

    log_ops = regex_hits(r"(?:np\.)?log(?:2|10)?\s*\(|set_[xy]scale\s*\(\s*['\"]log", source)
    if log_ops:
        guarded = bool(re.search(r">\s*0|<=\s*0|strictly positive|clip\s*\(|epsilon|pseudocount", source, re.IGNORECASE))
        rows.append(
            finding(
                "LOG-GUARD",
                "pass" if guarded else "warning",
                "Log operation has a positivity guard" if guarded else "Log operation lacks an obvious positivity guard",
                log_ops,
            )
        )
    return rows


def project_path(root: Path, raw: str, label: str) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{label} must be a non-empty project-relative path")
    relative = Path(raw)
    if relative.is_absolute():
        raise ValueError(f"{label} must be project-relative: {raw}")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{label} escapes the project: {raw}") from exc
    return resolved


def path_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    if isinstance(value, dict):
        return [item for item in value.values() if isinstance(item, str)]
    return []


def validate_record(root: Path, record: Any, allow_synthetic: bool, strict: bool = False) -> list[Finding]:
    if not isinstance(record, dict):
        return [finding("FIGURE-SCHEMA", "fail", "Figure entry must be a JSON object")]
    figure_id = record.get("id") if isinstance(record.get("id"), str) else None
    required = ("id", "kind", "files", "source_data", "generator", "caption", "target_section", "qa_record", "synthetic")
    missing = [key for key in required if key not in record]
    rows = [
        finding(
            "FIGURE-SCHEMA",
            "fail" if missing else "pass",
            "Missing required figure fields" if missing else "Required figure fields are present",
            missing,
            figure_id,
        )
    ]
    if missing:
        return rows

    valid_id = isinstance(record["id"], str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", record["id"]))
    rows.append(finding("FIGURE-ID", "pass" if valid_id else "fail", "Figure ID is stable and portable" if valid_id else "Figure ID must use ASCII letters, digits, dots, underscores, or hyphens", figure_id=figure_id))
    kind = record["kind"]
    valid_kind = isinstance(kind, str) and bool(kind.strip())
    rows.append(finding("FIGURE-KIND", "pass" if valid_kind else "fail", f"Figure kind: {kind}" if valid_kind else "Figure kind must be non-empty", figure_id=figure_id))
    if valid_kind and kind not in FIGURE_KINDS:
        rows.append(finding("FIGURE-KIND-KNOWN", "warning", "Custom figure kind; document its interpretation", [kind], figure_id))

    synthetic = record["synthetic"]
    if not isinstance(synthetic, bool):
        rows.append(finding("FIGURE-SYNTHETIC", "fail", "synthetic must be a JSON boolean", figure_id=figure_id))
    elif synthetic and not allow_synthetic:
        rows.append(finding("FIGURE-SYNTHETIC", "fail", "Synthetic/demo figure is forbidden in a formal manifest", figure_id=figure_id))
    elif synthetic:
        rows.append(finding("FIGURE-SYNTHETIC", "warning", "Synthetic figure accepted only because --allow-synthetic was explicit", figure_id=figure_id))
    else:
        rows.append(finding("FIGURE-SYNTHETIC", "pass", "Figure is marked as real-data production output", figure_id=figure_id))

    files = path_values(record["files"])
    output_paths: dict[str, Path] = {}
    if not files:
        rows.append(finding("FIGURE-FILES", "fail", "files must contain at least one path", figure_id=figure_id))
    else:
        found_vector = False
        for raw in files:
            try:
                path = project_path(root, raw, "figure file")
                exists = path.is_file() and path.stat().st_size > 0
                if exists:
                    output_paths[raw] = path
                found_vector = found_vector or path.suffix.lower() in {".pdf", ".svg"}
                rows.append(finding("FIGURE-FILE", "pass" if exists else "fail", f"Figure output {'exists' if exists else 'is missing or empty'}: {raw}", figure_id=figure_id))
                if exists and path.suffix.lower() in {".pdf", ".svg"}:
                    rows.append(inspect_vector_file(path, strict, figure_id))
            except (OSError, ValueError) as exc:
                rows.append(finding("FIGURE-FILE", "fail", str(exc), figure_id=figure_id))
        rows.append(finding("FIGURE-VECTOR", "pass" if found_vector else "warning", "A vector output is present" if found_vector else "No PDF/SVG output is listed", figure_id=figure_id))

    sources = path_values(record["source_data"])
    source_paths: dict[str, Path] = {}
    source_required = kind not in {"diagram", "concept", "flowchart"}
    if source_required and not sources:
        rows.append(finding("FIGURE-PROVENANCE", "fail", "Data figure has no source_data", figure_id=figure_id))
    for raw in sources:
        try:
            path = project_path(root, raw, "source_data")
            exists = path.is_file()
            if exists:
                source_paths[raw] = path
            rows.append(finding("FIGURE-SOURCE", "pass" if exists else "fail", f"Source data {'exists' if exists else 'is missing'}: {raw}", figure_id=figure_id))
        except ValueError as exc:
            rows.append(finding("FIGURE-SOURCE", "fail", str(exc), figure_id=figure_id))

    generator: Path | None = None
    try:
        generator = project_path(root, record["generator"], "generator")
        rows.append(finding("FIGURE-GENERATOR", "pass" if generator.is_file() else "fail", f"Generator {'exists' if generator.is_file() else 'is missing'}: {record['generator']}", figure_id=figure_id))
    except ValueError as exc:
        rows.append(finding("FIGURE-GENERATOR", "fail", str(exc), figure_id=figure_id))
    for key in ("caption", "target_section"):
        valid = isinstance(record[key], str) and bool(record[key].strip())
        rows.append(finding(f"FIGURE-{key.upper().replace('_', '-')}", "pass" if valid else "fail", f"{key} is present" if valid else f"{key} must be non-empty", figure_id=figure_id))

    try:
        qa_path = project_path(root, record["qa_record"], "qa_record")
        qa = load_json(qa_path)
        if not isinstance(qa, dict):
            raise ValueError("QA record must contain a JSON object")
        rows.append(finding("FIGURE-QA", "pass", f"QA record loads: {record['qa_record']}", figure_id=figure_id))
        qa_synthetic = qa.get("synthetic")
        if not isinstance(synthetic, bool) or not isinstance(qa_synthetic, bool) or qa_synthetic != synthetic:
            rows.append(finding("FIGURE-QA-SYNTHETIC", "fail", "Manifest and QA synthetic flags disagree", [f"manifest={synthetic!r}", f"qa={qa.get('synthetic')!r}"], figure_id))
        else:
            rows.append(finding("FIGURE-QA-SYNTHETIC", "pass", "Manifest and QA synthetic flags agree", figure_id=figure_id))

        binding_errors: list[str] = []
        if qa.get("figure_id") != figure_id:
            binding_errors.append(f"figure_id mismatch: manifest={figure_id!r}, qa={qa.get('figure_id')!r}")
        if generator is None or not generator.is_file():
            binding_errors.append("generator is unavailable for SHA-256 binding")
        else:
            expected_generator = sha256_file(generator)
            actual_generator = qa.get("generator_sha256")
            if not isinstance(actual_generator, str) or actual_generator.lower() != expected_generator:
                binding_errors.append(f"generator_sha256 mismatch: expected {expected_generator}, got {actual_generator!r}")

        source_value = qa.get("source_sha256", qa.get("source_data_sha256"))
        source_bindings, source_errors = normalize_sha_bindings(source_value, sources, "source_sha256") if sources else ({}, [])
        binding_errors.extend(source_errors)
        for raw, path in source_paths.items():
            expected_hash = sha256_file(path)
            if source_bindings.get(raw) != expected_hash:
                binding_errors.append(f"source_sha256 mismatch for {raw}: expected {expected_hash}, got {source_bindings.get(raw)!r}")

        output_value = qa.get("output_sha256", qa.get("outputs_sha256"))
        output_bindings, output_errors = normalize_sha_bindings(output_value, files, "output_sha256")
        binding_errors.extend(output_errors)
        for raw, path in output_paths.items():
            expected_hash = sha256_file(path)
            if output_bindings.get(raw) != expected_hash:
                binding_errors.append(f"output_sha256 mismatch for {raw}: expected {expected_hash}, got {output_bindings.get(raw)!r}")
        rows.append(finding("FIGURE-QA-BINDING", "pass" if not binding_errors else "fail", "QA record is bound to the figure ID, generator, source data, and outputs" if not binding_errors else "QA provenance bindings are missing or stale", binding_errors, figure_id))

        visual = qa.get("visual_inspection", qa.get("visual_status", "not_checked"))
        if visual in {"pass", "passed", True}:
            rows.append(finding("FIGURE-VISUAL-QA", "pass", "Visual QA is recorded as passed", figure_id=figure_id))
        elif visual in {"fail", "failed", False}:
            rows.append(finding("FIGURE-VISUAL-QA", "fail", "Visual QA is recorded as failed", figure_id=figure_id))
        else:
            rows.append(finding("FIGURE-VISUAL-QA", "warning", "Rendered appearance still requires visual inspection", figure_id=figure_id))
    except (OSError, ValueError) as exc:
        rows.append(finding("FIGURE-QA", "fail", str(exc), figure_id=figure_id))

    if generator and generator.is_file() and generator.suffix.lower() in BACKEND_SUFFIXES:
        backend = BACKEND_SUFFIXES[generator.suffix.lower()]
        for row in check_source(generator, backend):
            rows.append(Finding(row.check_id, row.level, row.message, row.evidence, figure_id))
    return rows


def summarize(rows: list[Finding], strict: bool) -> dict[str, Any]:
    counts = {level: sum(row.level == level for row in rows) for level in LEVELS}
    ready = counts["fail"] == 0 and (not strict or counts["warning"] == 0)
    return {"ready": ready, "strict": strict, "counts": counts}


def render_text(scope: str, rows: list[Finding], strict: bool) -> str:
    summary = summarize(rows, strict)
    lines = ["Math Model Figure Preflight", f"scope: {scope}", ""]
    for row in rows:
        label = f" [{row.figure_id}]" if row.figure_id else ""
        lines.append(f"[{row.level.upper()}] {row.check_id}{label}: {row.message}")
        lines.extend(f"  - {item}" for item in row.evidence)
    counts = summary["counts"]
    lines.extend(
        [
            "",
            f"summary: {counts['pass']} pass, {counts['warning']} warning, {counts['fail']} fail",
            f"verdict: {'READY FOR VISUAL QA' if summary['ready'] else 'FIX BEFORE DELIVERY'}",
            "note: static checks do not prove statistical correctness or rendered legibility",
        ]
    )
    return "\n".join(lines)


def run_self_test() -> None:
    good = '''
import argparse
import numpy as np
import matplotlib.pyplot as plt
p = argparse.ArgumentParser(); p.add_argument("--input"); p.add_argument("--demo", action="store_true")
rng = np.random.default_rng(20260802)  # demo only
fig, ax = plt.subplots(); ax.set_xlabel("Time (s)"); ax.set_ylabel("Value")
fig.savefig("figure.pdf", bbox_inches="tight")
'''
    bad = '''
import numpy as np
x = np.random.normal(size=5)
open("/Users/example/private.csv")
cmap = "jet"
'''
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        good_path = root / "good.py"
        bad_path = root / "bad.py"
        good_path.write_text(good, encoding="utf-8")
        bad_path.write_text(bad, encoding="utf-8")
        assert not [row for row in check_source(good_path, "python") if row.level == "fail"]
        bad_ids = {row.check_id for row in check_source(bad_path, "python") if row.level == "fail"}
        assert {"SOURCE-PORTABILITY", "SYNTHETIC-GATE", "COLOR-ACCESSIBILITY", "VECTOR-EXPORT"} <= bad_ids


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="standalone Python or R figure generator")
    parser.add_argument("--backend", choices=("auto", "python", "r"), default="auto")
    parser.add_argument("--project", type=Path, help="validate figures/manifest.json in this project")
    parser.add_argument("--manifest", default="figures/manifest.json", help="project-relative figure manifest")
    parser.add_argument("--figure-id", action="append", default=[], help="validate only this figure ID; repeatable")
    parser.add_argument("--allow-synthetic", action="store_true", help="allow demo records for explicit tests only")
    parser.add_argument("--strict", action="store_true", help="make warnings block readiness")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--self-test", action="store_true", help="run dependency-free internal tests")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        run_self_test()
        print("validate_figure.py self-test: PASS")
        return 0
    if args.source is None and args.project is None:
        parser.error("provide SOURCE, --project, or --self-test")

    rows: list[Finding] = []
    scopes: list[str] = []
    try:
        if args.source is not None:
            source = args.source.expanduser().resolve()
            if not source.is_file():
                raise ValueError(f"source file not found: {source}")
            backend = detect_backend(source, args.backend)
            rows.extend(check_source(source, backend))
            scopes.append(str(source))

        if args.project is not None:
            root = args.project.expanduser().resolve()
            if not root.is_dir():
                raise ValueError(f"project directory not found: {root}")
            manifest_path = project_path(root, args.manifest, "manifest")
            payload = load_json(manifest_path)
            if not isinstance(payload, dict) or not isinstance(payload.get("figures"), list):
                raise ValueError("figure manifest must be an object with a figures array")
            records = payload["figures"]
            if args.figure_id:
                requested = set(args.figure_id)
                records = [record for record in records if isinstance(record, dict) and record.get("id") in requested]
                found = {record.get("id") for record in records}
                missing = sorted(requested - found)
                if missing:
                    rows.append(finding("FIGURE-SELECTION", "fail", "Requested figure IDs not found", missing))
            seen: set[str] = set()
            for record in records:
                figure_id = record.get("id") if isinstance(record, dict) else None
                if isinstance(figure_id, str) and figure_id in seen:
                    rows.append(finding("FIGURE-ID-UNIQUE", "fail", "Duplicate figure ID", [figure_id], figure_id))
                elif isinstance(figure_id, str):
                    seen.add(figure_id)
                rows.extend(validate_record(root, record, args.allow_synthetic, args.strict))
            if not records:
                rows.append(finding("FIGURE-MANIFEST", "warning", "No figure records selected"))
            scopes.append(str(manifest_path))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = summarize(rows, args.strict)
    if args.json:
        print(json.dumps({"scope": scopes, "summary": summary, "findings": [asdict(row) for row in rows]}, ensure_ascii=False, indent=2))
    else:
        print(render_text(", ".join(scopes), rows, args.strict))
    return 0 if summary["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
