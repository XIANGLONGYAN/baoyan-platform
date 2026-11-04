#!/usr/bin/env python3
"""Block unknown, pending, and retracted personal claims in generated text."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Iterable


CLAIM_PATTERN = re.compile(r"\[claim:([A-Za-z0-9._-]+)\]")
CLAIM_LIKE_START = re.compile(
    r"\[\s*claim|(?<![A-Za-z0-9_])claim\s*:", re.IGNORECASE
)
ALLOWED_USES = {"resume", "cover_letter", "interview"}
ALLOWED_SOURCE_TYPES = {"已确认简历事实", "用户明确补充事实"}
ALLOWED_STATUSES = {"confirmed", "pending"}


def normalize_allowed_uses(value: Any, label: str = "allowed_uses") -> set[str]:
    """Validate and normalize the one exact claim-use vocabulary."""

    if (
        not isinstance(value, list)
        or not all(isinstance(item, str) and item for item in value)
        or len(value) != len(set(value))
        or not set(value).issubset(ALLOWED_USES)
    ):
        raise ValueError(f"{label} is invalid")
    return set(value)


@dataclass(frozen=True)
class ClaimMarkerParse:
    referenced_ids: tuple[str, ...]
    malformed_markers: tuple[str, ...]


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    referenced_ids: tuple[str, ...]
    blocked_ids: tuple[str, ...]
    unknown_ids: tuple[str, ...]
    disallowed_ids: tuple[str, ...]
    missing_references: bool
    malformed_markers: tuple[str, ...]


def parse_claim_markers(document_text: str) -> ClaimMarkerParse:
    """Separate exact canonical markers from any claim-like bracket syntax."""

    referenced: list[str] = []
    malformed: list[str] = []
    position = 0
    while match := CLAIM_LIKE_START.search(document_text, position):
        start = match.start()
        newline = document_text.find("\n", start)
        line_end = len(document_text) if newline < 0 else newline
        bracketed = document_text[start] == "["
        close = document_text.find("]", match.end(), line_end + 1)
        if close < 0:
            raw = document_text[start:line_end]
            position = max(line_end, match.end())
        else:
            raw = document_text[start : close + 1]
            position = close + 1
        exact = CLAIM_PATTERN.fullmatch(raw) if bracketed else None
        malformed_boundary = (
            start > 0 and document_text[start - 1] == "["
        ) or (
            close >= 0
            and close + 1 < len(document_text)
            and document_text[close + 1] == "]"
        )
        if exact and not malformed_boundary:
            referenced.append(exact.group(1))
        else:
            malformed.append(raw)
        if position <= start:
            position = match.end()
    return ClaimMarkerParse(
        referenced_ids=_ordered_unique(referenced),
        malformed_markers=tuple(malformed),
    )


def _load_claims(path: Path, raw_text: str | None = None) -> list[dict[str, Any]]:
    payload = json.loads(
        path.read_text(encoding="utf-8") if raw_text is None else raw_text
    )
    if payload.get("schema_version") != 1:
        raise ValueError(f"{path}: schema_version must be 1")
    claims = payload.get("claims")
    if not isinstance(claims, list):
        raise ValueError(f"{path}: 'claims' must be a list")
    if not all(isinstance(claim, dict) for claim in claims):
        raise ValueError(f"{path}: every claim must be an object")
    return claims


def _ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _require_iso_datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty ISO date or datetime")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO date or datetime") from exc


def _active_retraction_ids(
    events: list[dict[str, Any]], canonical_texts: dict[str, str]
) -> set[str]:
    active: set[str] = set()
    retracted_text: dict[str, str] = {}
    for event in events:
        claim_id = event.get("id")
        if not isinstance(claim_id, str) or not claim_id:
            raise ValueError("retraction event id must be a non-empty string")
        text = event.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError(f"retraction event '{claim_id}' needs non-empty text")
        if claim_id in canonical_texts and canonical_texts[claim_id] != text:
            raise ValueError(
                f"retraction event '{claim_id}' text does not match canonical claim"
            )
        status = event.get("status")
        if status == "retracted":
            _require_iso_datetime(event.get("retracted_at"), "retracted_at")
            if not isinstance(event.get("reason"), str) or not event["reason"]:
                raise ValueError(f"retraction event '{claim_id}' needs a reason")
            active.add(claim_id)
            retracted_text[claim_id] = text
        elif status == "restored":
            _require_iso_datetime(event.get("restored_at"), "restored_at")
            evidence_refs = event.get("evidence_refs")
            if not isinstance(evidence_refs, list) or not evidence_refs or not all(
                isinstance(value, str) and value for value in evidence_refs
            ):
                raise ValueError(f"restoration event '{claim_id}' needs string evidence_refs")
            if event.get("explicit_confirmation") is not True:
                raise ValueError(f"restoration event '{claim_id}' needs explicit confirmation")
            if claim_id not in active or retracted_text.get(claim_id) != text:
                raise ValueError(
                    f"restoration event '{claim_id}' must match an active retraction"
                )
            active.discard(claim_id)
        else:
            raise ValueError(f"retraction event '{claim_id}' has invalid status")
    return active


def validate_document(
    document_text: str,
    claims_path: Path,
    retracted_path: Path,
    *,
    intended_use: str,
    claims_text: str | None = None,
    retracted_text: str | None = None,
) -> ValidationResult:
    """Allow only confirmed, supported claims for the requested output use."""

    if intended_use not in ALLOWED_USES:
        raise ValueError(f"intended_use must be one of {sorted(ALLOWED_USES)}")

    claims = _load_claims(Path(claims_path), claims_text)
    retracted = _load_claims(Path(retracted_path), retracted_text)
    statuses: dict[str, Any] = {}
    uses: dict[str, set[str]] = {}
    canonical_texts: dict[str, str] = {}
    for claim in claims:
        claim_id = claim.get("id")
        if not isinstance(claim_id, str) or not claim_id:
            raise ValueError(f"{claims_path}: claim id is required")
        if claim_id in statuses:
            raise ValueError(f"{claims_path}: duplicate claim id '{claim_id}'")
        if not isinstance(claim.get("text"), str) or not claim["text"]:
            raise ValueError(f"{claims_path}: claim '{claim_id}' needs non-empty text")
        if claim.get("source_type") not in ALLOWED_SOURCE_TYPES:
            raise ValueError(f"{claims_path}: claim '{claim_id}' has invalid source_type")
        evidence_refs = claim.get("evidence_refs")
        if not isinstance(evidence_refs, list) or not all(
            isinstance(value, str) and value for value in evidence_refs
        ):
            raise ValueError(f"{claims_path}: claim '{claim_id}' has invalid evidence_refs")
        if not isinstance(claim.get("experience_id"), str) or not claim["experience_id"]:
            raise ValueError(f"{claims_path}: claim '{claim_id}' needs experience_id")
        _require_iso_datetime(claim.get("created_at"), f"claim '{claim_id}' created_at")
        _require_iso_datetime(claim.get("updated_at"), f"claim '{claim_id}' updated_at")
        status = claim.get("status")
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"{claims_path}: claim '{claim_id}' has invalid status")
        allowed_uses = claim.get("allowed_uses")
        normalized_uses = normalize_allowed_uses(
            allowed_uses, f"{claims_path}: claim '{claim_id}' allowed_uses"
        )
        if status == "confirmed" and (not evidence_refs or not allowed_uses):
            raise ValueError(
                f"{claims_path}: confirmed claim '{claim_id}' lacks evidence or use"
            )
        if status == "pending" and allowed_uses:
            raise ValueError(f"{claims_path}: pending claim '{claim_id}' cannot be used")
        statuses[claim_id] = status
        uses[claim_id] = normalized_uses
        canonical_texts[claim_id] = claim["text"]
    retracted_ids = _active_retraction_ids(retracted, canonical_texts)

    markers = parse_claim_markers(document_text)
    referenced = markers.referenced_ids
    blocked: list[str] = []
    unknown: list[str] = []
    disallowed: list[str] = []
    for claim_id in referenced:
        if claim_id in retracted_ids:
            blocked.append(claim_id)
        elif claim_id not in statuses:
            unknown.append(claim_id)
        elif statuses[claim_id] != "confirmed":
            blocked.append(claim_id)
        elif intended_use not in uses[claim_id]:
            disallowed.append(claim_id)

    return ValidationResult(
        ok=(
            bool(referenced)
            and not blocked
            and not unknown
            and not disallowed
            and not markers.malformed_markers
        ),
        referenced_ids=referenced,
        blocked_ids=tuple(blocked),
        unknown_ids=tuple(unknown),
        disallowed_ids=tuple(disallowed),
        missing_references=not referenced,
        malformed_markers=markers.malformed_markers,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate [claim:<id>] references in a generated document."
    )
    parser.add_argument("document", help="Markdown or text document")
    parser.add_argument("--claims", required=True, help="claims.json path")
    parser.add_argument("--retracted", required=True, help="retracted-claims.json path")
    parser.add_argument(
        "--use", required=True, choices=sorted(ALLOWED_USES), help="Intended output use"
    )
    args = parser.parse_args()

    result = validate_document(
        Path(args.document).read_text(encoding="utf-8"),
        Path(args.claims),
        Path(args.retracted),
        intended_use=args.use,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
