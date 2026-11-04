#!/usr/bin/env python3
"""Health check for academic-research-expert package.

Two layers:
  health_check.py    package integrity (files, metadata, junk, path leaks, link resolution)
  validate-skill.py  platform contract layer (calls this, adds marketplace field checks)

Pure standard library.

Usage:
  python3 scripts/health_check.py
  python3 scripts/health_check.py --depth 1     # also scan CP markers and yaml structure
  python3 scripts/health_check.py --json        # machine-readable (default)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Core files: must exist for the skill to function at all.
REQUIRED = [
    "SKILL.md",
    "README.md",
    "AGENTS.md",
    "CHANGELOG.md",
    "LICENSE",
    "package.json",
    "workflow.yaml",
    "agent.yaml",
    "workflows/literature-review.md",
    "workflows/polish.md",
    "workflows/methodology.md",
    "workflows/experiment-design.md",
    "workflows/data-analysis.md",
    "workflows/submission-checklist.md",
    "workflows/trend-insight.md",
    "workflows/cross-discipline.md",
    "workflows/paid-mcp-consent.md",
    "workflows/refusal-policy.md",
    "references/source-map.md",
    "references/playbook.md",
    "references/phrasebook.md",
    "references/review-rubric.md",
    "references/citation-red-flags.md",
    "references/exception-fallback.md",
    "references/provenance-rules.md",
    "references/rebuttal-playbook.md",
    "references/data-presentation.md",
    "references/figure-specs.md",
    "references/stats-reporting.md",
    "references/route-signals.md",
    "references/coverage-declaration.md",
    "references/unverifiable-language.md",
    "references/clarification-policy.md",
    "references/discipline-cards.md",
    "scripts/cite_verify.py",
    "scripts/verify_provenance.py",
    "scripts/format_csl.py",
    "scripts/validate-skill.py",
    "templates/README.md",
    "qa/smoke-tests.md",
    "qa/trace-evaluation-report.md",
    "qa/release-gate.md",
]

# Knowledge-layer files that must exist (content quality anchors).
DEPTH_REQUIRED = [
    "references/literature-review-playbook.md",
    "references/methodology-playbook.md",
    "references/research-ethics.md",
    "references/writing-craft.md",
    "references/antipatterns.md",
    "references/ai-disclosure-template.md",
    "references/citation-styles.md",
    "references/journal-matching.md",
    "references/discipline-heuristics.md",
    "qa/prd-implementation-audit.md",
]

# Junk that must not ship. .DS_Store is a warning on macOS, an error elsewhere.
JUNK_ERROR = re.compile(r"(baiduyun|uploading\.cfg|__pycache__|\.pyc$|\.git/|\.git$)")
JUNK_WARN = re.compile(r"(^\.DS_Store$|\.DS_Store$|\.swp$|~$|\.log$|^\.ipynb_checkpoints)", re.I)

# Paths outside the package that must never be referenced from shipped Markdown.
OUT_OF_PACKAGE = re.compile(r"(benchmarks/|dist/|\.\./|~/(Documents|Desktop|Downloads))")

# Files allowed to contain path-like or pattern-like strings (the checkers themselves).
LINK_CHECK_SKIP = {"scripts/health_check.py", "scripts/validate-skill.py"}

# Files allowed to mention the brand words (the detector pattern itself).
BRAND_CHECK_SKIP = {"scripts/health_check.py"}

AUTHOR = "小浣熊肖恩"
VERSION_RE = re.compile(r"^2\.\d+\.\d+$")


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def check_metadata(errors: list[str], warns: list[str]) -> tuple[str, dict]:
    skill = read("SKILL.md")
    if not skill.startswith("---"):
        errors.append("SKILL.md: missing YAML front matter")
    m = re.search(r"^name:\s*(.+)$", skill, re.M)
    skill_name = m.group(1).strip() if m else ""
    if skill_name != "academic-research-expert":
        errors.append(f"SKILL.md: name must be academic-research-expert, got {skill_name!r}")
    if AUTHOR not in skill:
        errors.append(f"SKILL.md: author must be {AUTHOR}")
    for field in ("display_name", "license", "category", "version", "triggerKeywords"):
        if not re.search(rf"^{field}:", skill, re.M):
            errors.append(f"SKILL.md: front matter missing required field `{field}`")
    tk = re.search(r"^triggerKeywords:", skill, re.M)
    if tk:
        block = skill[tk.end():]
        nxt = re.search(r"^\w+:", block, re.M)
        block = block[: nxt.start()] if nxt else block
        count = len([x for x in re.findall(r"^\s*-\s+\S", block, re.M)])
        if count < 30:
            errors.append(f"SKILL.md: triggerKeywords has {count} items, expected >= 30")

    pkg = json.loads(read("package.json"))
    if pkg.get("name") != "academic-research-expert":
        errors.append("package.json.name mismatch")
    if pkg.get("author") != AUTHOR:
        errors.append(f"package.json.author must be {AUTHOR}")
    pkg_version = str(pkg.get("version", ""))
    if not VERSION_RE.match(pkg_version):
        errors.append(f"package.json.version {pkg_version!r} does not match 2.x.y")
    skill_version = re.search(r"^version:\s*(.+)$", skill, re.M)
    skill_version = skill_version.group(1).strip() if skill_version else ""
    if skill_version and skill_version != pkg_version:
        errors.append(
            f"version mismatch: SKILL.md {skill_version} != package.json {pkg_version}"
        )
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8", errors="ignore")
    if "MIT" not in lic:
        errors.append("LICENSE: does not contain MIT text")
    return skill_version, pkg


def check_links(errors: list[str], warns: list[str]) -> None:
    """Every package-internal relative link in Markdown must resolve."""
    pat = re.compile(r"`((?:references|workflows|templates|scripts|qa|examples|assets)/[A-Za-z0-9_.\-]+(?:\.md|\.py|\.json|\.yaml))`")
    for p in sorted(ROOT.rglob("*.md")):
        rel = str(p.relative_to(ROOT))
        if rel in LINK_CHECK_SKIP:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for target in set(pat.findall(text)):
            if not (ROOT / target).exists():
                errors.append(f"broken_link:{rel} -> {target}")


def check_out_of_package(errors: list[str], warns: list[str]) -> None:
    for p in sorted(ROOT.rglob("*.md")):
        rel = str(p.relative_to(ROOT))
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in OUT_OF_PACKAGE.finditer(text):
            snippet = text[max(0, m.start() - 30): m.end() + 30].replace("\n", " ")
            errors.append(f"out_of_package_ref:{rel} -> {m.group(0)!r} ctx:...{snippet}...")


def check_abs_path(errors: list[str], warns: list[str]) -> None:
    home_re = re.compile(r"(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|[A-Z]:\\\\Users\\\\)")
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or p.suffix not in (".md", ".py", ".json", ".yaml"):
            continue
        rel = str(p.relative_to(ROOT))
        if rel in LINK_CHECK_SKIP:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        m = home_re.search(text)
        if m:
            errors.append(f"abs_path_leak:{rel} -> {m.group(0)!r}")


def check_brand(errors: list[str], warns: list[str]) -> None:
    brand = re.compile(r"(workbuddy|codebuddy)", re.I)
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or p.suffix not in (".md", ".py", ".json", ".yaml"):
            continue
        rel = str(p.relative_to(ROOT))
        if rel in BRAND_CHECK_SKIP:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if brand.search(text):
            errors.append(f"brand_leak:{rel}")


def check_junk(errors: list[str], warns: list[str]) -> None:
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(ROOT))
        if JUNK_ERROR.search(rel):
            errors.append(f"junk:{rel}")
        elif JUNK_WARN.search(rel):
            warns.append(f"junk_warn:{rel} (safe to delete before packaging)")


def check_depth(errors: list[str], warns: list[str], depth: int) -> None:
    for rel in DEPTH_REQUIRED:
        if not (ROOT / rel).exists():
            errors.append(f"missing_depth:{rel}")
    if depth < 1:
        return
    # CP markers in workflows
    for p in sorted((ROOT / "workflows").glob("*.md")):
        text = p.read_text(encoding="utf-8", errors="ignore")
        if "CP-" not in text and "检查点" not in text:
            errors.append(f"no_cp_marker:{p.relative_to(ROOT)}")
    # yaml structure
    wf = read("workflow.yaml")
    n_purpose = len(re.findall(r"^\s*purpose:", wf, re.M))
    n_inv = len(re.findall(r"^\s*- INV-", wf, re.M))
    if n_purpose < 12:
        errors.append(f"workflow.yaml: only {n_purpose} states (expected >= 12)")
    if n_inv < 5:
        errors.append(f"workflow.yaml: only {n_inv} invariants (expected >= 5)")
    if "resume_when" not in wf:
        errors.append("workflow.yaml: no wait state with resume_when")
    ag = read("agent.yaml")
    if "human_review_must_not_be_automated" not in ag:
        errors.append("agent.yaml: missing human_review_must_not_be_automated")
    if "never_store_credentials" not in ag:
        errors.append("agent.yaml: missing never_store_credentials")


def main() -> int:
    ap = argparse.ArgumentParser(description="Package integrity health check")
    ap.add_argument("--depth", type=int, default=0, choices=[0, 1], help="0=core, 1=+structure scan")
    args = ap.parse_args()

    errors: list[str] = []
    warns: list[str] = []

    for rel in REQUIRED:
        if not (ROOT / rel).exists():
            errors.append(f"missing:{rel}")

    if not errors:
        version, _pkg = check_metadata(errors, warns)
    else:
        version = ""

    check_links(errors, warns)
    check_out_of_package(errors, warns)
    check_abs_path(errors, warns)
    check_brand(errors, warns)
    check_junk(errors, warns)
    check_depth(errors, warns, args.depth)

    out = {
        "package": "academic-research-expert",
        "version": version,
        "depth": args.depth,
        "files": sum(1 for p in ROOT.rglob("*") if p.is_file()),
        "errors": errors,
        "warnings": warns,
        "ok": not errors,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
