#!/usr/bin/env python3
"""隔离 PyMuPDF PDF 文字 worker；stdout 仅输出物理页 form-feed 流。"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
import time


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--expected-engine-version", required=True)
    parser.add_argument("--max-bytes", type=int, required=True)
    parser.add_argument("--max-pages", type=int, default=512)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    args = parser.parse_args()
    try:
        fitz = importlib.import_module("pymupdf")
    except Exception:
        return 10
    actual = str(getattr(fitz, "VersionBind", ""))
    if actual != args.expected_engine_version:
        return 11
    try:
        started = time.monotonic()
        total = 0
        first = True
        with fitz.open(args.input) as document:
            if len(document) > args.max_pages:
                return 14
            for page in document:
                if time.monotonic() - started > args.timeout_seconds:
                    return 15
                text = page.get_text("text", sort=False).encode("utf-8")
                separator = b"" if first else b"\f"
                if total + len(separator) + len(text) > args.max_bytes:
                    return 13
                sys.stdout.buffer.write(separator + text)
                total += len(separator) + len(text)
                first = False
            sys.stdout.buffer.flush()
    except Exception:
        return 12
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
