#!/usr/bin/env python3
"""Read and update the revisioned V2 career-prep workspace state."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
from typing import Any


def read_stable_bytes_at(parent_descriptor: int, name: str) -> tuple[bytes, tuple[int, ...]]:
    """Read one regular basename through a retained directory fd without following links."""

    if not isinstance(name, str) or not name or name in {".", ".."} or Path(name).name != name:
        raise ValueError("safe input name must be one direct basename")
    descriptor: int | None = None
    try:
        path_before = os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
        if stat.S_ISLNK(path_before.st_mode) or not stat.S_ISREG(path_before.st_mode):
            raise ValueError(f"safe input must be a regular non-symlink file: {name}")
        descriptor = os.open(
            name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=parent_descriptor,
        )
        before = os.fstat(descriptor)
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        data = b"".join(chunks)
        after = os.fstat(descriptor)
        path_after = os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
        final = os.fstat(descriptor)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"cannot read safe input '{name}': {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    identities = {
        (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
        for item in (path_before, before, after, path_after, final)
    }
    if len(identities) != 1 or len(data) != before.st_size:
        raise ValueError(f"safe input changed while reading: {name}")
    return data, next(iter(identities))


class StateConflictError(RuntimeError):
    """Raised when a state update was based on an out-of-date revision."""


def ensure_workspace_directory(
    workspace: Path,
    directory: Path,
    *,
    label: str,
    create: bool = False,
) -> Path:
    """Require each lexical component under a resolved workspace to be a real directory."""

    root = Path(workspace)
    candidate = Path(directory)
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes the workspace root") from exc
    if any(part in {".", ".."} for part in relative.parts):
        raise ValueError(f"{label} contains an unsafe directory component")

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(root, flags)
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISDIR(opened.st_mode):
            raise ValueError(f"{label} workspace root is not a directory")
        for index, part in enumerate(relative.parts):
            child: int | None = None
            try:
                child = os.open(part, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if create and index == len(relative.parts) - 1:
                    os.mkdir(part, 0o700, dir_fd=descriptor)
                    child = os.open(part, flags, dir_fd=descriptor)
                else:
                    raise ValueError(
                        f"{label} directory component is missing: {candidate}"
                    )
            try:
                child_info = os.fstat(child)
                path_info = os.stat(part, dir_fd=descriptor, follow_symlinks=False)
                if (
                    not stat.S_ISDIR(child_info.st_mode)
                    or stat.S_ISLNK(path_info.st_mode)
                    or (child_info.st_dev, child_info.st_ino)
                    != (path_info.st_dev, path_info.st_ino)
                ):
                    raise ValueError(
                        f"{label} directory component must be real and non-symlink: {candidate}"
                    )
            except BaseException:
                os.close(child)
                raise
            os.close(descriptor)
            descriptor = child
    finally:
        os.close(descriptor)
    return candidate


@contextmanager
def workspace_directory_fd(workspace: Path, directory: Path, *, label: str):
    """Yield an fd reached from the workspace root without following components."""

    root = Path(workspace)
    candidate = Path(directory)
    ensure_workspace_directory(root, candidate, label=label)
    relative = candidate.relative_to(root)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(root, flags)
    try:
        for part in relative.parts:
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def exclusive_file_lock(lock_path: Path, *, workspace: Path | None = None):
    """Open and lock one regular file without following a symlink."""

    path = Path(lock_path)
    descriptor: int | None = None
    handle = None
    try:
        parent_context = (
            workspace_directory_fd(workspace, path.parent, label="lock parent")
            if workspace is not None
            else nullcontext(None)
        )
        with parent_context as parent_fd:
            parent_identity = os.fstat(parent_fd) if parent_fd is not None else None
            stat_args = ({"dir_fd": parent_fd, "follow_symlinks": False} if parent_fd is not None else {"follow_symlinks": False})
            try:
                before = os.stat(path.name if parent_fd is not None else path, **stat_args)
            except FileNotFoundError:
                before = None
            if before is not None and (
                stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode)
            ):
                raise ValueError(f"lock path must be a regular non-symlink file: {path}")
            flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
            for attempt in range(3):
                try:
                    if parent_fd is None:
                        descriptor = os.open(path, flags, 0o600)
                    else:
                        descriptor = os.open(
                            path.name, flags, 0o600, dir_fd=parent_fd
                        )
                    break
                except FileNotFoundError:
                    if attempt == 2:
                        raise
                    if parent_fd is not None:
                        current_parent = os.fstat(parent_fd)
                        if (current_parent.st_dev, current_parent.st_ino) != (
                            parent_identity.st_dev,
                            parent_identity.st_ino,
                        ):
                            raise ValueError(
                                f"lock parent changed during creation: {path.parent}"
                            )
            opened = os.fstat(descriptor)
            after = os.stat(path.name if parent_fd is not None else path, **stat_args)
            if (
                not stat.S_ISREG(opened.st_mode)
                or stat.S_ISLNK(after.st_mode)
                or not stat.S_ISREG(after.st_mode)
                or (opened.st_dev, opened.st_ino) != (after.st_dev, after.st_ino)
                or (
                    before is not None
                    and (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)
                )
            ):
                raise ValueError(f"lock path identity changed or is not regular: {path}")
            handle = os.fdopen(descriptor, "a+", encoding="utf-8")
            descriptor = None
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            if parent_fd is not None:
                with workspace_directory_fd(
                    workspace, path.parent, label="lock parent after wait"
                ) as current_parent_fd:
                    current_parent = os.fstat(current_parent_fd)
                if (parent_identity.st_dev, parent_identity.st_ino) != (
                    current_parent.st_dev,
                    current_parent.st_ino,
                ):
                    raise ValueError(f"lock parent changed while waiting: {path.parent}")
            locked = os.stat(path.name if parent_fd is not None else path, **stat_args)
            opened_locked = os.fstat(handle.fileno())
            if (
                stat.S_ISLNK(locked.st_mode)
                or not stat.S_ISREG(locked.st_mode)
                or (locked.st_dev, locked.st_ino)
                != (opened_locked.st_dev, opened_locked.st_ino)
            ):
                raise ValueError(f"lock path changed while waiting: {path}")
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        if handle is not None:
            handle.close()
        elif descriptor is not None:
            os.close(descriptor)


@contextmanager
def workspace_state_lock(workspace: Path):
    """Hold an advisory inter-process lock for one workspace state update."""

    ensure_workspace_directory(
        Path(workspace), Path(workspace), label="workspace lock parent"
    )
    lock_path = workspace / ".workspace-state.lock"
    with exclusive_file_lock(lock_path, workspace=workspace):
        yield


def locate_workspace(root: Path) -> Path:
    """Return the workspace for either a project root or workspace path."""

    candidate = Path(root).expanduser().resolve()
    if (candidate / "workspace.json").is_file():
        return candidate
    return candidate / "career-prep"


def new_workspace_state(language: str, workspace_id: str, now: str) -> dict[str, Any]:
    """Build the complete initial V2 state without writing it."""

    return {
        "schema_version": 2,
        "workspace_id": workspace_id,
        "revision": 0,
        "language": language,
        "current_scope": "target",
        "current_scan_run_id": None,
        "current_target": None,
        "current_workflow": "onboarding",
        "current_step": "intake",
        "completed_steps": [],
        "blocked_by": [],
        "next_action": "登记已有材料",
        "last_session_id": None,
        "updated_at": now,
    }


def load_workspace_state(root: Path) -> tuple[Path, dict[str, Any]]:
    """Load the V2 state from UTF-8 JSON and return its containing directory."""

    workspace = locate_workspace(root)
    path = workspace / "workspace.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("workspace.json must contain an object")
    if type(payload.get("schema_version")) is not int or payload.get("schema_version") != 2:
        raise ValueError("workspace.json is not a V2 workspace")
    return workspace, payload


def _default_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON through a same-directory file before replacing *path*."""

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except BaseException:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _candidate_state_error(workspace: Path, candidate: dict[str, Any]) -> str | None:
    """Return a validation error for a complete V2 candidate state, if any."""

    if __package__:
        from .validate_workspace import _schema_error
    else:
        from validate_workspace import _schema_error

    schema_error = _schema_error("workspace.json", candidate)
    if schema_error:
        return schema_error
    current_target = candidate["current_target"]
    if current_target is not None:
        targets = workspace / "targets"
        target_path = targets / current_target
        if (
            not target_path.is_dir()
            or target_path.resolve().parent != targets.resolve()
        ):
            return f"current_target points to missing target '{current_target}'"
    return None


def atomic_update_state(
    root: Path,
    expected_revision: int,
    changes: dict[str, Any],
    now: str | None = None,
) -> dict[str, Any]:
    """Apply *changes* only when the current state has the expected revision."""

    if not isinstance(changes, dict):
        raise ValueError("changes must be an object")
    workspace = locate_workspace(root)
    with workspace_state_lock(workspace):
        _, state = load_workspace_state(workspace)
        revision = state.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise ValueError("workspace.json has an invalid revision")
        if revision != expected_revision:
            raise StateConflictError(
                f"expected revision {expected_revision}, found {revision}"
            )

        updated = dict(state)
        updated.update(changes)
        if updated["workspace_id"] != state["workspace_id"]:
            raise ValueError("workspace_id cannot be changed")
        updated["revision"] = revision + 1
        updated["updated_at"] = now if now is not None else _default_now()
        candidate_error = _candidate_state_error(workspace, updated)
        if candidate_error:
            raise ValueError(f"invalid V2 workspace state: {candidate_error}")

        recovery = workspace / ".recovery"
        recovery.mkdir(exist_ok=True)
        snapshot = recovery / f"workspace-r{revision:06d}.json"
        if not snapshot.exists():
            _atomic_write_json(snapshot, state)
        _atomic_write_json(workspace / "workspace.json", updated)
        return updated
