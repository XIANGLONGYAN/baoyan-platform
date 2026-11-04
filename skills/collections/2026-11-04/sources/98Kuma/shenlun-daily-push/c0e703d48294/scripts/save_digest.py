#!/usr/bin/env python3
"""Save a Shenlun daily digest markdown document into the Obsidian Shenlun folder."""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path


DEFAULT_OUTPUT_DIR = Path.home() / "Desktop" / "codex" / "申论"


def extract_date(markdown: str) -> str:
    match = re.search(r"申论每日素材推送[｜|-](\d{4}-\d{2}-\d{2})", markdown)
    if match:
        return match.group(1)
    match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", markdown)
    if match:
        return match.group(1)
    return date.today().isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default=os.environ.get("OBSIDIAN_SHENLUN_DIR", str(DEFAULT_OUTPUT_DIR)),
        help="Obsidian folder to write into (or set OBSIDIAN_SHENLUN_DIR)",
    )
    parser.add_argument("--date", help="Override date used in filename, format YYYY-MM-DD")
    parser.add_argument("--filename", help="Override output filename")
    args = parser.parse_args()

    markdown = sys.stdin.read().strip()
    if not markdown:
        raise SystemExit("No markdown content received on stdin.")

    output_dir = Path(args.output_dir).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)

    digest_date = args.date or extract_date(markdown)
    filename = args.filename or f"申论每日素材推送-{digest_date}.md"
    output_path = output_dir / filename
    output_path.write_text(markdown + "\n", encoding="utf-8")
    print(str(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
