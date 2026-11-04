#!/usr/bin/env python3
"""List, audit, and safely copy a bundled paper template into a project."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from _common import atomic_write_json, load_json, load_manifest, sha256_file


SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_ROOT = SKILL_DIR / "assets" / "paper-templates"
DEFAULT_CATALOG = TEMPLATE_ROOT / "catalog.json"
TEXT_SUFFIXES = {".typ", ".tex", ".bib", ".md", ".txt", ".yaml", ".yml"}
SOURCE_SUFFIXES = {".typ", ".tex", ".bib"}
REQUIRED_FIELDS = {
    "id",
    "profile",
    "competition",
    "display_name",
    "language",
    "engine",
    "source_dir",
    "entrypoint",
    "compile",
}
PLACEHOLDER_PATTERNS = (
    re.compile(r"\[(?:Paper Title|Team Number|School Name|Author Name|Member\s*[ABC]|Keyword\d|A/B(?:/C(?:/D)?)?)\]", re.I),
    re.compile(r"\[(?:\u8bba\u6587\u6807\u9898|\u8bba\u6587\u9898\u76ee|\u9898\u53f7|\u961f\u4f0d\u7f16\u53f7|\u62a5\u540d\u5e8f\u53f7|\u53c2\u8d5b\u961f\u53f7|\u5b66\u6821\u540d\u79f0|\u6210\u5458\s*[ABC]|\u961f\u5458\s*[123]|\u5173\u952e\u8bcd\d|\u7ade\u8d5b\u5e74\u4efd|\u5c4a\u6570)\]"),
    re.compile(r"Summary content\s*--\s*THIS IS THE MOST IMPORTANT PART", re.I),
    re.compile(r"\[Summary:\s*problem overview", re.I),
    re.compile(r"\[(?:\u4e2d\u6587)?\u6458\u8981\u5185\u5bb9[^\]]*\]"),
    re.compile(r"\[\u5728\u6b64\u5904[^\]]*\]|\[(?:\u6a21\u578b\u516c\u5f0f\u3001\u53d8\u91cf\u5b9a\u4e49|\u7b97\u6cd5\u63cf\u8ff0\u3001\u6570\u503c\u65b9\u6cd5|\u6570\u503c\u7ed3\u679c\u3001\u56fe\u8868\u89e3\u8bfb)\u3002\]"),
    re.compile(r"\u5728\u6b64\u5904|(?:\u4e2d\u6587)?\u6458\u8981\u5185\u5bb9|\u6a21\u578b\u5047\u8bbe\u4e8c|\u8bba\u6587\u7684\u9898\u76ee\uff08\u4e09\u53f7\u9ed1\u4f53\uff09"),
    re.compile(r"Team\s*\\?#\s*20\d{10,}|Team\s*\\?#\s*0{4,}", re.I),
    re.compile(r"\b(?:0\.896|0\.923)\b|Random Forest achieves the best|\u968f\u673a\u68ee\u6797\u7684\u6d4b\u8bd5\u96c6", re.I),
)
SAMPLE_REFERENCE_PATTERNS = (
    re.compile(r"\bAuthor\s+[A-Z]\b|\bSmith,\s*J\.|example\.com", re.I),
    re.compile(r"\u4f5c\u8005(?:\u4e00|\u4e8c|\u4e09|\u56db|\u4e94|\u516d|\u4e03|\u516b|\u4e5d|\u5341|\.|\s)|\u9898\u540d\[[JMD]\]|\u8bba\u6587\u9898\u76ee"),
)


class TemplateError(ValueError):
    """Invalid catalog, selection, or unsafe write."""


def normalized_relative(raw: Any, label: str) -> PurePosixPath:
    if not isinstance(raw, str) or not raw or "\\" in raw:
        raise TemplateError(f"{label} must be a non-empty POSIX relative path")
    pure = PurePosixPath(raw)
    if not pure.parts or str(pure) == "." or pure.is_absolute() or any(
        part in {"", ".", ".."} for part in pure.parts
    ) or pure.as_posix() != raw:
        raise TemplateError(f"{label} must be normalized and relative: {raw!r}")
    return pure


def guarded_destination(root: Path, relative: Path | PurePosixPath | str, label: str) -> Path:
    """Resolve a write target while rejecting every existing symlink component."""
    pure = normalized_relative(Path(relative).as_posix(), label)
    candidate = root.joinpath(*pure.parts)
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise TemplateError(f"{label} uses a symbolic link: {current}")
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise TemplateError(f"{label} escapes its allowed root: {relative}") from exc
    return candidate


def atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    os.close(fd)
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def load_catalog(path: Path) -> dict[str, Any]:
    payload = load_json(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("templates"), list):
        raise TemplateError("catalog root must contain a templates array")
    seen: set[str] = set()
    for index, record in enumerate(payload["templates"]):
        if not isinstance(record, dict):
            raise TemplateError(f"templates[{index}] must be an object")
        missing = sorted(REQUIRED_FIELDS - set(record))
        if missing:
            raise TemplateError(f"templates[{index}] missing: {', '.join(missing)}")
        template_id = record["id"]
        if not isinstance(template_id, str) or not re.fullmatch(r"[a-z0-9.-]+", template_id):
            raise TemplateError(f"invalid template id: {template_id!r}")
        if template_id in seen:
            raise TemplateError(f"duplicate template id: {template_id}")
        seen.add(template_id)
        for field in ("profile", "competition", "display_name", "language", "engine"):
            if not isinstance(record[field], str) or not record[field]:
                raise TemplateError(f"templates[{index}].{field} must be a non-empty string")
        if record["language"] not in {"zh", "en"}:
            raise TemplateError(f"templates[{index}].language must be zh or en")
        if record["engine"] not in {"typst", "latex"}:
            raise TemplateError(f"templates[{index}].engine must be typst or latex")
        compile_config = record["compile"]
        if not isinstance(compile_config, dict):
            raise TemplateError(f"templates[{index}].compile must be an object")
        entry_relative = normalized_relative(record["entrypoint"], f"templates[{index}].entrypoint")
        source = safe_template_path(record["source_dir"])
        if any(child.is_symlink() for child in source.rglob("*")):
            raise TemplateError(f"template assets contain a symbolic link: {template_id}")
        entry = source.joinpath(*entry_relative.parts)
        if not source.is_dir() or not entry.is_file():
            raise TemplateError(f"template assets missing for {template_id}: {entry}")
        expected_suffix = ".typ" if record["engine"] == "typst" else ".tex"
        if entry.suffix != expected_suffix:
            raise TemplateError(f"entrypoint/engine mismatch for {template_id}")
    return payload


def safe_template_path(raw: str) -> Path:
    pure = normalized_relative(raw, "source_dir")
    path = (TEMPLATE_ROOT / pure).resolve()
    try:
        path.relative_to(TEMPLATE_ROOT.resolve())
    except ValueError as exc:
        raise TemplateError(f"source_dir escapes template root: {raw!r}") from exc
    return path


def choose_template(
    catalog: dict[str, Any],
    template_id: str | None,
    competition: str | None,
    language: str | None,
    engine: str | None,
) -> dict[str, Any]:
    records = catalog["templates"]
    if template_id:
        matches = [record for record in records if record["id"] == template_id]
        if not matches:
            raise TemplateError(f"unknown template id: {template_id}")
        record = matches[0]
        if language and record["language"] != language:
            raise TemplateError("selected template conflicts with requested language")
        if engine and record["engine"] != engine:
            raise TemplateError("selected template conflicts with requested engine")
        return record
    if not language or not engine:
        raise TemplateError("selection requires TEMPLATE_ID or both --language and --engine")
    normalized = (competition or "default").strip().lower()
    matches = [
        record
        for record in records
        if record["language"] == language
        and record["engine"] == engine
        and record["competition"] == normalized
    ]
    if not matches and normalized != "default":
        matches = [
            record
            for record in records
            if record["language"] == language
            and record["engine"] == engine
            and record["competition"] == "default"
        ]
    if len(matches) != 1:
        raise TemplateError("catalog cannot resolve one matching template")
    return matches[0]


def manifest_template_id(
    catalog: dict[str, Any], profile: dict[str, Any]
) -> str:
    raw = profile.get("template")
    if raw in (None, "", "auto"):
        raise TemplateError("manifest profile.template must name a catalog template")
    if not isinstance(raw, str):
        raise TemplateError("manifest profile.template must be a string")
    language = profile.get("language")
    engine = profile.get("engine")
    candidates = [raw]
    if language and engine:
        candidates.extend((f"{language}.{raw}.{engine}", f"{raw}.{engine}"))
    records = catalog["templates"]
    for candidate in dict.fromkeys(candidates):
        matches = [record for record in records if record["id"] == candidate]
        if matches:
            record = matches[0]
            if language and record["language"] != language:
                raise TemplateError("manifest template language conflicts with profile.language")
            if engine and record["engine"] != engine:
                raise TemplateError("manifest template engine conflicts with profile.engine")
            return record["id"]
    raise TemplateError(f"manifest profile.template is not a catalog template: {raw}")


def substitutions(args: argparse.Namespace) -> dict[str, str]:
    values: dict[str, str] = {}
    named = {
        "Paper Title": args.title,
        "\u8bba\u6587\u6807\u9898": args.title,
        "\u8bba\u6587\u9898\u76ee": args.title,
        "\u8bba\u6587\u7684\u9898\u76ee\uff08\u4e09\u53f7\u9ed1\u4f53\uff09": args.title,
        "Team Number": args.team_id,
        "\u961f\u4f0d\u7f16\u53f7": args.team_id,
        "\u62a5\u540d\u5e8f\u53f7": args.team_id,
        "\u53c2\u8d5b\u961f\u53f7": args.team_id,
        "School Name": args.school,
        "Author Name": args.author,
        "\u5b66\u6821\u540d\u79f0": args.school,
        "A/B": args.problem_id,
        "A/B/C": args.problem_id,
        "A/B/C/D": args.problem_id,
        "\u7ade\u8d5b\u5e74\u4efd": args.year,
        "\u5c4a\u6570": args.edition,
    }
    for token, value in named.items():
        if value:
            values[f"[{token}]"] = value
    for index, member in enumerate(args.member[:3]):
        values[f"[\u6210\u5458 {'ABC'[index]}]"] = member
        values[f"[Member {'ABC'[index]}]"] = member
        values[f"[\u961f\u5458{index + 1}]"] = member
    for index, keyword in enumerate(args.keyword[:5]):
        values[f"[Keyword{index + 1}]"] = keyword
        values[f"[\u5173\u952e\u8bcd{index + 1}]"] = keyword
    if args.summary:
        for token in (
            "[Summary: problem overview + methods for each sub-problem + key numerical results + conclusions, 300-500 words]",
            "[\u4e2d\u6587\u6458\u8981\u5185\u5bb9\uff1a\u95ee\u9898\u6982\u8ff0 + \u6bcf\u4e2a\u5b50\u95ee\u9898\u7684\u65b9\u6cd5\u548c\u6570\u503c\u7ed3\u679c + \u7ed3\u8bba]",
        ):
            values[token] = args.summary
    if args.title:
        values["\u8bba\u6587\u7684\u9898\u76ee\uff08\u4e09\u53f7\u9ed1\u4f53\uff09"] = args.title
        values["\u8bba\u6587\u6807\u9898"] = args.title
    for item in args.set_value:
        if "=" not in item:
            raise TemplateError("--set expects TOKEN=VALUE")
        token, value = item.split("=", 1)
        if not token or not value:
            raise TemplateError("--set expects non-empty TOKEN=VALUE")
        values[token] = value
    return values


def transform_text(text: str, values: dict[str, str], args: argparse.Namespace) -> str:
    for token in sorted(values, key=len, reverse=True):
        text = text.replace(token, values[token])
    if args.team_id:
        text = re.sub(r'(#let\s+team-number\s*=\s*)"0+"', rf'\1"{args.team_id}"', text)
        text = re.sub(r"(Team\\?\s*\\?#\s*)0{4,}", rf"\g<1>{args.team_id}", text)
    if args.problem_id:
        text = re.sub(r'(#let\s+problem-chosen\s*=\s*)"A"', rf'\1"{args.problem_id}"', text)
    if args.summary:
        text = re.sub(
            r"\[(?:\u4e2d\u6587)?\u6458\u8981\u5185\u5bb9[^\]]*\]",
            lambda _: args.summary,
            text,
        )
        text = re.sub(
            r"\[Summary:\s*problem overview[^\]]*\]",
            lambda _: args.summary,
            text,
            flags=re.I,
        )
    return text


def strip_source_comments(text: str, suffix: str) -> str:
    if suffix == ".tex":
        return re.sub(r"(?<!\\)%.*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//.*", "", text)


def dependency_specs(path: Path, text: str) -> list[tuple[str, str]]:
    source = strip_source_comments(text, path.suffix.lower())
    specs: list[tuple[str, str]] = []
    if path.suffix.lower() == ".typ":
        specs.extend(
            ("source", value)
            for value in re.findall(
                r"(?:#\s*)?(?:include|import)\s*(?:\(\s*)?\"([^\"]+)\"", source
            )
        )
        specs.extend(
            ("bib", value)
            for value in re.findall(r"(?:#\s*)?bibliography\s*\(\s*\"([^\"]+)\"", source)
        )
        specs.extend(
            ("source", value)
            for value in re.findall(r'\"([^\"]+\.(?:typ|tex))\"', source)
        )
    elif path.suffix.lower() == ".tex":
        specs.extend(
            ("source", value.strip())
            for value in re.findall(r"\\(?:input|include)\s*\{([^}]+)\}", source)
        )
        specs.extend(
            ("bib", value.strip())
            for value in re.findall(r"\\addbibresource\s*\{([^}]+)\}", source)
        )
        for group in re.findall(r"\\bibliography\s*\{([^}]+)\}", source):
            specs.extend(("bib", value.strip()) for value in group.split(",") if value.strip())
    return specs


def resolve_dependency(root: Path, owner: Path, raw: str, kind: str) -> Path | None:
    if not raw or "\\" in raw:
        return None
    pure = PurePosixPath(raw)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    suffixes = ("",) if pure.suffix else ((".bib",) if kind == "bib" else (owner.suffix, ".typ", ".tex"))
    for base in (owner.parent, root):
        for suffix in suffixes:
            candidate = base.joinpath(*pure.parts)
            if suffix:
                candidate = candidate.with_suffix(suffix)
            resolved = candidate.resolve(strict=False)
            try:
                resolved.relative_to(root.resolve())
            except ValueError:
                continue
            if resolved.is_file():
                return resolved
    return None


def consumed_sources(root: Path, entry: Path) -> set[Path]:
    consumed: set[Path] = set()
    pending = [entry.resolve()]
    while pending:
        current = pending.pop()
        if current in consumed:
            continue
        consumed.add(current)
        try:
            text = current.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for kind, raw in dependency_specs(current, text):
            dependency = resolve_dependency(root, current, raw, kind)
            if dependency is not None and dependency not in consumed:
                pending.append(dependency)
    return consumed


def scan_tree(root: Path, entrypoint: str) -> dict[str, list[str]]:
    root = root.resolve()
    placeholders: list[str] = []
    sample_references: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(root).as_posix()
        if any(pattern.search(text) for pattern in PLACEHOLDER_PATTERNS):
            placeholders.append(relative)
        if path.name.startswith("reference") and any(
            pattern.search(text) for pattern in SAMPLE_REFERENCE_PATTERNS
        ):
            sample_references.append(relative)

    entry_relative = normalized_relative(entrypoint, "entrypoint")
    entry = root.joinpath(*entry_relative.parts)
    consumed = consumed_sources(root, entry)
    included = {path.relative_to(root).as_posix() for path in consumed}
    sections = {
        path.relative_to(root).as_posix()
        for path in (root / "sections").glob("*")
        if path.is_file() and path.suffix in {".typ", ".tex"}
    } if (root / "sections").is_dir() else set()
    references = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and path.suffix.lower() in SOURCE_SUFFIXES
        and (path.suffix.lower() == ".bib" or path.stem.lower() in {"reference", "references", "bibliography"})
    }
    return {
        "placeholders": placeholders,
        "sample_references": sample_references,
        "orphan_sections": sorted(sections - included),
        "orphan_references": sorted(references - included),
    }


def cmd_list(args: argparse.Namespace) -> int:
    catalog = load_catalog(args.catalog)
    records = [
        record
        for record in catalog["templates"]
        if (not args.language or record["language"] == args.language)
        and (not args.engine or record["engine"] == args.engine)
        and (not args.competition or record["competition"] == args.competition)
    ]
    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        for record in records:
            print(f"{record['id']:28} {record['display_name']}")
    return 0


def cmd_catalog(args: argparse.Namespace) -> int:
    payload = load_catalog(args.catalog)
    canonical = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        actual = args.catalog.read_text(encoding="utf-8")
        if actual != canonical:
            print("catalog is valid but not canonical", file=sys.stderr)
            return 1
        print(f"catalog valid: {len(payload['templates'])} templates")
        return 0
    if args.output:
        output = args.output.expanduser().resolve()
        if output.exists() and output.read_text(encoding="utf-8") != canonical and not args.force:
            raise TemplateError(f"refusing to overwrite differing catalog: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(canonical, encoding="utf-8")
        print(f"wrote {output}")
    else:
        print(canonical, end="")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    catalog = load_catalog(args.catalog)
    selected = catalog["templates"]
    if args.template_id:
        selected = [choose_template(catalog, args.template_id, None, None, None)]
    reports = []
    for record in selected:
        report = scan_tree(safe_template_path(record["source_dir"]), record["entrypoint"])
        reports.append({"id": record["id"], **report})
    hard_errors = sum(bool(report["orphan_sections"] or report["orphan_references"]) for report in reports)
    warnings = sum(bool(report["placeholders"] or report["sample_references"]) for report in reports)
    payload = {"templates": reports, "hard_errors": hard_errors, "warnings": warnings}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for report in reports:
            state = "FAIL" if report["orphan_sections"] or report["orphan_references"] else "OK"
            print(
                f"{state:4} {report['id']}: orphans={len(report['orphan_sections'])}, "
                f"orphan_references={len(report['orphan_references'])}, "
                f"placeholder_files={len(report['placeholders'])}, "
                f"sample_reference_files={len(report['sample_references'])}"
            )
    return 1 if hard_errors or (args.strict and warnings) else 0


def cmd_select(args: argparse.Namespace) -> int:
    project = args.project.expanduser().resolve()
    if not project.is_dir():
        raise TemplateError(f"project directory not found: {project}")
    catalog = load_catalog(args.catalog)
    competition, language, engine = args.competition, args.language, args.engine
    selected_id = args.template_id
    manifest_path = project / "run-manifest.json"
    if manifest_path.is_symlink():
        raise TemplateError("run-manifest.json must not be a symbolic link")
    if manifest_path.is_file():
        profile = load_manifest(project).get("profile", {})
        if not isinstance(profile, dict):
            raise TemplateError("manifest profile must be an object")
        manifest_id = manifest_template_id(catalog, profile)
        requested = {
            "competition": competition,
            "language": language,
            "engine": engine,
        }
        conflicts = [
            field
            for field, value in requested.items()
            if value is not None and value != profile.get(field)
        ]
        if conflicts:
            raise TemplateError(
                "template selection conflicts with manifest profile: " + ", ".join(conflicts)
            )
        if selected_id is not None:
            explicit = choose_template(catalog, selected_id, None, None, None)["id"]
            if explicit != manifest_id:
                raise TemplateError(
                    f"template selection must use manifest profile.template {manifest_id}"
                )
        competition = profile.get("competition")
        language = profile.get("language")
        engine = profile.get("engine")
        selected_id = manifest_id
    record = choose_template(catalog, selected_id, competition, language, engine)
    values = substitutions(args)
    source = safe_template_path(record["source_dir"])
    paper = guarded_destination(project, Path(args.paper_dir), "--paper-dir")
    if paper.exists() and not paper.is_dir():
        raise TemplateError(f"--paper-dir is not a directory: {paper}")

    with tempfile.TemporaryDirectory(prefix="mma-paper-") as raw_temp:
        staged = Path(raw_temp) / "paper"
        shutil.copytree(source, staged)
        for path in staged.rglob("*"):
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
                try:
                    text = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                path.write_text(transform_text(text, values, args), encoding="utf-8", newline="\n")
        report = scan_tree(staged, record["entrypoint"])
        if args.strict and (
            report["placeholders"]
            or report["sample_references"]
            or report["orphan_sections"]
            or report["orphan_references"]
        ):
            raise TemplateError(
                "strict selection failed: "
                f"placeholders={report['placeholders']}, "
                f"sample_references={report['sample_references']}, "
                f"orphan_sections={report['orphan_sections']}, "
                f"orphan_references={report['orphan_references']}"
            )
        metadata = {
            "schema_version": "1.0",
            "template_id": record["id"],
            "source_commit": catalog.get("source", {}).get("commit"),
            "catalog_sha256": sha256_file(args.catalog),
            "engine": record["engine"],
            "entrypoint": record["entrypoint"],
            "parameters": sorted(values),
        }
        atomic_write_json(staged / "template-selection.json", metadata)

        conflicts: list[tuple[Path, Path]] = []
        copies: list[tuple[Path, Path]] = []
        for staged_file in sorted(path for path in staged.rglob("*") if path.is_file()):
            relative = staged_file.relative_to(staged)
            target = guarded_destination(paper, relative, "template copy target")
            if target.exists() and not target.is_file():
                raise TemplateError(f"template copy target is not a regular file: {target}")
            if target.is_file() and sha256_file(target) == sha256_file(staged_file):
                continue
            if target.exists():
                conflicts.append((staged_file, target))
            else:
                copies.append((staged_file, target))
        if conflicts and not args.backup:
            names = ", ".join(target.relative_to(project).as_posix() for _, target in conflicts[:8])
            raise TemplateError(f"refusing to overwrite differing paper files: {names}; use --backup")
        backup_root: Path | None = None
        if conflicts:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup_root = guarded_destination(project, Path("paper-backups") / stamp, "backup directory")
            serial = 1
            while backup_root.exists():
                backup_root = guarded_destination(
                    project, Path("paper-backups") / f"{stamp}-{serial}", "backup directory"
                )
                serial += 1
            for _, target in conflicts:
                destination = guarded_destination(
                    backup_root, target.relative_to(paper), "backup target"
                )
                atomic_copy(target, destination)
        for staged_file, target in [*copies, *conflicts]:
            target = guarded_destination(paper, target.relative_to(paper), "template copy target")
            atomic_copy(staged_file, target)

    payload = {
        "template_id": record["id"],
        "paper_dir": paper.relative_to(project).as_posix(),
        "entrypoint": (paper / record["entrypoint"]).relative_to(project).as_posix(),
        "copied": len(copies) + len(conflicts),
        "unchanged": sum(1 for path in source.rglob("*") if path.is_file()) + 1 - len(copies) - len(conflicts),
        "backup": backup_root.relative_to(project).as_posix() if backup_root else None,
        "audit": report,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else f"prepared {record['id']} in {paper}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="list catalog templates")
    listing.add_argument("--language", choices=("zh", "en"))
    listing.add_argument("--engine", choices=("typst", "latex"))
    listing.add_argument("--competition")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    catalog = sub.add_parser("catalog", help="validate or emit a canonical catalog")
    catalog.add_argument("--check", action="store_true")
    catalog.add_argument("--output", type=Path)
    catalog.add_argument("--force", action="store_true")
    catalog.set_defaults(func=cmd_catalog)

    audit = sub.add_parser(
        "audit", help="audit entrypoints, placeholders, and orphan sections/references"
    )
    audit.add_argument("template_id", nargs="?")
    audit.add_argument("--strict", action="store_true")
    audit.add_argument("--json", action="store_true")
    audit.set_defaults(func=cmd_audit)

    select = sub.add_parser("select", help="copy one template without silent overwrite")
    select.add_argument("template_id", nargs="?")
    select.add_argument("--project", type=Path, default=Path("."))
    select.add_argument("--paper-dir", default="paper")
    select.add_argument("--competition")
    select.add_argument("--language", choices=("zh", "en"))
    select.add_argument("--engine", choices=("typst", "latex"))
    select.add_argument("--title")
    select.add_argument("--team-id")
    select.add_argument("--problem-id")
    select.add_argument("--school")
    select.add_argument("--author")
    select.add_argument("--member", action="append", default=[])
    select.add_argument("--keyword", action="append", default=[])
    select.add_argument("--summary")
    select.add_argument("--year")
    select.add_argument("--edition")
    select.add_argument("--set", dest="set_value", action="append", default=[], metavar="TOKEN=VALUE")
    select.add_argument("--strict", action="store_true")
    select.add_argument("--backup", action="store_true")
    select.add_argument("--json", action="store_true")
    select.set_defaults(func=cmd_select)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, TemplateError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
