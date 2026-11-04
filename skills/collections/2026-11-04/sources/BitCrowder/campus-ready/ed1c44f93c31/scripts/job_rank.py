#!/usr/bin/env python3
"""Deterministic, evidence-aware ranking for cached public job records."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import re
from typing import Any

if __package__:
    from .opportunity_schema import validate_job
    from .workspace_state import _atomic_write_json, locate_workspace
else:
    from opportunity_schema import validate_job
    from workspace_state import _atomic_write_json, locate_workspace


SCORING_RULE_VERSION = 1
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}
RECOMMENDATION_ORDER = {
    "优先投递": 0,
    "值得准备": 1,
    "谨慎考虑": 2,
    "不建议投递": 3,
    "硬门槛不符合": 4,
}


def _load_envelope(path: Path, collection: str) -> list[object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {path.name}: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"schema_version", collection}
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != 1
        or not isinstance(payload.get(collection), list)
    ):
        raise ValueError(f"{path.name} envelope is invalid")
    return payload[collection]


def _preferences(workspace: Path) -> dict[str, Any]:
    path = workspace / "candidate/preferences.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"preferences cannot be read: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"schema_version", "preferences"}
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("preferences"), dict)
    ):
        raise ValueError("preferences envelope is invalid")
    return payload["preferences"]


def _active_claims(workspace: Path) -> list[dict[str, Any]]:
    claims = _load_envelope(workspace / "candidate/claims.json", "claims")
    events = _load_envelope(workspace / "candidate/retracted-claims.json", "claims")
    retracted: set[str] = set()
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str):
            continue
        if event.get("status") == "retracted":
            retracted.add(event["id"])
        elif event.get("status") == "restored":
            retracted.discard(event["id"])
    return [
        claim for claim in claims
        if isinstance(claim, dict)
        and claim.get("status") == "confirmed"
        and isinstance(claim.get("id"), str)
        and claim["id"] not in retracted
        and isinstance(claim.get("evidence_refs"), list)
        and bool(claim["evidence_refs"])
    ]


def _normalized_type(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    lowered = value.casefold()
    if "intern" in lowered or "实习" in lowered:
        return "internship"
    if "full" in lowered or "全职" in lowered:
        return "fulltime"
    return lowered.strip()


def _job_text(job: dict[str, Any]) -> str:
    values = [job["title"], *job["requirements"], *job["responsibilities"]]
    return " ".join(values).casefold()


def _contains_any(text: str, values: object) -> bool:
    return isinstance(values, list) and any(
        isinstance(value, str) and value.strip() and value.casefold() in text
        for value in values
    )


def _duration(job: dict[str, Any]) -> int | None:
    match = re.search(r"(?:实习\s*)?(\d+)\s*个?月", _job_text(job))
    return int(match.group(1)) if match else None


def _arrival(job: dict[str, Any]) -> date | None:
    match = re.search(r"(20\d{2})[-年](\d{1,2})[-月](\d{1,2})?", _job_text(job))
    if not match:
        return None
    day = int(match.group(3) or 1)
    try:
        return date(int(match.group(1)), int(match.group(2)), day)
    except ValueError:
        return None


def _candidate_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _gates(job: dict[str, Any], preferences: dict[str, Any]) -> dict[str, str]:
    graduation = preferences.get("graduation_year")
    window = job.get("graduation_window")
    if not isinstance(graduation, str) or not isinstance(window, str):
        graduation_gate = "unknown"
    else:
        graduation_gate = "pass" if graduation in window else "fail"

    candidate_types = preferences.get("job_types")
    job_type = _normalized_type(job.get("employment_type"))
    normalized_types = {
        value for item in candidate_types
        if (value := _normalized_type(item)) is not None
    } if isinstance(candidate_types, list) else set()
    if not normalized_types or job_type is None:
        type_gate = "unknown"
    else:
        type_gate = "pass" if job_type in normalized_types else "fail"

    required_months = _duration(job)
    candidate_months = preferences.get("internship_months")
    if required_months is None or type(candidate_months) is not int:
        duration_gate = "unknown"
    else:
        duration_gate = "pass" if candidate_months >= required_months else "fail"

    required_arrival = _arrival(job)
    available = _candidate_date(preferences.get("available_from"))
    if required_arrival is None or available is None:
        arrival_gate = "unknown"
    else:
        arrival_gate = "pass" if available <= required_arrival else "fail"

    preferred_locations = preferences.get("locations")
    if not isinstance(preferred_locations, list) or not preferred_locations or not job["locations"]:
        location_gate = "unknown"
    else:
        preferred = {str(value).casefold() for value in preferred_locations}
        actual = {str(value).casefold() for value in job["locations"]}
        location_gate = "pass" if preferred & actual else "fail"
    return {
        "graduation_year": graduation_gate,
        "job_type": type_gate,
        "internship_duration": duration_gate,
        "arrival_date": arrival_gate,
        "location": location_gate,
    }


def _recommendation(score: int) -> str:
    if score >= 80:
        return "优先投递"
    if score >= 65:
        return "值得准备"
    if score >= 50:
        return "谨慎考虑"
    return "不建议投递"


def _score_job(
    workspace: Path,
    job: dict[str, Any],
    preferences: dict[str, Any],
    claims: list[dict[str, Any]],
    now: str,
) -> dict[str, Any]:
    text = _job_text(job)
    gates = _gates(job, preferences)
    subscores: dict[str, int] = {}
    supported_weight = 0
    unknown_weight = 0
    unknowns = [name for name, status in gates.items() if status == "unknown"]
    gaps: list[str] = []

    capabilities = preferences.get("capabilities")
    if isinstance(capabilities, list) and capabilities:
        supported_weight += 30
        matches = sum(
            1 for value in capabilities
            if isinstance(value, str) and value.strip() and value.casefold() in text
        )
        subscores["capability"] = round(30 * matches / len(capabilities))
    else:
        subscores["capability"] = 0
        unknown_weight += 30
        unknowns.append("capabilities")

    if claims:
        supported_weight += 25
        matched_claims = [
            claim for claim in claims
            if any(
                isinstance(value, str) and value.casefold() in claim.get("text", "").casefold()
                for value in (capabilities or [])
            )
        ]
        subscores["evidence"] = min(25, round(25 * len(matched_claims) / max(1, len(capabilities or [1]))))
        claim_ids = sorted(claim["id"] for claim in matched_claims)
        if not claim_ids:
            gaps.append("缺少与岗位能力直接对应的已确认 claim")
    else:
        subscores["evidence"] = 0
        claim_ids = []
        unknown_weight += 25
        unknowns.append("confirmed_claims")

    eligibility = 0
    for status in gates.values():
        if status == "unknown":
            unknown_weight += 4
        else:
            supported_weight += 4
            if status == "pass":
                eligibility += 4
    subscores["eligibility"] = eligibility

    preference_score = 0
    preference_parts = (
        ("locations", gates["location"] == "pass"),
        ("job_types", gates["job_type"] == "pass"),
        ("role_keywords", _contains_any(text, preferences.get("role_keywords"))),
    )
    for field, matched in preference_parts:
        value = preferences.get(field)
        if isinstance(value, list) and value:
            supported_weight += 5
            preference_score += 5 if matched else 0
        else:
            unknown_weight += 5
            unknowns.append(field)
    subscores["preferences"] = preference_score

    baseline = workspace / "candidate/resumes/baseline"
    baseline_present = baseline.is_dir() and any(path.is_file() for path in baseline.iterdir())
    effort = 0
    if baseline_present:
        supported_weight += 5
        effort += 5
    else:
        unknown_weight += 5
        unknowns.append("baseline_resume")
    supported_weight += 5
    effort += 5 if len(claims) >= 2 else 0
    if len(claims) < 2:
        gaps.append("可复用证据不足两条")
    subscores["effort"] = effort

    score = min(100, sum(subscores.values()))
    coverage = round(min(1.0, supported_weight / 100), 2)
    critical_unknowns = sum(1 for status in gates.values() if status == "unknown")
    if coverage >= 0.80 and critical_unknowns == 0:
        confidence = "high"
    elif coverage >= 0.50 and critical_unknowns <= 1:
        confidence = "medium"
    else:
        confidence = "low"
    hard_gate = "fail" if "fail" in gates.values() else ("unknown" if critical_unknowns else "pass")
    ranked = hard_gate != "fail"
    recommendation = "硬门槛不符合" if not ranked else _recommendation(score)
    if ranked and (
        any(gates[name] == "unknown" for name in ("graduation_year", "internship_duration", "arrival_date"))
        or coverage < 0.50
    ) and recommendation == "优先投递":
        recommendation = "值得准备"
    return {
        "schema_version": 1,
        "job_id": job["job_id"],
        "scoring_rule_version": SCORING_RULE_VERSION,
        "match_score": score,
        "score_range": [score, min(100, score + unknown_weight)],
        "evidence_coverage": coverage,
        "confidence": confidence,
        "hard_gate": hard_gate,
        "gates": gates,
        "recommendation": recommendation,
        "ranked": ranked,
        "near_tie": False,
        "subscores": subscores,
        "jd_evidence": [job["content_sha256"]],
        "claim_ids": claim_ids,
        "gaps": sorted(set(gaps)),
        "unknowns": sorted(set(unknowns)),
        "status": "scored",
        "scored_at": now,
        "next_action": "补充最高影响缺口" if unknowns else "选择要准备的岗位",
    }


def _question(preferences: dict[str, Any]) -> str | None:
    fields = (
        ("graduation_year", "你的毕业年份是哪一年？"),
        ("job_types", "你这次只考虑实习、全职，还是两者都考虑？"),
        ("internship_months", "你最长可以连续实习几个月？"),
        ("available_from", "你最早可以从哪一天到岗？"),
        ("locations", "你可以接受哪些工作地点？"),
        ("capabilities", "你希望优先匹配哪些能力方向？"),
    )
    for field, prompt in fields:
        value = preferences.get(field)
        if value is None or value == [] or value == "":
            return prompt
    return None


def rank_jobs(
    root: Path,
    *,
    job_ids: list[str] | None = None,
    now: str | None = None,
    validate_cached: bool = True,
) -> dict[str, Any]:
    workspace = locate_workspace(Path(root))
    timestamp = now or datetime.now().astimezone().isoformat(timespec="seconds")
    jobs_raw = _load_envelope(workspace / "opportunities/jobs.json", "jobs")
    jobs = [validate_job(job) if validate_cached else job for job in jobs_raw]
    if job_ids is not None:
        wanted = set(job_ids)
        jobs = [job for job in jobs if job.get("job_id") in wanted]
    preferences = _preferences(workspace)
    claims = _active_claims(workspace)
    results = [_score_job(workspace, job, preferences, claims, timestamp) for job in jobs]
    results.sort(
        key=lambda item: (
            not item["ranked"],
            RECOMMENDATION_ORDER[item["recommendation"]],
            -item["match_score"],
            CONFIDENCE_ORDER[item["confidence"]],
            -item["evidence_coverage"],
            item["job_id"],
        )
    )
    for index, item in enumerate(results):
        neighbors = results[max(0, index - 1): index] + results[index + 1: index + 2]
        item["near_tie"] = any(
            other["ranked"]
            and item["ranked"]
            and other["recommendation"] == item["recommendation"]
            and abs(other["match_score"] - item["match_score"]) < 3
            for other in neighbors
        )
    _atomic_write_json(
        workspace / "opportunities/scores.json",
        {"schema_version": 1, "scores": sorted(results, key=lambda item: item["job_id"])},
    )
    question = _question(preferences)
    response: dict[str, Any] = {"status": "ready", "results": results}
    if question:
        response["questions"] = [question]
    else:
        response["next_action"] = "选择要准备的岗位"
    return response
