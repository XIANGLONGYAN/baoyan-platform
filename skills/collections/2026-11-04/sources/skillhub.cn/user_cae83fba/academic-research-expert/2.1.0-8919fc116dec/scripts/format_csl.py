#!/usr/bin/env python3
"""Lightweight citation style formatter (heuristic).

Not a full CSL engine. Use for quick APA-like / GB-like lines after cite_verify.
For production journal styles, prefer a real CSL processor.

Usage:
  python format_csl.py --style apa --title "T" --author "Doe, J." --year 2020 --journal "J" --doi 10.1/x
"""

from __future__ import annotations

import argparse
import json
import sys


def fmt_apa(a: str, y: str, t: str, j: str, doi: str) -> str:
    base = f"{a} ({y}). {t}."
    if j:
        base += f" {j}."
    if doi:
        base += f" https://doi.org/{doi}"
    return base


def fmt_gb(a: str, y: str, t: str, j: str, doi: str) -> str:
    # Simplified GB/T 7714-ish journal line
    parts = [f"{a}. {t}[J]"]
    if j:
        parts.append(f" {j}, {y}")
    else:
        parts.append(f" {y}")
    line = "".join(parts) + "."
    if doi:
        line += f" DOI:{doi}."
    return line


def fmt_ieee(a: str, y: str, t: str, j: str, doi: str) -> str:
    line = f'{a}, "{t},"'
    if j:
        line += f" {j},"
    line += f" {y}."
    if doi:
        line += f" doi: {doi}."
    return line


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--style", choices=["apa", "gb", "ieee"], default="apa")
    p.add_argument("--title", required=True)
    p.add_argument("--author", required=True)
    p.add_argument("--year", required=True)
    p.add_argument("--journal", default="")
    p.add_argument("--doi", default="")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    fn = {"apa": fmt_apa, "gb": fmt_gb, "ieee": fmt_ieee}[args.style]
    line = fn(args.author, args.year, args.title, args.journal, args.doi)
    note = "heuristic_format_not_full_csl"
    if args.json:
        print(json.dumps({"style": args.style, "formatted": line, "note": note}, ensure_ascii=False))
    else:
        print(line)
        print(f"# note: {note}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
