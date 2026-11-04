#!/usr/bin/env python3
"""Build a private, first-pass anonymous mentor-review packet."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


ALLOWED_BLIND_TAGS = frozenset(
    {"constraint", "freedom", "graduation", "internship", "communication", "guidance", "resources"}
)
_BLIND_DIMENSIONS = ALLOWED_BLIND_TAGS - {"constraint"}
_FORBIDDEN_PASS1_KEYS = frozenset(
    {
        "application_level",
        "contact_readiness",
        "department",
        "direction",
        "display_name",
        "institution",
        "mentor_key",
        "reputation",
        "scores",
        "title",
        "workflow_state",
    }
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_URL = re.compile(r"\b(?:https?://|www\.)", re.IGNORECASE)
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_CONSTRAINT_KEYS = ("unacceptable", "strong_preferences", "compromises")


class BlindPacketError(ValueError):
    """A safe-to-display blind-packet failure category."""

    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


@dataclass(frozen=True)
class PacketResult:
    candidate_count: int
    source_file_sha256: str


def _validate_screening(document: Mapping[str, Any]) -> None:
    """Import lazily so standalone tests can inject a deterministic validator."""
    from validate_screening import validate_document

    validate_document(document)


def _as_mapping(value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise BlindPacketError("validation")
    return value


def _as_nonempty_string(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BlindPacketError("validation")
    return value.strip()


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _nonce() -> bytes:
    return secrets.token_bytes(32)


def _identity_tokens(target: Mapping[str, Any], candidates: Sequence[Mapping[str, Any]]) -> list[str]:
    tokens: list[str] = []
    for value in (target.get("target_id"), target.get("institution"), target.get("department")):
        tokens.append(_as_nonempty_string(value))
    aliases = target.get("blind_identity_tokens", [])
    if not isinstance(aliases, list):
        raise BlindPacketError("validation")
    tokens.extend(_as_nonempty_string(value) for value in aliases)
    for candidate in candidates:
        for key in ("mentor_key", "display_name", "title"):
            value = candidate.get(key)
            if isinstance(value, str) and value.strip():
                tokens.append(value.strip())
    return tokens


def _constraint_counts(target: Mapping[str, Any]) -> dict[str, int]:
    source = _as_mapping(target.get("user_constraints"))
    result: dict[str, int] = {}
    for key in _CONSTRAINT_KEYS:
        values = source.get(key, [])
        if not isinstance(values, list):
            raise BlindPacketError("validation")
        for value in values:
            _as_nonempty_string(value)
        result[key] = len(values)
    return result


def _build_pass1(document: Mapping[str, Any], nonce: bytes) -> tuple[dict[str, object], dict[str, object], list[str]]:
    target = _as_mapping(document.get("target"))
    raw_candidates = document.get("candidates")
    raw_claims = document.get("claims")
    if not isinstance(raw_candidates, list) or not isinstance(raw_claims, list):
        raise BlindPacketError("validation")
    candidates = [_as_mapping(candidate) for candidate in raw_candidates]
    mentor_keys: set[str] = set()
    by_key: dict[str, Mapping[str, Any]] = {}
    for candidate in candidates:
        mentor_key = _as_nonempty_string(candidate.get("mentor_key"))
        if mentor_key in mentor_keys:
            raise BlindPacketError("validation")
        mentor_keys.add(mentor_key)
        by_key[mentor_key] = candidate

    tags_by_mentor = {mentor_key: set() for mentor_key in mentor_keys}
    for raw_claim in raw_claims:
        claim = _as_mapping(raw_claim)
        mentor_key = _as_nonempty_string(claim.get("mentor_key"))
        dimension = _as_nonempty_string(claim.get("dimension"))
        tags = claim.get("blind_tags")
        if mentor_key not in mentor_keys or not isinstance(tags, list) or not tags:
            raise BlindPacketError("validation")
        normalized_tags = {_as_nonempty_string(tag) for tag in tags}
        if not normalized_tags <= ALLOWED_BLIND_TAGS or dimension == "direction":
            raise BlindPacketError("validation")
        if dimension == "reputation":
            continue
        if dimension not in _BLIND_DIMENSIONS:
            raise BlindPacketError("validation")
        tags_by_mentor[mentor_key].update(normalized_tags)

    identities = _identity_tokens(target, candidates)
    constraint_counts = _constraint_counts(target)
    rows: list[tuple[bytes, dict[str, object], dict[str, str]]] = []
    for mentor_key, candidate in by_key.items():
        digest = hashlib.sha256(b"blind-id-v1\0" + nonce + mentor_key.encode("utf-8")).hexdigest()
        blind_id = f"B-{digest[:16]}"
        unknown = candidate.get("unknown_dimensions", [])
        if not isinstance(unknown, list) or any(not isinstance(value, str) for value in unknown):
            raise BlindPacketError("validation")
        rows.append(
            (
                hashlib.sha256(b"blind-order-v1\0" + nonce + mentor_key.encode("utf-8")).digest(),
                {
                    "blind_id": blind_id,
                    "evidence_tags": sorted(tags_by_mentor[mentor_key]),
                    "unknown_dimensions": sorted(set(unknown) & _BLIND_DIMENSIONS),
                },
                {
                    "blind_id": blind_id,
                    "mentor_key": mentor_key,
                    "display_name": _as_nonempty_string(candidate.get("display_name")),
                },
            )
        )
    rows.sort(key=lambda row: (row[0], row[1]["blind_id"]))
    pass1 = {
        "schema_version": "1.0",
        "constraint_counts": constraint_counts,
        "candidates": [row[1] for row in rows],
    }
    identity_map = {"schema_version": "1.0", "candidates": [row[2] for row in rows]}
    return pass1, identity_map, identities


def _scan_pass1(payload: Mapping[str, object], identity_tokens: Sequence[str]) -> None:
    def walk(value: object) -> None:
        if isinstance(value, Mapping):
            for key, nested in value.items():
                if not isinstance(key, str) or key.casefold() in _FORBIDDEN_PASS1_KEYS:
                    raise BlindPacketError("validation")
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)

    walk(payload)
    serialized = _canonical_json(payload)
    if _URL.search(serialized) or _EMAIL.search(serialized):
        raise BlindPacketError("validation")
    folded = serialized.casefold()
    if any(token.casefold() in folded for token in identity_tokens):
        raise BlindPacketError("validation")


def _write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())


def _write_identity_map(path: Path, payload: object) -> None:
    temporary = path.with_name(f".{path.name}.tmp-{secrets.token_hex(8)}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(_canonical_json(payload))
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise BlindPacketError("output")


def _check_output(output: Path, replace: bool) -> None:
    parent = output.parent
    if parent.is_symlink() or not parent.is_dir() or output.is_symlink():
        raise BlindPacketError("output")
    if output.exists():
        if not output.is_dir() or not replace:
            raise BlindPacketError("output")


def _publish(stage: Path, output: Path, replace: bool) -> None:
    _check_output(output, replace)
    backup: Path | None = None
    if output.exists():
        backup = output.with_name(f".{output.name}.backup-{secrets.token_hex(8)}")
        os.replace(output, backup)
    try:
        os.replace(stage, output)
    except BaseException:
        if backup is not None and backup.exists():
            try:
                os.replace(backup, output)
            except BaseException:
                pass
        raise
    if backup is not None:
        shutil.rmtree(backup)


def _artifact_hashes(stage: Path, names: Sequence[str]) -> dict[str, str]:
    return {name: _sha256_bytes((stage / name).read_bytes()) for name in names}


def _validate_stage(stage: Path, artifact_hashes: Mapping[str, str]) -> None:
    if stat.S_IMODE((stage / "identity-map.json").stat().st_mode) != 0o600:
        raise BlindPacketError("output")
    if _artifact_hashes(stage, artifact_hashes) != dict(artifact_hashes):
        raise BlindPacketError("output")
    if any(path.is_symlink() or not path.is_file() for path in stage.iterdir()):
        raise BlindPacketError("output")


def build_packet(
    document: Mapping[str, Any],
    output: Path,
    *,
    source_file_sha256: str,
    channel_config_sha256: str,
    replace: bool = False,
    _nonce_factory: Callable[[], bytes] = _nonce,
) -> PacketResult:
    """Validate first, then atomically publish a private blind-review directory."""
    if not _HEX.fullmatch(source_file_sha256) or not _HEX.fullmatch(channel_config_sha256):
        raise BlindPacketError("input")
    try:
        _validate_screening(document)
    except BlindPacketError:
        raise
    except Exception as error:
        raise BlindPacketError("validation") from error
    try:
        nonce = _nonce_factory()
    except Exception as error:
        raise BlindPacketError("validation") from error
    if not isinstance(nonce, bytes) or not nonce:
        raise BlindPacketError("validation")
    pass1, identity_map, identities = _build_pass1(document, nonce)
    _scan_pass1(pass1, identities)
    _check_output(output, replace)

    prompt = (
        "# 第一遍匿名盲审\n\n"
        "只依据匿名约束、证据标签和未知项提出需要核实的问题。"
        "不得推断或补写身份、单位、方向、声誉、分数、申请层次或通信状态。\n"
    )
    leakage_scan = {
        "status": "PASS",
        "checked_categories": ["identity", "url", "email", "direction", "reputation", "score", "state"],
    }
    names = ("pass1-input.json", "pass1-prompt.md", "identity-map.json", "leakage-scan.json")
    try:
        with tempfile.TemporaryDirectory(prefix=".blind-stage-", dir=output.parent) as temporary:
            stage = Path(temporary)
            _write_text(stage / "pass1-input.json", _canonical_json(pass1))
            _write_text(stage / "pass1-prompt.md", prompt)
            _write_identity_map(stage / "identity-map.json", identity_map)
            _write_text(stage / "leakage-scan.json", _canonical_json(leakage_scan))
            hashes = _artifact_hashes(stage, names)
            manifest = {
                "schema_version": "1.0",
                "source_file_sha256": source_file_sha256,
                "channel_config_sha256": channel_config_sha256,
                "artifact_sha256": hashes,
                "randomization": {
                    "algorithm": "sha256-nonce-sort-v1",
                    "commitment": _sha256_bytes(b"blind-nonce-commitment-v1\0" + nonce),
                },
                "leakage_scan": {"status": "PASS"},
                "reviewer_prohibited_items": [
                    "identity",
                    "urls",
                    "emails",
                    "directions",
                    "reputation",
                    "scores",
                    "application_level",
                    "states",
                ],
            }
            _write_text(stage / "manifest.json", _canonical_json(manifest))
            _validate_stage(stage, hashes)
            _publish(stage, output, replace)
    except BlindPacketError:
        raise
    except Exception as error:
        raise BlindPacketError("output") from error
    return PacketResult(candidate_count=len(pass1["candidates"]), source_file_sha256=source_file_sha256)


def _load_yaml(path: Path) -> tuple[Mapping[str, Any], str]:
    try:
        raw = path.read_bytes()
        document = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as error:
        raise BlindPacketError("input") from error
    return _as_mapping(document), _sha256_bytes(raw)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a private anonymous first-pass review packet.")
    parser.add_argument("screening", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--channel-config", required=True, type=Path)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args(argv)
    try:
        document, source_sha256 = _load_yaml(args.screening)
        channel_sha256 = _sha256_bytes(args.channel_config.read_bytes())
        result = build_packet(
            document,
            args.output,
            source_file_sha256=source_sha256,
            channel_config_sha256=channel_sha256,
            replace=args.replace,
        )
    except BlindPacketError as error:
        print(f"BLIND_PACKET=ERROR category={error.category}", file=sys.stderr)
        return 1
    except OSError:
        print("BLIND_PACKET=ERROR category=input", file=sys.stderr)
        return 1
    print(f"BLIND_PACKET=PASS candidates={result.candidate_count} source_sha256={result.source_file_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
