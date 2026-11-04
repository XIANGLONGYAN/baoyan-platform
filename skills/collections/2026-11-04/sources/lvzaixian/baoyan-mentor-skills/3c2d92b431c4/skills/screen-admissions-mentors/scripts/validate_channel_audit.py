#!/usr/bin/env python3
"""Validate a configuration-driven, read-only mentor-source channel audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml


SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

try:
    from validate_screening import ScreeningValidationError
    from validate_screening import validate_document as validate_screening_document
except ImportError:  # Makes the configuration problem explicit when copied alone.
    class ScreeningValidationError(ValueError):
        pass

    validate_screening_document = None


CHANNEL_STATUSES = frozenset({"completed", "partial", "blocked", "login_required", "not_applicable", "unscanned"})
DISPOSITIONS = frozenset({"evidence_candidate", "discovery_only", "duplicate", "noise"})
TRACKING_PARAMETERS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source"})


@dataclass(frozen=True)
class ChannelRule:
    channel_id: str
    default_applicability: str
    risk_radar: bool
    allowed_hosts: frozenset[str]


@dataclass(frozen=True)
class Issue:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    candidate_count: int
    channel_count: int
    research_completeness: str
    screening_sha256: str


class ChannelConfigError(ValueError):
    """A registry cannot be safely interpreted."""


class ChannelAuditError(ValueError):
    def __init__(self, issues: Sequence[Issue]):
        self.issues = tuple(issues)
        super().__init__("; ".join(f"{issue.code}: {issue.message}" for issue in self.issues))


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _is_mapping(value: object) -> bool:
    return isinstance(value, Mapping)


def _is_list(value: object) -> bool:
    return isinstance(value, list)


def _load_yaml_mapping(path: Path) -> Mapping[str, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not _is_mapping(document):
        raise ChannelConfigError(f"{path.name} must contain a YAML mapping")
    return document


def _normalize_allowed_host(value: object) -> str:
    if not isinstance(value, str):
        raise ChannelConfigError("allowed_hosts entries must be strings")
    host = value.lower().rstrip(".")
    if not host or any(character in host for character in ":/@?# "):
        raise ChannelConfigError("allowed_hosts entries must be bare host names")
    return host


def load_channel_config(path: Path) -> dict[str, ChannelRule]:
    """Load either the standalone registry or the private preferences wrapper."""

    document = _load_yaml_mapping(path)
    has_public = "channels" in document
    has_private = "screening_channels" in document
    if has_public == has_private:
        raise ChannelConfigError("provide exactly one of channels or screening_channels")
    entries = document["channels"] if has_public else document["screening_channels"]
    if _is_mapping(entries):
        entries = entries.get("channels")
    if not _is_list(entries) or not entries:
        raise ChannelConfigError("channel registry must be a non-empty list")

    rules: dict[str, ChannelRule] = {}
    for index, entry in enumerate(entries):
        if not _is_mapping(entry):
            raise ChannelConfigError(f"channel {index} must be a mapping")
        channel_id = entry.get("channel_id")
        applicability = entry.get("default_applicability")
        risk_radar = entry.get("risk_radar")
        hosts = entry.get("allowed_hosts")
        if not isinstance(channel_id, str) or not channel_id:
            raise ChannelConfigError(f"channel {index} has no channel_id")
        if channel_id in rules:
            raise ChannelConfigError(f"duplicate channel_id: {channel_id}")
        if applicability not in {"required", "conditional"}:
            raise ChannelConfigError(f"{channel_id}: default_applicability must be required or conditional")
        if not isinstance(risk_radar, bool):
            raise ChannelConfigError(f"{channel_id}: risk_radar must be boolean")
        if not _is_list(hosts) or not hosts:
            raise ChannelConfigError(f"{channel_id}: allowed_hosts must be a non-empty list")
        normalized_hosts = frozenset(_normalize_allowed_host(host) for host in hosts)
        rules[channel_id] = ChannelRule(channel_id, applicability, risk_radar, normalized_hosts)
    return rules


def _candidate_keys(screening: Mapping[str, Any], issues: list[Issue]) -> set[str]:
    rows = screening.get("candidates")
    if not _is_list(rows) or not rows:
        issues.append(Issue("candidate_universe.empty", "candidates", "candidate census must not be empty"))
        return set()
    keys: set[str] = set()
    for index, row in enumerate(rows):
        key = row.get("mentor_key") if _is_mapping(row) else None
        if not isinstance(key, str) or not key:
            issues.append(Issue("candidate_universe.mentor_key", f"candidates[{index}]", "mentor_key is required"))
        elif key in keys:
            issues.append(Issue("candidate_universe.duplicate", f"candidates[{index}]", "mentor_key must be unique"))
        else:
            keys.add(key)
    return keys


def _candidate_universe_sha256(screening: Mapping[str, Any]) -> str:
    rows = screening.get("candidates")
    if not _is_list(rows):
        return ""
    keys = sorted(row.get("mentor_key") for row in rows if _is_mapping(row) and isinstance(row.get("mentor_key"), str))
    return _sha256(json.dumps(keys, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _hash_matches(audit: Mapping[str, Any], key: str, actual: str, issues: list[Issue]) -> None:
    section = audit.get(key)
    expected = section.get("sha256") if _is_mapping(section) else None
    if not isinstance(expected, str) or len(expected) != 64 or any(character not in "0123456789abcdef" for character in expected):
        issues.append(Issue(f"{key}.sha256.invalid", key, "sha256 must be 64 lowercase hexadecimal characters"))
    elif expected != actual:
        issues.append(Issue(f"{key}.sha256.mismatch", key, "audit is not bound to the current screening source"))


def normalize_url(value: object) -> tuple[str, str]:
    """Strip non-source decorations before applying host and lineage checks."""

    if not isinstance(value, str) or not value:
        raise ValueError("URL is required")
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL must be an absolute http(s) URL without credentials")
    host = parsed.hostname.lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("URL has an invalid port") from error
    scheme = parsed.scheme.lower()
    netloc = host if port in {None, 80 if scheme == "http" else 443} else f"{host}:{port}"
    query = sorted(
        (name, item)
        for name, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not name.lower().startswith("utm_") and name.lower() not in TRACKING_PARAMETERS
    )
    return urlunsplit((scheme, netloc, parsed.path or "/", urlencode(query, doseq=True), "")), host


def _host_allowed(host: str, allowed_hosts: frozenset[str]) -> bool:
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in allowed_hosts)


def _reason_required(container: Mapping[str, Any], path: str, issues: list[Issue]) -> None:
    reason = container.get("not_applicable_reason")
    if not isinstance(reason, str) or not reason.strip():
        issues.append(Issue("not_applicable.reason_required", path, "not_applicable requires a reason"))


def _validate_observations(
    observations: object,
    rule: ChannelRule,
    path: str,
    issues: list[Issue],
    canonical_sources: dict[str, str],
    pending_duplicates: list[tuple[str, str | None, str, str]],
) -> None:
    if not _is_list(observations):
        issues.append(Issue("observation.list", path, "observations must be a list"))
        return
    for index, observation in enumerate(observations):
        current = f"{path}[{index}]"
        if not _is_mapping(observation):
            issues.append(Issue("observation.mapping", current, "observation must be a mapping"))
            continue
        try:
            normalized, host = normalize_url(observation.get("url"))
        except ValueError:
            issues.append(Issue("observation.url.invalid", current, "observation URL is invalid"))
            continue
        if not _host_allowed(host, rule.allowed_hosts):
            issues.append(Issue("observation.host.not_allowed", current, "observation host is outside the channel registry"))
        disposition = observation.get("disposition")
        if disposition not in DISPOSITIONS:
            issues.append(Issue("observation.disposition.invalid", current, "observation disposition is invalid"))
            continue
        scope = observation.get("scope")
        if not isinstance(scope, str) or not scope:
            issues.append(Issue("observation.scope.invalid", current, "observation scope is required"))
        group = observation.get("independence_group")
        if not isinstance(group, str) or not group:
            issues.append(Issue("observation.lineage.invalid", current, "independence_group is required"))
            group = ""
        eligible = observation.get("score_eligible")
        if not isinstance(eligible, bool):
            issues.append(Issue("observation.score_eligible.invalid", current, "score_eligible must be boolean"))
            eligible = False
        if eligible and rule.risk_radar:
            issues.append(Issue("observation.risk_radar.score_eligible", current, "risk-radar observations cannot be score eligible"))
        if eligible and scope == "teaching":
            issues.append(Issue("observation.teaching.score_eligible", current, "teaching-only observations cannot be score eligible"))
        if eligible and disposition != "evidence_candidate":
            issues.append(Issue("observation.disposition.score_eligible", current, "only evidence candidates can be score eligible"))
        if disposition == "duplicate":
            duplicate_of = observation.get("duplicate_of")
            if not isinstance(duplicate_of, str) or not duplicate_of:
                issues.append(Issue("observation.duplicate.reference_required", current, "duplicate observations need duplicate_of"))
                reference = None
            else:
                try:
                    reference, _ = normalize_url(duplicate_of)
                except ValueError:
                    issues.append(Issue("observation.duplicate.reference_invalid", current, "duplicate_of URL is invalid"))
                    reference = None
                else:
                    if duplicate_of != reference:
                        issues.append(Issue("observation.duplicate.reference_not_normalized", current, "duplicate_of must be normalized"))
            pending_duplicates.append((normalized, reference, group, current))
        elif normalized in canonical_sources:
            issues.append(Issue("observation.url.reused", current, "a normalized source URL must have one canonical lineage"))
        else:
            canonical_sources[normalized] = group


def _validate_channel(
    row: Mapping[str, Any],
    rule: ChannelRule,
    candidate_keys: set[str],
    issues: list[Issue],
    canonical_sources: dict[str, str],
    pending_duplicates: list[tuple[str, str | None, str, str]],
) -> bool:
    channel_id = rule.channel_id
    path = f"channels[{channel_id}]"
    applicability = row.get("applicability", rule.default_applicability)
    if applicability != rule.default_applicability:
        issues.append(Issue("channel.applicability.mismatch", path, "applicability must come from the channel registry"))
    status = row.get("status")
    if status not in CHANNEL_STATUSES:
        issues.append(Issue("channel.status.invalid", path, "channel status is invalid"))
        return False
    coverage = row.get("coverage")
    if not _is_list(coverage):
        issues.append(Issue("coverage.list", path, "coverage must be a list"))
        return False
    if status == "not_applicable":
        _reason_required(row, path, issues)
        if rule.default_applicability == "required":
            issues.append(Issue("channel.required.not_applicable", path, "required channels cannot be marked not applicable"))
    if status in {"completed", "partial"} and not coverage:
        issues.append(Issue("coverage.empty", path, "completed or partial channels need coverage"))

    covered: set[str] = set()
    has_incomplete_coverage = status != "completed"
    for index, item in enumerate(coverage):
        item_path = f"{path}.coverage[{index}]"
        if not _is_mapping(item):
            issues.append(Issue("coverage.mapping", item_path, "coverage item must be a mapping"))
            continue
        mentor_key = item.get("mentor_key")
        if not isinstance(mentor_key, str) or not mentor_key:
            issues.append(Issue("coverage.mentor_key", item_path, "mentor_key is required"))
            continue
        if mentor_key not in candidate_keys:
            issues.append(Issue("coverage.mentor.unknown", item_path, "coverage references an unknown mentor"))
        if mentor_key in covered:
            issues.append(Issue("coverage.mentor.duplicate", item_path, "mentor coverage must be unique within a channel"))
        covered.add(mentor_key)
        mentor_status = item.get("status")
        if mentor_status not in CHANNEL_STATUSES:
            issues.append(Issue("coverage.status.invalid", item_path, "coverage status is invalid"))
        elif mentor_status == "not_applicable":
            _reason_required(item, item_path, issues)
        elif status == "not_applicable":
            issues.append(
                Issue(
                    "coverage.not_applicable.mismatch",
                    item_path,
                    "not applicable channel coverage must use the same status",
                )
            )
        elif mentor_status != "completed":
            has_incomplete_coverage = True
        _validate_observations(item.get("observations"), rule, f"{item_path}.observations", issues, canonical_sources, pending_duplicates)

    if status == "completed" and candidate_keys - covered:
        issues.append(Issue("coverage.incomplete", path, "completed channels must cover the whole candidate census"))
    if status == "completed" and has_incomplete_coverage:
        issues.append(Issue("channel.status.incomplete", path, "completed channel has incomplete mentor coverage"))
    if status == "not_applicable":
        return True
    return status == "completed" and not has_incomplete_coverage


def validate_document(
    audit: Mapping[str, Any],
    screening: Mapping[str, Any],
    screening_bytes: bytes,
    channel_rules: Mapping[str, ChannelRule],
) -> ValidationResult:
    """Validate source binding, configured coverage, and observation lineage."""

    issues: list[Issue] = []
    candidate_keys = _candidate_keys(screening, issues)
    _hash_matches(audit, "screening", _sha256(screening_bytes), issues)
    _hash_matches(audit, "candidate_universe", _candidate_universe_sha256(screening), issues)
    rows = audit.get("channels")
    if not _is_list(rows):
        raise ChannelAuditError([*issues, Issue("channels.list", "channels", "channels must be a list")])

    observed: dict[str, Mapping[str, Any]] = {}
    for index, row in enumerate(rows):
        if not _is_mapping(row):
            issues.append(Issue("channel.mapping", f"channels[{index}]", "channel row must be a mapping"))
            continue
        channel_id = row.get("channel_id")
        if not isinstance(channel_id, str) or not channel_id:
            issues.append(Issue("channel.id", f"channels[{index}]", "channel_id is required"))
        elif channel_id in observed:
            issues.append(Issue("channel.duplicate", f"channels[{index}]", "each configured channel appears once"))
        else:
            observed[channel_id] = row

    canonical_sources: dict[str, str] = {}
    pending_duplicates: list[tuple[str, str | None, str, str]] = []
    complete = True
    for channel_id, rule in channel_rules.items():
        row = observed.get(channel_id)
        if row is None:
            issues.append(Issue("channel.missing", "channels", "a configured channel is absent from the audit"))
            complete = False
            continue
        if not _validate_channel(row, rule, candidate_keys, issues, canonical_sources, pending_duplicates):
            complete = False
    for channel_id in observed:
        if channel_id not in channel_rules:
            issues.append(Issue("channel.unknown", "channels", "audit contains a channel outside the registry"))

    for _, reference, group, path in pending_duplicates:
        if reference is None:
            continue
        canonical_group = canonical_sources.get(reference)
        if canonical_group is None:
            issues.append(Issue("observation.duplicate.reference_unknown", path, "duplicate_of must reference a canonical observation"))
        elif canonical_group != group:
            issues.append(Issue("observation.duplicate.lineage_mismatch", path, "duplicate must retain the canonical lineage"))

    if issues:
        raise ChannelAuditError(issues)
    return ValidationResult(len(candidate_keys), len(channel_rules), "COMPLETE" if complete else "PARTIAL", _sha256(screening_bytes))


def _load_input(path: Path, label: str) -> tuple[Mapping[str, Any], bytes]:
    raw = path.read_bytes()
    document = yaml.safe_load(raw)
    if not _is_mapping(document):
        raise ChannelAuditError([Issue(f"{label}.mapping", label, "YAML document must be a mapping")])
    return document, raw


def _payload(result: ValidationResult, status: str) -> dict[str, object]:
    return {
        "status": status,
        "candidates": result.candidate_count,
        "channels": result.channel_count,
        "research_completeness": result.research_completeness,
        "screening_sha256": result.screening_sha256,
    }


def _emit(result: ValidationResult, status: str, as_json: bool) -> None:
    if as_json:
        print(json.dumps(_payload(result, status), ensure_ascii=False, sort_keys=True))
        return
    prefix = "CHANNEL_AUDIT=PASS" if status == "PASS" else "INCOMPLETE"
    print(
        f"{prefix} candidates={result.candidate_count} channels={result.channel_count} "
        f"research_completeness={result.research_completeness}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("--screening", required=True, type=Path)
    parser.add_argument("--channel-config", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-complete", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        if validate_screening_document is None:
            raise ChannelConfigError("validate_screening.py is required beside this script")
        screening, screening_bytes = _load_input(arguments.screening, "screening")
        validate_screening_document(screening)
        audit, _ = _load_input(arguments.audit, "audit")
        result = validate_document(audit, screening, screening_bytes, load_channel_config(arguments.channel_config))
    except ChannelAuditError as error:
        if arguments.json:
            print(json.dumps({"status": "FAIL", "issues": [item.code for item in error.issues]}, ensure_ascii=False, sort_keys=True))
        else:
            print("CHANNEL_AUDIT=FAIL " + ",".join(item.code for item in error.issues), file=sys.stderr)
        return 1
    except ScreeningValidationError:
        print("CHANNEL_AUDIT=FAIL screening.validation", file=sys.stderr)
        return 1
    except (ChannelConfigError, OSError, yaml.YAMLError, ValueError):
        print("CHANNEL_AUDIT=CONFIG_ERROR", file=sys.stderr)
        return 2
    if arguments.require_complete and result.research_completeness != "COMPLETE":
        _emit(result, "INCOMPLETE", arguments.json)
        return 3
    _emit(result, "PASS", arguments.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
