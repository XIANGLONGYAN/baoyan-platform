"""Offline checks for the architecture scaffold, not a full JSON Schema validator."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
ERRORS: list[str] = []
IGNORED_DIRECTORIES = {".git", ".venv", "node_modules", "var", "__pycache__", ".pytest_cache", ".next", "dist", "uploads"}


def project_files(suffix: str):
    """Never inspect installed dependencies or private connector runtime files."""
    for directory, subdirectories, files in os.walk(ROOT, followlinks=False):
        subdirectories[:] = [name for name in subdirectories if name not in IGNORED_DIRECTORIES]
        for name in files:
            path = Path(directory) / name
            if path.suffix == suffix and not path.is_symlink():
                yield path


def check(condition: bool, message: str) -> None:
    if not condition:
        ERRORS.append(message)


def read_json(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def within_root(path: Path) -> bool:
    return path.resolve().is_relative_to(ROOT)


def main() -> int:
    documents = {}
    for path in project_files(".json"):
        try:
            documents[path] = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            ERRORS.append(f"Invalid JSON: {path.relative_to(ROOT)}: {exc}")
    if ERRORS:
        return finish()

    # Local references are checked without fetching any remote URI.
    for path, document in documents.items():
        for node in nodes(document):
            ref = node.get("$ref")
            if not isinstance(ref, str) or ":" in ref or ref.startswith("#"):
                continue
            file_part = ref.split("#", 1)[0]
            target = path.parent / file_part
            check(within_root(target) and target.is_file(),
                  f"Unresolved local reference: {path.relative_to(ROOT)} -> {ref}")

    registry = read_json("contracts/modules.json")
    module_ids = [module["id"] for module in registry["modules"]]
    check(len(module_ids) == len(set(module_ids)), "Duplicate module IDs")
    all_capabilities = []
    for module in registry["modules"]:
        directory = ROOT / module["source_path"]
        check(within_root(directory) and (directory / "README.md").is_file(),
              f"Missing module directory or README: {module['id']}")
        for capability in module["capabilities"]:
            all_capabilities.append(capability["id"])
            check(capability["id"].startswith(module["id"] + "."),
                  f"Capability belongs to wrong module: {capability['id']}")
            if module["implementation_status"] in {"planned", "candidate"}:
                check(capability["available"] is False,
                      f"Unimplemented capability marked available: {capability['id']}")
            if capability["available"]:
                check(bool(capability["input_schema"] and capability["result_item_schema"]),
                      f"Available capability lacks schema: {capability['id']}")
            for field in ("input_schema", "result_item_schema"):
                if capability[field]:
                    target = ROOT / "contracts" / capability[field]
                    check(within_root(target) and target.is_file(),
                          f"Missing {field}: {capability['id']}")
    check(len(all_capabilities) == len(set(all_capabilities)), "Duplicate capability IDs")
    create_schema = read_json("contracts/schemas/task-create.v1.schema.json")
    capability_pattern = create_schema["properties"]["capability"]["pattern"]
    check(all(re.fullmatch(capability_pattern, item) for item in all_capabilities),
          "Registered capability does not follow the documented name format")

    states = read_json("contracts/task-states.json")
    transitions = states["transitions"]
    terminals = set(states["terminal"])
    check(states["initial"] in transitions, "Missing initial state")
    check(set(states["resumable"]).issubset(transitions), "Unknown resumable state")
    task_schema = read_json("contracts/schemas/task.v1.schema.json")
    check(set(task_schema["properties"]["status"]["enum"]) == set(transitions),
          "Task status schema differs from state machine")
    for state, targets in transitions.items():
        check(set(targets).issubset(transitions), f"Unknown transition target from {state}")
        if state in terminals:
            check(not targets, f"Terminal state has outgoing transitions: {state}")
        else:
            seen, pending = set(), [state]
            while pending:
                current = pending.pop()
                if current in seen:
                    continue
                seen.add(current)
                pending.extend(transitions.get(current, []))
            check(bool(seen & terminals), f"No terminal state reachable from {state}")

    api = read_json("contracts/openapi.json")
    operations = [operation for path in api["paths"].values() for operation in path.values()]
    ids = [operation["operationId"] for operation in operations]
    check(len(ids) == len(set(ids)), "Duplicate API operation IDs")
    check(all("401" in operation["responses"] for operation in operations),
          "Authentication failure not represented in an API operation")

    request = read_json("contracts/examples/xhs-task-request.json")
    check(bool(re.fullmatch(capability_pattern, request["capability"])),
          "Example capability name does not follow the draft format")
    check(len(request["input"]["queries"]) <= request["input"]["budget"]["max_queries"],
          "Example query count exceeds its budget")
    snapshot = read_json("contracts/examples/task-awaiting-access.json")
    check(snapshot["status"] == "awaiting_access" and
          snapshot["next_action"]["kind"] == "restore_access", "Invalid access-wait example")

    # Detect accidental double escaping when migrating the source URL expression.
    note_schema = read_json("contracts/schemas/xhs-evidence.v1.schema.json")
    pattern = note_schema["properties"]["source_url"]["pattern"]
    check(bool(re.fullmatch(pattern, "https://www.xiaohongshu.com/explore/synthetic-note")),
          "Canonical source URL pattern does not match an ordinary source URL")
    check(not re.fullmatch(pattern, "https://www.xiaohongshu.com/explore/synthetic-note?xsec_token=demo"),
          "Source URL pattern admits access parameters")

    pilot = read_json("backend/src/baoyan/modules/xiaohongshu/evals/pilot.json")
    check(pilot["status"] == "planned_not_executed", "Pilot incorrectly presented as executed")
    check(bool(pilot["disciplines"]), "Pilot needs at least one discipline")

    for path in project_files(".md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            if target.startswith(("https://", "http://", "#", "mailto:")):
                continue
            local = path.parent / target.split("#", 1)[0]
            check(local.exists(), f"Broken local documentation link: {path.relative_to(ROOT)} -> {target}")

    if not ERRORS:
        print(f"PASS: {len(module_ids)} registered modules, {len(ids)} draft API operations, "
              f"{len(transitions)} task states and {len(documents)} JSON documents checked.")
        print("Checks cover scaffold consistency, local references and selected invariants only.")
        print("This does not verify application behavior, live connectors or full JSON Schema compliance.")
        print("Business boundaries are undecided; an empty module registry is valid at this stage.")
    return finish()


def finish() -> int:
    for error in ERRORS:
        print("FAIL:", error, file=sys.stderr)
    return 1 if ERRORS else 0


if __name__ == "__main__":
    raise SystemExit(main())
