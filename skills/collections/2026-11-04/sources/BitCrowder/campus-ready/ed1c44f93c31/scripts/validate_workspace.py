#!/usr/bin/env python3
"""Validate the deterministic structure and namespace boundaries of a workspace."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re

if __package__:
    from .artifact_schema import validate_artifact_indexes
    from .validate_claims import normalize_allowed_uses
else:
    from artifact_schema import validate_artifact_indexes
    from validate_claims import normalize_allowed_uses


REQUIRED_FILES = (
    "workspace.json",
    "candidate/profile.md",
    "candidate/claims.json",
    "candidate/retracted-claims.json",
    "materials/index.json",
    "question-bank/questions.json",
)
REQUIRED_DIRS = (
    "story-bank",
    "targets",
    "outputs/resumes",
    "outputs/interview-packs",
)
JSON_FILES = (
    "workspace.json",
    "candidate/claims.json",
    "candidate/retracted-claims.json",
    "materials/index.json",
    "question-bank/questions.json",
)
TARGET_PATTERN = re.compile(r"^.+-.+-([0-9]{8})$")
WORKSPACE_ID_PATTERN = re.compile(r"^workspace-[0-9a-f]{12}$")
ALLOWED_CLAIM_STATUSES = {"confirmed", "pending"}
ALLOWED_RETRACTION_STATUSES = {"retracted", "restored"}
ALLOWED_SOURCE_TYPES = {"已确认简历事实", "用户明确补充事实"}
ALLOWED_PARSE_STATUSES = {"indexed", "ready", "failed"}
QUESTION_STATUSES = {
    "已完成",
    "待补充",
    "ready",
    "draft",
    "pending",
    "missing_evidence",
    "practiced",
}
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SCAN_RUN_PATTERN = re.compile(r"^scan-[0-9]{8}T[0-9]{6}-[0-9a-f]{8}$")


def _workspace_root(root: Path) -> Path:
    candidate = Path(root).expanduser().resolve()
    nested = candidate / "career-prep"
    if nested.is_dir() and not (candidate / "workspace.json").exists():
        return nested
    return candidate


def _valid_target_name(name: str) -> bool:
    if not name or "/" in name or "\\" in name or Path(name).is_absolute():
        return False
    match = TARGET_PATTERN.fullmatch(name)
    if not match:
        return False
    try:
        datetime.strptime(match.group(1), "%Y%m%d")
    except ValueError:
        return False
    return True


def _valid_iso_datetime(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _valid_timezone_datetime(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _legacy_material_error(entry: object, index: int) -> str | None:
    if not isinstance(entry, dict):
        return f"legacy_materials[{index}] must be an object"
    for key in ("id", "type", "path"):
        if not isinstance(entry.get(key), str) or not entry[key]:
            return f"legacy_materials[{index}].{key} must be a non-empty string"
    return None


def _is_v1_strict_material(entry: object) -> bool:
    """Distinguish pre-existing strict entries from legacy extension fields."""

    return isinstance(entry, dict) and "material_id" in entry and "id" not in entry


def _strict_material_error(entry: object, index: int) -> str | None:
    if not isinstance(entry, dict):
        return f"materials[{index}] must be an object"
    material_id = entry.get("material_id")
    if not isinstance(material_id, str) or not material_id:
        return f"materials[{index}].material_id must be a non-empty string"
    for key in ("type", "path", "source_reliability"):
        if not isinstance(entry.get(key), str) or not entry[key]:
            return f"materials[{index}].{key} must be a non-empty string"
    if not Path(entry["path"]).is_absolute():
        return f"materials[{index}].path must be absolute"
    if not isinstance(entry.get("sha256"), str) or not SHA256_PATTERN.fullmatch(
        entry["sha256"]
    ):
        return f"materials[{index}].sha256 must be a lowercase SHA-256"
    for key in ("size", "mtime_ns"):
        value = entry.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return f"materials[{index}].{key} must be a non-negative integer"
    for key in ("imported_at", "updated_at"):
        if not _valid_iso_datetime(entry.get(key)):
            return f"materials[{index}].{key} must be ISO date/time"
    target_id = entry.get("target_id")
    if target_id is not None and (
        not isinstance(target_id, str) or not _valid_target_name(target_id)
    ):
        return f"materials[{index}].target_id must be a direct target name or null"
    parse_status = entry.get("parse_status")
    if parse_status not in ALLOWED_PARSE_STATUSES:
        return f"materials[{index}].parse_status is invalid"
    if parse_status == "failed" and (
        not isinstance(entry.get("parse_error"), str) or not entry["parse_error"]
    ):
        return f"materials[{index}].parse_error is required when parsing failed"
    return None


def _materials_index_error(payload: object, require_deep_materials: bool) -> str | None:
    if not isinstance(payload, dict):
        return "top level must be an object"
    expected_version = 2 if require_deep_materials else 1
    if (
        type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != expected_version
    ):
        return f"schema_version must be {expected_version}"
    materials = payload.get("materials")
    if not isinstance(materials, list):
        return "'materials' must be a list"

    if not require_deep_materials:
        strict_ids: set[str] = set()
        seen_legacy_ids: set[str] = set()
        for index, entry in enumerate(materials):
            if _is_v1_strict_material(entry):
                error = _strict_material_error(entry, index)
                if error:
                    return error
                material_id = entry["material_id"]
                if material_id in strict_ids:
                    return f"duplicate material id '{material_id}'"
                if material_id in seen_legacy_ids:
                    return f"material_id '{material_id}' collides with legacy material id"
                strict_ids.add(material_id)
                continue
            error = _legacy_material_error(entry, index)
            if error:
                return error.replace("legacy_materials", "materials")
            legacy_id = entry["id"]
            if legacy_id in seen_legacy_ids:
                return f"duplicate legacy material id '{legacy_id}'"
            if legacy_id in strict_ids:
                return f"legacy material id '{legacy_id}' collides with material_id"
            seen_legacy_ids.add(legacy_id)
        return None

    legacy_materials = payload.get("legacy_materials")
    if not isinstance(legacy_materials, list):
        return "'legacy_materials' must be a list"
    material_ids: set[str] = set()
    for index, entry in enumerate(materials):
        error = _strict_material_error(entry, index)
        if error:
            return error
        material_id = entry["material_id"]
        if material_id in material_ids:
            return f"duplicate material id '{material_id}'"
        material_ids.add(material_id)
    legacy_ids: set[str] = set()
    for index, entry in enumerate(legacy_materials):
        error = _legacy_material_error(entry, index)
        if error:
            return error
        legacy_id = entry["id"]
        if legacy_id in legacy_ids:
            return f"duplicate legacy material id '{legacy_id}'"
        if legacy_id in material_ids:
            return f"legacy material id '{legacy_id}' collides with material_id"
        legacy_ids.add(legacy_id)
    return None


def _schema_error(
    relative: str, payload: object, require_deep_materials: bool = False
) -> str | None:
    if not isinstance(payload, dict):
        return "top level must be an object"

    if relative == "materials/index.json":
        return _materials_index_error(payload, require_deep_materials)

    if (
        relative == "question-bank/questions.json"
        and type(payload.get("schema_version")) is int
        and payload.get("schema_version") == 2
    ):
        if set(payload) != {"schema_version", "questions"}:
            return "V2 question index fields must be exactly schema_version and questions"
        if not isinstance(payload.get("questions"), list):
            return "'questions' must be a list"
        return None

    if relative == "workspace.json":
        version = payload.get("schema_version")
        if type(version) is not int:
            return "schema_version must be an integer 1 or 2"
        if version == 1:
            required = {
                "language": str,
                "current_stage": str,
                "next_action": str,
            }
            for key, expected in required.items():
                if not isinstance(payload.get(key), expected) or not payload[key]:
                    return f"'{key}' must be a non-empty {expected.__name__}"
            current_target = payload.get("current_target")
            if current_target is not None and not isinstance(current_target, str):
                return "'current_target' must be a string or null"
            if isinstance(current_target, str) and not _valid_target_name(current_target):
                return "'current_target' must be a direct <company>-<role>-<YYYYMMDD> name"
            return None
        if version != 2:
            return "schema_version must be 1 or 2"
        required = {
            "workspace_id": str,
            "language": str,
            "current_workflow": str,
            "current_step": str,
            "next_action": str,
            "updated_at": str,
        }
        for key, expected in required.items():
            if not isinstance(payload.get(key), expected) or not payload[key]:
                return f"'{key}' must be a non-empty {expected.__name__}"
        if not WORKSPACE_ID_PATTERN.fullmatch(payload["workspace_id"]):
            return "'workspace_id' must match workspace-<12 lowercase hex characters>"
        revision = payload.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            return "'revision' must be a non-negative integer"
        for key in ("completed_steps", "blocked_by"):
            values = payload.get(key)
            if not isinstance(values, list) or not all(
                isinstance(value, str) and value for value in values
            ):
                return f"'{key}' must contain non-empty strings"
            if len(values) != len(set(values)):
                return f"'{key}' must not contain duplicates"
        last_session_id = payload.get("last_session_id")
        if last_session_id is not None and (
            not isinstance(last_session_id, str) or not last_session_id
        ):
            return "'last_session_id' must be a non-empty string or null"
        if not _valid_timezone_datetime(payload.get("updated_at")):
            return "'updated_at' must be a timezone-aware ISO date/time"
        current_target = payload.get("current_target")
        if current_target is not None and not isinstance(current_target, str):
            return "'current_target' must be a string or null"
        if isinstance(current_target, str) and not _valid_target_name(current_target):
            return "'current_target' must be a direct <company>-<role>-<YYYYMMDD> name"
        current_scope = payload.get("current_scope", "target")
        if current_scope not in {"opportunity", "target"}:
            return "'current_scope' must be opportunity or target"
        current_scan_run_id = payload.get("current_scan_run_id")
        if current_scan_run_id is not None and (
            not isinstance(current_scan_run_id, str)
            or not SCAN_RUN_PATTERN.fullmatch(current_scan_run_id)
        ):
            return "'current_scan_run_id' must be a direct scan run ID or null"
        return None

    if type(payload.get("schema_version")) is not int or payload.get("schema_version") != 1:
        return "schema_version must be 1"

    collection_names = {
        "candidate/claims.json": "claims",
        "candidate/retracted-claims.json": "claims",
        "materials/index.json": "materials",
        "question-bank/questions.json": "questions",
    }
    collection_name = collection_names[relative]
    entries = payload.get(collection_name)
    if not isinstance(entries, list):
        return f"'{collection_name}' must be a list"

    seen_claim_ids: set[str] = set()
    seen_question_ids: set[str] = set()
    active_retractions: dict[str, str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            return f"{collection_name}[{index}] must be an object"
        if relative.startswith("candidate/"):
            if not isinstance(entry.get("id"), str) or not entry["id"]:
                return f"{collection_name}[{index}].id must be a non-empty string"
            if not isinstance(entry.get("text"), str) or not entry["text"]:
                return f"{collection_name}[{index}].text must be a non-empty string"
            allowed = (
                ALLOWED_RETRACTION_STATUSES
                if relative.endswith("retracted-claims.json")
                else ALLOWED_CLAIM_STATUSES
            )
            if entry.get("status") not in allowed:
                return f"{collection_name}[{index}].status is invalid"
            if relative == "candidate/claims.json":
                claim_id = entry["id"]
                if claim_id in seen_claim_ids:
                    return f"duplicate claim id '{claim_id}'"
                seen_claim_ids.add(claim_id)
                if entry.get("source_type") not in ALLOWED_SOURCE_TYPES:
                    return f"{collection_name}[{index}].source_type is invalid"
                evidence_refs = entry.get("evidence_refs")
                if not isinstance(evidence_refs, list) or not all(
                    isinstance(value, str) and value for value in evidence_refs
                ):
                    return f"{collection_name}[{index}].evidence_refs must be strings"
                if not isinstance(entry.get("experience_id"), str) or not entry["experience_id"]:
                    return f"{collection_name}[{index}].experience_id is required"
                for field in ("created_at", "updated_at"):
                    if not _valid_iso_datetime(entry.get(field)):
                        return f"{collection_name}[{index}].{field} must be ISO date/time"
                allowed_uses = entry.get("allowed_uses")
                try:
                    normalize_allowed_uses(allowed_uses)
                except ValueError:
                    return f"{collection_name}[{index}].allowed_uses is invalid"
                if entry["status"] == "confirmed" and (
                    not evidence_refs or not allowed_uses
                ):
                    return f"{collection_name}[{index}] confirmed claim lacks evidence or use"
                if entry["status"] == "pending" and allowed_uses:
                    return f"{collection_name}[{index}] pending claim cannot be used"
            if relative.endswith("retracted-claims.json"):
                claim_id = entry["id"]
                if entry["status"] == "retracted":
                    if not _valid_iso_datetime(entry.get("retracted_at")):
                        return f"{collection_name}[{index}].retracted_at must be ISO date/time"
                    if not isinstance(entry.get("reason"), str) or not entry["reason"]:
                        return f"{collection_name}[{index}].reason is required"
                    active_retractions[claim_id] = entry["text"]
                else:
                    if not _valid_iso_datetime(entry.get("restored_at")):
                        return f"{collection_name}[{index}].restored_at must be ISO date/time"
                    evidence_refs = entry.get("evidence_refs")
                    if not isinstance(evidence_refs, list) or not evidence_refs or not all(
                        isinstance(value, str) and value for value in evidence_refs
                    ):
                        return f"{collection_name}[{index}].evidence_refs must be strings"
                    if entry.get("explicit_confirmation") is not True:
                        return f"{collection_name}[{index}].explicit_confirmation must be true"
                    if active_retractions.get(claim_id) != entry["text"]:
                        return f"{collection_name}[{index}] must match active retraction text"
                    active_retractions.pop(claim_id)
        elif relative == "question-bank/questions.json":
            for key in ("id", "question", "source_type", "status"):
                if not isinstance(entry.get(key), str) or not entry[key]:
                    return f"questions[{index}].{key} must be a non-empty string"
            if entry["id"] in seen_question_ids:
                return f"duplicate question id '{entry['id']}'"
            seen_question_ids.add(entry["id"])
            if entry["status"] not in QUESTION_STATUSES:
                return f"questions[{index}].status is invalid"
            if "priority" in entry:
                priority = entry["priority"]
                if type(priority) is not int or priority < 1:
                    return f"questions[{index}].priority must be a positive integer"
            if "answer_status" in entry and (
                not isinstance(entry["answer_status"], str)
                or entry["answer_status"] not in QUESTION_STATUSES
            ):
                return f"questions[{index}].answer_status is invalid"
            if "practice_status" in entry and (
                not isinstance(entry["practice_status"], str)
                or entry["practice_status"]
                not in {"not_started", "in_progress", "completed", "practiced"}
            ):
                return f"questions[{index}].practice_status is invalid"
            if "target_id" in entry and entry["target_id"] is not None and not _valid_target_name(entry["target_id"]):
                return f"questions[{index}].target_id is invalid"
            for field in (
                "material_ids",
                "source_material_ids",
                "source_refs",
                "story_ids",
                "claim_ids",
            ):
                if field in entry and (
                    not isinstance(entry[field], list)
                    or not all(isinstance(value, str) and value for value in entry[field])
                ):
                    return f"questions[{index}].{field} must contain string IDs"
            if "source_ref" in entry and (
                not isinstance(entry["source_ref"], str) or not entry["source_ref"]
            ):
                return f"questions[{index}].source_ref must be a non-empty string"
    return None


def validate_workspace(root: Path, *, deep: bool = False) -> list[str]:
    """Return stable, human-readable validation errors for career-prep."""

    workspace = _workspace_root(Path(root))
    errors: list[str] = []
    loaded_payloads: dict[str, dict] = {}
    workspace_schema_version: int | None = None

    for relative in REQUIRED_FILES:
        if not (workspace / relative).is_file():
            errors.append(f"E_MISSING: required file '{relative}'")
    for relative in REQUIRED_DIRS:
        if not (workspace / relative).is_dir():
            errors.append(f"E_MISSING: required directory '{relative}'")

    for relative in JSON_FILES:
        path = workspace / relative
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            errors.append(f"E_JSON: '{relative}' cannot be parsed: {exc}")
            continue
        schema_error = _schema_error(
            relative,
            payload,
            require_deep_materials=(
                relative == "materials/index.json" and workspace_schema_version == 2
            ),
        )
        if schema_error:
            errors.append(f"E_SCHEMA: '{relative}': {schema_error}")
            continue
        loaded_payloads[relative] = payload
        if relative == "workspace.json":
            workspace_schema_version = payload["schema_version"]
        if relative == "workspace.json" and payload.get("current_target"):
            target_path = workspace / "targets" / payload["current_target"]
            if (
                not target_path.is_dir()
                or target_path.resolve().parent != (workspace / "targets").resolve()
            ):
                errors.append(
                    "E_CURRENT_TARGET: workspace.json points to missing target "
                    f"'{payload['current_target']}'"
                )

    resume_index = workspace / "candidate/resumes/index.json"
    if resume_index.exists():
        try:
            resume_payload = json.loads(resume_index.read_text(encoding="utf-8"))
            if __package__:
                from .resume_lifecycle import validate_resume_registry
            else:
                from resume_lifecycle import validate_resume_registry
            resume_error = validate_resume_registry(resume_payload)
            if resume_error:
                errors.append(
                    "E_SCHEMA: 'candidate/resumes/index.json': " + resume_error
                )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            errors.append(f"E_JSON: 'candidate/resumes/index.json' cannot be parsed: {exc}")

    claims_payload = loaded_payloads.get("candidate/claims.json", {})
    events_payload = loaded_payloads.get("candidate/retracted-claims.json", {})
    canonical_texts = {
        claim["id"]: claim["text"] for claim in claims_payload.get("claims", [])
    }
    for index, event in enumerate(events_payload.get("claims", [])):
        claim_id = event["id"]
        if claim_id in canonical_texts and event["text"] != canonical_texts[claim_id]:
            errors.append(
                "E_SCHEMA: 'candidate/retracted-claims.json': "
                f"claims[{index}].text does not match canonical claim '{claim_id}'"
            )

    if workspace_schema_version == 2 and len(loaded_payloads) == len(JSON_FILES):
        try:
            errors.extend(validate_artifact_indexes(workspace))
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            ValueError,
            TypeError,
            KeyError,
        ) as exc:
            errors.append(f"E_ARTIFACT_JSON: artifact indexes cannot be validated: {exc}")

        try:
            if __package__:
                from .opportunity_schema import validate_opportunity_workspace
            else:
                from opportunity_schema import validate_opportunity_workspace
            errors.extend(validate_opportunity_workspace(workspace))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            errors.append(
                f"E_OPPORTUNITY_JSON: opportunity indexes cannot be validated: {exc}"
            )

    targets = workspace / "targets"
    if targets.is_dir():
        for target in sorted(path for path in targets.iterdir() if path.is_dir()):
            if not _valid_target_name(target.name):
                errors.append(
                    f"E_TARGET_NAME: '{target.name}' must match "
                    "<company>-<role>-<YYYYMMDD>"
                )
            approval_log = target / "approvals.json"
            if approval_log.exists():
                try:
                    if __package__:
                        from .application_approvals import _load_approvals
                    else:
                        from application_approvals import _load_approvals
                    _load_approvals(approval_log, target.name)
                except (OSError, UnicodeError, ValueError, TypeError, RuntimeError) as exc:
                    errors.append(
                        f"E_SCHEMA: '{approval_log.relative_to(workspace)}': {exc}"
                    )
            if deep:
                research = target / "research"
                if not research.is_dir():
                    continue
                for path in sorted(
                    item
                    for item in research.rglob("*")
                    if item.is_file() and item.suffix.lower() in {".md", ".txt"}
                ):
                    try:
                        text = path.read_text(encoding="utf-8")
                    except (OSError, UnicodeError) as exc:
                        errors.append(f"E_READ: '{path.relative_to(workspace)}': {exc}")
                        continue
                    if "[claim:" in text:
                        errors.append(
                            "E_NAMESPACE: candidate claim reference found in company "
                            f"research '{path.relative_to(workspace)}'"
                        )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a career-prep workspace.")
    parser.add_argument("root", nargs="?", default=".", help="Workspace or project root")
    args = parser.parse_args()

    errors = validate_workspace(Path(args.root), deep=True)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
