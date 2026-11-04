#!/usr/bin/env python3
"""Transactionally freeze one explicitly selected opportunity into a target."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

if __package__:
    from .artifact_schema import validate_artifact
    from .opportunity_schema import validate_job
    from .workspace_state import (
        _atomic_write_json,
        load_workspace_state,
        locate_workspace,
        workspace_state_lock,
    )
else:
    from artifact_schema import validate_artifact
    from opportunity_schema import validate_job
    from workspace_state import (
        _atomic_write_json,
        load_workspace_state,
        locate_workspace,
        workspace_state_lock,
    )


class SelectionError(RuntimeError):
    """Raised when selection cannot publish one complete target."""


def _before_commit(workspace: Path, expected_revision: int) -> None:
    """Test hook executed before the state lock is acquired."""


def _load_jobs(workspace: Path) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads(
            (workspace / "opportunities/jobs.json").read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SelectionError(f"E_SELECTION_INDEX: cannot read jobs index: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SelectionError("E_SELECTION_INDEX: jobs index is invalid")
    jobs: dict[str, dict[str, Any]] = {}
    try:
        for record in payload["jobs"]:
            job = validate_job(record)
            if job["job_id"] in jobs:
                raise ValueError("duplicate job ID")
            jobs[str(job["job_id"])] = job
    except ValueError as exc:
        raise SelectionError(f"E_SELECTION_INDEX: {exc}") from exc
    return jobs


def _verify_snapshot(workspace: Path, job: dict[str, Any]) -> None:
    path = (
        workspace
        / "opportunities/snapshots"
        / str(job["job_id"])
        / f"{job['content_sha256']}.json"
    )
    try:
        before = path.stat()
        payload = json.loads(path.read_text(encoding="utf-8"))
        after = path.stat()
        validate_job(payload)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise SelectionError(f"E_SELECTION_SNAPSHOT: snapshot is invalid: {exc}") from exc
    if (
        (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
        or payload != job
    ):
        raise SelectionError("E_SELECTION_SNAPSHOT: snapshot changed or mismatches index")


def _component(value: str, fallback: str) -> str:
    normalized = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value)
    return normalized[:48] or fallback


def _next_target_identity(
    workspace: Path, job: dict[str, Any], now: str
) -> tuple[str, str, str]:
    stamp = datetime.fromisoformat(now).strftime("%Y%m%d")
    company = _component(job["company"], "公司")
    role_base = _component(job["title"], "岗位")
    role = role_base
    candidate = f"{company}-{role}-{stamp}"
    suffix = 2
    while (workspace / "targets" / candidate).exists():
        role = f"{role_base}{suffix}"
        candidate = f"{company}-{role}-{stamp}"
        suffix += 1
    return candidate, company, role


def _score_version(workspace: Path, job_id: str) -> int | None:
    try:
        payload = json.loads(
            (workspace / "opportunities/scores.json").read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    for score in payload.get("scores", []) if isinstance(payload, dict) else []:
        if isinstance(score, dict) and score.get("job_id") == job_id:
            version = score.get("scoring_rule_version")
            return version if type(version) is int else None
    return None


def select_job(
    root: Path, job_id: str, *, now: str | None = None
) -> dict[str, object]:
    if not isinstance(job_id, str) or not job_id:
        raise SelectionError("E_SELECTION_JOB: an explicit job ID is required")
    timestamp = now or datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        parsed_now = datetime.fromisoformat(timestamp)
    except ValueError as exc:
        raise SelectionError("E_SELECTION_TIME: invalid time") from exc
    if parsed_now.tzinfo is None or parsed_now.utcoffset() is None:
        raise SelectionError("E_SELECTION_TIME: time must include a timezone")
    workspace = locate_workspace(Path(root))
    _, initial_state = load_workspace_state(workspace)
    expected_revision = initial_state["revision"]
    jobs = _load_jobs(workspace)
    job = jobs.get(job_id)
    if job is None:
        raise SelectionError(f"E_SELECTION_JOB: unknown job '{job_id}'")
    _verify_snapshot(workspace, job)
    target_id, target_company, target_role = _next_target_identity(
        workspace, job, timestamp
    )

    runtime = workspace / ".runtime"
    runtime.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".target-stage-", dir=runtime))
    final = workspace / "targets" / target_id
    published = False
    try:
        (stage / "jd").mkdir()
        (stage / "submitted-materials").mkdir()
        (stage / "outputs/cover-letters").mkdir(parents=True)
        (stage / "outputs/ats-resumes").mkdir(parents=True)
        target = {
            "id": target_id,
            "company": target_company,
            "role": target_role,
            "date": datetime.fromisoformat(timestamp).strftime("%Y%m%d"),
            "capability_ids": [],
            "source_material_ids": [],
            "status": "active",
        }
        target_errors = validate_artifact("target", target)
        if target_errors:
            raise SelectionError("E_SELECTION_TARGET: " + "; ".join(target_errors))
        _atomic_write_json(stage / "target.json", {"schema_version": 1, "target": target})
        _atomic_write_json(stage / "jd/job.json", job)
        _atomic_write_json(
            stage / "jd/source.json",
            {
                "schema_version": 1,
                "source_job_id": job_id,
                "upstream_job_id": job["source_job_id"],
                "canonical_url": job["canonical_url"],
                "retrieved_at": job["retrieved_at"],
                "content_sha256": job["content_sha256"],
                "scoring_rule_version": _score_version(workspace, job_id),
            },
        )

        _before_commit(workspace, expected_revision)
        with workspace_state_lock(workspace):
            _, current_state = load_workspace_state(workspace)
            if current_state["revision"] != expected_revision:
                raise SelectionError(
                    f"E_SELECTION_CONFLICT: expected revision {expected_revision}, "
                    f"found {current_state['revision']}"
                )
            current_job = _load_jobs(workspace).get(job_id)
            if current_job != job:
                raise SelectionError("E_SELECTION_CONFLICT: job index changed")
            _verify_snapshot(workspace, job)
            if final.exists():
                raise SelectionError("E_SELECTION_CONFLICT: target name was allocated")
            os.replace(stage, final)
            published = True
            updated = dict(current_state)
            updated.update(
                {
                    "revision": expected_revision + 1,
                    "current_scope": "target",
                    "current_target": target_id,
                    "current_workflow": "resume_tailor",
                    "current_step": "target_selected",
                    "next_action": "核对冻结 JD 并选择申请材料",
                    "updated_at": timestamp,
                }
            )
            recovery = workspace / ".recovery"
            recovery.mkdir(exist_ok=True)
            snapshot = recovery / f"workspace-r{expected_revision:06d}.json"
            if not snapshot.exists():
                _atomic_write_json(snapshot, current_state)
            try:
                _atomic_write_json(workspace / "workspace.json", updated)
            except BaseException:
                os.replace(final, stage)
                published = False
                raise
        return {
            "status": "selected",
            "target_id": target_id,
            "job_id": job_id,
            "content_sha256": job["content_sha256"],
            "next_action": "核对冻结 JD 并选择申请材料",
        }
    except SelectionError:
        raise
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        raise SelectionError(f"E_SELECTION_IO: {exc}") from exc
    finally:
        if not published and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
