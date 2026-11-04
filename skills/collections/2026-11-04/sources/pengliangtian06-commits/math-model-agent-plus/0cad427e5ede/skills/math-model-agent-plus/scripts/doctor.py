#!/usr/bin/env python3
"""Check the local Math Model Agent Plus toolchain without installing anything."""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import shutil
import sys
from dataclasses import asdict, dataclass


@dataclass
class Check:
    name: str
    kind: str
    status: str
    required: bool
    location: str | None
    purpose: str


COMMANDS = {
    "python3": "project scripts and generated modeling code",
    "typst": "Typst paper compilation",
    "xelatex": "LaTeX paper compilation",
    "gs": "deterministic LaTeX PDF canonicalization",
    "drawio": "optional editable diagrams",
    "pdftoppm": "PDF page rendering",
    "pdfinfo": "PDF structural checks",
    "pdftotext": "submission text checks",
}

MODULES = {
    "numpy": "numerical modeling and bundled plot recipes",
    "pandas": "tabular data processing",
    "scipy": "scientific computing and optimization",
    "sklearn": "machine-learning workflows",
    "matplotlib": "data figures",
    "openpyxl": "Excel attachments",
}


def build_checks(engine: str, need_drawio: bool) -> list[Check]:
    checks: list[Check] = []
    for command, purpose in COMMANDS.items():
        required = command == "python3"
        required |= engine == "typst" and command == "typst"
        required |= engine == "latex" and command == "xelatex"
        required |= engine == "latex" and command == "gs"
        required |= command in {"pdftoppm", "pdfinfo"}
        required |= need_drawio and command == "drawio"
        location = shutil.which(command)
        checks.append(
            Check(command, "command", "available" if location else "missing", required, location, purpose)
        )
    for module, purpose in MODULES.items():
        available = importlib.util.find_spec(module) is not None
        checks.append(
            Check(module, "python-module", "available" if available else "missing", False, None, purpose)
        )
    return checks


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--engine", choices=("auto", "typst", "latex"), default="auto")
    result.add_argument("--need-drawio", action="store_true")
    result.add_argument("--json", action="store_true", help="emit machine-readable output")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    checks = build_checks(args.engine, args.need_drawio)
    missing_required = [item.name for item in checks if item.required and item.status == "missing"]
    payload = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "engine": args.engine,
        "ready": not missing_required,
        "missing_required": missing_required,
        "checks": [asdict(item) for item in checks],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for item in checks:
            marker = "OK" if item.status == "available" else ("MISSING" if item.required else "optional")
            location = f" ({item.location})" if item.location else ""
            print(f"{marker:8} {item.kind:13} {item.name}{location} - {item.purpose}")
        print(f"ready: {'yes' if payload['ready'] else 'no'}")
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
