#!/usr/bin/env python3
"""Marketplace contract validation entrypoint.

Two layers, distinct responsibilities:
  health_check.py    package integrity  — files, metadata, junk, path leaks, link resolution
  validate-skill.py  platform contract  — this file: marketplace field requirements

This is NOT a pass-through wrapper. `--skip-platform-checks` restores v2.0.0 behaviour
(integrity checks only) for backward compatibility.

Usage:
  python3 scripts/validate-skill.py
  python3 scripts/validate-skill.py --depth 1
  python3 scripts/validate-skill.py --skip-platform-checks

Exit codes:
  0 = all checks pass
  1 = at least one error
  2 = usage error
"""

from __future__ import annotations

import argparse
import json
import re
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTHOR = "小浣熊肖恩"

PLATFORM_REQUIRED_FIELDS = (
    "name",
    "display_name",
    "description",
    "version",
    "author",
    "license",
    "category",
    "tags",
    "entry",
    "modes",
    "compatibility",
    "triggerKeywords",
)


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    block = text[3:end]
    fm: dict = {}
    key = None
    buf: list[str] = []
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            if key:
                fm[key] = "\n".join(buf).strip()
            key = m.group(1)
            buf = [m.group(2)] if m.group(2) else []
        elif key and (line.startswith(("  ", "\t", "- ")) or not line.strip()):
            buf.append(line.strip())
    if key:
        fm[key] = "\n".join(buf).strip()
    return fm


def platform_checks() -> tuple[list[str], dict]:
    errors: list[str] = []
    detail: dict = {}
    fm = parse_frontmatter(read("SKILL.md"))
    detail["frontmatter_ok"] = bool(fm)

    if not fm:
        errors.append("platform: cannot parse SKILL.md front matter")
        return errors, detail

    for f in PLATFORM_REQUIRED_FIELDS:
        if f not in fm or not fm[f]:
            errors.append(f"platform: front matter missing or empty field `{f}`")

    desc = fm.get("description", "")
    if desc:
        if len(desc) < 120:
            errors.append(f"platform: description too short ({len(desc)} chars, expected >= 120)")
        if len(desc) > 1200:
            errors.append(f"platform: description too long ({len(desc)} chars, expected <= 1200)")
        cjk = len(re.findall(r"[\u4e00-\u9fff]", desc))
        if cjk < 40:
            errors.append("platform: description lacks Chinese content (expected primary language zh)")
        detail["description_chars"] = len(desc)

    if fm.get("author") != AUTHOR:
        errors.append(f"platform: author must be {AUTHOR}")

    lic_file = ROOT / "LICENSE"
    if not lic_file.exists():
        errors.append("platform: LICENSE file missing")
    else:
        detail["license_ok"] = "MIT" in lic_file.read_text(encoding="utf-8", errors="ignore")

    pkg = json.loads(read("package.json"))
    if pkg.get("license") != "MIT-0":
        errors.append(f"platform: package.json.license must be MIT-0, got {pkg.get('license')!r}")
    if str(pkg.get("version")) != fm.get("version"):
        errors.append("platform: package.json.version != SKILL.md version")

    ch = ROOT / "CHANGELOG.md"
    if not ch.exists():
        errors.append("platform: CHANGELOG.md missing")
    else:
        if fm.get("version") not in ch.read_text(encoding="utf-8", errors="ignore"):
            errors.append("platform: CHANGELOG.md does not mention current version")
        detail["changelog_ok"] = True

    # README must not advertise dead commands
    readme = read("README.md")
    for bad in ("--insecure`  # 生产", "pip install requests"):
        if bad in readme:
            errors.append(f"platform: README contains discouraged pattern {bad!r}")
    detail["readme_checked"] = True

    detail["wf_ok"] = (ROOT / "workflow.yaml").exists()
    detail["agent_ok"] = (ROOT / "agent.yaml").exists()
    return errors, detail


def main() -> int:
    ap = argparse.ArgumentParser(description="Marketplace contract validation")
    ap.add_argument("--depth", type=int, default=0, choices=[0, 1])
    ap.add_argument(
        "--skip-platform-checks",
        action="store_true",
        help="Run integrity checks only (v2.0.0 compatible behaviour)",
    )
    args = ap.parse_args()

    target = Path(__file__).with_name("health_check.py")
    sys.argv = [str(target), "--depth", str(args.depth)]
    try:
        runpy.run_path(str(target), run_name="__main__")
    except SystemExit as e:
        integrity_code = int(e.code or 0)
    else:
        integrity_code = 0

    if args.skip_platform_checks:
        print(json.dumps({"platform_checks": "skipped", "integrity_exit": integrity_code}))
        return integrity_code

    errors, detail = platform_checks()
    out = {
        "package": "academic-research-expert",
        "integrity_exit": integrity_code,
        "platform_errors": errors,
        "platform_detail": detail,
        "ok": integrity_code == 0 and not errors,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
