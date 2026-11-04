#!/usr/bin/env python3
"""Check that all \\cite{...} keys in a .tex file exist in references.bib."""

import re
import sys
from pathlib import Path

CITE_RE = re.compile(r"\\(?:cite|citep|citet|parencite|textcite)\s*\{([^}]+)\}")
BIB_KEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,", re.IGNORECASE)


def bib_keys(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return set(BIB_KEY_RE.findall(text))


def cite_keys(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    keys: set[str] = set()
    for match in CITE_RE.finditer(text):
        for key in match.group(1).split(","):
            keys.add(key.strip())
    return keys


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python check_citations.py paper.tex references.bib", file=sys.stderr)
        return 1

    tex_path = Path(sys.argv[1])
    bib_path = Path(sys.argv[2])

    for p in (tex_path, bib_path):
        if not p.exists():
            print(f"ERROR: file not found: {p}", file=sys.stderr)
            return 1

    used = cite_keys(tex_path)
    available = bib_keys(bib_path)

    missing = sorted(used - available)
    unused = sorted(available - used)

    if missing:
        print("CITATION CHECK FAILED")
        print("Missing from .bib:")
        for k in missing:
            print(f"  - {k}")
        return 1

    print(f"OK: {len(used)} citation keys matched")
    if unused:
        print(f"Note: {len(unused)} unused bib entries (not an error)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
