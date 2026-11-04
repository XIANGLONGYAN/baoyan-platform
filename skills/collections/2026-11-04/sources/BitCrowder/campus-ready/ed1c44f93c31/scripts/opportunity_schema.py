#!/usr/bin/env python3
"""Strict, deterministic records and storage for public job opportunities."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

if __package__:
    from .workspace_state import (
        _atomic_write_json,
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
    )
else:
    from workspace_state import (
        _atomic_write_json,
        ensure_workspace_directory,
        exclusive_file_lock,
        locate_workspace,
    )


JOB_FIELDS = {
    "schema_version",
    "job_id",
    "source_id",
    "source",
    "source_job_id",
    "canonical_url",
    "company",
    "title",
    "locations",
    "employment_type",
    "graduation_window",
    "requirements",
    "responsibilities",
    "application_deadline",
    "retrieved_at",
    "content_sha256",
    "source_status",
}
SOURCE_STATUSES = {"verified", "partial", "blocked", "failed"}
RUN_STATUSES = {"running", "completed", "partial", "failed"}
RUN_SOURCE_STATUSES = {"pending", "running", "verified", "partial", "blocked", "failed"}
JOB_ID_PATTERN = re.compile(r"^job-[0-9a-f]{16}$")
SCAN_RUN_PATTERN = re.compile(r"^scan-[0-9]{8}T[0-9]{6}-[0-9a-f]{8}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SCORE_FIELDS = {
    "schema_version", "job_id", "scoring_rule_version", "match_score",
    "score_range", "evidence_coverage", "confidence", "hard_gate", "gates",
    "recommendation", "ranked", "near_tie", "subscores", "jd_evidence",
    "claim_ids", "gaps", "unknowns", "status", "scored_at", "next_action",
}


def _aware(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a timezone-aware ISO date/time")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a timezone-aware ISO date/time") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must be a timezone-aware ISO date/time")
    return value


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _string(value: object, label: str, *, nullable: bool = False) -> str | None:
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return " ".join(value.split())


def _strings(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ValueError(f"{label} must contain non-empty strings")
    normalized = [" ".join(item.split()) for item in value]
    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{label} must not contain duplicates")
    return normalized


def _https_url(value: object) -> str:
    raw = _string(value, "canonical_url")
    assert isinstance(raw, str)
    parts = urlsplit(raw)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("canonical_url must be a public HTTPS URL without credentials")
    return urlunsplit(("https", parts.netloc.lower(), parts.path or "/", parts.query, ""))


def normalize_job(
    raw_job: dict[str, object], source_snapshot: dict[str, object]
) -> dict[str, object]:
    """Normalize one adapter record without inferring missing facts."""

    if not isinstance(raw_job, dict) or not isinstance(source_snapshot, dict):
        raise ValueError("job and source snapshot must be objects")
    source_id = _string(source_snapshot.get("source_id"), "source_id")
    source = _string(source_snapshot.get("source"), "source")
    source_job_id = _string(
        source_snapshot.get("source_job_id"), "source_job_id", nullable=True
    )
    retrieved_at = _aware(source_snapshot.get("retrieved_at"), "retrieved_at")
    source_status = source_snapshot.get("source_status")
    if source_status not in SOURCE_STATUSES:
        raise ValueError("source_status is invalid")
    canonical_url = _https_url(raw_job.get("canonical_url"))
    content = {
        "canonical_url": canonical_url,
        "company": _string(raw_job.get("company"), "company"),
        "title": _string(raw_job.get("title"), "title"),
        "locations": _strings(raw_job.get("locations", []), "locations"),
        "employment_type": _string(
            raw_job.get("employment_type"), "employment_type", nullable=True
        ),
        "graduation_window": _string(
            raw_job.get("graduation_window"), "graduation_window", nullable=True
        ),
        "requirements": _strings(raw_job.get("requirements", []), "requirements"),
        "responsibilities": _strings(
            raw_job.get("responsibilities", []), "responsibilities"
        ),
        "application_deadline": _string(
            raw_job.get("application_deadline"), "application_deadline", nullable=True
        ),
    }
    content_sha256 = hashlib.sha256(canonical_json_bytes(content)).hexdigest()
    stable_identity = source_job_id or canonical_url
    job_id = "job-" + hashlib.sha256(
        f"{source_id}\0{stable_identity}".encode("utf-8")
    ).hexdigest()[:16]
    return {
        "schema_version": 1,
        "job_id": job_id,
        "source_id": source_id,
        "source": source,
        "source_job_id": source_job_id,
        **content,
        "retrieved_at": retrieved_at,
        "content_sha256": content_sha256,
        "source_status": source_status,
    }


def validate_job(job: object) -> dict[str, object]:
    if not isinstance(job, dict) or set(job) != JOB_FIELDS:
        raise ValueError("job record has unexpected or missing fields")
    if job.get("schema_version") != 1 or type(job.get("schema_version")) is not int:
        raise ValueError("job schema_version must be integer 1")
    if not isinstance(job.get("job_id"), str) or not JOB_ID_PATTERN.fullmatch(job["job_id"]):
        raise ValueError("job_id is invalid")
    if not isinstance(job.get("content_sha256"), str) or not SHA256_PATTERN.fullmatch(job["content_sha256"]):
        raise ValueError("content_sha256 is invalid")
    normalized = normalize_job(
        {key: job[key] for key in (
            "canonical_url", "company", "title", "locations", "employment_type",
            "graduation_window", "requirements", "responsibilities", "application_deadline"
        )},
        {
            "source_id": job["source_id"],
            "source": job["source"],
            "source_job_id": job["source_job_id"],
            "retrieved_at": job["retrieved_at"],
            "source_status": job["source_status"],
        },
    )
    if normalized != job:
        raise ValueError("job identity or content hash is not canonical")
    return job


def validate_scan_run(run: object) -> dict[str, object]:
    fields = {
        "schema_version", "scan_run_id", "status", "started_at", "updated_at",
        "completed_at", "verified_job_count", "sources"
    }
    if not isinstance(run, dict) or set(run) != fields:
        raise ValueError("E_SCAN_SCHEMA: scan run fields are invalid")
    if type(run.get("schema_version")) is not int or run["schema_version"] != 1:
        raise ValueError("E_SCAN_SCHEMA: schema_version must be integer 1")
    if not isinstance(run.get("scan_run_id"), str) or not SCAN_RUN_PATTERN.fullmatch(run["scan_run_id"]):
        raise ValueError("E_SCAN_ID: scan_run_id is invalid")
    if run.get("status") not in RUN_STATUSES:
        raise ValueError("E_SCAN_STATUS: scan run status is invalid")
    _aware(run.get("started_at"), "started_at")
    _aware(run.get("updated_at"), "updated_at")
    if run.get("completed_at") is not None:
        _aware(run["completed_at"], "completed_at")
    if type(run.get("verified_job_count")) is not int or run["verified_job_count"] < 0:
        raise ValueError("E_SCAN_COUNT: verified_job_count is invalid")
    sources = run.get("sources")
    if not isinstance(sources, list):
        raise ValueError("E_SCAN_SOURCES: sources must be a list")
    seen: set[str] = set()
    source_fields = {"source_id", "status", "cursor", "pages_completed", "job_count", "error_code"}
    for index, source in enumerate(sources):
        if not isinstance(source, dict) or set(source) != source_fields:
            raise ValueError(f"E_SCAN_SOURCE: sources[{index}] fields are invalid")
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id or source_id in seen:
            raise ValueError(f"E_SCAN_SOURCE: sources[{index}].source_id is invalid")
        seen.add(source_id)
        if source.get("status") not in RUN_SOURCE_STATUSES:
            raise ValueError(f"E_SCAN_STATUS: sources[{index}].status is invalid")
        for count in ("pages_completed", "job_count"):
            if type(source.get(count)) is not int or source[count] < 0:
                raise ValueError(f"E_SCAN_COUNT: sources[{index}].{count} is invalid")
        cursor = source.get("cursor")
        if cursor is not None:
            if (
                not isinstance(cursor, dict)
                or set(cursor) != {"source_id", "page"}
                or cursor.get("source_id") != source_id
                or type(cursor.get("page")) is not int
                or cursor["page"] < 1
            ):
                raise ValueError(f"E_SCAN_CURSOR: sources[{index}].cursor is invalid")
        error_code = source.get("error_code")
        if error_code is not None and (not isinstance(error_code, str) or not error_code):
            raise ValueError(f"E_SCAN_ERROR: sources[{index}].error_code is invalid")
    return run


def validate_score(score: object) -> dict[str, object]:
    if not isinstance(score, dict) or set(score) != SCORE_FIELDS:
        raise ValueError("score record has unexpected or missing fields")
    if type(score.get("schema_version")) is not int or score["schema_version"] != 1:
        raise ValueError("score schema_version must be integer 1")
    if not isinstance(score.get("job_id"), str) or not JOB_ID_PATTERN.fullmatch(score["job_id"]):
        raise ValueError("score job_id is invalid")
    if type(score.get("scoring_rule_version")) is not int or score["scoring_rule_version"] != 1:
        raise ValueError("scoring_rule_version must be integer 1")
    if type(score.get("match_score")) is not int or not 0 <= score["match_score"] <= 100:
        raise ValueError("match_score must be an integer from 0 to 100")
    score_range = score.get("score_range")
    if (
        not isinstance(score_range, list)
        or len(score_range) != 2
        or any(type(value) is not int or not 0 <= value <= 100 for value in score_range)
        or score_range[0] > score_range[1]
        or score_range[0] != score["match_score"]
    ):
        raise ValueError("score_range is invalid")
    coverage = score.get("evidence_coverage")
    if type(coverage) not in {int, float} or isinstance(coverage, bool) or not 0 <= coverage <= 1:
        raise ValueError("evidence_coverage must be numeric from 0 to 1")
    if score.get("confidence") not in {"high", "medium", "low"}:
        raise ValueError("confidence is invalid")
    if score.get("hard_gate") not in {"pass", "unknown", "fail"}:
        raise ValueError("hard_gate is invalid")
    if score.get("recommendation") not in {
        "优先投递", "值得准备", "谨慎考虑", "不建议投递", "硬门槛不符合"
    }:
        raise ValueError("recommendation is invalid")
    for field in ("ranked", "near_tie"):
        if type(score.get(field)) is not bool:
            raise ValueError(f"{field} must be boolean")
    gates = score.get("gates")
    if not isinstance(gates, dict) or set(gates) != {
        "graduation_year", "job_type", "internship_duration", "arrival_date", "location"
    } or any(value not in {"pass", "unknown", "fail"} for value in gates.values()):
        raise ValueError("gates are invalid")
    subscores = score.get("subscores")
    if not isinstance(subscores, dict) or set(subscores) != {
        "capability", "evidence", "eligibility", "preferences", "effort"
    } or any(type(value) is not int or value < 0 for value in subscores.values()):
        raise ValueError("subscores are invalid")
    for field in ("jd_evidence", "claim_ids", "gaps", "unknowns"):
        values = score.get(field)
        if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
            raise ValueError(f"{field} must contain strings")
    if score.get("status") != "scored":
        raise ValueError("score status must be scored")
    _aware(score.get("scored_at"), "scored_at")
    if not isinstance(score.get("next_action"), str) or not score["next_action"]:
        raise ValueError("next_action must be non-empty")
    return score


def _load_jobs(path: Path) -> list[dict[str, object]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"jobs index cannot be read: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"schema_version", "jobs"}
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != 1
        or not isinstance(payload.get("jobs"), list)
    ):
        raise ValueError("jobs index envelope is invalid")
    jobs = [validate_job(job) for job in payload["jobs"]]
    ids = [job["job_id"] for job in jobs]
    if len(ids) != len(set(ids)):
        raise ValueError("jobs index contains duplicate job IDs")
    return jobs


def upsert_jobs(root: Path, jobs: list[dict[str, object]]) -> dict[str, int]:
    """Upsert current job records and append immutable content snapshots."""

    if not isinstance(jobs, list):
        raise ValueError("jobs must be a list")
    validated = [validate_job(job) for job in jobs]
    incoming_ids = [job["job_id"] for job in validated]
    if len(incoming_ids) != len(set(incoming_ids)):
        raise ValueError("incoming jobs contain duplicate IDs")
    workspace = locate_workspace(Path(root))
    opportunities = workspace / "opportunities"
    ensure_workspace_directory(workspace, opportunities, label="opportunities")
    lock_path = opportunities / ".opportunity-index.lock"
    created = 0
    with exclusive_file_lock(lock_path, workspace=workspace):
        index_path = opportunities / "jobs.json"
        existing = {job["job_id"]: job for job in _load_jobs(index_path)}
        snapshots_root = opportunities / "snapshots"
        ensure_workspace_directory(workspace, snapshots_root, label="snapshots")
        for job in validated:
            job_id = str(job["job_id"])
            job_snapshots = snapshots_root / job_id
            ensure_workspace_directory(
                workspace, job_snapshots, label="job snapshots", create=True
            )
            snapshot = job_snapshots / f"{job['content_sha256']}.json"
            if not snapshot.exists():
                _atomic_write_json(snapshot, job)
                created += 1
            existing[job_id] = job
        ordered = [existing[job_id] for job_id in sorted(existing)]
        _atomic_write_json(index_path, {"schema_version": 1, "jobs": ordered})
    return {"jobs_upserted": len(validated), "snapshots_created": created}


def validate_opportunity_workspace(workspace: Path) -> list[str]:
    """Validate optional opportunity indexes without reading remote bodies."""

    errors: list[str] = []
    jobs_path = Path(workspace) / "opportunities/jobs.json"
    job_ids: set[str] = set()
    if jobs_path.is_file():
        try:
            jobs = _load_jobs(jobs_path)
            job_ids = {str(job["job_id"]) for job in jobs}
        except (OSError, ValueError) as exc:
            errors.append(f"E_OPPORTUNITY_SCHEMA: opportunities/jobs.json: {exc}")
    scores_path = Path(workspace) / "opportunities/scores.json"
    if scores_path.is_file():
        try:
            payload = json.loads(scores_path.read_text(encoding="utf-8"))
            if (
                not isinstance(payload, dict)
                or set(payload) != {"schema_version", "scores"}
                or type(payload.get("schema_version")) is not int
                or payload["schema_version"] != 1
                or not isinstance(payload.get("scores"), list)
            ):
                raise ValueError("scores index envelope is invalid")
            scores = [validate_score(score) for score in payload["scores"]]
            ids = [str(score["job_id"]) for score in scores]
            if len(ids) != len(set(ids)):
                raise ValueError("scores index contains duplicate job IDs")
            dangling = sorted(set(ids) - job_ids)
            if dangling:
                raise ValueError(f"scores reference unknown job IDs: {dangling}")
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            errors.append(f"E_OPPORTUNITY_SCHEMA: opportunities/scores.json: {exc}")
    runs = Path(workspace) / "opportunities/scan-runs"
    if runs.is_dir():
        for path in sorted(runs.glob("*.json")):
            try:
                validate_scan_run(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                errors.append(f"E_OPPORTUNITY_SCHEMA: {path.relative_to(workspace)}: {exc}")
    return errors
