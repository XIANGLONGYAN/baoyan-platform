#!/usr/bin/env python3
"""Heuristic checker for professor outreach drafts."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


BANNED_PHRASES = [
    "久仰大名",
    "如雷贯耳",
    "沉稳务实",
    "责任心强",
    "若能有幸加入，我一定加倍努力",
    "若能有幸加入,我一定加倍努力",
    "若能有幸加入，我一定会加倍努力",
    "若能有幸加入,我一定会加倍努力",
]

ITALIC_TITLE_RE = re.compile(r"(?<!\*)\*([^*\n]{8,})\*(?!\*)")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

METRIC_PATTERNS = [
    r"\b\d+(?:\.\d+)?\s*%",
    r"\b\d+(?:\.\d+)?\s*bpm\b",
    r"GPA\s*\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?",
    r"排名\s*\d+\s*/\s*\d+",
    r"前\s*\d+(?:\.\d+)?\s*%",
    r"CET-6\s*[:：]?\s*\d+",
    r"IF\s*\d+(?:\.\d+)?",
]


def read_text(path: Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def unique_in_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def find_metrics(text: str) -> list[str]:
    matches: list[str] = []
    for pattern in METRIC_PATTERNS:
        matches.extend(re.findall(pattern, text, flags=re.IGNORECASE))
    return unique_in_order(matches)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a professor outreach draft.")
    parser.add_argument("path", help="Path to the markdown or text draft")
    parser.add_argument("--min-papers", type=int, default=3)
    parser.add_argument("--min-metrics", type=int, default=2)
    parser.add_argument("--min-cjk", type=int, default=350)
    parser.add_argument("--max-cjk", type=int, default=1200)
    args = parser.parse_args()

    path = Path(args.path)
    if not path.exists():
        print(f"[FAIL] File not found: {path}")
        return 1

    text = read_text(path)

    paper_titles = unique_in_order(ITALIC_TITLE_RE.findall(text))
    metrics = find_metrics(text)
    banned_hits = [phrase for phrase in BANNED_PHRASES if phrase in text]
    cjk_count = len(CJK_RE.findall(text))

    failures: list[str] = []
    if len(paper_titles) < args.min_papers:
        failures.append(
            f"paper titles: found {len(paper_titles)}, expected at least {args.min_papers}"
        )
    if len(metrics) < args.min_metrics:
        failures.append(
            f"quantified results: found {len(metrics)}, expected at least {args.min_metrics}"
        )
    if cjk_count < args.min_cjk or cjk_count > args.max_cjk:
        failures.append(
            f"Chinese character count: {cjk_count}, expected {args.min_cjk}-{args.max_cjk}"
        )
    if banned_hits:
        failures.append("banned phrases: " + ", ".join(banned_hits))

    print("Draft check report")
    print(f"- file: {path}")
    print(f"- paper titles: {len(paper_titles)}")
    if paper_titles:
        for title in paper_titles[:5]:
            print(f"  - {title}")
    print(f"- quantified results: {len(metrics)}")
    if metrics:
        for metric in metrics[:8]:
            print(f"  - {metric}")
    print(f"- Chinese character count: {cjk_count}")
    print(f"- banned phrase hits: {len(banned_hits)}")
    if banned_hits:
        for phrase in banned_hits:
            print(f"  - {phrase}")

    if failures:
        print("[FAIL]")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("[PASS] Draft satisfies the configured heuristic checks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
