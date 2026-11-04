#!/usr/bin/env python3
"""Initialize a private, non-destructive resume facts workspace."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 1
INTAKE_MODES = (
    "from-zero",
    "existing-resume",
)
DIRECTORIES = (
    "facts",
    "facts/inbox",
    "facts/private",
    "facts/materials",
    "facts/materials/education",
    "facts/materials/experience",
    "facts/materials/projects-research",
    "facts/materials/publications",
    "facts/materials/awards-certificates",
    "facts/materials/images-other",
    "targets",
    "drafts",
    "drafts/master",
    "drafts/tailored",
    "deliverables",
    "qa",
    "backups",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create a local resume workspace without ingesting materials, starting Git, "
            "or overwriting existing files."
        )
    )
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--locale", choices=("en", "zh-CN"))
    parser.add_argument("--intake-mode", choices=INTAKE_MODES)
    parser.add_argument(
        "--adopt-existing",
        action="store_true",
        help="Add only missing workspace structure to an existing non-empty directory",
    )
    parser.add_argument(
        "--accept-existing-gitignore",
        action="store_true",
        help="Preserve and explicitly accept an existing non-default .gitignore",
    )
    parser.add_argument(
        "--allow-git-tracked",
        action="store_true",
        help="Acknowledge that files under the workspace are already tracked by Git",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show CREATE/KEEP actions without changing the filesystem",
    )
    return parser.parse_args()


def is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def resolve_safe_root(requested: Path, skill_root: Path) -> Path:
    expanded = requested.expanduser()
    if expanded.is_symlink():
        raise ValueError("workspace root must not be a symbolic link")
    root = expanded.resolve()
    filesystem_root = Path(root.anchor).resolve()
    home = Path.home().resolve()

    if root in {filesystem_root, home}:
        raise ValueError("refusing to use the filesystem root or user home as a workspace")
    if root == skill_root or is_relative_to(root, skill_root):
        raise ValueError("resume facts must not be created inside the installed Skill")
    if root in skill_root.parents:
        raise ValueError("workspace root is too broad because it contains the installed Skill")
    return root


def read_existing_metadata(root: Path) -> dict[str, object] | None:
    path = root / ".resume-workspace.json"
    if not path.exists():
        return None
    if path.is_symlink():
        raise ValueError(".resume-workspace.json must not be a symbolic link")
    if not path.is_file():
        raise ValueError(".resume-workspace.json exists but is not a file")
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("existing workspace metadata is unreadable or invalid") from exc
    required_fields = {
        "schema_version",
        "workspace_id",
        "locale",
        "intake_mode",
        "privacy_mode",
        "gitignore_policy",
        "created_at",
        "last_fact_sync_at",
        "active_target_id",
        "active_draft_revision",
        "active_deliverable_version",
    }
    missing_fields = sorted(required_fields - set(metadata))
    if missing_fields:
        raise ValueError("existing workspace metadata is missing required fields")
    if metadata.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("workspace schema is unsupported; do not migrate it implicitly")
    try:
        uuid.UUID(str(metadata["workspace_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("existing workspace metadata has an invalid workspace_id") from exc
    if metadata.get("locale") not in {"en", "zh-CN"}:
        raise ValueError("existing workspace metadata has an invalid locale")
    if metadata.get("intake_mode") not in INTAKE_MODES:
        raise ValueError("existing workspace metadata has an invalid intake mode")
    if metadata.get("privacy_mode") != "local-only":
        raise ValueError("existing workspace metadata has an invalid privacy mode")
    if metadata.get("gitignore_policy") not in {
        "deny-by-default-at-creation",
        "user-managed-at-creation",
    }:
        raise ValueError("existing workspace metadata has an invalid gitignore policy")
    try:
        created_at = datetime.fromisoformat(str(metadata["created_at"]))
    except (ValueError, TypeError) as exc:
        raise ValueError("existing workspace metadata has an invalid created_at") from exc
    if created_at.tzinfo is None:
        raise ValueError("existing workspace metadata created_at must include a timezone")
    for key in (
        "last_fact_sync_at",
        "active_target_id",
        "active_draft_revision",
        "active_deliverable_version",
    ):
        if metadata[key] is not None and not isinstance(metadata[key], str):
            raise ValueError(f"existing workspace metadata has an invalid {key}")
    return metadata


def new_metadata(locale: str, intake_mode: str) -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "workspace_id": str(uuid.uuid4()),
        "locale": locale,
        "intake_mode": intake_mode,
        "privacy_mode": "local-only",
        "gitignore_policy": "deny-by-default-at-creation",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "last_fact_sync_at": None,
        "active_target_id": None,
        "active_draft_revision": None,
        "active_deliverable_version": None,
    }


def file_plan(skill_root: Path, locale: str, metadata: dict[str, object]) -> dict[str, bytes]:
    locale_assets = skill_root / "assets" / "career-workspace" / locale
    sources = {
        ".gitignore": locale_assets / "privacy.gitignore",
        "WORKSPACE.md": locale_assets / "workspace.md",
        "project-state.md": locale_assets / "project-state.md",
        "facts/README.md": locale_assets / "facts-readme.md",
        "facts/career-profile.md": locale_assets / "workspace-profile.md",
        "facts/evidence-ledger.csv": skill_root / "assets" / "evidence-ledger-template.csv",
        "facts/material-index.csv": locale_assets / "material-index.csv",
        "facts/change-log.md": locale_assets / "change-log.md",
        "facts/pending-questions.md": locale_assets / "pending-questions.md",
        "facts/disclosure-rules.md": locale_assets / "disclosure-rules.md",
        "facts/claim-risk-register.csv": locale_assets / "claim-risk-register.csv",
        "facts/private/contact.md": locale_assets / "private-contact.md",
        "targets/README.md": locale_assets / "targets-readme.md",
        "drafts/README.md": locale_assets / "drafts-readme.md",
        "deliverables/README.md": locale_assets / "deliverables-readme.md",
        "qa/README.md": locale_assets / "qa-readme.md",
        "backups/README.md": locale_assets / "backups-readme.md",
        "backups/backup-index.csv": locale_assets / "backup-index.csv",
    }
    missing = [str(path) for path in sources.values() if not path.is_file()]
    if missing:
        raise ValueError("one or more bundled workspace templates are missing")
    plan = {relative: source.read_bytes() for relative, source in sources.items()}
    intake_mode = str(metadata["intake_mode"])
    if locale == "en":
        stage = "target" if intake_mode == "from-zero" else "preserve-read"
        next_action = (
            "confirm the target and constraints"
            if intake_mode == "from-zero"
            else "preserve the original and run the preliminary strict audit"
        )
    else:
        stage = "target" if intake_mode == "from-zero" else "preserve-read"
        next_action = (
            "确认目标与约束"
            if intake_mode == "from-zero"
            else "保留原件并执行初步严格审查"
        )
    replacements = {
        "{{INTAKE_MODE}}": intake_mode,
        "{{CURRENT_STAGE}}": stage,
        "{{NEXT_ACTION}}": next_action,
        "{{CREATED_AT}}": str(metadata["created_at"]),
    }
    for relative in ("project-state.md", "facts/change-log.md"):
        rendered = plan[relative].decode("utf-8")
        for marker, value in replacements.items():
            rendered = rendered.replace(marker, value)
        plan[relative] = rendered.encode("utf-8")
    plan[".resume-workspace.json"] = (
        json.dumps(metadata, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    )
    return plan


def preflight(root: Path, plan: dict[str, bytes]) -> tuple[list[str], list[str]]:
    creates: list[str] = []
    keeps: list[str] = []
    conflicts: list[str] = []

    for relative in DIRECTORIES:
        target = root / relative
        if target.is_symlink():
            conflicts.append(f"{relative} must not be a symbolic link")
        elif target.exists():
            if not target.is_dir():
                conflicts.append(f"{relative} must be a directory")
            else:
                keeps.append(relative + "/")
        else:
            creates.append(relative + "/")

    for relative in plan:
        target = root / relative
        if target.is_symlink():
            conflicts.append(f"{relative} must not be a symbolic link")
        elif target.exists():
            if not target.is_file():
                conflicts.append(f"{relative} must be a file")
            else:
                keeps.append(relative)
        else:
            creates.append(relative)

    if conflicts:
        raise ValueError("workspace conflicts: " + "; ".join(conflicts))
    return sorted(creates), sorted(keeps)


def git_tracked_count(root: Path) -> int:
    git = shutil.which("git")
    if not git:
        return 0

    probe_directory = root
    while not probe_directory.exists() and probe_directory != probe_directory.parent:
        probe_directory = probe_directory.parent
    if not probe_directory.is_dir():
        return 0

    probe = subprocess.run(
        [git, "-C", str(probe_directory), "rev-parse", "--show-toplevel"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if probe.returncode != 0:
        return 0
    repository_root = Path(probe.stdout.strip()).resolve()
    try:
        pathspec = root.relative_to(repository_root)
    except ValueError:
        return 0
    pathspec_text = "." if pathspec == Path(".") else pathspec.as_posix()

    listed = subprocess.run(
        [
            git,
            "--literal-pathspecs",
            "-C",
            str(repository_root),
            "ls-files",
            "-z",
            "--",
            pathspec_text,
        ],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if listed.returncode != 0:
        raise ValueError("Git index inspection failed; refusing to assume no files are tracked")
    return sum(1 for item in listed.stdout.split(b"\0") if item)


def secure_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        path.chmod(0o700)
    except OSError:
        print(
            "WARN filesystem did not confirm requested private directory permissions",
            file=sys.stderr,
        )


def secure_file(path: Path, content: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    try:
        path.chmod(0o600)
    except OSError:
        print(
            "WARN filesystem did not confirm requested private file permissions",
            file=sys.stderr,
        )


@contextmanager
def exclusive_lock(path: Path):
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise ValueError(
            "another workspace operation may be active; remove a stale lock only after "
            "confirming no process is using it"
        ) from exc
    try:
        os.write(descriptor, f"pid={os.getpid()}\n".encode("ascii"))
        yield
    finally:
        os.close(descriptor)
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def populate(base: Path, plan: dict[str, bytes], preserve_existing: bool) -> tuple[int, int]:
    created_paths: list[Path] = []
    created_files = 0
    created_directories = 0
    try:
        for relative in sorted(DIRECTORIES, key=lambda value: (value.count("/"), value)):
            target = base / relative
            if target.exists() and preserve_existing:
                continue
            secure_directory(target)
            created_paths.append(target)
            created_directories += 1

        for relative, content in sorted(plan.items()):
            target = base / relative
            if target.exists() and preserve_existing:
                continue
            secure_file(target, content)
            created_paths.append(target)
            created_files += 1
    except BaseException:
        for path in reversed(created_paths):
            try:
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            except OSError:
                pass
        raise
    return created_directories, created_files


def initialize_new(root: Path, plan: dict[str, bytes]) -> tuple[int, int]:
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = Path(
        tempfile.mkdtemp(prefix=f".{root.name}.resume-workspace-", dir=root.parent)
    )
    try:
        temporary.chmod(0o700)
        counts = populate(temporary, plan, preserve_existing=False)
        if root.exists() or root.is_symlink():
            raise FileExistsError("workspace root appeared during initialization")
        os.rename(temporary, root)
        return counts
    except BaseException:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise


def main() -> int:
    args = parse_args()
    skill_root = Path(__file__).resolve().parent.parent

    try:
        root = resolve_safe_root(args.root, skill_root)
        if root.exists() and not root.is_dir():
            raise ValueError("workspace root exists but is not a directory")

        existing_metadata = read_existing_metadata(root) if root.is_dir() else None
        if existing_metadata:
            locale = str(existing_metadata["locale"])
            intake_mode = str(existing_metadata.get("intake_mode", "undecided"))
            if args.locale and args.locale != locale:
                raise ValueError("--locale conflicts with the initialized workspace")
            if args.intake_mode and args.intake_mode != intake_mode:
                raise ValueError("--intake-mode conflicts with the initialized workspace")
            metadata = existing_metadata
        else:
            locale = args.locale or "en"
            if not args.intake_mode:
                raise ValueError(
                    "--intake-mode is required when initializing or adopting a workspace"
                )
            intake_mode = args.intake_mode
            metadata = new_metadata(locale, intake_mode)

        plan = file_plan(skill_root, locale, metadata)

        existing_gitignore = root / ".gitignore"
        custom_gitignore = (
            existing_gitignore.is_file()
            and not existing_gitignore.is_symlink()
            and existing_gitignore.read_bytes() != plan[".gitignore"]
        )
        custom_gitignore_already_accepted = bool(
            existing_metadata
            and existing_metadata.get("gitignore_policy") == "user-managed-at-creation"
        )
        if custom_gitignore and not (
            args.accept_existing_gitignore or custom_gitignore_already_accepted
        ):
            raise ValueError(
                "existing .gitignore does not use the deny-by-default workspace policy; "
                "review it and pass --accept-existing-gitignore to preserve it explicitly"
            )
        if custom_gitignore and not existing_metadata:
            metadata["gitignore_policy"] = "user-managed-at-creation"
            plan = file_plan(skill_root, locale, metadata)

        tracked_count = git_tracked_count(root)
        if tracked_count and not args.allow_git_tracked:
            raise ValueError(
                f"{tracked_count} existing workspace file(s) are already tracked by Git; "
                "this initializer will not untrack them. Review the repository and pass "
                "--allow-git-tracked only when that tracking is intentional"
            )

        root_nonempty = root.is_dir() and any(root.iterdir())
        if root_nonempty and not existing_metadata and not args.adopt_existing:
            raise ValueError(
                "target directory is non-empty and not initialized; use --adopt-existing "
                "to add only missing files"
            )

        creates, keeps = preflight(root, plan) if root.exists() else (
            sorted([item + "/" for item in DIRECTORIES] + list(plan)),
            [],
        )

        if args.dry_run:
            for item in creates:
                print(f"CREATE {item}")
            for item in keeps:
                print(f"KEEP {item}")
            print(f"DRY-RUN {root}")
            return 0

        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = root.parent / f".{root.name}.resume-workspace.lock"
        with exclusive_lock(lock_path):
            if not root.exists():
                created_directories, created_files = initialize_new(root, plan)
            else:
                created_directories, created_files = populate(
                    root, plan, preserve_existing=True
                )

        if custom_gitignore:
            print("WARN existing .gitignore was explicitly preserved; privacy is user-managed")
        if tracked_count:
            print(
                f"WARN {tracked_count} existing workspace file(s) remain Git-tracked; "
                "no Git state was changed"
            )

        print(root)
        print(
            f"CREATED directories={created_directories} files={created_files}; "
            f"KEPT entries={len(keeps)}"
        )
        print("INFO no materials were ingested, moved, uploaded, or monitored")
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
