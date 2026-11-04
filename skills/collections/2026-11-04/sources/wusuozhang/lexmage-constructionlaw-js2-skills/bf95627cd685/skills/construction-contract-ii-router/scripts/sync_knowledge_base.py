#!/usr/bin/env python3
"""Check or synchronize the bundled knowledge base from an authorized source."""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "references" / "knowledge-base"

EXPECTED_ROOT = [f"{i:02d}-" for i in range(11)]
EXPECTED_OFFICIAL = 4


def markdown_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.md") if p.is_file())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_source(source: Path) -> list[Path]:
    if not source.is_dir():
        raise SystemExit(f"Source knowledge base not found: {source}")
    files = markdown_files(source)
    root_names = [p.name for p in files if p.parent == source]
    missing = [prefix for prefix in EXPECTED_ROOT if not any(n.startswith(prefix) for n in root_names)]
    official = [p for p in files if p.parent == source / "official"]
    if missing or len(official) != EXPECTED_OFFICIAL:
        raise SystemExit(
            f"Knowledge base incomplete: missing prefixes={missing}, official={len(official)}"
        )
    return files


def differences(source: Path, files: list[Path]) -> list[str]:
    changes: list[str] = []
    for src in files:
        rel = src.relative_to(source)
        dst = TARGET / rel
        if not dst.exists():
            changes.append(f"MISSING {rel}")
        elif digest(src) != digest(dst):
            changes.append(f"CHANGED {rel}")
    return changes


def synchronize(source: Path, files: list[Path]) -> None:
    for src in files:
        rel = src.relative_to(source)
        dst = TARGET / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        required=True,
        type=Path,
        help="Authorized knowledge-base directory to compare or synchronize.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--sync", action="store_true")
    args = parser.parse_args()

    source = args.source.expanduser().resolve()
    files = validate_source(source)
    changes = differences(source, files)
    if args.check:
        if changes:
            print("\n".join(changes))
            return 1
        print(f"Knowledge base synchronized: {len(files)} Markdown files")
        return 0

    synchronize(source, files)
    remaining = differences(source, files)
    if remaining:
        print("\n".join(remaining))
        return 1
    print(f"Knowledge base synchronized: {len(files)} Markdown files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
