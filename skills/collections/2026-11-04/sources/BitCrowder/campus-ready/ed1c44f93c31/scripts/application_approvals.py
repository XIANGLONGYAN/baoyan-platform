#!/usr/bin/env python3
"""Bind application-document approvals to exact content and dependencies."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any
import uuid

if __package__:
    from .artifact_schema import validate_artifact
    from .validate_claims import (
        _active_retraction_ids,
        normalize_allowed_uses,
        parse_claim_markers,
        validate_document,
    )
    from .workspace_state import (
        _atomic_write_json,
        load_workspace_state,
        locate_workspace,
        workspace_state_lock,
    )
else:
    from artifact_schema import validate_artifact
    from validate_claims import (
        _active_retraction_ids,
        normalize_allowed_uses,
        parse_claim_markers,
        validate_document,
    )
    from workspace_state import (
        _atomic_write_json,
        load_workspace_state,
        locate_workspace,
        workspace_state_lock,
    )


COVER_LETTER_TEMPLATE_VERSION = "cover-letter-template-v1"
ATS_RESUME_TEMPLATE_VERSION = "ats-resume-template-v1"
ARTIFACT_USES = {"cover_letter": "cover_letter", "ats_resume": "resume"}
APPROVAL_FIELDS = {
    "approval_id",
    "target_id",
    "artifact_type",
    "content_sha256",
    "claim_ids",
    "dependency_sha256",
    "workspace_revision",
    "confirmed_at",
    "explicit_confirmation",
    "previous_record_sha256",
    "record_sha256",
}
DEPENDENCY_FIELDS = {"jd", "target", "claims", "template"}
USE_ORDER = ("resume", "cover_letter", "interview")


class ApprovalError(RuntimeError):
    """Raised when an application approval is unsafe, stale, or malformed."""


def _now(value: str | None) -> str:
    timestamp = value or datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        parsed = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError) as exc:
        raise ApprovalError("E_APPROVAL_TIME: invalid confirmation time") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ApprovalError("E_APPROVAL_TIME: confirmation time needs a timezone")
    return timestamp


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def _canonical(payload: object) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _stable_bytes(path: Path, label: str) -> bytes:
    path = Path(path).expanduser()
    descriptor: int | None = None
    try:
        before_path = os.lstat(path)
        if stat.S_ISLNK(before_path.st_mode) or not stat.S_ISREG(before_path.st_mode):
            raise ValueError("must be a regular non-symlink file")
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        before = os.fstat(descriptor)
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(descriptor)
        after_path = os.lstat(path)
    except (OSError, ValueError) as exc:
        raise ApprovalError(f"E_APPROVAL_INPUT: {label}: {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    identities = {
        (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
        for item in (before_path, before, after, after_path)
    }
    data = b"".join(chunks)
    if len(identities) != 1 or len(data) != before.st_size:
        raise ApprovalError(f"E_APPROVAL_INPUT: {label} changed while reading")
    return data


def _json_bytes(path: Path, label: str) -> tuple[bytes, dict[str, Any]]:
    raw = _stable_bytes(path, label)
    try:
        payload = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ApprovalError(f"E_APPROVAL_SCHEMA: {label} is invalid JSON") from exc
    if not isinstance(payload, dict):
        raise ApprovalError(f"E_APPROVAL_SCHEMA: {label} must be an object")
    return raw, payload


def _template_bytes(artifact_type: str) -> bytes:
    if artifact_type == "cover_letter":
        return COVER_LETTER_TEMPLATE_VERSION.encode("utf-8")
    if artifact_type == "ats_resume":
        template = Path(__file__).resolve().parents[1] / "assets/ats-resume.html"
        try:
            return template.read_bytes()
        except OSError as exc:
            raise ApprovalError(f"E_APPROVAL_TEMPLATE: {exc}") from exc
    raise ApprovalError(f"E_APPROVAL_TYPE: unsupported artifact type '{artifact_type}'")


def _target_directory(workspace: Path, target_id: str) -> Path:
    if (
        not isinstance(target_id, str)
        or not target_id
        or Path(target_id).name != target_id
        or target_id in {".", ".."}
    ):
        raise ApprovalError("E_APPROVAL_TARGET: target ID must be one direct name")
    directory = workspace / "targets" / target_id
    try:
        info = directory.lstat()
    except OSError as exc:
        raise ApprovalError(f"E_APPROVAL_TARGET: target is missing: {target_id}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ApprovalError("E_APPROVAL_TARGET: target must be a real directory")
    _, payload = _json_bytes(directory / "target.json", "target metadata")
    if set(payload) != {"schema_version", "target"} or payload.get("schema_version") != 1:
        raise ApprovalError("E_APPROVAL_TARGET: target envelope is invalid")
    errors = validate_artifact("target", payload.get("target"))
    if errors or payload["target"].get("id") != target_id:
        raise ApprovalError(
            "E_APPROVAL_TARGET: " + "; ".join(errors or ["target ID mismatches directory"])
        )
    return directory


def _dependencies(workspace: Path, target: Path, artifact_type: str) -> dict[str, str]:
    jd = _stable_bytes(target / "jd/job.json", "frozen JD")
    target_bytes = _stable_bytes(target / "target.json", "target metadata")
    claims = _stable_bytes(workspace / "candidate/claims.json", "claims")
    retractions = _stable_bytes(
        workspace / "candidate/retracted-claims.json", "claim retractions"
    )
    return {
        "jd": _sha(jd),
        "target": _sha(target_bytes),
        "claims": _sha(claims + b"\0" + retractions),
        "template": _sha(_template_bytes(artifact_type)),
    }


def _validate_record(record: object, previous: str | None, target_id: str) -> dict[str, Any]:
    if not isinstance(record, dict) or set(record) != APPROVAL_FIELDS:
        raise ApprovalError("E_APPROVAL_SCHEMA: approval record fields are invalid")
    if (
        not isinstance(record.get("approval_id"), str)
        or not re.fullmatch(r"approval-[0-9a-f]{32}", record["approval_id"])
        or record.get("target_id") != target_id
        or record.get("artifact_type") not in ARTIFACT_USES
        or not _is_sha256(record.get("content_sha256"))
        or not isinstance(record.get("claim_ids"), list)
        or record["claim_ids"] != sorted(set(record["claim_ids"]))
        or not all(isinstance(value, str) and value for value in record["claim_ids"])
        or not isinstance(record.get("dependency_sha256"), dict)
        or set(record["dependency_sha256"]) != DEPENDENCY_FIELDS
        or not all(_is_sha256(value) for value in record["dependency_sha256"].values())
        or type(record.get("workspace_revision")) is not int
        or record["workspace_revision"] < 0
        or record.get("explicit_confirmation") is not True
        or record.get("previous_record_sha256") != previous
        or not _is_sha256(record.get("record_sha256"))
    ):
        raise ApprovalError("E_APPROVAL_SCHEMA: approval record values are invalid")
    try:
        confirmed = datetime.fromisoformat(record["confirmed_at"])
    except (TypeError, ValueError) as exc:
        raise ApprovalError("E_APPROVAL_SCHEMA: confirmed_at is invalid") from exc
    if confirmed.tzinfo is None or confirmed.utcoffset() is None:
        raise ApprovalError("E_APPROVAL_SCHEMA: confirmed_at needs a timezone")
    unsigned = dict(record)
    digest = unsigned.pop("record_sha256")
    if _sha(_canonical(unsigned)) != digest:
        raise ApprovalError("E_APPROVAL_SCHEMA: approval hash chain is invalid")
    return record


def _load_approvals(path: Path, target_id: str) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    _, payload = _json_bytes(path, "approval log")
    if set(payload) != {"schema_version", "approvals"} or payload.get("schema_version") != 1:
        raise ApprovalError("E_APPROVAL_SCHEMA: approval log envelope is invalid")
    records = payload.get("approvals")
    if not isinstance(records, list):
        raise ApprovalError("E_APPROVAL_SCHEMA: approvals must be a list")
    validated: list[dict[str, Any]] = []
    previous: str | None = None
    seen: set[str] = set()
    for record in records:
        item = _validate_record(record, previous, target_id)
        if item["approval_id"] in seen:
            raise ApprovalError("E_APPROVAL_SCHEMA: duplicate approval ID")
        seen.add(item["approval_id"])
        previous = item["record_sha256"]
        validated.append(item)
    return validated


def authorize_cover_letter_claims(
    root: Path,
    audit_path: Path,
    *,
    explicit_confirmation: bool,
    expected_revision: int,
    now: str | None = None,
) -> dict[str, object]:
    """Add cover-letter use only to listed, active, evidence-backed claims."""

    if explicit_confirmation is not True:
        raise ApprovalError("E_APPROVAL_CONFIRMATION: explicit batch confirmation is required")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ApprovalError("E_APPROVAL_CONFLICT: expected revision must be a non-negative integer")
    timestamp = _now(now)
    audit_bytes = _stable_bytes(Path(audit_path), "audit Markdown")
    try:
        audit_text = audit_bytes.decode("utf-8")
    except UnicodeError as exc:
        raise ApprovalError("E_APPROVAL_AUDIT: audit must be UTF-8") from exc
    markers = parse_claim_markers(audit_text)
    if markers.malformed_markers or not markers.referenced_ids:
        raise ApprovalError("E_APPROVAL_AUDIT: audit needs exact claim markers")
    workspace = locate_workspace(root)
    claims_path = workspace / "candidate/claims.json"
    retractions_path = workspace / "candidate/retracted-claims.json"
    with workspace_state_lock(workspace):
        if _stable_bytes(Path(audit_path), "audit Markdown") != audit_bytes:
            raise ApprovalError("E_APPROVAL_CONFLICT: audit changed before authorization")
        _, state = load_workspace_state(workspace)
        if state.get("revision") != expected_revision:
            raise ApprovalError(
                f"E_APPROVAL_CONFLICT: expected revision {expected_revision}, "
                f"found {state.get('revision')}"
            )
        _, claims_payload = _json_bytes(claims_path, "claims")
        _, retractions_payload = _json_bytes(retractions_path, "claim retractions")
        _, materials_payload = _json_bytes(workspace / "materials/index.json", "materials")
        try:
            if __package__:
                from .validate_workspace import _schema_error
            else:
                from validate_workspace import _schema_error
            claim_error = _schema_error("candidate/claims.json", claims_payload)
            retraction_error = _schema_error(
                "candidate/retracted-claims.json", retractions_payload
            )
            material_error = _schema_error(
                "materials/index.json", materials_payload, require_deep_materials=True
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise ApprovalError(f"E_APPROVAL_SCHEMA: {exc}") from exc
        if claim_error or retraction_error or material_error:
            raise ApprovalError(
                "E_APPROVAL_SCHEMA: "
                + "; ".join(
                    error
                    for error in (claim_error, retraction_error, material_error)
                    if error
                )
            )
        claims = claims_payload.get("claims")
        events = retractions_payload.get("claims")
        materials = materials_payload.get("materials")
        if not isinstance(claims, list) or not isinstance(events, list) or not isinstance(materials, list):
            raise ApprovalError("E_APPROVAL_SCHEMA: claim or material index is invalid")
        by_id: dict[str, dict[str, Any]] = {}
        canonical_texts: dict[str, str] = {}
        for claim in claims:
            if not isinstance(claim, dict) or not isinstance(claim.get("id"), str) or not claim["id"]:
                raise ApprovalError("E_APPROVAL_SCHEMA: claim record is invalid")
            if claim["id"] in by_id or not isinstance(claim.get("text"), str) or not claim["text"]:
                raise ApprovalError("E_APPROVAL_SCHEMA: claim identity is invalid")
            try:
                normalize_allowed_uses(claim.get("allowed_uses"))
            except ValueError as exc:
                raise ApprovalError("E_APPROVAL_SCHEMA: claim allowed_uses is invalid") from exc
            by_id[claim["id"]] = claim
            canonical_texts[claim["id"]] = claim["text"]
        unknown = sorted(set(markers.referenced_ids) - set(by_id))
        if unknown:
            raise ApprovalError(f"E_APPROVAL_AUDIT: unknown claims {unknown}")
        try:
            retracted = _active_retraction_ids(events, canonical_texts)
        except ValueError as exc:
            raise ApprovalError(f"E_APPROVAL_SCHEMA: {exc}") from exc
        registered = {
            item.get("material_id")
            for item in materials
            if isinstance(item, dict)
            and isinstance(item.get("material_id"), str)
            and item.get("parse_status") in {"indexed", "ready"}
        }
        registered.update(
            item.get("id")
            for item in materials_payload.get("legacy_materials", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        )
        authorized: list[str] = []
        for claim_id in markers.referenced_ids:
            claim = by_id[claim_id]
            evidence = claim.get("evidence_refs")
            if (
                claim.get("status") == "confirmed"
                and claim_id not in retracted
                and isinstance(evidence, list)
                and bool(evidence)
                and all(isinstance(value, str) and value in registered for value in evidence)
            ):
                uses = normalize_allowed_uses(claim["allowed_uses"])
                uses.add("cover_letter")
                claim["allowed_uses"] = [name for name in USE_ORDER if name in uses]
                claim["updated_at"] = timestamp
                authorized.append(claim_id)
        if not authorized:
            raise ApprovalError("E_APPROVAL_AUDIT: no eligible claims can be authorized")

        original_claims = claims_path.read_bytes()
        updated_state = dict(state)
        updated_state.update(
            {
                "revision": expected_revision + 1,
                "current_workflow": "cover_letter",
                "current_step": "claims_authorized",
                "next_action": "确认当前求职信审计稿",
                "updated_at": timestamp,
            }
        )
        try:
            recovery = workspace / ".recovery"
            recovery.mkdir(exist_ok=True)
            snapshot = recovery / f"workspace-r{expected_revision:06d}.json"
            if not snapshot.exists():
                _atomic_write_json(snapshot, state)
            _atomic_write_json(claims_path, claims_payload)
            _atomic_write_json(workspace / "workspace.json", updated_state)
        except BaseException:
            temporary = claims_path.with_name(".claims-rollback.json")
            temporary.write_bytes(original_claims)
            os.replace(temporary, claims_path)
            raise
    return {
        "status": "authorized",
        "authorized_claim_ids": sorted(authorized),
        "workspace_revision": expected_revision + 1,
    }


def create_approval(
    root: Path,
    target_id: str,
    artifact_type: str,
    audit_path: Path,
    *,
    explicit_confirmation: bool,
    now: str | None = None,
) -> dict[str, object]:
    """Append one approval bound to the exact audit, target, and dependencies."""

    if explicit_confirmation is not True:
        raise ApprovalError("E_APPROVAL_CONFIRMATION: explicit confirmation is required")
    if artifact_type not in ARTIFACT_USES:
        raise ApprovalError(f"E_APPROVAL_TYPE: unsupported artifact type '{artifact_type}'")
    timestamp = _now(now)
    workspace = locate_workspace(root)
    target = _target_directory(workspace, target_id)
    audit_bytes = _stable_bytes(Path(audit_path), "audit Markdown")
    try:
        audit_text = audit_bytes.decode("utf-8")
    except UnicodeError as exc:
        raise ApprovalError("E_APPROVAL_AUDIT: audit must be UTF-8") from exc
    with workspace_state_lock(workspace):
        _, state = load_workspace_state(workspace)
        current_audit = _stable_bytes(Path(audit_path), "audit Markdown")
        if current_audit != audit_bytes:
            raise ApprovalError("E_APPROVAL_CONFLICT: audit changed before confirmation")
        target = _target_directory(workspace, target_id)
        result = validate_document(
            audit_text,
            workspace / "candidate/claims.json",
            workspace / "candidate/retracted-claims.json",
            intended_use=ARTIFACT_USES[artifact_type],
        )
        if not result.ok:
            raise ApprovalError("E_APPROVAL_AUDIT: audit contains blocked or unapproved facts")
        dependencies = _dependencies(workspace, target, artifact_type)
        log_path = target / "approvals.json"
        records = _load_approvals(log_path, target_id)
        record: dict[str, Any] = {
            "approval_id": "approval-" + uuid.uuid4().hex,
            "target_id": target_id,
            "artifact_type": artifact_type,
            "content_sha256": _sha(audit_bytes),
            "claim_ids": sorted(result.referenced_ids),
            "dependency_sha256": dependencies,
            "workspace_revision": state["revision"],
            "confirmed_at": timestamp,
            "explicit_confirmation": True,
            "previous_record_sha256": records[-1]["record_sha256"] if records else None,
        }
        record["record_sha256"] = _sha(_canonical(record))
        records.append(record)
        _atomic_write_json(log_path, {"schema_version": 1, "approvals": records})
    return dict(record)


def validate_approval(
    root: Path, approval_id: str, audit_path: Path
) -> dict[str, object]:
    """Recompute all relevant dependencies and reject a stale approval."""

    with approval_guard(root, approval_id, audit_path) as guarded:
        return dict(guarded["approval"])


@contextmanager
def approval_guard(root: Path, approval_id: str, audit_path: Path):
    """Hold the state lock while a caller publishes from one valid approval."""

    if not isinstance(approval_id, str) or not approval_id:
        raise ApprovalError("E_APPROVAL_ID: approval ID is required")
    workspace = locate_workspace(root)
    audit_bytes = _stable_bytes(Path(audit_path), "audit Markdown")
    with workspace_state_lock(workspace):
        matches: list[tuple[Path, dict[str, Any]]] = []
        targets = workspace / "targets"
        for target in sorted(targets.iterdir()):
            if not target.is_dir() or target.is_symlink():
                continue
            for record in _load_approvals(target / "approvals.json", target.name):
                if record["approval_id"] == approval_id:
                    matches.append((target, record))
        if len(matches) != 1:
            raise ApprovalError("E_APPROVAL_ID: approval is missing or ambiguous")
        target, record = matches[0]
        intended_use = ARTIFACT_USES[record["artifact_type"]]
        try:
            audit_text = audit_bytes.decode("utf-8")
        except UnicodeError as exc:
            raise ApprovalError("E_APPROVAL_AUDIT: audit must be UTF-8") from exc
        validation = validate_document(
            audit_text,
            workspace / "candidate/claims.json",
            workspace / "candidate/retracted-claims.json",
            intended_use=intended_use,
        )
        dependencies = _dependencies(workspace, target, record["artifact_type"])
        if (
            not validation.ok
            or sorted(validation.referenced_ids) != record["claim_ids"]
            or _sha(audit_bytes) != record["content_sha256"]
            or dependencies != record["dependency_sha256"]
        ):
            raise ApprovalError("E_APPROVAL_STALE: content or dependency changed")
        yield {"approval": dict(record), "audit_bytes": audit_bytes}
