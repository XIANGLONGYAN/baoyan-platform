"""Comparable facts first; no ranking across different objectives or constraints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .io_utils import read_json
from .quality import audit_ir, fingerprint


def compare_papers(paths: list[Path]) -> dict[str, Any]:
    papers = []
    for path in paths:
        ir = read_json(path)
        audit = audit_ir(ir)
        if not audit["valid"]:
            raise ValueError(str(path) + ": " + "; ".join(audit["errors"]))
        basis = {"problem": ir.get("bibliographic", {}).get("problem_id"),
                 "targets": ir["case"]["problem_fingerprint"].get("targets", []),
                 "constraints": ir["case"]["problem_fingerprint"].get("constraints", []),
                 "data_sources": ir.get("data", {}).get("sources", [])}
        papers.append({"paper_id": ir["paper_id"], "title": ir["bibliographic"]["title"],
                       "source_ir": str(path.resolve()), "comparison_basis": basis,
                       "basis_sha256": fingerprint(basis), "assumptions": ir.get("assumptions", []),
                       "models": ir.get("models", []), "algorithms": ir.get("algorithms", []),
                       "validation": ir.get("validation", {}), "results": ir["case"].get("results", []),
                       "quality": audit["metrics"], "review_required": audit["review_required"]})
    same_basis = len(papers) > 1 and len({p["basis_sha256"] for p in papers}) == 1 and all(all(p["comparison_basis"].values()) for p in papers)
    return {"papers": papers, "textual_basis_matches": same_basis,
            "numerical_ranking_allowed": False,
            "next_checks": ["统一原始数据版本、目标、约束和单位后才比较数值。", "区分论文原始结果与复现实验。",
                            "对差异保留解释假说及证据；文本口径一致也不证明实验条件一致。"]}
