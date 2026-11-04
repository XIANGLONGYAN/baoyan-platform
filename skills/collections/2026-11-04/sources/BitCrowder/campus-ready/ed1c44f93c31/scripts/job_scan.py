#!/usr/bin/env python3
"""Persisted, resumable orchestration for public job-board scans."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Any

if __package__:
    from .init_workspace import ensure_opportunity_workspace
    from .job_sources import detect_source, scan_source
    from .opportunity_schema import canonical_json_bytes, normalize_job, upsert_jobs, validate_scan_run
    from .safe_http import SafeHttpClient, SafeHttpError
    from .workspace_state import _atomic_write_json, atomic_update_state, load_workspace_state, locate_workspace
else:
    from init_workspace import ensure_opportunity_workspace
    from job_sources import detect_source, scan_source
    from opportunity_schema import canonical_json_bytes, normalize_job, upsert_jobs, validate_scan_run
    from safe_http import SafeHttpClient, SafeHttpError
    from workspace_state import _atomic_write_json, atomic_update_state, load_workspace_state, locate_workspace


def _now(value: str | None) -> str:
    result = value or datetime.now().astimezone().isoformat(timespec="seconds")
    parsed = datetime.fromisoformat(result)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("scan time must be timezone-aware")
    return result


def _run_id(now: str, source_ids: list[str]) -> str:
    stamp = datetime.fromisoformat(now).strftime("%Y%m%dT%H%M%S")
    digest = hashlib.sha256(canonical_json_bytes(source_ids)).hexdigest()[:8]
    return f"scan-{stamp}-{digest}"


def _source_state(source_id: str) -> dict[str, object]:
    return {
        "source_id": source_id,
        "status": "pending",
        "cursor": None,
        "pages_completed": 0,
        "job_count": 0,
        "error_code": None,
    }


def _load_run(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"E_SCAN_READ: cannot read scan run: {exc}") from exc
    return validate_scan_run(payload)


def _job_count(workspace: Path) -> int:
    payload = json.loads(
        (workspace / "opportunities/jobs.json").read_text(encoding="utf-8")
    )
    return len(payload["jobs"])


def _configured_sources(workspace: Path) -> list[dict[str, str]]:
    path = workspace / "opportunities/sources.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"E_SOURCE_CONFIG: cannot read sources.json: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"schema_version", "sources"}
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != 1
        or not isinstance(payload.get("sources"), list)
    ):
        raise ValueError("E_SOURCE_CONFIG: sources.json envelope is invalid")
    required = {"source_id", "source_type", "url", "fetch_url", "company", "enabled"}
    enabled: list[dict[str, str]] = []
    for index, record in enumerate(payload["sources"]):
        if not isinstance(record, dict) or set(record) != required:
            raise ValueError(f"E_SOURCE_CONFIG: sources[{index}] fields are invalid")
        for field in required - {"enabled"}:
            if not isinstance(record.get(field), str) or not record[field]:
                raise ValueError(f"E_SOURCE_CONFIG: sources[{index}].{field} is invalid")
        if type(record.get("enabled")) is not bool:
            raise ValueError(f"E_SOURCE_CONFIG: sources[{index}].enabled is invalid")
        if record["enabled"]:
            enabled.append({key: value for key, value in record.items() if key != "enabled"})
    return enabled


def _save_detected_sources(workspace: Path, detected: list[dict[str, str]]) -> None:
    path = workspace / "opportunities/sources.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"E_SOURCE_CONFIG: cannot read sources.json: {exc}") from exc
    existing = payload.get("sources") if isinstance(payload, dict) else None
    if not isinstance(existing, list):
        raise ValueError("E_SOURCE_CONFIG: sources.json sources must be a list")
    records = {
        record.get("source_id"): record
        for record in existing
        if isinstance(record, dict) and isinstance(record.get("source_id"), str)
    }
    for source in detected:
        records[source["source_id"]] = {**source, "enabled": True}
    _atomic_write_json(
        path,
        {"schema_version": 1, "sources": [records[key] for key in sorted(records)]},
    )


def scan_jobs(
    root: Path,
    sources: list[dict[str, object]],
    *,
    resume_run_id: str | None = None,
    client: SafeHttpClient | None = None,
    now: str | None = None,
) -> dict[str, object]:
    if not isinstance(sources, list):
        raise ValueError("sources must be a list")
    timestamp = _now(now)
    workspace = locate_workspace(Path(root))
    ensure_opportunity_workspace(workspace)
    if sources:
        detected = []
        for position, source in enumerate(sources):
            if not isinstance(source, dict) or not isinstance(source.get("url"), str):
                raise ValueError(f"sources[{position}].url must be a non-empty string")
            detected.append(detect_source(source["url"]))
        _save_detected_sources(workspace, detected)
    else:
        detected = _configured_sources(workspace)
    if not detected:
        return {
            "status": "needs_input",
            "deliverable": {},
            "source_limits": ["没有 URL、公司或已启用来源时不会猜测扫描范围。"],
            "questions": ["你想扫描哪些公司或公开招聘页？"],
        }
    source_ids = [source["source_id"] for source in detected]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("sources contain duplicates")
    run_id = resume_run_id or _run_id(timestamp, source_ids)
    run_path = workspace / "opportunities/scan-runs" / f"{run_id}.json"
    if resume_run_id:
        run = _load_run(run_path)
        if [item["source_id"] for item in run["sources"]] != source_ids:
            raise ValueError("E_SCAN_SOURCE_MISMATCH: resume sources changed")
        run["status"] = "running"
        run["completed_at"] = None
        run["updated_at"] = timestamp
    else:
        run = {
            "schema_version": 1,
            "scan_run_id": run_id,
            "status": "running",
            "started_at": timestamp,
            "updated_at": timestamp,
            "completed_at": None,
            "verified_job_count": 0,
            "sources": [_source_state(source_id) for source_id in source_ids],
        }
        validate_scan_run(run)
        _atomic_write_json(run_path, run)

    transport = client or SafeHttpClient()
    for source, state in zip(detected, run["sources"]):
        if state["status"] == "verified":
            continue
        state["status"] = "running"
        state["error_code"] = None
        run["updated_at"] = timestamp
        _atomic_write_json(run_path, run)
        try:
            result = scan_source(source, transport)
            normalized = []
            for item in result["jobs"]:
                normalized.append(
                    normalize_job(
                        item["job"],
                        {
                            "source_id": source["source_id"],
                            "source": source["source_type"],
                            "source_job_id": item["source_job_id"],
                            "retrieved_at": timestamp,
                            "source_status": result["status"],
                        },
                    )
                )
            if normalized:
                upsert_jobs(workspace, normalized)
            state["status"] = result["status"]
            state["pages_completed"] = 1
            state["job_count"] = len(normalized)
            state["error_code"] = result["error_code"]
        except (SafeHttpError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
            state["status"] = "failed"
            state["error_code"] = str(exc).split(":", 1)[0] or "E_SCAN_FAILED"
        run["verified_job_count"] = _job_count(workspace)
        run["updated_at"] = timestamp
        _atomic_write_json(run_path, run)

    statuses = {state["status"] for state in run["sources"]}
    if statuses == {"verified"}:
        run["status"] = "completed"
    elif run["verified_job_count"]:
        run["status"] = "partial"
    else:
        run["status"] = "failed"
    run["completed_at"] = timestamp
    run["updated_at"] = timestamp
    validate_scan_run(run)
    _atomic_write_json(run_path, run)

    _, state = load_workspace_state(workspace)
    atomic_update_state(
        workspace,
        expected_revision=state["revision"],
        changes={
            "current_scope": "opportunity",
            "current_scan_run_id": run_id,
            "current_workflow": "job_scan",
            "current_step": "scan_complete" if run["status"] == "completed" else "scan_partial",
            "next_action": "查看并排序已验证职位",
        },
        now=timestamp,
    )
    return {
        "status": run["status"],
        "scan_run_id": run_id,
        "verified_job_count": run["verified_job_count"],
        "sources": run["sources"],
        "next_action": "查看并排序已验证职位",
    }
