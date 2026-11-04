#!/usr/bin/env python3
"""Run local, non-network PDF resume checks with tools already installed."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check a resume PDF with available local PDF utilities."
    )
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--expected-pages", type=int)
    parser.add_argument("--expected-size", choices=("a4", "letter"))
    parser.add_argument(
        "--require-text",
        action="store_true",
        help="Fail if pdftotext is unavailable or the extracted text is sparse",
    )
    parser.add_argument(
        "--must-contain",
        action="append",
        default=[],
        help="Exact representative text that must survive extraction; may be repeated",
    )
    return parser.parse_args()


def run(argv: list[str]) -> tuple[int, str]:
    completed = subprocess.run(
        argv,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return completed.returncode, completed.stdout


def tool(name: str) -> str | None:
    return shutil.which(name)


def page_size_points(value: str) -> tuple[float, float] | None:
    match = re.search(r"([0-9.]+)\s+x\s+([0-9.]+)\s+pts", value, re.IGNORECASE)
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))


def matches_expected_size(actual: tuple[float, float], expected: str) -> bool:
    expected_points = {"a4": (595.28, 841.89), "letter": (612.0, 792.0)}[expected]
    width, height = actual
    target_width, target_height = expected_points
    return abs(width - target_width) <= 5 and abs(height - target_height) <= 5


def main() -> int:
    args = parse_args()
    path = args.pdf.expanduser().resolve()
    errors: list[str] = []

    if args.expected_pages is not None and args.expected_pages < 1:
        print("ERROR --expected-pages must be at least 1")
        return 2
    if not path.is_file():
        print(f"ERROR file not found: {path}")
        return 2
    if path.suffix.lower() != ".pdf":
        print(f"WARN filename does not end in .pdf: {path.name}")
    if path.stat().st_size == 0:
        print("ERROR PDF is empty")
        return 1
    with path.open("rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            print("ERROR PDF header not found in first 1024 bytes")
            return 1
    print(f"PASS file: {path} ({path.stat().st_size} bytes)")

    qpdf = tool("qpdf")
    if qpdf:
        code, output = run([qpdf, "--check", str(path)])
        if code == 0:
            print("PASS qpdf structure check")
        else:
            errors.append("qpdf structure check failed")
            print("ERROR qpdf structure check failed")
            print(output.strip())
    else:
        print("SKIP qpdf not installed")

    pdfinfo = tool("pdfinfo")
    if pdfinfo:
        code, output = run([pdfinfo, str(path)])
        if code != 0:
            errors.append("pdfinfo failed")
            print("ERROR pdfinfo failed")
            print(output.strip())
        else:
            fields: dict[str, str] = {}
            for line in output.splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    fields[key.strip()] = value.strip()
            pages_text = fields.get("Pages", "")
            pages = int(pages_text) if pages_text.isdigit() else None
            encrypted = fields.get("Encrypted", "unknown")
            page_size = fields.get("Page size", "unknown")
            print(
                f"PASS pdfinfo pages={pages if pages is not None else 'unknown'} "
                f"encrypted={encrypted} page_size={page_size}"
            )
            if args.expected_pages is not None and pages != args.expected_pages:
                errors.append(
                    f"expected {args.expected_pages} pages, pdfinfo reported {pages}"
                )
                print(
                    f"ERROR expected {args.expected_pages} pages, "
                    f"pdfinfo reported {pages}"
                )
            if encrypted.lower().startswith("yes"):
                print("WARN PDF is encrypted; field extraction may fail")
            if args.expected_size:
                dimensions = page_size_points(page_size)
                if dimensions is None:
                    errors.append("could not parse PDF page size")
                    print(f"ERROR could not parse PDF page size: {page_size}")
                elif not matches_expected_size(dimensions, args.expected_size):
                    errors.append(f"expected {args.expected_size} page size")
                    print(
                        f"ERROR expected {args.expected_size} page size, "
                        f"pdfinfo reported {page_size}"
                    )
                else:
                    print(f"PASS expected page size: {args.expected_size}")
    else:
        if args.expected_pages is not None or args.expected_size:
            errors.append("pdfinfo is required for requested page checks")
            print("ERROR pdfinfo not installed; requested page checks were not run")
        else:
            print("SKIP pdfinfo not installed")

    pdftotext = tool("pdftotext")
    if pdftotext:
        with tempfile.TemporaryDirectory(prefix="resume-pdf-check-") as temp_dir:
            text_path = Path(temp_dir) / "resume.txt"
            code, output = run([pdftotext, "-layout", str(path), str(text_path)])
            if code != 0 or not text_path.exists():
                errors.append("pdftotext extraction failed")
                print("ERROR pdftotext extraction failed")
                print(output.strip())
            else:
                extracted = text_path.read_text(encoding="utf-8", errors="replace")
                visible = re.sub(r"\s+", "", extracted)
                if len(visible) < 50:
                    message = (
                        f"text layer is sparse ({len(visible)} non-whitespace chars); "
                        "check whether pages are images"
                    )
                    if args.require_text:
                        errors.append(message)
                        print(f"ERROR {message}")
                    else:
                        print(f"WARN {message}")
                else:
                    print(
                        f"PASS text extraction ({len(visible)} non-whitespace chars, "
                        f"{len(extracted.splitlines())} lines)"
                    )
                if "\ufffd" in extracted:
                    print("WARN extracted text contains Unicode replacement characters")
                for expected_text in args.must_contain:
                    if expected_text not in extracted:
                        errors.append(
                            "representative target-language text was not preserved"
                        )
                        print(
                            "ERROR representative target-language text was not preserved "
                            f"(length={len(expected_text)})"
                        )
                    else:
                        print(
                            "PASS representative target-language text preserved "
                            f"(length={len(expected_text)})"
                        )
    else:
        if args.require_text or args.must_contain:
            errors.append("pdftotext is required for requested text checks")
            print("ERROR pdftotext not installed; requested text checks were not run")
        else:
            print("SKIP pdftotext not installed; text layer was not checked")

    pdffonts = tool("pdffonts")
    if pdffonts:
        code, output = run([pdffonts, str(path)])
        if code != 0:
            errors.append("pdffonts failed")
            print("ERROR pdffonts failed")
            print(output.strip())
        else:
            font_rows = [
                line
                for line in output.splitlines()
                if re.search(r"\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
            ]
            not_embedded = [
                line
                for line in font_rows
                if re.search(r"\s+no\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
            ]
            if not_embedded:
                print(
                    f"WARN {len(not_embedded)} of {len(font_rows)} detected fonts "
                    "are not embedded"
                )
            else:
                print(f"PASS font scan ({len(font_rows)} detected fonts; none flagged)")
    else:
        print("SKIP pdffonts not installed; font embedding was not checked")

    if tool("docling"):
        print("INFO docling is available; run a separate local field/order comparison if needed")
    else:
        print("SKIP docling not installed; semantic field/order extraction was not checked")

    if errors:
        print(f"RESULT FAIL ({len(errors)} error(s))")
        return 1
    print("RESULT PASS for executed checks; review WARN/SKIP items and inspect every page visually")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
