#!/usr/bin/env python3
"""Create a visible, versioned career-prep workspace without overwriting files."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
from typing import Any
import uuid

if __package__:
    from .workspace_state import new_workspace_state
else:
    from workspace_state import new_workspace_state


WORKSPACE_DIRS = (
    "candidate",
    "materials",
    "story-bank",
    "question-bank",
    "targets",
    "outputs/resumes",
    "outputs/interview-packs",
)

OPPORTUNITY_DIRS = (
    "opportunities/snapshots",
    "opportunities/scan-runs",
    "candidate/resumes/baseline",
)

DEFAULT_JSON: dict[str, dict[str, Any]] = {
    "candidate/claims.json": {"schema_version": 1, "claims": []},
    "candidate/retracted-claims.json": {"schema_version": 1, "claims": []},
    "materials/index.json": {"schema_version": 2, "materials": [], "legacy_materials": []},
    "question-bank/questions.json": {"schema_version": 1, "questions": []},
}

OPPORTUNITY_JSON: dict[str, dict[str, Any]] = {
    "opportunities/sources.json": {"schema_version": 1, "sources": []},
    "opportunities/jobs.json": {"schema_version": 1, "jobs": []},
    "opportunities/scores.json": {"schema_version": 1, "scores": []},
    "candidate/preferences.json": {"schema_version": 1, "preferences": {}},
    "candidate/resumes/index.json": {"schema_version": 1, "resumes": []},
}

PROFILE_TEMPLATE = """# 候选人档案

## 基本信息

- 状态：待补充

## 求职方向

- 状态：待补充
"""


def _write_json_exclusively(path: Path, payload: dict[str, Any]) -> bool:
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except FileExistsError:
        return False
    return True


def _material_index_default(workspace: Path) -> dict[str, Any]:
    """Keep a pre-existing V1 workspace internally consistent when repaired."""

    try:
        state = json.loads((workspace / "workspace.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        state = None
    if isinstance(state, dict) and type(state.get("schema_version")) is int and state.get(
        "schema_version"
    ) == 1:
        return {"schema_version": 1, "materials": []}
    return {"schema_version": 2, "materials": [], "legacy_materials": []}


def _workspace_schema_version(workspace: Path) -> int | None:
    try:
        payload = json.loads(
            (workspace / "workspace.json").read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    version = payload.get("schema_version") if isinstance(payload, dict) else None
    return version if type(version) is int else None


def ensure_opportunity_workspace(workspace: Path) -> list[str]:
    """Add the optional opportunity layout to a valid V2 workspace idempotently."""

    workspace = Path(workspace)
    if _workspace_schema_version(workspace) != 2:
        return []
    for relative in OPPORTUNITY_DIRS:
        (workspace / relative).mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for relative, payload in OPPORTUNITY_JSON.items():
        if _write_json_exclusively(workspace / relative, payload):
            created.append(relative)
    return created


def init_workspace(root: Path, language: str = "zh-CN") -> dict[str, object]:
    """Create missing workspace entries and never replace an existing file."""

    project_root = Path(root).expanduser().resolve()
    workspace = project_root / "career-prep"
    existed = workspace.exists()
    workspace.mkdir(parents=True, exist_ok=True)

    for relative in WORKSPACE_DIRS:
        (workspace / relative).mkdir(parents=True, exist_ok=True)

    created: list[str] = []
    state = new_workspace_state(
        language=language,
        workspace_id="workspace-" + uuid.uuid4().hex[:12],
        now=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    if _write_json_exclusively(workspace / "workspace.json", state):
        created.append("workspace.json")

    profile_path = workspace / "candidate/profile.md"
    try:
        with profile_path.open("x", encoding="utf-8") as handle:
            handle.write(PROFILE_TEMPLATE)
        created.append("candidate/profile.md")
    except FileExistsError:
        pass

    default_json = dict(DEFAULT_JSON)
    default_json["materials/index.json"] = _material_index_default(workspace)
    for relative, payload in default_json.items():
        if _write_json_exclusively(workspace / relative, payload):
            created.append(relative)

    created.extend(ensure_opportunity_workspace(workspace))

    return {
        "status": "existing" if existed else "created",
        "workspace": str(workspace),
        "created": created,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create a career-prep workspace without overwriting existing files."
    )
    parser.add_argument("root", nargs="?", default=".", help="Project root")
    parser.add_argument("--language", default="zh-CN", help="Default language")
    args = parser.parse_args()

    result = init_workspace(Path(args.root), language=args.language)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
