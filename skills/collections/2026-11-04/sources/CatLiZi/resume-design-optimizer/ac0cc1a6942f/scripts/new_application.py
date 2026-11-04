#!/usr/bin/env python3
"""Create a non-destructive, evidence-oriented job application workspace."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from datetime import date, datetime
from pathlib import Path

from init_career_workspace import (
    exclusive_lock,
    git_tracked_count,
    read_existing_metadata,
    resolve_safe_root,
    secure_file,
)


BUILTIN_TRACKS = (
    "bigtech-algorithm",
    "bigtech-ai-app",
    "yunnan-state-owned",
    "bank-tech",
    "research-institute",
    "custom",
)


def safe_component(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    normalized = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "-", normalized)
    normalized = re.sub(r"\s+", "-", normalized)
    normalized = re.sub(r"-{2,}", "-", normalized).strip(" .-")
    if not normalized or normalized in {".", ".."}:
        raise ValueError("company and role must contain a usable path component")
    return normalized[:80]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create an application folder from the bundled templates."
    )
    parser.add_argument("--root", required=True, type=Path, help="Career workspace root")
    parser.add_argument("--company", required=True, help="Employer name")
    parser.add_argument("--role", required=True, help="Role title")
    parser.add_argument(
        "--track",
        default="custom",
        help=(
            "Target profile label (default: custom). Built-ins: "
            + ", ".join(BUILTIN_TRACKS)
        ),
    )
    parser.add_argument(
        "--locale",
        choices=("en", "zh-CN"),
        help=(
            "Language for the target workspace; defaults to initialized workspace "
            "locale, otherwise en"
        ),
    )
    parser.add_argument(
        "--date",
        default=date.today().isoformat(),
        help="Application date in YYYY-MM-DD format (default: today)",
    )
    parser.add_argument(
        "--init-profile",
        action="store_true",
        help="Also initialize career-profile.md and evidence-ledger.csv if absent",
    )
    parser.add_argument(
        "--accept-existing-gitignore",
        action="store_true",
        help="Acknowledge an initialized workspace whose .gitignore changed",
    )
    parser.add_argument(
        "--allow-git-tracked",
        action="store_true",
        help="Acknowledge that the target path is already tracked by Git",
    )
    return parser.parse_args()


def validate_date(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError("--date must use YYYY-MM-DD") from exc


def write_from_template(source: Path, target: Path, replacements: dict[str, str]) -> None:
    text = source.read_text(encoding="utf-8")
    marker_pattern = re.compile("|".join(re.escape(marker) for marker in replacements))
    rendered = marker_pattern.sub(lambda match: replacements[match.group(0)], text)
    target.write_text(rendered, encoding="utf-8")


def main() -> int:
    args = parse_args()
    try:
        application_date = validate_date(args.date)
        company_slug = safe_component(args.company)
        role_slug = safe_component(args.role)
        track = args.track.strip()
        if not track:
            raise ValueError("--track must not be empty")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    skill_root = Path(__file__).resolve().parent.parent
    assets = skill_root / "assets"
    requested_root = args.root.expanduser()
    try:
        if requested_root.is_symlink():
            raise ValueError("career workspace root must not be a symbolic link")
        root = resolve_safe_root(requested_root, skill_root)
        if root.exists() and not root.is_dir():
            raise ValueError("career workspace root exists but is not a directory")
        root.mkdir(parents=True, exist_ok=True)

        workspace_metadata = read_existing_metadata(root)
        initialized_workspace = workspace_metadata is not None
        effective_locale = args.locale or (
            str(workspace_metadata["locale"]) if workspace_metadata else "en"
        )
        application_templates = (
            assets / "application" / "en"
            if effective_locale == "en"
            else assets / "application"
        )
        if not application_templates.is_dir():
            raise ValueError("bundled application template directory is missing")

        custom_workspace_gitignore = False
        if workspace_metadata:
            gitignore = root / ".gitignore"
            if gitignore.is_symlink() or not gitignore.is_file():
                raise ValueError(
                    "initialized workspace .gitignore is missing, invalid, or symbolic"
                )
            expected_gitignore = (
                assets
                / "career-workspace"
                / str(workspace_metadata["locale"])
                / "privacy.gitignore"
            ).read_bytes()
            custom_workspace_gitignore = gitignore.read_bytes() != expected_gitignore
            custom_already_accepted = (
                workspace_metadata.get("gitignore_policy")
                == "user-managed-at-creation"
            )
            if custom_workspace_gitignore and not (
                args.accept_existing_gitignore or custom_already_accepted
            ):
                raise ValueError(
                    "initialized workspace .gitignore no longer matches the "
                    "deny-by-default policy; review it and pass "
                    "--accept-existing-gitignore explicitly"
                )

        applications_root = root / (
            "targets" if initialized_workspace else "applications"
        )
        if applications_root.is_symlink():
            raise ValueError("application target root must not be a symbolic link")
        try:
            applications_root.resolve().relative_to(root)
        except ValueError as exc:
            raise ValueError("application target root escapes the career workspace") from exc

        target = applications_root / f"{application_date}--{company_slug}--{role_slug}"
        if target.is_symlink() or target.exists():
            print(
                f"error: target already exists; refusing to overwrite: {target}",
                file=sys.stderr,
            )
            return 1

        tracked_target_count = git_tracked_count(target)
        if tracked_target_count and not args.allow_git_tracked:
            raise ValueError(
                f"{tracked_target_count} target file(s) are already tracked by Git; "
                "this command will not untrack them. Review the repository and pass "
                "--allow-git-tracked only when rebuilding that tracked path is intentional"
            )

        legacy_profile_plan: dict[Path, bytes] = {}
        tracked_legacy_profile_count = 0
        if args.init_profile and not initialized_workspace:
            profile_target = root / "career-profile.md"
            ledger_target = root / "evidence-ledger.csv"
            profile_template = (
                assets / "career-profile-template.en.md"
                if effective_locale == "en"
                else assets / "career-profile-template.md"
            )
            for planned_target, source in (
                (profile_target, profile_template),
                (ledger_target, assets / "evidence-ledger-template.csv"),
            ):
                if planned_target.is_symlink():
                    raise ValueError(
                        "legacy profile target must not be a symbolic link"
                    )
                if planned_target.exists():
                    if not planned_target.is_file():
                        raise ValueError("legacy profile target must be a regular file")
                else:
                    planned_tracked_count = git_tracked_count(planned_target)
                    if planned_tracked_count and not args.allow_git_tracked:
                        raise ValueError(
                            f"{planned_tracked_count} legacy profile file(s) are "
                            "already tracked by Git; this command will not untrack "
                            "them. Pass --allow-git-tracked only when rebuilding "
                            "that tracked path is intentional"
                        )
                    tracked_legacy_profile_count += planned_tracked_count
                    legacy_profile_plan[planned_target] = source.read_bytes()

        applications_root.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    replacements = {
        "{{COMPANY}}": args.company.strip(),
        "{{ROLE}}": args.role.strip(),
        "{{TRACK}}": track,
        "{{DATE}}": application_date,
        "{{LOCALE}}": effective_locale,
    }
    lock_path = applications_root / f".{target.name}.application.lock"
    initialized: list[Path] = []
    try:
        with exclusive_lock(lock_path):
            tracked_target_count = git_tracked_count(target)
            if tracked_target_count and not args.allow_git_tracked:
                raise ValueError(
                    "target became Git-tracked during initialization; refusing to write"
                )
            temporary_target = Path(
                tempfile.mkdtemp(
                    prefix=f".{target.name}.application-", dir=applications_root
                )
            )
            created_legacy_files: list[Path] = []
            target_created = False
            try:
                for template in sorted(application_templates.iterdir()):
                    if template.is_file():
                        write_from_template(
                            template, temporary_target / template.name, replacements
                        )
                for planned_target, content in sorted(
                    legacy_profile_plan.items(), key=lambda item: str(item[0])
                ):
                    planned_tracked_count = git_tracked_count(planned_target)
                    if planned_tracked_count and not args.allow_git_tracked:
                        raise ValueError(
                            "legacy profile path became Git-tracked during "
                            "initialization; refusing to write"
                        )
                    secure_file(planned_target, content)
                    created_legacy_files.append(planned_target)
                if target.exists() or target.is_symlink():
                    raise FileExistsError(
                        "target appeared during application initialization"
                    )
                os.rename(temporary_target, target)
                target_created = True
                initialized.extend(created_legacy_files)
            except BaseException:
                if temporary_target.exists():
                    shutil.rmtree(temporary_target)
                if target_created and target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                for created in reversed(created_legacy_files):
                    try:
                        created.unlink()
                    except FileNotFoundError:
                        pass
                raise
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(target)
    for path in initialized:
        print(f"initialized: {path}")
    if args.init_profile and initialized_workspace:
        print("INFO initialized workspace already owns facts/career-profile.md and evidence ledger")
    if custom_workspace_gitignore:
        print("WARN workspace .gitignore is user-managed; privacy must be reviewed")
    if tracked_target_count:
        print(
            f"WARN {tracked_target_count} target file(s) remain Git-tracked; "
            "no Git state was changed"
        )
    if tracked_legacy_profile_count:
        print(
            f"WARN {tracked_legacy_profile_count} legacy profile file(s) remain "
            "Git-tracked; no Git state was changed"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
