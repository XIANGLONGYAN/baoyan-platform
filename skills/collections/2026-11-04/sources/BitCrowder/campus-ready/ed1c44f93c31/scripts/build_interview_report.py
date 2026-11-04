#!/usr/bin/env python3
"""Build an interview-report payload from one current V2 target."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any
from urllib.parse import quote

if __package__:
    from .artifact_schema import (
        claim_eligibility_state_from_payloads,
        mock_event_history_errors,
        validate_artifact,
    )
    from .calculate_readiness import (
        dependency_status,
        question_user_status,
        story_user_status,
    )
    from .render_interview_html import _filename_component, render_report
    from .validate_workspace import _schema_error, _valid_target_name
    from .workspace_state import (
        ensure_workspace_directory,
        locate_workspace,
        read_stable_bytes_at,
        workspace_directory_fd,
    )
else:
    from artifact_schema import (
        claim_eligibility_state_from_payloads,
        mock_event_history_errors,
        validate_artifact,
    )
    from calculate_readiness import (
        dependency_status,
        question_user_status,
        story_user_status,
    )
    from render_interview_html import _filename_component, render_report
    from validate_workspace import _schema_error, _valid_target_name
    from workspace_state import (
        ensure_workspace_directory,
        locate_workspace,
        read_stable_bytes_at,
        workspace_directory_fd,
    )


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = ROOT / "assets/interview-report-template.html"
PRACTICE_SCHEMA_VERSION = 1
READY_ANSWER_STATUSES = {"ready", "已完成", "practiced"}


def _read_workspace_bytes(
    workspace: Path, path: Path, *, label: str, allow_missing: bool = False
) -> bytes | None:
    """Bind a workspace-confined file and every parent component to stable identities."""

    try:
        path = Path(path)
        relative = path.relative_to(workspace)
        if any(part in {".", ".."} for part in relative.parts):
            raise ValueError(f"{label} contains an unsafe component")
        with workspace_directory_fd(
            workspace, path.parent, label=f"{label} source parent"
        ) as parent_fd:
            parent_before = os.fstat(parent_fd)
            try:
                os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                if allow_missing:
                    return None
                raise
            data, _ = read_stable_bytes_at(parent_fd, path.name)
        with workspace_directory_fd(
            workspace, path.parent, label=f"{label} source parent after read"
        ) as current_parent_fd:
            parent_after = os.fstat(current_parent_fd)
        if (parent_before.st_dev, parent_before.st_ino) != (
            parent_after.st_dev,
            parent_after.st_ino,
        ):
            raise ValueError(f"{label} source parent identity changed")
        return data
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(label):
            raise
        raise ValueError(f"cannot read {label} from an unsafe or symlinked source: {exc}") from exc


def _load_json(
    workspace: Path, path: Path, *, label: str, allow_missing: bool = False
) -> dict[str, Any] | None:
    data = _read_workspace_bytes(
        workspace, path, label=label, allow_missing=allow_missing
    )
    if data is None:
        return None
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must contain an object")
    return payload


def _require_envelope(
    payload: dict[str, Any], version: int, collection: str, label: str
) -> list[Any]:
    if (
        set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != version
        or not isinstance(payload.get(collection), list)
    ):
        raise ValueError(
            f"{label} must contain integer schema_version {version} and {collection}"
        )
    return payload[collection]


def _require_artifact(kind: str, record: object, label: str) -> dict[str, Any]:
    errors = validate_artifact(kind, record)
    if errors:
        raise ValueError(f"{label}: {errors[0]}")
    assert isinstance(record, dict)
    return record


def _direct_current_target(
    workspace: Path, state: dict[str, Any], target_id: object
) -> tuple[str, Path]:
    if not isinstance(target_id, str) or not target_id or not _valid_target_name(target_id):
        raise ValueError("target_id must be a valid direct target directory name")
    if state.get("current_target") != target_id:
        raise ValueError("target_id must equal workspace.json current_target")
    target_path = workspace / "targets" / target_id
    try:
        ensure_workspace_directory(
            workspace, workspace / "targets", label="targets directory"
        )
        ensure_workspace_directory(
            workspace, target_path, label="current target directory"
        )
    except OSError as exc:
        raise ValueError("current target directory must be real and non-symlink") from exc
    if not target_path.is_dir() or target_path.resolve().parent != (
        workspace / "targets"
    ).resolve():
        raise ValueError(f"current_target points to missing direct target '{target_id}'")
    return target_id, target_path


def _material_records(workspace: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    payload = _load_json(workspace, workspace / "materials/index.json", label="materials/index.json")
    assert payload is not None
    schema_error = _schema_error(
        "materials/index.json", payload, require_deep_materials=True
    )
    if schema_error:
        raise ValueError(f"materials/index.json: {schema_error}")
    records: dict[str, dict[str, Any]] = {}
    for collection in ("materials", "legacy_materials"):
        for record in payload.get(collection, []):
            if not isinstance(record, dict):
                continue
            material_id = record.get("material_id", record.get("id"))
            if isinstance(material_id, str) and material_id:
                records[material_id] = record
    return records, payload


def _canonical_claim_state(
    workspace: Path, material_payload: dict[str, Any]
) -> tuple[set[str], set[str]]:
    payload = _load_json(
        workspace, workspace / "candidate/claims.json", label="candidate/claims.json"
    )
    assert payload is not None
    schema_error = _schema_error("candidate/claims.json", payload)
    if schema_error:
        raise ValueError(f"candidate/claims.json: {schema_error}")
    retractions = _load_json(
        workspace,
        workspace / "candidate/retracted-claims.json",
        label="candidate/retracted-claims.json",
    )
    assert retractions is not None
    if (
        set(retractions) != {"schema_version", "claims"}
        or type(retractions.get("schema_version")) is not int
        or retractions.get("schema_version") != 1
        or not isinstance(retractions.get("claims"), list)
    ):
        raise ValueError("candidate/retracted-claims.json envelope is invalid")
    known, eligible = claim_eligibility_state_from_payloads(
        payload, retractions, material_payload, "interview"
    )
    retraction_error = _schema_error("candidate/retracted-claims.json", retractions)
    if retraction_error:
        raise ValueError(f"candidate/retracted-claims.json: {retraction_error}")
    return known, known - eligible


def _require_known_claims(
    records: list[dict[str, Any]], known_claim_ids: set[str], kind: str
) -> None:
    for record in records:
        unknown = sorted(set(record.get("claim_ids", [])) - known_claim_ids)
        if unknown:
            raise ValueError(
                f"{kind} '{record.get('id')}' references unknown claim '{unknown[0]}'"
            )


def _selected_stories(
    workspace: Path,
    target_id: str,
    materials: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    path = workspace / "story-bank/index.json"
    payload = _load_json(
        workspace, path, label="story-bank/index.json", allow_missing=True
    )
    if payload is None:
        return [], {}
    records = _require_envelope(
        payload,
        2,
        "stories",
        "story-bank/index.json",
    )
    selected: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for position, raw in enumerate(records):
        story = _require_artifact("story", raw, f"stories[{position}]")
        story_id = story["id"]
        if story_id in by_id:
            raise ValueError(f"duplicate story id '{story_id}'")
        by_id[story_id] = story
        if story["target_id"] not in {None, target_id}:
            continue
        for material_id in story["material_ids"]:
            material = materials.get(material_id)
            if material is None:
                raise ValueError(f"story '{story_id}' references missing material '{material_id}'")
            if material.get("target_id") not in {None, story["target_id"]}:
                raise ValueError(f"story '{story_id}' crosses a target material boundary")
        selected.append(story)
    return selected, by_id


def _selected_questions(
    workspace: Path,
    target_id: str,
    materials: dict[str, dict[str, Any]],
    stories: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    path = workspace / "question-bank/questions.json"
    payload = _load_json(workspace, path, label="question-bank/questions.json")
    assert payload is not None
    records = _require_envelope(payload, 2, "questions", "question-bank/questions.json")
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, raw in enumerate(records):
        question = _require_artifact("question", raw, f"questions[{position}]")
        question_id = question["id"]
        if question_id in seen:
            raise ValueError(f"duplicate question id '{question_id}'")
        seen.add(question_id)
        if question["target_id"] not in {None, target_id}:
            continue
        for material_id in question["source_material_ids"]:
            material = materials.get(material_id)
            if material is None:
                raise ValueError(
                    f"question '{question_id}' references missing material '{material_id}'"
                )
            if material.get("target_id") not in {None, question["target_id"]}:
                raise ValueError(f"question '{question_id}' crosses a target material boundary")
        for story_id in question["story_ids"]:
            story = stories.get(story_id)
            if story is None:
                raise ValueError(f"question '{question_id}' references missing story '{story_id}'")
            if story["target_id"] not in {None, question["target_id"]}:
                raise ValueError(f"question '{question_id}' crosses a story target boundary")
        selected.append(question)
    return sorted(selected, key=lambda item: (item["priority"], item["id"]))


def _current_events(
    workspace: Path, target_path: Path, target_id: str, question_ids: set[str]
) -> list[dict[str, Any]]:
    path = target_path / "mock-events.json"
    payload = _load_json(
        workspace, path, label="current target mock-events.json", allow_missing=True
    )
    if payload is None:
        return []
    records = _require_envelope(
        payload,
        1,
        "events",
        "mock-events.json",
    )
    errors = mock_event_history_errors(
        records,
        expected_target_id=target_id,
        known_question_ids=question_ids,
    )
    if errors:
        raise ValueError(errors[0])
    return [record for record in records if isinstance(record, dict)]


def _current_debriefs(
    workspace: Path,
    target_path: Path,
    target_id: str,
    question_ids: set[str],
    event_ids: set[str],
    materials: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    path = target_path / "debriefs/index.json"
    payload = _load_json(
        workspace, path, label="current target debriefs/index.json", allow_missing=True
    )
    if payload is None:
        return []
    records = _require_envelope(
        payload,
        1,
        "debriefs",
        "debriefs/index.json",
    )
    debriefs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, raw in enumerate(records):
        debrief = _require_artifact("debrief", raw, f"debriefs[{position}]")
        if debrief["id"] in seen:
            raise ValueError(f"duplicate debrief id '{debrief['id']}'")
        seen.add(debrief["id"])
        if debrief["target_id"] != target_id:
            raise ValueError(f"debrief '{debrief['id']}' crosses the current target boundary")
        if debrief["question_id"] not in question_ids:
            raise ValueError(f"debrief '{debrief['id']}' references an unknown question")
        if not set(debrief["mock_event_ids"]).issubset(event_ids):
            raise ValueError(f"debrief '{debrief['id']}' references an unknown mock event")
        for material_id in debrief["source_material_ids"]:
            material = materials.get(material_id)
            if material is None or material.get("target_id") not in {None, target_id}:
                raise ValueError(f"debrief '{debrief['id']}' crosses a material boundary")
        debriefs.append(debrief)
    return debriefs


def _read_confined_markdown(
    workspace: Path, path: Path, parent: Path, *, label: str
) -> str | None:
    """Read one explicit Markdown basename through descriptor-safe workspace IO."""

    if path.parent != parent or path.suffix.lower() != ".md":
        raise ValueError(f"{label} path is outside its allowed directory")
    data = _read_workspace_bytes(
        workspace, path, label=label, allow_missing=True
    )
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeError as exc:
        raise ValueError(f"cannot read {label}: {exc}") from exc


def _plan_priorities(workspace: Path, target_path: Path) -> list[str]:
    plan_dir = target_path / "interview-plan"
    try:
        with workspace_directory_fd(
            workspace, target_path, label="current target directory for plan"
        ) as target_fd:
            try:
                plan_info = os.stat(
                    "interview-plan", dir_fd=target_fd, follow_symlinks=False
                )
            except FileNotFoundError:
                return []
            if stat.S_ISLNK(plan_info.st_mode) or not stat.S_ISDIR(plan_info.st_mode):
                raise ValueError("interview plan directory must be real and non-symlink")
        ensure_workspace_directory(
            workspace, plan_dir, label="interview plan directory"
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(
            "interview plan directory must be real and non-symlink"
        ) from exc
    text = _read_confined_markdown(
        workspace, plan_dir / "plan.md", plan_dir, label="interview plan"
    )
    if text is None:
        return []
    priorities: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*(?:\d+[.)．、]|[-*])\s+(.+?)\s*$", line)
        if match:
            priorities.append(match.group(1).rstrip("；;."))
        if len(priorities) == 3:
            break
    return priorities


def _stable_practice_id(workspace_id: str, target_id: str, question_id: str) -> str:
    identity = "\0".join((workspace_id, target_id, question_id)).encode("utf-8")
    return "practice-" + hashlib.sha256(identity).hexdigest()


def _event_answer(events: list[dict[str, Any]], question_id: str) -> str | None:
    eligible_types = {"recommended_answer", "reanswer", "original_answer"}
    candidates = [
        event for event in events
        if event["question_id"] == question_id and event["event_type"] in eligible_types
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item["sequence"])["content"]


def build_report_payload(root: Path, target_id: str) -> dict[str, Any]:
    """Return a safe JSON payload for exactly the persisted current target."""

    workspace = locate_workspace(Path(root))
    state = _load_json(workspace, workspace / "workspace.json", label="workspace.json")
    assert state is not None
    state_error = _schema_error("workspace.json", state)
    if state_error or state.get("schema_version") != 2:
        raise ValueError(f"workspace.json must be a valid V2 workspace: {state_error or 'schema_version'}")
    target_id, target_path = _direct_current_target(workspace, state, target_id)

    target_envelope = _load_json(
        workspace, target_path / "target.json", label="current target target.json"
    )
    assert target_envelope is not None
    if (
        set(target_envelope) != {"schema_version", "target"}
        or type(target_envelope.get("schema_version")) is not int
        or target_envelope.get("schema_version") != 1
    ):
        raise ValueError("target.json envelope is invalid")
    target = _require_artifact("target", target_envelope.get("target"), "target.json")
    if target["id"] != target_id:
        raise ValueError("target.json id does not match current_target")

    materials, material_payload = _material_records(workspace)
    known_claim_ids, invalid_claims = _canonical_claim_state(
        workspace, material_payload
    )
    for material_id in target["source_material_ids"]:
        material = materials.get(material_id)
        if material is None:
            raise ValueError(f"target references missing material '{material_id}'")
        if material.get("target_id") not in {None, target_id}:
            raise ValueError(f"target references another target's material '{material_id}'")

    stories, stories_by_id = _selected_stories(workspace, target_id, materials)
    _require_known_claims(stories, known_claim_ids, "story")
    questions = _selected_questions(
        workspace, target_id, materials, stories_by_id
    )
    _require_known_claims(questions, known_claim_ids, "question")
    question_ids = {question["id"] for question in questions}
    events = _current_events(workspace, target_path, target_id, question_ids)
    debriefs = _current_debriefs(
        workspace,
        target_path,
        target_id,
        question_ids,
        {event["id"] for event in events},
        materials,
    )
    _require_known_claims(debriefs, known_claim_ids, "debrief")

    workspace_id = state["workspace_id"]
    material_statuses = {
        material_id: str(material.get("parse_status", "indexed"))
        for material_id, material in materials.items()
    }
    story_statuses: dict[str, str] = {}
    claim_backed_ready_stories: set[str] = set()
    for story in stories:
        dependency, _ = dependency_status(
            story, invalid_claims, material_statuses, known_claim_ids
        )
        story_status = story_user_status(story, dependency)
        story_statuses[story["id"]] = story_status
        if story_status == "可直接使用" and story["claim_ids"]:
            claim_backed_ready_stories.add(story["id"])
    debriefs_missing_evidence: set[str] = set()
    for debrief in debriefs:
        dependency, _ = dependency_status(
            debrief, invalid_claims, material_statuses, known_claim_ids
        )
        if dependency or debrief["status"] == "missing_evidence":
            debriefs_missing_evidence.add(debrief["question_id"])
    rendered_questions: list[dict[str, Any]] = []
    practice_owners: dict[str, str] = {}
    for question in questions:
        question_id = question["id"]
        practice_id = _stable_practice_id(workspace_id, target_id, question_id)
        collision_owner = practice_owners.get(practice_id)
        if collision_owner is not None and collision_owner != question_id:
            raise ValueError(
                f"stable practice_id collision between '{collision_owner}' and '{question_id}'"
            )
        practice_owners[practice_id] = question_id

        dependency, _ = dependency_status(
            question, invalid_claims, material_statuses, known_claim_ids
        )
        readiness_status = question_user_status(
            question,
            dependency,
            story_statuses,
            claim_backed_ready_stories,
        )
        missing_evidence = (
            readiness_status == "缺少证据"
            or question_id in debriefs_missing_evidence
        )
        answer = None if missing_evidence else _event_answer(events, question_id)
        answer_ready = (
            question["answer_status"] in READY_ANSWER_STATUSES
            and readiness_status == "可直接使用"
            and bool(answer)
        )
        if missing_evidence:
            display_status = "缺少证据"
            answer_status = "missing_evidence"
        elif answer_ready:
            display_status = "已完成"
            answer_status = "ready"
        else:
            display_status = "待补充"
            answer_status = (
                question["answer_status"]
                if question["answer_status"] in {"draft", "pending", "待补充"}
                else "pending"
            )

        rendered_questions.append(
            {
                "id": question_id,
                "practice_id": practice_id,
                "company": target["company"],
                "question": question["question"],
                "round": question["round"],
                "type": question["track"],
                "track": question["track"],
                "priority": question["priority"],
                "status": display_status,
                "source": question["source_type"],
                "source_material_ids": list(question["source_material_ids"]),
                "story_ids": list(question["story_ids"]),
                "claim_ids": list(question["claim_ids"]),
                "keywords": list(question["story_ids"]),
                "answer_status": answer_status,
                "practice_status": question["practice_status"],
                "answer_30": "待补充",
                "answer_90": answer if answer_ready else "待补充",
                "answer_deep": answer if answer_ready else "待补充",
            }
        )

    priorities = _plan_priorities(workspace, target_path)
    if not priorities:
        priorities = [f"补充：{question['question']}" for question in questions[:3]]
    payload = {
        "schema_version": 1,
        "practice_schema_version": PRACTICE_SCHEMA_VERSION,
        "workspace_id": workspace_id,
        "target_id": target_id,
        "practice_storage_key": (
            f"campus-ready:{quote(workspace_id, safe='')}:{quote(target_id, safe='')}:practice"
        ),
        "title": f"{target['company']} {target['role']} 面试准备",
        "company": target["company"],
        "role": target["role"],
        "date": target["date"],
        "priorities": priorities[:3],
        "source_material_ids": list(target["source_material_ids"]),
        "story_ids": [story["id"] for story in stories],
        "questions": rendered_questions,
    }
    return payload


def _write_html_exclusive(
    payload: dict[str, Any],
    requested: Path,
    template: Path,
    *,
    workspace: Path,
) -> Path:
    """Exclusively write HTML inside the authenticated workspace interview-packs fd."""

    workspace = Path(workspace).absolute()
    requested = Path(requested).absolute()
    output_root = workspace / "outputs/interview-packs"
    automatic = requested == output_root
    if not automatic and (
        requested.parent != output_root
        or requested.suffix.lower() != ".html"
        or requested.name in {".", ".."}
    ):
        raise ValueError("HTML output must be confined to workspace outputs/interview-packs")
    try:
        ensure_workspace_directory(
            workspace, workspace / "outputs", label="workspace outputs directory"
        )
        ensure_workspace_directory(
            workspace, output_root, label="interview-packs output directory"
        )
        html = render_report(payload, template)
        with workspace_directory_fd(
            workspace, output_root, label="interview-packs output directory"
        ) as output_fd:
            original_parent = os.fstat(output_fd)
            if automatic:
                company = _filename_component(payload.get("company"), "company")
                role = _filename_component(payload.get("role"), "role")
                report_date = _filename_component(payload.get("date"), "date")
                if not re.fullmatch(r"\d{8}", report_date):
                    raise ValueError("'date' must use YYYYMMDD for automatic version naming")
                try:
                    datetime.strptime(report_date, "%Y%m%d")
                except ValueError as exc:
                    raise ValueError("'date' must be a valid calendar date") from exc
                stem = f"{company}-{role}-{report_date}"
                version_pattern = re.compile(
                    rf"^{re.escape(stem)}-v([1-9][0-9]*)\.html$"
                )
                versions: list[int] = []
                for name in os.listdir(output_fd):
                    match = version_pattern.fullmatch(name)
                    if not match:
                        continue
                    info = os.stat(name, dir_fd=output_fd, follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                        raise ValueError("versioned HTML output leaf must be regular and non-symlink")
                    versions.append(int(match.group(1)))
                version = max(versions, default=0) + 1
                name = f"{stem}-v{version}.html"
            else:
                name = requested.name

            data = html.encode("utf-8")
            while True:
                descriptor: int | None = None
                created = False
                completed = False
                try:
                    descriptor = os.open(
                        name,
                        os.O_CREAT
                        | os.O_EXCL
                        | os.O_WRONLY
                        | getattr(os, "O_NOFOLLOW", 0),
                        0o600,
                        dir_fd=output_fd,
                    )
                    created = True
                    with workspace_directory_fd(
                        workspace,
                        output_root,
                        label="interview-packs output directory after allocation",
                    ) as current_fd:
                        current_parent = os.fstat(current_fd)
                    if (original_parent.st_dev, original_parent.st_ino) != (
                        current_parent.st_dev,
                        current_parent.st_ino,
                    ):
                        raise ValueError("interview-packs output directory identity changed")
                    opened = os.fstat(descriptor)
                    path_info = os.stat(name, dir_fd=output_fd, follow_symlinks=False)
                    if (
                        not stat.S_ISREG(opened.st_mode)
                        or stat.S_ISLNK(path_info.st_mode)
                        or (opened.st_dev, opened.st_ino)
                        != (path_info.st_dev, path_info.st_ino)
                    ):
                        raise ValueError("HTML output leaf identity is unsafe")
                    view = memoryview(data)
                    while view:
                        written = os.write(descriptor, view)
                        if written <= 0:
                            raise OSError("HTML output write made no progress")
                        view = view[written:]
                    os.fsync(descriptor)
                    with workspace_directory_fd(
                        workspace,
                        output_root,
                        label="interview-packs output directory after write",
                    ) as final_parent_fd:
                        final_parent = os.fstat(final_parent_fd)
                    final_leaf = os.stat(
                        name, dir_fd=output_fd, follow_symlinks=False
                    )
                    if (
                        (original_parent.st_dev, original_parent.st_ino)
                        != (final_parent.st_dev, final_parent.st_ino)
                        or stat.S_ISLNK(final_leaf.st_mode)
                        or (opened.st_dev, opened.st_ino)
                        != (final_leaf.st_dev, final_leaf.st_ino)
                    ):
                        raise ValueError("HTML output identity changed during write")
                    completed = True
                    return output_root / name
                except FileExistsError as exc:
                    info = os.stat(name, dir_fd=output_fd, follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                        raise ValueError("HTML output leaf must be regular and non-symlink") from exc
                    if not automatic:
                        raise ValueError(f"output already exists: {output_root / name}") from exc
                    version += 1
                    name = f"{stem}-v{version}.html"
                except (OSError, RuntimeError) as exc:
                    raise ValueError(f"unsafe HTML output identity changed: {exc}") from exc
                finally:
                    if descriptor is not None:
                        os.close(descriptor)
                    if created and not completed:
                        # Any failed allocated leaf is removed from the retained safe directory.
                        try:
                            if os.stat(name, dir_fd=output_fd, follow_symlinks=False):
                                os.unlink(name, dir_fd=output_fd)
                        except OSError:
                            pass
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"unsafe HTML output identity or symlink boundary: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a current-target interview report payload. JSON is the default output."
    )
    parser.add_argument("root", nargs="?", default=".", help="Project or workspace root")
    parser.add_argument("target_id", nargs="?", help="Existing current target ID")
    parser.add_argument(
        "--html",
        nargs="?",
        const="",
        metavar="OUTPUT",
        help="Optionally render exclusive/versioned HTML; defaults to workspace outputs",
    )
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    args = parser.parse_args()

    try:
        workspace = locate_workspace(Path(args.root))
        target_id = args.target_id
        if target_id is None:
            state = _load_json(
                workspace, workspace / "workspace.json", label="workspace.json"
            )
            assert state is not None
            target_id = state.get("current_target")
        payload = build_report_payload(workspace, target_id)
        if args.html is not None:
            requested = (
                Path(args.html)
                if args.html
                else workspace / "outputs/interview-packs"
            )
            output = _write_html_exclusive(
                payload, requested, Path(args.template), workspace=workspace
            )
            print(output)
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
