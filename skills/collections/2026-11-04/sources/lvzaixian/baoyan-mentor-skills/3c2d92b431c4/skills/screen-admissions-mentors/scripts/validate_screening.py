#!/usr/bin/env python3
"""Read-only validation for the public mentor-screening source document."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


CORE_DIMENSIONS = ("freedom", "graduation", "internship", "communication", "guidance")
STABLE_ID = re.compile(r"[a-z0-9][a-z0-9-]*\Z")
CANDIDATE_KEYS = frozenset(
    {
        "mentor_key",
        "display_name",
        "identity_status",
        "eligibility_status",
        "direction_status",
        "recommendation_layer",
        "workflow_state",
        "contact_readiness",
        "material_authorization_basis",
        "unknown_dimensions",
    }
)
SOURCE_KEYS = frozenset(
    {
        "source_key",
        "mentor_key",
        "channel_id",
        "locator",
        "retrieved_at",
        "identity_status",
        "application_level",
        "independence_group",
        "official_email",
    }
)
OFFICIAL_EMAIL_KEYS = frozenset({"value", "status"})
COMMUNICATION_STATE_KEYS = frozenset(
    {
        "communication_status",
        "communication_state",
        "contact_status",
        "contact_state",
        "outreach_status",
        "outreach_state",
        "email_status",
        "email_state",
        "send_status",
        "send_state",
        "sent_status",
        "sent_state",
        "reply_status",
        "reply_state",
        "follow_up_status",
        "follow_up_state",
        "通信状态",
        "联系状态",
        "套磁状态",
        "发送状态",
        "回复状态",
        "跟进状态",
        "考核状态",
    }
)
BOOTSTRAP_KEYS = frozenset({"schema_version", "target", "candidates", "sources", "claims", "scores"})
FULL_KEYS = frozenset(
    {
        "schema_version",
        "run",
        "target",
        "weights",
        "core_dimensions",
        "candidates",
        "sources",
        "claims",
        "scores",
        "reported_metrics",
    }
)


@dataclass(frozen=True)
class Issue:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    candidate_count: int
    score_count: int
    metrics: dict[str, dict[str, object]]
    review_required: int = 0
    external_required: int = 0


class ScreeningValidationError(ValueError):
    def __init__(self, issues: Sequence[Issue]):
        self.issues = list(issues)
        super().__init__("; ".join(f"{item.code}: {item.message}" for item in self.issues))


class _Issues:
    def __init__(self) -> None:
        self.items: list[Issue] = []

    def add(self, code: str, path: str, message: str) -> None:
        self.items.append(Issue(code, path, message))


def _mapping(value: object, path: str, issues: _Issues, code: str) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    issues.add(code, path, "必须是对象")
    return {}


def _list(value: object, path: str, issues: _Issues, code: str) -> list[Any]:
    if isinstance(value, list):
        return value
    issues.add(code, path, "必须是列表")
    return []


def _string(value: object, path: str, issues: _Issues, code: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    issues.add(code, path, "必须是非空字符串")
    return ""


def _stable_id(value: object, path: str, issues: _Issues, code: str) -> str:
    value = _string(value, path, issues, f"{code}.required")
    if value and not STABLE_ID.fullmatch(value):
        issues.add(f"{code}.invalid", path, "必须是小写稳定键")
    return value


def _enum(value: object, allowed: set[str], path: str, issues: _Issues, code: str) -> str:
    if isinstance(value, str) and value in allowed:
        return value
    issues.add(code, path, f"必须是 {', '.join(sorted(allowed))} 之一")
    return ""


def _boolean(value: object, path: str, issues: _Issues, code: str) -> bool:
    if type(value) is bool:
        return value
    issues.add(code, path, "必须是布尔值")
    return False


def _has_duplicates(values: Sequence[object]) -> bool:
    seen: list[object] = []
    for value in values:
        if value in seen:
            return True
        seen.append(value)
    return False


def _unique_keyed(
    rows: list[Any], key: str, label: str, issues: _Issues
) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
    indexed: dict[str, Mapping[str, Any]] = {}
    records: list[Mapping[str, Any]] = []
    for index, raw in enumerate(rows):
        path = f"{label}[{index}]"
        record = _mapping(raw, path, issues, f"{label}.item.invalid")
        records.append(record)
        value = _string(record.get(key), f"{path}.{key}", issues, f"{label}.{key}.required")
        if not value:
            continue
        if value in indexed:
            issues.add(f"{label}.{key}.duplicate", f"{path}.{key}", "必须唯一")
        else:
            indexed[value] = record
    return indexed, records


def _is_iso_date(value: object) -> bool:
    if isinstance(value, dt.datetime):
        return False
    if isinstance(value, dt.date):
        return True
    if not isinstance(value, str):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _eligible_claim(
    claim: Mapping[str, Any], sources: Mapping[str, Mapping[str, Any]], application_level: str
) -> bool:
    if not isinstance(claim.get("claim_type"), str) or claim.get("claim_type") not in {"fact", "inference"}:
        return False
    if not isinstance(claim.get("confidence"), str) or claim.get("confidence") not in {"high", "medium"}:
        return False
    if claim.get("freshness") != "current" or claim.get("identity_confirmed") is not True:
        return False
    if claim.get("application_level") != application_level or claim.get("scope") != "exact":
        return False
    if not isinstance(claim.get("evidence_type"), str) or claim.get("evidence_type") not in {"direct", "triangulated"}:
        return False
    if claim.get("score_eligible") is not True:
        return False
    source_keys = claim.get("source_keys")
    if not isinstance(source_keys, list) or not source_keys:
        return False
    return all(
        isinstance(source_key, str)
        and source_key in sources
        and sources[source_key].get("identity_status") == "confirmed"
        and sources[source_key].get("application_level") == application_level
        for source_key in source_keys
    )


def _bootstrap_result(document: Mapping[str, Any], issues: _Issues) -> ValidationResult | None:
    if set(document) != BOOTSTRAP_KEYS:
        return None
    target = _mapping(document.get("target"), "target", issues, "bootstrap.target.invalid")
    if set(target) != {"target_id", "display_name"}:
        issues.add("bootstrap.target.exact_shape", "target", "bootstrap target 只能包含 target_id 和 display_name")
    _stable_id(target.get("target_id"), "target.target_id", issues, "bootstrap.target_id")
    display_name = target.get("display_name")
    if not isinstance(display_name, str):
        issues.add("bootstrap.display_name.invalid", "target.display_name", "必须是字符串")
    for name in ("candidates", "sources", "claims", "scores"):
        value = _list(document.get(name), name, issues, f"bootstrap.{name}.invalid")
        if value:
            issues.add("bootstrap.exact_shape", name, "bootstrap 集合必须为空")
    if document.get("schema_version") != "1.0":
        issues.add("schema_version.unsupported", "schema_version", "仅支持 1.0")
    if issues.items:
        raise ScreeningValidationError(issues.items)
    return ValidationResult(0, 0, {})


def _validate_top_level(document: Mapping[str, Any], issues: _Issues) -> None:
    if set(document) == BOOTSTRAP_KEYS:
        return
    if not FULL_KEYS.issubset(document) and BOOTSTRAP_KEYS.issubset(document):
        issues.add("bootstrap.exact_shape", "document", "空 bootstrap 只能包含六个固定顶层字段")
    unexpected = sorted(set(document) - FULL_KEYS)
    if unexpected:
        issues.add("document.top_level.unexpected", "document", f"不允许字段: {', '.join(unexpected)}")
    missing = sorted(FULL_KEYS - set(document))
    if missing:
        issues.add("document.top_level.required", "document", f"缺少字段: {', '.join(missing)}")
    if document.get("schema_version") != "1.0":
        issues.add("schema_version.unsupported", "schema_version", "仅支持 1.0")


def _validate_target(document: Mapping[str, Any], issues: _Issues) -> tuple[Mapping[str, Any], str]:
    run = _mapping(document.get("run"), "run", issues, "run.invalid")
    _string(run.get("run_id"), "run.run_id", issues, "run.run_id.required")
    target = _mapping(document.get("target"), "target", issues, "target.invalid")
    target_id = _stable_id(target.get("target_id"), "target.target_id", issues, "target.target_id")
    for name in ("institution", "department", "application_level"):
        _string(target.get(name), f"target.{name}", issues, f"target.{name}.required")
    year = target.get("application_year")
    if type(year) is not int or year < 2000 or year > 3000:
        issues.add("target.application_year.invalid", "target.application_year", "必须是有效年份整数")
    tokens = _list(target.get("blind_identity_tokens"), "target.blind_identity_tokens", issues, "target.blind_identity_tokens.invalid")
    if any(not isinstance(token, str) or not token.strip() for token in tokens):
        issues.add("target.blind_identity_tokens.invalid", "target.blind_identity_tokens", "必须是非空字符串列表")
    constraints = _mapping(target.get("user_constraints"), "target.user_constraints", issues, "target.user_constraints.invalid")
    for name in ("unacceptable", "strong_preferences", "compromises"):
        values = _list(constraints.get(name), f"target.user_constraints.{name}", issues, "target.user_constraints.invalid")
        if any(not isinstance(value, str) or not value.strip() for value in values):
            issues.add("target.user_constraints.invalid", f"target.user_constraints.{name}", "必须是非空字符串列表")
    return target, target_id


def _validate_weights(document: Mapping[str, Any], issues: _Issues) -> tuple[Mapping[str, int], list[str]]:
    raw_weights = _mapping(document.get("weights"), "weights", issues, "weights.invalid")
    weights: dict[str, int] = {}
    for dimension, value in raw_weights.items():
        if not isinstance(dimension, str) or not dimension:
            issues.add("weights.dimension.invalid", "weights", "维度名必须是非空字符串")
            continue
        if type(value) is not int or not 0 <= value <= 100:
            issues.add("weights.value.invalid", f"weights.{dimension}", "必须是 0 到 100 的整数")
            continue
        weights[dimension] = value
    if sum(weights.values()) != 100:
        issues.add("weights.total.invalid", "weights", "权重总和必须为 100")
    raw_core = _list(document.get("core_dimensions"), "core_dimensions", issues, "core_dimensions.invalid")
    core_dimensions = [item for item in raw_core if isinstance(item, str)]
    if tuple(core_dimensions) != CORE_DIMENSIONS:
        issues.add("core_dimensions.fixed", "core_dimensions", "必须为固定的五个核心培养维度")
    for dimension in CORE_DIMENSIONS:
        if dimension not in weights:
            issues.add("core_dimensions.weight_missing", "weights", f"缺少核心维度 {dimension}")
    return weights, core_dimensions


def _validate_candidates(rows: list[Any], dimensions: set[str], issues: _Issues) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
    candidates, records = _unique_keyed(rows, "mentor_key", "candidate", issues)
    if not records:
        issues.add("candidate.census.empty", "candidates", "实际筛选必须冻结非空候选全集")
    for index, candidate in enumerate(records):
        path = f"candidate[{index}]"
        _stable_id(candidate.get("mentor_key"), f"{path}.mentor_key", issues, "candidate.mentor_key")
        unexpected = set(candidate) - CANDIDATE_KEYS
        communication_state = sorted(unexpected & COMMUNICATION_STATE_KEYS)
        if communication_state:
            issues.add(
                "candidate.communication_state.forbidden",
                path,
                f"不允许通信状态字段: {', '.join(communication_state)}",
            )
        other_fields = sorted(str(field) for field in unexpected - COMMUNICATION_STATE_KEYS)
        if other_fields:
            issues.add("candidate.field.unexpected", path, f"不允许字段: {', '.join(other_fields)}")
        _string(candidate.get("display_name"), f"{path}.display_name", issues, "candidate.display_name.required")
        identity = _enum(candidate.get("identity_status"), {"confirmed", "unverified"}, f"{path}.identity_status", issues, "candidate.identity_status.invalid")
        eligibility = _enum(candidate.get("eligibility_status"), {"confirmed", "unverified", "ineligible"}, f"{path}.eligibility_status", issues, "candidate.eligibility_status.invalid")
        direction = _enum(candidate.get("direction_status"), {"confirmed", "unverified"}, f"{path}.direction_status", issues, "candidate.direction_status.invalid")
        layer = _enum(candidate.get("recommendation_layer"), {"A", "B", "C", "UNRATED"}, f"{path}.recommendation_layer", issues, "candidate.recommendation_layer.invalid")
        workflow = _enum(candidate.get("workflow_state"), {"EVIDENCE_QUEUE", "READY_FOR_USER_REVIEW", "EXCLUDED"}, f"{path}.workflow_state", issues, "candidate.workflow_state.invalid")
        readiness = _enum(candidate.get("contact_readiness"), {"NO", "VERIFY_FIRST", "READY_FOR_USER_CONFIRMATION", "PREPARE_CONTACT"}, f"{path}.contact_readiness", issues, "candidate.contact_readiness.invalid")
        authorization = candidate.get("material_authorization_basis")
        if authorization is not None and (not isinstance(authorization, str) or not authorization.strip()):
            issues.add("candidate.material_authorization.invalid", f"{path}.material_authorization_basis", "必须为 null 或非空字符串")
        if readiness == "PREPARE_CONTACT" and not (isinstance(authorization, str) and authorization.strip()):
            issues.add("candidate.material_authorization.required", f"{path}.material_authorization_basis", "制作材料前必须有用户授权依据")
        unknown = _list(candidate.get("unknown_dimensions"), f"{path}.unknown_dimensions", issues, "candidate.unknown_dimensions.invalid")
        if _has_duplicates(unknown) or any(not isinstance(item, str) or item not in dimensions for item in unknown):
            issues.add("candidate.unknown_dimensions.invalid", f"{path}.unknown_dimensions", "必须是无重复的已知维度列表")
        if eligibility == "ineligible" and workflow != "EXCLUDED":
            issues.add("state.ineligible.must_be_excluded", f"{path}.workflow_state", "不可资格候选必须排除")
        if workflow == "EXCLUDED":
            if readiness != "NO":
                issues.add("state.excluded.contact_readiness", f"{path}.contact_readiness", "排除候选必须为 NO")
            if layer not in {"", "UNRATED"}:
                issues.add("state.excluded.recommendation_layer", f"{path}.recommendation_layer", "排除候选不能有推荐分层")
        if workflow == "READY_FOR_USER_REVIEW" and not (identity == eligibility == direction == "confirmed"):
            issues.add("state.review.confirmation_required", path, "进入用户复核前须确认身份、资格和方向")
        if workflow == "READY_FOR_USER_REVIEW" and readiness not in {"READY_FOR_USER_CONFIRMATION", "PREPARE_CONTACT"}:
            issues.add("state.review.contact_readiness", f"{path}.contact_readiness", "用户复核必须等待用户确认或材料制作授权")
        if layer == "B" and not (identity == eligibility == direction == "confirmed"):
            issues.add("layer.b.confirmed_axes_required", path, "B 层须确认身份、资格和方向")
        if layer == "A" and not (identity == eligibility == direction == "confirmed"):
            issues.add("layer.a.confirmed_axes_required", path, "A 层须确认身份、资格和方向")
    return candidates, records


def _validate_sources(rows: list[Any], candidates: Mapping[str, Mapping[str, Any]], application_level: str, issues: _Issues) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
    sources, records = _unique_keyed(rows, "source_key", "source", issues)
    verified_email_owners: dict[str, str] = {}
    for index, source in enumerate(records):
        path = f"source[{index}]"
        unexpected = set(source) - SOURCE_KEYS
        if unexpected:
            issues.add(
                "source.field.unexpected",
                path,
                f"不允许字段: {', '.join(sorted(str(field) for field in unexpected))}",
            )
        mentor_key = _stable_id(source.get("mentor_key"), f"{path}.mentor_key", issues, "source.mentor_key")
        if mentor_key and mentor_key not in candidates:
            issues.add("source.mentor_key.unknown", f"{path}.mentor_key", "必须引用候选导师")
        _string(source.get("channel_id"), f"{path}.channel_id", issues, "source.channel_id.required")
        _string(source.get("locator"), f"{path}.locator", issues, "source.locator.required")
        if not _is_iso_date(source.get("retrieved_at")):
            issues.add("source.retrieved_at.invalid", f"{path}.retrieved_at", "必须是 ISO 日期")
        identity_status = _enum(
            source.get("identity_status"),
            {"confirmed", "unconfirmed"},
            f"{path}.identity_status",
            issues,
            "source.identity_status.invalid",
        )
        level = _string(source.get("application_level"), f"{path}.application_level", issues, "source.application_level.required")
        if level and level != application_level:
            issues.add("source.application_level.mismatch", f"{path}.application_level", "必须匹配目标层次")
        _string(source.get("independence_group"), f"{path}.independence_group", issues, "source.independence_group.required")
        if "official_email" in source:
            official_email = _mapping(
                source.get("official_email"),
                f"{path}.official_email",
                issues,
                "source.official_email.invalid",
            )
            if set(official_email) != OFFICIAL_EMAIL_KEYS:
                issues.add(
                    "source.official_email.exact_shape",
                    f"{path}.official_email",
                    "必须只包含 value 和 status",
                )
            raw_email_value = official_email.get("value")
            email_value = _string(
                raw_email_value,
                f"{path}.official_email.value",
                issues,
                "source.official_email.value.required",
            )
            mailbox_shape = (
                isinstance(raw_email_value, str)
                and bool(raw_email_value)
                and raw_email_value.count("@") == 1
                and all(not character.isspace() and character.isprintable() for character in raw_email_value)
            )
            if email_value and not mailbox_shape:
                issues.add(
                    "source.official_email.value.invalid",
                    f"{path}.official_email.value",
                    "必须是单行邮箱，恰有一个 @ 且不含空白或控制字符",
                )
            email_status = _enum(
                official_email.get("status"),
                {"verified", "unverified"},
                f"{path}.official_email.status",
                issues,
                "source.official_email.status.invalid",
            )
            if email_status == "verified":
                if identity_status != "confirmed":
                    issues.add(
                        "source.official_email.verified.identity_status.confirmed_required",
                        f"{path}.identity_status",
                        "已核验地址的来源身份必须已确认",
                    )
                elif mailbox_shape and mentor_key in candidates:
                    owner = verified_email_owners.setdefault(raw_email_value, mentor_key)
                    if owner != mentor_key:
                        issues.add(
                            "source.official_email.verified.mentor_key.conflict",
                            f"{path}.official_email.value",
                            "同一已核验地址不能属于不同导师",
                        )
    return sources, records


def _validate_claims(
    rows: list[Any], candidates: Mapping[str, Mapping[str, Any]], sources: Mapping[str, Mapping[str, Any]], dimensions: set[str], application_level: str, issues: _Issues
) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
    claims, records = _unique_keyed(rows, "claim_key", "claim", issues)
    for index, claim in enumerate(records):
        path = f"claim[{index}]"
        mentor_key = _stable_id(claim.get("mentor_key"), f"{path}.mentor_key", issues, "claim.mentor_key")
        if mentor_key and mentor_key not in candidates:
            issues.add("claim.mentor_key.unknown", f"{path}.mentor_key", "必须引用候选导师")
        dimension = _string(claim.get("dimension"), f"{path}.dimension", issues, "claim.dimension.required")
        if dimension and dimension not in dimensions:
            issues.add("claim.dimension.unknown", f"{path}.dimension", "必须是已加权维度")
        _enum(claim.get("claim_type"), {"fact", "inference", "rumor", "unknown", "absence"}, f"{path}.claim_type", issues, "claim.claim_type.invalid")
        _string(claim.get("value"), f"{path}.value", issues, "claim.value.required")
        source_keys = _list(claim.get("source_keys"), f"{path}.source_keys", issues, "claim.source_keys.invalid")
        if not source_keys:
            issues.add("claim.source_keys.required", f"{path}.source_keys", "必须引用至少一个来源")
        if _has_duplicates(source_keys) or any(not isinstance(key, str) for key in source_keys):
            issues.add("claim.source_keys.invalid", f"{path}.source_keys", "必须是无重复来源键列表")
        for source_key in source_keys:
            source = sources.get(source_key) if isinstance(source_key, str) else None
            if source is None:
                issues.add("claim.source_key.unknown", f"{path}.source_keys", "引用的来源不存在")
            elif mentor_key and source.get("mentor_key") != mentor_key:
                issues.add("claim.source_key.mentor_mismatch", f"{path}.source_keys", "来源必须属于同一导师")
        _enum(claim.get("confidence"), {"high", "medium", "low"}, f"{path}.confidence", issues, "claim.confidence.invalid")
        _enum(claim.get("freshness"), {"current", "stale", "possibly_stale"}, f"{path}.freshness", issues, "claim.freshness.invalid")
        _boolean(claim.get("identity_confirmed"), f"{path}.identity_confirmed", issues, "claim.identity_confirmed.invalid")
        level = _string(claim.get("application_level"), f"{path}.application_level", issues, "claim.application_level.required")
        if level and level != application_level:
            issues.add("claim.application_level.mismatch", f"{path}.application_level", "claim 层次必须匹配目标")
        _enum(claim.get("scope"), {"exact", "limited", "none"}, f"{path}.scope", issues, "claim.scope.invalid")
        _enum(claim.get("evidence_type"), {"direct", "triangulated", "indirect"}, f"{path}.evidence_type", issues, "claim.evidence_type.invalid")
        _boolean(claim.get("score_eligible"), f"{path}.score_eligible", issues, "claim.score_eligible.invalid")
        tags = _list(claim.get("blind_tags"), f"{path}.blind_tags", issues, "claim.blind_tags.invalid")
        if not tags or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
            issues.add("claim.blind_tags.invalid", f"{path}.blind_tags", "必须是非空标签列表")
    return claims, records


def _validate_scores(
    rows: list[Any], candidates: Mapping[str, Mapping[str, Any]], claims: Mapping[str, Mapping[str, Any]], sources: Mapping[str, Mapping[str, Any]], dimensions: set[str], application_level: str, issues: _Issues
) -> tuple[dict[str, set[str]], list[Mapping[str, Any]]]:
    scored: dict[str, set[str]] = {key: set() for key in candidates}
    pairs: set[tuple[str, str]] = set()
    records: list[Mapping[str, Any]] = []
    for index, raw in enumerate(rows):
        path = f"score[{index}]"
        score = _mapping(raw, path, issues, "score.item.invalid")
        records.append(score)
        mentor_key = _stable_id(score.get("mentor_key"), f"{path}.mentor_key", issues, "score.mentor_key")
        if mentor_key and mentor_key not in candidates:
            issues.add("score.mentor_key.unknown", f"{path}.mentor_key", "必须引用候选导师")
        dimension = _string(score.get("dimension"), f"{path}.dimension", issues, "score.dimension.required")
        if dimension and dimension not in dimensions:
            issues.add("score.dimension.unknown", f"{path}.dimension", "必须是已加权维度")
        if mentor_key and dimension:
            pair = mentor_key, dimension
            if pair in pairs:
                issues.add("score.dimension.duplicate", path, "同一导师每个维度只能有一个分数")
            pairs.add(pair)
            if mentor_key in scored and dimension in dimensions:
                scored[mentor_key].add(dimension)
        value = score.get("score")
        if type(value) is not int or not 0 <= value <= 5:
            issues.add("score.value.invalid", f"{path}.score", "必须是 0 到 5 的整数")
        claim_keys = _list(score.get("claim_keys"), f"{path}.claim_keys", issues, "score.claim_keys.invalid")
        if not claim_keys:
            issues.add("score.claim_keys.required", f"{path}.claim_keys", "必须引用至少一个合格 claim")
        if _has_duplicates(claim_keys) or any(not isinstance(key, str) for key in claim_keys):
            issues.add("score.claim_keys.invalid", f"{path}.claim_keys", "必须是无重复 claim 键列表")
        for claim_key in claim_keys:
            claim = claims.get(claim_key) if isinstance(claim_key, str) else None
            if claim is None:
                issues.add("score.claim.not_found", f"{path}.claim_keys", "引用的 claim 不存在")
                continue
            if mentor_key and claim.get("mentor_key") != mentor_key:
                issues.add("score.claim.mentor_mismatch", f"{path}.claim_keys", "claim 必须属于同一导师")
            if dimension and claim.get("dimension") != dimension:
                issues.add("score.claim.dimension_mismatch", f"{path}.claim_keys", "claim 必须属于同一维度")
            if claim.get("application_level") != application_level:
                issues.add("score.claim.application_level", f"{path}.claim_keys", "claim 必须适用于当前层次")
            if not _eligible_claim(claim, sources, application_level):
                issues.add("score.claim.ineligible", f"{path}.claim_keys", "claim 不满足评分证据门槛")
    return scored, records


def _build_metrics(
    candidates: Mapping[str, Mapping[str, Any]], scores: list[Mapping[str, Any]], weights: Mapping[str, int], scored: Mapping[str, set[str]]
) -> dict[str, dict[str, object]]:
    values: dict[tuple[str, str], int] = {}
    for score in scores:
        mentor_key = score.get("mentor_key")
        dimension = score.get("dimension")
        value = score.get("score")
        if isinstance(mentor_key, str) and isinstance(dimension, str) and type(value) is int and 0 <= value <= 5:
            values[mentor_key, dimension] = value
    result: dict[str, dict[str, object]] = {}
    for mentor_key in candidates:
        dimensions = scored.get(mentor_key, set())
        weighted = sum(weights[dimension] * values[mentor_key, dimension] / 5 for dimension in dimensions if (mentor_key, dimension) in values)
        coverage = sum(weights[dimension] for dimension in dimensions)
        missing_core = [dimension for dimension in CORE_DIMENSIONS if dimension not in dimensions]
        result[mentor_key] = {
            "known_weighted_score": weighted,
            "known_coverage": coverage,
            "normalized_score": None if missing_core else weighted / (coverage / 100),
            "unknown_dimensions": missing_core,
        }
    return result


def _validate_metrics(
    reported: object, expected: Mapping[str, Mapping[str, object]], candidates: Mapping[str, Mapping[str, Any]], weights: Mapping[str, int], scored: Mapping[str, set[str]], issues: _Issues
) -> None:
    reported_metrics = _mapping(reported, "reported_metrics", issues, "metrics.invalid")
    if set(reported_metrics) != set(expected):
        issues.add("metrics.mentor_keys.mismatch", "reported_metrics", "必须恰好覆盖每个候选导师")
    for mentor_key, metrics in expected.items():
        path = f"reported_metrics.{mentor_key}"
        actual = _mapping(reported_metrics.get(mentor_key), path, issues, "metrics.entry.invalid")
        for name in ("known_weighted_score", "known_coverage", "normalized_score", "unknown_dimensions"):
            if name not in actual:
                issues.add("metrics.field.required", path, f"缺少 {name}")
        actual_weighted = actual.get("known_weighted_score")
        if type(actual_weighted) not in {int, float} or abs(float(actual_weighted) - float(metrics["known_weighted_score"])) > 1e-9:
            issues.add("metrics.known_weighted_score.mismatch", f"{path}.known_weighted_score", "必须由分数和权重重算")
        actual_coverage = actual.get("known_coverage")
        if type(actual_coverage) is not int or actual_coverage != metrics["known_coverage"]:
            issues.add("metrics.known_coverage.mismatch", f"{path}.known_coverage", "必须由已知分数权重重算")
        actual_normalized = actual.get("normalized_score")
        if metrics["normalized_score"] is None:
            if actual_normalized is not None:
                issues.add("metrics.normalized.must_be_suppressed", f"{path}.normalized_score", "核心维度未闭合时必须为 null")
        elif type(actual_normalized) not in {int, float} or abs(float(actual_normalized) - float(metrics["normalized_score"])) > 1e-9:
            issues.add("metrics.normalized.mismatch", f"{path}.normalized_score", "必须由已知分数重算")
        actual_unknown = _list(actual.get("unknown_dimensions"), f"{path}.unknown_dimensions", issues, "metrics.unknown_dimensions.invalid")
        if actual_unknown != metrics["unknown_dimensions"]:
            issues.add("metrics.unknown_dimensions.mismatch", f"{path}.unknown_dimensions", "必须等于未评分核心维度")
        candidate_unknown = candidates[mentor_key].get("unknown_dimensions")
        expected_unknown = [dimension for dimension in weights if dimension not in scored.get(mentor_key, set())]
        if candidate_unknown != expected_unknown:
            issues.add("candidate.unknown_dimensions.mismatch", f"candidate.{mentor_key}.unknown_dimensions", "必须等于全部未评分维度")


def validate_document(document: Mapping[str, Any]) -> ValidationResult:
    issues = _Issues()
    if not isinstance(document, Mapping):
        raise ScreeningValidationError([Issue("document.invalid", "document", "根节点必须是对象")])
    bootstrap = _bootstrap_result(document, issues)
    if bootstrap is not None:
        return bootstrap
    _validate_top_level(document, issues)
    target, _ = _validate_target(document, issues)
    application_level = target.get("application_level") if isinstance(target.get("application_level"), str) else ""
    weights, _ = _validate_weights(document, issues)
    dimensions = set(weights)
    candidate_rows = _list(document.get("candidates"), "candidates", issues, "candidates.invalid")
    candidates, _ = _validate_candidates(candidate_rows, dimensions, issues)
    source_rows = _list(document.get("sources"), "sources", issues, "sources.invalid")
    sources, _ = _validate_sources(source_rows, candidates, application_level, issues)
    claim_rows = _list(document.get("claims"), "claims", issues, "claims.invalid")
    claims, _ = _validate_claims(claim_rows, candidates, sources, dimensions, application_level, issues)
    score_rows = _list(document.get("scores"), "scores", issues, "scores.invalid")
    scored, scores = _validate_scores(score_rows, candidates, claims, sources, dimensions, application_level, issues)
    expected_metrics = _build_metrics(candidates, scores, weights, scored)
    _validate_metrics(document.get("reported_metrics"), expected_metrics, candidates, weights, scored, issues)
    for mentor_key, candidate in candidates.items():
        if candidate.get("recommendation_layer") == "A" and any(dimension not in scored.get(mentor_key, set()) for dimension in CORE_DIMENSIONS):
            issues.add("layer.a.core_evidence_required", f"candidate.{mentor_key}.recommendation_layer", "A 层须有五个核心维度的合格证据")
    if issues.items:
        raise ScreeningValidationError(issues.items)
    review_required = sum(candidate.get("workflow_state") == "EVIDENCE_QUEUE" for candidate in candidates.values())
    external_required = sum(candidate.get("contact_readiness") == "VERIFY_FIRST" for candidate in candidates.values())
    return ValidationResult(len(candidates), len(scores), expected_metrics, review_required, external_required)


def load_document(path: Path) -> Mapping[str, Any]:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ScreeningValidationError([Issue("input.read", str(path), "无法读取 YAML 输入")]) from exc
    if not isinstance(raw, Mapping):
        raise ScreeningValidationError([Issue("document.invalid", "document", "根节点必须是对象")])
    return raw


def _result_json(result: ValidationResult) -> dict[str, object]:
    return {
        "status": "PASS",
        "candidate_count": result.candidate_count,
        "score_count": result.score_count,
        "review_required": result.review_required,
        "external_required": result.external_required,
        "metrics": result.metrics,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读校验 screening.yaml")
    parser.add_argument("screening", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        result = validate_document(load_document(args.screening))
    except ScreeningValidationError as exc:
        if args.as_json:
            print(json.dumps({"status": "INVALID", "issues": [issue.__dict__ for issue in exc.issues]}, ensure_ascii=False, sort_keys=True))
        else:
            for issue in exc.issues:
                print(f"INVALID {issue.code} {issue.path}: {issue.message}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(_result_json(result), ensure_ascii=False, sort_keys=True))
    else:
        print(
            "VALIDATION=PASS "
            f"candidates={result.candidate_count} scores={result.score_count} "
            f"review_required={result.review_required} external_required={result.external_required}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
