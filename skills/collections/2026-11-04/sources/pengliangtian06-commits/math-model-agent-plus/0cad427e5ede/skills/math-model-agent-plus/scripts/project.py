#!/usr/bin/env python3
"""Initialize and safely transition a Math Model Agent Plus project."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from _common import (
    append_command,
    atomic_write_text,
    load_json,
    load_manifest,
    manifest_basis_sha256,
    manifest_path,
    project_root,
    resolve_project_path,
    safe_relative,
    sha256_file,
    slugify,
    utc_now,
    write_manifest,
)


PHASES = ("intake", "analysis", "implementation", "visualization", "writing", "audit")
PHASE_LABELS = {
    "intake": "启动与预检",
    "analysis": "分析与建模",
    "implementation": "编码与统计验证",
    "visualization": "数据图与概念图",
    "writing": "论文写作",
    "audit": "独立验收",
}


def resolve_project_write_path(root: Path, relative: str) -> Path:
    """Resolve a generated path while refusing every symlink in its lexical path."""
    raw = Path(relative)
    if raw.is_absolute() or not raw.parts or ".." in raw.parts:
        raise ValueError(f"generated path must be normalized and project-relative: {relative}")
    target = resolve_project_path(root, relative)
    current = root.resolve()
    for part in raw.parts:
        current /= part
        if current.is_symlink():
            raise ValueError(f"generated path must not traverse a symlink: {relative}")
    return target


def text_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
ACTIONABLE = {"pending", "stale", "revision_required", "failed"}
REQUIRED_ARTIFACTS = {
    "intake": ["plan.md", "todo.md", "run-manifest.json"],
    "analysis": [
        "reports/ANALYSIS_MODELING_REPORT.md",
        "reports/CLAIM_EVIDENCE_LEDGER.md",
    ],
    "implementation": [
        "code/run_all.py",
        "results/results.json",
        "reports/RESULTS_REPORT.md",
    ],
    "visualization": ["figures/manifest.json", "reports/FIGURE_REPORT.md"],
    "writing": ["paper/submission.pdf", "paper/visual-qa.json"],
    "audit": [
        "reports/verify.json",
        "reports/VERIFY_REPORT.md",
        "paper/submission.pdf",
        "paper/visual-qa.json",
    ],
}


def phase_index(phase: str) -> int:
    try:
        return PHASES.index(phase)
    except ValueError as exc:
        raise ValueError(f"unknown phase: {phase}") from exc


def phase_record(status: str = "pending") -> dict[str, Any]:
    return {
        "status": status,
        "artifacts": [],
        "summary": "",
        "approval": None,
        "updated_at": utc_now(),
    }


def artifact_snapshots(root: Path, artifacts: list[str]) -> list[dict[str, Any]]:
    snapshots: list[dict[str, Any]] = []
    for relative in artifacts:
        # These machine-generated status views legitimately change after every
        # transition, so hashing them would invalidate all prior approvals.
        if relative in {"run-manifest.json", "plan.md", "todo.md"}:
            continue
        path = resolve_project_path(root, relative)
        if path.is_file():
            snapshots.append(
                {
                    "path": relative,
                    "sha256": sha256_file(path),
                    "size": path.stat().st_size,
                }
            )
    return sorted(snapshots, key=lambda item: item["path"])


def require_not_aborted(manifest: dict[str, Any]) -> None:
    if manifest.get("project_status") == "aborted":
        raise ValueError("project is aborted and cannot transition; initialize a new project")


def approved_artifact_changes(root: Path, manifest: dict[str, Any]) -> list[tuple[str, str]]:
    changes: list[tuple[str, str]] = []
    phases = manifest.get("phases", {})
    for phase in PHASES:
        record = phases.get(phase)
        if not isinstance(record, dict) or record.get("status") != "approved":
            continue
        approval = record.get("approval")
        if not isinstance(approval, dict):
            changes.append((phase, "approved phase has no approval record"))
            continue
        stored = approval.get("artifacts")
        stored_basis = approval.get("manifest_basis_sha256")
        if not isinstance(stored, list) or not isinstance(stored_basis, str):
            changes.append((phase, "legacy approval lacks artifact snapshots or manifest basis"))
            continue
        try:
            current = artifact_snapshots(root, record.get("artifacts", []))
            if current != stored:
                changes.append((phase, "approved artifact snapshot changed"))
            if manifest_basis_sha256(manifest, phase) != stored_basis:
                changes.append((phase, "approved manifest basis changed"))
        except (OSError, ValueError, TypeError) as exc:
            changes.append((phase, str(exc)))
    return changes


def persist_integrity_failure(
    root: Path,
    manifest: dict[str, Any],
    phase: str,
    decision: str,
    details: list[str],
) -> None:
    mark_from(manifest, phase)
    manifest["project_status"] = "blocked"
    manifest.setdefault("decision_log", []).append(
        {
            "at": utc_now(),
            "phase": phase,
            "decision": decision,
            "note": "; ".join(details),
        }
    )
    write_manifest(root, manifest)
    sync_views(root, manifest)


def enforce_project_integrity(root: Path, manifest: dict[str, Any]) -> None:
    require_not_aborted(manifest)
    changed_inputs = verify_inputs(root, manifest)
    if changed_inputs:
        persist_integrity_failure(root, manifest, "analysis", "input_integrity_failed", changed_inputs)
        raise ValueError(
            "registered inputs changed; analysis and downstream phases were marked stale; "
            "register the new hashes with the inputs command"
        )
    changed_artifacts = approved_artifact_changes(root, manifest)
    if changed_artifacts:
        earliest = min((phase for phase, _ in changed_artifacts), key=phase_index)
        details = [f"{phase}: {reason}" for phase, reason in changed_artifacts]
        persist_integrity_failure(root, manifest, earliest, "approved_integrity_failed", details)
        raise ValueError(
            f"approved phase integrity failed at {earliest}; that phase and downstream phases "
            "were marked stale"
        )


def require_audit_pass(root: Path, manifest: dict[str, Any]) -> None:
    issues = manifest.get("open_issues", [])
    if not isinstance(issues, list):
        raise ValueError("audit approval requires open_issues to be a JSON array")
    unresolved: list[str] = []
    for issue in issues:
        if not isinstance(issue, dict):
            unresolved.append("malformed issue")
        elif issue.get("status") != "resolved":
            unresolved.append(str(issue.get("id") or issue.get("description") or "malformed issue"))
    if unresolved:
        raise ValueError("audit approval requires all open issues to be resolved: " + ", ".join(unresolved))
    payload = load_json(root / "reports" / "verify.json")
    if not isinstance(payload, dict):
        raise ValueError("reports/verify.json must contain a JSON object")
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("reports/verify.json is missing summary")
    conclusion = str(payload.get("conclusion", summary.get("conclusion", ""))).upper()
    hard_errors = summary.get("hard_errors")
    required_not_checked = summary.get("required_not_checked", 0)
    visual_qa_passed = summary.get("visual_qa_passed")
    if conclusion != "PASS" or hard_errors != 0:
        raise ValueError("audit approval requires verify.json conclusion PASS with zero hard errors")
    if required_not_checked != 0:
        raise ValueError("audit approval requires zero required checks left not_checked")
    if visual_qa_passed is not True:
        raise ValueError("audit approval requires visual_qa_passed=true")
    provenance = payload.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("audit approval requires verify.json provenance bindings")
    expected_basis = manifest_basis_sha256(manifest, "audit")
    if provenance.get("manifest_basis_sha256") != expected_basis:
        raise ValueError("verify.json is not bound to the current audit manifest basis")
    submission = resolve_project_path(root, "paper/submission.pdf")
    if not submission.is_file() or provenance.get("submission_sha256") != sha256_file(submission):
        raise ValueError("verify.json is not bound to the current submission.pdf")
    qa_relative = provenance.get("visual_qa_path")
    if not isinstance(qa_relative, str):
        raise ValueError("verify.json provenance is missing visual_qa_path")
    qa_path = resolve_project_path(root, qa_relative)
    if not qa_path.is_file() or provenance.get("visual_qa_sha256") != sha256_file(qa_path):
        raise ValueError("verify.json is not bound to the current visual QA record")
    qa = load_json(qa_path)
    if not isinstance(qa, dict):
        raise ValueError("visual QA record must contain a JSON object")
    if qa.get("pdf_sha256") != provenance.get("submission_sha256"):
        raise ValueError("visual QA is not bound to the current submission PDF")
    if qa.get("page_count") != provenance.get("submission_page_count"):
        raise ValueError("visual QA page count differs from verify.json provenance")


def create_layout(root: Path) -> None:
    relatives = (
        "inputs",
        "data/raw",
        "data/processed",
        "code",
        "results",
        "figures",
        "references",
        "paper/generated",
        "reports",
    )
    targets = [(relative, resolve_project_write_path(root, relative)) for relative in relatives]
    for relative, target in targets:
        if target.exists() and not target.is_dir():
            raise ValueError(f"project layout path is not a directory: {relative}")
    for relative, target in targets:
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            raise ValueError(f"project layout path is not a directory: {relative}")


def parse_input(spec: str) -> tuple[str, Path]:
    if "=" not in spec:
        return "attachment", Path(spec)
    role, raw_path = spec.split("=", 1)
    role = role.strip() or "attachment"
    return role, Path(raw_path)


def register_input(root: Path, spec: str) -> dict[str, Any]:
    role, raw_path = parse_input(spec)
    source = raw_path.expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"input file not found: {source}")
    try:
        relative = source.relative_to(root)
        registered = source
    except ValueError:
        digest = sha256_file(source)
        stem = Path(source.name).stem
        suffix = Path(source.name).suffix
        names = [source.name]
        for length in (8, 12, 16, 24, 32, 48, 64):
            candidate = f"{stem}-{digest[:length]}{suffix}"
            if candidate not in names:
                names.append(candidate)
        counter = 2
        while True:
            name = names.pop(0) if names else f"{stem}-{digest}-{counter}{suffix}"
            if not names and name.endswith(f"-{counter}{suffix}"):
                counter += 1
            target = resolve_project_write_path(root, f"inputs/{name}")
            if target.exists():
                if target.is_file() and sha256_file(target) == digest:
                    registered = target
                    break
                continue
            try:
                with source.open("rb") as reader, target.open("xb") as writer:
                    shutil.copyfileobj(reader, writer)
            except FileExistsError:
                continue
            except BaseException:
                target.unlink(missing_ok=True)
                raise
            if sha256_file(target) != digest:
                target.unlink(missing_ok=True)
                raise ValueError(f"input changed while it was copied: {source}")
            registered = target
            break
    return {
        "path": safe_relative(registered, root),
        "sha256": sha256_file(registered),
        "size": registered.stat().st_size,
        "role": role,
    }


def verify_inputs(root: Path, manifest: dict[str, Any]) -> list[str]:
    changed: list[str] = []
    for record in manifest.get("inputs", []):
        path = resolve_project_path(root, record["path"])
        if not path.is_file() or sha256_file(path) != record["sha256"]:
            changed.append(record["path"])
    return changed


def mark_from(manifest: dict[str, Any], phase: str, status: str = "stale") -> None:
    for current in PHASES[phase_index(phase) :]:
        record = manifest["phases"][current]
        record["status"] = status if current == phase else "stale"
        record["approval"] = None
        record.pop("artifact_snapshots", None)
        record.pop("manifest_basis_sha256", None)
        record["updated_at"] = utc_now()


def sync_views(root: Path, manifest: dict[str, Any]) -> None:
    profile = manifest["profile"]
    plan_lines = [
        "# 方案",
        "",
        "本文件由 `run-manifest.json` 生成；机器状态以 JSON 为准。",
        "",
        "## 项目配置",
        "",
        f"- 竞赛：{profile['competition']}",
        f"- 论文语言：{profile['language']}",
        f"- 排版引擎：{profile['engine']}",
        f"- 模板：{profile['template']}",
        f"- 外部研究：{'允许' if profile['external_research'] else '不允许'}",
        "",
        "## 输入",
        "",
    ]
    for item in manifest.get("inputs", []):
        plan_lines.append(f"- `{item['path']}` ({item['role']}, SHA-256 `{item['sha256'][:12]}...`)")
    plan_lines.extend(["", "## 阶段", "", "| 阶段 | 状态 |", "| --- | --- |"])
    for phase in PHASES:
        plan_lines.append(f"| {PHASE_LABELS[phase]} | `{manifest['phases'][phase]['status']}` |")
    plan_content = "\n".join(plan_lines) + "\n"

    todo = ["# 待办事项", ""]
    for phase in PHASES:
        status = manifest["phases"][phase]["status"]
        checked = "x" if status == "approved" else " "
        todo.append(f"- [{checked}] {PHASE_LABELS[phase]} (`{status}`)")
    todo_content = "\n".join(todo) + "\n"

    generated = manifest.setdefault("generated_views", {})
    changed = False
    for relative, content in (("plan.md", plan_content), ("todo.md", todo_content)):
        try:
            target = resolve_project_write_path(root, relative)
        except ValueError as exc:
            print(f"warning: preserved {relative}: {exc}", file=sys.stderr)
            continue
        desired_hash = text_sha256(content)
        previous = generated.get(relative)
        previous_hash = previous.get("sha256") if isinstance(previous, dict) else None
        if target.exists():
            if not target.is_file():
                print(f"warning: preserved {relative}: target is not a regular file", file=sys.stderr)
                continue
            current_hash = sha256_file(target)
            if current_hash != desired_hash and current_hash != previous_hash:
                print(f"warning: preserved user-modified {relative}", file=sys.stderr)
                continue
        atomic_write_text(target, content)
        generated[relative] = {"sha256": desired_hash, "size": len(content.encode("utf-8"))}
        changed = True
    if changed:
        write_manifest(root, manifest)


def cmd_init(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    existing = manifest_path(root)
    if existing.is_symlink():
        raise ValueError("run-manifest.json must not be a symlink")
    if existing.exists():
        manifest = load_manifest(root)
        requested_profile = {
            "competition": args.competition,
            "language": args.language,
            "engine": args.engine,
            "template": args.template,
            "external_research": args.external_research,
        }
        if manifest.get("profile") != requested_profile:
            raise ValueError("project already exists with a different profile")
        requested_inputs: set[tuple[str, str]] = set()
        for spec in args.input:
            role, raw_path = parse_input(spec)
            source = raw_path.expanduser().resolve()
            if not source.is_file():
                raise ValueError(f"input file not found: {source}")
            requested_inputs.add((role, sha256_file(source)))
        existing_inputs = {
            (str(item.get("role", "attachment")), str(item.get("sha256", "")))
            for item in manifest.get("inputs", [])
        }
        if requested_inputs and requested_inputs != existing_inputs:
            raise ValueError("project already exists with a different input set; use inputs")
        print(json.dumps(manifest, ensure_ascii=False, indent=2) if args.json else "project already initialized; no files overwritten")
        return 0
    for relative in ("plan.md", "todo.md"):
        target = root / relative
        if target.exists() or target.is_symlink():
            raise ValueError(f"refusing to initialize over existing {relative}")
    if not args.input:
        raise ValueError("at least one --input ROLE=PATH is required")
    for spec in args.input:
        _, raw_path = parse_input(spec)
        source = raw_path.expanduser().resolve()
        if not source.is_file():
            raise ValueError(f"input file not found: {source}")
    create_layout(root)
    inputs = [register_input(root, item) for item in args.input]
    now = utc_now()
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "skill_version": "1.0.0",
        "project_id": slugify(args.competition),
        "project_status": "awaiting_approval",
        "created_at": now,
        "updated_at": now,
        "profile": {
            "competition": args.competition,
            "language": args.language,
            "engine": args.engine,
            "template": args.template,
            "external_research": args.external_research,
        },
        "inputs": inputs,
        "phases": {phase: phase_record() for phase in PHASES},
        "decision_log": [],
        "commands": [],
        "open_issues": [],
    }
    manifest["phases"]["intake"] = phase_record("awaiting_approval")
    manifest["phases"]["intake"]["artifacts"] = REQUIRED_ARTIFACTS["intake"]
    manifest["phases"]["intake"]["summary"] = "Project initialized and ready for plan approval."
    manifest["phases"]["intake"]["artifact_snapshots"] = []
    manifest["phases"]["intake"]["manifest_basis_sha256"] = manifest_basis_sha256(manifest, "intake")
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2) if args.json else f"initialized: {root}")
    return 0


def earliest_actionable(manifest: dict[str, Any]) -> str | None:
    for phase in PHASES:
        if manifest["phases"][phase]["status"] in ACTIONABLE:
            return phase
        if manifest["phases"][phase]["status"] == "awaiting_approval":
            return None
    return None


def cmd_status(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    changed = verify_inputs(root, manifest)
    changed_artifacts = approved_artifact_changes(root, manifest)
    payload = {
        "project_status": manifest["project_status"],
        "changed_inputs": changed,
        "changed_approved_artifacts": [f"{phase}: {reason}" for phase, reason in changed_artifacts],
        "next_phase": earliest_actionable(manifest),
        "phases": {name: manifest["phases"][name]["status"] for name in PHASES},
        "open_issues": manifest.get("open_issues", []),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"project: {payload['project_status']}")
        for name, status in payload["phases"].items():
            print(f"{name:15} {status}")
        if changed:
            print("changed inputs: " + ", ".join(changed))
        if changed_artifacts:
            print("changed approvals: " + "; ".join(payload["changed_approved_artifacts"]))
    return 1 if changed or changed_artifacts else 0


def cmd_begin(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    expected = earliest_actionable(manifest)
    if expected != args.phase:
        raise ValueError(f"cannot begin {args.phase}; expected {expected or 'an approval decision'}")
    prior = PHASES[: phase_index(args.phase)]
    if any(manifest["phases"][phase]["status"] != "approved" for phase in prior):
        raise ValueError("all prior phases must be approved")
    record = manifest["phases"][args.phase]
    record["status"] = "in_progress"
    record["updated_at"] = utc_now()
    manifest["project_status"] = "active"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"began phase: {args.phase}")
    return 0


def cmd_await(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    record = manifest["phases"][args.phase]
    if record["status"] != "in_progress":
        raise ValueError(f"phase {args.phase} is not active")
    artifacts = list(dict.fromkeys([*REQUIRED_ARTIFACTS[args.phase], *args.artifact]))
    missing = [item for item in artifacts if not resolve_project_path(root, item).is_file()]
    if missing:
        raise ValueError("required artifacts are missing: " + ", ".join(missing))
    record.update(
        {
            "status": "awaiting_approval",
            "artifacts": artifacts,
            "summary": args.summary,
            "approval": None,
            "artifact_snapshots": artifact_snapshots(root, artifacts),
            "manifest_basis_sha256": manifest_basis_sha256(manifest, args.phase),
            "updated_at": utc_now(),
        }
    )
    manifest["project_status"] = "awaiting_approval"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"phase awaiting approval: {args.phase}")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    record = manifest["phases"][args.phase]
    if record["status"] != "awaiting_approval":
        raise ValueError(f"phase {args.phase} is not awaiting approval")
    stored_snapshots = record.get("artifact_snapshots")
    stored_basis = record.get("manifest_basis_sha256")
    if not isinstance(stored_snapshots, list) or not isinstance(stored_basis, str):
        persist_integrity_failure(
            root,
            manifest,
            args.phase,
            "pending_approval_integrity_failed",
            ["legacy pending approval lacks artifact snapshots or manifest basis"],
        )
        raise ValueError("legacy pending approval lacks integrity bindings; revise and await the phase again")
    snapshots = artifact_snapshots(root, record.get("artifacts", []))
    if snapshots != stored_snapshots:
        persist_integrity_failure(
            root,
            manifest,
            args.phase,
            "pending_approval_integrity_failed",
            ["phase artifacts changed after await"],
        )
        raise ValueError("phase artifacts changed after await; revise and await the phase again")
    current_basis = manifest_basis_sha256(manifest, args.phase)
    if current_basis != stored_basis:
        persist_integrity_failure(
            root,
            manifest,
            args.phase,
            "pending_approval_integrity_failed",
            ["phase manifest basis changed after await"],
        )
        raise ValueError("phase manifest basis changed after await; revise and await the phase again")
    if args.phase == "audit":
        try:
            require_audit_pass(root, manifest)
        except ValueError as exc:
            persist_integrity_failure(
                root,
                manifest,
                args.phase,
                "audit_binding_failed",
                [str(exc)],
            )
            raise
    decision = {
        "at": utc_now(),
        "phase": args.phase,
        "decision": "approve",
        "note": args.note,
        "artifacts": snapshots,
        "manifest_basis_sha256": stored_basis,
    }
    record["status"] = "approved"
    record["approval"] = decision
    record["updated_at"] = decision["at"]
    manifest["decision_log"].append(decision)
    manifest["project_status"] = "complete" if args.phase == "audit" else "active"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"approved phase: {args.phase}")
    return 0


def cmd_revise(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    current = manifest["phases"][args.phase]["status"]
    if current not in {"awaiting_approval", "approved", "failed", "stale"}:
        raise ValueError(f"phase {args.phase} cannot be revised from state {current}")
    mark_from(manifest, args.phase, "revision_required")
    decision = {"at": utc_now(), "phase": args.phase, "decision": "revise", "note": args.note}
    manifest["decision_log"].append(decision)
    manifest["project_status"] = "active"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"revision requested from phase: {args.phase}")
    return 0


def cmd_inputs(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    require_not_aborted(manifest)
    previous = {item["path"]: item for item in manifest.get("inputs", [])}
    updated = [register_input(root, spec) for spec in args.input]
    changed = [item["path"] for item in updated if previous.get(item["path"], {}).get("sha256") != item["sha256"]]
    by_path = {item["path"]: item for item in manifest.get("inputs", [])}
    by_path.update({item["path"]: item for item in updated})
    manifest["inputs"] = sorted(by_path.values(), key=lambda item: item["path"])
    if changed:
        mark_from(manifest, "analysis")
        manifest["project_status"] = "active"
        manifest["decision_log"].append(
            {"at": utc_now(), "phase": "analysis", "decision": "inputs_changed", "note": ", ".join(changed)}
        )
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(json.dumps({"changed": changed}, ensure_ascii=False))
    return 0


def cmd_fail(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    record = manifest["phases"][args.phase]
    if record["status"] != "in_progress":
        raise ValueError(f"phase {args.phase} is not in progress")
    record["status"] = "failed"
    record["summary"] = args.reason
    record["updated_at"] = utc_now()
    manifest["project_status"] = "active"
    manifest.setdefault("decision_log", []).append(
        {
            "at": utc_now(),
            "phase": args.phase,
            "decision": "execution_failed",
            "note": args.reason,
        }
    )
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"failed phase: {args.phase}")
    return 0


def cmd_block(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    record = manifest["phases"][args.phase]
    if record["status"] != "in_progress":
        raise ValueError(f"phase {args.phase} cannot be blocked from state {record['status']}")
    issue_id = f"{args.phase}-block-{len(manifest.get('open_issues', [])) + 1}"
    issue = {
        "id": issue_id,
        "phase": args.phase,
        "severity": "blocking",
        "description": args.reason,
        "status": "open",
        "created_at": utc_now(),
    }
    manifest.setdefault("open_issues", []).append(issue)
    record["status"] = "blocked"
    record["updated_at"] = issue["created_at"]
    manifest["project_status"] = "blocked"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"blocked phase: {args.phase} ({issue_id})")
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    record = manifest["phases"][args.phase]
    if record["status"] != "blocked":
        raise ValueError(f"phase {args.phase} is not blocked")
    open_for_phase = [
        issue
        for issue in manifest.get("open_issues", [])
        if issue.get("phase") == args.phase and issue.get("status") == "open"
    ]
    if not open_for_phase:
        raise ValueError(f"phase {args.phase} has no open blocking issue")
    now = utc_now()
    for issue in open_for_phase:
        issue.update({"status": "resolved", "resolved_at": now, "resolution": args.resolution})
    record["status"] = "in_progress"
    record["updated_at"] = now
    manifest["project_status"] = "active"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print(f"resumed phase: {args.phase}")
    return 0


def cmd_abort(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    require_not_aborted(manifest)
    decision = {"at": utc_now(), "phase": None, "decision": "abort", "note": args.note}
    manifest["decision_log"].append(decision)
    manifest["project_status"] = "aborted"
    write_manifest(root, manifest)
    sync_views(root, manifest)
    print("project aborted; artifacts preserved")
    return 0


def cmd_record_command(args: argparse.Namespace) -> int:
    root = project_root(args.project)
    manifest = load_manifest(root)
    enforce_project_integrity(root, manifest)
    cwd = resolve_project_path(root, args.cwd)
    if not cwd.is_dir():
        raise ValueError(f"command working directory not found: {args.cwd}")
    command = list(args.redacted_command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise ValueError("a redacted command is required after --")
    artifacts = [safe_relative(resolve_project_path(root, item), root) for item in args.artifact]
    append_command(root, command, args.exit_code, artifacts, cwd, args.phase)
    print(f"recorded command for phase: {args.phase}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="initialize a project without overwriting existing files")
    init.add_argument("--project", default=".")
    init.add_argument("--competition", required=True)
    init.add_argument("--language", choices=("zh", "en"), required=True)
    init.add_argument("--engine", choices=("typst", "latex"), required=True)
    init.add_argument("--template", default="default")
    init.add_argument("--external-research", action=argparse.BooleanOptionalAction, default=True)
    init.add_argument("--input", action="append", default=[], metavar="ROLE=PATH")
    init.add_argument("--json", action="store_true")
    init.set_defaults(func=cmd_init)

    status = sub.add_parser("status", help="show phase state and input integrity")
    status.add_argument("--project", default=".")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_status)

    begin = sub.add_parser("begin", help="begin the earliest unlocked phase")
    begin.add_argument("phase", choices=PHASES)
    begin.add_argument("--project", default=".")
    begin.set_defaults(func=cmd_begin)

    waiting = sub.add_parser("await", help="finish a phase and wait for approval")
    waiting.add_argument("phase", choices=PHASES)
    waiting.add_argument("--project", default=".")
    waiting.add_argument("--artifact", action="append", default=[])
    waiting.add_argument("--summary", required=True)
    waiting.set_defaults(func=cmd_await)

    approve = sub.add_parser("approve", help="record explicit user approval")
    approve.add_argument("phase", choices=PHASES)
    approve.add_argument("--project", default=".")
    approve.add_argument("--note", default="")
    approve.set_defaults(func=cmd_approve)

    revise = sub.add_parser("revise", help="mark a phase and all downstream work for revision")
    revise.add_argument("phase", choices=PHASES)
    revise.add_argument("--project", default=".")
    revise.add_argument("--note", required=True)
    revise.set_defaults(func=cmd_revise)

    inputs = sub.add_parser("inputs", help="register new or changed inputs by hash")
    inputs.add_argument("--project", default=".")
    inputs.add_argument("--input", action="append", required=True, metavar="ROLE=PATH")
    inputs.set_defaults(func=cmd_inputs)

    fail = sub.add_parser("fail", help="record a failed phase execution for later retry")
    fail.add_argument("phase", choices=PHASES)
    fail.add_argument("--project", default=".")
    fail.add_argument("--reason", required=True)
    fail.set_defaults(func=cmd_fail)

    block = sub.add_parser("block", help="record an explicit blocking issue for an active phase")
    block.add_argument("phase", choices=PHASES)
    block.add_argument("--project", default=".")
    block.add_argument("--reason", required=True)
    block.set_defaults(func=cmd_block)

    resume = sub.add_parser("resume", help="resolve blocking issues and resume the phase")
    resume.add_argument("phase", choices=PHASES)
    resume.add_argument("--project", default=".")
    resume.add_argument("--resolution", required=True)
    resume.set_defaults(func=cmd_resume)

    abort = sub.add_parser("abort", help="abort while preserving all artifacts")
    abort.add_argument("--project", default=".")
    abort.add_argument("--note", required=True)
    abort.set_defaults(func=cmd_abort)

    record = sub.add_parser("record-command", help="record an already executed, redacted command")
    record.add_argument("phase", choices=PHASES)
    record.add_argument("--project", default=".")
    record.add_argument("--cwd", default=".", help="project-relative working directory")
    record.add_argument("--exit-code", type=int, required=True)
    record.add_argument("--artifact", action="append", default=[])
    record.add_argument("redacted_command", nargs=argparse.REMAINDER)
    record.set_defaults(func=cmd_record_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
