#!/usr/bin/env python3
"""Portable, scoped updater for the construction-contract-ii skill suite."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SKILLS_ROOT = SKILL_ROOT.parent
MANIFEST_PATH = SKILL_ROOT / "references" / "update-manifest.json"
EXAMPLE_STATE_PATH = SKILL_ROOT / "references" / "update-state.example.json"
USER_DATA_ROOT = Path(
    os.environ.get(
        "CONSTRUCTION_CONTRACT_II_DATA_DIR",
        str(Path.home() / ".construction-contract-ii"),
    )
).expanduser()
STATE_PATH = USER_DATA_ROOT / "state" / "update-state.json"
BACKUP_ROOT = USER_DATA_ROOT / "backups"


class VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            value = " ".join(data.split())
            if value:
                self.parts.append(value)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_state() -> dict:
    if STATE_PATH.is_file():
        return load_json(STATE_PATH)
    return load_json(EXAMPLE_STATE_PATH)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def fetch_bytes(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "construction-contract-ii-updater/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except Exception as first_error:
        curl = shutil.which("curl")
        if not curl:
            raise RuntimeError(f"Cannot fetch {url}: {first_error}") from first_error
        result = subprocess.run(
            [
                curl,
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--max-time",
                "30",
                "--user-agent",
                "construction-contract-ii-updater/1.0",
                url,
            ],
            check=True,
            capture_output=True,
        )
        return result.stdout


def fetch_visible_text(url: str) -> str:
    parser = VisibleTextParser()
    parser.feed(fetch_bytes(url).decode("utf-8", errors="replace"))
    return "\n".join(parser.parts)


def source_fingerprint(url: str) -> dict[str, str | int]:
    text = fetch_visible_text(url)
    return {
        "sha256": sha256_bytes(text.encode("utf-8")),
        "text_length": len(text),
    }


def version_from_text(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("- 套件版本："):
            return line.split("：", 1)[1].strip()
    return "unknown"


def installed_version() -> str:
    path = (
        SKILLS_ROOT
        / "construction-contract-ii-router"
        / "references"
        / "version.md"
    )
    return version_from_text(path.read_text(encoding="utf-8"))


def remote_check(manifest: dict) -> dict:
    repository = manifest["repository"]
    if "YOUR_GITHUB_USERNAME" in repository:
        return {"status": "not_configured", "repository": repository}
    url = (
        f"https://raw.githubusercontent.com/{repository}/"
        f"{manifest['default_branch']}/{manifest['remote_version_path']}"
    )
    try:
        version = version_from_text(fetch_bytes(url).decode("utf-8", errors="replace"))
        local = installed_version()
        return {
            "status": "ok",
            "repository": repository,
            "local_version": local,
            "remote_version": version,
            "update_available": version != "unknown" and version != local,
        }
    except Exception as exc:
        return {"status": "error", "repository": repository, "error": str(exc)}


def markdown_map(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): sha256_file(path)
        for path in sorted(root.rglob("*.md"))
        if path.is_file()
    }


def knowledge_diff(manifest: dict) -> dict:
    env_name = manifest["author_knowledge_env"]
    source_value = os.environ.get(env_name)
    if not source_value:
        return {"status": "not_configured", "environment_variable": env_name}
    source = Path(source_value).expanduser().resolve()
    installed = (
        SKILLS_ROOT
        / "construction-contract-ii-router"
        / "references"
        / "knowledge-base"
    )
    if not source.is_dir():
        return {"status": "error", "error": f"Knowledge source not found: {source}"}
    source_map = markdown_map(source)
    installed_map = markdown_map(installed)
    return {
        "status": "ok",
        "missing_installed": sorted(set(source_map) - set(installed_map)),
        "extra_installed": sorted(set(installed_map) - set(source_map)),
        "changed": sorted(
            key
            for key in set(source_map) & set(installed_map)
            if source_map[key] != installed_map[key]
        ),
    }


def official_check(manifest: dict, state: dict) -> list[dict]:
    previous = state.get("official_sources", {})
    results = []
    for item in manifest["official_sources"]:
        try:
            current = source_fingerprint(item["url"])
            old = previous.get(item["url"])
            status = (
                "uninitialized"
                if not old
                else "unchanged"
                if old.get("sha256") == current["sha256"]
                else "changed"
            )
            results.append({**item, **current, "status": status})
        except Exception as exc:
            results.append({**item, "status": "error", "error": str(exc)})
    return results


def new_snapshot_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def backup(manifest: dict, state: dict) -> str:
    snapshot = BACKUP_ROOT / new_snapshot_id()
    counter = 1
    while snapshot.exists():
        snapshot = BACKUP_ROOT / f"{new_snapshot_id()}-{counter}"
        counter += 1
    (snapshot / "skills").mkdir(parents=True)

    for name in manifest["skills"]:
        source = SKILLS_ROOT / name
        if source.is_dir():
            shutil.copytree(source, snapshot / "skills" / name)

    save_json(
        snapshot / "snapshot.json",
        {
            "snapshot_id": snapshot.name,
            "created_at": datetime.now().astimezone().isoformat(),
            "suite_version": installed_version(),
            "skills": manifest["skills"],
        },
    )
    state["last_successful_snapshot"] = snapshot.name
    save_json(STATE_PATH, state)
    return snapshot.name


def validate(manifest: dict) -> None:
    validator = (
        SKILLS_ROOT
        / "construction-contract-ii-router"
        / "scripts"
        / "validate_suite.py"
    )
    subprocess.run([sys.executable, str(validator)], check=True)


def restore_snapshot(manifest: dict, snapshot_id: str) -> None:
    if Path(snapshot_id).name != snapshot_id:
        raise SystemExit("Invalid snapshot id")
    snapshot = BACKUP_ROOT / snapshot_id
    if not (snapshot / "snapshot.json").is_file():
        raise SystemExit(f"Snapshot not found: {snapshot_id}")

    recovery = snapshot / "pre-rollback-current"
    if recovery.exists():
        raise SystemExit("This snapshot has already been used for rollback")
    recovery.mkdir()
    replaced: list[tuple[Path, Path]] = []
    try:
        for name in manifest["skills"]:
            source = snapshot / "skills" / name
            destination = SKILLS_ROOT / name
            if not source.is_dir():
                continue
            previous = recovery / name
            if destination.exists():
                destination.rename(previous)
            shutil.copytree(source, destination)
            replaced.append((destination, previous))
        validate(manifest)
    except Exception:
        for destination, previous in reversed(replaced):
            if destination.exists():
                shutil.rmtree(destination)
            if previous.exists():
                previous.rename(destination)
        raise


def update_code(manifest: dict, state: dict) -> dict:
    command = manifest["remote_install_command"]
    if not command or any("YOUR_GITHUB_USERNAME" in item for item in command):
        raise SystemExit("Remote repository is not configured")
    snapshot_id = backup(manifest, state)
    before = installed_version()
    try:
        subprocess.run(command, check=True)
        validate(manifest)
    except Exception:
        restore_snapshot(manifest, snapshot_id)
        raise
    return {
        "before": before,
        "after": installed_version(),
        "snapshot": snapshot_id,
        "command": command,
    }


def sync_local(manifest: dict) -> None:
    env_name = manifest["author_knowledge_env"]
    source = os.environ.get(env_name)
    if not source:
        raise SystemExit(f"Set {env_name} before synchronizing an author knowledge base")
    script = (
        SKILLS_ROOT
        / "construction-contract-ii-router"
        / "scripts"
        / "sync_knowledge_base.py"
    )
    subprocess.run(
        [sys.executable, str(script), "--source", source, "--sync"],
        check=True,
    )


def record_official(manifest: dict, state: dict) -> None:
    results = official_check(manifest, state)
    errors = [item for item in results if item["status"] == "error"]
    if errors:
        raise SystemExit(f"Cannot record baseline; source errors: {errors}")
    state["official_sources"] = {
        item["url"]: {
            "name": item["name"],
            "sha256": item["sha256"],
            "text_length": item["text_length"],
        }
        for item in results
    }
    state["last_checked_at"] = datetime.now().astimezone().isoformat()
    save_json(STATE_PATH, state)


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in [
        "check",
        "backup",
        "update-code",
        "sync-local",
        "validate",
        "record-official",
    ]:
        commands.add_parser(name)
    rollback_parser = commands.add_parser("rollback")
    rollback_parser.add_argument("snapshot_id")
    args = parser.parse_args()

    manifest = load_json(MANIFEST_PATH)
    state = load_state()

    if args.command == "check":
        print(
            json.dumps(
                {
                    "installed_version": installed_version(),
                    "manifest_version": manifest["suite_version"],
                    "remote": remote_check(manifest),
                    "knowledge_diff": knowledge_diff(manifest),
                    "official_sources": official_check(manifest, state),
                    "state_path": str(STATE_PATH),
                    "last_checked_at": state.get("last_checked_at"),
                    "last_successful_snapshot": state.get("last_successful_snapshot"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "backup":
        print(backup(manifest, state))
    elif args.command == "update-code":
        print(json.dumps(update_code(manifest, state), ensure_ascii=False, indent=2))
    elif args.command == "sync-local":
        sync_local(manifest)
    elif args.command == "validate":
        validate(manifest)
    elif args.command == "record-official":
        record_official(manifest, state)
        print(f"Official source baseline recorded at {STATE_PATH}")
    elif args.command == "rollback":
        restore_snapshot(manifest, args.snapshot_id)
        print(f"Rolled back to {args.snapshot_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
