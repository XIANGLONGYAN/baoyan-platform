#!/usr/bin/env python3
"""Validate the mechanical contract for the private outreach status table."""

import argparse
import re
from pathlib import Path
from typing import Optional
from urllib.parse import unquote


UNSENT = ["顺序", "导师", "导师研究方向", "套磁信", "发送条件", "备注"]
SENT = ["导师", "导师研究方向", "发送时间", "等待节点", "回复状态", "回复摘要", "下一步"]
ACADEMY_STATES = {"未开始", "进行中", "暂停", "结束"}
REPLY_STATES = {"未回复", "官方回复", "拒绝或无名额", "积极回复", "考核机会"}
TIME = re.compile(r"^(?:\d{2}-\d{2} \d{2}:\d{2}|\d{2}-\d{2} 具体时刻待补|—)$")
LINK = re.compile(r"\[[^]]+\]\(([^)]+)\)")
SENT_MENTOR = re.compile(r"^\[([^]\n]+)\]\(([^()\n]+)\) <!-- mentor_key: ([a-z0-9][a-z0-9-]*) -->$")
UNSENT_MENTOR = re.compile(r"^([^<>\[\]\n|]+) <!-- mentor_key: ([a-z0-9][a-z0-9-]*) -->$")
TARGET = re.compile(r"^- target_id: `([a-z0-9][a-z0-9-]*)`$")
STATE = re.compile(r"^- 学院状态: `([^`]+)`$")
ACTION = re.compile(r"^- 当前动作: (\S.*)$")
EXTERNAL_EVIDENCE = re.compile(r"^发送证据=外部记录:([^；]+)；(\S.*)$")
USER_CONFIRMATION = re.compile(r"^发送证据=用户确认；(\S.*)$")
BOOTSTRAP_DOCUMENT = (
    "# 导师套磁状态表",
    "",
    "> 本文件只由 `$track-mentor-outreach` 更新。学院之间并行，学院内部按顺序串行；发送、回复和考核必须有显式外部证据。工作区永久 `no_send: true`。",
)


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _safe_file(base: Path, raw: str, require_nonempty: bool) -> bool:
    raw = unquote(raw).strip()
    relative = Path(raw)
    if not raw or "\x00" in raw or relative.is_absolute() or ".." in relative.parts:
        return False
    root = base.resolve()
    candidate = base / relative
    try:
        resolved = candidate.resolve()
    except OSError:
        return False
    if not resolved.is_relative_to(root):
        return False
    current = base
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            return False
    try:
        if not candidate.is_file() or (require_nonempty and candidate.stat().st_size == 0):
            return False
        with candidate.open("rb") as handle:
            handle.read(1)
    except OSError:
        return False
    return True


def _material_identity(material: Path, materials_root: Path) -> Optional[tuple[str, str]]:
    notes = material.parent / ".meta/source-notes.md"
    try:
        relative = notes.relative_to(materials_root).as_posix()
    except ValueError:
        return None
    if not _safe_file(materials_root, relative, require_nonempty=True):
        return None
    try:
        lines = notes.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if not lines or lines[0] != "---":
        return None
    values: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            break
        field, separator, value = line.partition(": ")
        if field in {"target_id", "mentor_key"}:
            if not separator or field in values:
                return None
            values[field] = value
    else:
        return None
    if set(values) != {"target_id", "mentor_key"}:
        return None
    return values["target_id"], values["mentor_key"]


def _table(lines: list[str], heading: int, expected: list[str], errors: list[str]) -> list[tuple[int, list[str]]]:
    if heading + 2 >= len(lines) or cells(lines[heading + 1]) != expected:
        errors.append(f"line {heading + 2}: wrong header")
        return []
    divider = cells(lines[heading + 2])
    if len(divider) != len(expected) or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in divider):
        errors.append(f"line {heading + 3}: wrong divider")
        return []
    rows: list[tuple[int, list[str]]] = []
    index = heading + 3
    while index < len(lines) and lines[index].lstrip().startswith("|"):
        row = cells(lines[index])
        if len(row) != len(expected):
            errors.append(f"line {index + 1}: wrong column count")
        else:
            rows.append((index + 1, row))
        index += 1
    return rows


def _mentor_key(
    cell: str, sent: bool, materials_root: Path, target: Optional[str], line: int, errors: list[str]
) -> Optional[str]:
    match = (SENT_MENTOR if sent else UNSENT_MENTOR).fullmatch(cell)
    if not match:
        errors.append(f"line {line}: invalid {'sent' if sent else 'unsent'} mentor cell")
        return None
    if not sent:
        return match.group(2)

    raw_link, key = match.group(2), match.group(3)
    raw_path = Path(unquote(raw_link).strip())
    if (
        not target
        or len(raw_path.parts) < 3
        or raw_path.parts[:2] != (target, "mentor-outreach")
    ):
        errors.append(f"line {line}: invalid mentor link path")
    elif not _safe_file(materials_root, raw_link, require_nonempty=False):
        errors.append(f"line {line}: broken mentor link")
    elif _material_identity(materials_root / raw_path, materials_root) != (target, key):
        errors.append(f"line {line}: mentor material identity mismatch")
    return key


def _material_link(cell: str, materials_root: Path, line: int, errors: list[str]) -> None:
    if cell == "—":
        return
    links = LINK.findall(cell)
    if len(links) != 1 or not _safe_file(materials_root, links[0].split("#", 1)[0], require_nonempty=False):
        errors.append(f"line {line}: broken material link")


def _external_evidence_file(workspace_root: Path, status_table: Path, raw: str) -> bool:
    relative = Path(unquote(raw).strip())
    if not _safe_file(workspace_root, raw, require_nonempty=True):
        return False
    resolved = (workspace_root / relative).resolve()
    parts = tuple(part.casefold() for part in resolved.relative_to(workspace_root.resolve()).parts)
    return len(parts) > 1 and parts[:1] == ("evidence",) and resolved != status_table.resolve()


def _validate_sent_evidence(
    summary: str, workspace_root: Path, status_table: Path, line: int, errors: list[str]
) -> None:
    if USER_CONFIRMATION.fullmatch(summary):
        return
    external = EXTERNAL_EVIDENCE.fullmatch(summary)
    if not external:
        errors.append(f"line {line}: invalid send evidence")
    elif not _external_evidence_file(workspace_root, status_table, external.group(1)):
        errors.append(f"line {line}: invalid external evidence")


def validate(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return ["cannot decode status table: invalid UTF-8"]
    except OSError as exc:
        return [f"cannot read status table: {exc}"]

    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    if not lines or lines[0] != "# 导师套磁状态表":
        errors.append("line 1: wrong document header")
    starts = [index for index, line in enumerate(lines) if re.match(r"^##(?:\s|$)", line)]
    bootstrap = tuple(lines) == BOOTSTRAP_DOCUMENT
    if not starts and not bootstrap:
        errors.append("missing academy block")
    if not bootstrap:
        for index in range(1, starts[0] if starts else len(lines)):
            if lines[index].strip():
                errors.append(f"line {index + 1}: unexpected content")
    materials_root = path.parent
    workspace_root = path.parent.parent
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        if not lines[start][2:].strip():
            errors.append(f"line {start + 1}: empty academy title")
        metadata = (
            ("target_id", "- target_id", TARGET),
            ("academy state", "- 学院状态", STATE),
            ("current action", "- 当前动作", ACTION),
        )
        values: dict[str, str] = {}
        metadata_valid = True
        for offset, (name, prefix, pattern) in enumerate(metadata, start=1):
            expected = start + offset
            positions = [index for index in range(start + 1, end) if lines[index].startswith(prefix)]
            match = pattern.match(lines[expected]) if expected < end else None
            if positions != [expected] or not match:
                errors.append(f"line {start + 1}: invalid {name} metadata")
                metadata_valid = False
            else:
                values[name] = match.group(1)
        if not metadata_valid:
            errors.append(f"line {start + 1}: invalid block order")

        target = values.get("target_id")
        state = values.get("academy state")
        if state not in ACADEMY_STATES:
            errors.append(f"line {start + 1}: invalid academy state")

        headings: dict[str, int] = {}
        for title in ("### 未发送", "### 已发送"):
            matches = [index for index in range(start, end) if lines[index] == title]
            if len(matches) != 1:
                errors.append(f"line {start + 1}: expected one {title}")
            else:
                headings[title] = matches[0]
        unsent_heading = headings.get("### 未发送")
        sent_heading = headings.get("### 已发送")
        if unsent_heading != start + 4:
            errors.append(f"line {start + 1}: wrong table order")
        if unsent_heading is not None:
            unsent_end = unsent_heading + 3
            while unsent_end < end and lines[unsent_end].lstrip().startswith("|"):
                unsent_end += 1
            if sent_heading != unsent_end:
                errors.append(f"line {start + 1}: wrong table order")
        if sent_heading is not None:
            sent_end = sent_heading + 3
            while sent_end < end and lines[sent_end].lstrip().startswith("|"):
                sent_end += 1
            if any(line.strip() for line in lines[sent_end:end]):
                errors.append(f"line {sent_end + 1}: unexpected content")

        for title, expected in (("### 未发送", UNSENT), ("### 已发送", SENT)):
            heading = headings.get(title)
            if heading is None:
                continue
            for line, row in _table(lines, heading, expected, errors):
                key = _mentor_key(
                    row[1 if title == "### 未发送" else 0],
                    title == "### 已发送",
                    materials_root,
                    target,
                    line,
                    errors,
                )
                if target and key:
                    identity = (target, key)
                    if identity in seen:
                        errors.append(f"line {line}: duplicate mentor")
                    seen.add(identity)
                if title == "### 已发送":
                    if not TIME.fullmatch(row[2]) or not TIME.fullmatch(row[3]):
                        errors.append(f"line {line}: invalid time")
                    if row[4] not in REPLY_STATES:
                        errors.append(f"line {line}: invalid reply state")
                    _validate_sent_evidence(row[5], workspace_root, path, line, errors)
                else:
                    _material_link(row[3], materials_root, line, errors)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("table", type=Path)
    args = parser.parse_args()
    errors = validate(args.table)
    if errors:
        print("\n".join(errors))
        print("STATUS_TABLE=FAIL")
        return 1
    print("STATUS_TABLE=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
