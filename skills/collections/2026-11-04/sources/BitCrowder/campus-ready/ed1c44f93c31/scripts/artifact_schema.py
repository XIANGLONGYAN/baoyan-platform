#!/usr/bin/env python3
"""Strict metadata-only schemas and relationships for Campus Ready artifacts."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

if __package__:
    from .validate_claims import ALLOWED_USES, _active_retraction_ids, normalize_allowed_uses
else:
    from validate_claims import ALLOWED_USES, _active_retraction_ids, normalize_allowed_uses


USER_STATES = {"可直接使用", "建议补强", "缺少证据", "尚未覆盖"}
ACTION_STATUS_RANK = {"缺少证据": 0, "尚未覆盖": 1, "建议补强": 2, "可直接使用": 3}
DIMENSION_NAMES = {
    "factual_safety",
    "story_coverage",
    "core_question_coverage",
    "completed_practice",
    "source_completeness",
}
TARGET_PATTERN = re.compile(r"^.+-.+-([0-9]{8})$")
ACTION_ID_PATTERN = re.compile(
    r"^(claim|question|practice|story|capability|source|target):[^\s:/\\]+$"
)
FALLBACK_ACTIONS = {
    "story:create": (80, "story_coverage"),
    "question:create": (81, "core_question_coverage"),
    "practice:start": (82, "completed_practice"),
    "source:review": (90, "source_completeness"),
    "story:rehearse": (91, "story_coverage"),
    "practice:maintain": (92, "completed_practice"),
    "source:jd": (70, "source_completeness"),
    "source:submitted_resume": (70, "source_completeness"),
    "source:submitted": (70, "source_completeness"),
    "target:select": (100, None),
}

ARTIFACT_FIELDS = {
    "target": {
        "id",
        "company",
        "role",
        "date",
        "capability_ids",
        "source_material_ids",
        "status",
    },
    "story": {
        "id",
        "target_id",
        "material_ids",
        "claim_ids",
        "status",
        "capability_ids",
    },
    "question": {
        "id",
        "target_id",
        "question",
        "source_type",
        "source_material_ids",
        "round",
        "track",
        "priority",
        "story_ids",
        "claim_ids",
        "answer_status",
        "practice_status",
    },
    "mock_event": {
        "id",
        "target_id",
        "session_id",
        "question_id",
        "event_type",
        "content",
        "created_at",
        "sequence",
        "content_sha256",
    },
    "debrief": {
        "id",
        "target_id",
        "question_id",
        "source_type",
        "source_material_ids",
        "mock_event_ids",
        "claim_ids",
        "status",
    },
    "readiness": {
        "target_id",
        "overall",
        "dimensions",
        "stories",
        "questions",
        "today_actions",
        "largest_fact_risk",
        "weakest_capability",
        "next_action",
    },
}

STATUS_VALUES = {
    "target": {"active", "paused", "completed"},
    "story": {"ready", "pending", "missing_evidence", "draft"},
    "question_answer": {
        "ready",
        "draft",
        "pending",
        "missing_evidence",
        "已完成",
        "待补充",
    },
    "question_practice": {"not_started", "in_progress", "completed", "practiced"},
    "mock_event": {
        "question",
        "original_answer",
        "follow_up",
        "feedback",
        "reanswer",
        "recommended_answer",
    },
    "debrief": {"draft", "complete", "missing_evidence"},
}


def _error(code: str, message: str) -> list[str]:
    return [f"{code}: {message}"]


def _is_nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _is_target_id(value: object) -> bool:
    if not _is_nonempty_string(value) or "/" in value or "\\" in value:
        return False
    match = TARGET_PATTERN.fullmatch(value)
    if not match:
        return False
    try:
        datetime.strptime(match.group(1), "%Y%m%d")
    except ValueError:
        return False
    return True


def _is_datetime(value: object) -> bool:
    if not _is_nonempty_string(value):
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def aggregate_user_states(states: list[str]) -> str:
    """Aggregate the five explainable states with no numeric proxy."""

    if "缺少证据" in states:
        return "缺少证据"
    if states and all(state == "可直接使用" for state in states):
        return "可直接使用"
    if "建议补强" in states:
        return "建议补强"
    return "尚未覆盖"


def readiness_action_sort_key(
    action: dict[str, Any], question_priorities: dict[str, int]
) -> tuple[int, int, str]:
    """Return the one canonical deterministic ordering key for readiness actions."""

    action_id = action.get("id")
    status = action.get("status")
    if not _is_nonempty_string(action_id) or status not in ACTION_STATUS_RANK:
        raise ValueError("readiness action id/status is invalid")
    if action_id in FALLBACK_ACTIONS:
        priority = FALLBACK_ACTIONS[action_id][0]
    else:
        prefix, _, linked_id = action_id.partition(":")
        if prefix in {"question", "practice"}:
            if linked_id not in question_priorities:
                raise ValueError(f"readiness action references unknown question '{linked_id}'")
            priority = question_priorities[linked_id]
            if type(priority) is not int or priority < 1:
                raise ValueError(
                    f"readiness action question '{linked_id}' priority must be an exact positive integer"
                )
        elif prefix == "claim":
            priority = 0
        elif prefix == "story":
            priority = 50
        elif prefix == "capability":
            priority = 60
        elif prefix == "source":
            priority = 70
        else:
            raise ValueError(f"readiness action id '{action_id}' is not allowed")
    return ACTION_STATUS_RANK[status], priority, action_id


def readiness_action_expected_status(
    action_id: str, readiness: dict[str, Any]
) -> str | None:
    """Resolve an action to its persisted dimension/story/question status."""

    if action_id in FALLBACK_ACTIONS:
        dimension = FALLBACK_ACTIONS[action_id][1]
        return readiness.get("overall") if dimension is None else readiness["dimensions"].get(dimension)
    prefix, _, linked_id = action_id.partition(":")
    if prefix == "question":
        record = readiness.get("questions", {}).get(linked_id)
        return record.get("status") if isinstance(record, dict) else None
    if prefix == "story":
        record = readiness.get("stories", {}).get(linked_id)
        return record.get("status") if isinstance(record, dict) else None
    dimension_by_prefix = {
        "claim": "factual_safety",
        "practice": "completed_practice",
        "capability": "story_coverage",
        "source": "source_completeness",
    }
    dimension = dimension_by_prefix.get(prefix)
    return readiness.get("dimensions", {}).get(dimension) if dimension else None


def _validate_id_list(kind: str, payload: dict[str, Any], field: str) -> list[str]:
    values = payload.get(field)
    if not isinstance(values, list) or not all(_is_nonempty_string(value) for value in values):
        return _error("E_ARTIFACT_TYPE", f"{kind}.{field} must be a list of non-empty string IDs")
    if len(values) != len(set(values)):
        return _error("E_ARTIFACT_DUPLICATE", f"{kind}.{field} contains duplicate IDs")
    return []


def validate_artifact(kind: str, payload: object) -> list[str]:
    """Return stable schema errors for one strict artifact record."""

    if kind not in ARTIFACT_FIELDS:
        return _error("E_ARTIFACT_KIND", f"unknown artifact kind '{kind}'")
    if not isinstance(payload, dict):
        return _error("E_ARTIFACT_TYPE", f"{kind} must be an object")
    if kind == "mock_event" and (
        "updated_at" in payload or payload.get("event_type") == "updated_answer"
    ):
        return _error(
            "E_ARTIFACT_HISTORY",
            "historical mock answers are immutable; append a reanswer event",
        )
    expected = ARTIFACT_FIELDS[kind]
    if set(payload) != expected:
        missing = sorted(expected - set(payload))
        extra = sorted(set(payload) - expected)
        return _error(
            "E_ARTIFACT_FIELDS",
            f"{kind} fields must be exact; missing={missing}, extra={extra}",
        )

    if kind == "readiness":
        return _validate_readiness(payload)

    if not _is_nonempty_string(payload.get("id")):
        return _error("E_ARTIFACT_TYPE", f"{kind}.id must be a non-empty string")
    artifact_target = payload.get("target_id") if kind != "target" else payload.get("id")
    if kind == "story" and artifact_target is None:
        pass
    elif not _is_target_id(artifact_target):
        return _error("E_ARTIFACT_TYPE", f"{kind}.target_id must be a direct target directory name")

    list_fields = {
        "target": ("capability_ids", "source_material_ids"),
        "story": ("material_ids", "claim_ids", "capability_ids"),
        "question": ("source_material_ids", "story_ids", "claim_ids"),
        "debrief": ("source_material_ids", "mock_event_ids", "claim_ids"),
    }.get(kind, ())
    for field in list_fields:
        errors = _validate_id_list(kind, payload, field)
        if errors:
            return errors

    if kind == "target":
        for field in ("company", "role"):
            if not _is_nonempty_string(payload.get(field)):
                return _error("E_ARTIFACT_TYPE", f"target.{field} must be a non-empty string")
        if not _is_nonempty_string(payload.get("date")) or not re.fullmatch(
            r"[0-9]{8}", payload["date"]
        ):
            return _error("E_ARTIFACT_TYPE", "target.date must be YYYYMMDD")
        if not payload["id"].endswith(f"-{payload['date']}"):
            return _error("E_ARTIFACT_REFERENCE", "target.date must match target.id")
        if payload["id"] != f"{payload['company']}-{payload['role']}-{payload['date']}":
            return _error(
                "E_ARTIFACT_REFERENCE",
                "target company, role and date must match target.id",
            )
        if payload.get("status") not in STATUS_VALUES["target"]:
            return _error("E_ARTIFACT_STATUS", "target.status is invalid")
    elif kind == "story":
        if payload.get("status") not in STATUS_VALUES["story"]:
            return _error("E_ARTIFACT_STATUS", "story.status is invalid")
    elif kind == "question":
        for field in ("question", "source_type", "round", "track"):
            if not _is_nonempty_string(payload.get(field)):
                return _error("E_ARTIFACT_TYPE", f"question.{field} must be a non-empty string")
        priority = payload.get("priority")
        if type(priority) is not int or priority < 1:
            return _error("E_ARTIFACT_TYPE", "question.priority must be a positive integer")
        if payload.get("answer_status") not in STATUS_VALUES["question_answer"]:
            return _error("E_ARTIFACT_STATUS", "question.answer_status is invalid")
        if payload.get("practice_status") not in STATUS_VALUES["question_practice"]:
            return _error("E_ARTIFACT_STATUS", "question.practice_status is invalid")
    elif kind == "mock_event":
        for field in ("session_id", "question_id", "content"):
            if not _is_nonempty_string(payload.get(field)):
                return _error("E_ARTIFACT_TYPE", f"mock_event.{field} must be a non-empty string")
        if payload.get("event_type") not in STATUS_VALUES["mock_event"]:
            return _error("E_ARTIFACT_STATUS", "mock_event.event_type is invalid")
        if not _is_datetime(payload.get("created_at")):
            return _error("E_ARTIFACT_TYPE", "mock_event.created_at must be timezone-aware ISO date/time")
        sequence = payload.get("sequence")
        if type(sequence) is not int or sequence < 1:
            return _error("E_ARTIFACT_TYPE", "mock_event.sequence must be a positive integer")
        digest = payload.get("content_sha256")
        expected_digest = hashlib.sha256(payload["content"].encode("utf-8")).hexdigest()
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            return _error("E_ARTIFACT_TYPE", "mock_event.content_sha256 must be lowercase SHA-256")
        if digest != expected_digest:
            return _error(
                "E_ARTIFACT_HISTORY",
                "mock event content no longer matches its immutable content identity",
            )
    elif kind == "debrief":
        for field in ("question_id", "source_type"):
            if not _is_nonempty_string(payload.get(field)):
                return _error("E_ARTIFACT_TYPE", f"debrief.{field} must be a non-empty string")
        if payload.get("status") not in STATUS_VALUES["debrief"]:
            return _error("E_ARTIFACT_STATUS", "debrief.status is invalid")
    return []


def mock_event_history_errors(
    events: object,
    *,
    expected_target_id: str | None = None,
    known_question_ids: set[str] | None = None,
) -> list[str]:
    """Validate immutable mock events and their ordered per-session answer chains."""

    if not isinstance(events, list):
        return _error("E_ARTIFACT_TYPE", "mock events must be a list")
    errors: list[str] = []
    seen: set[str] = set()
    previous_sequence = 0
    previous_time: datetime | None = None
    chain_state: dict[tuple[str, str], int] = {}
    for position, event in enumerate(events):
        record_errors = validate_artifact("mock_event", event)
        if record_errors:
            errors.extend(
                f"{error} [events[{position}]]" for error in record_errors
            )
            continue
        assert isinstance(event, dict)
        event_id = event["id"]
        if event_id in seen:
            errors.append(f"E_ARTIFACT_DUPLICATE: duplicate mock_event id '{event_id}'")
            continue
        seen.add(event_id)
        if expected_target_id is not None and event["target_id"] != expected_target_id:
            errors.append(
                f"E_ARTIFACT_REFERENCE: mock event '{event_id}' target does not match current target"
            )
        if (
            known_question_ids is not None
            and event["question_id"] not in known_question_ids
        ):
            errors.append(
                f"E_ARTIFACT_REFERENCE: mock event '{event_id}' references an unknown current-target question"
            )
        created_at = _parse_datetime(event["created_at"])
        if event["sequence"] <= previous_sequence or (
            previous_time is not None and created_at <= previous_time
        ):
            errors.append(
                f"E_ARTIFACT_HISTORY: mock event '{event_id}' is not in strictly increasing sequence/time order"
            )
        previous_sequence = event["sequence"]
        previous_time = created_at
        key = (event["session_id"], event["question_id"])
        state = chain_state.get(key, 0)
        if event["event_type"] == "original_answer":
            if state:
                errors.append(
                    "E_ARTIFACT_HISTORY: historical original answer cannot be replaced; "
                    f"append a reanswer event for session '{event['session_id']}' question '{event['question_id']}'"
                )
            else:
                chain_state[key] = 1
        elif event["event_type"] == "feedback":
            if state < 1:
                errors.append(
                    f"E_ARTIFACT_HISTORY: feedback '{event_id}' requires an earlier original_answer"
                )
            else:
                chain_state[key] = max(state, 2)
        elif event["event_type"] == "reanswer":
            if state < 2:
                errors.append(
                    f"E_ARTIFACT_HISTORY: reanswer '{event_id}' requires original_answer then feedback"
                )
            else:
                chain_state[key] = 3
    return errors


def _validate_readiness(payload: dict[str, Any]) -> list[str]:
    if not _is_target_id(payload.get("target_id")):
        return _error("E_ARTIFACT_TYPE", "readiness.target_id must be a direct target directory name")
    if payload.get("overall") not in USER_STATES:
        return _error("E_ARTIFACT_STATUS", "readiness.overall is invalid")
    dimensions = payload.get("dimensions")
    if not isinstance(dimensions, dict) or set(dimensions) != DIMENSION_NAMES:
        return _error("E_ARTIFACT_FIELDS", "readiness.dimensions must contain exactly five dimensions")
    if any(value not in USER_STATES for value in dimensions.values()):
        return _error("E_ARTIFACT_STATUS", "readiness dimension status is invalid")
    if payload["overall"] != aggregate_user_states(list(dimensions.values())):
        return _error(
            "E_ARTIFACT_INTEGRITY",
            "readiness.overall contradicts its five dimensions",
        )
    for field in ("stories", "questions"):
        records = payload.get(field)
        if not isinstance(records, dict) or not all(_is_nonempty_string(key) for key in records):
            return _error("E_ARTIFACT_TYPE", f"readiness.{field} must be an ID map")
        for item_id, record in records.items():
            if not isinstance(record, dict) or set(record) != {"status"}:
                return _error("E_ARTIFACT_FIELDS", f"readiness.{field}.{item_id} must contain only status")
            if record["status"] not in USER_STATES:
                return _error("E_ARTIFACT_STATUS", f"readiness.{field}.{item_id}.status is invalid")
    actions = payload.get("today_actions")
    if not isinstance(actions, list) or len(actions) != 3:
        return _error("E_ARTIFACT_TYPE", "readiness.today_actions must contain exactly three actions")
    action_ids: list[str] = []
    for index, action in enumerate(actions):
        if not isinstance(action, dict) or set(action) != {"id", "status", "action"}:
            return _error("E_ARTIFACT_FIELDS", f"readiness.today_actions[{index}] fields are invalid")
        if not _is_nonempty_string(action.get("id")) or not _is_nonempty_string(action.get("action")):
            return _error("E_ARTIFACT_TYPE", f"readiness.today_actions[{index}] strings are required")
        if len(action["id"]) > 256 or not ACTION_ID_PATTERN.fullmatch(action["id"]):
            return _error(
                "E_ARTIFACT_REFERENCE",
                f"readiness.today_actions[{index}].id is not a bounded action reference",
            )
        if action.get("status") not in USER_STATES:
            return _error("E_ARTIFACT_STATUS", f"readiness.today_actions[{index}].status is invalid")
        action_ids.append(action["id"])
    if len(action_ids) != len(set(action_ids)):
        return _error("E_ARTIFACT_DUPLICATE", "readiness.today_actions contains duplicate IDs")
    for field in ("largest_fact_risk", "weakest_capability", "next_action"):
        if not _is_nonempty_string(payload.get(field)):
            return _error("E_ARTIFACT_TYPE", f"readiness.{field} must be a non-empty string")
    if payload["next_action"] != actions[0]["action"]:
        return _error(
            "E_ARTIFACT_INTEGRITY",
            "readiness.next_action must equal the first today action",
        )
    return []


def _workspace_root(root: Path) -> Path:
    candidate = Path(root).expanduser().resolve()
    nested = candidate / "career-prep"
    if nested.is_dir() and not (candidate / "workspace.json").is_file():
        return nested
    return candidate


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain an object")
    return payload


def claim_eligibility_state_from_payloads(
    claims_payload: dict[str, Any],
    retractions_payload: dict[str, Any],
    materials_payload: dict[str, Any],
    required_use: str,
) -> tuple[set[str], set[str]]:
    """Return canonical and eligible claim IDs from already authenticated indexes."""

    if required_use not in ALLOWED_USES:
        raise ValueError(f"unsupported claim use '{required_use}'")
    claims = claims_payload.get("claims")
    events = retractions_payload.get("claims")
    if not isinstance(claims, list) or not isinstance(events, list):
        raise ValueError("claim indexes must contain claims lists")
    statuses: dict[str, str] = {}
    texts: dict[str, str] = {}
    canonical_evidence: dict[str, set[str]] = {}
    allowed_uses_by_id: dict[str, set[str]] = {}
    for claim in claims:
        if not isinstance(claim, dict) or not _is_nonempty_string(claim.get("id")):
            raise ValueError("canonical claim IDs must be non-empty strings")
        claim_id = claim["id"]
        if claim_id in statuses:
            raise ValueError(f"duplicate canonical claim '{claim_id}'")
        if claim.get("status") not in {"confirmed", "pending"}:
            raise ValueError(f"canonical claim '{claim_id}' has invalid status")
        if not _is_nonempty_string(claim.get("text")):
            raise ValueError(f"canonical claim '{claim_id}' needs text")
        statuses[claim_id] = claim["status"]
        texts[claim_id] = claim["text"]
        allowed_uses = claim.get("allowed_uses")
        allowed_uses_by_id[claim_id] = normalize_allowed_uses(
            allowed_uses, f"canonical claim '{claim_id}' allowed_uses"
        )
        evidence_refs = claim.get("evidence_refs", [])
        canonical_evidence[claim_id] = {
            value for value in evidence_refs if isinstance(value, str) and value
        }

    registered_material_ids = {
        entry.get("material_id", entry.get("id"))
        for field in ("materials", "legacy_materials")
        for entry in materials_payload.get(field, [])
        if isinstance(entry, dict)
        and _is_nonempty_string(entry.get("material_id", entry.get("id")))
    }

    for event in events:
        if not isinstance(event, dict) or not _is_nonempty_string(event.get("id")):
            raise ValueError("retraction event IDs must be non-empty strings")
        claim_id = event["id"]
        if claim_id not in texts:
            raise ValueError(f"retraction event references unknown claim '{claim_id}'")
        if event.get("status") == "restored":
            evidence_refs = event.get("evidence_refs")
            if not isinstance(evidence_refs, list) or not evidence_refs or not all(
                _is_nonempty_string(value) for value in evidence_refs
            ):
                raise ValueError(f"restoration event '{claim_id}' needs evidence_refs")
            if not set(evidence_refs) - canonical_evidence[claim_id]:
                raise ValueError(
                    f"restoration event '{claim_id}' needs at least one new evidence ref"
                )
            unknown = sorted(set(evidence_refs) - registered_material_ids)
            if unknown:
                raise ValueError(
                    f"restoration event '{claim_id}' references no registered material: {unknown}"
                )
    active_retractions = _active_retraction_ids(events, texts)
    eligible = {
        claim_id
        for claim_id, status in statuses.items()
        if status == "confirmed"
        and claim_id not in active_retractions
        and required_use in allowed_uses_by_id[claim_id]
    }
    return set(statuses), eligible


def _claim_eligibility_state(
    root: Path, required_use: str
) -> tuple[set[str], set[str]]:
    """Return all canonical IDs and the active IDs eligible for one literal use."""

    workspace = _workspace_root(Path(root))
    return claim_eligibility_state_from_payloads(
        _load_json(workspace / "candidate/claims.json"),
        _load_json(workspace / "candidate/retracted-claims.json"),
        _load_json(workspace / "materials/index.json"),
        required_use,
    )


def active_eligible_claim_ids(root: Path, required_use: str = "interview") -> set[str]:
    """Return confirmed, active claims explicitly allowed for the requested use."""

    return _claim_eligibility_state(root, required_use)[1]


def invalidated_claim_ids(root: Path) -> set[str]:
    """Return canonical claims that are not active and interview-eligible."""

    all_claim_ids, eligible_claim_ids = _claim_eligibility_state(root, "interview")
    return all_claim_ids - eligible_claim_ids


def _index_records(
    path: Path, version: int, collection: str, kind: str
) -> tuple[list[dict[str, Any]], list[str]]:
    if not path.is_file():
        return [], []
    try:
        payload = _load_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return [], _error("E_ARTIFACT_JSON", f"'{path}' cannot be parsed: {exc}")
    if (
        set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != version
    ):
        return [], _error("E_ARTIFACT_FIELDS", f"'{path}' index envelope is invalid")
    records = payload.get(collection)
    if not isinstance(records, list):
        return [], _error("E_ARTIFACT_TYPE", f"'{path}' {collection} must be a list")
    valid: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for index, record in enumerate(records):
        record_errors = validate_artifact(kind, record)
        if record_errors:
            errors.extend(f"{error} [{path.name}:{collection}[{index}]]" for error in record_errors)
            continue
        record_id = record["id"]
        if record_id in seen:
            errors.append(f"E_ARTIFACT_DUPLICATE: duplicate {kind} id '{record_id}'")
            continue
        seen.add(record_id)
        valid.append(record)
    return valid, errors


def _owner_allows(owner: str | None, target_id: str | None) -> bool:
    """Shared owners are usable everywhere; scoped owners never cross targets."""

    return owner is None or owner == target_id


def _read_envelope(
    path: Path, version: int, collection: str
) -> tuple[dict[str, Any] | None, list[str]]:
    try:
        payload = _load_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return None, _error("E_ARTIFACT_JSON", f"'{path}' cannot be parsed: {exc}")
    if (
        set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != version
    ):
        return None, _error("E_ARTIFACT_FIELDS", f"'{path}' index envelope is invalid")
    return payload, []


def _relationship_error(
    consumer_kind: str,
    consumer_id: str,
    linked_kind: str,
    linked_id: str,
    consumer_owner: str | None,
    owners: dict[str, str | None],
) -> str | None:
    if linked_id not in owners:
        return (
            f"E_ARTIFACT_REFERENCE: {consumer_kind} '{consumer_id}' references "
            f"missing {linked_kind} '{linked_id}'"
        )
    if not _owner_allows(owners[linked_id], consumer_owner):
        return (
            f"E_ARTIFACT_OWNERSHIP: {consumer_kind} '{consumer_id}' cannot reference "
            f"{linked_kind} '{linked_id}' owned by '{owners[linked_id]}'"
        )
    return None


def validate_artifact_indexes(root: Path) -> list[str]:
    """Validate optional JSON indexes, ownership and append-only relationships."""

    workspace = _workspace_root(Path(root))
    errors: list[str] = []
    targets_root = workspace / "targets"
    target_dirs = {
        path.name for path in targets_root.iterdir() if path.is_dir()
    } if targets_root.is_dir() else set()

    material_payload = _load_json(workspace / "materials/index.json")
    material_owners: dict[str, str | None] = {}
    for field in ("materials", "legacy_materials"):
        for entry in material_payload.get(field, []):
            if not isinstance(entry, dict):
                continue
            material_id = entry.get("material_id", entry.get("id"))
            if _is_nonempty_string(material_id):
                material_owners[material_id] = entry.get("target_id")

    claim_payload = _load_json(workspace / "candidate/claims.json")
    claim_ids = {
        entry["id"]
        for entry in claim_payload.get("claims", [])
        if isinstance(entry, dict) and _is_nonempty_string(entry.get("id"))
    }
    try:
        invalidated_claim_ids(workspace)
    except ValueError as exc:
        errors.append(f"E_ARTIFACT_REFERENCE: invalid restoration evidence: {exc}")

    targets_by_id: dict[str, dict[str, Any]] = {}
    for target_id in sorted(target_dirs):
        path = targets_root / target_id / "target.json"
        if not path.is_file():
            continue
        envelope, envelope_errors = _read_envelope(path, 1, "target")
        errors.extend(envelope_errors)
        if envelope is None:
            continue
        target = envelope.get("target")
        record_errors = validate_artifact("target", target)
        errors.extend(record_errors)
        if record_errors:
            continue
        targets_by_id[target["id"]] = target
        if target["id"] != target_id:
            errors.append(
                f"E_ARTIFACT_REFERENCE: target record '{target['id']}' does not match directory '{target_id}'"
            )
        for material_id in target["source_material_ids"]:
            relationship = _relationship_error(
                "target", target_id, "material", material_id, target_id, material_owners
            )
            if relationship:
                errors.append(relationship)

    stories, story_errors = _index_records(
        workspace / "story-bank/index.json", 2, "stories", "story"
    )
    errors.extend(story_errors)
    story_owners = {story["id"]: story["target_id"] for story in stories}
    story_by_id = {story["id"]: story for story in stories}
    for story in stories:
        owner = story["target_id"]
        if owner is not None and owner not in target_dirs:
            errors.append(
                f"E_ARTIFACT_REFERENCE: story '{story['id']}' references missing target '{owner}'"
            )
        for material_id in story["material_ids"]:
            relationship = _relationship_error(
                "story", story["id"], "material", material_id, owner, material_owners
            )
            if relationship:
                errors.append(relationship)
        for claim_id in story["claim_ids"]:
            if claim_id not in claim_ids:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: story '{story['id']}' references missing claim '{claim_id}'"
                )

    question_path = workspace / "question-bank/questions.json"
    question_payload = _load_json(question_path)
    questions: list[dict[str, Any]] = []
    if type(question_payload.get("schema_version")) is int and question_payload.get("schema_version") == 2:
        questions, question_errors = _index_records(
            question_path, 2, "questions", "question"
        )
        errors.extend(question_errors)
    else:
        questions = [
            entry for entry in question_payload.get("questions", []) if isinstance(entry, dict)
        ]
    question_owners: dict[str, str | None] = {}
    question_priorities: dict[str, int] = {}
    for question in questions:
        question_id = question.get("id")
        if not _is_nonempty_string(question_id):
            continue
        owner = question.get("target_id")
        question_owners[question_id] = owner
        priority = question.get("priority", 99)
        if type(priority) is int and priority > 0:
            question_priorities[question_id] = priority
        if owner is not None and owner not in target_dirs:
            errors.append(
                f"E_ARTIFACT_REFERENCE: question '{question_id}' references missing target '{owner}'"
            )
        for material_id in question.get("source_material_ids", []):
            relationship = _relationship_error(
                "question", question_id, "material", material_id, owner, material_owners
            )
            if relationship:
                errors.append(relationship)
        for story_id in question.get("story_ids", []):
            relationship = _relationship_error(
                "question", question_id, "story", story_id, owner, story_owners
            )
            if relationship:
                errors.append(relationship)
        for claim_id in question.get("claim_ids", []):
            if claim_id not in claim_ids:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: question '{question_id}' references missing claim '{claim_id}'"
                )

    event_owners: dict[str, str] = {}
    for target_id in sorted(target_dirs):
        events, event_errors = _index_records(
            targets_root / target_id / "mock-events.json", 1, "events", "mock_event"
        )
        errors.extend(event_errors)
        errors.extend(mock_event_history_errors(events))
        for event in events:
            event_id = event["id"]
            if event_id in event_owners:
                errors.append(
                    f"E_ARTIFACT_DUPLICATE: duplicate mock_event id '{event_id}'"
                )
            event_owners[event_id] = target_id
            if event["target_id"] != target_id:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: mock event '{event_id}' target does not match directory"
                )
            relationship = _relationship_error(
                "mock event",
                event_id,
                "question",
                event["question_id"],
                target_id,
                question_owners,
            )
            if relationship:
                errors.append(relationship)

    debrief_owners: dict[str, str] = {}
    for target_id in sorted(target_dirs):
        debriefs, debrief_errors = _index_records(
            targets_root / target_id / "debriefs/index.json", 1, "debriefs", "debrief"
        )
        errors.extend(debrief_errors)
        for debrief in debriefs:
            debrief_id = debrief["id"]
            if debrief_id in debrief_owners:
                errors.append(
                    f"E_ARTIFACT_DUPLICATE: duplicate debrief id '{debrief_id}'"
                )
            debrief_owners[debrief_id] = target_id
            if debrief["target_id"] != target_id:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: debrief '{debrief_id}' target does not match directory"
                )
            relationship = _relationship_error(
                "debrief", debrief_id, "question", debrief["question_id"], target_id, question_owners
            )
            if relationship:
                errors.append(relationship)
            for material_id in debrief["source_material_ids"]:
                relationship = _relationship_error(
                    "debrief", debrief_id, "material", material_id, target_id, material_owners
                )
                if relationship:
                    errors.append(relationship)
            for event_id in debrief["mock_event_ids"]:
                relationship = _relationship_error(
                    "debrief", debrief_id, "mock event", event_id, target_id, event_owners
                )
                if relationship:
                    errors.append(relationship)
            for claim_id in debrief["claim_ids"]:
                if claim_id not in claim_ids:
                    errors.append(
                        f"E_ARTIFACT_REFERENCE: debrief '{debrief_id}' references missing claim '{claim_id}'"
                    )

        readiness_path = targets_root / target_id / "readiness.json"
        if readiness_path.is_file():
            envelope, envelope_errors = _read_envelope(readiness_path, 1, "readiness")
            errors.extend(envelope_errors)
            if envelope is not None:
                readiness = envelope.get("readiness")
                readiness_errors = validate_artifact("readiness", readiness)
                errors.extend(readiness_errors)
                if isinstance(readiness, dict):
                    if readiness.get("target_id") != target_id:
                        errors.append(
                            f"E_ARTIFACT_REFERENCE: readiness target '{readiness.get('target_id')}' does not match directory '{target_id}'"
                        )
                    for story_id in readiness.get("stories", {}):
                        relationship = _relationship_error(
                            "readiness", target_id, "story", story_id, target_id, story_owners
                        )
                        if relationship:
                            errors.append(relationship)
                    for question_id in readiness.get("questions", {}):
                        relationship = _relationship_error(
                            "readiness", target_id, "question", question_id, target_id, question_owners
                        )
                        if relationship:
                            errors.append(relationship)
                    allowed_capabilities = {
                        capability
                        for story_id, story in story_by_id.items()
                        if _owner_allows(story_owners[story_id], target_id)
                        for capability in story.get("capability_ids", [])
                    } | set(targets_by_id.get(target_id, {}).get("capability_ids", []))
                    for action in readiness.get("today_actions", []):
                        if not isinstance(action, dict) or not _is_nonempty_string(action.get("id")):
                            continue
                        prefix, _, linked_id = action["id"].partition(":")
                        relationship = None
                        if action["id"] in FALLBACK_ACTIONS:
                            continue
                        if prefix in {"question", "practice"}:
                            relationship = _relationship_error(
                                "readiness action", action["id"], "question", linked_id, target_id, question_owners
                            )
                        elif prefix == "story":
                            relationship = _relationship_error(
                                "readiness action", action["id"], "story", linked_id, target_id, story_owners
                            )
                        elif prefix == "claim" and linked_id not in claim_ids:
                            relationship = f"E_ARTIFACT_REFERENCE: readiness action references missing claim '{linked_id}'"
                        elif prefix == "capability" and linked_id not in allowed_capabilities:
                            relationship = f"E_ARTIFACT_REFERENCE: readiness action references missing capability '{linked_id}'"
                        elif prefix == "source" and linked_id not in {
                            "jd", "submitted_resume", "submitted", "review"
                        } and not _owner_allows(material_owners.get(linked_id, "missing"), target_id):
                            relationship = f"E_ARTIFACT_REFERENCE: readiness action references missing source '{linked_id}'"
                        elif prefix == "target" and linked_id != "select":
                            relationship = f"E_ARTIFACT_REFERENCE: readiness action target reference is invalid '{linked_id}'"
                        elif prefix not in {
                            "claim", "question", "practice", "story", "capability", "source", "target"
                        }:
                            relationship = f"E_ARTIFACT_REFERENCE: readiness action kind is invalid '{prefix}'"
                        if relationship:
                            errors.append(relationship)
                    action_keys: list[tuple[int, int, str]] = []
                    for action in readiness.get("today_actions", []):
                        if not isinstance(action, dict) or not _is_nonempty_string(action.get("id")):
                            continue
                        expected_status = readiness_action_expected_status(
                            action["id"], readiness
                        )
                        if expected_status is not None and action.get("status") != expected_status:
                            errors.append(
                                "E_ARTIFACT_INTEGRITY: readiness action "
                                f"'{action['id']}' status contradicts its referenced readiness status"
                            )
                        try:
                            action_keys.append(
                                readiness_action_sort_key(action, question_priorities)
                            )
                        except ValueError as exc:
                            errors.append(f"E_ARTIFACT_TYPE: {exc}")
                    if len(action_keys) == 3 and action_keys != sorted(action_keys):
                        errors.append(
                            "E_ARTIFACT_INTEGRITY: readiness actions are not in deterministic order"
                        )

    for target_id in sorted(target_dirs):
        research = targets_root / target_id / "research"
        if not research.is_dir():
            continue
        text_paths = {
            path.relative_to(research).as_posix()
            for path in research.rglob("*")
            if path.is_file() and path.suffix.lower() in {".md", ".txt"}
        }
        index_path = research / "index.json"
        if not index_path.is_file():
            if text_paths:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: research for target '{target_id}' is missing index.json"
                )
            continue
        envelope, envelope_errors = _read_envelope(index_path, 1, "documents")
        errors.extend(envelope_errors)
        if envelope is None:
            continue
        documents = envelope.get("documents")
        if not isinstance(documents, list):
            errors.append("E_ARTIFACT_TYPE: research documents must be a list")
            continue
        indexed_paths: set[str] = set()
        document_ids: set[str] = set()
        for index, document in enumerate(documents):
            if not isinstance(document, dict) or set(document) != {
                "id", "path", "source_type", "claim_ids"
            }:
                errors.append(
                    f"E_ARTIFACT_FIELDS: research documents[{index}] fields are invalid"
                )
                continue
            if not all(
                _is_nonempty_string(document.get(field))
                for field in ("id", "path", "source_type")
            ):
                errors.append(
                    f"E_ARTIFACT_TYPE: research documents[{index}] strings are required"
                )
                continue
            if document["id"] in document_ids or document["path"] in indexed_paths:
                errors.append("E_ARTIFACT_DUPLICATE: duplicate research document id or path")
            document_ids.add(document["id"])
            indexed_paths.add(document["path"])
            if document.get("claim_ids") != []:
                errors.append(
                    f"E_ARTIFACT_NAMESPACE: research document '{document['id']}' cannot declare candidate claim_ids"
                )
            relative = Path(document["path"])
            if relative.is_absolute() or ".." in relative.parts or document["path"] not in text_paths:
                errors.append(
                    f"E_ARTIFACT_REFERENCE: research document '{document['id']}' path is missing or unsafe"
                )
        for missing_path in sorted(text_paths - indexed_paths):
            errors.append(
                f"E_ARTIFACT_REFERENCE: research text '{target_id}/research/{missing_path}' is not indexed"
            )

    return errors
