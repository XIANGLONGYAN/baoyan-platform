#!/usr/bin/env python3
"""Compile a project paper with Typst or two-pass XeLaTeX."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _common import append_command, load_json, load_manifest, sha256_file


class CompileError(ValueError):
    """Invalid compile request or failed compiler run."""

    def __init__(self, message: str, exit_code: int = 2):
        super().__init__(message)
        self.exit_code = exit_code


SOURCE_SUFFIXES = {
    ".bib", ".bst", ".cls", ".csv", ".jpeg", ".jpg", ".json", ".pdf",
    ".png", ".sty", ".svg", ".tex", ".tsv", ".typ", ".yaml", ".yml",
}
CONTROL_PATHS = {
    "run-manifest.json",
    "plan.md",
    "todo.md",
    "paper/template-selection.json",
}


def resolve_inside(root: Path, raw: str, label: str) -> Path:
    if not isinstance(raw, str) or not raw:
        raise CompileError(f"{label} must be a non-empty project-relative path")
    if "\\" in raw or any(part in {"", ".", ".."} for part in raw.split("/")):
        raise CompileError(f"{label} must be normalized and project-relative: {raw!r}")
    relative = Path(raw)
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise CompileError(f"{label} must be normalized and project-relative: {raw!r}")
    path = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise CompileError(f"{label} uses a symbolic link: {current}")
    resolved = path.resolve(strict=False)
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise CompileError(f"{label} escapes the project: {raw}") from exc
    return path


def relative_name(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def infer_engine_and_entry(project: Path, requested_engine: str, requested_entry: str | None) -> tuple[str, Path]:
    paper = resolve_inside(project, "paper", "paper directory")
    selection = resolve_inside(project, "paper/template-selection.json", "template selection")
    metadata: dict[str, Any] = {}
    if selection.is_file():
        payload = load_json(selection)
        if isinstance(payload, dict):
            metadata = payload
    manifest_engine: str | None = None
    manifest = resolve_inside(project, "run-manifest.json", "run manifest")
    if manifest.is_file():
        profile = load_manifest(project).get("profile", {})
        if not isinstance(profile, dict):
            raise CompileError("run-manifest.json profile must be an object")
        manifest_engine = profile.get("engine")
    engine = requested_engine
    if engine == "auto":
        engine = str(metadata.get("engine") or manifest_engine or "auto")

    if requested_entry:
        entry = resolve_inside(project, requested_entry, "entry")
    elif metadata.get("entrypoint"):
        entry = resolve_inside(project, f"paper/{metadata['entrypoint']}", "entry")
    else:
        candidates = sorted(paper.glob("main.typ")) + sorted(paper.glob("main.tex"))
        if len(candidates) != 1:
            raise CompileError("cannot infer one paper entrypoint; pass --entry")
        entry = candidates[0]
    if not entry.is_file():
        raise CompileError(f"paper entrypoint not found: {entry}")
    suffix_engine = "typst" if entry.suffix.lower() == ".typ" else "latex" if entry.suffix.lower() == ".tex" else None
    if suffix_engine is None:
        raise CompileError("entrypoint must end in .typ or .tex")
    if engine == "auto":
        engine = suffix_engine
    if engine != suffix_engine:
        raise CompileError(f"engine {engine} does not match entrypoint {entry.name}")
    return engine, entry


def run_command(command: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
            env={**os.environ, "SOURCE_DATE_EPOCH": os.environ.get("SOURCE_DATE_EPOCH", "0")},
        )
    except subprocess.TimeoutExpired as exc:
        def decoded(value: str | bytes | None) -> str:
            if isinstance(value, bytes):
                return value.decode("utf-8", errors="replace")
            return value or ""

        stdout = decoded(exc.stdout)
        stderr = decoded(exc.stderr)
        output = stdout
        if stderr and stderr != stdout:
            output += ("\n" if output else "") + stderr
        return 124, output + f"\nTIMEOUT after {timeout}s\n"
    return completed.returncode, completed.stdout or ""


def compile_to(engine: str, entry: Path, output: Path, timeout: int) -> tuple[list[dict[str, Any]], str]:
    compiler = "typst" if engine == "typst" else "xelatex"
    executable = shutil.which(compiler)
    if not executable:
        raise CompileError(f"required compiler is missing: {compiler}")
    logs: list[str] = []
    runs: list[dict[str, Any]] = []

    def sanitize(value: str) -> str:
        value = value.replace(str(output.parent), "<temporary-output-dir>")
        # XeLaTeX wraps long paths before the full temporary directory string,
        # so normalize the random component independently as well.
        return re.sub(r"\.mma-compile-[A-Za-z0-9_-]+", "<temporary-output-dir>", value)

    if engine == "typst":
        command = [executable, "compile", "--root", str(entry.parent), entry.name, str(output)]
        code, log = run_command(command, entry.parent, timeout)
        runs.append({"pass": 1, "program": "typst", "exit_code": code})
        logs.append(f"$ typst compile --root . {entry.name} <temporary-output>\n{sanitize(log)}")
        if code:
            raise CompileError("Typst compilation failed\n" + log[-4000:], code if code == 124 else 2)
    else:
        for pass_number in (1, 2):
            command = [
                executable,
                "-interaction=nonstopmode",
                "-halt-on-error",
                "-file-line-error",
                f"-output-directory={output.parent}",
                entry.name,
            ]
            code, log = run_command(command, entry.parent, timeout)
            runs.append({"pass": pass_number, "program": "xelatex", "exit_code": code})
            logs.append(
                f"$ xelatex <options> {entry.name}  # pass {pass_number}\n{sanitize(log)}"
            )
            if code:
                raise CompileError(
                    f"XeLaTeX pass {pass_number} failed\n" + log[-4000:],
                    code if code == 124 else 2,
                )
        generated = output.parent / f"{entry.stem}.pdf"
        if generated != output:
            if not generated.is_file():
                raise CompileError(f"XeLaTeX reported success but did not create {generated.name}")
            os.replace(generated, output)
        ghostscript = shutil.which("gs")
        if not ghostscript:
            raise CompileError(
                "required LaTeX PDF canonicalizer is missing: gs (Ghostscript)"
            )
        canonical = output.with_name(f".{output.name}.canonical.pdf")
        command = [
            ghostscript,
            "-q",
            "-dBATCH",
            "-dNOPAUSE",
            "-dSAFER",
            "-dOmitInfoDate=true",
            "-dOmitID=true",
            "-dOmitXMP=true",
            "-dAutoRotatePages=/None",
            "-sDEVICE=pdfwrite",
            "-dCompatibilityLevel=1.5",
            f"-sOutputFile={canonical}",
            "-f",
            str(output),
            "-c",
            "[ /Creator (Math Model Agent Plus) /DOCINFO pdfmark",
        ]
        code, log = run_command(command, entry.parent, timeout)
        logs.append(f"$ gs <deterministic-pdf-options> <xelatex-output>\n{sanitize(log)}")
        if code:
            canonical.unlink(missing_ok=True)
            raise CompileError(
                "Ghostscript PDF canonicalization failed\n" + log[-4000:],
                code if code == 124 else 2,
            )
        if not canonical.is_file() or canonical.stat().st_size < 1000:
            canonical.unlink(missing_ok=True)
            raise CompileError("Ghostscript did not create a non-empty canonical PDF")
        os.replace(canonical, output)
    if not output.is_file() or output.stat().st_size < 1000:
        raise CompileError("compiler did not create a non-empty PDF")
    return runs, "\n\n".join(logs)


def pdf_metadata(pdf: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"size": pdf.stat().st_size, "sha256": sha256_file(pdf)}
    executable = shutil.which("pdfinfo")
    if not executable:
        result["pdfinfo"] = "not_checked"
        return result
    code, output = run_command([executable, str(pdf)], pdf.parent, 60)
    if code:
        raise CompileError("pdfinfo could not read the compiled PDF", 124 if code == 124 else 2)
    pages = re.search(r"^Pages:\s+(\d+)", output, re.MULTILINE)
    if not pages or int(pages.group(1)) < 1:
        raise CompileError("compiled PDF has no pages")
    result["pages"] = int(pages.group(1))
    result["pdfinfo"] = "pass"
    return result


def backup_path(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    serial = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}.{serial}")
        serial += 1
    return candidate


def render_pages(pdf: Path, render_dir: Path) -> list[str]:
    executable = shutil.which("pdftoppm")
    if not executable:
        raise CompileError("pdftoppm is required for --render-dir")
    render_dir.mkdir(parents=True, exist_ok=True)
    prefix = render_dir / "page"
    code, output = run_command([executable, "-png", "-r", "144", str(pdf), str(prefix)], pdf.parent, 300)
    if code:
        raise CompileError("PDF rendering failed\n" + output[-3000:], 124 if code == 124 else 2)
    pages = sorted(render_dir.glob("page-*.png"))
    if not pages or any(path.stat().st_size == 0 for path in pages):
        raise CompileError("PDF rendering created no usable page images")
    return [path.name for path in pages]


def referenced_project_files(project: Path, entry: Path) -> set[Path]:
    project = project.resolve()
    entry = entry.resolve()
    protected = {entry}
    text_sources = [
        path for path in entry.parent.rglob("*")
        if path.is_file() and path.suffix.lower() in {".typ", ".tex", ".bib", ".cls", ".sty", ".bst"}
    ]
    for source in text_sources:
        if source.is_symlink():
            raise CompileError(f"paper source is a symbolic link: {source}")
        try:
            source.resolve().relative_to(project)
        except ValueError as exc:
            raise CompileError(f"paper source escapes the project: {source}") from exc
    protected.update(text_sources)
    for source in text_sources:
        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        tokens = re.findall(r'["{]([^"{}\n]+\.[A-Za-z0-9]{1,8})["}]', text)
        for token in tokens:
            for base in (source.parent, entry.parent, project):
                candidate = (base / token).resolve(strict=False)
                try:
                    candidate.relative_to(project)
                except ValueError:
                    continue
                if candidate.is_file() and candidate.suffix.lower() in SOURCE_SUFFIXES:
                    protected.add(candidate)
                    break
    return {path.resolve() for path in protected}


def manifest_protected_paths(project: Path) -> set[Path]:
    project = project.resolve()
    protected = {resolve_inside(project, item, "control path").resolve() for item in CONTROL_PATHS}
    manifest_path = project / "run-manifest.json"
    if not manifest_path.is_file():
        return protected
    manifest = load_manifest(project)
    inputs = manifest.get("inputs", [])
    if not isinstance(inputs, list):
        raise CompileError("run-manifest.json inputs must be an array")
    for index, item in enumerate(inputs):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise CompileError(f"manifest input {index} must contain a string path")
        protected.add(resolve_inside(project, item["path"], "manifest input").resolve())
    phases = manifest.get("phases", {})
    if not isinstance(phases, dict):
        raise CompileError("run-manifest.json phases must be an object")
    for record in phases.values():
        if not isinstance(record, dict) or record.get("status") != "approved":
            continue
        approval = record.get("approval") if isinstance(record.get("approval"), dict) else {}
        snapshots = approval.get("artifacts") or record.get("artifact_snapshots") or []
        if not isinstance(snapshots, list):
            raise CompileError("approved artifact snapshots must be an array")
        for index, snapshot in enumerate(snapshots):
            if not isinstance(snapshot, dict) or not isinstance(snapshot.get("path"), str):
                raise CompileError(f"approved artifact snapshot {index} must contain a string path")
            protected.add(resolve_inside(project, snapshot["path"], "approved artifact").resolve())
        artifacts = record.get("artifacts", [])
        if not isinstance(artifacts, list) or any(not isinstance(item, str) for item in artifacts):
            raise CompileError("approved phase artifacts must be an array of paths")
        protected.update(
            resolve_inside(project, item, "approved artifact").resolve() for item in artifacts
        )
    return protected


def reject_protected_targets(
    project: Path,
    entry: Path,
    output: Path,
    log_path: Path,
    render_dir: Path | None,
    write_output: bool,
) -> None:
    project = project.resolve()
    entry = entry.resolve()
    output = output.resolve(strict=False)
    log_path = log_path.resolve(strict=False)
    render_dir = render_dir.resolve(strict=False) if render_dir is not None else None
    resolved = {"entry": entry.resolve(), "output": output.resolve(), "log": log_path.resolve()}
    if len(set(resolved.values())) != len(resolved):
        raise CompileError("entry, output, and log paths must be distinct")
    if output.suffix.lower() != ".pdf":
        raise CompileError("output must end in .pdf")
    if log_path.suffix.lower() != ".log":
        raise CompileError("log must end in .log")
    for label, path in (("output", output), ("log", log_path)):
        if path.exists() and not path.is_file():
            raise CompileError(f"{label} target is not a regular file: {relative_name(path, project)}")
    protected = manifest_protected_paths(project) | referenced_project_files(project, entry)
    inputs_root = resolve_inside(project, "inputs", "inputs directory").resolve()
    writable_files = [("log", log_path)]
    if write_output:
        writable_files.append(("output", output))
    for label, path in writable_files:
        candidate = path.resolve()
        aliases_protected = candidate in protected or (
            path.exists()
            and any(item.exists() and os.path.samefile(path, item) for item in protected)
        )
        if aliases_protected:
            raise CompileError(f"{label} targets a source, control file, input, or approved artifact: {relative_name(path, project)}")
        if candidate == inputs_root or inputs_root in candidate.parents:
            raise CompileError(f"{label} cannot be written under inputs/: {relative_name(path, project)}")
    if render_dir is None:
        return
    render = render_dir.resolve()
    if render_dir.exists() and not render_dir.is_dir():
        raise CompileError(f"render target is not a directory: {relative_name(render_dir, project)}")
    if render == project or any(render == path or render in path.parents for path in resolved.values()):
        raise CompileError("render directory must be distinct from and must not contain entry/output/log")
    if render == inputs_root or inputs_root in render.parents:
        raise CompileError("render directory cannot be written under inputs/")
    overlaps = [path for path in protected if path == render or render in path.parents]
    if overlaps:
        raise CompileError("render directory contains a source, control file, input, or approved artifact")


def file_disposition(staged: Path, target: Path, replace: bool, backup: bool) -> str:
    if target.exists() and not target.is_file():
        raise CompileError(f"output target is not a regular file: {target}")
    if target.is_file() and sha256_file(target) == sha256_file(staged):
        return "unchanged"
    if target.exists() and not replace and not backup:
        raise CompileError(f"refusing to overwrite differing output: {target}; use --replace or --backup")
    return "written"


def merged_render_tree(staged_pages: Path, target: Path, workspace: Path, replace: bool) -> Path:
    if target.exists() and not target.is_dir():
        raise CompileError(f"render target is not a directory: {target}")
    if target.exists() and any(target.iterdir()) and not replace:
        raise CompileError(f"render directory is not empty: {target}; use --replace-render")
    merged = workspace / "render-commit"
    if target.exists():
        if any(path.is_symlink() for path in target.rglob("*")):
            raise CompileError(f"render directory contains a symbolic link: {target}")
        shutil.copytree(target, merged)
        for path in merged.glob("page-*.png"):
            path.unlink()
    else:
        merged.mkdir()
    for page in staged_pages.glob("page-*.png"):
        shutil.copy2(page, merged / page.name)
    return merged


def commit_transaction(
    workspace: Path,
    files: list[tuple[Path, Path]],
    directories: list[tuple[Path, Path]],
) -> None:
    rollback = workspace / "rollback"
    rollback.mkdir()
    committed: list[tuple[Path, Path | None, bool]] = []
    try:
        for index, (staged, target) in enumerate([*files, *directories]):
            target.parent.mkdir(parents=True, exist_ok=True)
            previous: Path | None = None
            if target.exists():
                previous = rollback / f"{index}-{target.name}"
                os.replace(target, previous)
            is_directory = staged.is_dir()
            try:
                os.replace(staged, target)
            except BaseException:
                if previous is not None and previous.exists():
                    os.replace(previous, target)
                raise
            committed.append((target, previous, is_directory))
    except BaseException:
        for target, previous, is_directory in reversed(committed):
            if target.exists():
                shutil.rmtree(target) if is_directory else target.unlink()
            if previous is not None and previous.exists():
                os.replace(previous, target)
        raise


def make_backup(path: Path) -> Path:
    destination = backup_path(path)
    if destination.is_symlink():
        raise CompileError(f"backup target is a symbolic link: {destination}")
    shutil.copy2(path, destination)
    return destination


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("--engine", choices=("auto", "typst", "latex"), default="auto")
    parser.add_argument("--entry", help="project-relative paper entrypoint")
    parser.add_argument("--output", default="paper/submission.pdf", help="project-relative stable PDF")
    parser.add_argument("--log", default="reports/compile-paper.log", help="project-relative compile log")
    parser.add_argument("--timeout", type=int, default=300)
    replacement = parser.add_mutually_exclusive_group()
    replacement.add_argument("--replace", action="store_true", help="explicitly replace differing PDF/log outputs")
    replacement.add_argument("--backup", action="store_true", help="back up differing PDF/log outputs before replacement")
    parser.add_argument("--render-dir", help="project-relative directory for page PNGs")
    parser.add_argument("--replace-render", action="store_true")
    parser.add_argument("--check-only", action="store_true", help="compile in temporary storage without changing submission.pdf")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    command_for_manifest = ["compile_paper.py", *(argv if argv is not None else sys.argv[1:])]
    project: Path | None = None
    exit_code = 2
    artifacts: list[str] = []
    try:
        project = args.project.expanduser().resolve()
        if not project.is_dir():
            raise CompileError(f"project directory not found: {project}")
        if args.timeout < 1:
            raise CompileError("--timeout must be positive")
        engine, entry = infer_engine_and_entry(project, args.engine, args.entry)
        target = resolve_inside(project, args.output, "output")
        log_path = resolve_inside(project, args.log, "log")
        render_dir = resolve_inside(project, args.render_dir, "render-dir") if args.render_dir else None
        reject_protected_targets(
            project, entry, target, log_path, render_dir, write_output=not args.check_only
        )
        with tempfile.TemporaryDirectory(prefix=".mma-compile-", dir=project) as raw_temp:
            temporary_dir = Path(raw_temp)
            temporary_pdf = temporary_dir / ("main.pdf" if engine == "typst" else f"{entry.stem}.pdf")
            runs, log = compile_to(engine, entry, temporary_pdf, args.timeout)
            metadata = pdf_metadata(temporary_pdf)
            staged_log = temporary_dir / "compile-paper.log"
            staged_log.write_text(log, encoding="utf-8", newline="\n")
            log_disposition = file_disposition(staged_log, log_path, args.replace, args.backup)

            rendered: list[str] = []
            render_commit: Path | None = None
            if render_dir is not None:
                staged_render = temporary_dir / "rendered-pages"
                rendered = render_pages(temporary_pdf, staged_render)
                render_commit = merged_render_tree(
                    staged_render, render_dir, temporary_dir, args.replace_render
                )

            if args.check_only:
                disposition, saved = "checked", None
                file_commits: list[tuple[Path, Path]] = []
            else:
                disposition = file_disposition(temporary_pdf, target, args.replace, args.backup)
                saved = make_backup(target) if args.backup and disposition == "written" and target.exists() else None
                file_commits = [] if disposition == "unchanged" else [(temporary_pdf, target)]
            if args.backup and log_disposition == "written" and log_path.exists():
                make_backup(log_path)
            if log_disposition == "written":
                file_commits.append((staged_log, log_path))
            directory_commits = (
                [(render_commit, render_dir)]
                if render_commit is not None and render_dir is not None
                else []
            )
            commit_transaction(temporary_dir, file_commits, directory_commits)

            if not args.check_only:
                artifacts.append(relative_name(target, project))
            artifacts.append(relative_name(log_path, project))
            if render_dir is not None:
                artifacts.extend(f"{relative_name(render_dir, project)}/{name}" for name in rendered)
            result = {
                "ok": True,
                "engine": engine,
                "entrypoint": entry.relative_to(project).as_posix(),
                "output": None if args.check_only else target.relative_to(project).as_posix(),
                "disposition": disposition,
                "backup": saved.relative_to(project).as_posix() if saved else None,
                "log_disposition": log_disposition,
                "runs": runs,
                "pdf": metadata,
                "rendered_pages": rendered,
                "visual_qa": "not_checked",
            }
        exit_code = 0
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else f"{engine} compile {disposition}: {entry.name}")
        return 0
    except CompileError as exc:
        exit_code = exc.exit_code
        print(f"error: {exc}", file=sys.stderr)
        return exit_code
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exit_code
    finally:
        if project is not None:
            try:
                append_command(project, command_for_manifest, exit_code, artifacts, project, "writing")
            except (OSError, ValueError, KeyError, TypeError):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
