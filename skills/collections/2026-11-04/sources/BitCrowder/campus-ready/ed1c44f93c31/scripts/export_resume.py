#!/usr/bin/env python3
"""Create claim-gated, versioned resume delivery files without external services."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
import hmac
import html
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from typing import Any, Iterator
import uuid
import zipfile

if __package__:
    from .artifact_schema import validate_artifact
    from .validate_claims import CLAIM_PATTERN, parse_claim_markers, validate_document
    from .validate_workspace import validate_workspace
    from .workspace_state import (
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
        workspace_directory_fd,
        workspace_state_lock,
    )
else:
    from artifact_schema import validate_artifact
    from validate_claims import CLAIM_PATTERN, parse_claim_markers, validate_document
    from validate_workspace import validate_workspace
    from workspace_state import (
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
        workspace_directory_fd,
        workspace_state_lock,
    )


SUBMITTED_TYPES = {"submitted_resume", "submitted_cv"}
UNRESOLVED_PATTERN = re.compile(
    r"待补充|待确认|待核实|缺少证据|尚未覆盖|\b(?:TODO|TBD)\b|"
    r"\[\s*status\s*:\s*(?:pending|draft|missing_evidence)\s*\]",
    re.IGNORECASE,
)
AUDIT_PREFIX = "<!-- campus-ready-resume-audit: "
AUDIT_FIELDS = {"schema_version", "company", "role", "date", "target_id", "status"}
TERMINAL_AUDIT_STATUS = "fact_validated"
LOCK_ORDER = "workspace_state_lock -> resume_export_lock -> manifest_lock"
VERSION_DIRECTORY_PATTERN = re.compile(r"^(.+)-v([1-9][0-9]*)$")
REGISTRY_NAME = ".publications.json"
QUARANTINE_NAME = ".quarantine"
PUBLICATION_KEY_NAME = ".resume-publication.key"
REGISTRY_HEAD_NAME = ".resume-publication-head.json"
RECOVERY_DIRECTORY_NAME = ".resume-publication-recovery"
ZERO_HASH = "0" * 64
MANIFEST_FIELDS = {
    "schema_version",
    "target_id",
    "version",
    "version_directory",
    "created_at",
    "content_status",
    "fact_status",
    "layout_status",
    "file_status",
    "user_confirmation",
    "capability_status",
    "missing_capabilities",
    "claim_ids",
    "submitted_material_id",
    "publication_id",
    "audit_markdown",
    "user_markdown",
    "print_html",
    "artifacts",
}
PUBLICATION_FIELDS = {
    "sequence",
    "workspace_id",
    "target_id",
    "version",
    "version_directory_name",
    "publication_id",
    "state",
    "base_hashes",
    "previous_hash",
    "record_hash",
}
BASE_HASH_FIELDS = {"audit_markdown", "user_markdown", "print_html"}
REGISTRY_HEAD_FIELDS = {
    "schema_version",
    "workspace_id",
    "event_count",
    "latest_event_hash",
    "registry_sha256",
    "signature",
}
RECOVERY_MARKER_FIELDS = {
    "schema_version",
    "workspace_id",
    "publication_id",
    "target_id",
    "version",
    "version_directory_name",
    "base_hashes",
    "required_action",
    "signature",
}


class ResumeExportError(RuntimeError):
    """Raised when a resume cannot safely enter the delivery pipeline."""


class ResumeDeliveryError(ResumeExportError):
    """Raised when validated content cannot be published as a complete version."""


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for key, value in pairs:
        if key in payload:
            raise ValueError(f"duplicate JSON field '{key}'")
        payload[key] = value
    return payload


def _parse_audit_envelope(document_text: str) -> tuple[dict[str, Any], str]:
    if not document_text.startswith(AUDIT_PREFIX):
        raise ResumeExportError("audit metadata envelope must be the first line")
    newline = document_text.find("\n")
    first_line = document_text if newline < 0 else document_text[:newline]
    if not first_line.endswith(" -->"):
        raise ResumeExportError("audit metadata envelope is malformed")
    encoded = first_line[len(AUDIT_PREFIX) : -4]
    try:
        payload = json.loads(encoded, object_pairs_hook=_strict_object)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ResumeExportError(f"audit metadata JSON is invalid: {exc}") from exc
    if not isinstance(payload, dict) or set(payload) != AUDIT_FIELDS:
        raise ResumeExportError("audit metadata fields must be exact")
    if type(payload.get("schema_version")) is not int or payload["schema_version"] != 1:
        raise ResumeExportError("audit metadata schema_version must be integer 1")
    for field in ("company", "role", "target_id", "status"):
        if not isinstance(payload.get(field), str) or not payload[field]:
            raise ResumeExportError(f"audit metadata {field} must be a non-empty string")
    if not isinstance(payload.get("date"), str) or not re.fullmatch(r"[0-9]{8}", payload["date"]):
        raise ResumeExportError("audit metadata date must be YYYYMMDD")
    if payload["status"] != TERMINAL_AUDIT_STATUS:
        raise ResumeExportError("audit metadata status is not terminal fact_validated")
    body = "" if newline < 0 else document_text[newline + 1 :]
    if re.search(r"campus-ready-resume-audit", body, re.IGNORECASE):
        raise ResumeExportError("duplicate audit metadata envelope")
    return payload, body


def _path_is_symlink(path: Path) -> bool:
    try:
        return path.is_symlink()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot inspect path for symlink: {path}: {exc}") from exc


def _assert_direct_child(parent: Path, child: Path, label: str) -> None:
    try:
        if _path_is_symlink(parent) or _path_is_symlink(child):
            raise ResumeExportError(f"{label} cannot be a symlink")
        parent_real = parent.resolve(strict=True)
        child_real = child.resolve(strict=True)
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot resolve {label}: {exc}") from exc
    if child_real.parent != parent_real:
        raise ResumeExportError(f"{label} must be a direct confined child")


def _require_internal_directory(
    workspace: Path, directory: Path, label: str, *, create: bool = False
) -> Path:
    try:
        return ensure_workspace_directory(
            workspace, directory, label=label, create=create
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"unsafe {label}: {exc}") from exc


def _require_workspace_boundaries(workspace: Path) -> None:
    for relative, label in (
        ("candidate", "candidate directory"),
        ("materials", "materials directory"),
        ("targets", "targets directory"),
        ("outputs", "outputs directory"),
        ("outputs/resumes", "resume outputs directory"),
    ):
        _require_internal_directory(workspace, workspace / relative, label)


def _safe_output_root(workspace: Path) -> Path:
    outputs = workspace / "outputs"
    resumes = outputs / "resumes"
    try:
        _require_internal_directory(workspace, workspace, "workspace root")
        _require_internal_directory(workspace, outputs, "outputs directory")
        _require_internal_directory(workspace, resumes, "resume outputs directory")
        workspace_real = workspace.resolve(strict=True)
        outputs_real = outputs.resolve(strict=True)
        resumes_real = resumes.resolve(strict=True)
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot resolve workspace output path: {exc}") from exc
    if outputs_real.parent != workspace_real or resumes_real.parent != outputs_real:
        raise ResumeExportError("resume output path escapes the workspace")
    if not resumes.is_dir():
        raise ResumeExportError("resume output path must be a directory")
    return resumes


def _read_stable_bytes(path: Path) -> tuple[bytes, dict[str, Any]]:
    descriptor: int | None = None
    try:
        path_before = os.lstat(path)
        if stat.S_ISLNK(path_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise ResumeExportError(
                f"safety input must be a regular non-symlink file: {path}"
            )
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ResumeExportError(f"safety input must be a regular file: {path}")
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        data = b"".join(chunks)
        after = os.fstat(descriptor)
        path_after = os.lstat(path)
        final = os.fstat(descriptor)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot read safety input '{path}': {exc}") from exc
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
    before_key = (
        before.st_dev,
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
        before.st_ctime_ns,
    )
    after_key = (
        after.st_dev,
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
        after.st_ctime_ns,
    )
    final_key = (
        final.st_dev,
        final.st_ino,
        final.st_size,
        final.st_mtime_ns,
        final.st_ctime_ns,
    )
    path_before_key = (
        path_before.st_dev,
        path_before.st_ino,
        path_before.st_size,
        path_before.st_mtime_ns,
        path_before.st_ctime_ns,
    )
    path_after_key = (
        path_after.st_dev,
        path_after.st_ino,
        path_after.st_size,
        path_after.st_mtime_ns,
        path_after.st_ctime_ns,
    )
    if before_key != after_key or after_key != final_key or len(data) != after.st_size:
        raise ResumeExportError(f"safety input changed while being read: {path}")
    if (
        stat.S_ISLNK(path_after.st_mode)
        or not stat.S_ISREG(path_after.st_mode)
        or path_before_key != before_key
        or path_after_key != final_key
    ):
        raise ResumeExportError(f"safety input path identity changed: {path}")
    return data, {
        "stat": after_key,
        "mode": stat.S_IMODE(after.st_mode),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _file_identity(path: Path) -> dict[str, Any]:
    return _read_stable_bytes(path)[1]


def _canonical_json(payload: Any) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _record_hash(record: dict[str, Any], key: bytes | None = None) -> str:
    unsigned = {key: value for key, value in record.items() if key != "record_hash"}
    encoded = _canonical_json(unsigned)
    if key is None:
        return hashlib.sha256(encoded).hexdigest()
    return hmac.new(key, encoded, hashlib.sha256).hexdigest()


def _publication_key(
    workspace: Path, *, create: bool
) -> tuple[bytes, dict[str, Any], int]:
    """Read or create the workspace-private registry authentication key."""

    path = workspace / PUBLICATION_KEY_NAME
    if create:
        with workspace_directory_fd(workspace, workspace, label="workspace root") as root_fd:
            if _relative_path_missing(root_fd, PUBLICATION_KEY_NAME):
                try:
                    key = os.urandom(32)
                    _atomic_bytes_write_at(root_fd, PUBLICATION_KEY_NAME, key)
                    os.fsync(root_fd)
                except (OSError, RuntimeError, ValueError):
                    # Atomic writer removes its partial temporary file; a canonical
                    # key is never installed until all bytes and metadata are durable.
                    raise
    try:
        key, identity = _read_stable_bytes(path)
    except ResumeExportError as exc:
        raise ResumeExportError("publication authentication key is missing or unsafe") from exc
    if len(key) != 32 or identity["mode"] != 0o600:
        raise ResumeExportError("publication authentication key is invalid or exposed")
    return key, identity, identity["mode"]


def _workspace_id(workspace: Path) -> str:
    data, _ = _read_stable_bytes(workspace / "workspace.json")
    state = _object_from_bytes(data, "workspace state")
    workspace_id = state.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id:
        raise ResumeExportError("workspace identity is invalid")
    return workspace_id


def _validate_publication_registry(
    payload: dict[str, Any], key: bytes
) -> list[dict[str, Any]]:
    if (
        set(payload) != {"schema_version", "records"}
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != 1
        or not isinstance(payload.get("records"), list)
    ):
        raise ResumeExportError("publication registry schema is invalid")
    publication_identity: dict[str, tuple[Any, ...]] = {}
    version_owners: dict[tuple[str, str], str] = {}
    latest_states: dict[str, str] = {}
    previous = ZERO_HASH
    validated: list[dict[str, Any]] = []
    for expected_sequence, record in enumerate(payload["records"], start=1):
        if not isinstance(record, dict) or set(record) != PUBLICATION_FIELDS:
            raise ResumeExportError("publication registry record schema is invalid")
        if (
            type(record.get("sequence")) is not int
            or record["sequence"] != expected_sequence
            or any(
                not isinstance(record.get(field), str) or not record[field]
                for field in (
                    "workspace_id",
                    "target_id",
                    "version",
                    "version_directory_name",
                    "publication_id",
                    "state",
                    "previous_hash",
                    "record_hash",
                )
            )
            or not re.fullmatch(r"v[1-9][0-9]*", record["version"])
            or record["state"] not in {"pending", "committed", "aborted"}
            or not re.fullmatch(r"[0-9a-f]{64}", record["previous_hash"])
            or not re.fullmatch(r"[0-9a-f]{64}", record["record_hash"])
            or not isinstance(record.get("base_hashes"), dict)
            or set(record["base_hashes"]) != BASE_HASH_FIELDS
            or any(
                not isinstance(value, str)
                or not re.fullmatch(r"[0-9a-f]{64}", value)
                for value in record["base_hashes"].values()
            )
        ):
            raise ResumeExportError("publication registry record is invalid")
        version_key = (record["target_id"], record["version"])
        identity = (
            record["workspace_id"],
            record["target_id"],
            record["version"],
            record["version_directory_name"],
            record["base_hashes"],
        )
        prior_identity = publication_identity.get(record["publication_id"])
        owner = version_owners.get(version_key)
        prior_state = latest_states.get(record["publication_id"])
        if prior_identity is not None and prior_identity != identity:
            raise ResumeExportError("publication registry identity changed across events")
        if owner is not None and owner != record["publication_id"]:
            raise ResumeExportError("publication registry version has multiple owners")
        valid_transition = (
            (prior_state is None and record["state"] in {"pending", "aborted"})
            or (prior_state == "pending" and record["state"] in {"committed", "aborted"})
            or (prior_state == "committed" and record["state"] == "aborted")
        )
        if not valid_transition:
            raise ResumeExportError("publication registry state transition is invalid")
        if record["previous_hash"] != previous or not hmac.compare_digest(
            record["record_hash"], _record_hash(record, key)
        ):
            raise ResumeExportError("publication registry hash chain is broken")
        publication_identity[record["publication_id"]] = identity
        version_owners[version_key] = record["publication_id"]
        latest_states[record["publication_id"]] = record["state"]
        previous = record["record_hash"]
        validated.append(record)
    return validated


def _atomic_bytes_write(path: Path, data: bytes) -> None:
    parent_descriptor: int | None = None
    temporary_name: str | None = None
    try:
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        parent_descriptor = os.open(path.parent, flags)
        _atomic_bytes_write_at(parent_descriptor, path.name, data)
        os.close(parent_descriptor)
        parent_descriptor = None
    finally:
        if parent_descriptor is not None:
            os.close(parent_descriptor)


def _atomic_bytes_write_at(parent_descriptor: int, name: str, data: bytes) -> None:
    temporary_name = f".{name}.{uuid.uuid4().hex}.tmp"
    try:
        file_descriptor = os.open(
            temporary_name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=parent_descriptor,
        )
        try:
            view = memoryview(data)
            while view:
                written = os.write(file_descriptor, view)
                if written <= 0:
                    raise OSError("atomic write made no forward progress")
                view = view[written:]
            os.fsync(file_descriptor)
        finally:
            os.close(file_descriptor)
        os.replace(
            temporary_name,
            name,
            src_dir_fd=parent_descriptor,
            dst_dir_fd=parent_descriptor,
        )
        os.fsync(parent_descriptor)
        temporary_name = None
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name, dir_fd=parent_descriptor)
            except OSError:
                pass


def _read_stable_bytes_at(parent_descriptor: int, name: str) -> tuple[bytes, dict[str, Any]]:
    descriptor: int | None = None
    try:
        path_before = os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
        if stat.S_ISLNK(path_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise ResumeExportError(f"relative safety input is not regular: {name}")
        descriptor = os.open(
            name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=parent_descriptor,
        )
        before = os.fstat(descriptor)
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        data = b"".join(chunks)
        after = os.fstat(descriptor)
        path_after = os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
        final = os.fstat(descriptor)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot read relative safety input '{name}': {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    keys = [
        (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
        for item in (path_before, before, after, path_after, final)
    ]
    if len(set(keys)) != 1 or len(data) != before.st_size:
        raise ResumeExportError(f"relative safety input changed: {name}")
    return data, {"stat": keys[0], "sha256": hashlib.sha256(data).hexdigest()}


def _read_publication_registry(
    resumes: Path,
    key: bytes,
    *,
    allow_missing: bool,
    directory_fd: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    path = resumes / REGISTRY_NAME
    try:
        data, identity = (
            _read_stable_bytes_at(directory_fd, REGISTRY_NAME)
            if directory_fd is not None
            else _read_stable_bytes(path)
        )
    except ResumeExportError:
        if allow_missing:
            try:
                missing = (
                    not path.exists() and not _path_is_symlink(path)
                    if directory_fd is None
                    else _relative_path_missing(directory_fd, REGISTRY_NAME)
                )
                if missing:
                    payload = {"schema_version": 1, "records": []}
                    return payload, None
            except (OSError, RuntimeError, ValueError):
                pass
        raise ResumeExportError("publication registry is missing or unreadable")
    payload = _object_from_bytes(data, "publication registry")
    _validate_publication_registry(payload, key)
    return payload, identity


def _relative_path_missing(parent_descriptor: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
    except FileNotFoundError:
        return True
    return False


def _registry_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def _head_signature(head: dict[str, Any], key: bytes) -> str:
    unsigned = {field: value for field, value in head.items() if field != "signature"}
    return hmac.new(key, _canonical_json(unsigned), hashlib.sha256).hexdigest()


def _head_payload(
    workspace_id: str, registry: dict[str, Any], registry_data: bytes, key: bytes
) -> dict[str, Any]:
    records = registry["records"]
    head: dict[str, Any] = {
        "schema_version": 1,
        "workspace_id": workspace_id,
        "event_count": len(records),
        "latest_event_hash": records[-1]["record_hash"] if records else ZERO_HASH,
        # Pin the strict parsed snapshot, not incidental whitespace. The schema
        # parser has already rejected duplicate/unknown fields and bad types.
        "registry_sha256": hashlib.sha256(_canonical_json(registry)).hexdigest(),
    }
    head["signature"] = _head_signature(head, key)
    return head


def _read_registry_head(workspace: Path, key: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    path = workspace / REGISTRY_HEAD_NAME
    try:
        data, identity = _read_stable_bytes(path)
    except ResumeExportError as exc:
        raise ResumeExportError("publication registry head is missing or unsafe") from exc
    head = _object_from_bytes(data, "publication registry head")
    if (
        set(head) != REGISTRY_HEAD_FIELDS
        or type(head.get("schema_version")) is not int
        or head["schema_version"] != 1
        or not isinstance(head.get("workspace_id"), str)
        or type(head.get("event_count")) is not int
        or head["event_count"] < 0
        or any(
            not isinstance(head.get(field), str)
            or not re.fullmatch(r"[0-9a-f]{64}", head[field])
            for field in ("latest_event_hash", "registry_sha256", "signature")
        )
        or identity["mode"] != 0o600
        or not hmac.compare_digest(head["signature"], _head_signature(head, key))
    ):
        raise ResumeExportError("publication registry head schema or signature is invalid")
    return head, identity


def _write_registry_head(
    workspace: Path,
    workspace_id: str,
    registry: dict[str, Any],
    registry_data: bytes,
    key: bytes,
) -> dict[str, Any]:
    head = _head_payload(workspace_id, registry, registry_data, key)
    with workspace_directory_fd(workspace, workspace, label="workspace root") as root_fd:
        _atomic_bytes_write_at(
            root_fd,
            REGISTRY_HEAD_NAME,
            json.dumps(head, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
        )
    published, _ = _read_registry_head(workspace, key)
    if published != head:
        raise ResumeDeliveryError("publication registry head verification failed")
    return head


def _recovery_signature(marker: dict[str, Any], key: bytes) -> str:
    unsigned = {field: value for field, value in marker.items() if field != "signature"}
    return hmac.new(key, _canonical_json(unsigned), hashlib.sha256).hexdigest()


def _recovery_directory(workspace: Path, *, create: bool) -> Path:
    directory = workspace / RECOVERY_DIRECTORY_NAME
    if create:
        with workspace_directory_fd(workspace, workspace, label="workspace root") as root_fd:
            try:
                os.mkdir(RECOVERY_DIRECTORY_NAME, 0o700, dir_fd=root_fd)
                os.fsync(root_fd)
            except FileExistsError:
                pass
    return _require_internal_directory(
        workspace, directory, "publication recovery directory"
    )


def _marker_payload(
    workspace_id: str, event: dict[str, Any], key: bytes
) -> dict[str, Any]:
    marker: dict[str, Any] = {
        "schema_version": 1,
        "workspace_id": workspace_id,
        "publication_id": event["publication_id"],
        "target_id": event["target_id"],
        "version": event["version"],
        "version_directory_name": event["version_directory_name"],
        "base_hashes": dict(event["base_hashes"]),
        "required_action": "abort_and_quarantine",
    }
    marker["signature"] = _recovery_signature(marker, key)
    return marker


def _write_recovery_marker(
    workspace: Path, workspace_id: str, event: dict[str, Any]
) -> Path:
    key, _, _ = _publication_key(workspace, create=False)
    marker = _marker_payload(workspace_id, event, key)
    directory = _recovery_directory(workspace, create=True)
    name = f"{event['publication_id']}.json"
    with workspace_directory_fd(
        workspace, directory, label="publication recovery directory"
    ) as directory_fd:
        _atomic_bytes_write_at(
            directory_fd,
            name,
            json.dumps(marker, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
        )
    return directory / name


def _read_recovery_markers(
    workspace: Path, workspace_id: str, key: bytes
) -> list[tuple[str, dict[str, Any]]]:
    directory = workspace / RECOVERY_DIRECTORY_NAME
    try:
        if not directory.exists() and not _path_is_symlink(directory):
            return []
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot inspect publication recovery state: {exc}") from exc
    directory = _recovery_directory(workspace, create=False)
    markers: list[tuple[str, dict[str, Any]]] = []
    with workspace_directory_fd(
        workspace, directory, label="publication recovery directory"
    ) as directory_fd:
        for name in sorted(os.listdir(directory_fd)):
            if not re.fullmatch(r"publication-[0-9a-f]{32}\.json", name):
                raise ResumeExportError("publication recovery directory has an unknown entry")
            data, _ = _read_stable_bytes_at(directory_fd, name)
            marker = _object_from_bytes(data, "publication recovery marker")
            if (
                set(marker) != RECOVERY_MARKER_FIELDS
                or type(marker.get("schema_version")) is not int
                or marker["schema_version"] != 1
                or marker.get("workspace_id") != workspace_id
                or marker.get("required_action") != "abort_and_quarantine"
                or not isinstance(marker.get("publication_id"), str)
                or name != f"{marker['publication_id']}.json"
                or not isinstance(marker.get("target_id"), str)
                or not re.fullmatch(r"v[1-9][0-9]*", marker.get("version", ""))
                or marker.get("version_directory_name")
                != f"{marker.get('target_id')}-{marker.get('version')}"
                or not isinstance(marker.get("base_hashes"), dict)
                or set(marker["base_hashes"]) != BASE_HASH_FIELDS
                or any(
                    not isinstance(value, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", value)
                    for value in marker["base_hashes"].values()
                )
                or not isinstance(marker.get("signature"), str)
                or not hmac.compare_digest(
                    marker["signature"], _recovery_signature(marker, key)
                )
            ):
                raise ResumeExportError("publication recovery marker is invalid")
            markers.append((name, marker))
    return markers


def _clear_recovery_marker(workspace: Path, name: str) -> None:
    directory = _recovery_directory(workspace, create=False)
    with workspace_directory_fd(
        workspace, directory, label="publication recovery directory"
    ) as directory_fd:
        os.unlink(name, dir_fd=directory_fd)
        os.fsync(directory_fd)


def _read_pinned_registry(
    workspace: Path,
    resumes: Path,
    outputs_fd: int,
    expected_outputs_identity: tuple[int, int],
    workspace_id: str,
    key: bytes,
    *,
    advance_head: bool = True,
    preview_one_ahead: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any], dict[str, Any]]:
    _assert_registry_outputs(workspace, resumes, outputs_fd, expected_outputs_identity)
    registry, registry_identity = _read_publication_registry(
        resumes, key, allow_missing=True, directory_fd=outputs_fd
    )
    registry_data = _registry_bytes(registry)
    actual_registry_data = registry_data
    if registry_identity is not None:
        actual_registry_data, confirmed = _read_stable_bytes_at(outputs_fd, REGISTRY_NAME)
        if confirmed != registry_identity:
            raise ResumeDeliveryError("publication registry changed during pinned read")
    head_path = workspace / REGISTRY_HEAD_NAME
    try:
        head_missing = not head_path.exists() and not _path_is_symlink(head_path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot inspect publication registry head: {exc}") from exc
    if head_missing:
        if registry["records"]:
            raise ResumeExportError(
                "nonempty publication registry cannot bootstrap without protected head"
            )
        if not advance_head:
            raise ResumeExportError(
                "read-only publication registry access cannot bootstrap a protected head"
            )
        head = _write_registry_head(
            workspace, workspace_id, registry, actual_registry_data, key
        )
        _, head_identity = _read_registry_head(workspace, key)
        return registry, registry_identity, head, head_identity

    head, head_identity = _read_registry_head(workspace, key)
    if head["workspace_id"] != workspace_id:
        raise ResumeExportError("publication registry head workspace identity mismatch")
    records = registry["records"]
    count = len(records)
    if count < head["event_count"]:
        raise ResumeExportError("publication registry rollback is shorter than pinned head")
    if count > head["event_count"] + 1:
        raise ResumeExportError("publication registry generation is ahead of protected head")
    if count == head["event_count"]:
        latest = records[-1]["record_hash"] if records else ZERO_HASH
        if (
            latest != head["latest_event_hash"]
            or hashlib.sha256(_canonical_json(registry)).hexdigest()
            != head["registry_sha256"]
        ):
            raise ResumeExportError("publication registry snapshot does not match pinned head")
    else:
        prefix = {"schema_version": 1, "records": records[:-1]}
        new_event = records[-1]
        if (
            hashlib.sha256(_canonical_json(prefix)).hexdigest()
            != head["registry_sha256"]
            or new_event["previous_hash"] != head["latest_event_hash"]
        ):
            raise ResumeExportError(
                "publication registry one-event recovery does not match pinned prefix"
            )
        if not advance_head and not preview_one_ahead:
            raise ResumeExportError(
                "publication registry has an uncommitted protected-head advance"
            )
        if advance_head:
            head = _write_registry_head(
                workspace, workspace_id, registry, actual_registry_data, key
            )
            _, head_identity = _read_registry_head(workspace, key)
    _assert_registry_outputs(workspace, resumes, outputs_fd, expected_outputs_identity)
    return registry, registry_identity, head, head_identity


def _assert_registry_outputs(
    workspace: Path,
    resumes: Path,
    outputs_fd: int,
    expected_identity: tuple[int, int],
) -> None:
    opened = os.fstat(outputs_fd)
    if not stat.S_ISDIR(opened.st_mode) or (
        opened.st_dev,
        opened.st_ino,
    ) != expected_identity:
        raise ResumeDeliveryError("retained resume outputs identity changed")
    _assert_directory_identity(
        workspace,
        resumes,
        expected_identity,
        "canonical resume outputs for registry",
    )


def _append_publication(
    workspace: Path,
    resumes: Path,
    manifest: dict[str, Any],
    base_hashes: dict[str, str],
    expected_workspace_id: str,
    expected_workspace_identity: dict[str, Any],
    expected_outputs_identity: tuple[int, int],
    outputs_fd: int,
    state: str,
) -> dict[str, Any]:
    if state not in {"pending", "committed", "aborted"}:
        raise ResumeDeliveryError("publication event state is invalid")
    _assert_registry_outputs(
        workspace, resumes, outputs_fd, expected_outputs_identity
    )
    key, key_identity, key_mode = _publication_key(workspace, create=True)
    registry, previous_identity, _, head_identity = _read_pinned_registry(
        workspace,
        resumes,
        outputs_fd,
        expected_outputs_identity,
        expected_workspace_id,
        key,
    )
    if previous_identity is not None:
        _, confirmed_identity = _read_stable_bytes_at(
            outputs_fd, REGISTRY_NAME
        )
        if confirmed_identity != previous_identity:
            raise ResumeDeliveryError("publication registry changed before append")
    records = _validate_publication_registry(registry, key)
    workspace_id = _workspace_id(workspace)
    if (
        workspace_id != expected_workspace_id
        or _file_identity(workspace / "workspace.json")
        != expected_workspace_identity
    ):
        raise ResumeDeliveryError("workspace identity changed before registry append")
    record: dict[str, Any] = {
        "sequence": len(records) + 1,
        "workspace_id": workspace_id,
        "target_id": manifest["target_id"],
        "version": manifest["version"],
        "version_directory_name": Path(manifest["version_directory"]).name,
        "publication_id": manifest["publication_id"],
        "state": state,
        "base_hashes": dict(base_hashes),
        "previous_hash": records[-1]["record_hash"] if records else ZERO_HASH,
    }
    record["record_hash"] = _record_hash(record, key)
    updated = {"schema_version": 1, "records": records + [record]}
    try:
        if previous_identity is not None and _read_stable_bytes_at(
            outputs_fd, REGISTRY_NAME
        )[1] != previous_identity:
            raise ResumeDeliveryError("publication registry changed before append")
        if _read_registry_head(workspace, key)[1] != head_identity:
            raise ResumeDeliveryError("publication registry head changed before append")
        _assert_directory_identity(
            workspace,
            resumes,
            expected_outputs_identity,
            "resume outputs before registry commit",
        )
        _assert_registry_outputs(
            workspace, resumes, outputs_fd, expected_outputs_identity
        )
        _atomic_bytes_write_at(
            outputs_fd,
            REGISTRY_NAME,
            json.dumps(updated, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
        )
        published, _ = _read_publication_registry(
            resumes, key, allow_missing=False, directory_fd=outputs_fd
        )
        if _read_registry_head(workspace, key)[1] != head_identity:
            raise ResumeDeliveryError(
                "publication registry head changed during registry commit"
            )
        _assert_directory_identity(
            workspace,
            resumes,
            expected_outputs_identity,
            "resume outputs after registry commit",
        )
        _assert_registry_outputs(
            workspace, resumes, outputs_fd, expected_outputs_identity
        )
        if published != updated:
            raise ResumeDeliveryError("publication registry append verification failed")
        if _publication_key(workspace, create=False) != (
            key,
            key_identity,
            key_mode,
        ):
            raise ResumeDeliveryError(
                "publication authentication key changed during registry commit"
            )
        if (
            _workspace_id(workspace) != expected_workspace_id
            or _file_identity(workspace / "workspace.json")
            != expected_workspace_identity
        ):
            raise ResumeDeliveryError(
                "workspace identity changed during registry commit"
            )
        _write_registry_head(
            workspace,
            expected_workspace_id,
            updated,
            _registry_bytes(updated),
            key,
        )
        if _publication_key(workspace, create=False) != (
            key,
            key_identity,
            key_mode,
        ):
            raise ResumeDeliveryError(
                "publication authentication key changed during head commit"
            )
        _assert_registry_outputs(
            workspace, resumes, outputs_fd, expected_outputs_identity
        )
    except (ResumeExportError, OSError, RuntimeError, ValueError) as exc:
        raise ResumeDeliveryError(
            f"publication registry append failed: {exc}"
        ) from exc
    return record


def _event_manifest(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "target_id": event["target_id"],
        "version": event["version"],
        "version_directory": event["version_directory_name"],
        "publication_id": event["publication_id"],
    }


def _reconcile_publications(
    workspace: Path,
    resumes: Path,
    outputs_fd: int,
    expected_outputs_identity: tuple[int, int],
    workspace_id: str,
    workspace_identity: dict[str, Any],
) -> list[dict[str, Any]]:
    """Terminate interrupted publication events and quarantine orphan versions."""

    _assert_registry_outputs(
        workspace, resumes, outputs_fd, expected_outputs_identity
    )
    key, _, _ = _publication_key(workspace, create=True)
    registry, _, _, _ = _read_pinned_registry(
        workspace,
        resumes,
        outputs_fd,
        expected_outputs_identity,
        workspace_id,
        key,
    )
    _quarantine_root(workspace, resumes)
    events = _validate_publication_registry(registry, key)
    latest: dict[str, dict[str, Any]] = {}
    for event in events:
        latest[event["publication_id"]] = event

    def canonical_info(name: str) -> os.stat_result | None:
        try:
            return os.stat(name, dir_fd=outputs_fd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def abort(event: dict[str, Any]) -> dict[str, Any]:
        appended = _append_publication(
            workspace,
            resumes,
            _event_manifest(event),
            event["base_hashes"],
            workspace_id,
            workspace_identity,
            expected_outputs_identity,
            outputs_fd,
            "aborted",
        )
        events.append(appended)
        latest[event["publication_id"]] = appended
        return appended

    def recover(name: str, marker: dict[str, Any]) -> None:
        event = latest.get(marker["publication_id"])
        if event is None:
            raise ResumeExportError("publication recovery marker has no registry event")
        expected = (
            event["workspace_id"],
            event["target_id"],
            event["version"],
            event["version_directory_name"],
            event["base_hashes"],
        )
        observed = (
            marker["workspace_id"],
            marker["target_id"],
            marker["version"],
            marker["version_directory_name"],
            marker["base_hashes"],
        )
        if observed != expected:
            raise ResumeExportError("publication recovery marker identity mismatch")
        abort_error: BaseException | None = None
        if event["state"] != "aborted":
            try:
                event = abort(event)
            except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                abort_error = error
        if canonical_info(event["version_directory_name"]) is not None:
            _quarantine_version_at(
                outputs_fd,
                event["version_directory_name"],
                reason="recovered failed publication transaction",
            )
        if abort_error is not None:
            raise ResumeDeliveryError(
                f"publication recovery quarantined canonical entry but abort failed: {abort_error}"
            ) from abort_error
        if latest[event["publication_id"]]["state"] != "aborted":
            raise ResumeDeliveryError("publication recovery did not reach aborted state")
        if canonical_info(event["version_directory_name"]) is not None:
            raise ResumeDeliveryError("publication recovery did not remove canonical entry")
        _clear_recovery_marker(workspace, name)

    # Protected markers are outside the replaceable output tree. They are consumed
    # before ordinary registry reconciliation so a failed committed publication can
    # never be authenticated merely because quarantine was interrupted.
    for marker_name, marker in _read_recovery_markers(workspace, workspace_id, key):
        recover(marker_name, marker)

    for event in list(latest.values()):
        info = canonical_info(event["version_directory_name"])
        if event["state"] == "pending":
            marker_path = _write_recovery_marker(workspace, workspace_id, event)
            recover(marker_path.name, _marker_payload(workspace_id, event, key))
        elif event["state"] == "committed" and info is None:
            marker_path = _write_recovery_marker(workspace, workspace_id, event)
            recover(marker_path.name, _marker_payload(workspace_id, event, key))

    by_version = {
        (event["target_id"], event["version"]): event
        for event in latest.values()
    }
    for name in os.listdir(outputs_fd):
        match = VERSION_DIRECTORY_PATTERN.fullmatch(name)
        if not match:
            continue
        target_id, number = match.groups()
        info = os.stat(name, dir_fd=outputs_fd, follow_symlinks=False)
        version = f"v{number}"
        event = by_version.get((target_id, version))
        unsafe = not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
        if event is not None and event["state"] == "committed" and not unsafe:
            continue
        if event is None:
            orphan = {
                "workspace_id": workspace_id,
                "target_id": target_id,
                "version": version,
                "version_directory_name": name,
                "publication_id": "publication-" + uuid.uuid4().hex,
                "base_hashes": {field: ZERO_HASH for field in BASE_HASH_FIELDS},
            }
            aborted = _append_publication(
                workspace,
                resumes,
                _event_manifest(orphan),
                orphan["base_hashes"],
                workspace_id,
                workspace_identity,
                expected_outputs_identity,
                outputs_fd,
                "aborted",
            )
            events.append(aborted)
            by_version[(target_id, version)] = aborted
        elif event["state"] != "aborted":
            marker_path = _write_recovery_marker(workspace, workspace_id, event)
            recover(marker_path.name, _marker_payload(workspace_id, event, key))
            continue
        _quarantine_version_at(
            outputs_fd, name, reason="reconciled orphan canonical version"
        )

    _assert_registry_outputs(
        workspace, resumes, outputs_fd, expected_outputs_identity
    )
    return events


def _publication_record(
    workspace: Path,
    resumes: Path,
    manifest: dict[str, Any],
    base_hashes: dict[str, str],
    expected_workspace_id: str,
    expected_workspace_identity: dict[str, Any],
    *,
    preview_one_ahead: bool = False,
) -> dict[str, Any]:
    key, key_identity, key_mode = _publication_key(workspace, create=False)
    with workspace_directory_fd(
        workspace, resumes, label="publication registry outputs"
    ) as outputs_fd:
        opened_outputs = os.fstat(outputs_fd)
        expected_outputs_identity = (
            opened_outputs.st_dev,
            opened_outputs.st_ino,
        )
        _assert_registry_outputs(
            workspace, resumes, outputs_fd, expected_outputs_identity
        )
        registry, _, _, head_identity = _read_pinned_registry(
            workspace,
            resumes,
            outputs_fd,
            expected_outputs_identity,
            expected_workspace_id,
            key,
            advance_head=False,
            preview_one_ahead=preview_one_ahead,
        )
        _assert_registry_outputs(
            workspace, resumes, outputs_fd, expected_outputs_identity
        )
        if _read_registry_head(workspace, key)[1] != head_identity:
            raise ResumeExportError("publication registry head changed during read")
    records = _validate_publication_registry(registry, key)
    workspace_id = _workspace_id(workspace)
    if (
        workspace_id != expected_workspace_id
        or _file_identity(workspace / "workspace.json")
        != expected_workspace_identity
    ):
        raise ResumeExportError("workspace provenance identity changed")
    if _publication_key(workspace, create=False) != (
        key,
        key_identity,
        key_mode,
    ):
        raise ResumeExportError("publication authentication key changed during read")
    matches = [
        record
        for record in records
        if record["target_id"] == manifest["target_id"]
        and record["version"] == manifest["version"]
    ]
    if not matches:
        raise ResumeExportError("publication provenance is missing")
    record = matches[-1]
    if record["state"] != "committed":
        raise ResumeExportError("publication provenance is not latest committed")
    if (
        record["workspace_id"] != workspace_id
        or record["publication_id"] != manifest["publication_id"]
        or record["version_directory_name"]
        != Path(manifest["version_directory"]).name
        or record["base_hashes"] != base_hashes
    ):
        raise ResumeExportError("publication provenance identity or base hash mismatch")
    return record


def _quarantine_root(workspace: Path, resumes: Path) -> Path:
    quarantine = resumes / QUARANTINE_NAME
    _require_internal_directory(
        workspace, quarantine, "resume quarantine directory", create=True
    )
    return quarantine


def _write_quarantine_record(
    quarantine: Path,
    *,
    kind: str,
    canonical_path: Path,
    quarantined_path: Path,
    reason: str,
) -> Path:
    record_path = quarantine / f"{quarantined_path.name}.json"
    payload = {
        "schema_version": 1,
        "kind": kind,
        "canonical_path": str(canonical_path),
        "quarantined_path": str(quarantined_path),
        "reason": reason,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    _atomic_bytes_write(
        record_path,
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
    )
    return record_path


def _quarantine_entry(
    workspace: Path,
    resumes: Path,
    canonical: Path,
    *,
    kind: str,
    reason: str,
) -> tuple[Path, Path]:
    quarantine = _quarantine_root(workspace, resumes)
    _require_internal_directory(
        workspace, canonical.parent, f"canonical {kind} parent"
    )
    try:
        os.lstat(canonical)
    except OSError as exc:
        raise ResumeDeliveryError(
            f"canonical {kind} quarantine source is missing: {canonical}: {exc}"
        ) from exc
    destination = quarantine / f"{canonical.name}.{uuid.uuid4().hex}.{kind}"
    moved = False
    try:
        with workspace_directory_fd(
            workspace, canonical.parent, label=f"canonical {kind} parent"
        ) as source_fd, workspace_directory_fd(
            workspace, quarantine, label="resume quarantine directory"
        ) as quarantine_fd:
            os.replace(
                canonical.name,
                destination.name,
                src_dir_fd=source_fd,
                dst_dir_fd=quarantine_fd,
            )
        moved = True
        record = _write_quarantine_record(
            quarantine,
            kind=kind,
            canonical_path=canonical,
            quarantined_path=destination,
            reason=reason,
        )
    except (OSError, RuntimeError, ValueError, ResumeExportError) as exc:
        raise ResumeDeliveryError(
            f"failed to quarantine unsafe {kind} from {canonical}: {exc}; "
            f"quarantine_path={destination}; moved={moved}"
        ) from exc
    return destination, record


def _quarantine_named_at(
    outputs_fd: int, canonical_name: str, *, kind: str, reason: str
) -> tuple[str, str]:
    """Remove a canonical output entry using retained output descriptors."""

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    quarantine_fd = os.open(QUARANTINE_NAME, flags, dir_fd=outputs_fd)
    quarantined_name = f"{canonical_name}.{uuid.uuid4().hex}.{kind}"
    record_name = f"{quarantined_name}.json"
    try:
        os.replace(
            canonical_name,
            quarantined_name,
            src_dir_fd=outputs_fd,
            dst_dir_fd=quarantine_fd,
        )
        payload = json.dumps(
            {
                "schema_version": 1,
                "kind": kind,
                "canonical_path": canonical_name,
                "quarantined_path": f"{QUARANTINE_NAME}/{quarantined_name}",
                "reason": reason,
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8") + b"\n"
        descriptor = os.open(
            record_name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=quarantine_fd,
        )
        try:
            os.write(descriptor, payload)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        os.close(quarantine_fd)
    return f"{QUARANTINE_NAME}/{quarantined_name}", f"{QUARANTINE_NAME}/{record_name}"


def _quarantine_version_at(
    outputs_fd: int, version_name: str, *, reason: str
) -> tuple[str, str]:
    return _quarantine_named_at(
        outputs_fd, version_name, kind="version", reason=reason
    )


def _quarantine_artifact_at(
    version_fd: int, outputs_fd: int, artifact_name: str, *, reason: str
) -> tuple[str, str]:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    quarantine_fd: int | None = None
    quarantined_name = f"{artifact_name}.{uuid.uuid4().hex}.artifact"
    record_name = f"{quarantined_name}.json"
    try:
        quarantine_fd = os.open(QUARANTINE_NAME, flags, dir_fd=outputs_fd)
        os.replace(
            artifact_name,
            quarantined_name,
            src_dir_fd=version_fd,
            dst_dir_fd=quarantine_fd,
        )
        payload = {
            "schema_version": 1,
            "kind": "artifact",
            "canonical_path": artifact_name,
            "quarantined_path": f"{QUARANTINE_NAME}/{quarantined_name}",
            "reason": reason,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        _atomic_bytes_write_at(
            quarantine_fd,
            record_name,
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
        )
    finally:
        if quarantine_fd is not None:
            os.close(quarantine_fd)
    return f"{QUARANTINE_NAME}/{quarantined_name}", f"{QUARANTINE_NAME}/{record_name}"


def _object_from_bytes(data: bytes, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(
            data.decode("utf-8"), object_pairs_hook=_strict_object
        )
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ResumeExportError(f"cannot read {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ResumeExportError(f"{label} must contain an object")
    return payload


def _load_object(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object
        )
    except (OSError, UnicodeError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot read {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ResumeExportError(f"{label} must contain an object")
    return payload


def _preflight_claims(
    workspace: Path,
    document_text: str,
    claims_text: str | None = None,
    retracted_text: str | None = None,
) -> tuple[str, ...]:
    try:
        validation = validate_document(
            document_text,
            workspace / "candidate/claims.json",
            workspace / "candidate/retracted-claims.json",
            intended_use="resume",
            claims_text=claims_text,
            retracted_text=retracted_text,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ResumeExportError(f"claim validation failed: {exc}") from exc
    if validation.ok:
        return validation.referenced_ids

    reasons: list[str] = []
    if validation.blocked_ids:
        reasons.append("blocked=" + ",".join(validation.blocked_ids))
    if validation.unknown_ids:
        reasons.append("unknown=" + ",".join(validation.unknown_ids))
    if validation.disallowed_ids:
        reasons.append("resume_ineligible=" + ",".join(validation.disallowed_ids))
    if validation.malformed_markers:
        reasons.append("malformed claim markers=" + repr(validation.malformed_markers))
    if validation.missing_references:
        reasons.append("missing claim references")
    raise ResumeExportError("claim validation failed: " + "; ".join(reasons))


def _check_completion_state(document_text: str) -> None:
    match = UNRESOLVED_PATTERN.search(document_text)
    if match:
        raise ResumeExportError(
            f"unresolved completion state '{match.group(0)}' blocks resume export"
        )


def _preflight_workspace(
    workspace: Path, target_id: str, state: dict[str, Any] | None = None
) -> dict[str, Any]:
    if state is None:
        state = _load_object(workspace / "workspace.json", "workspace state")
    if type(state.get("schema_version")) is not int or state["schema_version"] != 2:
        raise ResumeExportError("workspace state must be V2 before export")
    errors = validate_workspace(workspace)
    if errors:
        raise ResumeExportError("workspace validation failed: " + "; ".join(errors))
    if state.get("current_target") != target_id:
        raise ResumeExportError(
            f"workspace current_target must equal export target_id '{target_id}'"
        )
    return state


def _target_directory(workspace: Path, target_id: str) -> Path:
    if (
        not isinstance(target_id, str)
        or not target_id
        or "/" in target_id
        or "\\" in target_id
        or target_id in {".", ".."}
    ):
        raise ResumeExportError("target_id must be a direct target directory name")
    targets = workspace / "targets"
    target = targets / target_id
    try:
        _require_internal_directory(workspace, targets, "targets directory")
        _require_internal_directory(workspace, target, "target directory")
        if target.resolve().parent != targets.resolve():
            raise ResumeExportError(
                f"target_id '{target_id}' does not exist as a direct target"
            )
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot resolve target_id '{target_id}': {exc}") from exc
    return target


def _target_metadata(
    workspace: Path,
    target_id: str,
    envelope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = _target_directory(workspace, target_id)
    if envelope is None:
        envelope = _load_object(target / "target.json", "target metadata")
    if (
        set(envelope) != {"schema_version", "target"}
        or type(envelope.get("schema_version")) is not int
        or envelope["schema_version"] != 1
    ):
        raise ResumeExportError("target metadata boundary requires the V1 target envelope")
    payload = envelope.get("target")
    errors = validate_artifact("target", payload)
    if errors:
        raise ResumeExportError("target metadata boundary failed: " + "; ".join(errors))
    if payload["id"] != target_id:
        raise ResumeExportError("target metadata boundary does not match target_id")
    return payload


def _check_audit_boundary(metadata: dict[str, Any], target: dict[str, Any]) -> None:
    expected = {
        "company": target["company"],
        "role": target["role"],
        "date": target["date"],
        "target_id": target["id"],
    }
    mismatches = [field for field, value in expected.items() if metadata[field] != value]
    if mismatches:
        raise ResumeExportError(
            "audit metadata target boundary mismatch: " + ",".join(mismatches)
        )


def _submitted_snapshot(
    workspace: Path,
    target: dict[str, Any],
    index: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if index is None:
        index = _load_object(workspace / "materials/index.json", "materials index")
    if index.get("schema_version") != 2 or not isinstance(index.get("materials"), list):
        raise ResumeExportError("materials index is not a readable V2 snapshot index")
    source_ids = target["source_material_ids"]
    by_id = {
        item.get("material_id"): item
        for item in index["materials"]
        if isinstance(item, dict) and isinstance(item.get("material_id"), str)
    }
    candidates = [
        by_id[material_id]
        for material_id in source_ids
        if material_id in by_id and by_id[material_id].get("type") in SUBMITTED_TYPES
    ]
    if not candidates:
        raise ResumeExportError(
            "target metadata needs a registered submitted resume snapshot relationship"
        )

    for material in candidates:
        if material.get("target_id") != target["id"]:
            continue
        raw_path = material.get("path")
        if not isinstance(raw_path, str) or not Path(raw_path).is_absolute():
            continue
        try:
            source_path = Path(raw_path)
            if _path_is_symlink(source_path):
                continue
            source = source_path.resolve(strict=True)
            source_data, source_identity = _read_stable_bytes(source)
        except (OSError, RuntimeError, ValueError, ResumeExportError):
            continue
        digest = material.get("sha256")
        size = material.get("size")
        try:
            verified = (
                isinstance(digest, str)
                and re.fullmatch(r"[0-9a-f]{64}", digest)
                and type(size) is int
                and len(source_data) == size
                and source_identity["sha256"] == digest
            )
        except OSError:
            verified = False
        if verified:
            return material, source_identity
    raise ResumeExportError(
        "submitted resume snapshot ownership is missing, unreadable, changed, or cross-target"
    )


def _safety_preflight(
    workspace: Path, audit_source: Path, target_id: str
) -> dict[str, Any]:
    _require_workspace_boundaries(workspace)
    core_paths = {
        "audit": audit_source,
        "workspace": workspace / "workspace.json",
        "claims": workspace / "candidate/claims.json",
        "retractions": workspace / "candidate/retracted-claims.json",
        "target": workspace / "targets" / target_id / "target.json",
        "materials": workspace / "materials/index.json",
    }
    try:
        snapshots = {
            name: _read_stable_bytes(path) for name, path in core_paths.items()
        }
        audit_text = snapshots["audit"][0].decode("utf-8")
        claims_text = snapshots["claims"][0].decode("utf-8")
        retracted_text = snapshots["retractions"][0].decode("utf-8")
    except UnicodeError as exc:
        raise ResumeExportError(f"safety input is not readable UTF-8: {exc}") from exc

    metadata, body = _parse_audit_envelope(audit_text)
    state = _object_from_bytes(snapshots["workspace"][0], "workspace state")
    target_envelope = _object_from_bytes(
        snapshots["target"][0], "target metadata"
    )
    materials_index = _object_from_bytes(
        snapshots["materials"][0], "materials index"
    )
    _preflight_workspace(workspace, target_id, state)
    _check_completion_state(body)
    target = _target_metadata(workspace, target_id, target_envelope)
    _check_audit_boundary(metadata, target)
    submitted, submitted_identity = _submitted_snapshot(
        workspace, target, materials_index
    )
    claim_ids = _preflight_claims(
        workspace, body, claims_text, retracted_text
    )

    identities = {name: snapshot[1] for name, snapshot in snapshots.items()}
    identities["submitted"] = submitted_identity
    return {
        "audit_text": audit_text,
        "body": body,
        "target": target,
        "submitted": submitted,
        "claim_ids": claim_ids,
        "workspace_id": state["workspace_id"],
        "workspace_identity": identities["workspace"],
        "identities": identities,
    }


def _write_exclusive(path: Path, text: str, *, dir_fd: int | None = None) -> None:
    try:
        if dir_fd is None:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(text)
            return
        descriptor = os.open(
            path.name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=dir_fd,
        )
        try:
            data = text.encode("utf-8")
            view = memoryview(data)
            while view:
                written = os.write(descriptor, view)
                view = view[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except FileExistsError as exc:
        raise ResumeDeliveryError(
            f"refusing to overwrite existing export file: {path}"
        ) from exc


def _verified_staged_text(directory_fd: int, name: str, expected: str) -> bool:
    descriptor: int | None = None
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=directory_fd,
        )
        before = os.fstat(descriptor)
        data = b""
        while chunk := os.read(descriptor, 1024 * 1024):
            data += chunk
        after = os.fstat(descriptor)
        path_info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        return (
            stat.S_ISREG(before.st_mode)
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            == (path_info.st_dev, path_info.st_ino, path_info.st_size, path_info.st_mtime_ns, path_info.st_ctime_ns)
            and data.decode("utf-8") == expected
        )
    except (OSError, UnicodeError, RuntimeError, ValueError):
        return False
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _next_version(
    outputs: Path,
    target_id: str,
    publication_events: list[dict[str, Any]] | None = None,
) -> tuple[int, Path]:
    try:
        reserved = [
            int(event["version"][1:])
            for event in (publication_events or [])
            if event.get("target_id") == target_id
            and isinstance(event.get("version"), str)
            and re.fullmatch(r"v[1-9][0-9]*", event["version"])
        ]
        for child in outputs.iterdir():
            match = VERSION_DIRECTORY_PATTERN.fullmatch(child.name)
            if match and match.group(1) == target_id:
                reserved.append(int(match.group(2)))
        version = max(reserved, default=0) + 1
        version_dir = outputs / f"{target_id}-v{version}"
        while version_dir.exists():
            if _path_is_symlink(version_dir):
                raise ResumeExportError(
                    "allocated version directory cannot be a symlink"
                )
            version += 1
            version_dir = outputs / f"{target_id}-v{version}"
        if _path_is_symlink(version_dir):
            raise ResumeExportError("allocated version directory cannot be a symlink")
        return version, version_dir
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeDeliveryError(f"cannot allocate resume version: {exc}") from exc


def _print_html(user_markdown: str, title: str) -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    @page {{ size: A4; margin: 14mm; }}
    body {{ margin: 0 auto; max-width: 180mm; color: #171717; font: 11pt/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
    pre {{ margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; }}
  </style>
</head>
<body><pre>{body}</pre></body>
</html>
""".format(title=html.escape(title), body=html.escape(user_markdown))


def _verified_text(path: Path) -> bool:
    try:
        path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    return path.is_file()


def _inspect_export_bytes(data: bytes, kind: str) -> bool:
    if kind == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    return False
                archive.read("word/document.xml")
                if archive.testzip() is not None:
                    return False
        except (OSError, KeyError, zipfile.BadZipFile, RuntimeError):
            return False
    elif not (data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")):
        return False
    return True


def _stable_export_file(
    path: Path, kind: str
) -> tuple[dict[str, int | str], dict[str, Any]] | None:
    if kind not in {"docx", "pdf"}:
        raise ValueError("kind must be 'docx' or 'pdf'")
    candidate = Path(path).expanduser()
    if candidate.suffix.lower() != f".{kind}":
        return None
    try:
        data, identity = _read_stable_bytes(candidate)
    except ResumeExportError:
        return None
    if not _inspect_export_bytes(data, kind):
        return None
    public_identity: dict[str, int | str] = {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return public_identity, identity


def _inspect_export_file(path: Path, kind: str) -> dict[str, int | str] | None:
    inspected = _stable_export_file(path, kind)
    if inspected is None:
        return None
    public_identity, _ = inspected
    return public_identity


def verify_export_file(path: Path, kind: str) -> bool:
    """Open and inspect a DOCX or PDF instead of trusting its extension."""

    return _inspect_export_file(path, kind) is not None


@contextmanager
def _manifest_lock(workspace: Path, directory: Path) -> Iterator[tuple[int, int]]:
    lock_path = directory / ".manifest.lock"
    try:
        with exclusive_file_lock(lock_path, workspace=workspace):
            with workspace_directory_fd(
                workspace, directory, label="locked version directory"
            ) as directory_fd, workspace_directory_fd(
                workspace, directory.parent, label="locked resume outputs"
            ) as outputs_fd:
                version_path = os.stat(
                    directory.name, dir_fd=outputs_fd, follow_symlinks=False
                )
                opened_version = os.fstat(directory_fd)
                if (version_path.st_dev, version_path.st_ino) != (
                    opened_version.st_dev,
                    opened_version.st_ino,
                ):
                    raise ResumeDeliveryError(
                        "version directory changed while acquiring manifest lock"
                    )
                yield directory_fd, outputs_fd
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeDeliveryError(f"cannot lock export manifest: {exc}") from exc


def _authenticate_manifest(
    workspace: Path,
    manifest_path: Path,
    *,
    preview_registry: bool = False,
) -> tuple[Path, Path, str, dict[str, Any]]:
    resumes = _safe_output_root(workspace)
    raw_manifest = Path(manifest_path).expanduser()
    if _path_is_symlink(raw_manifest) or raw_manifest.name != "manifest.json":
        raise ResumeExportError("manifest path or naming is invalid or symlinked")
    try:
        manifest_file = raw_manifest.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot resolve manifest path: {exc}") from exc
    version_dir = manifest_file.parent
    _assert_direct_child(resumes, version_dir, "published version directory")
    _require_internal_directory(
        workspace, version_dir, "published version directory"
    )
    match = VERSION_DIRECTORY_PATTERN.fullmatch(version_dir.name)
    if not match:
        raise ResumeExportError("published version directory naming is invalid")
    target_id, number = match.groups()
    version = f"v{number}"
    manifest_data, _ = _read_stable_bytes(manifest_file)
    manifest = _object_from_bytes(manifest_data, "export manifest")
    if type(manifest.get("schema_version")) is not int:
        raise ResumeExportError("manifest schema version must be an integer")
    if manifest["schema_version"] == 1:
        raise ResumeExportError(
            "legacy manifest v1 requires a fresh authenticated v2 export"
        )
    if set(manifest) != MANIFEST_FIELDS:
        raise ResumeExportError("export manifest schema fields are invalid")
    if (
        manifest["schema_version"] != 2
        or manifest.get("target_id") != target_id
        or manifest.get("version") != version
        or manifest.get("version_directory") != str(version_dir)
        or not isinstance(manifest.get("publication_id"), str)
        or not re.fullmatch(r"publication-[0-9a-f]{32}", manifest["publication_id"])
    ):
        raise ResumeExportError(
            "manifest target/version/path/publication invariants are invalid"
        )
    try:
        datetime.fromisoformat(manifest["created_at"])
    except (TypeError, ValueError) as exc:
        raise ResumeExportError("manifest created_at is invalid") from exc
    exact_states = {
        "content_status": "completed",
        "fact_status": "validated",
        "layout_status": "print_html_ready",
        "file_status": "verified_open",
        "user_confirmation": "pending",
    }
    if any(manifest.get(field) != value for field, value in exact_states.items()):
        raise ResumeExportError("manifest core status invariants are invalid")
    claim_ids = manifest.get("claim_ids")
    if (
        not isinstance(claim_ids, list)
        or not claim_ids
        or not all(isinstance(item, str) and item for item in claim_ids)
        or len(claim_ids) != len(set(claim_ids))
        or not isinstance(manifest.get("submitted_material_id"), str)
        or not manifest["submitted_material_id"]
        or not isinstance(manifest.get("artifacts"), list)
    ):
        raise ResumeExportError("manifest claim/material/artifact schema is invalid")
    stem = f"{target_id}-{version}"
    expected_paths = {
        "audit_markdown": version_dir / f"{stem}.audit.md",
        "user_markdown": version_dir / f"{stem}.md",
        "print_html": version_dir / f"{stem}.print.html",
    }
    for field, expected in expected_paths.items():
        if _path_is_symlink(expected):
            raise ResumeExportError(f"manifest {field} cannot be a symlink")
        try:
            expected_real = expected.resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ResumeExportError(f"manifest {field} cannot be resolved: {exc}") from exc
        if manifest.get(field) != str(expected_real) or expected_real.parent != version_dir:
            raise ResumeExportError(f"manifest {field} path invariant is invalid")
        if not expected_real.is_file():
            raise ResumeExportError(f"manifest {field} is not a regular file")

    try:
        audit_data, audit_identity = _read_stable_bytes(
            expected_paths["audit_markdown"]
        )
        user_data, user_identity = _read_stable_bytes(
            expected_paths["user_markdown"]
        )
        html_data, html_identity = _read_stable_bytes(expected_paths["print_html"])
        audit_text = audit_data.decode("utf-8")
        user_text = user_data.decode("utf-8")
        html_text = html_data.decode("utf-8")
    except (ResumeExportError, UnicodeError) as exc:
        raise ResumeExportError(f"manifest base output is unreadable: {exc}") from exc
    target = _target_metadata(workspace, target_id)
    metadata, audit_body = _parse_audit_envelope(audit_text)
    _check_audit_boundary(metadata, target)
    markers = parse_claim_markers(audit_body)
    if markers.malformed_markers or list(markers.referenced_ids) != claim_ids:
        raise ResumeExportError("manifest audit claim identity is invalid")
    expected_user = CLAIM_PATTERN.sub("", audit_body)
    residual = parse_claim_markers(user_text)
    if (
        user_text != expected_user
        or residual.referenced_ids
        or residual.malformed_markers
    ):
        raise ResumeExportError("manifest user Markdown identity is invalid")
    if html_text != _print_html(user_text, f"{target['company']} {target['role']}"):
        raise ResumeExportError("manifest print HTML identity is invalid")

    safety = _safety_preflight(
        workspace, expected_paths["audit_markdown"], target_id
    )
    if safety["audit_text"] != audit_text or list(safety["claim_ids"]) != claim_ids:
        raise ResumeExportError("manifest claim-gate identity is invalid")
    if safety["submitted"]["material_id"] != manifest["submitted_material_id"]:
        raise ResumeExportError(
            "manifest submitted material is not the target-owned snapshot"
        )

    _publication_record(
        workspace,
        resumes,
        manifest,
        {
            "audit_markdown": audit_identity["sha256"],
            "user_markdown": user_identity["sha256"],
            "print_html": html_identity["sha256"],
        },
        safety["workspace_id"],
        safety["workspace_identity"],
        preview_one_ahead=preview_registry,
    )

    kinds = [
        record.get("kind")
        for record in manifest["artifacts"]
        if isinstance(record, dict)
    ]
    expected_missing = [kind for kind in ("docx", "pdf") if kind not in kinds]
    expected_capability = (
        "ready"
        if not expected_missing
        else "partial"
        if len(expected_missing) == 1
        else "capability_missing"
    )
    if (
        manifest.get("missing_capabilities") != expected_missing
        or manifest.get("capability_status") != expected_capability
    ):
        raise ResumeExportError("manifest artifact capability state is invalid")
    return manifest_file, version_dir, stem, manifest


def _reverify_existing_artifacts(
    manifest: dict[str, Any], version_dir: Path, stem: str
) -> list[dict[str, Any]]:
    records = manifest.get("artifacts")
    if not isinstance(records, list):
        raise ResumeExportError("manifest existing artifacts must be a list")
    verified: list[dict[str, Any]] = []
    kinds: set[str] = set()
    paths: set[str] = set()
    expected_fields = {"kind", "path", "file_status", "size", "sha256"}
    for record in records:
        if not isinstance(record, dict) or set(record) != expected_fields:
            raise ResumeExportError("manifest contains a forged existing artifact record")
        kind = record.get("kind")
        if kind not in {"docx", "pdf"} or kind in kinds:
            raise ResumeExportError("manifest contains a duplicate or invalid artifact kind")
        expected = version_dir / f"{stem}.{kind}"
        if _path_is_symlink(expected):
            raise ResumeExportError("existing artifact cannot be a symlink")
        try:
            expected_path = str(expected.resolve(strict=True))
        except (OSError, RuntimeError, ValueError) as exc:
            raise ResumeExportError(f"existing artifact is missing or unreadable: {exc}") from exc
        if record.get("path") != expected_path or expected_path in paths:
            raise ResumeExportError("manifest existing artifact path is forged or duplicate")
        identity = _inspect_export_file(expected, kind)
        if (
            identity is None
            or record.get("file_status") != "verified_open"
            or record.get("size") != identity["size"]
            or record.get("sha256") != identity["sha256"]
        ):
            raise ResumeExportError("existing artifact content identity is invalid")
        kinds.add(kind)
        paths.add(expected_path)
        verified.append(record)
    return verified


def _directory_identity(path: Path) -> tuple[int, int]:
    try:
        info = os.lstat(path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot inspect directory identity: {path}: {exc}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ResumeExportError(f"directory identity is not a real directory: {path}")
    return (info.st_dev, info.st_ino)


def _assert_directory_identity(
    workspace: Path,
    path: Path,
    expected: tuple[int, int],
    label: str,
) -> None:
    _require_internal_directory(workspace, path, label)
    if _directory_identity(path) != expected:
        raise ResumeDeliveryError(f"{label} changed during transaction")


def _registration_path_identities(
    manifest_file: Path,
    version_dir: Path,
    stem: str,
    manifest: dict[str, Any],
    destination: Path,
) -> dict[str, Any]:
    paths: dict[str, Path] = {
        "audit_markdown": Path(manifest["audit_markdown"]),
        "user_markdown": Path(manifest["user_markdown"]),
        "print_html": Path(manifest["print_html"]),
        "new_artifact": destination,
    }
    for record in manifest["artifacts"]:
        paths[f"prior_artifact:{record['kind']}"] = Path(record["path"])
    identities = {name: _file_identity(path) for name, path in paths.items()}
    identities["version_directory"] = _directory_identity(version_dir)
    identities["manifest_before"] = _file_identity(manifest_file)
    return identities


def _postcommit_registration_verification(
    workspace: Path,
    manifest_file: Path,
    version_dir: Path,
    stem: str,
    expected_manifest: dict[str, Any],
    protected_identities: dict[str, Any],
    destination: Path,
) -> None:
    current_file, current_dir, current_stem, current_manifest = _authenticate_manifest(
        workspace, manifest_file
    )
    if (
        current_file != manifest_file
        or current_dir != version_dir
        or current_stem != stem
        or current_manifest != expected_manifest
    ):
        raise ResumeDeliveryError("manifest identity changed during commit")
    _reverify_existing_artifacts(current_manifest, version_dir, stem)
    current = _registration_path_identities(
        manifest_file, version_dir, stem, current_manifest, destination
    )
    for name, identity in protected_identities.items():
        if name == "manifest_before":
            continue
        if current.get(name) != identity:
            raise ResumeDeliveryError(
                f"registration path identity changed during commit: {name}"
            )


def _restore_manifest(
    manifest_file: Path, prior_bytes: bytes, *, dir_fd: int | None = None
) -> None:
    try:
        if dir_fd is None:
            _atomic_bytes_write(manifest_file, prior_bytes)
            restored, _ = _read_stable_bytes(manifest_file)
        else:
            _atomic_bytes_write_at(dir_fd, manifest_file.name, prior_bytes)
            restored, _ = _read_stable_bytes_at(dir_fd, manifest_file.name)
    except (OSError, RuntimeError, ValueError, ResumeExportError) as exc:
        raise ResumeDeliveryError(f"cannot restore prior manifest: {exc}") from exc
    if restored != prior_bytes:
        raise ResumeDeliveryError("prior manifest restoration identity mismatch")


def _registration_read_only_preflight(
    workspace: Path, manifest_path: Path
) -> None:
    """Validate registration safety without mutating locks, head, or recovery state."""

    try:
        _authenticate_manifest(
            workspace, manifest_path, preview_registry=True
        )
        return
    except ResumeExportError as authentication_error:
        # A protected recovery marker is allowed to enter locked reconciliation
        # even when the manifest itself is now ambiguous. It does not authenticate
        # the publication: the current fact boundary is still validated read-only.
        resumes = _safe_output_root(workspace)
        raw_manifest = Path(manifest_path).expanduser()
        try:
            if raw_manifest.name != "manifest.json":
                raise authentication_error
            # Recovery never consumes the ambiguous manifest leaf. Authenticate
            # only its real canonical parent and the signed marker identity.
            version_dir = raw_manifest.parent.resolve(strict=True)
            _assert_direct_child(resumes, version_dir, "recovery version directory")
            match = VERSION_DIRECTORY_PATTERN.fullmatch(version_dir.name)
            if match is None:
                raise authentication_error
            target_id, number = match.groups()
            workspace_id = _workspace_id(workspace)
            key, _, _ = _publication_key(workspace, create=False)
            markers = _read_recovery_markers(workspace, workspace_id, key)
            if not any(
                marker["target_id"] == target_id
                and marker["version"] == f"v{number}"
                and marker["version_directory_name"] == version_dir.name
                for _, marker in markers
            ):
                raise authentication_error
            audit = version_dir / f"{target_id}-v{number}.audit.md"
            _safety_preflight(workspace, audit, target_id)
            return
        except ResumeExportError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise ResumeExportError(
                f"registration recovery preflight failed: {exc}"
            ) from exc


def _register_export_file(
    root: Path, manifest_path: Path, artifact_path: Path, kind: str
) -> dict[str, Any]:
    if kind not in {"docx", "pdf"}:
        raise ResumeExportError("artifact kind must be docx or pdf")
    workspace = locate_workspace(root)
    source = Path(artifact_path).expanduser()
    if _path_is_symlink(source):
        raise ResumeExportError("external artifact source cannot be a symlink")
    try:
        source = source.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeExportError(f"cannot resolve external artifact: {exc}") from exc
    source_snapshot = _stable_export_file(source, kind)
    if source_snapshot is None:
        raise ResumeExportError(f"{kind} artifact failed open/read verification")
    source_identity, source_path_identity = source_snapshot

    # Registration must reject unsafe current facts before locks can create files
    # or reconciliation can mutate registry/quarantine state. Authentication is
    # deliberately read-only here; the same safety gate runs again under locks.
    _registration_read_only_preflight(workspace, manifest_path)

    with workspace_state_lock(workspace):
        with _export_lock(workspace):
            # A cooperating writer may have changed claims, target state, or
            # submitted-material ownership while registration waited for either
            # lock. Revalidate the complete marker-aware safety boundary before
            # reconciliation is allowed to mutate any publication state.
            _registration_read_only_preflight(workspace, manifest_path)
            reconciliation_outputs = _safe_output_root(workspace)
            with workspace_directory_fd(
                workspace,
                reconciliation_outputs,
                label="registration resume outputs",
            ) as reconciliation_fd:
                opened_outputs = os.fstat(reconciliation_fd)
                reconciliation_identity = (
                    opened_outputs.st_dev,
                    opened_outputs.st_ino,
                )
                workspace_bytes, workspace_identity = _read_stable_bytes(
                    workspace / "workspace.json"
                )
                workspace_state = _object_from_bytes(
                    workspace_bytes, "workspace state"
                )
                _reconcile_publications(
                    workspace,
                    reconciliation_outputs,
                    reconciliation_fd,
                    reconciliation_identity,
                    workspace_state["workspace_id"],
                    workspace_identity,
                )
            manifest_file, version_dir, stem, manifest = _authenticate_manifest(
                workspace, manifest_path
            )
            with _manifest_lock(workspace, version_dir) as (
                version_fd,
                registration_outputs_fd,
            ):
                manifest_file, version_dir, stem, manifest = _authenticate_manifest(
                    workspace, manifest_file
                )
                locked_version_identity = _directory_identity(version_dir)
                verified = _reverify_existing_artifacts(manifest, version_dir, stem)
                baseline_manifest = json.loads(json.dumps(manifest))
                baseline_manifest_bytes, baseline_manifest_identity = _read_stable_bytes(
                    manifest_file
                )
                base_hashes = {
                    field: _file_identity(Path(manifest[field]))["sha256"]
                    for field in BASE_HASH_FIELDS
                }
                recovery_event = {
                    "workspace_id": workspace_state["workspace_id"],
                    "target_id": manifest["target_id"],
                    "version": manifest["version"],
                    "version_directory_name": version_dir.name,
                    "publication_id": manifest["publication_id"],
                    "base_hashes": base_hashes,
                }
                if any(record["kind"] == kind for record in verified):
                    raise ResumeExportError(f"manifest already contains a {kind} artifact")
                current_source = _stable_export_file(source, kind)
                if current_source != (source_identity, source_path_identity):
                    raise ResumeExportError(f"{kind} external artifact changed during verification")

                destination = version_dir / f"{stem}.{kind}"
                if destination.exists() or _path_is_symlink(destination):
                    raise ResumeExportError("fixed artifact destination already exists")
                temporary: Path | None = None
                temporary_name: str | None = None
                published = False
                commit_attempted = False
                try:
                    data, copy_source_identity = _read_stable_bytes(source)
                    if (
                        {
                            "size": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                        }
                        != source_identity
                        or copy_source_identity != source_path_identity
                    ):
                        raise ResumeExportError("external artifact changed while copying")
                    temporary_name = f".artifact-{uuid.uuid4().hex}.{kind}"
                    temporary = version_dir / temporary_name
                    temp_fd = os.open(
                        temporary_name,
                        os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
                        0o600,
                        dir_fd=version_fd,
                    )
                    try:
                        os.write(temp_fd, data)
                        os.fsync(temp_fd)
                    finally:
                        os.close(temp_fd)
                    copied_data, _ = _read_stable_bytes_at(version_fd, temporary_name)
                    if (
                        copied_data != data
                        or not _inspect_export_bytes(copied_data, kind)
                    ):
                        raise ResumeDeliveryError("copied artifact failed verification")
                    _assert_directory_identity(
                        workspace,
                        version_dir,
                        locked_version_identity,
                        "published version directory before artifact commit",
                    )
                    os.link(
                        temporary_name,
                        destination.name,
                        src_dir_fd=version_fd,
                        dst_dir_fd=version_fd,
                    )
                    published = True
                    _assert_directory_identity(
                        workspace,
                        version_dir,
                        locked_version_identity,
                        "published version directory after artifact commit",
                    )
                    os.unlink(temporary_name, dir_fd=version_fd)
                    temporary = None
                    temporary_name = None
                    record = {
                        "kind": kind,
                        "path": str(destination.resolve(strict=True)),
                        "file_status": "verified_open",
                        **source_identity,
                    }
                    updated_manifest = dict(manifest)
                    updated_manifest["artifacts"] = verified + [record]
                    registered_kinds = {
                        item["kind"] for item in updated_manifest["artifacts"]
                    }
                    missing = [item for item in ("docx", "pdf") if item not in registered_kinds]
                    updated_manifest["missing_capabilities"] = missing
                    updated_manifest["capability_status"] = (
                        "ready" if not missing else "partial" if len(missing) == 1 else "capability_missing"
                    )
                    current_file, current_dir, current_stem, current_manifest = (
                        _authenticate_manifest(workspace, manifest_file)
                    )
                    if (
                        current_file != manifest_file
                        or current_dir != version_dir
                        or current_stem != stem
                        or current_manifest != baseline_manifest
                    ):
                        raise ResumeExportError(
                            "manifest changed during artifact registration"
                        )
                    if _reverify_existing_artifacts(
                        current_manifest, version_dir, stem
                    ) != verified:
                        raise ResumeExportError(
                            "existing artifacts changed during registration"
                        )
                    if _inspect_export_file(destination, kind) != source_identity:
                        raise ResumeExportError(
                            "published artifact identity changed before manifest commit"
                        )
                    protected_identities = _registration_path_identities(
                        manifest_file,
                        version_dir,
                        stem,
                        current_manifest,
                        destination,
                    )
                    if protected_identities["manifest_before"] != baseline_manifest_identity:
                        raise ResumeExportError(
                            "manifest path identity changed before artifact commit"
                        )
                    if _stable_export_file(destination, kind) != (
                        source_identity,
                        protected_identities["new_artifact"],
                    ):
                        raise ResumeExportError(
                            "published artifact semantics changed before manifest commit"
                        )
                    commit_attempted = True
                    _assert_directory_identity(
                        workspace,
                        version_dir,
                        locked_version_identity,
                        "published version directory before manifest commit",
                    )
                    _atomic_manifest_write(
                        manifest_file, updated_manifest, dir_fd=version_fd
                    )
                    _assert_directory_identity(
                        workspace,
                        version_dir,
                        locked_version_identity,
                        "published version directory after manifest commit",
                    )
                    _postcommit_registration_verification(
                        workspace,
                        manifest_file,
                        version_dir,
                        stem,
                        updated_manifest,
                        protected_identities,
                        destination,
                    )
                    return record
                except (
                    ResumeExportError,
                    ResumeDeliveryError,
                    OSError,
                    RuntimeError,
                    ValueError,
                ) as exc:
                    if not published:
                        if isinstance(exc, ResumeExportError):
                            raise
                        raise ResumeDeliveryError(
                            f"artifact delivery failed: {exc}"
                        ) from exc

                    recovery_errors: list[str] = []
                    marker_path: Path | None = None
                    aborted = False
                    version_quarantined = False

                    # Publication-level intent is durable before any manifest or
                    # artifact rollback operation can create another ambiguity.
                    try:
                        marker_path = _write_recovery_marker(
                            workspace,
                            workspace_state["workspace_id"],
                            recovery_event,
                        )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"recovery_marker={error}")

                    if commit_attempted:
                        try:
                            _restore_manifest(
                                manifest_file,
                                baseline_manifest_bytes,
                                dir_fd=version_fd,
                            )
                        except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                            recovery_errors.append(f"manifest_restore={error}")

                    # Preserve the narrower artifact recovery record when possible,
                    # but publication authentication is terminated regardless.
                    try:
                        _quarantine_artifact_at(
                            version_fd,
                            registration_outputs_fd,
                            destination.name,
                            reason=str(exc),
                        )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"artifact_quarantine={error}")

                    try:
                        _append_publication(
                            workspace,
                            reconciliation_outputs,
                            manifest,
                            base_hashes,
                            workspace_state["workspace_id"],
                            workspace_identity,
                            reconciliation_identity,
                            registration_outputs_fd,
                            "aborted",
                        )
                        key, _, _ = _publication_key(workspace, create=False)
                        registry, _, _, _ = _read_pinned_registry(
                            workspace,
                            reconciliation_outputs,
                            registration_outputs_fd,
                            reconciliation_identity,
                            workspace_state["workspace_id"],
                            key,
                        )
                        publication_events = [
                            event
                            for event in registry["records"]
                            if event["publication_id"] == manifest["publication_id"]
                        ]
                        aborted = bool(
                            publication_events
                            and publication_events[-1]["state"] == "aborted"
                        )
                        if not aborted:
                            recovery_errors.append(
                                "abort=latest publication state is not aborted"
                            )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"abort={error}")

                    try:
                        quarantined, quarantine_record = _quarantine_version_at(
                            registration_outputs_fd,
                            version_dir.name,
                            reason=f"registration transaction failed: {exc}",
                        )
                        try:
                            os.stat(
                                version_dir.name,
                                dir_fd=registration_outputs_fd,
                                follow_symlinks=False,
                            )
                        except FileNotFoundError:
                            version_quarantined = True
                        else:
                            recovery_errors.append(
                                "version_quarantine=canonical entry still exists"
                            )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"version_quarantine={error}")

                    if marker_path is not None and aborted and version_quarantined:
                        try:
                            _clear_recovery_marker(workspace, marker_path.name)
                            marker_path = None
                        except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                            recovery_errors.append(f"marker_clear={error}")

                    detail = (
                        f"registration publication aborted; cause={exc}; "
                        f"version_quarantine={quarantined if version_quarantined else 'pending'}; "
                        f"record={quarantine_record if version_quarantined else 'pending'}"
                    )
                    if marker_path is not None:
                        detail += f"; recovery_marker={marker_path}"
                    if recovery_errors:
                        detail += "; recovery_errors=" + " | ".join(recovery_errors)
                    raise ResumeDeliveryError(detail) from exc
                finally:
                    if temporary_name is not None:
                        try:
                            os.unlink(temporary_name, dir_fd=version_fd)
                        except OSError:
                            pass


def _atomic_manifest_write(
    path: Path, manifest: dict[str, Any], *, dir_fd: int | None = None
) -> None:
    try:
        data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        if dir_fd is None:
            _atomic_bytes_write(path, data)
        else:
            _atomic_bytes_write_at(dir_fd, path.name, data)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeDeliveryError(f"cannot update export manifest: {exc}") from exc


def register_export_file(
    root: Path, manifest_path: Path, artifact_path: Path, kind: str
) -> dict[str, Any]:
    """Authenticate a published version and copy one verified external artifact."""

    try:
        return _register_export_file(root, manifest_path, artifact_path, kind)
    except (ResumeExportError, ResumeDeliveryError):
        raise
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        raise ResumeExportError(f"artifact registration failed: {exc}") from exc


@contextmanager
def _export_lock(workspace: Path) -> Iterator[None]:
    try:
        with exclusive_file_lock(
            workspace / ".resume-export.lock", workspace=workspace
        ):
            yield
    except ResumeExportError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ResumeDeliveryError(f"cannot lock resume delivery: {exc}") from exc


def _export_resume(root: Path, audit_markdown: Path, target_id: str) -> dict[str, Any]:
    workspace = locate_workspace(root)
    raw_audit = Path(audit_markdown).expanduser()
    if _path_is_symlink(raw_audit):
        raise ResumeExportError("audit Markdown cannot be a symlink")
    audit_source = raw_audit.resolve(strict=True)

    # Lock order is global and documented: state -> export -> manifest.
    # Export does not need the manifest lock because its version is private until rename.
    with workspace_state_lock(workspace):
        with _export_lock(workspace):
            outputs = _safe_output_root(workspace)
            safety = _safety_preflight(workspace, audit_source, target_id)
            outputs_identity = _directory_identity(outputs)
            output_flags = (
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )
            outputs_fd = os.open(outputs, output_flags)
            opened_outputs = os.fstat(outputs_fd)
            if (opened_outputs.st_dev, opened_outputs.st_ino) != outputs_identity:
                os.close(outputs_fd)
                raise ResumeDeliveryError(
                    "resume outputs changed while establishing transaction"
                )
            try:
                publication_events = _reconcile_publications(
                    workspace,
                    outputs,
                    outputs_fd,
                    outputs_identity,
                    safety["workspace_id"],
                    safety["workspace_identity"],
                )
            except BaseException:
                os.close(outputs_fd)
                raise
            audit_text = safety["audit_text"]
            user_markdown = CLAIM_PATTERN.sub("", safety["body"])
            residual_markers = parse_claim_markers(user_markdown)
            if residual_markers.referenced_ids or residual_markers.malformed_markers:
                raise ResumeExportError("user Markdown retains claim-like marker syntax")

            version_number, version_dir = _next_version(
                outputs, target_id, publication_events
            )
            version = f"v{version_number}"
            stem = f"{target_id}-{version}"
            staging: Path | None = None
            staging_fd: int | None = None
            published_version = False
            pending_event: dict[str, Any] | None = None
            terminal_event = False
            try:
                _assert_directory_identity(
                    workspace,
                    outputs,
                    outputs_identity,
                    "resume outputs before staging",
                )
                staging_name = f".resume-stage-{uuid.uuid4().hex}"
                os.mkdir(staging_name, 0o700, dir_fd=outputs_fd)
                staging = outputs / staging_name
                staging_fd = os.open(staging_name, output_flags, dir_fd=outputs_fd)
                _assert_directory_identity(
                    workspace,
                    outputs,
                    outputs_identity,
                    "resume outputs after staging",
                )
                if _path_is_symlink(staging) or staging.resolve().parent != outputs:
                    raise ResumeDeliveryError("staging directory escaped resume outputs")
                staged_audit = staging / f"{stem}.audit.md"
                staged_user = staging / f"{stem}.md"
                staged_html = staging / f"{stem}.print.html"
                staged_manifest = staging / "manifest.json"
                audit_output = version_dir / staged_audit.name
                user_output = version_dir / staged_user.name
                html_output = version_dir / staged_html.name
                manifest_output = version_dir / staged_manifest.name

                _write_exclusive(staged_audit, audit_text, dir_fd=staging_fd)
                _write_exclusive(staged_user, user_markdown, dir_fd=staging_fd)
                html_text = _print_html(
                    user_markdown,
                    f"{safety['target']['company']} {safety['target']['role']}",
                )
                _write_exclusive(
                    staged_html,
                    html_text,
                    dir_fd=staging_fd,
                )
                for path, expected in (
                    (staged_audit, audit_text),
                    (staged_user, user_markdown),
                    (staged_html, html_text),
                ):
                    if not _verified_staged_text(staging_fd, path.name, expected):
                        raise ResumeDeliveryError(
                            f"generated file failed open verification: {path.name}"
                        )

                manifest: dict[str, Any] = {
                    "schema_version": 2,
                    "target_id": target_id,
                    "version": version,
                    "version_directory": str(version_dir),
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "content_status": "completed",
                    "fact_status": "validated",
                    "layout_status": "print_html_ready",
                    "file_status": "verified_open",
                    "user_confirmation": "pending",
                    "capability_status": "capability_missing",
                    "missing_capabilities": ["docx", "pdf"],
                    "claim_ids": list(safety["claim_ids"]),
                    "submitted_material_id": safety["submitted"]["material_id"],
                    "publication_id": "publication-" + uuid.uuid4().hex,
                    "audit_markdown": str(audit_output),
                    "user_markdown": str(user_output),
                    "print_html": str(html_output),
                    "artifacts": [],
                }
                manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
                _write_exclusive(
                    staged_manifest,
                    manifest_text,
                    dir_fd=staging_fd,
                )
                try:
                    if not _verified_staged_text(
                        staging_fd, staged_manifest.name, manifest_text
                    ):
                        raise ValueError("stable staged manifest verification failed")
                    staged_payload = json.loads(manifest_text)
                except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
                    raise ResumeDeliveryError(
                        f"generated manifest failed open verification: {exc}"
                    ) from exc
                if staged_payload != manifest:
                    raise ResumeDeliveryError("generated manifest failed open verification")

                base_hashes = {
                    "audit_markdown": hashlib.sha256(audit_text.encode("utf-8")).hexdigest(),
                    "user_markdown": hashlib.sha256(user_markdown.encode("utf-8")).hexdigest(),
                    "print_html": hashlib.sha256(html_text.encode("utf-8")).hexdigest(),
                }

                # Re-read and revalidate every safety input under both locks immediately
                # before atomic publication, then require byte/stat identities to match.
                current = _safety_preflight(workspace, audit_source, target_id)
                if current["identities"] != safety["identities"]:
                    raise ResumeExportError("safety inputs changed before publication")
                if version_dir.exists() or _path_is_symlink(version_dir):
                    raise ResumeDeliveryError("allocated version path is no longer exclusive")
                pending_event = _append_publication(
                    workspace,
                    outputs,
                    manifest,
                    base_hashes,
                    safety["workspace_id"],
                    safety["workspace_identity"],
                    outputs_identity,
                    outputs_fd,
                    "pending",
                )
                _assert_directory_identity(
                    workspace,
                    outputs,
                    outputs_identity,
                    "resume outputs before version commit",
                )
                os.rename(
                    staging.name,
                    version_dir.name,
                    src_dir_fd=outputs_fd,
                    dst_dir_fd=outputs_fd,
                )
                staging = None
                published_version = True
                _assert_directory_identity(
                    workspace,
                    outputs,
                    outputs_identity,
                    "resume outputs after version commit",
                )
                published = _safety_preflight(workspace, audit_source, target_id)
                if published["identities"] != safety["identities"]:
                    raise ResumeExportError(
                        "safety inputs changed during atomic publication"
                    )
                _append_publication(
                    workspace,
                    outputs,
                    manifest,
                    base_hashes,
                    safety["workspace_id"],
                    safety["workspace_identity"],
                    outputs_identity,
                    outputs_fd,
                    "committed",
                )
                terminal_event = True
            except (
                ResumeExportError,
                ResumeDeliveryError,
                OSError,
                RuntimeError,
                ValueError,
                UnicodeError,
            ) as exc:
                recovery_errors: list[str] = []
                marker_path: Path | None = None
                if pending_event is not None:
                    # The protected marker is outside outputs/resumes and is durable
                    # before either the terminal registry event or quarantine.
                    try:
                        marker_path = _write_recovery_marker(
                            workspace, safety["workspace_id"], pending_event
                        )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"recovery_marker={error}")
                    if not terminal_event:
                        try:
                            _append_publication(
                                workspace,
                                outputs,
                                manifest,
                                base_hashes,
                                safety["workspace_id"],
                                safety["workspace_identity"],
                                outputs_identity,
                                outputs_fd,
                                "aborted",
                            )
                            terminal_event = True
                        except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                            recovery_errors.append(f"abort={error}")

                quarantine_detail = ""
                if published_version:
                    try:
                        quarantined, record = _quarantine_version_at(
                            outputs_fd, version_dir.name, reason=str(exc)
                        )
                        published_version = False
                        quarantine_detail = (
                            f"; quarantine={quarantined}; record={record}"
                        )
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"quarantine={error}")

                if marker_path is not None and terminal_event and not published_version:
                    try:
                        _clear_recovery_marker(workspace, marker_path.name)
                        marker_path = None
                    except (ResumeExportError, OSError, RuntimeError, ValueError) as error:
                        recovery_errors.append(f"marker_clear={error}")

                recovery_detail = (
                    "; recovery_marker=" + str(marker_path)
                    if marker_path is not None
                    else ""
                )
                if recovery_errors:
                    recovery_detail += "; recovery_errors=" + " | ".join(recovery_errors)
                if published_version or quarantine_detail:
                    raise ResumeDeliveryError(
                        "unsafe publication transaction failed"
                        f"{quarantine_detail}{recovery_detail}; cause={exc}"
                    ) from exc
                if recovery_errors:
                    raise ResumeDeliveryError(
                        f"publication recovery failed{recovery_detail}; cause={exc}"
                    ) from exc
                if isinstance(exc, ResumeExportError):
                    raise
                raise ResumeDeliveryError(f"resume delivery failed: {exc}") from exc
            finally:
                if staging is not None and staging_fd is not None:
                    try:
                        for name in os.listdir(staging_fd):
                            os.unlink(name, dir_fd=staging_fd)
                        os.rmdir(staging.name, dir_fd=outputs_fd)
                    except (OSError, RuntimeError, ValueError):
                        pass
                if staging_fd is not None:
                    os.close(staging_fd)
                os.close(outputs_fd)

    return {
        "status": "capability_missing",
        "version": version,
        "target_id": target_id,
        "audit_markdown": str(audit_output),
        "user_markdown": str(user_output),
        "print_html": str(html_output),
        "manifest": str(manifest_output),
        "artifacts": [],
        "missing_capabilities": ["docx", "pdf"],
    }


def export_resume(root: Path, audit_markdown: Path, target_id: str) -> dict[str, Any]:
    """Validate every safety input and atomically publish one resume version."""

    try:
        return _export_resume(root, audit_markdown, target_id)
    except (ResumeExportError, ResumeDeliveryError):
        raise
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        raise ResumeExportError(f"resume export preflight failed: {exc}") from exc
