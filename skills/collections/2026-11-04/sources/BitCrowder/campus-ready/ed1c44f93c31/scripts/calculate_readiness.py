#!/usr/bin/env python3
"""Calculate evidence-based readiness without predicting recruiting outcomes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

if __package__:
    from .artifact_schema import (
        ACTION_STATUS_RANK,
        DIMENSION_NAMES,
        USER_STATES,
        invalidated_claim_ids,
        mock_event_history_errors,
        readiness_action_sort_key,
        validate_artifact,
    )
else:
    from artifact_schema import (
        ACTION_STATUS_RANK,
        DIMENSION_NAMES,
        USER_STATES,
        invalidated_claim_ids,
        mock_event_history_errors,
        readiness_action_sort_key,
        validate_artifact,
    )


DIRECT = "可直接使用"
STRENGTHEN = "建议补强"
MISSING = "缺少证据"
UNCOVERED = "尚未覆盖"


def _workspace_root(root: Path) -> Path:
    candidate = Path(root).expanduser().resolve()
    nested = candidate / "career-prep"
    if nested.is_dir() and not (candidate / "workspace.json").is_file():
        return nested
    return candidate


def _load_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.is_file() and default is not None:
        return default
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain an object")
    return payload


def _require_envelope(
    payload: dict[str, Any], version: int, collection: str, label: str
) -> None:
    if (
        set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != version
    ):
        raise ValueError(
            f"{label} schema_version must be integer {version} with only {collection}"
        )


def _selected_target(workspace: Path, target_id: str | None) -> str:
    if target_id is None:
        state = _load_json(workspace / "workspace.json")
        target_id = state.get("current_target")
    if not isinstance(target_id, str) or not target_id:
        raise ValueError("readiness requires a target_id or current_target")
    target_path = workspace / "targets" / target_id
    if not target_path.is_dir() or target_path.resolve().parent != (
        workspace / "targets"
    ).resolve():
        raise ValueError(f"readiness target does not exist: '{target_id}'")
    return target_id


def _record_ids(record: dict[str, Any], *fields: str) -> list[str]:
    values: list[str] = []
    for field in fields:
        if field not in record:
            continue
        raw = record[field]
        if field == "source_ref":
            if isinstance(raw, str) and raw:
                values.append(raw)
            continue
        if isinstance(raw, list):
            values.extend(item for item in raw if isinstance(item, str) and item)
    return list(dict.fromkeys(values))


def _material_index(
    workspace: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, str | None]]:
    payload = _load_json(workspace / "materials/index.json")
    if type(payload.get("schema_version")) is not int or payload.get("schema_version") not in {1, 2}:
        raise ValueError("materials/index.json schema_version must be integer 1 or 2")
    records: dict[str, dict[str, Any]] = {}
    owners: dict[str, str | None] = {}
    for key in ("materials", "legacy_materials"):
        entries = payload.get(key, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            material_id = entry.get("material_id", entry.get("id"))
            if not isinstance(material_id, str) or not material_id:
                continue
            records[material_id] = {**entry, "material_id": material_id}
            owners[material_id] = entry.get("target_id")
    return records, owners


def _story_records(
    workspace: Path, target_id: str, material_owners: dict[str, str | None]
) -> list[dict[str, Any]]:
    payload = _load_json(
        workspace / "story-bank/index.json",
        {"schema_version": 2, "stories": []},
    )
    _require_envelope(payload, 2, "stories", "story-bank/index.json")
    stories = payload.get("stories", [])
    if not isinstance(stories, list):
        raise ValueError("story-bank/index.json stories must be a list")
    selected: list[dict[str, Any]] = []
    for story in stories:
        schema_errors = validate_artifact("story", story)
        if schema_errors:
            raise ValueError(schema_errors[0])
        if story["target_id"] not in {None, target_id}:
            continue
        owner = story["target_id"]
        leaked = any(
            material_id in material_owners
            and material_owners[material_id] not in {None, owner}
            for material_id in _record_ids(story, "material_ids")
        )
        if not leaked:
            selected.append(story)
    return sorted(selected, key=lambda story: str(story.get("id", "")))


def _question_records(
    workspace: Path,
    target_id: str,
    material_owners: dict[str, str | None],
    story_owners: dict[str, str | None],
) -> list[dict[str, Any]]:
    payload = _load_json(workspace / "question-bank/questions.json")
    version = payload.get("schema_version")
    if type(version) is not int or version not in {1, 2} or set(payload) != {
        "schema_version", "questions"
    }:
        raise ValueError(
            "question-bank/questions.json schema_version must be integer 1 or 2"
        )
    questions = payload.get("questions", [])
    if not isinstance(questions, list):
        raise ValueError("question-bank/questions.json questions must be a list")
    selected: list[dict[str, Any]] = []
    seen_question_ids: set[str] = set()
    for question in questions:
        if not isinstance(question, dict):
            raise ValueError("question records must be objects")
        if version == 2:
            schema_errors = validate_artifact("question", question)
            if schema_errors:
                raise ValueError(schema_errors[0])
        question_id = question.get("id")
        if not isinstance(question_id, str) or not question_id:
            raise ValueError("question id must be a non-empty string")
        if question_id in seen_question_ids:
            raise ValueError(f"duplicate question id '{question_id}'")
        seen_question_ids.add(question_id)
        owner = question.get("target_id", target_id)
        if owner not in {None, target_id}:
            continue
        normalized = dict(question)
        normalized.setdefault("target_id", target_id)
        normalized.setdefault("priority", 99)
        normalized.setdefault("story_ids", [])
        normalized.setdefault("claim_ids", [])
        normalized.setdefault("source_material_ids", _record_ids(question, "material_ids", "source_refs", "source_ref"))
        normalized.setdefault("answer_status", question.get("status", "draft"))
        normalized.setdefault(
            "practice_status",
            "practiced" if question.get("status") == "practiced" else "not_started",
        )
        priority = normalized["priority"]
        if type(priority) is not int or priority < 1:
            raise ValueError(f"question '{question.get('id')}' priority must be a positive integer")
        if not isinstance(normalized["answer_status"], str) or normalized["answer_status"] not in {
            "ready", "draft", "pending", "missing_evidence", "已完成", "待补充", "practiced"
        }:
            raise ValueError(f"question '{question.get('id')}' answer_status is invalid")
        if not isinstance(normalized["practice_status"], str) or normalized["practice_status"] not in {
            "not_started", "in_progress", "completed", "practiced"
        }:
            raise ValueError(f"question '{question.get('id')}' practice_status is invalid")
        for field in ("story_ids", "claim_ids", "source_material_ids"):
            if not isinstance(normalized[field], list) or not all(
                isinstance(value, str) and value for value in normalized[field]
            ):
                raise ValueError(f"question '{question.get('id')}' {field} must contain string IDs")
        for story_id in normalized["story_ids"]:
            if story_id not in story_owners:
                raise ValueError(
                    f"E_ARTIFACT_REFERENCE: question '{question_id}' references missing story '{story_id}'"
                )
            if story_owners[story_id] not in {None, owner}:
                raise ValueError(
                    f"E_ARTIFACT_OWNERSHIP: question '{question_id}' cannot reference story '{story_id}'"
                )
        leaked_material = any(
            material_id in material_owners
            and material_owners[material_id] not in {None, owner}
            for material_id in normalized["source_material_ids"]
        )
        if leaked_material:
            continue
        selected.append(normalized)
    return sorted(selected, key=lambda question: str(question.get("id", "")))


def _target_capabilities(workspace: Path, target_id: str, stories: list[dict[str, Any]]) -> list[str]:
    target_path = workspace / "targets" / target_id / "target.json"
    payload = _load_json(target_path, {})
    if payload:
        _require_envelope(payload, 1, "target", "target.json")
    target = payload.get("target", {})
    if target:
        schema_errors = validate_artifact("target", target)
        if schema_errors:
            raise ValueError(schema_errors[0])
    capabilities = target.get("capability_ids", []) if isinstance(target, dict) else []
    if not isinstance(capabilities, list):
        capabilities = []
    if not capabilities:
        capabilities = [
            capability
            for story in stories
            for capability in story.get("capability_ids", [])
            if isinstance(capability, str) and capability
        ]
    return sorted(dict.fromkeys(capabilities))


def _target_source_materials(
    workspace: Path,
    target_id: str,
    material_records: dict[str, dict[str, Any]],
    material_owners: dict[str, str | None],
) -> list[dict[str, Any]]:
    payload = _load_json(workspace / "targets" / target_id / "target.json", {})
    if payload:
        _require_envelope(payload, 1, "target", "target.json")
    target = payload.get("target")
    if not isinstance(target, dict):
        return []
    schema_errors = validate_artifact("target", target)
    if schema_errors:
        raise ValueError(schema_errors[0])
    source_ids = target.get("source_material_ids")
    if not isinstance(source_ids, list):
        raise ValueError("target.source_material_ids must be a list")
    return [
        material_records[material_id]
        for material_id in source_ids
        if material_id in material_records
        and material_owners.get(material_id) in {None, target_id}
    ]


def _completed_practice_ids(
    workspace: Path, target_id: str, question_ids: set[str]
) -> set[str]:
    path = workspace / "targets" / target_id / "mock-events.json"
    payload = _load_json(path, {"schema_version": 1, "events": []})
    if (
        set(payload) != {"schema_version", "events"}
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("events"), list)
    ):
        raise ValueError("mock-events.json envelope is invalid")
    errors = mock_event_history_errors(
        payload["events"],
        expected_target_id=target_id,
        known_question_ids=question_ids,
    )
    if errors:
        raise ValueError(errors[0])
    return {
        event["question_id"]
        for event in payload["events"]
        if event["event_type"] == "reanswer"
    }


def dependency_status(
    record: dict[str, Any],
    invalid_claims: set[str],
    material_statuses: dict[str, str],
    known_claim_ids: set[str],
) -> tuple[str | None, list[str]]:
    claim_ids = _record_ids(record, "claim_ids")
    invalid = sorted(set(claim_ids) & invalid_claims)
    missing_claims = sorted(set(claim_ids) - set(invalid_claims) - known_claim_ids)
    material_ids = _record_ids(
        record, "material_ids", "source_material_ids", "source_refs", "source_ref"
    )
    bad_materials = sorted(
        material_id
        for material_id in material_ids
        if material_statuses.get(material_id) not in {"ready", "indexed", None}
    )
    unknown_materials = sorted(set(material_ids) - set(material_statuses))
    blockers = invalid + missing_claims + bad_materials + unknown_materials
    return (MISSING if blockers else None), blockers


def story_user_status(record: dict[str, Any], dependency: str | None) -> str:
    if dependency:
        return MISSING
    raw = record.get("status")
    if raw == "missing_evidence":
        return MISSING
    if not _record_ids(record, "claim_ids"):
        return UNCOVERED
    if raw in {"ready", "已完成"}:
        return DIRECT
    if raw in {"pending", "draft", "待补充"}:
        return STRENGTHEN
    return UNCOVERED


def question_user_status(
    record: dict[str, Any],
    dependency: str | None,
    story_statuses: dict[str, str],
    claim_backed_ready_stories: set[str],
) -> str:
    if dependency:
        return MISSING
    linked_story_ids = record.get("story_ids", [])
    linked_story_statuses = [story_statuses.get(story_id) for story_id in linked_story_ids]
    if any(status == MISSING for status in linked_story_statuses):
        return MISSING
    raw = record.get("answer_status")
    if raw == "missing_evidence":
        return MISSING
    has_active_own_claims = bool(_record_ids(record, "claim_ids"))
    uses_only_claim_backed_ready_stories = bool(linked_story_ids) and all(
        story_id in claim_backed_ready_stories for story_id in linked_story_ids
    )
    if not has_active_own_claims and not uses_only_claim_backed_ready_stories:
        return UNCOVERED
    if raw in {"ready", "已完成", "practiced"}:
        return DIRECT
    if raw in {"pending", "draft", "待补充"}:
        return STRENGTHEN
    return UNCOVERED


def _aggregate(statuses: list[str]) -> str:
    if not statuses:
        return UNCOVERED
    if MISSING in statuses:
        return MISSING
    if all(status == DIRECT for status in statuses):
        return DIRECT
    if any(status in {DIRECT, STRENGTHEN} for status in statuses):
        return STRENGTHEN
    return UNCOVERED


def _source_status(materials: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not materials:
        return UNCOVERED, ["jd", "submitted_resume"]
    failed = sorted(
        material["material_id"]
        for material in materials
        if material.get("parse_status") == "failed"
    )
    if failed:
        return MISSING, failed
    kinds = [material.get("type") for material in materials]
    has_jd = "jd" in kinds
    has_submitted = any(kind in {"submitted_resume", "submitted_cv"} for kind in kinds)
    missing = []
    if not has_jd:
        missing.append("jd")
    if not has_submitted:
        missing.append("submitted_resume")
    return (DIRECT if not missing else STRENGTHEN), missing


def _overall(dimensions: dict[str, str]) -> str:
    values = list(dimensions.values())
    if MISSING in values:
        return MISSING
    if all(value == DIRECT for value in values):
        return DIRECT
    if STRENGTHEN in values:
        return STRENGTHEN
    return UNCOVERED


def _distinct_story_assignment(
    capabilities: list[str],
    stories: list[dict[str, Any]],
    story_statuses: dict[str, str],
) -> dict[str, str]:
    """Deterministically maximize unique ready-story assignments to capabilities."""

    candidates = {
        capability: sorted(
            story["id"]
            for story in stories
            if story.get("id") in story_statuses
            and story_statuses[story["id"]] == DIRECT
            and capability in story.get("capability_ids", [])
        )
        for capability in capabilities
    }
    story_to_capability: dict[str, str] = {}

    def assign(capability: str, seen_stories: set[str]) -> bool:
        for story_id in candidates[capability]:
            if story_id in seen_stories:
                continue
            seen_stories.add(story_id)
            current = story_to_capability.get(story_id)
            if current is None or assign(current, seen_stories):
                story_to_capability[story_id] = capability
                return True
        return False

    for capability in sorted(capabilities):
        assign(capability, set())
    return {
        capability: story_id
        for story_id, capability in sorted(story_to_capability.items())
    }


def calculate_readiness(root: Path, target_id: str | None = None) -> dict[str, Any]:
    """Return a concise, deterministic readiness view for one direct target."""

    workspace = _workspace_root(Path(root))
    target_id = _selected_target(workspace, target_id)
    claims_payload = _load_json(workspace / "candidate/claims.json")
    claims = claims_payload.get("claims", [])
    if not isinstance(claims, list):
        raise ValueError("candidate/claims.json claims must be a list")
    known_claim_ids = {
        claim["id"]
        for claim in claims
        if isinstance(claim, dict) and isinstance(claim.get("id"), str)
    }
    invalid_claims = invalidated_claim_ids(workspace)
    material_records, material_owners = _material_index(workspace)
    materials = [
        material
        for material_id, material in material_records.items()
        if material_owners.get(material_id) in {None, target_id}
    ]
    material_statuses = {
        material["material_id"]: str(material.get("parse_status", "indexed"))
        for material in materials
    }
    stories = _story_records(workspace, target_id, material_owners)
    all_story_payload = _load_json(
        workspace / "story-bank/index.json", {"schema_version": 2, "stories": []}
    )
    story_owners = {
        story["id"]: story.get("target_id")
        for story in all_story_payload.get("stories", [])
        if isinstance(story, dict) and isinstance(story.get("id"), str)
    }
    questions = _question_records(
        workspace, target_id, material_owners, story_owners
    )

    story_views: dict[str, dict[str, str]] = {}
    story_blockers: dict[str, list[str]] = {}
    claim_backed_ready_stories: set[str] = set()
    for story in stories:
        story_id = story.get("id")
        if not isinstance(story_id, str) or not story_id:
            continue
        dependency, blockers = dependency_status(
            story, invalid_claims, material_statuses, known_claim_ids
        )
        story_views[story_id] = {"status": story_user_status(story, dependency)}
        story_blockers[story_id] = blockers
        if story_views[story_id]["status"] == DIRECT and _record_ids(story, "claim_ids"):
            claim_backed_ready_stories.add(story_id)

    story_statuses = {story_id: view["status"] for story_id, view in story_views.items()}
    question_views: dict[str, dict[str, str]] = {}
    question_blockers: dict[str, list[str]] = {}
    for question in questions:
        question_id = question.get("id")
        if not isinstance(question_id, str) or not question_id:
            continue
        dependency, blockers = dependency_status(
            question, invalid_claims, material_statuses, known_claim_ids
        )
        question_views[question_id] = {
            "status": question_user_status(
                question,
                dependency,
                story_statuses,
                claim_backed_ready_stories,
            )
        }
        question_blockers[question_id] = blockers

    capabilities = _target_capabilities(workspace, target_id, stories)
    distinct_assignments = _distinct_story_assignment(
        capabilities, stories, story_statuses
    )
    capability_statuses: dict[str, str] = {}
    for capability in capabilities:
        statuses = [
            story_views[story["id"]]["status"]
            for story in stories
            if capability in story.get("capability_ids", []) and story.get("id") in story_views
        ]
        if capability in distinct_assignments:
            capability_statuses[capability] = DIRECT
        else:
            aggregate = _aggregate(statuses)
            capability_statuses[capability] = (
                STRENGTHEN if aggregate == DIRECT else aggregate
            )

    linked_invalid_claims = sorted(
        invalid_claims
        & {
            claim_id
            for record in [*stories, *questions]
            for claim_id in _record_ids(record, "claim_ids")
        }
    )
    artifact_statuses = [
        *(view["status"] for view in story_views.values()),
        *(view["status"] for view in question_views.values()),
    ]
    if linked_invalid_claims or MISSING in artifact_statuses:
        factual_safety = MISSING
    elif UNCOVERED in artifact_statuses:
        factual_safety = UNCOVERED
    elif artifact_statuses:
        factual_safety = DIRECT
    else:
        factual_safety = UNCOVERED

    story_coverage = _aggregate(
        list(capability_statuses.values()) if capabilities else list(story_statuses.values())
    )
    core_questions = [question for question in questions if question.get("priority", 99) <= 3]
    if not core_questions:
        core_questions = questions
    core_statuses = [
        question_views[question["id"]]["status"]
        for question in core_questions
        if question.get("id") in question_views
    ]
    core_question_coverage = _aggregate(core_statuses)
    completed_question_ids = _completed_practice_ids(
        workspace,
        target_id,
        {question["id"] for question in questions if isinstance(question.get("id"), str)},
    )
    practice_evidence_statuses: list[str] = []
    for question in core_questions:
        question_id = question.get("id")
        question_status = question_views.get(question_id, {}).get("status")
        if question_status == MISSING:
            practice_evidence_statuses.append(MISSING)
        elif question_status == UNCOVERED:
            practice_evidence_statuses.append(UNCOVERED)
        elif question_id in completed_question_ids:
            practice_evidence_statuses.append(DIRECT)
        else:
            practice_evidence_statuses.append(UNCOVERED)
    completed_practice = _aggregate(practice_evidence_statuses)
    source_completeness, missing_sources = _source_status(
        _target_source_materials(
            workspace, target_id, material_records, material_owners
        )
    )

    dimensions = {
        "factual_safety": factual_safety,
        "story_coverage": story_coverage,
        "core_question_coverage": core_question_coverage,
        "completed_practice": completed_practice,
        "source_completeness": source_completeness,
    }
    if set(dimensions) != DIMENSION_NAMES:
        raise AssertionError("readiness dimensions changed unexpectedly")

    question_priorities = {
        question["id"]: question.get("priority", 99) for question in questions
    }
    actions_by_id: dict[str, dict[str, str]] = {}

    def add_action(action_id: str, status: str, text: str) -> None:
        actions_by_id.setdefault(
            action_id, {"id": action_id, "status": status, "action": text}
        )

    for claim_id in linked_invalid_claims:
        add_action(
            f"claim:{claim_id}",
            factual_safety,
            f"补充或重新确认声明 {claim_id}",
        )
    for question in core_questions:
        question_id = question.get("id")
        if question_id not in question_views:
            continue
        status = question_views[question_id]["status"]
        if status != DIRECT:
            action = (
                f"先补齐问题 {question_id} 的事实依赖"
                if status == MISSING
                else f"完成问题 {question_id} 的可用回答"
            )
            add_action(f"question:{question_id}", status, action)
        if question_id not in completed_question_ids:
            add_action(
                f"practice:{question_id}",
                completed_practice,
                f"口述练习并有效重答 {question_id}",
            )
    for story in stories:
        story_id = story.get("id")
        if story_id not in story_views:
            continue
        status = story_views[story_id]["status"]
        if status != DIRECT:
            add_action(f"story:{story_id}", status, f"补齐并练习故事 {story_id}")
    for capability, status in capability_statuses.items():
        if status != DIRECT:
            add_action(
                f"capability:{capability}",
                story_coverage,
                f"为核心能力 {capability} 准备独立故事",
            )
    if source_completeness != DIRECT:
        for source in missing_sources:
            add_action(
                f"source:{source}",
                source_completeness,
                f"登记并核对来源 {source}",
            )

    fallbacks = [
        ("story:create", story_coverage, "整理一条有证据的核心故事"),
        ("question:create", core_question_coverage, "准备一道高优先级核心问题"),
        ("practice:start", completed_practice, "完成一次口述、反馈和有效重答"),
        ("source:review", source_completeness, "核对 JD 与实际投递版本"),
        ("story:rehearse", story_coverage, "复习最高优先级故事"),
        ("practice:maintain", completed_practice, "保持核心问题口述手感"),
    ]
    for action_id, status, text in fallbacks:
        add_action(action_id, status, text)
    actions = sorted(
        actions_by_id.values(),
        key=lambda action: readiness_action_sort_key(action, question_priorities),
    )
    selected_actions = actions[:3]

    weakest = "尚未登记岗位核心能力"
    if capability_statuses:
        weakest = min(
            capability_statuses,
            key=lambda capability: (
                ACTION_STATUS_RANK[capability_statuses[capability]],
                capability,
            ),
        )
    result = {
        "target_id": target_id,
        "overall": _overall(dimensions),
        "dimensions": dimensions,
        "stories": story_views,
        "questions": question_views,
        "today_actions": selected_actions,
        "largest_fact_risk": linked_invalid_claims[0] if linked_invalid_claims else "无已识别事实风险",
        "weakest_capability": weakest,
        "next_action": selected_actions[0]["action"],
    }
    if any(value not in USER_STATES for value in dimensions.values()):
        raise AssertionError("readiness emitted an unsupported status")
    return result
