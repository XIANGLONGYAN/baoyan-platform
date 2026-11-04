#!/usr/bin/env python3
"""Validate evidence IDs and readiness states in a resume claim map."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path


EVIDENCE_STATUSES = {
    "verified-artifact",
    "user-confirmed",
    "inferred",
    "missing",
}
SUPPORTING_STATUSES = {"verified-artifact", "user-confirmed"}
CLAIM_STATUSES = {"draft", "ready", "blocked"}
LEDGER_COLUMNS = {
    "evidence_id",
    "status",
    "category",
    "claim",
    "source_path",
    "source_locator",
    "confirmed_on",
    "notes",
}
CLAIM_COLUMNS = {
    "output_file",
    "claim_text",
    "evidence_ids",
    "claim_status",
    "notes",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check that ready claims map only to supporting evidence."
    )
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--claims", required=True, type=Path)
    return parser.parse_args()


def read_rows(path: Path, required: set[str]) -> tuple[list[dict[str, str]], list[str]]:
    errors: list[str] = []
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            fields = set(reader.fieldnames or [])
            missing = sorted(required - fields)
            if missing:
                errors.append(f"{path}: missing columns: {', '.join(missing)}")
                return [], errors
            return list(reader), errors
    except FileNotFoundError:
        return [], [f"{path}: file not found"]
    except OSError as exc:
        return [], [f"{path}: {exc}"]


def main() -> int:
    args = parse_args()
    ledger_rows, errors = read_rows(args.ledger, LEDGER_COLUMNS)
    claim_rows, claim_file_errors = read_rows(args.claims, CLAIM_COLUMNS)
    errors.extend(claim_file_errors)
    if errors:
        for error in errors:
            print(f"ERROR {error}")
        return 1

    evidence: dict[str, str] = {}
    evidence_counts: Counter[str] = Counter()
    warnings: list[str] = []

    for index, row in enumerate(ledger_rows, start=2):
        evidence_id = row["evidence_id"].strip()
        status = row["status"].strip()
        if not evidence_id:
            errors.append(f"{args.ledger}:{index}: empty evidence_id")
            continue
        evidence_counts[evidence_id] += 1
        if status not in EVIDENCE_STATUSES:
            errors.append(f"{args.ledger}:{index}: invalid evidence status {status!r}")
        evidence[evidence_id] = status

    for evidence_id, count in evidence_counts.items():
        if count > 1:
            errors.append(f"{args.ledger}: duplicate evidence_id {evidence_id!r}")

    ready_count = 0
    for index, row in enumerate(claim_rows, start=2):
        claim_status = row["claim_status"].strip()
        claim_text = row["claim_text"].strip()
        ids = [item.strip() for item in row["evidence_ids"].split(";") if item.strip()]

        if claim_status not in CLAIM_STATUSES:
            errors.append(f"{args.claims}:{index}: invalid claim_status {claim_status!r}")
            continue
        if not claim_text:
            errors.append(f"{args.claims}:{index}: empty claim_text")
        if claim_status == "ready":
            ready_count += 1
            if not ids:
                errors.append(f"{args.claims}:{index}: ready claim has no evidence IDs")

        for evidence_id in ids:
            if evidence_id not in evidence:
                errors.append(
                    f"{args.claims}:{index}: unknown evidence ID {evidence_id!r}"
                )
                continue
            evidence_status = evidence[evidence_id]
            if claim_status == "ready" and evidence_status not in SUPPORTING_STATUSES:
                errors.append(
                    f"{args.claims}:{index}: ready claim uses non-supporting "
                    f"evidence {evidence_id!r} ({evidence_status})"
                )
            if claim_status == "ready" and evidence_status == "user-confirmed":
                warnings.append(
                    f"{args.claims}:{index}: {evidence_id!r} is user-confirmed only"
                )

    print(
        f"checked {len(evidence)} evidence records and {len(claim_rows)} claims "
        f"({ready_count} ready)"
    )
    for warning in warnings:
        print(f"WARN {warning}")
    for error in errors:
        print(f"ERROR {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
