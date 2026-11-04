#!/usr/bin/env python3
"""Preflight and explicitly migrate a V1 career-prep workspace to V2."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
import uuid

if __package__:
    from .init_workspace import ensure_opportunity_workspace
    from .intake_materials import upgrade_materials_index
    from .validate_workspace import validate_workspace
    from .workspace_state import (
        _atomic_write_json,
        StateConflictError,
        atomic_update_state,
        load_workspace_state,
        locate_workspace,
        new_workspace_state,
        workspace_state_lock,
    )
else:
    from init_workspace import ensure_opportunity_workspace
    from intake_materials import upgrade_materials_index
    from validate_workspace import validate_workspace
    from workspace_state import (
        _atomic_write_json,
        StateConflictError,
        atomic_update_state,
        load_workspace_state,
        locate_workspace,
        new_workspace_state,
        workspace_state_lock,
    )


class MigrationError(RuntimeError):
    """Raised when a workspace cannot be migrated without changing it."""


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    """Replace a file atomically while preserving exact recovery bytes."""

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except BaseException:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _read_state(workspace: Path) -> tuple[dict[str, Any] | None, list[str]]:
    path = workspace / "workspace.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, [f"workspace.json cannot be parsed: {exc}"]
    if not isinstance(payload, dict):
        return None, ["workspace.json must contain an object"]
    return payload, []


def preflight(root: Path) -> dict[str, Any]:
    """Return source version, detected problems and planned changes without writes."""

    workspace = locate_workspace(root)
    state, problems = _read_state(workspace)
    source_version = state.get("schema_version") if state else None
    planned_changes: list[str] = []

    if not problems and type(source_version) is int and source_version == 1:
        problems = validate_workspace(workspace)
        if not problems:
            planned_changes.append("replace workspace.json with V2 revisioned state")
    elif not problems and type(source_version) is int and source_version == 2:
        problems = validate_workspace(workspace)
        if not problems and state is not None:
            if "current_scope" not in state:
                planned_changes.append("add current_scope=target")
            if "current_scan_run_id" not in state:
                planned_changes.append("add current_scan_run_id=null")
            if not (workspace / "opportunities/scan-runs").is_dir():
                planned_changes.append("add opportunity workspace layout")
    elif not problems:
        problems.append(f"unsupported schema version {source_version!r}")

    return {
        "workspace": str(workspace),
        "source_version": source_version,
        "problems": problems,
        "planned_changes": planned_changes,
    }


def _timestamp_for_filename(value: str) -> str:
    return value.replace("-", "").replace(":", "")


def _copy_v1_recovery(source: Path, workspace: Path, now: str) -> Path:
    recovery = workspace / ".recovery"
    recovery.mkdir(exist_ok=True)
    destination = recovery / f"v1-{_timestamp_for_filename(now)}.json"
    suffix = 1
    while destination.exists():
        destination = recovery / f"v1-{_timestamp_for_filename(now)}-{suffix:02d}.json"
        suffix += 1
    with source.open("rb") as input_handle, destination.open("xb") as output_handle:
        shutil.copyfileobj(input_handle, output_handle)
    return destination


def _upgrade_v2_opportunity(workspace: Path, now: str | None) -> dict[str, Any]:
    """Idempotently add the opportunity extension to an existing V2 workspace."""

    created = ensure_opportunity_workspace(workspace)
    for _ in range(2):
        _, state = load_workspace_state(workspace)
        changes: dict[str, Any] = {}
        if "current_scope" not in state:
            changes["current_scope"] = "target"
        if "current_scan_run_id" not in state:
            changes["current_scan_run_id"] = None
        if not changes:
            return {
                "status": "migrated_opportunity" if created else "already_v2",
                "workspace": str(workspace),
                "created": created,
            }
        try:
            updated = atomic_update_state(
                workspace,
                expected_revision=state["revision"],
                changes=changes,
                now=now,
            )
        except StateConflictError:
            continue
        return {
            "status": "migrated_opportunity",
            "workspace": str(workspace),
            "created": created,
            "state": updated,
        }
    raise MigrationError("workspace changed repeatedly during opportunity migration")


def migrate_workspace(root: Path, now: str | None = None) -> dict[str, Any]:
    """Validate V1, back it up, validate V2, and atomically replace its state."""

    workspace = locate_workspace(root)
    initial_inspection = preflight(workspace)
    initial_version = initial_inspection["source_version"]
    if initial_inspection["problems"]:
        raise MigrationError("; ".join(initial_inspection["problems"]))
    if type(initial_version) is int and initial_version == 2:
        return _upgrade_v2_opportunity(workspace, now)
    if type(initial_version) is not int or initial_version != 1:
        raise MigrationError(f"unsupported schema version {initial_version!r}")

    with workspace_state_lock(workspace):
        inspection = preflight(workspace)
        source_version = inspection["source_version"]
        if inspection["problems"]:
            raise MigrationError("; ".join(inspection["problems"]))
        if type(source_version) is int and source_version == 2:
            return {"status": "already_v2", "workspace": inspection["workspace"]}
        if type(source_version) is not int or source_version != 1:
            raise MigrationError(f"unsupported schema version {source_version!r}")

        source_path = workspace / "workspace.json"
        source_state_bytes = source_path.read_bytes()
        source_state, source_errors = _read_state(workspace)
        if source_errors or source_state is None:
            raise MigrationError("; ".join(source_errors))
        timestamp = (
            now
            if now is not None
            else datetime.now().astimezone().isoformat(timespec="seconds")
        )
        v2_state = new_workspace_state(
            language=source_state["language"],
            workspace_id="workspace-" + uuid.uuid4().hex[:12],
            now=timestamp,
        )
        v2_state["current_target"] = source_state["current_target"]
        v2_state["current_workflow"] = source_state["current_stage"]
        v2_state["next_action"] = source_state["next_action"]
        index_path = workspace / "materials/index.json"
        try:
            source_index_bytes = index_path.read_bytes()
            v1_material_index = json.loads(index_path.read_text(encoding="utf-8"))
            v2_material_index = upgrade_materials_index(v1_material_index)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            raise MigrationError(f"materials/index.json cannot be migrated: {exc}") from exc

        with tempfile.TemporaryDirectory(
            dir=workspace.parent, prefix=".workspace-migration-"
        ) as temporary_directory:
            temporary_workspace = Path(temporary_directory) / "career-prep"
            shutil.copytree(
                workspace,
                temporary_workspace,
                ignore=shutil.ignore_patterns(".recovery"),
            )
            _atomic_write_json(temporary_workspace / "workspace.json", v2_state)
            _atomic_write_json(
                temporary_workspace / "materials/index.json", v2_material_index
            )
            errors = validate_workspace(temporary_workspace)
            if errors:
                raise MigrationError("V2 validation failed: " + "; ".join(errors))

        recovery = _copy_v1_recovery(source_path, workspace, timestamp)
        try:
            _atomic_write_json(index_path, v2_material_index)
            _atomic_write_json(source_path, v2_state)
        except OSError as exc:
            try:
                _atomic_write_bytes(index_path, source_index_bytes)
                _atomic_write_bytes(source_path, source_state_bytes)
            except OSError as rollback_error:
                raise MigrationError(
                    "migration replacement failed and rollback failed: "
                    f"{rollback_error}"
                ) from exc
            raise MigrationError(f"migration state replacement failed: {exc}") from exc
        ensure_opportunity_workspace(workspace)
        return {
            "status": "migrated",
            "workspace": str(workspace),
            "recovery": str(recovery),
            "state": v2_state,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Preflight or migrate a career-prep workspace.")
    parser.add_argument("root", nargs="?", default=".", help="Workspace or project root")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Inspect without writing")
    action.add_argument("--apply", action="store_true", help="Migrate a valid V1 workspace")
    args = parser.parse_args()

    if args.check:
        result = preflight(Path(args.root))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if not result["problems"] else 1
    try:
        result = migrate_workspace(Path(args.root))
    except MigrationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
