#!/usr/bin/env python3
"""Run manifest-driven QA against an existing publication figure package."""

from __future__ import annotations

import argparse
from pathlib import Path

from figure_workflow.contract import has_blocking_issues
from figure_workflow.qa import load_manifest, run_qa, write_qa_reports


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--manifest", required=True, type=Path, help="Path to figure_manifest.yaml")
    root.add_argument("--publication", action="store_true", help="Fail closed for P0/P1 issues.")
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        manifest_path = args.manifest.resolve()
        manifest = load_manifest(manifest_path)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    package_dir = manifest_path.parent
    issues = run_qa(package_dir, manifest, publication=args.publication)
    write_qa_reports(package_dir / "qa", issues, manifest)
    print(f"package={package_dir} issues={len(issues)}")
    return 1 if args.publication and has_blocking_issues(issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
