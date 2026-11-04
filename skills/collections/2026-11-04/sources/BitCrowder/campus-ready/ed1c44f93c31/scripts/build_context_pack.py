#!/usr/bin/env python3
"""Build a minimal, ID-only context manifest for one V2 workflow action."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

if __package__:
    from .validate_workspace import QUESTION_STATUSES, _valid_target_name
    from .workspace_state import _atomic_write_json, load_workspace_state
else:
    from validate_workspace import QUESTION_STATUSES, _valid_target_name
    from workspace_state import _atomic_write_json, load_workspace_state


REFERENCE_ROUTES = {
    "resume_review": ("source-boundaries", "resume-workflow"),
    "resume_tailor": ("source-boundaries", "resume-workflow"),
    "story_build": ("source-boundaries", "story-bank"),
    "interview_prepare": ("interview-intelligence", "source-boundaries"),
    "mock_coach": ("mock-interview", "source-boundaries"),
    "mock_real": ("mock-interview", "source-boundaries"),
    "debrief": ("interview-debrief", "source-boundaries"),
    "negotiation": ("negotiation", "source-boundaries"),
}

OPPORTUNITY_REFERENCE_ROUTES = {
    "job_scan": ("job-discovery", "source-boundaries"),
    "job_rank": ("job-ranking", "source-boundaries"),
}

TRACK_REFERENCE = {
    "ai-product": "track-ai-product",
    "product-operations": "track-product-operations",
    "algorithm-data": "track-algorithm-data",
    "software-engineering": "track-software-engineering",
}

STORY_STATUSES = {"ready", "pending", "missing_evidence", "draft"}
STORY_RECORD_FIELDS = {
    "id",
    "target_id",
    "material_ids",
    "claim_ids",
    "status",
    "capability_ids",
}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read context index '{path}': {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"context index '{path}' must contain an object")
    return payload


def _direct_target(workspace: Path, target_id: object) -> str:
    if not isinstance(target_id, str) or not target_id:
        raise ValueError("a V2 context pack requires a current_target")
    if not _valid_target_name(target_id):
        raise ValueError("current_target must be a valid direct target directory name")
    targets = workspace / "targets"
    target = targets / target_id
    if not target.is_dir() or target.resolve().parent != targets.resolve():
        raise ValueError(f"current_target points to missing target '{target_id}'")
    return target_id


def _status_manifest(entries: list[tuple[str, str]]) -> dict[str, str]:
    return {entry_id: status for entry_id, status in entries}


def _active_retracted_claim_ids(events: list[object]) -> set[str]:
    active: set[str] = set()
    for event in events:
        if not isinstance(event, dict):
            continue
        claim_id = event.get("id")
        if not isinstance(claim_id, str) or not claim_id:
            continue
        if event.get("status") == "retracted":
            active.add(claim_id)
        elif event.get("status") == "restored":
            active.discard(claim_id)
    return active


def _id_list(record: dict[str, Any], field: str, label: str) -> list[str]:
    values = record.get(field)
    if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
        raise ValueError(f"{label}.{field} must be a list of non-empty IDs")
    return values


def _linked_stories(
    workspace: Path, target_id: str, material_ids: set[str], claim_ids: set[str]
) -> list[tuple[str, str]]:
    index_path = workspace / "story-bank/index.json"
    if not index_path.is_file():
        return []
    index = _load_json(index_path)
    if (
        set(index) != {"schema_version", "stories"}
        or type(index.get("schema_version")) is not int
        or index.get("schema_version") != 2
        or not isinstance(index.get("stories"), list)
    ):
        raise ValueError("story-bank/index.json must contain schema_version 2 and a stories list")

    selected: list[tuple[str, str]] = []
    for position, story in enumerate(index["stories"]):
        label = f"story-bank/index.json stories[{position}]"
        if not isinstance(story, dict) or set(story) != STORY_RECORD_FIELDS:
            raise ValueError(f"{label} must expose only the structured story metadata fields")
        story_id = story.get("id")
        record_target = story.get("target_id")
        status = story.get("status")
        if not isinstance(story_id, str) or not story_id:
            raise ValueError(f"{label}.id must be a non-empty ID")
        if record_target is not None and (
            not isinstance(record_target, str) or not _valid_target_name(record_target)
        ):
            raise ValueError(f"{label}.target_id must be a valid target ID or null")
        if status not in STORY_STATUSES:
            raise ValueError(f"{label}.status is invalid")
        story_material_ids = _id_list(story, "material_ids", label)
        story_claim_ids = _id_list(story, "claim_ids", label)
        _id_list(story, "capability_ids", label)
        if record_target not in {None, target_id}:
            continue
        if not story_material_ids and not story_claim_ids:
            continue
        if not set(story_material_ids).issubset(material_ids):
            continue
        if not set(story_claim_ids).issubset(claim_ids):
            continue
        selected.append((story_id, status))
    return sorted(selected)


def _declared_ids(
    record: dict[str, Any], fields: tuple[str, ...]
) -> tuple[bool, list[str] | None]:
    declared = False
    values: list[str] = []
    for field in fields:
        if field not in record:
            continue
        declared = True
        value = record[field]
        if field == "source_ref":
            if not isinstance(value, str) or not value:
                return declared, None
            values.append(value)
            continue
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item for item in value
        ):
            return declared, None
        values.extend(value)
    return declared, values


def _linked_questions(
    questions: list[object],
    target_id: str,
    material_ids: set[str],
    claim_ids: set[str],
) -> list[tuple[str, str, str | None]]:
    selected: list[tuple[str, str, str | None]] = []
    for question in questions:
        if not isinstance(question, dict):
            continue
        question_id = question.get("id")
        if not isinstance(question_id, str) or not question_id:
            continue
        record_target = question.get("target_id")
        if record_target not in {None, target_id}:
            continue
        materials_declared, source_material_ids = _declared_ids(
            question, ("material_ids", "source_material_ids", "source_refs", "source_ref")
        )
        claims_declared, question_claim_ids = _declared_ids(question, ("claim_ids",))
        if source_material_ids is None or question_claim_ids is None:
            continue
        if not materials_declared and not claims_declared:
            continue
        if materials_declared and not set(source_material_ids).issubset(material_ids):
            continue
        if claims_declared and not set(question_claim_ids).issubset(claim_ids):
            continue
        status = question.get("answer_status", question.get("status"))
        if not isinstance(status, str) or status not in QUESTION_STATUSES:
            raise ValueError(f"question status is invalid for '{question_id}'")
        track = question.get("track")
        selected.append(
            (
                question_id,
                status,
                track if isinstance(track, str) else None,
            )
        )
    return sorted(selected)


def build_context_pack(root: Path, action: str) -> dict[str, Any]:
    """Write and return a deterministic, ID/status-only pack for *action*."""

    if action not in REFERENCE_ROUTES:
        raise ValueError(f"unknown workflow action '{action}'")
    workspace, state = load_workspace_state(Path(root))
    target_id = _direct_target(workspace, state.get("current_target"))

    materials_index = _load_json(workspace / "materials/index.json")
    material_entries = materials_index.get("materials", [])
    if not isinstance(material_entries, list):
        raise ValueError("materials/index.json 'materials' must be a list")
    materials = sorted(
        (
            (material["material_id"], material["parse_status"])
            for material in material_entries
            if isinstance(material, dict)
            and isinstance(material.get("material_id"), str)
            and isinstance(material.get("parse_status"), str)
            and material.get("target_id") in {None, target_id}
        ),
        key=lambda item: item[0],
    )
    material_ids = {material_id for material_id, _ in materials}

    claims_index = _load_json(workspace / "candidate/claims.json")
    retracted_index = _load_json(workspace / "candidate/retracted-claims.json")
    retracted_ids = _active_retracted_claim_ids(retracted_index.get("claims", []))
    claim_entries = claims_index.get("claims", [])
    if not isinstance(claim_entries, list):
        raise ValueError("candidate/claims.json 'claims' must be a list")
    claims = sorted(
        (
            (claim["id"], "confirmed")
            for claim in claim_entries
            if isinstance(claim, dict)
            and isinstance(claim.get("id"), str)
            and claim.get("status") == "confirmed"
            and claim["id"] not in retracted_ids
        ),
        key=lambda item: item[0],
    )
    claim_ids = {claim_id for claim_id, _ in claims}

    stories = _linked_stories(workspace, target_id, material_ids, claim_ids)
    questions_index = _load_json(workspace / "question-bank/questions.json")
    if (
        set(questions_index) != {"schema_version", "questions"}
        or type(questions_index.get("schema_version")) is not int
        or questions_index.get("schema_version") not in {1, 2}
    ):
        raise ValueError(
            "question-bank/questions.json schema_version must be integer 1 or 2"
        )
    question_entries = questions_index.get("questions", [])
    if not isinstance(question_entries, list):
        raise ValueError("question-bank/questions.json 'questions' must be a list")
    questions = _linked_questions(question_entries, target_id, material_ids, claim_ids)

    references = list(REFERENCE_ROUTES[action])
    for _, _, track in questions:
        track_reference = TRACK_REFERENCE.get(track)
        if track_reference:
            references.append(track_reference)
            break

    payload: dict[str, Any] = {
        "schema_version": 1,
        "action": action,
        "target_id": target_id,
        "material_ids": [material_id for material_id, _ in materials],
        "claim_ids": [claim_id for claim_id, _ in claims],
        "story_ids": [story_id for story_id, _ in stories],
        "question_ids": [question_id for question_id, _, _ in questions],
        "material_statuses": _status_manifest(materials),
        "claim_statuses": _status_manifest(claims),
        "story_statuses": _status_manifest(stories),
        "question_statuses": _status_manifest(
            [(question_id, status) for question_id, status, _ in questions]
        ),
        "references": references[:3],
    }
    runtime = workspace / ".runtime"
    runtime.mkdir(exist_ok=True)
    _atomic_write_json(runtime / "context-pack.json", payload)
    return payload


def _optional_collection(
    path: Path, collection: str
) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    payload = _load_json(path)
    if (
        set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != 1
        or not isinstance(payload.get(collection), list)
    ):
        raise ValueError(
            f"{path.name} must contain schema_version 1 and a {collection} list"
        )
    records: list[dict[str, Any]] = []
    for index, record in enumerate(payload[collection]):
        if not isinstance(record, dict):
            raise ValueError(f"{path.name} {collection}[{index}] must be an object")
        records.append(record)
    return records


def build_opportunity_context_pack(root: Path, action: str) -> dict[str, Any]:
    """Write an ID/status-only context pack that does not require a target."""

    if action not in OPPORTUNITY_REFERENCE_ROUTES:
        raise ValueError(f"unknown opportunity action '{action}'")
    workspace, state = load_workspace_state(Path(root))
    jobs = _optional_collection(workspace / "opportunities/jobs.json", "jobs")
    scores = _optional_collection(workspace / "opportunities/scores.json", "scores")

    job_ids: list[str] = []
    for index, job in enumerate(jobs):
        job_id = job.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise ValueError(f"jobs.json jobs[{index}].job_id must be a non-empty ID")
        job_ids.append(job_id)
    if len(job_ids) != len(set(job_ids)):
        raise ValueError("jobs.json contains duplicate job IDs")

    score_statuses: dict[str, str] = {}
    for index, score in enumerate(scores):
        job_id = score.get("job_id")
        status = score.get("status")
        if not isinstance(job_id, str) or not job_id:
            raise ValueError(f"scores.json scores[{index}].job_id must be a non-empty ID")
        if not isinstance(status, str) or not status:
            raise ValueError(f"scores.json scores[{index}].status must be non-empty")
        score_statuses[job_id] = status

    payload: dict[str, Any] = {
        "schema_version": 1,
        "action": action,
        "scope": "opportunity",
        "target_id": None,
        "scan_run_id": state.get("current_scan_run_id"),
        "source_ids": [],
        "job_ids": sorted(job_ids),
        "score_statuses": dict(sorted(score_statuses.items())),
        "references": list(OPPORTUNITY_REFERENCE_ROUTES[action])[:2],
    }
    sources = _optional_collection(
        workspace / "opportunities/sources.json", "sources"
    )
    source_ids: list[str] = []
    for index, source in enumerate(sources):
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            raise ValueError(
                f"sources.json sources[{index}].source_id must be a non-empty ID"
            )
        source_ids.append(source_id)
    payload["source_ids"] = sorted(source_ids)

    runtime = workspace / ".runtime"
    runtime.mkdir(exist_ok=True)
    _atomic_write_json(runtime / "context-pack.json", payload)
    return payload
