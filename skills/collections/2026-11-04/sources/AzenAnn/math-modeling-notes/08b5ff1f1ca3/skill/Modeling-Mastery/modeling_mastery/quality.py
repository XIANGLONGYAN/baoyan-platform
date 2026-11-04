"""Source checks and computed quality. Semantic review is an explicit, versioned input.

An exact quotation proves location, not that a claim follows from it. These two
checks deliberately have separate states and denominators.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Iterator

from .evidence import evidence_pages, verify_quote
from .io_utils import read_json, sha256_text, utc_now_iso
from .schema_utils import SchemaStore


def fingerprint(value: Any) -> str:
    return sha256_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def mathematical_subject(ir: dict[str, Any]) -> str:
    return fingerprint({k: ir.get(k) for k in ("problem", "assumptions", "variables", "data",
                                               "modeling_chain", "models", "algorithms", "validation", "evidence")})


def _walk(value: Any, path: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(value, dict):
        yield path, value
        for key, child in value.items():
            yield from _walk(child, path + "/" + key.replace("~", "~0").replace("/", "~1"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, path + f"/{index}")


def core_claims(ir: dict[str, Any]) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    def add(path: str, value: Any, owner: dict[str, Any]) -> None:
        if value not in (None, "", [], {}):
            claims.append({"path": path, "value": value, "claim_sha256": fingerprint(value),
                           "evidence_ids": owner.get("evidence_ids", []),
                           "provenance": owner.get("provenance", "unknown")})
    for group, field in [("models", "description"), ("algorithms", "purpose"),
                         ("assumptions", "statement"), ("variables", "meaning"),
                         ("modeling_chain", "rationale")]:
        for i, item in enumerate(ir.get(group, [])):
            if group in {"models", "algorithms"}:
                add(f"/{group}/{i}/canonical_name", item.get("canonical_name"), item)
            add(f"/{group}/{i}/{field}", item.get(field), item)
            for nested, value_field in [("equations", "latex"), ("parameters", "value"),
                                        ("workflow", "description")]:
                for j, child in enumerate(item.get(nested, [])):
                    add(f"/{group}/{i}/{nested}/{j}/{value_field}", child.get(value_field), child)
            if group == "algorithms":
                add(f"/{group}/{i}/pseudocode", item.get("pseudocode"), item)
    for i, item in enumerate(ir.get("problem", {}).get("subproblems", [])):
        for field in ("statement", "constraints", "outputs"):
            add(f"/problem/subproblems/{i}/{field}", item.get(field), item)
    for i, result in enumerate(ir.get("validation", {}).get("results", [])):
        add(f"/validation/results/{i}", result, ir["validation"])
    return claims


def _load_source(ir: dict[str, Any], markdown: str | None, page_map_path: Path | None) -> tuple[str | None, list[dict[str, Any]]]:
    source = ir.get("source", {})
    if markdown is None:
        path = Path(source.get("normalized_markdown") or "__missing__")
        if path.is_file():
            markdown = path.read_text(encoding="utf-8")
    if page_map_path is None and source.get("structure_json"):
        page_map_path = Path(source["structure_json"]).parent / "page_map.json"
    return markdown, evidence_pages(markdown, page_map_path)


def audit_ir(ir: dict[str, Any], *, markdown: str | None = None,
             page_map_path: Path | None = None) -> dict[str, Any]:
    errors = SchemaStore().errors("paper", ir)
    if errors:
        return {"valid": False, "errors": errors, "warnings": [], "claims": [],
                "evidence": [], "subproblems": [], "metrics": {}, "review_required": True}
    markdown, pages = _load_source(ir, markdown, page_map_path)
    evidence = ir.get("evidence", [])
    ids = {e["id"] for e in evidence}
    warnings: list[str] = []
    if len(ids) != len(evidence):
        errors.append("Duplicate Evidence IDs")
    # Check every nested reference, including equations, parameters and code.
    for path, item in _walk(ir):
        if path.startswith("/revision_history"):
            continue  # Historical IDs belong to historical snapshots.
        for field, values in item.items():
            if field == "evidence_ids" or field.endswith("_evidence_ids"):
                for eid in values:
                    if eid not in ids:
                        errors.append(f"{path}/{field}: unknown Evidence ID {eid}")
        for anchor in item.get("source_anchors", []):
            eid = anchor.get("evidence_id")
            if eid not in ids and eid != "UNRESOLVED":
                errors.append(f"{path}: unknown code Evidence ID {eid}")
    entity_sets = {name: {x["id"] for x in ir.get(name, [])} for name in ("models", "algorithms")}
    sub_ids = {x["id"] for x in ir["problem"]["subproblems"]}
    for name in ("models", "algorithms"):
        if len(entity_sets[name]) != len(ir.get(name, [])):
            errors.append(f"Duplicate {name} IDs")
    if len(sub_ids) != len(ir["problem"]["subproblems"]):
        errors.append("Duplicate subproblem IDs")
    for path, item in _walk(ir):
        if path.startswith("/revision_history"):
            continue
        if "target_id" in item:
            allowed = entity_sets["models"] | entity_sets["algorithms"]
            if path.startswith("/learning_notes"):
                allowed |= sub_ids
            if item.get("target_type") == "pipeline":
                allowed.add(ir["paper_id"])
            if item["target_id"] not in allowed:
                errors.append(f"{path}/target_id: unknown target {item['target_id']}")
        for field, allowed in [("model_id", entity_sets["models"]), ("subproblem_id", sub_ids)]:
            if field in item and item[field] not in allowed:
                errors.append(f"{path}/{field}: unknown target {item[field]}")
        for field, allowed in [("model_ids", entity_sets["models"]), ("algorithm_ids", entity_sets["algorithms"]),
                               ("solver_algorithm_ids", entity_sets["algorithms"])]:
            for value in item.get(field, []):
                if value not in allowed:
                    errors.append(f"{path}/{field}: unknown target {value}")
    checks = []
    for item in evidence:
        result = verify_quote(item.get("quote", ""), item.get("page"), markdown, pages)
        checks.append({"id": item["id"], **result})
        if result["status"] in {"page_mismatch", "invalid_page", "unmatched", "empty"}:
            if item.get("provenance") == "PAPER_EXPLICIT":
                errors.append(f"{item['id']}: {result['status']}")
            else:
                warnings.append(f"{item['id']}: {result['status']}")
    verified_ids = {e["id"] for e in checks if e["status"] in {"exact_page", "exact_document"}}
    claims = core_claims(ir)
    reviews = {r["path"]: r for r in ir.get("claim_reviews", [])}
    supported = anchored = 0
    for claim in claims:
        claim["anchored"] = bool(claim["evidence_ids"]) and set(claim["evidence_ids"]) <= verified_ids
        anchored += claim["anchored"]
        review = reviews.get(claim["path"], {})
        review_ids = review.get("evidence_ids", [])
        current = (review.get("claim_sha256") == claim["claim_sha256"]
                   and review.get("evidence_sha256") == fingerprint([e for e in evidence if e["id"] in review_ids]))
        claim["review_status"] = review.get("verdict", "pending") if current else "pending"
        claim["supported"] = bool(current and review.get("verdict") == "supported"
                                  and review_ids and set(review_ids) <= verified_ids)
        supported += claim["supported"]
        if review and not current:
            warnings.append(f"Stale review: {claim['path']}")
    subproblems = []
    for item in ir["problem"]["subproblems"]:
        steps = [s for s in ir.get("modeling_chain", []) if s.get("subproblem_id") == item["id"]]
        used_models = [m for m in ir.get("models", []) if m["id"] in {s["model_id"] for s in steps}]
        requirements = {"task": bool(item.get("statement")), "inputs": bool(item.get("inputs")),
                        "outputs": bool(item.get("outputs")), "constraints": bool(item.get("constraints")),
                        "model": bool(used_models), "equations": any(m.get("equations") for m in used_models),
                        "solver": any(s.get("algorithm_ids") for s in steps)}
        subproblems.append({"id": item["id"], "checks": requirements,
                            "missing": [k for k, v in requirements.items() if not v]})
    total_slots = sum(len(s["checks"]) for s in subproblems)
    completed_slots = sum(sum(s["checks"].values()) for s in subproblems)
    if not claims:
        warnings.append("No core claims extracted; this is an ingestion skeleton.")
    if markdown is None and not pages:
        warnings.append("Source unavailable: supply --markdown/--page-map to verify quotations.")
    mathematical_checks = []
    math_reviews = {(r["subproblem_id"], r["check"]): r for r in ir.get("mathematical_review", [])}
    subject = mathematical_subject(ir)
    for sub_id in sorted(sub_ids):
        for check in ("task_coverage", "units_domains", "solver_conditions", "result_validity"):
            r = math_reviews.get((sub_id, check), {})
            current = r.get("subject_sha256") == subject
            verdict = r.get("verdict", "pending") if current else "pending"
            mathematical_checks.append({"subproblem_id": sub_id, "check": check, "verdict": verdict})
    metrics = {"core_claim_count": len(claims), "anchored_claim_count": anchored,
               "supported_claim_count": supported, "evidence_count": len(evidence),
               "verified_evidence_count": len(verified_ids),
               "claim_anchor_rate": anchored / len(claims) if claims else 0.0,
               "claim_support_rate": supported / len(claims) if claims else 0.0,
               "subproblem_completeness": completed_slots / total_slots if total_slots else 0.0}
    return {"valid": not errors, "errors": list(dict.fromkeys(errors)),
            "warnings": list(dict.fromkeys(warnings)), "claims": claims, "evidence": checks,
            "subproblems": subproblems, "metrics": metrics,
            "mathematical_checks": mathematical_checks,
            "review_required": bool(errors or not claims or supported < len(claims)
                                    or any(s["missing"] for s in subproblems)
                                    or any(r.get("validation_status") != "results_reproduced" for r in ir.get("code_recipes", []))
                                    or any(s["verdict"] not in {"passed", "not_applicable"} for s in mathematical_checks))}


def assess_ir(ir: dict[str, Any], **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    updated = copy.deepcopy(ir)
    report = audit_ir(updated, **kwargs)
    metrics = report["metrics"]
    if metrics:
        q = updated["quality"]
        q["evidence_coverage"] = metrics["claim_support_rate"]
        q["completeness"] = metrics["subproblem_completeness"]
        q["review_required"] = report["review_required"]
        q["metrics"] = metrics
        q["assessment_version"] = "0.3.0"
        previous_warnings = [w for w in q.get("warnings", []) if not w.startswith("[audit] ")]
        q["warnings"] = list(dict.fromkeys([*previous_warnings, *("[audit] " + w for w in report["warnings"] + report["errors"])]))
        q["status"] = "invalid" if not report["valid"] else ("review_required" if report["review_required"] else "reviewed")
    report["assessed_at"] = utc_now_iso()
    return updated, report


def review_packet(ir: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    report = audit_ir(ir, **kwargs)
    questions = ["目标与约束是否覆盖原题要求？", "变量单位、定义域、公式边界是否一致？",
                 "算法使用前提、停止条件与可行解检查是否充分？", "结果是否支持论文的最优性或有效性结论？"]
    return {"paper_id": ir["paper_id"], "base_ir_sha256": fingerprint(ir),
            "reviewer": "", "reason": "", "changes": {},
            "claims_to_review": report["claims"], "mathematical_questions": questions,
            "mathematical_subject_sha256": mathematical_subject(ir),
            "instructions": "将核验后的字段放入 changes；语义结论写入 changes.claim_reviews。空白不代表通过。",
            "audit": report}
