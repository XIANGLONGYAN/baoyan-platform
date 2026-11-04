#!/usr/bin/env python3
"""Validate the results ledger and render paper-facing value macros.

The ledger is the single source of truth for headline numbers.  This CLI is
dependency-free and deliberately strict: a displayed number must parse as a
finite decimal and agree with its raw value within the declared absolute
tolerance (expressed in the result's unit).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any


REQUIRED_FIELDS = (
    "key",
    "question_id",
    "metric",
    "raw_value",
    "display_value",
    "unit",
    "source_run",
    "source_artifact",
    "tolerance",
)
KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
DISPLAY_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


class LedgerError(ValueError):
    """An invalid input ledger or unsafe output operation."""


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LedgerError(f"file not found: {path}") from exc
    except OSError as exc:
        raise LedgerError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise LedgerError(f"invalid JSON in {path}: {exc}") from exc


def decimal_value(value: int | float | str, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise LedgerError(f"{label} is not numeric") from exc
    if not result.is_finite():
        raise LedgerError(f"{label} must be finite")
    return result


def validate_text(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise LedgerError(f"{label} must be a string")
    if not allow_empty and not value.strip():
        raise LedgerError(f"{label} must not be empty")
    if any(ord(char) < 32 and char not in "\t" for char in value):
        raise LedgerError(f"{label} contains a control character")
    return value


def validate_artifact_path(value: Any, label: str) -> str:
    path = validate_text(value, label)
    if "\\" in path:
        raise LedgerError(f"{label} must use project-relative POSIX separators")
    pure = PurePosixPath(path)
    if pure.is_absolute() or not pure.parts or ".." in pure.parts or "." in pure.parts:
        raise LedgerError(f"{label} must be a normalized project-relative path")
    return pure.as_posix()


def validate_ledger(
    payload: Any,
    *,
    project: Path | None = None,
) -> list[dict[str, Any]]:
    """Return validated records or raise one error containing all findings."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        raise LedgerError("ledger root must be a JSON object")
    if "schema_version" not in payload:
        errors.append("root: missing required field 'schema_version'")
    elif not isinstance(payload["schema_version"], (str, int)) or isinstance(
        payload["schema_version"], bool
    ):
        errors.append("root.schema_version must be a string or integer")
    records = payload.get("results")
    if not isinstance(records, list):
        errors.append("root.results must be a JSON array")
        records = []
    if not records:
        errors.append("root.results must contain at least one result")

    seen: dict[str, int] = {}
    validated: list[dict[str, Any]] = []
    project_resolved = project.resolve() if project else None

    for index, record in enumerate(records):
        prefix = f"results[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{prefix} must be a JSON object")
            continue
        missing = [field for field in REQUIRED_FIELDS if field not in record]
        if missing:
            errors.append(f"{prefix}: missing required field(s): {', '.join(missing)}")
            continue
        try:
            key = validate_text(record["key"], f"{prefix}.key")
            if not KEY_RE.fullmatch(key):
                raise LedgerError(
                    f"{prefix}.key must match {KEY_RE.pattern!r} (safe ASCII identifier)"
                )
            if key in seen:
                raise LedgerError(
                    f"{prefix}.key duplicates results[{seen[key]}].key: {key!r}"
                )
            seen[key] = index

            validate_text(record["question_id"], f"{prefix}.question_id")
            validate_text(record["metric"], f"{prefix}.metric")
            validate_text(record["unit"], f"{prefix}.unit", allow_empty=True)
            validate_text(record["source_run"], f"{prefix}.source_run")
            artifact = validate_artifact_path(
                record["source_artifact"], f"{prefix}.source_artifact"
            )

            raw = record["raw_value"]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise LedgerError(f"{prefix}.raw_value must be a JSON number")
            if not math.isfinite(raw):
                raise LedgerError(f"{prefix}.raw_value must be finite")
            raw_decimal = decimal_value(raw, f"{prefix}.raw_value")

            display = validate_text(record["display_value"], f"{prefix}.display_value")
            if not DISPLAY_RE.fullmatch(display.strip()):
                raise LedgerError(
                    f"{prefix}.display_value must be a plain finite number; put units "
                    "in the unit field"
                )
            display_decimal = decimal_value(display.strip(), f"{prefix}.display_value")

            tolerance = record["tolerance"]
            if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
                raise LedgerError(f"{prefix}.tolerance must be a JSON number")
            if not math.isfinite(tolerance) or tolerance < 0:
                raise LedgerError(
                    f"{prefix}.tolerance must be a finite, non-negative absolute tolerance"
                )
            tolerance_decimal = decimal_value(tolerance, f"{prefix}.tolerance")
            difference = abs(raw_decimal - display_decimal)
            if difference > tolerance_decimal:
                raise LedgerError(
                    f"{prefix}.display_value differs from raw_value by {difference}, "
                    f"exceeding tolerance {tolerance_decimal} {record['unit']}"
                )

            if project_resolved is not None:
                artifact_path = (project_resolved / artifact).resolve()
                try:
                    artifact_path.relative_to(project_resolved)
                except ValueError as exc:
                    raise LedgerError(
                        f"{prefix}.source_artifact escapes the project root"
                    ) from exc
                if not artifact_path.is_file():
                    raise LedgerError(
                        f"{prefix}.source_artifact does not exist: {artifact}"
                    )
            validated.append(record)
        except LedgerError as exc:
            errors.append(str(exc))

    if errors:
        raise LedgerError("ledger validation failed:\n- " + "\n- ".join(errors))
    return validated


def typst_string(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def latex_text(value: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "#": r"\#",
        "$": r"\$",
        "%": r"\%",
        "&": r"\&",
        "_": r"\_",
        "^": r"\textasciicircum{}",
        "~": r"\textasciitilde{}",
    }
    return "".join(replacements.get(char, char) for char in value)


def json_number(value: int | float) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def render_typst(records: list[dict[str, Any]], source_hash: str) -> str:
    lines = [
        "// Generated by results_ledger.py; do not edit.",
        f"// Source SHA-256: {source_hash}",
        "#let mma-results = (",
    ]
    for record in sorted(records, key=lambda item: item["key"]):
        lines.extend(
            [
                f"  {typst_string(record['key'])}: (",
                f"    value: {typst_string(record['display_value'].strip())},",
                f"    raw: {json_number(record['raw_value'])},",
                f"    unit: {typst_string(record['unit'])},",
                f"    metric: {typst_string(record['metric'])},",
                f"    tolerance: {json_number(record['tolerance'])},",
                "  ),",
            ]
        )
    lines.extend(
        [
            ")",
            "#let mma-result(key) = mma-results.at(key).value",
            "#let mma-result-unit(key) = mma-results.at(key).unit",
            "#let mma-result-with-unit(key) = {",
            "  let item = mma-results.at(key)",
            "  if item.unit == \"\" { item.value } else { [#item.value~#item.unit] }",
            "}",
            "",
        ]
    )
    return "\n".join(lines)


def render_latex(records: list[dict[str, Any]], source_hash: str) -> str:
    lines = [
        "% Generated by results_ledger.py; do not edit.",
        f"% Source SHA-256: {source_hash}",
        r"\providecommand{\MMAResult}[1]{\csname mmaresult:#1\endcsname}",
        r"\providecommand{\MMAResultUnit}[1]{\csname mmaunit:#1\endcsname}",
        r"\providecommand{\MMAResultWithUnit}[1]{\MMAResult{#1}\if\relax\detokenize\expandafter{\MMAResultUnit{#1}}\relax\else\,\MMAResultUnit{#1}\fi}",
    ]
    for record in sorted(records, key=lambda item: item["key"]):
        key = record["key"]
        lines.append(
            rf"\expandafter\def\csname mmaresult:{key}\endcsname"
            rf"{{{latex_text(record['display_value'].strip())}}}"
        )
        lines.append(
            rf"\expandafter\def\csname mmaunit:{key}\endcsname"
            rf"{{{latex_text(record['unit'])}}}"
        )
    lines.append("")
    return "\n".join(lines)


def source_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def backup_path(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    serial = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}.{serial}")
        serial += 1
    return candidate


def preflight_output(path: Path, content: str, *, force: bool, backup: bool) -> bool:
    """Return True when a write is needed; reject an unapproved replacement."""
    if not path.exists():
        return True
    if not path.is_file():
        raise LedgerError(f"output exists and is not a regular file: {path}")
    try:
        existing = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LedgerError(f"cannot inspect existing output {path}: {exc}") from exc
    if existing == content:
        return False
    if not force and not backup:
        raise LedgerError(
            f"refusing to overwrite existing output: {path} (use --force or --backup)"
        )
    return True


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_outputs(
    outputs: list[tuple[Path, str]], *, force: bool, backup: bool
) -> tuple[list[Path], list[Path]]:
    decisions = [
        preflight_output(path, content, force=force, backup=backup)
        for path, content in outputs
    ]
    backups: list[Path] = []
    if backup:
        for (path, _), should_write in zip(outputs, decisions):
            if should_write and path.exists():
                destination = backup_path(path)
                shutil.copy2(path, destination)
                backups.append(destination)
    written: list[Path] = []
    for (path, content), should_write in zip(outputs, decisions):
        if should_write:
            atomic_write(path, content)
            written.append(path)
    return written, backups


def project_from_args(raw: str | None) -> Path | None:
    if raw is None:
        return None
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        raise LedgerError(f"project directory not found: {path}")
    return path


def output_paths(args: argparse.Namespace, ledger: Path) -> tuple[Path, Path]:
    project = project_from_args(args.project)
    if args.typst:
        typst = Path(args.typst).expanduser().resolve()
    elif project:
        typst = project / "paper" / "generated" / "results.typ"
    elif ledger.parent.name == "results":
        typst = ledger.parent.parent / "paper" / "generated" / "results.typ"
    else:
        typst = ledger.parent / "results.typ"
    if args.latex:
        latex = Path(args.latex).expanduser().resolve()
    elif project:
        latex = project / "paper" / "generated" / "results.tex"
    elif ledger.parent.name == "results":
        latex = ledger.parent.parent / "paper" / "generated" / "results.tex"
    else:
        latex = ledger.parent / "results.tex"
    if typst == latex:
        raise LedgerError("Typst and LaTeX outputs must be different paths")
    return typst, latex


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate results/results.json and generate deterministic paper macros."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="validate a results ledger")
    validate.add_argument("ledger", help="path to results.json")
    validate.add_argument(
        "--project", help="project root; when set, source_artifact files must exist"
    )
    validate.add_argument("--json", action="store_true", help="print a JSON summary")

    render = subparsers.add_parser(
        "render", help="validate the ledger and generate Typst and LaTeX macros"
    )
    render.add_argument("ledger", help="path to results.json")
    render.add_argument(
        "--project", help="project root; also sets default paper/generated outputs"
    )
    render.add_argument("--typst", help="Typst output path")
    render.add_argument("--latex", help="LaTeX output path")
    replacement = render.add_mutually_exclusive_group()
    replacement.add_argument(
        "--force", action="store_true", help="replace differing output files"
    )
    replacement.add_argument(
        "--backup",
        action="store_true",
        help="back up differing output files before replacement",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        ledger_path = Path(args.ledger).expanduser().resolve()
        project = project_from_args(args.project)
        payload = load_json(ledger_path)
        records = validate_ledger(payload, project=project)

        if args.command == "validate":
            summary = {
                "valid": True,
                "ledger": str(ledger_path),
                "result_count": len(records),
                "keys": sorted(record["key"] for record in records),
            }
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                print(f"valid: {len(records)} result(s) in {ledger_path}")
            return 0

        typst_path, latex_path = output_paths(args, ledger_path)
        digest = source_sha256(ledger_path)
        outputs = [
            (typst_path, render_typst(records, digest)),
            (latex_path, render_latex(records, digest)),
        ]
        written, backups = write_outputs(
            outputs, force=args.force, backup=args.backup
        )
        for path in written:
            print(f"wrote {path}")
        for path, _ in outputs:
            if path not in written:
                print(f"unchanged {path}")
        for path in backups:
            print(f"backup {path}")
        return 0
    except LedgerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"ERROR: filesystem operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
