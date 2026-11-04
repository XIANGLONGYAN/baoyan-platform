#!/usr/bin/env python3
import json
import re
import sys
from pathlib import Path

REQUIRED_JSON_KEYS = ['context', 'rubric', 'evaluation', 'recommendation']
REQUIRED_HEADERS = ['Assessment Context', 'Rubric', 'Evaluation', 'Recommendation']


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def validate_json(text):
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"Invalid JSON: {exc}")
    missing = [k for k in REQUIRED_JSON_KEYS if k not in obj]
    if missing:
        fail(f"Missing JSON keys: {', '.join(missing)}")


def normalize_header(h):
    return re.sub(r"\s+", " ", h.strip().lower())


def validate_markdown(text):
    headers = [normalize_header(line.lstrip('#')) for line in text.splitlines() if line.startswith('#')]
    normalized = [normalize_header(h) for h in REQUIRED_HEADERS]
    for required in normalized:
        if not any(required in h for h in headers):
            fail(f"Missing required section: {required}")


def main():
    if len(sys.argv) < 2:
        fail("Usage: validate-<skill>.py <file>")
    path = Path(sys.argv[1])
    if not path.exists():
        fail(f"File not found: {path}")
    text = path.read_text()
    if path.suffix.lower() == '.json':
        validate_json(text)
    else:
        validate_markdown(text)
    print("OK")


if __name__ == '__main__':
    main()
