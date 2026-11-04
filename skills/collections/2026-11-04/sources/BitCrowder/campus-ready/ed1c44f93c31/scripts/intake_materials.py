#!/usr/bin/env python3
"""Register source materials by metadata without copying their contents."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

if __package__:
    from .validate_workspace import _is_v1_strict_material, _schema_error, _valid_target_name
    from .workspace_state import _atomic_write_json, locate_workspace
else:
    from validate_workspace import _is_v1_strict_material, _schema_error, _valid_target_name
    from workspace_state import _atomic_write_json, locate_workspace


CHUNK_SIZE = 1024 * 1024
MATERIAL_ID_PATTERN = re.compile(r"^material-([0-9]+)$")


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a regular file, read in 1 MiB chunks."""

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"source must be an existing regular file: {source}")
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _default_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load_index(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read materials index '{path}': {exc}") from exc
    error = _schema_error("materials/index.json", payload, require_deep_materials=True)
    if error:
        raise ValueError(f"invalid materials index '{path}': {error}")
    return payload


def upgrade_materials_index(payload: object) -> dict[str, Any]:
    """Convert a valid V1 material index without inventing source metadata."""

    error = _schema_error("materials/index.json", payload)
    if error:
        raise ValueError(f"invalid V1 materials index: {error}")
    assert isinstance(payload, dict)
    return {
        "schema_version": 2,
        "materials": [
            dict(material)
            for material in payload["materials"]
            if _is_v1_strict_material(material)
        ],
        "legacy_materials": [
            dict(material)
            for material in payload["materials"]
            if not _is_v1_strict_material(material)
        ],
    }


def _next_material_id(
    materials: list[dict[str, Any]], legacy_materials: list[dict[str, Any]]
) -> str:
    material_ids = {material["material_id"] for material in materials}
    legacy_ids = {material["id"] for material in legacy_materials}
    occupied_ids = material_ids | legacy_ids
    numbers: list[int] = []
    for material_id in occupied_ids:
        match = MATERIAL_ID_PATTERN.fullmatch(material_id)
        if match:
            numbers.append(int(match.group(1)))
    candidate = max(numbers, default=0) + 1
    while f"material-{candidate:04d}" in occupied_ids:
        candidate += 1
    return f"material-{candidate:04d}"


def register_material(
    root: Path,
    source: Path,
    material_type: str,
    target_id: str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """Index a source file, reusing hashes and records where possible.

    The source is only opened for reading.  The workspace retains the source's
    canonical absolute path and metadata, never its bytes.
    """

    if not isinstance(material_type, str) or not material_type:
        raise ValueError("material_type must be a non-empty string")
    if target_id is not None and (
        not isinstance(target_id, str) or not _valid_target_name(target_id)
    ):
        raise ValueError("target_id must be a direct <company>-<role>-<YYYYMMDD> name")
    timestamp = now if now is not None else _default_now()
    try:
        datetime.fromisoformat(timestamp)
    except (TypeError, ValueError) as exc:
        raise ValueError("now must be an ISO date/time") from exc

    source_path = Path(source).expanduser().resolve()
    if not source_path.is_file():
        raise ValueError(f"source must be an existing regular file: {source_path}")
    digest = sha256_file(source_path)
    metadata = source_path.stat()
    workspace = locate_workspace(root)
    index_path = workspace / "materials/index.json"
    index = _load_index(index_path)
    materials: list[dict[str, Any]] = index["materials"]
    legacy_materials: list[dict[str, Any]] = index["legacy_materials"]
    canonical_path = str(source_path)

    for material in materials:
        if material["path"] == canonical_path and material["sha256"] == digest:
            return {
                "status": "unchanged",
                "material_id": material["material_id"],
                "material": material,
            }
    for material in materials:
        if material["sha256"] == digest:
            return {
                "status": "duplicate",
                "material_id": material["material_id"],
                "material": material,
            }

    material = {
        "material_id": _next_material_id(materials, legacy_materials),
        "type": material_type,
        "path": canonical_path,
        "sha256": digest,
        "size": metadata.st_size,
        "mtime_ns": metadata.st_mtime_ns,
        "imported_at": timestamp,
        "updated_at": timestamp,
        "target_id": target_id,
        "parse_status": "indexed",
        "source_reliability": "direct",
    }
    materials.append(material)
    _atomic_write_json(index_path, index)
    return {
        "status": "registered",
        "material_id": material["material_id"],
        "material": material,
    }
