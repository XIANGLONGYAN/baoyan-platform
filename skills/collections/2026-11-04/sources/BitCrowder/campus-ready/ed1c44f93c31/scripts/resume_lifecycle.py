#!/usr/bin/env python3
"""Keep baseline, tailored draft, and submitted résumé states separate."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from typing import Any
import uuid
import re

if __package__:
    from .artifact_schema import validate_artifact
    from .workspace_state import (
        _atomic_write_json,
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
    )
else:
    from artifact_schema import validate_artifact
    from workspace_state import (
        _atomic_write_json,
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
    )


REGISTRY_PATH = Path("candidate/resumes/index.json")
KINDS = {"baseline_resume", "tailored_draft", "submitted_resume"}


class ResumeLifecycleError(RuntimeError):
    """Raised when a résumé lifecycle transition is invalid."""


def _now(value: str | None) -> str:
    timestamp = value or datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        parsed = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError) as exc:
        raise ResumeLifecycleError("E_RESUME_TIME: invalid time") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ResumeLifecycleError("E_RESUME_TIME: time needs a timezone")
    return timestamp


def _stable_bytes(path: Path, label: str) -> tuple[bytes, Path]:
    candidate = Path(path).expanduser()
    descriptor: int | None = None
    try:
        before_path = os.lstat(candidate)
        if stat.S_ISLNK(before_path.st_mode) or not stat.S_ISREG(before_path.st_mode):
            raise ValueError("must be a regular non-symlink file")
        descriptor = os.open(candidate, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        before = os.fstat(descriptor)
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(descriptor)
        after_path = os.lstat(candidate)
        resolved = candidate.resolve(strict=True)
    except (OSError, ValueError) as exc:
        raise ResumeLifecycleError(f"E_RESUME_INPUT: {label}: {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    identities = {
        (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
        for item in (before_path, before, after, after_path)
    }
    data = b"".join(chunks)
    if len(identities) != 1 or len(data) != before.st_size:
        raise ResumeLifecycleError(f"E_RESUME_INPUT: {label} changed while reading")
    return data, resolved


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _target(workspace: Path, target_id: str) -> Path:
    if (
        not isinstance(target_id, str)
        or not target_id
        or Path(target_id).name != target_id
        or target_id in {".", ".."}
    ):
        raise ResumeLifecycleError("E_RESUME_TARGET: target ID must be one direct name")
    directory = workspace / "targets" / target_id
    try:
        info = directory.lstat()
    except OSError as exc:
        raise ResumeLifecycleError("E_RESUME_TARGET: target is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ResumeLifecycleError("E_RESUME_TARGET: target must be a real directory")
    try:
        ensure_workspace_directory(workspace, directory, label="resume target")
    except ValueError as exc:
        raise ResumeLifecycleError(f"E_RESUME_TARGET: {exc}") from exc
    try:
        envelope = json.loads((directory / "target.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ResumeLifecycleError("E_RESUME_TARGET: target metadata is unreadable") from exc
    if (
        not isinstance(envelope, dict)
        or set(envelope) != {"schema_version", "target"}
        or envelope.get("schema_version") != 1
    ):
        raise ResumeLifecycleError("E_RESUME_TARGET: target envelope is invalid")
    errors = validate_artifact("target", envelope.get("target"))
    if errors or envelope["target"].get("id") != target_id:
        raise ResumeLifecycleError(
            "E_RESUME_TARGET: " + "; ".join(errors or ["target ID mismatches directory"])
        )
    return directory


def _record_error(record: object) -> str | None:
    if not isinstance(record, dict):
        return "record must be an object"
    common = {"resume_id", "kind", "registered_at"}
    kind_fields = {
        "baseline_resume": {"material_id", "source_path", "content_sha256"},
        "tailored_draft": {
            "target_id",
            "artifact_path",
            "manifest_path",
            "artifact_sha256",
            "manifest_sha256",
        },
        "submitted_resume": {
            "target_id",
            "source_resume_id",
            "snapshot_path",
            "manifest_snapshot_path",
            "artifact_sha256",
            "manifest_sha256",
        },
    }
    kind = record.get("kind")
    if kind not in KINDS or set(record) != common | kind_fields[kind]:
        return "record fields are invalid"
    if not isinstance(record.get("resume_id"), str) or not re.fullmatch(
        r"resume-[0-9a-f]{32}", record["resume_id"]
    ):
        return "resume_id is invalid"
    try:
        parsed = datetime.fromisoformat(record["registered_at"])
    except (TypeError, ValueError):
        return "registered_at is invalid"
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return "registered_at needs a timezone"
    for key, value in record.items():
        if key.endswith("_sha256") and (
            not isinstance(value, str)
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
        ):
            return f"{key} is invalid"
    for key in set(record) - {"registered_at"} - {name for name in record if name.endswith("_sha256")}:
        if not isinstance(record[key], str) or not record[key]:
            return f"{key} is invalid"
    for key in (
        "source_path",
        "artifact_path",
        "manifest_path",
        "snapshot_path",
        "manifest_snapshot_path",
    ):
        if key in record and not Path(record[key]).is_absolute():
            return f"{key} must be absolute"
    if "target_id" in record and (
        Path(record["target_id"]).name != record["target_id"]
        or record["target_id"] in {".", ".."}
    ):
        return "target_id must be one direct name"
    if "source_resume_id" in record and not re.fullmatch(
        r"resume-[0-9a-f]{32}", record["source_resume_id"]
    ):
        return "source_resume_id is invalid"
    return None


def validate_resume_registry(payload: object) -> str | None:
    if (
        not isinstance(payload, dict)
        or set(payload) != {"schema_version", "resumes"}
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("resumes"), list)
    ):
        return "resume registry envelope is invalid"
    seen: set[str] = set()
    for index, record in enumerate(payload["resumes"]):
        error = _record_error(record)
        if error:
            return f"resumes[{index}]: {error}"
        if record["resume_id"] in seen:
            return f"resumes[{index}]: duplicate resume_id"
        seen.add(record["resume_id"])
    return None


def _load_registry(workspace: Path) -> dict[str, Any]:
    path = workspace / REGISTRY_PATH
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ResumeLifecycleError(f"E_RESUME_REGISTRY: cannot read registry: {exc}") from exc
    error = validate_resume_registry(payload)
    if error:
        raise ResumeLifecycleError(f"E_RESUME_REGISTRY: {error}")
    return payload


def _append(workspace: Path, registry: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    registry["resumes"].append(record)
    _atomic_write_json(workspace / REGISTRY_PATH, registry)
    return dict(record)


def register_baseline(root: Path, source: Path, *, now: str | None = None) -> dict[str, object]:
    timestamp = _now(now)
    workspace = locate_workspace(root)
    data, resolved = _stable_bytes(source, "baseline résumé")
    digest = _sha(data)
    lock = workspace / ".resume-lifecycle.lock"
    with exclusive_file_lock(lock, workspace=workspace):
        registry = _load_registry(workspace)
        try:
            materials = json.loads(
                (workspace / "materials/index.json").read_text(encoding="utf-8")
            )["materials"]
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ResumeLifecycleError("E_BASELINE_MATERIAL: material index is invalid") from exc
        match = next(
            (
                item
                for item in materials
                if isinstance(item, dict)
                and item.get("path") == str(resolved)
                and item.get("sha256") == digest
                and item.get("parse_status") in {"indexed", "ready"}
            ),
            None,
        )
        if match is None:
            raise ResumeLifecycleError(
                "E_BASELINE_MATERIAL: baseline must match a verified registered material"
            )
        for record in registry["resumes"]:
            if record["kind"] == "baseline_resume" and record["content_sha256"] == digest:
                return dict(record)
        record = {
            "resume_id": "resume-" + uuid.uuid4().hex,
            "kind": "baseline_resume",
            "material_id": match["material_id"],
            "source_path": str(resolved),
            "content_sha256": digest,
            "registered_at": timestamp,
        }
        return _append(workspace, registry, record)


def register_tailored_draft(
    root: Path,
    target_id: str,
    artifact: Path,
    manifest: Path,
    *,
    now: str | None = None,
) -> dict[str, object]:
    timestamp = _now(now)
    workspace = locate_workspace(root)
    _target(workspace, target_id)
    artifact_data, artifact_path = _stable_bytes(artifact, "tailored résumé")
    manifest_data, manifest_path = _stable_bytes(manifest, "tailored manifest")
    lock = workspace / ".resume-lifecycle.lock"
    with exclusive_file_lock(lock, workspace=workspace):
        _target(workspace, target_id)
        registry = _load_registry(workspace)
        record = {
            "resume_id": "resume-" + uuid.uuid4().hex,
            "kind": "tailored_draft",
            "target_id": target_id,
            "artifact_path": str(artifact_path),
            "manifest_path": str(manifest_path),
            "artifact_sha256": _sha(artifact_data),
            "manifest_sha256": _sha(manifest_data),
            "registered_at": timestamp,
        }
        return _append(workspace, registry, record)


def promote_submitted(
    root: Path,
    target_id: str,
    draft_id: str,
    *,
    explicit_submission: bool,
    now: str | None = None,
) -> dict[str, object]:
    if explicit_submission is not True:
        raise ResumeLifecycleError(
            "E_SUBMISSION_CONFIRMATION: explicit completed-submission confirmation is required"
        )
    timestamp = _now(now)
    workspace = locate_workspace(root)
    target = _target(workspace, target_id)
    lock = workspace / ".resume-lifecycle.lock"
    with exclusive_file_lock(lock, workspace=workspace):
        target = _target(workspace, target_id)
        registry = _load_registry(workspace)
        drafts = [
            item
            for item in registry["resumes"]
            if item["resume_id"] == draft_id
            and item["kind"] == "tailored_draft"
            and item["target_id"] == target_id
        ]
        if len(drafts) != 1:
            raise ResumeLifecycleError("E_SUBMISSION_DRAFT: target-owned draft is missing")
        draft = drafts[0]
        for record in registry["resumes"]:
            if record["kind"] == "submitted_resume" and record["source_resume_id"] == draft_id:
                return dict(record)
        artifact_data, artifact_path = _stable_bytes(Path(draft["artifact_path"]), "draft artifact")
        manifest_data, manifest_path = _stable_bytes(Path(draft["manifest_path"]), "draft manifest")
        if (
            str(artifact_path) != draft["artifact_path"]
            or str(manifest_path) != draft["manifest_path"]
            or _sha(artifact_data) != draft["artifact_sha256"]
            or _sha(manifest_data) != draft["manifest_sha256"]
        ):
            raise ResumeLifecycleError("E_SUBMISSION_HASH: draft or manifest changed")

        parent = target / "submitted-materials"
        parent.mkdir(exist_ok=True)
        try:
            ensure_workspace_directory(
                workspace, parent, label="submitted résumé directory"
            )
        except ValueError as exc:
            raise ResumeLifecycleError(f"E_SUBMISSION_PATH: {exc}") from exc
        final = parent / f"submitted-{draft_id}"
        if final.exists():
            raise ResumeLifecycleError("E_SUBMISSION_CONFLICT: snapshot directory already exists")
        stage = Path(tempfile.mkdtemp(prefix=".resume-stage-", dir=parent))
        published = False
        try:
            artifact_name = "resume" + artifact_path.suffix.lower()
            (stage / artifact_name).write_bytes(artifact_data)
            (stage / "manifest.json").write_bytes(manifest_data)
            os.replace(stage, final)
            published = True
            record = {
                "resume_id": "resume-" + uuid.uuid4().hex,
                "kind": "submitted_resume",
                "target_id": target_id,
                "source_resume_id": draft_id,
                "snapshot_path": str((final / artifact_name).resolve()),
                "manifest_snapshot_path": str((final / "manifest.json").resolve()),
                "artifact_sha256": draft["artifact_sha256"],
                "manifest_sha256": draft["manifest_sha256"],
                "registered_at": timestamp,
            }
            try:
                return _append(workspace, registry, record)
            except BaseException:
                shutil.rmtree(final, ignore_errors=True)
                published = False
                raise
        finally:
            if not published and stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
