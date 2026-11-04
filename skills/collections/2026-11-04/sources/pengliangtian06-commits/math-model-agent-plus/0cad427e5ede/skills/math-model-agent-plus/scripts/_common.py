#!/usr/bin/env python3
"""Shared dependency-free helpers for Math Model Agent Plus CLIs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


MANIFEST_NAME = "run-manifest.json"
PHASE_ORDER = ("intake", "analysis", "implementation", "visualization", "writing", "audit")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(payload: Any) -> str:
    """Hash structured data using a stable JSON representation."""
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def manifest_basis_payload(manifest: dict[str, Any], phase: str) -> dict[str, Any]:
    """Return the stable project state on which a phase is allowed to rely."""
    phases = manifest.get("phases")
    if not isinstance(phases, dict) or phase not in PHASE_ORDER or phase not in phases:
        raise ValueError(f"manifest has no phase: {phase}")
    prior: list[dict[str, Any]] = []
    for name in PHASE_ORDER[: PHASE_ORDER.index(phase)]:
        record = phases.get(name)
        if not isinstance(record, dict):
            raise ValueError(f"manifest phase is invalid: {name}")
        approval = record.get("approval")
        artifacts = approval.get("artifacts") if isinstance(approval, dict) else None
        if not isinstance(artifacts, list):
            artifacts = record.get("artifact_snapshots", [])
        normalized_artifacts = sorted(
            (
                {
                    "path": str(item.get("path", "")),
                    "sha256": str(item.get("sha256", "")),
                    "size": int(item.get("size", -1)),
                }
                for item in artifacts
                if isinstance(item, dict)
            ),
            key=lambda item: item["path"],
        )
        prior.append(
            {
                "phase": name,
                "status": record.get("status"),
                "artifacts": normalized_artifacts,
            }
        )

    inputs = sorted(
        (
            {
                "path": str(item.get("path", "")),
                "role": str(item.get("role", "attachment")),
                "sha256": str(item.get("sha256", "")),
                "size": int(item.get("size", -1)),
            }
            for item in manifest.get("inputs", [])
            if isinstance(item, dict)
        ),
        key=lambda item: (item["path"], item["role"]),
    )
    open_issues: list[dict[str, Any]] = []
    if phase == "audit":
        open_issues = sorted(
            (
                {
                    "id": str(item.get("id", "")),
                    "phase": item.get("phase"),
                    "severity": item.get("severity"),
                    "description": item.get("description"),
                    "status": item.get("status"),
                    "resolution": item.get("resolution"),
                }
                for item in manifest.get("open_issues", [])
                if isinstance(item, dict)
            ),
            key=lambda item: (item["id"], str(item["phase"]), str(item["description"])),
        )
    return {
        "schema_version": manifest.get("schema_version"),
        "skill_version": manifest.get("skill_version"),
        "project_id": manifest.get("project_id"),
        "phase": phase,
        "profile": manifest.get("profile"),
        "inputs": inputs,
        "prior_approvals": prior,
        "open_issues": open_issues,
    }


def manifest_basis_sha256(manifest: dict[str, Any], phase: str) -> str:
    return canonical_sha256(manifest_basis_payload(manifest, phase))


def project_root(raw: str | Path) -> Path:
    root = Path(raw).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"project directory not found: {root}")
    return root


def manifest_path(root: Path) -> Path:
    return root / MANIFEST_NAME


def load_manifest(root: Path) -> dict[str, Any]:
    path = manifest_path(root)
    if path.is_symlink():
        raise ValueError("run-manifest.json must not be a symlink")
    payload = load_json(path)
    if not isinstance(payload, dict):
        raise ValueError("run-manifest.json must contain a JSON object")
    return payload


def write_manifest(root: Path, payload: dict[str, Any]) -> None:
    if manifest_path(root).is_symlink():
        raise ValueError("run-manifest.json must not be a symlink")
    payload["updated_at"] = utc_now()
    atomic_write_json(manifest_path(root), payload)


def safe_relative(path: Path, root: Path) -> str:
    resolved = path.expanduser().resolve()
    try:
        relative = resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"path must be inside project: {resolved}") from exc
    return relative.as_posix()


def resolve_project_path(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"project path escapes root: {relative}") from exc
    return candidate


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "-", value.strip()).strip("-").lower()
    return value or "project"


def append_command(
    root: Path,
    command: list[str],
    exit_code: int,
    artifacts: list[str] | None = None,
    cwd: Path | None = None,
    phase: str | None = None,
) -> None:
    path = manifest_path(root)
    if not path.exists():
        return
    manifest = load_manifest(root)
    manifest.setdefault("commands", []).append(
        {
            "at": utc_now(),
            "phase": phase,
            "cwd": safe_relative(cwd or root, root),
            "command": command,
            "exit_code": int(exit_code),
            "artifacts": artifacts or [],
        }
    )
    write_manifest(root, manifest)
