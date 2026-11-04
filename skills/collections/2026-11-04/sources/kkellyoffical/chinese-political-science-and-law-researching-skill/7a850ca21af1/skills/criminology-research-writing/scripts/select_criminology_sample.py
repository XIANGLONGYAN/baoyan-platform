#!/usr/bin/env python3
"""Select one reproducible CRIM-30/J sample from a complete candidate frame.

The tool is deliberately offline and Python-standard-library-only.  It never
derives classification labels from keywords, titles, abstracts, or prose.
Every included record must carry an auditable per-record reviewer coding with
an honest coder type and evidence level before selection begins.

Exit status:
    0  complete 30-item selection
    1  structurally valid frame, but selection remains provisional
    2  invalid invocation or candidate frame
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse


FRAME_SCHEMA = "criminology-candidate-frame/1.0"
OUTPUT_SCHEMA = "criminology-sample-selection/1.1"
PROTOCOL_VERSION = "CRIM-30J-v1"
SELECTOR_IMPLEMENTATION_VERSION = "1.2"
MANIFEST_TYPE = "complete_candidate_frame"
COMPLETE_YEAR_COUNT = 5
TARGET_PER_YEAR = 6
REPRESENTATIVE_PER_YEAR = 4
DIVERSITY_PER_YEAR = 2
TARGET_TOTAL = COMPLETE_YEAR_COUNT * TARGET_PER_YEAR
MAX_AUTHOR_COUNT = 3
MAX_INSTITUTION_COUNT = 6
MAX_SPECIAL_ISSUE_COUNT = 6
MAX_YEAR_ISSUE_COUNT = 2
DEFAULT_MAX_SEARCH_NODES = 250_000
SPECIAL_ISSUE_TYPES = {"special", "special_issue", "supplement"}
ALLOWED_ISSUE_TYPES = {"regular", *SPECIAL_ISSUE_TYPES}
PLACEHOLDER_RE = re.compile(r"^__[^\n]*__$")
REVIEWER_PRECLASSIFIED = "reviewer_preclassified"
PER_RECORD_REVIEW_MODE = "per_record_review_not_keyword_inference"
CODER_TYPES = ("human", "human_model_assisted", "model_agent")
CODING_EVIDENCE_LEVELS = ("abstract", "full_text")
ARGUMENT_FUNCTION_VALUES = (
    "conceptual_theoretical",
    "crime_situation_measurement",
    "causes_mechanisms",
    "victimization_crime_process",
    "criminal_justice_institutional_operation",
    "prevention_intervention_evaluation",
)
METHOD_PRIMARY_VALUES = (
    "conceptual_normative_historical_comparative",
    "review_bibliometric",
    "structured_document_content",
    "statistics_survey_quantitative",
    "interview_fieldwork_case_process",
    "longitudinal_spatial_network_experimental_evaluation",
)
STRATUM_AXES = (
    ("argumentFunctionPrimary", "argument"),
    ("methodPrimary", "method"),
)
SUPPORTED_MIN_RECORDS = 3
SUPPORTED_MIN_YEARS = 2
SUPPORTED_MIN_AUTHOR_TEAMS = 2
MIN_SELECTED_PER_SUPPORTED_STRATUM = 2
METHOD_COVERAGE_TRIGGER = 4
ARGUMENT_COVERAGE_TRIGGER = 5


def positive_int(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a complete per-article CRIM-30/J candidate frame and "
            "select 4 representative plus 2 pre-coded diversity records per year."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Input contract:
  schemaVersion:        criminology-candidate-frame/1.0
  protocolVersion:      CRIM-30J-v1
  manifestType:         complete_candidate_frame
  candidateFrameStatus: complete

The five-year window must begin on January 1 and end on December 31.  The
issue inventory and its article counts must reconcile with every record.
Every included record needs abstract/full-text eligibility evidence; normative
argumentFunctionPrimary, methodPrimary, and authorTeamId fields; and a
reviewer_preclassified diversityCoding audit even when diversityEligible=false.
That audit must identify coderType as human, human_model_assisted, or
model_agent, and must attest per-record review rather than keyword inference.
Title metadata alone is accepted only for obvious excluded material.
Annual issue quotas are fixed before article selection: six eligible issues
receive one seat each; fewer issues use eligible-count-weighted largest
remainders; more than six use a deterministic hash/eligible-count priority to
choose six distinct issues.  This fixed priority is not described as
probability-proportional sampling.  The thirty records are chosen jointly by
an auditable deficit-weighted construction: fixed issue quotas and declared
author, institution, special-issue, and normative-coverage constraints take
priority, while the deterministic hash rank breaks otherwise equal choices.
The resulting four-record annual representative layer is therefore a
constrained quota layer, not an unconstrained random sample.  The rank is:

  seed = sha256("CRIM-30J-v1|segment|start|end")
  rank = sha256(seed + "|" + articleId)

Diversity labels are assigned only to selected records explicitly marked
diversityEligible=true, exactly two per year.  The selector derives supported argument and method
strata from the complete, pre-coded eligible frame: at least three articles,
two publication years, and two authorTeamId values.  Every supported stratum
must appear at least twice in the formal sample; four supported methods and
five supported argument functions also trigger corresponding distinct-coverage
floors.  User requiredCodes are only additional constraints, so an empty list
cannot disable normative coverage.  The deterministic search never infers a
label.  If the joint construction, diversity pool, fallback search, or constraints prevent
a valid 30-item sample, output is explicitly provisional and cannot be treated
as a formal selection.

Output schema criminology-sample-selection/1.1 includes ordered
selectedArticleIds for binding a private full-text manifest.  Output remains an
allow-listed bibliographic selection report; arbitrary input fields,
abstracts, notes, and full text are never copied to it.
""",
    )
    parser.add_argument("--input", type=Path, help="Complete candidate-frame JSON.")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional selection-report JSON. If omitted, JSON is written to stdout.",
    )
    parser.add_argument(
        "--max-search-nodes",
        type=positive_int,
        default=DEFAULT_MAX_SEARCH_NODES,
        help=(
            "Maximum deterministic fallback-search nodes before a "
            f"provisional result (default: {DEFAULT_MAX_SEARCH_NODES})."
        ),
    )
    parser.add_argument("--self-test", action="store_true", help="Run offline synthetic tests only.")
    args = parser.parse_args(argv)
    if not args.self_test and args.input is None:
        parser.error("--input is required unless --self-test is used")
    return args


def diagnostic(code: str, message: str, **details: Any) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "message": message}
    if details:
        item["details"] = details
    return item


def filled_string(value: Any, *, maximum: int = 2048) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and PLACEHOLDER_RE.fullmatch(value.strip()) is None
    )


def integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def normalized(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def iso_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def http_url(value: Any) -> bool:
    if not filled_string(value):
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def exact_seed(segment: str, start: str, end: str) -> str:
    material = f"{PROTOCOL_VERSION}|{segment}|{start}|{end}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def exact_rank(seed: str, article_id: str) -> str:
    return hashlib.sha256(f"{seed}|{article_id}".encode("utf-8")).hexdigest()


def issue_rank(seed: str, year: int, issue_key: str) -> str:
    material = f"{seed}|issue-quota|{year}|{issue_key}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def derive_issue_quotas(
    year: int,
    inventory: Mapping[str, Mapping[str, Any]],
    seed: str,
) -> tuple[dict[str, int], str, list[dict[str, Any]]]:
    """Allocate six annual seats across issues with eligible articles.

    Six issues receive one seat each.  Fewer issues receive a one-seat base
    plus eligible-count-weighted largest-remainder seats; the formal cap is
    two seats per issue.  A computed quota above two is retained for diagnosis
    but makes the result provisional under the canonical close-read gate.
    More than six issues use a deterministic hash/eligible-count priority and
    select six distinct issues.  That fixed priority is not represented as
    probability-proportional sampling.
    """

    eligible_issues = [
        item
        for item in inventory.values()
        if item["year"] == year and item["eligibleArticleCount"] > 0
    ]
    eligible_issues.sort(key=lambda item: item["issueKey"])
    quotas = {item["issueKey"]: 0 for item in eligible_issues}
    exceptions: list[dict[str, Any]] = []
    issue_count = len(eligible_issues)

    if issue_count == TARGET_PER_YEAR:
        for item in eligible_issues:
            quotas[item["issueKey"]] = 1
        return quotas, "six_eligible_issues_one_each", exceptions

    if issue_count > TARGET_PER_YEAR:
        weighted = sorted(
            eligible_issues,
            key=lambda item: (
                Fraction(
                    int(issue_rank(seed, year, item["issueKey"]), 16) + 1,
                    item["eligibleArticleCount"],
                ),
                issue_rank(seed, year, item["issueKey"]),
                item["issueKey"],
            ),
        )
        for item in weighted[:TARGET_PER_YEAR]:
            quotas[item["issueKey"]] = 1
        return quotas, "deterministic_hash_weight_priority", exceptions

    # Structural validation guarantees at least six eligible records, so an
    # annual frame reaching this function has at least one eligible issue.
    for item in eligible_issues:
        quotas[item["issueKey"]] = 1
    remaining = TARGET_PER_YEAR - issue_count
    total_weight = sum(item["eligibleArticleCount"] for item in eligible_issues)
    shares = {
        item["issueKey"]: Fraction(
            remaining * item["eligibleArticleCount"], total_weight
        )
        for item in eligible_issues
    }
    additional_capacity = {
        item["issueKey"]: min(
            item["eligibleArticleCount"] - 1,
            1 if issue_count >= 3 else TARGET_PER_YEAR - 1,
        )
        for item in eligible_issues
    }
    allocated_extra: dict[str, int] = {}
    for item in eligible_issues:
        key = item["issueKey"]
        floor_share = shares[key].numerator // shares[key].denominator
        allocated_extra[key] = min(floor_share, additional_capacity[key])
        quotas[key] += allocated_extra[key]
    leftover = remaining - sum(allocated_extra.values())
    remainder_order = sorted(
        eligible_issues,
        key=lambda item: (
            -(shares[item["issueKey"]] - int(shares[item["issueKey"]])),
            issue_rank(seed, year, item["issueKey"]),
            item["issueKey"],
        ),
    )
    while leftover:
        progressed = False
        for item in remainder_order:
            key = item["issueKey"]
            if allocated_extra[key] >= additional_capacity[key]:
                continue
            allocated_extra[key] += 1
            quotas[key] += 1
            leftover -= 1
            progressed = True
            if leftover == 0:
                break
        if not progressed:
            raise ValueError(f"eligible issue capacities cannot supply six seats for {year}")

    for key, quota in sorted(quotas.items()):
        if quota > MAX_YEAR_ISSUE_COUNT:
            exceptions.append(
                diagnostic(
                    "hard_issue_cap_unavoidable",
                    "fewer than three eligible issues force a quota above the non-relaxable two-item cap",
                    year=year,
                    issueKey=key,
                    quota=quota,
                    formalSelectionAllowed=False,
                )
            )
    return quotas, "eligible_weighted_largest_remainder", exceptions


def canonical_sha256(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def derive_strata_profile(
    records: Iterable[Mapping[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Summarize only explicit reviewer codes; never derive labels from prose."""

    grouped: dict[str, dict[str, list[Mapping[str, Any]]]] = {
        field: defaultdict(list) for field, _ in STRATUM_AXES
    }
    for record in records:
        if record.get("eligibilityStatus") != "included":
            continue
        for field, _ in STRATUM_AXES:
            value = record.get(field)
            if isinstance(value, str):
                grouped[field][value].append(record)

    profile: dict[str, dict[str, dict[str, Any]]] = {}
    for field, _ in STRATUM_AXES:
        profile[field] = {}
        for value, members in sorted(grouped[field].items()):
            years = sorted(
                {record["year"] for record in members if integer(record.get("year"))}
            )
            teams = {
                record["authorTeamId"]
                for record in members
                if filled_string(record.get("authorTeamId"), maximum=300)
            }
            eligible_count = len(members)
            supported = (
                eligible_count >= SUPPORTED_MIN_RECORDS
                and len(years) >= SUPPORTED_MIN_YEARS
                and len(teams) >= SUPPORTED_MIN_AUTHOR_TEAMS
            )
            profile[field][value] = {
                "eligibleCount": eligible_count,
                "publicationYears": years,
                "publicationYearCount": len(years),
                "authorTeamCount": len(teams),
                "supported": supported,
            }
    return profile


def supported_strata(
    profile: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> dict[str, dict[str, Mapping[str, Any]]]:
    return {
        field: {
            value: details
            for value, details in profile.get(field, {}).items()
            if details.get("supported") is True
        }
        for field, _ in STRATUM_AXES
    }


def coverage_minima(
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> dict[str, int]:
    return {
        "argumentFunctionPrimary": (
            ARGUMENT_COVERAGE_TRIGGER
            if len(supported.get("argumentFunctionPrimary", {}))
            >= ARGUMENT_COVERAGE_TRIGGER
            else 0
        ),
        "methodPrimary": (
            METHOD_COVERAGE_TRIGGER
            if len(supported.get("methodPrimary", {})) >= METHOD_COVERAGE_TRIGGER
            else 0
        ),
    }


def require_string(
    container: Mapping[str, Any],
    key: str,
    location: str,
    errors: list[dict[str, Any]],
    *,
    maximum: int = 2048,
) -> str | None:
    value = container.get(key)
    if not filled_string(value, maximum=maximum):
        errors.append(diagnostic("invalid_field", f"{location}.{key} must be a filled string"))
        return None
    return value.strip()


def validate_candidate_frame(frame: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return structural errors and normalized validation context."""

    errors: list[dict[str, Any]] = []
    context: dict[str, Any] = {}
    if not isinstance(frame, dict):
        return [diagnostic("invalid_root", "candidate-frame JSON root must be an object")], context

    exact_fields = {
        "schemaVersion": FRAME_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "manifestType": MANIFEST_TYPE,
        "candidateFrameStatus": "complete",
    }
    for key, expected in exact_fields.items():
        if frame.get(key) != expected:
            errors.append(
                diagnostic(
                    "invalid_contract",
                    f"{key} must equal {expected!r}",
                    field=key,
                )
            )
    if iso_datetime(frame.get("frozenAt")) is None:
        errors.append(diagnostic("invalid_field", "frozenAt must be an ISO-8601 timestamp with timezone"))

    journal = frame.get("journal")
    if not isinstance(journal, dict):
        errors.append(diagnostic("invalid_field", "journal must be an object"))
        journal = {}
    for key in ("journalCode", "canonicalTitle", "journalLineageId", "journalSegmentId"):
        require_string(journal, key, "journal", errors, maximum=500)
    segment = journal.get("journalSegmentId") if filled_string(journal.get("journalSegmentId"), maximum=500) else None
    context["journal"] = journal
    context["segment"] = segment

    window = frame.get("primaryWindow")
    if not isinstance(window, dict):
        errors.append(diagnostic("invalid_field", "primaryWindow must be an object"))
        window = {}
    start_raw = window.get("start")
    end_raw = window.get("end")
    start = iso_date(start_raw)
    end = iso_date(end_raw)
    if start is None or start.month != 1 or start.day != 1:
        errors.append(diagnostic("invalid_window", "primaryWindow.start must be January 1 of the first complete year"))
    if end is None or end.month != 12 or end.day != 31:
        errors.append(diagnostic("invalid_window", "primaryWindow.end must be December 31 of the fifth complete year"))

    years_raw = window.get("completePublicationYears")
    years: list[int] = []
    if (
        not isinstance(years_raw, list)
        or len(years_raw) != COMPLETE_YEAR_COUNT
        or any(not integer(year) for year in years_raw)
        or len(set(years_raw)) != COMPLETE_YEAR_COUNT
        or years_raw != sorted(years_raw)
    ):
        errors.append(
            diagnostic(
                "invalid_window",
                "completePublicationYears must contain exactly five unique ascending integer years",
            )
        )
    else:
        years = list(years_raw)
    if start is not None and end is not None:
        expected_years = list(range(start.year, end.year + 1))
        if end.year - start.year != COMPLETE_YEAR_COUNT - 1 or years != expected_years:
            errors.append(
                diagnostic(
                    "invalid_window",
                    "window dates and completePublicationYears must describe the same five complete years",
                )
            )
    quota_fields = {
        "targetPerYear": TARGET_PER_YEAR,
        "representativePerYear": REPRESENTATIVE_PER_YEAR,
        "diversityPerYear": DIVERSITY_PER_YEAR,
    }
    for key, expected in quota_fields.items():
        if window.get(key) != expected:
            errors.append(diagnostic("invalid_quota", f"primaryWindow.{key} must equal {expected}"))
    context.update({"window": window, "start": start_raw, "end": end_raw, "years": years})

    attestation = frame.get("completenessAttestation")
    if not isinstance(attestation, dict):
        errors.append(diagnostic("invalid_attestation", "completenessAttestation must be an object"))
        attestation = {}
    required_true = (
        "allIssuesEnumerated",
        "allEligibleResearchArticlesEnumerated",
        "eligibilityDecisionsRecorded",
        "exclusionsDocumented",
        "frozenBeforeRanking",
    )
    for key in required_true:
        if attestation.get(key) is not True:
            errors.append(diagnostic("incomplete_frame", f"completenessAttestation.{key} must be true"))
    require_string(attestation, "attestedBy", "completenessAttestation", errors, maximum=300)
    if iso_datetime(attestation.get("attestedAt")) is None:
        errors.append(
            diagnostic(
                "invalid_attestation",
                "completenessAttestation.attestedAt must be an ISO-8601 timestamp with timezone",
            )
        )

    balance = frame.get("balancePolicy")
    if not isinstance(balance, dict):
        errors.append(diagnostic("invalid_balance_policy", "balancePolicy must be an object"))
        balance = {}
    fixed_caps = {
        "maxPrimaryOrCorrespondingAuthorCount": MAX_AUTHOR_COUNT,
        "maxFirstAuthorInstitutionCount": MAX_INSTITUTION_COUNT,
        "maxSpecialIssueCount": MAX_SPECIAL_ISSUE_COUNT,
        "maxYearIssueCount": MAX_YEAR_ISSUE_COUNT,
    }
    for key, expected in fixed_caps.items():
        if balance.get(key) != expected:
            errors.append(
                diagnostic(
                    "invalid_balance_policy",
                    f"balancePolicy.{key} must equal the CRIM-30/J cap {expected}",
                )
            )
    required_codes_raw = balance.get("requiredCodes")
    required_codes: dict[str, int] = {}
    if not isinstance(required_codes_raw, list):
        errors.append(diagnostic("invalid_balance_policy", "balancePolicy.requiredCodes must be a list"))
    else:
        for index, requirement in enumerate(required_codes_raw):
            location = f"balancePolicy.requiredCodes[{index}]"
            if not isinstance(requirement, dict):
                errors.append(diagnostic("invalid_balance_policy", f"{location} must be an object"))
                continue
            code = require_string(requirement, "code", location, errors, maximum=200)
            minimum = requirement.get("minimumSelected")
            if not integer(minimum) or not 1 <= minimum <= TARGET_TOTAL:
                errors.append(
                    diagnostic(
                        "invalid_balance_policy",
                        f"{location}.minimumSelected must be an integer from 1 through {TARGET_TOTAL}",
                    )
                )
                continue
            if code is not None:
                if code in required_codes:
                    errors.append(diagnostic("invalid_balance_policy", f"duplicate required code: {code}"))
                else:
                    required_codes[code] = minimum
    context["required_codes"] = required_codes

    inventory_raw = frame.get("issueInventory")
    if not isinstance(inventory_raw, list) or not inventory_raw:
        errors.append(diagnostic("invalid_issue_inventory", "issueInventory must be a non-empty list"))
        inventory_raw = []
    inventory: dict[str, dict[str, Any]] = {}
    inventory_years: Counter[int] = Counter()
    for index, item in enumerate(inventory_raw):
        location = f"issueInventory[{index}]"
        if not isinstance(item, dict):
            errors.append(diagnostic("invalid_issue_inventory", f"{location} must be an object"))
            continue
        issue_key = require_string(item, "issueKey", location, errors, maximum=300)
        year = item.get("year")
        if not integer(year) or year not in years:
            errors.append(diagnostic("invalid_issue_inventory", f"{location}.year must be one of the five complete years"))
        else:
            inventory_years[year] += 1
        for key in ("volume", "issue"):
            require_string(item, key, location, errors, maximum=100)
        issue_type = item.get("issueType")
        if issue_type not in ALLOWED_ISSUE_TYPES:
            errors.append(
                diagnostic(
                    "invalid_issue_inventory",
                    f"{location}.issueType must be one of {sorted(ALLOWED_ISSUE_TYPES)}",
                )
            )
        if item.get("enumerationStatus") != "complete":
            errors.append(diagnostic("incomplete_frame", f"{location}.enumerationStatus must equal 'complete'"))
        if not http_url(item.get("tocSourceUrl")):
            errors.append(diagnostic("invalid_issue_inventory", f"{location}.tocSourceUrl must be an HTTP(S) URL"))
        if iso_datetime(item.get("checkedAt")) is None:
            errors.append(diagnostic("invalid_issue_inventory", f"{location}.checkedAt must be a timestamp with timezone"))
        for key in ("candidateRecordCount", "eligibleArticleCount", "excludedArticleCount"):
            value = item.get(key)
            if not integer(value) or value < 0:
                errors.append(diagnostic("invalid_issue_inventory", f"{location}.{key} must be a non-negative integer"))
        candidate_count = item.get("candidateRecordCount")
        eligible_count = item.get("eligibleArticleCount")
        excluded_count = item.get("excludedArticleCount")
        if all(integer(value) and value >= 0 for value in (candidate_count, eligible_count, excluded_count)):
            if candidate_count != eligible_count + excluded_count:
                errors.append(
                    diagnostic(
                        "invalid_issue_inventory",
                        f"{location} candidate count must equal eligible plus excluded counts",
                    )
                )
        if issue_key is not None:
            if issue_key in inventory:
                errors.append(diagnostic("duplicate_issue", f"duplicate issueKey: {issue_key}"))
            else:
                inventory[issue_key] = item
    for year in years:
        if inventory_years[year] == 0:
            errors.append(diagnostic("incomplete_frame", f"issueInventory contains no issue for {year}", year=year))
    context["inventory"] = inventory

    records_raw = frame.get("records")
    if not isinstance(records_raw, list) or not records_raw:
        errors.append(diagnostic("invalid_records", "records must be a non-empty per-article list"))
        records_raw = []
    article_ids: set[str] = set()
    eligible_by_year: Counter[int] = Counter()
    actual_by_issue: Counter[str] = Counter()
    eligible_by_issue: Counter[str] = Counter()
    excluded_by_issue: Counter[str] = Counter()
    valid_records: list[dict[str, Any]] = []
    team_id_to_signature: dict[str, tuple[str, ...]] = {}
    signature_to_team_id: dict[tuple[str, ...], str] = {}

    for index, record in enumerate(records_raw):
        location = f"records[{index}]"
        if not isinstance(record, dict):
            errors.append(diagnostic("invalid_record", f"{location} must be an object"))
            continue
        article_id = require_string(record, "articleId", location, errors, maximum=300)
        if article_id is not None:
            if article_id in article_ids:
                errors.append(diagnostic("duplicate_article", f"duplicate articleId: {article_id}"))
            article_ids.add(article_id)
        record_segment = require_string(record, "journalSegmentId", location, errors, maximum=500)
        if segment is not None and record_segment is not None and record_segment != segment:
            errors.append(
                diagnostic(
                    "mixed_journal_segment",
                    f"{location}.journalSegmentId differs from journal.journalSegmentId",
                    articleId=article_id,
                )
            )
        require_string(record, "title", location, errors, maximum=500)
        authors = record.get("authors")
        if (
            not isinstance(authors, list)
            or not authors
            or any(not filled_string(author, maximum=200) for author in authors)
        ):
            errors.append(diagnostic("invalid_bibliography", f"{location}.authors must be a non-empty list of names"))
            authors = []
        first_author = require_string(record, "firstAuthor", location, errors, maximum=200)
        if authors and first_author is not None and normalized(authors[0]) != normalized(first_author):
            errors.append(diagnostic("invalid_bibliography", f"{location}.firstAuthor must match authors[0]"))
        corresponding = record.get("correspondingAuthor")
        if corresponding is not None and not filled_string(corresponding, maximum=200):
            errors.append(diagnostic("invalid_bibliography", f"{location}.correspondingAuthor must be null or a name"))
        year = record.get("year")
        if not integer(year) or year not in years:
            errors.append(diagnostic("invalid_bibliography", f"{location}.year must be one of the five complete years"))
        for key, maximum in (("volume", 100), ("issue", 100), ("pages", 100), ("articleType", 100)):
            require_string(record, key, location, errors, maximum=maximum)
        print_date = iso_date(record.get("printDate"))
        if print_date is None or (integer(year) and print_date.year != year):
            errors.append(diagnostic("invalid_bibliography", f"{location}.printDate must be an ISO date in record.year"))
        if not http_url(record.get("bibliographicSourceUrl")):
            errors.append(diagnostic("invalid_bibliography", f"{location}.bibliographicSourceUrl must be an HTTP(S) URL"))
        issue_key = require_string(record, "issueKey", location, errors, maximum=300)
        issue_type = record.get("issueType")
        if issue_type not in ALLOWED_ISSUE_TYPES:
            errors.append(
                diagnostic(
                    "invalid_bibliography",
                    f"{location}.issueType must be one of {sorted(ALLOWED_ISSUE_TYPES)}",
                )
            )
        status = record.get("eligibilityStatus")
        if status not in {"included", "excluded"}:
            errors.append(diagnostic("invalid_eligibility", f"{location}.eligibilityStatus must be included or excluded"))
        evidence_level = record.get("eligibilityEvidenceLevel")
        allowed_evidence_levels = (
            {"abstract", "full_text"}
            if status == "included"
            else {"title_metadata", "abstract", "full_text"}
        )
        if evidence_level not in allowed_evidence_levels:
            errors.append(
                diagnostic(
                    "insufficient_eligibility_evidence",
                    (
                        f"{location}.eligibilityEvidenceLevel must be abstract or full_text"
                        if status == "included"
                        else (
                            f"{location}.eligibilityEvidenceLevel must be title_metadata, "
                            "abstract, or full_text"
                        )
                    ),
                )
            )
        if not http_url(record.get("eligibilityEvidenceUrl")):
            errors.append(
                diagnostic(
                    "insufficient_eligibility_evidence",
                    f"{location}.eligibilityEvidenceUrl must be an HTTP(S) URL",
                )
            )
        if iso_datetime(record.get("eligibilityCheckedAt")) is None:
            errors.append(
                diagnostic(
                    "insufficient_eligibility_evidence",
                    f"{location}.eligibilityCheckedAt must be a timestamp with timezone",
                )
            )
        if issue_key is not None:
            actual_by_issue[issue_key] += 1
            issue_item = inventory.get(issue_key)
            if issue_item is None:
                errors.append(diagnostic("unknown_issue", f"{location}.issueKey is absent from issueInventory"))
            else:
                comparisons = (("year", year), ("volume", record.get("volume")), ("issue", record.get("issue")), ("issueType", issue_type))
                for key, record_value in comparisons:
                    if issue_item.get(key) != record_value:
                        errors.append(
                            diagnostic(
                                "issue_mismatch",
                                f"{location}.{key} does not match issueInventory",
                                issueKey=issue_key,
                            )
                        )
        if status == "included":
            if integer(year):
                eligible_by_year[year] += 1
            if issue_key is not None:
                eligible_by_issue[issue_key] += 1
            require_string(record, "firstAuthorInstitution", location, errors, maximum=500)
            argument_function = record.get("argumentFunctionPrimary")
            if argument_function not in ARGUMENT_FUNCTION_VALUES:
                errors.append(
                    diagnostic(
                        "invalid_argument_function_primary",
                        (
                            f"{location}.argumentFunctionPrimary must be one of "
                            f"{list(ARGUMENT_FUNCTION_VALUES)}"
                        ),
                    )
                )
            method_primary = record.get("methodPrimary")
            if method_primary not in METHOD_PRIMARY_VALUES:
                errors.append(
                    diagnostic(
                        "invalid_method_primary",
                        (
                            f"{location}.methodPrimary must be one of "
                            f"{list(METHOD_PRIMARY_VALUES)}"
                        ),
                    )
                )
            author_team_id = require_string(
                record, "authorTeamId", location, errors, maximum=300
            )
            if author_team_id is not None and authors:
                team_signature = tuple(sorted({normalized(author) for author in authors}))
                prior_signature = team_id_to_signature.get(author_team_id)
                if prior_signature is not None and prior_signature != team_signature:
                    errors.append(
                        diagnostic(
                            "inconsistent_author_team_id",
                            f"{location}.authorTeamId is assigned to a different author team",
                            authorTeamId=author_team_id,
                        )
                    )
                prior_team_id = signature_to_team_id.get(team_signature)
                if prior_team_id is not None and prior_team_id != author_team_id:
                    errors.append(
                        diagnostic(
                            "inconsistent_author_team_id",
                            f"{location} assigns a second authorTeamId to the same author team",
                            authorTeamId=author_team_id,
                            expectedAuthorTeamId=prior_team_id,
                        )
                    )
                team_id_to_signature.setdefault(author_team_id, team_signature)
                signature_to_team_id.setdefault(team_signature, author_team_id)
            if not isinstance(record.get("diversityEligible"), bool):
                errors.append(
                    diagnostic(
                        "uncoded_diversity_pool",
                        f"{location}.diversityEligible must be an explicit boolean",
                    )
                )
            codes = record.get("balanceCodes")
            if (
                not isinstance(codes, list)
                or any(not filled_string(code, maximum=200) for code in codes)
                or len(codes) != len(set(codes))
            ):
                errors.append(diagnostic("invalid_balance_codes", f"{location}.balanceCodes must be a unique string list"))
                codes = []
            coding = record.get("diversityCoding")
            if not isinstance(coding, dict):
                errors.append(diagnostic("uncoded_diversity_pool", f"{location}.diversityCoding must be an object"))
            else:
                if coding.get("status") != REVIEWER_PRECLASSIFIED:
                    errors.append(
                        diagnostic(
                            "uncoded_diversity_pool",
                            (
                                f"{location}.diversityCoding.status must equal "
                                f"{REVIEWER_PRECLASSIFIED!r}; do not label model review as human"
                            ),
                        )
                    )
                coder_type = coding.get("coderType")
                if coder_type not in CODER_TYPES:
                    errors.append(
                        diagnostic(
                            "invalid_coder_type",
                            (
                                f"{location}.diversityCoding.coderType must be one of "
                                f"{list(CODER_TYPES)}"
                            ),
                        )
                    )
                require_string(coding, "codedBy", f"{location}.diversityCoding", errors, maximum=300)
                if iso_datetime(coding.get("codedAt")) is None:
                    errors.append(
                        diagnostic(
                            "uncoded_diversity_pool",
                            f"{location}.diversityCoding.codedAt must be a timestamp with timezone",
                        )
                    )
                coding_evidence = coding.get("evidenceLevel")
                if coding_evidence not in CODING_EVIDENCE_LEVELS:
                    errors.append(
                        diagnostic(
                            "invalid_coding_evidence",
                            (
                                f"{location}.diversityCoding.evidenceLevel must be one of "
                                f"{list(CODING_EVIDENCE_LEVELS)}"
                            ),
                        )
                    )
                elif evidence_level == "abstract" and coding_evidence == "full_text":
                    errors.append(
                        diagnostic(
                            "coding_evidence_exceeds_source",
                            (
                                f"{location}.diversityCoding cannot claim full_text review "
                                "when eligibility evidence is abstract-only"
                            ),
                        )
                    )
                if coding.get("reviewMode") != PER_RECORD_REVIEW_MODE:
                    errors.append(
                        diagnostic(
                            "keyword_inference_not_attested",
                            (
                                f"{location}.diversityCoding.reviewMode must equal "
                                f"{PER_RECORD_REVIEW_MODE!r}"
                            ),
                        )
                    )
        elif status == "excluded":
            if issue_key is not None:
                excluded_by_issue[issue_key] += 1
            reasons = record.get("exclusionReasons")
            if (
                not isinstance(reasons, list)
                or not reasons
                or any(not filled_string(reason, maximum=500) for reason in reasons)
            ):
                errors.append(diagnostic("invalid_eligibility", f"{location}.exclusionReasons must explain exclusion"))
        valid_records.append(record)

    for year in years:
        if eligible_by_year[year] < TARGET_PER_YEAR:
            errors.append(
                diagnostic(
                    "insufficient_eligible_articles",
                    f"{year} has fewer than {TARGET_PER_YEAR} eligible research articles",
                    year=year,
                    eligibleCount=eligible_by_year[year],
                )
            )
    for issue_key, item in inventory.items():
        declared = {
            "candidateRecordCount": actual_by_issue[issue_key],
            "eligibleArticleCount": eligible_by_issue[issue_key],
            "excludedArticleCount": excluded_by_issue[issue_key],
        }
        for key, actual in declared.items():
            if item.get(key) != actual:
                errors.append(
                    diagnostic(
                        "issue_count_mismatch",
                        f"issueInventory count does not reconcile for {issue_key}",
                        issueKey=issue_key,
                        field=key,
                        declared=item.get(key),
                        actual=actual,
                    )
                )

    context["records"] = valid_records
    context["eligible_by_year"] = eligible_by_year
    strata_profile = derive_strata_profile(valid_records)
    context["strata_profile"] = strata_profile
    context["supported_strata"] = supported_strata(strata_profile)
    context["coverage_minima"] = coverage_minima(context["supported_strata"])
    return errors, context


def record_authors(record: Mapping[str, Any]) -> set[str]:
    names = {normalized(record["firstAuthor"])}
    corresponding = record.get("correspondingAuthor")
    if isinstance(corresponding, str) and corresponding.strip():
        names.add(normalized(corresponding))
    return names


def balance_counts(records: Iterable[Mapping[str, Any]]) -> dict[str, Counter[Any]]:
    counts: dict[str, Counter[Any]] = {
        "author": Counter(),
        "institution": Counter(),
        "issue": Counter(),
        "special": Counter(),
        "code": Counter(),
        "argument": Counter(),
        "method": Counter(),
    }
    for record in records:
        for author in record_authors(record):
            counts["author"][author] += 1
        counts["institution"][normalized(record["firstAuthorInstitution"])] += 1
        counts["issue"][(record["year"], record["issueKey"])] += 1
        if record["issueType"] in SPECIAL_ISSUE_TYPES:
            counts["special"]["all"] += 1
        for code in record.get("balanceCodes", []):
            counts["code"][code] += 1
        counts["argument"][record["argumentFunctionPrimary"]] += 1
        counts["method"][record["methodPrimary"]] += 1
    return counts


def add_record_counts(
    counts: Mapping[str, Counter[Any]], record: Mapping[str, Any]
) -> dict[str, Counter[Any]]:
    updated = {key: Counter(value) for key, value in counts.items()}
    for author in record_authors(record):
        updated["author"][author] += 1
    updated["institution"][normalized(record["firstAuthorInstitution"])] += 1
    updated["issue"][(record["year"], record["issueKey"])] += 1
    if record["issueType"] in SPECIAL_ISSUE_TYPES:
        updated["special"]["all"] += 1
    for code in record.get("balanceCodes", []):
        updated["code"][code] += 1
    updated["argument"][record["argumentFunctionPrimary"]] += 1
    updated["method"][record["methodPrimary"]] += 1
    return updated


def hard_caps_satisfied(
    counts: Mapping[str, Counter[Any]], issue_quotas: Mapping[tuple[int, str], int]
) -> bool:
    return (
        max(counts["author"].values(), default=0) <= MAX_AUTHOR_COUNT
        and max(counts["institution"].values(), default=0) <= MAX_INSTITUTION_COUNT
        and all(
            count <= issue_quotas.get(issue, 0)
            for issue, count in counts["issue"].items()
        )
        and counts["special"]["all"] <= MAX_SPECIAL_ISSUE_COUNT
    )


def constraint_diagnostics(
    records: Sequence[Mapping[str, Any]],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
    issue_quotas: Mapping[tuple[int, str], int],
    *,
    require_exact_issue_quotas: bool,
) -> list[dict[str, Any]]:
    counts = balance_counts(records)
    findings: list[dict[str, Any]] = []
    for author, count in sorted(counts["author"].items()):
        if count > MAX_AUTHOR_COUNT:
            findings.append(
                diagnostic(
                    "author_cap_exceeded",
                    "a first/corresponding author exceeds the fixed cap",
                    normalizedAuthor=author,
                    selectedCount=count,
                    cap=MAX_AUTHOR_COUNT,
                )
            )
    for institution, count in sorted(counts["institution"].items()):
        if count > MAX_INSTITUTION_COUNT:
            findings.append(
                diagnostic(
                    "institution_cap_exceeded",
                    "a first-author institution exceeds the fixed cap",
                    normalizedInstitution=institution,
                    selectedCount=count,
                    cap=MAX_INSTITUTION_COUNT,
                )
            )
    for (year, issue_key), count in sorted(counts["issue"].items()):
        quota = issue_quotas.get((year, issue_key), 0)
        if count > quota:
            findings.append(
                diagnostic(
                    "issue_quota_exceeded",
                    "a year/issue exceeds its deterministic annual quota",
                    year=year,
                    issueKey=issue_key,
                    selectedCount=count,
                    quota=quota,
                )
            )
    if require_exact_issue_quotas:
        for (year, issue_key), quota in sorted(issue_quotas.items()):
            actual = counts["issue"][(year, issue_key)]
            if actual != quota:
                findings.append(
                    diagnostic(
                        "issue_quota_not_filled",
                        "a year/issue does not exactly fill its deterministic annual quota",
                        year=year,
                        issueKey=issue_key,
                        selectedCount=actual,
                        quota=quota,
                    )
                )
    if counts["special"]["all"] > MAX_SPECIAL_ISSUE_COUNT:
        findings.append(
            diagnostic(
                "special_issue_cap_exceeded",
                "special/supplement records exceed the fixed cap",
                selectedCount=counts["special"]["all"],
                cap=MAX_SPECIAL_ISSUE_COUNT,
            )
        )
    for code, minimum in sorted(required_codes.items()):
        actual = counts["code"][code]
        if actual < minimum:
            findings.append(
                diagnostic(
                    "required_code_shortfall",
                    "a user-declared balance code is under its minimum",
                    code=code,
                    selectedCount=actual,
                    minimumSelected=minimum,
                )
            )
    for field, counter_key in STRATUM_AXES:
        field_supported = supported.get(field, {})
        for value in sorted(field_supported):
            actual = counts[counter_key][value]
            if actual < MIN_SELECTED_PER_SUPPORTED_STRATUM:
                findings.append(
                    diagnostic(
                        f"supported_{counter_key}_stratum_shortfall",
                        "a frame-supported normative stratum is under its fixed minimum",
                        field=field,
                        value=value,
                        selectedCount=actual,
                        minimumSelected=MIN_SELECTED_PER_SUPPORTED_STRATUM,
                        supportEvidence=field_supported[value],
                    )
                )
        minimum_coverage = minimum_distinct.get(field, 0)
        selected_supported_values = sorted(
            value for value in field_supported if counts[counter_key][value] > 0
        )
        if minimum_coverage and len(selected_supported_values) < minimum_coverage:
            findings.append(
                diagnostic(
                    f"supported_{counter_key}_coverage_shortfall",
                    "the sample does not meet the triggered distinct-stratum coverage floor",
                    field=field,
                    selectedSupportedValues=selected_supported_values,
                    selectedDistinctCount=len(selected_supported_values),
                    minimumDistinct=minimum_coverage,
                    supportedDistinctCount=len(field_supported),
                )
            )
    return findings


def pair_options(pool: Sequence[Mapping[str, Any]]) -> Iterable[tuple[Mapping[str, Any], Mapping[str, Any]]]:
    return itertools.combinations(pool, DIVERSITY_PER_YEAR)


def diversity_pair_priority(
    pair: Sequence[Mapping[str, Any]],
    counts: Mapping[str, Counter[Any]],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
) -> tuple[Any, ...]:
    """Rank a diversity pair by auditable deficit reduction, then hash rank.

    This is only a search-order heuristic.  It never creates or changes a
    classification label, and the terminal constraint checks remain exact.
    Prioritising already-reviewed rare strata avoids spending the node budget
    on thousands of ordinary pairs before testing an obviously useful one.
    """

    simulated = {key: Counter(value) for key, value in counts.items()}
    deficit_reduction = 0
    distinct_reduction = 0
    for record in pair:
        for code in record.get("balanceCodes", []):
            minimum = required_codes.get(code, 0)
            if simulated["code"][code] < minimum:
                deficit_reduction += 1
            simulated["code"][code] += 1
        for field, counter_key in STRATUM_AXES:
            value = record[field]
            if value not in supported.get(field, {}):
                continue
            before = simulated[counter_key][value]
            if before < MIN_SELECTED_PER_SUPPORTED_STRATUM:
                deficit_reduction += 1
            if before == 0 and minimum_distinct.get(field, 0):
                distinct_reduction += 1
            simulated[counter_key][value] += 1

    stable = tuple(
        component
        for record in pair
        for component in (record["_randomRank"], record["articleId"])
    )
    return (-deficit_reduction, -distinct_reduction, *stable)


def search_diversity(
    years: Sequence[int],
    pools: Mapping[int, Sequence[Mapping[str, Any]]],
    representatives: Sequence[Mapping[str, Any]],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
    issue_quotas: Mapping[tuple[int, str], int],
    max_nodes: int,
) -> tuple[list[Mapping[str, Any]] | None, int, bool]:
    """Find the lexicographically first ranked feasible set of yearly pairs."""

    initial_counts = balance_counts(representatives)
    if not hard_caps_satisfied(initial_counts, issue_quotas):
        return None, 0, False
    nodes = 0
    exhausted = False

    def visit(
        year_index: int,
        selected: list[Mapping[str, Any]],
        counts: Mapping[str, Counter[Any]],
    ) -> list[Mapping[str, Any]] | None:
        nonlocal nodes, exhausted
        if year_index == len(years):
            exact_issues = all(
                counts["issue"][(year, issue_key)] == quota
                for (year, issue_key), quota in issue_quotas.items()
            )
            if exact_issues and all(
                counts["code"][code] >= minimum
                for code, minimum in required_codes.items()
            ) and all(
                counts[counter_key][value] >= MIN_SELECTED_PER_SUPPORTED_STRATUM
                for field, counter_key in STRATUM_AXES
                for value in supported.get(field, {})
            ) and all(
                not minimum_distinct.get(field, 0)
                or sum(
                    counts[counter_key][value] > 0
                    for value in supported.get(field, {})
                )
                >= minimum_distinct[field]
                for field, counter_key in STRATUM_AXES
            ):
                return list(selected)
            return None

        remaining_slots = (len(years) - year_index) * DIVERSITY_PER_YEAR
        for code, minimum in required_codes.items():
            if counts["code"][code] + remaining_slots < minimum:
                return None
        for field, counter_key in STRATUM_AXES:
            field_supported = supported.get(field, {})
            for value in field_supported:
                if (
                    counts[counter_key][value] + remaining_slots
                    < MIN_SELECTED_PER_SUPPORTED_STRATUM
                ):
                    return None
            minimum_coverage = minimum_distinct.get(field, 0)
            if minimum_coverage:
                covered = sum(
                    counts[counter_key][value] > 0 for value in field_supported
                )
                uncovered = len(field_supported) - covered
                if covered + min(remaining_slots, uncovered) < minimum_coverage:
                    return None

        year = years[year_index]
        options = list(pair_options(pools[year]))
        options.sort(
            key=lambda pair: diversity_pair_priority(
                pair,
                counts,
                required_codes,
                supported,
                minimum_distinct,
            )
        )
        for pair in options:
            nodes += 1
            if nodes > max_nodes:
                exhausted = True
                return None
            next_counts = counts
            feasible = True
            for record in pair:
                next_counts = add_record_counts(next_counts, record)
                if not hard_caps_satisfied(next_counts, issue_quotas):
                    feasible = False
                    break
            if not feasible:
                continue
            result = visit(year_index + 1, selected + list(pair), next_counts)
            if result is not None:
                return result
            if exhausted:
                return None
        return None

    return visit(0, [], initial_counts), nodes, exhausted


def build_annual_configurations(
    year: int,
    yearly: Sequence[Mapping[str, Any]],
    quotas: Mapping[str, int],
    issue_quotas: Mapping[tuple[int, str], int],
) -> list[dict[str, Any]]:
    """Enumerate six-item annual configurations with exactly two diversity seats.

    Choosing the four representative records before deciding which two issue
    seats must carry diversity can make an otherwise feasible frame fail.  The
    annual configuration keeps the same design but decides the two layers
    jointly: two pre-coded diversity records occupy two quota seats, and the
    remaining four seats receive the lowest-ranked records left in their
    issues.  No prose or keyword inference occurs here.
    """

    active_quotas = {
        issue_key: quota for issue_key, quota in quotas.items() if quota > 0
    }
    if sum(active_quotas.values()) != TARGET_PER_YEAR:
        return []
    by_issue: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in yearly:
        if record["issueKey"] in active_quotas:
            by_issue[record["issueKey"]].append(record)
    for records in by_issue.values():
        records.sort(key=lambda item: (item["_randomRank"], item["articleId"]))

    seats = [
        issue_key
        for issue_key, quota in sorted(active_quotas.items())
        for _ in range(quota)
    ]
    allocations = sorted(
        {
            tuple(sorted((seats[left], seats[right])))
            for left, right in itertools.combinations(range(len(seats)), 2)
        }
    )
    configurations: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()

    for allocation in allocations:
        diversity_by_issue = Counter(allocation)
        if allocation[0] == allocation[1]:
            diversity_pool = [
                record
                for record in by_issue.get(allocation[0], [])
                if record["diversityEligible"] is True
            ]
            diversity_pairs: Iterable[tuple[Mapping[str, Any], Mapping[str, Any]]] = (
                itertools.combinations(diversity_pool, DIVERSITY_PER_YEAR)
            )
        else:
            left_pool = [
                record
                for record in by_issue.get(allocation[0], [])
                if record["diversityEligible"] is True
            ]
            right_pool = [
                record
                for record in by_issue.get(allocation[1], [])
                if record["diversityEligible"] is True
            ]
            diversity_pairs = itertools.product(left_pool, right_pool)

        for raw_pair in diversity_pairs:
            diversity = sorted(
                raw_pair,
                key=lambda item: (item["_randomRank"], item["articleId"]),
            )
            diversity_ids = {record["articleId"] for record in diversity}
            if len(diversity_ids) != DIVERSITY_PER_YEAR:
                continue
            representatives: list[Mapping[str, Any]] = []
            feasible = True
            for issue_key, quota in sorted(active_quotas.items()):
                needed = quota - diversity_by_issue[issue_key]
                remaining = [
                    record
                    for record in by_issue.get(issue_key, [])
                    if record["articleId"] not in diversity_ids
                ]
                if needed < 0 or len(remaining) < needed:
                    feasible = False
                    break
                representatives.extend(remaining[:needed])
            if not feasible or len(representatives) != REPRESENTATIVE_PER_YEAR:
                continue
            representatives.sort(
                key=lambda item: (item["_randomRank"], item["articleId"])
            )
            all_records = representatives + diversity
            if len({record["articleId"] for record in all_records}) != TARGET_PER_YEAR:
                continue
            counts = balance_counts(all_records)
            if not hard_caps_satisfied(counts, issue_quotas):
                continue
            identity = (
                tuple(record["articleId"] for record in representatives),
                tuple(record["articleId"] for record in diversity),
            )
            if identity in seen:
                continue
            seen.add(identity)
            rank_key = tuple(
                component
                for layer, records in (
                    ("0", representatives),
                    ("1", diversity),
                )
                for record in records
                for component in (layer, record["_randomRank"], record["articleId"])
            )
            configurations.append(
                {
                    "year": year,
                    "representatives": representatives,
                    "diversity": diversity,
                    "records": all_records,
                    "rankKey": rank_key,
                }
            )

    configurations.sort(key=lambda item: item["rankKey"])
    return configurations


def annual_configuration_priority(
    configuration: Mapping[str, Any],
    counts: Mapping[str, Counter[Any]],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
) -> tuple[Any, ...]:
    simulated = counts
    for record in configuration["records"]:
        simulated = add_record_counts(simulated, record)
    institution_pressure = (
        max(simulated["institution"].values(), default=0),
        sum(value * value for value in simulated["institution"].values()),
    )
    author_pressure = (
        max(simulated["author"].values(), default=0),
        sum(value * value for value in simulated["author"].values()),
    )
    coverage_key = diversity_pair_priority(
        configuration["records"],
        counts,
        required_codes,
        supported,
        minimum_distinct,
    )
    return (
        coverage_key[0],
        institution_pressure[0],
        institution_pressure[1],
        author_pressure[0],
        coverage_key[1],
        author_pressure[1],
        *configuration["rankKey"],
    )


def search_annual_configurations(
    years: Sequence[int],
    options: Mapping[int, Sequence[Mapping[str, Any]]],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
    issue_quotas: Mapping[tuple[int, str], int],
    max_nodes: int,
) -> tuple[list[Mapping[str, Any]] | None, int, bool]:
    """Find the deterministic first globally feasible annual configuration set."""

    nodes = 0
    exhausted = False
    initial_counts = balance_counts(())

    def visit(
        year_index: int,
        selected: list[Mapping[str, Any]],
        counts: Mapping[str, Counter[Any]],
    ) -> list[Mapping[str, Any]] | None:
        nonlocal nodes, exhausted
        if year_index == len(years):
            findings = constraint_diagnostics(
                [
                    record
                    for configuration in selected
                    for record in configuration["records"]
                ],
                required_codes,
                supported,
                minimum_distinct,
                issue_quotas,
                require_exact_issue_quotas=True,
            )
            return list(selected) if not findings else None

        remaining_slots = (len(years) - year_index) * TARGET_PER_YEAR
        for code, minimum in required_codes.items():
            if counts["code"][code] + remaining_slots < minimum:
                return None
        for field, counter_key in STRATUM_AXES:
            field_supported = supported.get(field, {})
            for value in field_supported:
                if (
                    counts[counter_key][value] + remaining_slots
                    < MIN_SELECTED_PER_SUPPORTED_STRATUM
                ):
                    return None
            minimum_coverage = minimum_distinct.get(field, 0)
            if minimum_coverage:
                covered = sum(
                    counts[counter_key][value] > 0 for value in field_supported
                )
                uncovered = len(field_supported) - covered
                if covered + min(remaining_slots, uncovered) < minimum_coverage:
                    return None

        year = years[year_index]
        ranked_options = sorted(
            options[year],
            key=lambda item: annual_configuration_priority(
                item,
                counts,
                required_codes,
                supported,
                minimum_distinct,
            ),
        )
        for configuration in ranked_options:
            nodes += 1
            if nodes > max_nodes:
                exhausted = True
                return None
            next_counts = counts
            feasible = True
            for record in configuration["records"]:
                next_counts = add_record_counts(next_counts, record)
                if not hard_caps_satisfied(next_counts, issue_quotas):
                    feasible = False
                    break
            if not feasible:
                continue
            result = visit(year_index + 1, selected + [configuration], next_counts)
            if result is not None:
                return result
            if exhausted:
                return None
        return None

    return visit(0, [], initial_counts), nodes, exhausted


def constructive_selection(
    years: Sequence[int],
    eligible: Sequence[Mapping[str, Any]],
    annual_issue_quotas: Mapping[int, Mapping[str, int]],
    issue_quotas: Mapping[tuple[int, str], int],
    required_codes: Mapping[str, int],
    supported: Mapping[str, Mapping[str, Mapping[str, Any]]],
    minimum_distinct: Mapping[str, int],
) -> tuple[list[dict[str, Any]] | None, int]:
    """Build one deterministic feasible sample before invoking exponential search.

    The construction considers all still-open issue seats together.  It gives
    priority to explicit, reviewer-coded deficits and to avoiding concentration,
    then uses within-issue/hash rank as a stable tie breaker.  Every candidate is
    checked against the same terminal constraints; no labels are inferred here.
    """

    active = [
        record
        for record in eligible
        if annual_issue_quotas.get(record["year"], {}).get(record["issueKey"], 0)
        > 0
    ]
    axis_frequency: dict[str, Counter[str]] = {
        field: Counter(record[field] for record in active)
        for field, _ in STRATUM_AXES
    }
    code_frequency = Counter(
        code for record in active for code in record.get("balanceCodes", [])
    )
    issue_records: dict[tuple[int, str], list[Mapping[str, Any]]] = defaultdict(list)
    for record in active:
        issue_records[(record["year"], record["issueKey"])].append(record)
    within_issue_position: dict[str, int] = {}
    for records in issue_records.values():
        records.sort(key=lambda item: (item["_randomRank"], item["articleId"]))
        within_issue_position.update(
            {record["articleId"]: index for index, record in enumerate(records)}
        )

    selected: list[Mapping[str, Any]] = []
    selected_ids: set[str] = set()
    counts = balance_counts(())
    evaluations = 0

    def individually_feasible(
        record: Mapping[str, Any], trial_counts: Mapping[str, Counter[Any]]
    ) -> bool:
        if record["articleId"] in selected_ids:
            return False
        return hard_caps_satisfied(add_record_counts(trial_counts, record), issue_quotas)

    def future_seats_remain_feasible(
        trial_counts: Mapping[str, Counter[Any]], trial_id: str
    ) -> bool:
        for (year, issue_key), quota in issue_quotas.items():
            remaining = quota - trial_counts["issue"][(year, issue_key)]
            if remaining <= 0:
                continue
            available = sum(
                record["articleId"] != trial_id
                and record["articleId"] not in selected_ids
                and individually_feasible(record, trial_counts)
                for record in issue_records.get((year, issue_key), [])
            )
            if available < remaining:
                return False

        for year in years:
            already_diverse = sum(
                record["year"] == year and record["diversityEligible"] is True
                for record in selected
            )
            trial_record = next(
                (record for record in active if record["articleId"] == trial_id),
                None,
            )
            if (
                trial_record is not None
                and trial_record["year"] == year
                and trial_record["diversityEligible"] is True
            ):
                already_diverse += 1
            remaining_diverse_capacity = 0
            for issue_key, quota in annual_issue_quotas[year].items():
                remaining = quota - trial_counts["issue"][(year, issue_key)]
                if remaining <= 0:
                    continue
                available = sum(
                    record["articleId"] != trial_id
                    and record["articleId"] not in selected_ids
                    and record["diversityEligible"] is True
                    and individually_feasible(record, trial_counts)
                    for record in issue_records.get((year, issue_key), [])
                )
                remaining_diverse_capacity += min(remaining, available)
            if already_diverse + remaining_diverse_capacity < DIVERSITY_PER_YEAR:
                return False
        return True

    def priority(record: Mapping[str, Any]) -> tuple[Any, ...]:
        deficit_units = 0
        rarity_gain = Fraction(0, 1)
        for code in record.get("balanceCodes", []):
            if counts["code"][code] < required_codes.get(code, 0):
                deficit_units += 1
                rarity_gain += Fraction(4, max(code_frequency[code], 1))
        for field, counter_key in STRATUM_AXES:
            value = record[field]
            if value not in supported.get(field, {}):
                continue
            frequency = max(axis_frequency[field][value], 1)
            if counts[counter_key][value] < MIN_SELECTED_PER_SUPPORTED_STRATUM:
                deficit_units += 1
                rarity_gain += Fraction(2, frequency)
            covered = sum(
                counts[counter_key][candidate] > 0
                for candidate in supported.get(field, {})
            )
            if (
                counts[counter_key][value] == 0
                and covered < minimum_distinct.get(field, 0)
            ):
                deficit_units += 1
                rarity_gain += Fraction(1, frequency)

        year = record["year"]
        selected_diverse = sum(
            item["year"] == year and item["diversityEligible"] is True
            for item in selected
        )
        diversity_need = int(
            record["diversityEligible"] is True
            and selected_diverse < DIVERSITY_PER_YEAR
        )
        institution = normalized(record["firstAuthorInstitution"])
        author_pressure = max(
            (counts["author"][author] for author in record_authors(record)),
            default=0,
        )
        issue = (year, record["issueKey"])
        issue_remaining = issue_quotas[issue] - counts["issue"][issue]
        issue_available = sum(
            item["articleId"] not in selected_ids
            for item in issue_records[issue]
        )
        return (
            -deficit_units,
            -rarity_gain,
            -diversity_need,
            counts["institution"][institution],
            author_pressure,
            Fraction(issue_available, max(issue_remaining, 1)),
            within_issue_position[record["articleId"]],
            record["_randomRank"],
            record["articleId"],
        )

    while len(selected) < TARGET_TOTAL:
        candidates: list[tuple[tuple[Any, ...], Mapping[str, Any], dict[str, Counter[Any]]]] = []
        for record in active:
            if record["articleId"] in selected_ids:
                continue
            issue = (record["year"], record["issueKey"])
            if counts["issue"][issue] >= issue_quotas[issue]:
                continue
            trial_counts = add_record_counts(counts, record)
            evaluations += 1
            if not hard_caps_satisfied(trial_counts, issue_quotas):
                continue
            if not future_seats_remain_feasible(trial_counts, record["articleId"]):
                continue
            candidates.append((priority(record), record, trial_counts))
        if not candidates:
            return None, evaluations
        _, chosen, counts = min(candidates, key=lambda item: item[0])
        selected.append(chosen)
        selected_ids.add(chosen["articleId"])

    findings = constraint_diagnostics(
        selected,
        required_codes,
        supported,
        minimum_distinct,
        issue_quotas,
        require_exact_issue_quotas=True,
    )
    if findings:
        return None, evaluations

    final_counts = balance_counts(selected)
    configurations: list[dict[str, Any]] = []
    for year in years:
        year_records = [record for record in selected if record["year"] == year]
        diversity_pool = [
            record for record in year_records if record["diversityEligible"] is True
        ]
        if len(diversity_pool) < DIVERSITY_PER_YEAR:
            return None, evaluations

        def label_priority(record: Mapping[str, Any]) -> tuple[Any, ...]:
            indispensable = sum(
                final_counts["code"][code] <= required_codes.get(code, 0)
                for code in record.get("balanceCodes", [])
                if code in required_codes
            )
            rarity = Fraction(0, 1)
            for field, counter_key in STRATUM_AXES:
                value = record[field]
                if value in supported.get(field, {}):
                    if final_counts[counter_key][value] <= MIN_SELECTED_PER_SUPPORTED_STRATUM:
                        indispensable += 1
                    rarity += Fraction(1, max(axis_frequency[field][value], 1))
            return (
                -indispensable,
                -rarity,
                record["_randomRank"],
                record["articleId"],
            )

        diversity = sorted(diversity_pool, key=label_priority)[:DIVERSITY_PER_YEAR]
        diversity_ids = {record["articleId"] for record in diversity}
        representatives = [
            record for record in year_records if record["articleId"] not in diversity_ids
        ]
        representatives.sort(key=lambda item: (item["_randomRank"], item["articleId"]))
        diversity.sort(key=lambda item: (item["_randomRank"], item["articleId"]))
        configurations.append(
            {
                "year": year,
                "representatives": representatives,
                "diversity": diversity,
                "records": representatives + diversity,
                "rankKey": tuple(
                    component
                    for layer, records in (("0", representatives), ("1", diversity))
                    for record in records
                    for component in (layer, record["_randomRank"], record["articleId"])
                ),
            }
        )
    return configurations, evaluations


def safe_record(record: Mapping[str, Any], layer: str) -> dict[str, Any]:
    """Copy only bounded bibliographic fields; never echo arbitrary input prose."""

    coding = record["diversityCoding"]
    return {
        "articleId": record["articleId"],
        "title": record["title"],
        "authors": list(record["authors"]),
        "year": record["year"],
        "volume": record["volume"],
        "issue": record["issue"],
        "pages": record["pages"],
        "issueKey": record["issueKey"],
        "selectionLayer": layer,
        "randomRank": record["_randomRank"],
        "diversityEligible": record["diversityEligible"],
        "balanceCodes": list(record.get("balanceCodes", [])),
        "argumentFunctionPrimary": record["argumentFunctionPrimary"],
        "methodPrimary": record["methodPrimary"],
        "authorTeamId": record["authorTeamId"],
        "diversityCoding": {
            "status": coding["status"],
            "coderType": coding["coderType"],
            "codedBy": coding["codedBy"],
            "codedAt": coding["codedAt"],
            "evidenceLevel": coding["evidenceLevel"],
            "reviewMode": coding["reviewMode"],
        },
    }


def invalid_report(frame_sha256: str, errors: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "schemaVersion": OUTPUT_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "selectorImplementationVersion": SELECTOR_IMPLEMENTATION_VERSION,
        "candidateFrameSha256": frame_sha256,
        "selectionStatus": "invalid",
        "formalSelectionAllowed": False,
        "selectedCount": 0,
        "selectedArticleIds": [],
        "diagnostics": list(errors),
        "selectedRecords": [],
    }


def select_sample(
    frame: Mapping[str, Any], frame_sha256: str, max_search_nodes: int
) -> tuple[dict[str, Any], int]:
    errors, context = validate_candidate_frame(frame)
    if errors:
        return invalid_report(frame_sha256, errors), 2

    segment = context["segment"]
    start = context["start"]
    end = context["end"]
    years: list[int] = context["years"]
    required_codes: dict[str, int] = context["required_codes"]
    strata_profile: dict[str, dict[str, dict[str, Any]]] = context["strata_profile"]
    supported: dict[str, dict[str, Mapping[str, Any]]] = context["supported_strata"]
    minimum_distinct: dict[str, int] = context["coverage_minima"]
    seed = exact_seed(segment, start, end)

    eligible: list[dict[str, Any]] = []
    for source in context["records"]:
        if source["eligibilityStatus"] != "included":
            continue
        record = dict(source)
        record["_randomRank"] = exact_rank(seed, record["articleId"])
        eligible.append(record)
    eligible.sort(key=lambda item: (item["_randomRank"], item["articleId"]))

    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for record in eligible:
        by_year[record["year"]].append(record)

    annual_issue_quotas: dict[int, dict[str, int]] = {}
    issue_quota_methods: dict[int, str] = {}
    issue_quota_exceptions: list[dict[str, Any]] = []
    try:
        for year in years:
            quotas, method, exceptions = derive_issue_quotas(
                year, context["inventory"], seed
            )
            annual_issue_quotas[year] = quotas
            issue_quota_methods[year] = method
            issue_quota_exceptions.extend(exceptions)
    except ValueError as exc:
        return invalid_report(
            frame_sha256,
            [diagnostic("invalid_issue_capacity", str(exc))],
        ), 2
    issue_quotas = {
        (year, issue_key): quota
        for year, quotas in annual_issue_quotas.items()
        for issue_key, quota in quotas.items()
    }

    pools: dict[int, list[dict[str, Any]]] = {}
    diagnostics: list[dict[str, Any]] = list(issue_quota_exceptions)
    for year in years:
        yearly = by_year[year]
        active_issue_keys = {
            issue_key
            for issue_key, quota in annual_issue_quotas[year].items()
            if quota > 0
        }
        pools[year] = [
            record
            for record in yearly
            if record["issueKey"] in active_issue_keys
            and record["diversityEligible"] is True
        ]
        if len(pools[year]) < DIVERSITY_PER_YEAR:
            diagnostics.append(
                diagnostic(
                    "diversity_pool_insufficient",
                    "fewer than two pre-coded diversity candidates are available inside the annual issue quotas",
                    year=year,
                    poolCount=len(pools[year]),
                    required=DIVERSITY_PER_YEAR,
                )
            )

    available_codes = Counter(
        code for record in eligible for code in record.get("balanceCodes", [])
    )
    for code, minimum in sorted(required_codes.items()):
        if available_codes[code] < minimum:
            diagnostics.append(
                diagnostic(
                    "required_code_unavailable",
                    "the complete eligible frame cannot meet a declared balance-code minimum",
                    code=code,
                    availableCount=available_codes[code],
                    minimumSelected=minimum,
                )
            )

    selected_configurations: list[Mapping[str, Any]] | None = None
    annual_options: dict[int, list[dict[str, Any]]] = {}
    constructive_evaluations = 0
    nodes = 0
    exhausted = False
    search_strategy = "none"
    if not diagnostics:
        selected_configurations, constructive_evaluations = constructive_selection(
            years,
            eligible,
            annual_issue_quotas,
            issue_quotas,
            required_codes,
            supported,
            minimum_distinct,
        )
        if selected_configurations is not None:
            search_strategy = "constructive_deficit_weighted"

    if selected_configurations is None and not diagnostics:
        for year in years:
            annual_options[year] = build_annual_configurations(
                year,
                by_year[year],
                annual_issue_quotas[year],
                issue_quotas,
            )
            if not annual_options[year]:
                diagnostics.append(
                    diagnostic(
                        "annual_configuration_unavailable",
                        "no fallback six-item annual configuration can fill the issue quotas with four representative and two pre-coded diversity records",
                        year=year,
                        requiredRepresentative=REPRESENTATIVE_PER_YEAR,
                        requiredDiversity=DIVERSITY_PER_YEAR,
                    )
                )

    if selected_configurations is None and not diagnostics:
        selected_configurations, nodes, exhausted = search_annual_configurations(
            years,
            annual_options,
            required_codes,
            supported,
            minimum_distinct,
            issue_quotas,
            max_search_nodes,
        )
        if selected_configurations is not None:
            search_strategy = "joint_annual_configuration_fallback"
        else:
            if exhausted:
                diagnostics.append(
                    diagnostic(
                        "search_limit_exceeded",
                        "joint annual-configuration search reached its node limit; infeasibility was not proved",
                        visitedNodes=nodes,
                        maximumNodes=max_search_nodes,
                    )
                )
            else:
                diagnostics.append(
                    diagnostic(
                        "balance_solution_not_found",
                        "no joint representative/diversity selection satisfying all pre-coded balance constraints was found",
                        visitedNodes=nodes,
                    )
                )

    if selected_configurations is None:
        selected_configurations = []
        fallback_counts = balance_counts(())
        for year in years:
            ranked = sorted(
                annual_options.get(year, []),
                key=lambda item: annual_configuration_priority(
                    item,
                    fallback_counts,
                    required_codes,
                    supported,
                    minimum_distinct,
                ),
            )
            for configuration in ranked:
                next_counts = fallback_counts
                feasible = True
                for record in configuration["records"]:
                    next_counts = add_record_counts(next_counts, record)
                    if not hard_caps_satisfied(next_counts, issue_quotas):
                        feasible = False
                        break
                if not feasible:
                    continue
                selected_configurations.append(configuration)
                fallback_counts = next_counts
                break
        if selected_configurations:
            search_strategy = "provisional_ranked_fallback"

    representatives: list[Mapping[str, Any]] = [
        record
        for configuration in selected_configurations
        for record in configuration["representatives"]
    ]
    diversity: list[Mapping[str, Any]] = [
        record
        for configuration in selected_configurations
        for record in configuration["diversity"]
    ]

    final_records = representatives + diversity
    final_violations = constraint_diagnostics(
        final_records,
        required_codes,
        supported,
        minimum_distinct,
        issue_quotas,
        require_exact_issue_quotas=True,
    )
    diagnostics.extend(final_violations)

    layer_by_id = {record["articleId"]: "representative" for record in representatives}
    layer_by_id.update({record["articleId"]: "diversity" for record in diversity})
    ordered = sorted(
        final_records,
        key=lambda record: (
            record["year"],
            0 if layer_by_id[record["articleId"]] == "representative" else 1,
            record["_randomRank"],
            record["articleId"],
        ),
    )

    complete = (
        len(final_records) == TARGET_TOTAL
        and len({record["articleId"] for record in final_records}) == TARGET_TOTAL
        and not diagnostics
    )
    per_year: dict[str, dict[str, Any]] = {}
    for year in years:
        year_records = [record for record in final_records if record["year"] == year]
        quota_items = []
        for issue_key, quota in sorted(annual_issue_quotas[year].items()):
            inventory_item = context["inventory"][issue_key]
            quota_items.append(
                {
                    "issueKey": issue_key,
                    "eligibleArticleCount": inventory_item["eligibleArticleCount"],
                    "quota": quota,
                }
            )
        per_year[str(year)] = {
            "selected": len(year_records),
            "representative": sum(
                layer_by_id[record["articleId"]] == "representative" for record in year_records
            ),
            "diversity": sum(
                layer_by_id[record["articleId"]] == "diversity" for record in year_records
            ),
            "eligibleFrameCount": len(by_year[year]),
            "preCodedDiversityPoolCount": len(pools[year]),
            "issueQuotaMethod": issue_quota_methods[year],
            "issueQuotas": quota_items,
        }

    final_counts = balance_counts(final_records)
    strata_audit = {
        field: [
            {"value": value, **details}
            for value, details in sorted(strata_profile.get(field, {}).items())
        ]
        for field, _ in STRATUM_AXES
    }
    selected_supported_counts = {
        field: {
            value: final_counts[counter_key][value]
            for value in sorted(supported.get(field, {}))
        }
        for field, counter_key in STRATUM_AXES
    }
    selected_supported_distinct = {
        field: sum(count > 0 for count in selected_supported_counts[field].values())
        for field, _ in STRATUM_AXES
    }

    report = {
        "schemaVersion": OUTPUT_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "selectorImplementationVersion": SELECTOR_IMPLEMENTATION_VERSION,
        "candidateFrameSha256": frame_sha256,
        "selectionId": hashlib.sha256(
            (
                f"{frame_sha256}|{seed}|selector-"
                f"{SELECTOR_IMPLEMENTATION_VERSION}"
            ).encode("utf-8")
        ).hexdigest(),
        "journal": {
            "journalCode": context["journal"]["journalCode"],
            "canonicalTitle": context["journal"]["canonicalTitle"],
            "journalLineageId": context["journal"]["journalLineageId"],
            "journalSegmentId": segment,
        },
        "primaryWindow": {
            "start": start,
            "end": end,
            "completePublicationYears": years,
        },
        "randomization": {
            "seedRule": "sha256(CRIM-30J-v1|journalSegmentId|windowStart|windowEnd)",
            "rankRule": "sha256(seed|articleId)",
            "seed": seed,
        },
        "selectionStatus": "complete" if complete else "provisional",
        "formalSelectionAllowed": complete,
        "selectedCount": len(final_records),
        "representativeCount": len(representatives),
        "diversityCount": len(diversity),
        "perYear": per_year,
        "balancePolicy": {
            "maxPrimaryOrCorrespondingAuthorCount": MAX_AUTHOR_COUNT,
            "maxFirstAuthorInstitutionCount": MAX_INSTITUTION_COUNT,
            "maxSpecialIssueCount": MAX_SPECIAL_ISSUE_COUNT,
            "maxYearIssueCount": MAX_YEAR_ISSUE_COUNT,
            "requiredCodes": [
                {"code": code, "minimumSelected": minimum}
                for code, minimum in sorted(required_codes.items())
            ],
        },
        "reviewerPreclassification": {
            "requiredStatus": REVIEWER_PRECLASSIFIED,
            "allowedCoderTypes": list(CODER_TYPES),
            "allowedEvidenceLevels": list(CODING_EVIDENCE_LEVELS),
            "requiredReviewMode": PER_RECORD_REVIEW_MODE,
            "automaticKeywordInferenceAllowed": False,
        },
        "strataSupportRule": {
            "minimumEligibleRecords": SUPPORTED_MIN_RECORDS,
            "minimumPublicationYears": SUPPORTED_MIN_YEARS,
            "minimumAuthorTeams": SUPPORTED_MIN_AUTHOR_TEAMS,
            "minimumSelectedPerSupportedStratum": MIN_SELECTED_PER_SUPPORTED_STRATUM,
        },
        "strataAudit": strata_audit,
        "supportedStrata": {
            field: sorted(supported.get(field, {})) for field, _ in STRATUM_AXES
        },
        "normativeCoverage": {
            "minimumDistinct": minimum_distinct,
            "selectedPerSupportedStratum": selected_supported_counts,
            "selectedSupportedDistinct": selected_supported_distinct,
        },
        "search": {
            "strategy": search_strategy,
            "constructiveCandidateEvaluations": constructive_evaluations,
            "visitedNodes": nodes,
            "maximumNodes": max_search_nodes,
            "limitExceeded": exhausted,
        },
        "issueQuotaExceptions": issue_quota_exceptions,
        "diagnostics": diagnostics,
        "selectedArticleIds": [record["articleId"] for record in ordered],
        "selectedRecords": [safe_record(record, layer_by_id[record["articleId"]]) for record in ordered],
    }
    return report, 0 if complete else 1


def write_report(report: Mapping[str, Any], output: Path | None) -> None:
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output is None:
        sys.stdout.write(rendered)
        return
    parent = output.parent.resolve()
    if not parent.is_dir():
        raise OSError(f"output parent directory does not exist: {parent}")
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{output.name}.", dir=parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(rendered)
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, output)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def synthetic_frame(
    issues_per_year: int = 6, articles_per_issue: int = 2
) -> dict[str, Any]:
    years = list(range(2021, 2026))
    segment = "synthetic-criminology-segment"
    issues: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    for year in years:
        for issue_index in range(issues_per_year):
            issue_key = f"{year}-{issue_index + 1:02d}"
            issues.append(
                {
                    "issueKey": issue_key,
                    "year": year,
                    "volume": str(year - 2000),
                    "issue": str(issue_index + 1),
                    "issueType": "regular",
                    "candidateRecordCount": articles_per_issue,
                    "eligibleArticleCount": articles_per_issue,
                    "excludedArticleCount": 0,
                    "enumerationStatus": "complete",
                    "tocSourceUrl": f"https://example.invalid/{issue_key}",
                    "checkedAt": "2026-09-02T12:00:00+08:00",
                }
            )
            for article_index in range(articles_per_issue):
                article_id = (
                    f"SYN-{year}-{issue_index + 1:02d}-{article_index + 1:02d}"
                )
                classification_index = len(records)
                records.append(
                    {
                        "articleId": article_id,
                        "journalSegmentId": segment,
                        "title": f"Synthetic bibliographic title {article_id}",
                        "authors": [f"Author-{article_id}"],
                        "firstAuthor": f"Author-{article_id}",
                        "correspondingAuthor": None,
                        "firstAuthorInstitution": f"Institution-{article_id}",
                        "authorTeamId": f"team-{article_id}",
                        "year": year,
                        "volume": str(year - 2000),
                        "issue": str(issue_index + 1),
                        "pages": "1-10",
                        "printDate": f"{year}-{issue_index + 1:02d}-01",
                        "issueKey": issue_key,
                        "issueType": "regular",
                        "articleType": "research_article",
                        "bibliographicSourceUrl": f"https://example.invalid/article/{article_id}",
                        "eligibilityStatus": "included",
                        "eligibilityEvidenceLevel": "abstract",
                        "eligibilityEvidenceUrl": f"https://example.invalid/evidence/{article_id}",
                        "eligibilityCheckedAt": "2026-09-02T12:00:00+08:00",
                        "exclusionReasons": [],
                        "argumentFunctionPrimary": ARGUMENT_FUNCTION_VALUES[
                            classification_index % ARGUMENT_COVERAGE_TRIGGER
                        ],
                        "methodPrimary": METHOD_PRIMARY_VALUES[
                            classification_index % METHOD_COVERAGE_TRIGGER
                        ],
                        "diversityEligible": True,
                        "balanceCodes": [],
                        "diversityCoding": {
                            "status": REVIEWER_PRECLASSIFIED,
                            "coderType": "human_model_assisted",
                            "codedBy": "self-test",
                            "codedAt": "2026-09-02T12:00:00+08:00",
                            "evidenceLevel": "abstract",
                            "reviewMode": PER_RECORD_REVIEW_MODE,
                        },
                        "rawText": "must never appear in selector output",
                    }
                )
    return {
        "schemaVersion": FRAME_SCHEMA,
        "protocolVersion": PROTOCOL_VERSION,
        "manifestType": MANIFEST_TYPE,
        "candidateFrameStatus": "complete",
        "frozenAt": "2026-09-02T12:00:00+08:00",
        "journal": {
            "journalCode": "SYN",
            "canonicalTitle": "Synthetic Journal",
            "journalLineageId": "synthetic-lineage",
            "journalSegmentId": segment,
        },
        "primaryWindow": {
            "start": "2021-01-01",
            "end": "2025-12-31",
            "completePublicationYears": years,
            "targetPerYear": TARGET_PER_YEAR,
            "representativePerYear": REPRESENTATIVE_PER_YEAR,
            "diversityPerYear": DIVERSITY_PER_YEAR,
        },
        "completenessAttestation": {
            "allIssuesEnumerated": True,
            "allEligibleResearchArticlesEnumerated": True,
            "eligibilityDecisionsRecorded": True,
            "exclusionsDocumented": True,
            "frozenBeforeRanking": True,
            "attestedBy": "self-test",
            "attestedAt": "2026-09-02T12:00:00+08:00",
        },
        "balancePolicy": {
            "maxPrimaryOrCorrespondingAuthorCount": MAX_AUTHOR_COUNT,
            "maxFirstAuthorInstitutionCount": MAX_INSTITUTION_COUNT,
            "maxSpecialIssueCount": MAX_SPECIAL_ISSUE_COUNT,
            "maxYearIssueCount": MAX_YEAR_ISSUE_COUNT,
            "requiredCodes": [],
        },
        "issueInventory": issues,
        "records": records,
    }


def run_self_test() -> int:
    template_path = (
        Path(__file__).resolve().parent.parent
        / "assets"
        / "candidate-frame-template.json"
    )
    template = json.loads(template_path.read_text(encoding="utf-8"))
    assert tuple(
        template["controlledVocabularies"]["argumentFunctionPrimary"]
    ) == ARGUMENT_FUNCTION_VALUES
    assert tuple(
        template["controlledVocabularies"]["methodPrimary"]
    ) == METHOD_PRIMARY_VALUES
    assert tuple(template["preclassificationPolicy"]["allowedCoderTypes"]) == CODER_TYPES
    assert template["recordTemplate"]["diversityCoding"]["status"] == (
        REVIEWER_PRECLASSIFIED
    )
    assert template["recordTemplate"]["diversityCoding"]["reviewMode"] == (
        PER_RECORD_REVIEW_MODE
    )

    frame = synthetic_frame()
    frame_hash = canonical_sha256(frame)
    first, first_code = select_sample(frame, frame_hash, DEFAULT_MAX_SEARCH_NODES)
    second, second_code = select_sample(frame, frame_hash, DEFAULT_MAX_SEARCH_NODES)
    assert first_code == second_code == 0
    assert first == second
    assert first["selectionStatus"] == "complete"
    assert first["selectedCount"] == TARGET_TOTAL
    assert first["selectedArticleIds"] == [
        record["articleId"] for record in first["selectedRecords"]
    ]
    assert first["representativeCount"] == 20
    assert first["diversityCount"] == 10
    assert "rawText" not in json.dumps(first, ensure_ascii=False)
    expected_seed = hashlib.sha256(
        b"CRIM-30J-v1|synthetic-criminology-segment|2021-01-01|2025-12-31"
    ).hexdigest()
    assert first["randomization"]["seed"] == expected_seed
    first_record = first["selectedRecords"][0]
    assert first_record["randomRank"] == exact_rank(expected_seed, first_record["articleId"])
    assert first["balancePolicy"]["requiredCodes"] == []
    assert len(first["supportedStrata"]["argumentFunctionPrimary"]) == 5
    assert len(first["supportedStrata"]["methodPrimary"]) == 4
    assert first["normativeCoverage"]["minimumDistinct"] == {
        "argumentFunctionPrimary": 5,
        "methodPrimary": 4,
    }
    assert all(
        count >= MIN_SELECTED_PER_SUPPORTED_STRATUM
        for axis in first["normativeCoverage"]["selectedPerSupportedStratum"].values()
        for count in axis.values()
    )
    assert first["normativeCoverage"]["selectedSupportedDistinct"] == {
        "argumentFunctionPrimary": 5,
        "methodPrimary": 4,
    }
    assert all(
        record["diversityCoding"]["status"] == REVIEWER_PRECLASSIFIED
        and record["diversityCoding"]["reviewMode"] == PER_RECORD_REVIEW_MODE
        for record in first["selectedRecords"]
    )

    model_coded = json.loads(json.dumps(frame))
    for record in model_coded["records"]:
        record["diversityCoding"]["coderType"] = "model_agent"
        record["diversityCoding"]["codedBy"] = "model-agent:self-test"
    model_report, model_code = select_sample(
        model_coded,
        canonical_sha256(model_coded),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert model_code == 0
    assert model_report["formalSelectionAllowed"] is True
    assert {
        record["diversityCoding"]["coderType"]
        for record in model_report["selectedRecords"]
    } == {"model_agent"}

    illegal_enum = json.loads(json.dumps(frame))
    illegal_enum["records"][0]["argumentFunctionPrimary"] = (
        "keyword_guessed_argument"
    )
    illegal_enum["records"][0]["methodPrimary"] = "keyword_guessed_method"
    illegal_report, illegal_code = select_sample(
        illegal_enum,
        canonical_sha256(illegal_enum),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert illegal_code == 2
    assert illegal_report["selectionStatus"] == "invalid"
    assert any(
        item["code"] == "invalid_method_primary"
        for item in illegal_report["diagnostics"]
    )
    assert any(
        item["code"] == "invalid_argument_function_primary"
        for item in illegal_report["diagnostics"]
    )

    legacy_human_claim = json.loads(json.dumps(frame))
    legacy_human_claim["records"][0]["diversityCoding"]["status"] = (
        "human_preclassified"
    )
    legacy_report, legacy_code = select_sample(
        legacy_human_claim,
        canonical_sha256(legacy_human_claim),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert legacy_code == 2
    assert any(
        item["code"] == "uncoded_diversity_pool"
        for item in legacy_report["diagnostics"]
    )

    empty_codes_bypass = json.loads(json.dumps(frame))
    representative_ids = {
        record["articleId"]
        for record in first["selectedRecords"]
        if record["selectionLayer"] == "representative"
    }
    bypass_targets: list[dict[str, Any]] = []
    for target_year, needed in ((2021, 2), (2022, 1)):
        candidates = [
            record
            for record in empty_codes_bypass["records"]
            if record["year"] == target_year
            and record["articleId"] not in representative_ids
        ]
        bypass_targets.extend(candidates[:needed])
    assert len(bypass_targets) == SUPPORTED_MIN_RECORDS
    hidden_supported_value = ARGUMENT_FUNCTION_VALUES[5]
    for record in bypass_targets:
        record["argumentFunctionPrimary"] = hidden_supported_value
        record["diversityEligible"] = False
        record["balanceCodes"] = []
    assert empty_codes_bypass["balancePolicy"]["requiredCodes"] == []
    bypass_report, bypass_code = select_sample(
        empty_codes_bypass,
        canonical_sha256(empty_codes_bypass),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert hidden_supported_value in bypass_report["supportedStrata"][
        "argumentFunctionPrimary"
    ]
    if bypass_code == 0:
        assert bypass_report["formalSelectionAllowed"] is True
        assert bypass_report["normativeCoverage"]["selectedPerSupportedStratum"][
            "argumentFunctionPrimary"
        ][hidden_supported_value] >= MIN_SELECTED_PER_SUPPORTED_STRATUM
    else:
        assert bypass_code == 1
        assert bypass_report["formalSelectionAllowed"] is False
        assert any(
            item["code"] == "supported_argument_stratum_shortfall"
            and item.get("details", {}).get("value") == hidden_supported_value
            for item in bypass_report["diagnostics"]
        )
    source_by_id = {record["articleId"]: record for record in frame["records"]}
    raw_top_four_has_duplicate_issue = False
    for year in range(2021, 2026):
        year_report = first["perYear"][str(year)]
        assert year_report["issueQuotaMethod"] == "six_eligible_issues_one_each"
        assert len(year_report["issueQuotas"]) == 6
        assert all(item["quota"] == 1 for item in year_report["issueQuotas"])
        selected_in_year = [
            record for record in first["selectedRecords"] if record["year"] == year
        ]
        assert Counter(record["issueKey"] for record in selected_in_year) == Counter(
            {item["issueKey"]: 1 for item in year_report["issueQuotas"]}
        )
        representatives = [
            record
            for record in selected_in_year
            if record["selectionLayer"] == "representative"
        ]
        raw_year = sorted(
            (
                exact_rank(expected_seed, candidate["articleId"]),
                candidate["issueKey"],
            )
            for candidate in frame["records"]
            if candidate["year"] == year
        )
        raw_top_four_has_duplicate_issue |= (
            len({issue_key for _, issue_key in raw_year[:4]}) < 4
        )
        for representative in representatives:
            same_issue_ranks = [
                exact_rank(expected_seed, candidate["articleId"])
                for candidate in frame["records"]
                if candidate["year"] == year
                and candidate["issueKey"] == representative["issueKey"]
            ]
            assert representative["randomRank"] in same_issue_ranks
            assert source_by_id[representative["articleId"]]["issueKey"] == representative["issueKey"]
    assert raw_top_four_has_duplicate_issue

    dominant_institution = json.loads(json.dumps(frame))
    for issue in dominant_institution["issueInventory"]:
        issue_candidates = [
            record
            for record in dominant_institution["records"]
            if record["issueKey"] == issue["issueKey"]
        ]
        top_ranked = min(
            issue_candidates,
            key=lambda record: (
                exact_rank(expected_seed, record["articleId"]),
                record["articleId"],
            ),
        )
        top_ranked["firstAuthorInstitution"] = "Dominant Institution"
    dominant_report, dominant_code = select_sample(
        dominant_institution,
        canonical_sha256(dominant_institution),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert dominant_code == 0
    assert dominant_report["formalSelectionAllowed"] is True
    dominant_selected = set(dominant_report["selectedArticleIds"])
    dominant_count = sum(
        record["articleId"] in dominant_selected
        and record["firstAuthorInstitution"] == "Dominant Institution"
        for record in dominant_institution["records"]
    )
    assert dominant_count <= MAX_INSTITUTION_COUNT
    assert dominant_report["search"]["strategy"] == (
        "constructive_deficit_weighted"
    )

    four_issue_inventory = {
        f"Q-{index}": {
            "issueKey": f"Q-{index}",
            "year": 2021,
            "eligibleArticleCount": weight,
        }
        for index, weight in enumerate((4, 3, 2, 1), start=1)
    }
    four_quotas, four_method, four_exceptions = derive_issue_quotas(
        2021, four_issue_inventory, expected_seed
    )
    assert four_method == "eligible_weighted_largest_remainder"
    assert four_quotas == {"Q-1": 2, "Q-2": 2, "Q-3": 1, "Q-4": 1}
    assert not four_exceptions

    two_issue_inventory = {
        "LOW": {"issueKey": "LOW", "year": 2021, "eligibleArticleCount": 1},
        "HIGH": {"issueKey": "HIGH", "year": 2021, "eligibleArticleCount": 5},
    }
    two_quotas, _, two_exceptions = derive_issue_quotas(
        2021, two_issue_inventory, expected_seed
    )
    assert two_quotas == {"HIGH": 5, "LOW": 1}
    assert any(item["code"] == "hard_issue_cap_unavoidable" for item in two_exceptions)

    two_issue_frame = synthetic_frame(issues_per_year=2, articles_per_issue=6)
    two_issue_report, two_issue_code = select_sample(
        two_issue_frame,
        canonical_sha256(two_issue_frame),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert two_issue_code == 1
    assert two_issue_report["selectionStatus"] == "provisional"
    assert two_issue_report["formalSelectionAllowed"] is False
    assert any(
        item["code"] == "hard_issue_cap_unavoidable"
        for item in two_issue_report["diagnostics"]
    )

    eight_issue_inventory = {
        f"M-{index}": {
            "issueKey": f"M-{index}",
            "year": 2021,
            "eligibleArticleCount": index,
        }
        for index in range(1, 9)
    }
    eight_quotas, eight_method, _ = derive_issue_quotas(
        2021, eight_issue_inventory, expected_seed
    )
    assert eight_method == "deterministic_hash_weight_priority"
    assert sum(eight_quotas.values()) == 6
    assert sum(quota == 1 for quota in eight_quotas.values()) == 6

    duplicate = json.loads(json.dumps(frame))
    duplicate["records"][1]["articleId"] = duplicate["records"][0]["articleId"]
    invalid, invalid_code = select_sample(duplicate, canonical_sha256(duplicate), DEFAULT_MAX_SEARCH_NODES)
    assert invalid_code == 2
    assert invalid["selectionStatus"] == "invalid"
    assert any(item["code"] == "duplicate_article" for item in invalid["diagnostics"])

    no_pool = json.loads(json.dumps(frame))
    for record in no_pool["records"]:
        if record["year"] == 2023:
            record["diversityEligible"] = False
            record["balanceCodes"] = []
    provisional, provisional_code = select_sample(
        no_pool, canonical_sha256(no_pool), DEFAULT_MAX_SEARCH_NODES
    )
    assert provisional_code == 1
    assert provisional["selectionStatus"] == "provisional"
    assert provisional["formalSelectionAllowed"] is False
    assert any(item["code"] == "diversity_pool_insufficient" for item in provisional["diagnostics"])

    uncoded_false = json.loads(json.dumps(frame))
    uncoded_false["records"][0]["diversityEligible"] = False
    uncoded_false["records"][0]["balanceCodes"] = []
    uncoded_false["records"][0].pop("diversityCoding")
    uncoded_report, uncoded_code = select_sample(
        uncoded_false,
        canonical_sha256(uncoded_false),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert uncoded_code == 2
    assert uncoded_report["selectionStatus"] == "invalid"
    assert any(
        item["code"] == "uncoded_diversity_pool"
        for item in uncoded_report["diagnostics"]
    )

    title_only_included = json.loads(json.dumps(frame))
    title_only_included["records"][0]["eligibilityEvidenceLevel"] = "title_metadata"
    evidence_report, evidence_code = select_sample(
        title_only_included,
        canonical_sha256(title_only_included),
        DEFAULT_MAX_SEARCH_NODES,
    )
    assert evidence_code == 2
    assert evidence_report["selectionStatus"] == "invalid"
    assert any(
        item["code"] == "insufficient_eligibility_evidence"
        for item in evidence_report["diagnostics"]
    )

    title_excluded = json.loads(json.dumps(frame))
    excluded_record = title_excluded["records"][0]
    excluded_record["eligibilityStatus"] = "excluded"
    excluded_record["eligibilityEvidenceLevel"] = "title_metadata"
    excluded_record["exclusionReasons"] = ["obvious non-research front matter"]
    issue_item = next(
        item
        for item in title_excluded["issueInventory"]
        if item["issueKey"] == excluded_record["issueKey"]
    )
    issue_item["eligibleArticleCount"] -= 1
    issue_item["excludedArticleCount"] += 1
    excluded_errors, _ = validate_candidate_frame(title_excluded)
    assert not excluded_errors

    shortlist = json.loads(json.dumps(frame))
    shortlist["candidateFrameStatus"] = "provisional_shortlist"
    rejected, rejected_code = select_sample(
        shortlist, canonical_sha256(shortlist), DEFAULT_MAX_SEARCH_NODES
    )
    assert rejected_code == 2
    assert rejected["selectionStatus"] == "invalid"
    print("select_criminology_sample.py self-test: PASS")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return run_self_test()
    assert args.input is not None
    try:
        raw = args.input.read_bytes()
        frame = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = invalid_report("unavailable", [diagnostic("input_error", str(exc))])
        try:
            write_report(report, args.output)
        except OSError as write_exc:
            print(f"error writing report: {write_exc}", file=sys.stderr)
        return 2
    frame_hash = hashlib.sha256(raw).hexdigest()
    report, status = select_sample(frame, frame_hash, args.max_search_nodes)
    try:
        write_report(report, args.output)
    except OSError as exc:
        print(f"error writing report: {exc}", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
