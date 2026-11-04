"""Apply explicit, optimistic-concurrency-checked curation to the canonical IR."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .io_utils import read_json, utc_now_iso, write_json
from .normalizer import normalize_ir
from .quality import assess_ir, fingerprint
from .schema_utils import SchemaStore

EDITABLE = {"bibliographic", "problem", "evidence", "assumptions", "variables", "data",
            "modeling_chain", "models", "algorithms", "validation", "limitations", "innovations",
            "case", "claim_reviews", "mathematical_review", "learning_notes", "reproduction_targets"}


def apply_revision(ir: dict[str, Any], patch: dict[str, Any], *,
                   markdown: str | None = None, page_map_path: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    if patch.get("paper_id") != ir["paper_id"]:
        raise ValueError("Revision paper_id does not match")
    if patch.get("base_ir_sha256") != fingerprint(ir):
        raise ValueError("Stale revision: regenerate the review packet against the current IR")
    if not str(patch.get("reviewer", "")).strip() or not str(patch.get("reason", "")).strip():
        raise ValueError("Revision requires reviewer and reason; do not claim human review for agent edits")
    changes = patch.get("changes")
    if not isinstance(changes, dict) or not changes:
        raise ValueError("Revision changes must be a nonempty object of replacement sections")
    if set(changes) - EDITABLE:
        raise ValueError("Cannot revise protected fields: " + ", ".join(sorted(set(changes) - EDITABLE)))
    updated = copy.deepcopy(ir)
    updated.update(copy.deepcopy(changes))
    # Validate before normalization so incorrect types cannot be silently coerced away.
    SchemaStore().validate("paper", updated)
    updated, normalization = normalize_ir(updated)
    if set(changes) & {"models", "algorithms", "evidence", "data", "reproduction_targets"}:
        for recipe in updated.get("code_recipes", []):
            recipe["validation_status"] = "manual_review_required"
            recipe["reproduction_results"] = []
        updated["quality"]["code_reproducibility"] = 0.0
        updated["quality"]["reproduction_metrics"] = {}
    updated, audit = assess_ir(updated, markdown=markdown, page_map_path=page_map_path)
    if not audit["valid"]:
        raise ValueError("Revision rejected: " + "; ".join(audit["errors"]))
    record = {"revision_id": fingerprint(patch), "base_ir_sha256": fingerprint(ir),
              "reviewer": patch["reviewer"], "reason": patch["reason"], "applied_at": utc_now_iso(),
              "changed_sections": sorted(changes),
              "before": {k: ir.get(k) for k in changes}, "after": changes}
    updated.setdefault("revision_history", []).append(record)
    SchemaStore().validate("paper", updated)
    return updated, {"revision": record, "normalization": normalization, "quality": audit}


def revise_file(ir_path: Path, patch_path: Path, output: Path, *,
                markdown_path: Path | None = None, page_map_path: Path | None = None,
                vault_path: Path | None = None, obsidian_root: Path | None = None) -> dict[str, Any]:
    ir, patch = read_json(ir_path), read_json(patch_path)
    markdown = markdown_path.read_text(encoding="utf-8") if markdown_path else None
    updated, report = apply_revision(ir, patch, markdown=markdown, page_map_path=page_map_path)
    output = output.expanduser().resolve()
    # Immutable base snapshot first; never silently overwrite a historical revision.
    snapshot = output.parent / "revisions" / (fingerprint(ir) + ".json")
    if not snapshot.exists():
        write_json(snapshot, ir)
    write_json(output, updated)
    report["output"] = str(output)
    report["snapshot"] = str(snapshot)
    report_path = output.with_suffix(".revision-report.json")
    write_json(report_path, report)
    if vault_path:
        from .pipeline import rerun_vault_from_ir
        try:
            report["vault"] = rerun_vault_from_ir(output, vault_path, obsidian_root=obsidian_root)
        except Exception as exc:
            report["vault_error"] = str(exc)
            write_json(report_path, report)
            raise
    write_json(report_path, report)
    return report
