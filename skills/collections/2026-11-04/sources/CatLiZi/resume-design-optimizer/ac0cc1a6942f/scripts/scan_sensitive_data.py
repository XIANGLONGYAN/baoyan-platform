#!/usr/bin/env python3
"""Scan repository text without echoing suspected sensitive values."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


TEXT_SUFFIXES = {
    ".css",
    ".csv",
    ".html",
    ".js",
    ".json",
    ".md",
    ".mjs",
    ".py",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
IGNORED_DIRECTORIES = {
    ".git",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "output",
    "tmp",
}
ALLOWED_EMAIL_DOMAINS = {
    "example.com",
    "example.invalid",
    "example.net",
    "example.org",
}


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    rule: str


SECRET_PATTERNS = {
    "private-key": re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    "github-token": re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b"),
    "openai-style-token": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "aws-access-key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "credential-assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)\b"
        r"\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"
    ),
    "absolute-user-path": re.compile(
        r"(?:/" r"Users/[A-Za-z0-9._-]+|/" r"home/[A-Za-z0-9._-]+|"
        r"[A-Za-z]:\\" r"Users\\[^\s\\]+|file:" r"//)"
    ),
}
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@([A-Z0-9.-]+\.[A-Z]{2,}|example\.invalid)\b", re.I)
PHONE_PATTERN = re.compile(r"(?<!\w)\+\d{1,3}[\s().-]+(?:\d[\s().-]*){7,14}(?!\w)")
CHINA_MOBILE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
CHINA_ID_PATTERN = re.compile(
    r"(?<!\d)\d{6}(?:18|19|20)\d{2}"
    r"(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan text files for likely secrets, personal contacts, and local paths."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Files or directories to scan (default: repository root)",
    )
    return parser.parse_args()


def iter_text_files(paths: list[Path]) -> list[Path]:
    files: set[Path] = set()
    for requested in paths:
        path = requested.expanduser().resolve()
        if path.is_file():
            if path.suffix.lower() in TEXT_SUFFIXES:
                files.add(path)
            continue
        if not path.is_dir():
            continue
        for candidate in path.rglob("*"):
            if not candidate.is_file() or candidate.suffix.lower() not in TEXT_SUFFIXES:
                continue
            if any(part in IGNORED_DIRECTORIES for part in candidate.parts):
                continue
            files.add(candidate)
    return sorted(files)


def scan_text(path: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in SECRET_PATTERNS.items():
            if pattern.search(line):
                findings.append(Finding(path, line_number, rule))
        for email_match in EMAIL_PATTERN.finditer(line):
            domain = email_match.group(1).lower()
            if domain not in ALLOWED_EMAIL_DOMAINS and not domain.endswith(".invalid"):
                findings.append(Finding(path, line_number, "non-fictional-email"))
        for phone_match in PHONE_PATTERN.finditer(line):
            digits = re.sub(r"\D", "", phone_match.group(0))
            if set(digits) != {"0"}:
                findings.append(Finding(path, line_number, "possible-phone-number"))
        if CHINA_MOBILE_PATTERN.search(line):
            findings.append(Finding(path, line_number, "possible-china-mobile-number"))
        if CHINA_ID_PATTERN.search(line):
            findings.append(Finding(path, line_number, "possible-china-national-id"))
    return findings


def scan_paths(paths: list[Path]) -> tuple[list[Path], list[Finding]]:
    files = iter_text_files(paths)
    findings: list[Finding] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        findings.extend(scan_text(path, text))
    return files, findings


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parent.parent
    requested = args.paths or [root]
    files, findings = scan_paths(requested)
    for finding in findings:
        try:
            display = finding.path.relative_to(root)
        except ValueError:
            display = finding.path
        print(f"ERROR {display}:{finding.line}: {finding.rule}")
    if findings:
        print(f"RESULT FAIL ({len(findings)} finding(s); values intentionally hidden)")
        return 1
    print(f"PASS sensitive-data scan ({len(files)} text files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
