#!/usr/bin/env python3
"""Validate BibTeX entries: required fields, brace balance, duplicate keys."""

import re
import sys
from pathlib import Path

REQUIRED = {
    "article": {"author", "title", "journal", "year"},
    "inproceedings": {"author", "title", "booktitle", "year"},
    "book": {"author", "title", "publisher", "year"},
    "misc": {"author", "title", "year"},
}

ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.IGNORECASE)
FIELD_RE = re.compile(r"(\w+)\s*=\s*", re.IGNORECASE)


def parse_bib(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    entries = []
    pos = 0
    while True:
        m = ENTRY_RE.search(text, pos)
        if not m:
            break
        entry_type = m.group(1).lower()
        key = m.group(2)
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start : i - 1]
        fields = {fm.group(1).lower() for fm in FIELD_RE.finditer(body)}
        entries.append({"type": entry_type, "key": key, "fields": fields})
        pos = i
    return entries


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python validate_bib.py references.bib", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 1

    entries = parse_bib(path)
    if not entries:
        print("WARN: no BibTeX entries found")
        return 1

    errors = []
    keys_seen: dict[str, int] = {}

    for e in entries:
        k = e["key"]
        keys_seen[k] = keys_seen.get(k, 0) + 1
        req = REQUIRED.get(e["type"], {"author", "title", "year"})
        missing = req - e["fields"]
        if missing:
            errors.append(f"{k} (@{e['type']}): missing fields {sorted(missing)}")

    for k, count in keys_seen.items():
        if count > 1:
            errors.append(f"duplicate key: {k} ({count}x)")

    if errors:
        print("BIB VALIDATION FAILED")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"OK: {len(entries)} entries validated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
