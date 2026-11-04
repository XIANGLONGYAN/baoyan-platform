from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .checkpoints import Checkpoints, pipeline_signature, resource_hash, settings_hash
from .quality import assess_ir, fingerprint
from .codegen import reproduce_code
from .config import Settings
from .document import parse_document
from .indexer import build_index
from .io_utils import read_json, sha256_file, utc_now_iso, write_json
from .ir_builder import build_paper_ir
from .llm import create_llm
from .normalizer import ReferenceCatalog, normalize_ir
from .schema_utils import SchemaStore
from .vault import write_obsidian_vault

LOGGER = logging.getLogger(__name__)


def run_pipeline(
    input_path: Path,
    workspace: Path,
    *,
    vault_path: Path | None = None,
    settings: Settings | None = None,
    backend: str | None = None,
    provider: str | None = None,
    reproduce: bool = False,
    max_code_targets: int = 8,
    run_tests: bool = True,
    check_octave: bool = False,
    project_root: Path | None = None,
    obsidian_root: Path | None = None,
    paper_title_hint: str | None = None,
    mode: str = "study",
    resume: bool = True,
) -> dict[str, Any]:
    settings = settings or Settings.from_env()
    workspace = workspace.expanduser().resolve()
    parsed_dir = workspace / "parsed"
    ir_dir = workspace / "ir"
    code_dir = workspace / "code"
    reports_dir = workspace / "reports"
    for directory in [parsed_dir, ir_dir, code_dir, reports_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "started_at": utc_now_iso(),
        "input": str(input_path.expanduser().resolve()),
        "workspace": str(workspace),
        "stages": {},
        "warnings": [],
    }

    if mode not in {"ingest", "study", "reproduce"}:
        raise ValueError("mode must be ingest, study, or reproduce")
    reproduce = reproduce or mode == "reproduce"
    report_path = reports_dir / "pipeline_report.json"
    checkpoints = Checkpoints(reports_dir / "checkpoints.json", resume=resume)
    selected_vault = vault_path or settings.vault_path
    signature_options = dict(provider=provider, backend=backend, reproduce=reproduce,
                             max_code_targets=max_code_targets, run_tests=run_tests,
                             check_octave=check_octave, vault_path=selected_vault,
                             project_root=project_root, obsidian_root=obsidian_root,
                             paper_title_hint=paper_title_hint, mode=mode)
    report["run_fingerprint"] = pipeline_signature(input_path, settings, **signature_options)
    report["status"] = "running"
    write_json(report_path, report)
    try:
        canonical = ir_dir / "paper_ir.json"
        if canonical.exists() and read_json(canonical).get("revision_history"):
            raise ValueError("Canonical IR has curation history. Use revise/distill or a new workspace.")
        parse_sig = fingerprint([str(input_path.resolve()), sha256_file(input_path),
                                 backend or settings.pdf_backend, settings.mineru_backend, paper_title_hint,
                                 resource_hash(("document.py",))])
        parsed = checkpoints.run(
            "01_paper_ingest", parse_sig,
            lambda: parse_document(input_path, parsed_dir, backend=backend or settings.pdf_backend,
                                   mineru_backend=settings.mineru_backend, title_hint=paper_title_hint).as_dict(),
            lambda: list(parsed_dir.rglob("*")))
        report["stages"]["01_paper_ingest"] = parsed
        report["warnings"].extend(parsed["warnings"])
        if mode == "ingest":
            report.update(status="complete", completion={"ingestion": "complete", "analysis": "not_requested"},
                          finished_at=utc_now_iso(), reused_stages=checkpoints.reused)
            write_json(report_path, report)
            return report
        llm = create_llm(settings, provider)
        analysis_sig = fingerprint([parse_sig, settings_hash(settings, provider, phase="analysis"),
                                    resource_hash(("schemas", "references", "prompts.py", "ir_builder.py", "evidence.py"))])
        def analyze_stage():
            _, result = build_paper_ir(Path(parsed["normalized_markdown"]),
                                      structure_path=Path(parsed["structure_json"]),
                                      page_map_path=Path(parsed["page_map_json"]), output_dir=ir_dir,
                                      llm=llm, catalog=ReferenceCatalog(project_root / "references" if project_root else None))
            return result
        build_report = checkpoints.run("02_04_analysis", analysis_sig, analyze_stage,
                                       lambda: [ir_dir / "paper_ir.raw.json", ir_dir / "build_ir_report.json"])
        report["stages"]["02_04_analysis"] = build_report
        normalized_ir, normalization_report = normalize_ir(read_json(ir_dir / "paper_ir.raw.json"),
                                                           ReferenceCatalog(project_root / "references" if project_root else None))
        normalized_ir, quality_report = assess_ir(normalized_ir, page_map_path=Path(parsed["page_map_json"]))
        write_json(ir_dir / "quality_report.json", quality_report)
        write_json(ir_dir / "normalization_report.json", normalization_report)
        write_json(ir_dir / "paper_ir.normalized.json", normalized_ir)
        report["stages"]["normalization"] = normalization_report
        report["stages"]["quality"] = quality_report
        if not quality_report["valid"]:
            raise ValueError("Evidence/IR gate failed: " + "; ".join(quality_report["errors"]))
        final_ir = normalized_ir
        if reproduce:
            code_sig = fingerprint([fingerprint(normalized_ir), settings_hash(settings, provider), max_code_targets,
                                    run_tests, check_octave, settings.code_timeout, settings.code_memory_mb,
                                    resource_hash(("codegen.py", "reproduction.py", "runner.py", "code_validation.py"))])
            def code_stage():
                coded, result = reproduce_code(normalized_ir, code_dir, llm=llm, max_targets=max_code_targets,
                                               timeout=settings.code_timeout, memory_mb=settings.code_memory_mb,
                                               run_tests=run_tests, check_octave=check_octave)
                SchemaStore().validate("paper", coded)
                write_json(ir_dir / "paper_ir.with_code.json", coded)
                write_json(code_dir / "code_reproduction_report.json", result)
                return result
            code_report = checkpoints.run("05_code_reproducer", code_sig, code_stage,
                                          lambda: [ir_dir / "paper_ir.with_code.json", *code_dir.rglob("*")])
            final_ir = read_json(ir_dir / "paper_ir.with_code.json")
            report["stages"]["05_code_reproducer"] = code_report
        else:
            report["stages"]["05_code_reproducer"] = {"skipped": True}
        final_ir_path = ir_dir / "paper_ir.json"
        write_json(final_ir_path, final_ir)
        report["paper_ir"] = str(final_ir_path)
        report["paper_ir_sha256"] = fingerprint(final_ir)
        if selected_vault:
            report["stages"]["06_07_vault"] = write_obsidian_vault(final_ir, selected_vault,
                                                                   project_root=project_root, obsidian_root=obsidian_root)
            report["stages"]["index"] = build_index(selected_vault)
        else:
            report["stages"]["06_07_vault"] = {"skipped": True, "reason": "No vault path supplied"}
        report["completion"] = {"ingestion": "complete", "analysis": final_ir["quality"].get("status", "review_required"),
                                "knowledge_written": bool(selected_vault),
                                "paper_results": final_ir["quality"]["code_reproducibility"]}
        report["status"] = "complete"
    except Exception as exc:
        report.update(status="failed", error_type=type(exc).__name__, error=str(exc))
        write_json(report_path, report)
        raise
    report["finished_at"] = utc_now_iso()
    report["reused_stages"] = checkpoints.reused
    write_json(report_path, report)
    return report



def rerun_vault_from_ir(
    ir_path: Path,
    vault_path: Path,
    *,
    project_root: Path | None = None,
    obsidian_root: Path | None = None,
) -> dict[str, Any]:
    ir = read_json(ir_path)
    report = write_obsidian_vault(
        ir,
        vault_path,
        project_root=project_root,
        obsidian_root=obsidian_root,
    )
    report["index"] = build_index(vault_path)
    return report
