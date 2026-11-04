#!/usr/bin/env python3
"""Validate the eight-skill suite and its shared legal knowledge base."""

from __future__ import annotations

import re
from pathlib import Path

SKILLS_ROOT = Path(__file__).resolve().parents[2]
NAMES = [
    "construction-contract-ii-router",
    "construction-contract-ii-quick-scan",
    "construction-contract-ii-deep-review",
    "construction-contract-ii-contract-check",
    "construction-contract-ii-document-corrector",
    "construction-contract-ii-article-calibrator",
    "construction-contract-ii-role-strategy",
    "construction-contract-ii-update",
]
KB = (
    SKILLS_ROOT
    / "construction-contract-ii-router"
    / "references"
    / "knowledge-base"
)
ROUTER_REFERENCES = (
    SKILLS_ROOT / "construction-contract-ii-router" / "references"
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> int:
    for name in NAMES:
        root = SKILLS_ROOT / name
        skill = root / "SKILL.md"
        ui = root / "agents" / "openai.yaml"
        require(skill.is_file(), f"Missing {skill}")
        require(ui.is_file(), f"Missing {ui}")
        text = skill.read_text(encoding="utf-8")
        ui_text = ui.read_text(encoding="utf-8")
        require(f"name: {name}" in text, f"Wrong name in {skill}")
        require("TODO" not in text, f"Unresolved TODO in {skill}")
        require(len(text.splitlines()) < 500, f"SKILL.md too long: {skill}")
        require(f"${name}" in ui_text, f"Default prompt does not invoke ${name}")
        if name not in {
            "construction-contract-ii-router",
            "construction-contract-ii-update",
        }:
            require(
                "../construction-contract-ii-router/references/knowledge-base" in text,
                f"Child skill does not point to the shared knowledge base: {skill}",
            )

    root_docs = sorted(KB.glob("*.md"))
    official_docs = sorted((KB / "official").glob("*.md"))
    require(len(root_docs) == 11, f"Expected 11 root knowledge files, got {len(root_docs)}")
    require(len(official_docs) == 4, f"Expected 4 official files, got {len(official_docs)}")

    article_text = (KB / "02-二十三条逐条精解.md").read_text(encoding="utf-8")
    article_count = len(re.findall(r"^## 第.+?条：", article_text, flags=re.MULTILINE))
    require(article_count == 23, f"Expected 23 article sections, got {article_count}")

    case_text = (KB / "08-典型案例规则卡.md").read_text(encoding="utf-8")
    case_count = len(re.findall(r"^## 案例[一二三四五六]：", case_text, flags=re.MULTILINE))
    require(case_count == 6, f"Expected 6 case cards, got {case_count}")

    combined = "\n".join(p.read_text(encoding="utf-8") for p in root_docs)
    require(("/" + "Users/") not in combined, "Machine-specific path leaked")
    source_index = (KB / "10-官方法源索引.md").read_text(encoding="utf-8")
    require(
        source_index.count("https://www.court.gov.cn/") >= 5,
        "Official source index is incomplete",
    )

    for filename in [
        "common-protocol.md",
        "suite-map.md",
        "intake-and-delivery.md",
        "issue-question-cards.md",
        "final-quality-gate.md",
        "version.md",
    ]:
        require((ROUTER_REFERENCES / filename).is_file(), f"Missing router reference: {filename}")

    version_text = (ROUTER_REFERENCES / "version.md").read_text(encoding="utf-8")
    require("套件版本：1.0.0" in version_text, "Suite version is not 1.0.0")

    router_text = (
        SKILLS_ROOT / "construction-contract-ii-router" / "SKILL.md"
    ).read_text(encoding="utf-8")
    for required in [
        "intake-and-delivery.md",
        "issue-question-cards.md",
        "final-quality-gate.md",
    ]:
        require(required in router_text, f"Router does not use {required}")

    print(
        "Suite validation passed: v1.0.0, 8 skills, 23 articles, "
        "6 cases, 15 knowledge files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
