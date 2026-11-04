#!/usr/bin/env python3
"""Emit non-scoring review prompts for Chinese criminology prose.

The linter looks for research-design and ethics risks that are easy to miss in
drafting.  A finding is a prompt for human verification, not proof of error;
an empty result is not a quality, ethics, or factuality certificate.  The tool
does not rewrite prose and cannot determine whether a sample or approval number
is genuine.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence


PERSON_LEVEL_DATA = (
    "\u8bbf\u8c08\u5bf9\u8c61", "\u53d7\u8bbf\u8005", "\u88ab\u8bbf\u8005", "\u8bbf\u8c08\u8d44\u6599", "\u8bbf\u8c08\u6750\u6599", "\u4e2a\u4eba\u4fe1\u606f",
    "\u4e2a\u4eba\u6570\u636e", "\u5fae\u89c2\u6570\u636e", "\u6848\u5377\u6750\u6599", "\u4e2a\u6848\u6750\u6599", "\u76d1\u72f1\u6570\u636e", "\u793e\u533a\u77eb\u6b63\u5bf9\u8c61",
    "\u6df1\u5ea6\u8bbf\u8c08", "\u534a\u7ed3\u6784\u8bbf\u8c08", "\u4e2a\u6848\u8bbf\u8c08", "\u95ee\u5377\u8c03\u67e5", "\u4e2a\u4eba\u95ee\u5377",
)
SENSITIVE_GROUPS = (
    "\u672a\u6210\u5e74\u4eba", "\u9752\u5c11\u5e74", "\u513f\u7ae5", "\u53d7\u5bb3\u4eba", "\u88ab\u5bb3\u4eba", "\u5acc\u7591\u4eba", "\u88ab\u544a\u4eba", "\u670d\u5211\u4eba\u5458",
    "\u5728\u62bc\u4eba\u5458", "\u7f6a\u72af", "\u72af\u7f6a\u4eba", "\u5438\u6bd2\u4eba\u5458", "\u6027\u5de5\u4f5c\u8005", "\u7cbe\u795e\u969c\u788d",
)
ANONYMITY_ANCHORS = (
    "\u533f\u540d", "\u533f\u540d\u5316", "\u53bb\u6807\u8bc6\u5316", "\u8131\u654f", "\u5316\u540d", "\u7f16\u7801\u66ff\u4ee3", "\u7f16\u53f7\u66ff\u4ee3", "\u4e0d\u53ef\u8bc6\u522b",
    "\u9690\u79c1\u4fdd\u62a4", "\u4fdd\u5bc6\u5904\u7406", "\u805a\u5408\u6570\u636e", "\u516c\u5f00\u533f\u540d\u6570\u636e",
)
EMPIRICAL_ANCHORS = (
    "\u6570\u636e", "\u6837\u672c", "\u95ee\u5377", "\u8c03\u67e5", "\u8bbf\u8c08", "\u6848\u5377", "\u88c1\u5224\u6587\u4e66", "\u5224\u51b3\u4e66", "\u7edf\u8ba1",
    "\u56de\u5f52", "\u5b9e\u9a8c", "\u7530\u91ce", "\u89c2\u5bdf", "\u6570\u636e\u5e93", "\u884c\u653f\u8bb0\u5f55",
)
RATE_RE = re.compile(r"(?:\u53d1\u6848\u7387|\u72af\u7f6a\u7387|\u53d7\u5bb3\u7387|\u518d\u72af\u7387|\u5360\u6bd4|\u6bd4\u4f8b|\u7387\u4e3a|\u8fbe\u5230)\s*[0-9\uff10-\uff19.\uff0e]*\s*(?:%|\uff05)?|[0-9\uff10-\uff19.\uff0e]+\s*(?:%|\uff05)")
DENOMINATOR_ANCHORS = (
    "\u5206\u6bcd", "\u89c2\u5bdf\u503c", "\u4eba\u5e74", "\u6bcf\u5341\u4e07\u4eba", "\u6bcf\u4e07\u4eba", "\u5728\u2026\u2026\u4e2d",
)
DENOMINATOR_RE = re.compile(
    r"(?:(?:\u603b\u6570|\u6837\u672c\u91cf|\u6709\u6548\u6837\u672c|\u5171\u8ba1|\u5176\u4e2d|[Nn]\s*=)\s*"
    r"[0-9\uff10-\uff19]{1,9}(?:\s*(?:\u4eba|\u4efd|\u4ef6|\u4e2a|\u6761|\u4f8b))?)"
)
JURISDICTION_RE = re.compile(
    r"(?:\u4e2d\u56fd|\u6211\u56fd|\u5168\u56fd|\u5185\u5730|\u9999\u6e2f|\u6fb3\u95e8|\u53f0\u6e7e|"
    r"(?:\u5728|\u6765\u81ea|\u9009\u81ea|\u53d1\u751f\u4e8e)?[\u4e00-\u9fffA-Za-z]{1,20}(?:\u56fd|\u7701|\u5dde|\u5e02|\u53bf|\u533a|\u8f96\u533a|\u5730\u533a|\u6cd5\u9662|\u76d1\u72f1))"
)
PERIOD_RE = re.compile(
    r"(?:(?:19|20)\d{2}(?:\s*[-\u2014\u81f3]\s*(?:19|20)?\d{2})?\s*\u5e74?|"
    r"(?:\u622a\u81f3|\u81ea|\u4ece)\s*(?:19|20)\d{2}(?:\s*\u5e74(?:\s*\d{1,2}\s*\u6708(?:\s*\d{1,2}\s*\u65e5)?)?)?|"
    r"\u8c03\u67e5\u671f\u95f4|\u89c2\u5bdf\u671f|\u65f6\u95f4\u8303\u56f4|"
    r"\u8fd1[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e0-9]+\u5e74)"
)
TREND_RE = re.compile(r"(?:\u4e0a\u5347|\u4e0b\u964d|\u589e\u957f|\u51cf\u5c11|\u6500\u5347|\u56de\u843d|\u9ad8\u53d1|\u591a\u53d1|\u8d8b\u52bf)")
REGIONAL_SCOPE_RE = re.compile(
    r"(?:\u67d0|[A-Z])?(?:\u7701|\u5e02|\u53bf|\u533a|\u8f96\u533a|\u5730\u533a)|"
    r"(?:\u4e00\u4e2a|\u5355\u4e00|\u4e2a\u522b)(?:\u7701|\u5e02|\u5730\u533a|\u8f96\u533a)"
)
NATIONAL_CLAIM_RE = re.compile(
    r"(?:\u5168\u56fd|\u6211\u56fd|\u4e2d\u56fd)(?:\u8303\u56f4\u5185)?.{0,28}"
    r"(?:\u4e0a\u5347|\u4e0b\u964d|\u589e\u957f|\u51cf\u5c11|\u9ad8\u53d1|\u591a\u53d1|\u666e\u904d|\u603b\u4f53|\u6574\u4f53)"
)
CAUSAL_EFFECT_MARKERS = (
    "\u5bfc\u81f4", "\u9020\u6210", "\u4fc3\u4f7f", "\u51b3\u5b9a\u4e86", "\u56e0\u679c\u6548\u5e94", "\u6548\u5e94", "\u663e\u8457\u5f71\u54cd",
)
TOTAL_EFFECT_IDENTIFICATION_DESIGN = (
    "\u8bc6\u522b\u7b56\u7565", "\u53cd\u4e8b\u5b9e", "\u968f\u673a\u5b9e\u9a8c", "\u81ea\u7136\u5b9e\u9a8c", "\u51c6\u5b9e\u9a8c", "\u53cc\u91cd\u5dee\u5206", "\u65ad\u70b9\u56de\u5f52",
    "\u5de5\u5177\u53d8\u91cf", "\u503e\u5411\u5f97\u5206", "\u5408\u6210\u63a7\u5236", "\u4e2d\u65ad\u65f6\u95f4\u5e8f\u5217", "\u5bf9\u7167\u7ec4",
)
MECHANISM_EXPLANATION_RE = re.compile(r"(?:\u673a\u5236(?:\u662f\u6307|\u5728\u4e8e|\u8868\u73b0\u4e3a)|\u901a\u8fc7.{0,40}(?:\u8fdb\u800c|\u4ece\u800c|\u56e0\u800c).{0,40}(?:\u5bfc\u81f4|\u5f71\u54cd|\u4fc3\u4f7f))")
JUDGMENT_TERMS = ("\u88c1\u5224\u6587\u4e66", "\u5224\u51b3\u4e66", "\u4e2d\u56fd\u88c1\u5224\u6587\u4e66\u7f51", "\u53f8\u6cd5\u5927\u6570\u636e")
GENERALIZATION_RE = re.compile(r"(?:\u4ee3\u8868|\u80fd\u591f\u4ee3\u8868|\u53cd\u6620|\u8bf4\u660e|\u8bc1\u660e).{0,20}(?:\u603b\u4f53|\u6574\u4f53|\u5168\u90e8|\u5168\u56fd|\u666e\u904d)|\u5177\u6709(?:\u603b\u4f53)?\u4ee3\u8868\u6027|(?:\u6211\u56fd|\u5168\u56fd).{0,20}(?:\u72af\u7f6a\u4eba|\u72af\u7f6a\u6848\u4ef6|\u72af\u7f6a\u73b0\u8c61).{0,15}(?:\u5747|\u666e\u904d|\u603b\u4f53|\u6574\u4f53)")
JUDGMENT_LIMITS = (
    "\u88c1\u5224\u6587\u4e66\u4e0a\u7f51\u7387", "\u4e0a\u7f51\u4e0d\u5168", "\u6570\u636e\u7f3a\u5931", "\u9009\u62e9\u6027\u516c\u5f00", "\u6837\u672c\u504f\u5dee", "\u9009\u62e9\u504f\u5dee",
    "\u9ed1\u6570", "\u672a\u8fdb\u5165\u53f8\u6cd5\u7a0b\u5e8f", "\u4e0d\u80fd\u4ee3\u8868", "\u4e0d\u80fd\u63a8\u8bba", "\u5916\u90e8\u6548\u5ea6", "\u7814\u7a76\u5c40\u9650",
)
POLICY_EVENT = ("\u51fa\u53f0", "\u9881\u5e03", "\u53d1\u5e03", "\u65bd\u884c", "\u6b63\u5f0f\u5b9e\u65bd", "\u542f\u52a8\u4e13\u9879\u884c\u52a8")
POLICY_EFFECT = ("\u5df2\u7ecf\u6709\u6548", "\u6cbb\u7406\u6709\u6548", "\u9632\u6cbb\u6709\u6548", "\u53d6\u5f97\u663e\u8457\u6210\u6548", "\u6210\u6548\u663e\u8457", "\u660e\u663e\u6210\u6548", "\u663e\u8457\u904f\u5236", "\u5927\u5e45\u4e0b\u964d", "\u72af\u7f6a\u4e0b\u964d", "\u6839\u672c\u89e3\u51b3", "\u5f7b\u5e95\u6cbb\u7406", "\u5fc5\u7136\u51cf\u5c11")
POLICY_EFFECT_RE = re.compile(
    r"(?:(?:\u5df2|\u5df2\u7ecf)(?:\u88ab)?(?:\u8bc1\u660e|\u8bc1\u5b9e)?|(?:\u8bc1\u660e|\u8bc1\u5b9e)(?:\u4e86)?)"
    r".{0,12}(?:\u80fd\u591f|\u53ef\u4ee5)?.{0,8}(?:\u4ece\u6839\u672c\u4e0a)?"
    r"(?:\u6d88\u9664|\u675c\u7edd|\u904f\u5236|\u51cf\u5c11|\u964d\u4f4e|\u89e3\u51b3).{0,18}(?:\u72af\u7f6a|\u53d7\u5bb3|\u518d\u72af|\u95ee\u9898)"
)
EVALUATION_ANCHORS = (
    "\u653f\u7b56\u8bc4\u4f30", "\u6548\u679c\u8bc4\u4f30", "\u8bc4\u4f30\u8bbe\u8ba1", "\u5b9e\u65bd\u524d\u540e", "\u5bf9\u7167\u7ec4", "\u53cd\u4e8b\u5b9e", "\u53cc\u91cd\u5dee\u5206",
    "\u65ad\u70b9\u56de\u5f52", "\u4e2d\u65ad\u65f6\u95f4\u5e8f\u5217", "\u7a33\u5065\u6027\u68c0\u9a8c", "\u540c\u671f\u53d8\u5316", "\u6392\u9664\u5176\u4ed6\u89e3\u91ca",
)
STIGMA_PATTERNS = tuple(map(re.compile, (
    r"\u5929\u751f(?:\u7684)?\u72af\u7f6a(?:\u4eba|\u8005)", r"\u72af\u7f6a(?:\u4eba|\u8005).{0,8}(?:\u90fd\u662f|\u5fc5\u7136\u662f|\u5929\u751f)",
    r"(?:\u793e\u4f1a\u6e23\u6ed3|\u4eba\u6e23|\u65e0\u53ef\u6551\u836f|\u52a3\u6839\u6027)", r"(?:\u95ee\u9898\u5c11\u5e74|\u52a3\u8ff9\u9752\u5c11\u5e74|\u5371\u9669\u5206\u5b50|\u4f4e\u7d20\u8d28\u7fa4\u4f53|\u6f5c\u5728\u72af\u7f6a\u4eba)",
)))
PLACEHOLDER_RE = re.compile(
    r"(?:\b(?:TODO|TBD)\b|X{2,}|\uff38{2,}|\u5f85\u8865|\u5f85\u6838|\u67d0\u67d0(?:\u5927\u5b66|\u673a\u6784|\u76d1\u72f1|\u6570\u636e\u5e93)?|"
    r"(?:\u6837\u672c\u91cf|\u6709\u6548\u95ee\u5377|N\s*=|n\s*=).{0,8}(?:X{2,}|\u5f85\u8865|\u67d0\u67d0)|"
    r"(?:\u4f26\u7406|\u5ba1\u6279|\u6279\u51c6|\u5ba1\u67e5).{0,12}(?:\u53f7|\u7f16\u53f7).{0,8}(?:X{2,}|\u5f85\u8865|\u5f85\u6838|\u67d0\u67d0))",
    re.I,
)
EXCLUSION_CONTRAST_RE = re.compile(
    r"(?:(?:\u4e0d\u662f|\u5e76\u975e)[^\u3002\uff01\uff1f\n]{0,80}\u800c\u662f|"
    r"\u4e0d\u5728\u4e8e[^\u3002\uff01\uff1f\n]{0,80}\u800c\u5728\u4e8e)"
)
PRECISE_SAMPLE_RE = re.compile(r"(?:\u6837\u672c\u91cf\u4e3a|\u6837\u672c\u5171|\u83b7\u5f97\u6709\u6548\u95ee\u5377|\u56de\u6536\u6709\u6548\u95ee\u5377|[Nn]\s*=)\s*[0-9\uff10-\uff19]{2,}")
PROVENANCE_ANCHORS = (
    "\u6570\u636e\u6765\u6e90", "\u6570\u636e\u53d6\u81ea", "\u6570\u636e\u6765\u81ea", "\u6837\u672c\u6765\u6e90", "\u62bd\u6837\u6846", "\u62bd\u6837\u65b9\u6cd5", "\u7ebf\u4e0a\u5e73\u53f0",
    "\u73b0\u573a\u53d1\u653e", "\u5165\u6237\u8c03\u67e5", "\u8c03\u67e5\u65f6\u95f4", "\u8c03\u67e5\u5730\u70b9", "\u7eb3\u5165\u6807\u51c6", "\u6392\u9664\u6807\u51c6",
)
ETHICS_CLAIM = ("\u4f26\u7406\u59d4\u5458\u4f1a\u6279\u51c6", "\u4f26\u7406\u5ba1\u67e5\u901a\u8fc7", "\u83b7\u5f97\u4f26\u7406\u6279\u51c6", "\u7ecf\u4f26\u7406\u59d4\u5458\u4f1a\u5ba1\u6279")
ETHICS_ID_RE = re.compile(r"(?:\u4f26\u7406|\u5ba1\u6279|\u6279\u51c6|\u5ba1\u67e5).{0,14}(?:\u53f7|\u7f16\u53f7|\u6279\u4ef6\u53f7)\s*[:\uff1a]?\s*[A-Za-z0-9][A-Za-z0-9()_./\-]{3,}", re.I)
CONSENT_ANCHORS = ("\u77e5\u60c5\u540c\u610f", "\u514d\u9664\u77e5\u60c5\u540c\u610f", "\u53e3\u5934\u540c\u610f", "\u4e66\u9762\u540c\u610f")
MINOR_TERMS = ("\u672a\u6210\u5e74\u4eba", "\u9752\u5c11\u5e74", "\u513f\u7ae5", "\u7537\u7ae5", "\u5973\u7ae5")
REIDENTIFICATION_ANCHORS = ANONYMITY_ANCHORS + (
    "\u518d\u8bc6\u522b", "\u91cd\u65b0\u8bc6\u522b", "\u6570\u636e\u6700\u5c0f\u5316", "\u5730\u7406\u6a21\u7cca\u5316", "\u65f6\u95f4\u6a21\u7cca\u5316", "\u7ec6\u8282\u6cdb\u5316",
)


@dataclass(frozen=True)
class Finding:
    code: str
    level: str
    message: str
    suggestion: str
    signal_counts: dict[str, int]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Emit non-scoring design, ethics, and style review hints for Chinese criminology prose.")
    parser.add_argument("input", nargs="?", help="UTF-8 text file, or - for stdin (omit only with --self-test).")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument("--self-test", action="store_true", help="Run built-in heuristic tests and exit.")
    args = parser.parse_args(argv)
    if not args.self_test and not args.input:
        parser.error("input is required unless --self-test is used")
    return args


def read_text(source: str) -> str:
    if source == "-":
        buffer = getattr(sys.stdin, "buffer", None)
        return buffer.read().decode("utf-8-sig", errors="strict") if buffer is not None else sys.stdin.read().lstrip("\ufeff")
    return Path(source).read_text(encoding="utf-8-sig")


def literal_count(text: str, markers: tuple[str, ...]) -> int:
    return sum(text.count(marker) for marker in markers)


def add_finding(findings: list[Finding], code: str, message: str, suggestion: str, **counts: int) -> None:
    findings.append(Finding(code, "review", message, suggestion, counts))


def audit(text: str) -> list[Finding]:
    """Return review prompts; absence of prompts does not certify the draft."""

    findings: list[Finding] = []
    person_data = literal_count(text, PERSON_LEVEL_DATA)
    sensitive = literal_count(text, SENSITIVE_GROUPS)
    anonymity = literal_count(text, ANONYMITY_ANCHORS)
    if person_data and sensitive and anonymity == 0:
        add_finding(
            findings, "sensitive_data_anonymization_not_visible",
            "\u6587\u4e2d\u51fa\u73b0\u72af\u7f6a\u7814\u7a76\u7684\u4e2a\u4eba\u7ea7\u6750\u6599\u548c\u654f\u611f\u7fa4\u4f53\uff0c\u4f46\u672a\u89c1\u533f\u540d\u6216\u53bb\u6807\u8bc6\u5316\u8bf4\u660e\u3002",
            "\u8bf4\u660e\u533f\u540d\u3001\u53bb\u6807\u8bc6\u5316\u3001\u8bbf\u95ee\u63a7\u5236\u548c\u9690\u79c1\u4fdd\u62a4\u6b65\u9aa4\uff1b\u82e5\u4e0d\u9002\u7528\uff0c\u660e\u786e\u7406\u7531\u3002",
            person_level_data=person_data, sensitive_group_terms=sensitive, anonymity_anchors=anonymity,
        )

    rates = len(RATE_RE.findall(text))
    denominators = literal_count(text, DENOMINATOR_ANCHORS) + len(DENOMINATOR_RE.findall(text))
    if rates and denominators == 0:
        add_finding(
            findings, "rate_without_visible_denominator",
            "\u6bd4\u7387\u6216\u53d1\u751f\u7387\u8868\u8ff0\u672a\u663e\u793a\u5206\u6bcd\u3001\u603b\u6570\u6216\u98ce\u9669\u4eba\u7fa4\u3002",
            "\u62a5\u544a\u5206\u5b50\u3001\u5206\u6bcd\u3001\u7edf\u8ba1\u5355\u4f4d\u548c\u53e3\u5f84\uff0c\u5e76\u533a\u5206\u53d1\u6848\u7387\u3001\u62a5\u6848\u7387\u3001\u8d77\u8bc9\u7387\u4e0e\u5b9a\u7f6a\u7387\u3002",
            rate_signals=rates, denominator_anchors=denominators,
        )

    empirical = literal_count(text, EMPIRICAL_ANCHORS)
    jurisdictions = len(JURISDICTION_RE.findall(text))
    periods = len(PERIOD_RE.findall(text))
    if empirical and jurisdictions == 0:
        add_finding(
            findings, "empirical_jurisdiction_not_visible",
            "\u5b9e\u8bc1\u6750\u6599\u7684\u6cd5\u57df\u6216\u5730\u7406\u8303\u56f4\u4e0d\u6e05\u6670\u3002",
            "\u6807\u660e\u56fd\u5bb6\u3001\u7701\u5e02\u3001\u8f96\u533a\u3001\u673a\u6784\u53ca\u7eb3\u5165\u8303\u56f4\uff0c\u907f\u514d\u8de8\u6cd5\u57df\u6cdb\u5316\u3002",
            empirical_anchors=empirical, jurisdiction_anchors=jurisdictions,
        )
    if empirical and periods == 0:
        add_finding(
            findings, "empirical_period_not_visible",
            "\u5b9e\u8bc1\u6750\u6599\u672a\u663e\u793a\u89c2\u5bdf\u6216\u91c7\u96c6\u65f6\u671f\u3002",
            "\u62a5\u544a\u8d77\u6b62\u5e74\u6708\u3001\u653f\u7b56\u65f6\u70b9\u4e0e\u6570\u636e\u622a\u6b62\u65e5\uff0c\u5e76\u89e3\u91ca\u65f6\u671f\u9009\u62e9\u3002",
            empirical_anchors=empirical, period_anchors=periods,
        )

    trends = len(TREND_RE.findall(text))
    if empirical and trends and periods == 0:
        add_finding(
            findings, "trend_without_explicit_period",
            "\u7ecf\u9a8c\u6750\u6599\u58f0\u79f0\u4e0a\u5347\u3001\u4e0b\u964d\u6216\u9ad8\u53d1\uff0c\u4f46\u672a\u89c1\u53ef\u6838\u5bf9\u7684\u8d77\u6b62\u65f6\u95f4\u3002",
            "\u7528\u660e\u786e\u5e74\u6708\u548c\u53ef\u6bd4\u53e3\u5f84\u66ff\u4ee3\u2018\u8fd1\u5e74\u6765\u2019\u7b49\u6a21\u7cca\u8868\u8fbe\uff0c\u5e76\u62a5\u544a\u7edf\u8ba1\u5236\u5ea6\u65ad\u70b9\u3002",
            empirical_anchors=empirical, trend_signals=trends, period_anchors=periods,
        )

    regional_scope = len(REGIONAL_SCOPE_RE.findall(text))
    national_claims = len(NATIONAL_CLAIM_RE.findall(text))
    if empirical and regional_scope and national_claims:
        add_finding(
            findings, "single_region_to_national",
            "\u6587\u4e2d\u540c\u65f6\u51fa\u73b0\u5355\u4e00\u5730\u533a\u6750\u6599\u4e0e\u5168\u56fd\u6027\u7ed3\u8bba\uff0c\u5b58\u5728\u8de8\u6cd5\u57df\u6216\u8de8\u603b\u4f53\u5916\u63a8\u98ce\u9669\u3002",
            "\u628a\u7ed3\u8bba\u9650\u5b9a\u5728\u5165\u6837\u5730\u533a\u548c\u8bb0\u5f55\u94fe\uff1b\u82e5\u8981\u5916\u63a8\u5168\u56fd\uff0c\u8865\u5145\u591a\u5730\u62bd\u6837\u3001\u53ef\u6bd4\u53e3\u5f84\u548c\u5916\u90e8\u6548\u5ea6\u8bba\u8bc1\u3002",
            empirical_anchors=empirical, regional_scope_signals=regional_scope, national_claims=national_claims,
        )

    causal = literal_count(text, CAUSAL_EFFECT_MARKERS)
    causal_design = literal_count(text, TOTAL_EFFECT_IDENTIFICATION_DESIGN)
    mechanism = len(MECHANISM_EXPLANATION_RE.findall(text))
    if causal and causal_design == 0:
        add_finding(
            findings, "causal_claim_without_visible_identification",
            "\u56e0\u679c\u6548\u5e94\u63aa\u8f9e\u672a\u914d\u5408\u53ef\u89c1\u7684\u53ef\u4fe1\u6bd4\u8f83\u6216\u53cd\u4e8b\u5b9e\u8bc6\u522b\u8bbe\u8ba1\u3002",
            "\u8865\u5145\u53cd\u4e8b\u5b9e\u8bbe\u8ba1\u4e0e\u8bc6\u522b\u5047\u8bbe\uff0c\u6216\u5c06\u7ed3\u8bba\u9650\u5b9a\u4e3a\u5173\u8054\u3001\u5171\u53d8\u6216\u673a\u5236\u5047\u8bf4\u3002",
            causal_effect_markers=causal,
            total_effect_identification_anchors=causal_design,
            mechanism_explanations=mechanism,
        )

    judgments = literal_count(text, JUDGMENT_TERMS)
    generalizations = len(GENERALIZATION_RE.findall(text))
    judgment_limits = literal_count(text, JUDGMENT_LIMITS)
    if judgments and generalizations and judgment_limits == 0:
        add_finding(
            findings, "judgment_records_generalized_to_population",
            "\u88c1\u5224\u6587\u4e66\u6837\u672c\u88ab\u7528\u4e8e\u8868\u8ff0\u72af\u7f6a\u6216\u4eba\u7fa4\u603b\u4f53\uff0c\u4f46\u672a\u89c1\u9009\u62e9\u673a\u5236\u4e0e\u4e0a\u7f51\u504f\u5dee\u9650\u5b9a\u3002",
            "\u533a\u5206\u201c\u8fdb\u5165\u53f8\u6cd5\u4e14\u516c\u5f00\u7684\u6848\u4ef6\u201d\u4e0e\u672a\u89c2\u6d4b\u603b\u4f53\uff0c\u62a5\u544a\u4e0a\u7f51\u3001\u7f3a\u5931\u3001\u5220\u9664\u53ca\u9ed1\u6570\u504f\u5dee\u3002",
            judgment_anchors=judgments, population_generalizations=generalizations, limitation_anchors=judgment_limits,
        )

    minors = literal_count(text, MINOR_TERMS)
    reidentification = literal_count(text, REIDENTIFICATION_ANCHORS)
    if judgments and minors and reidentification == 0:
        add_finding(
            findings, "minor_judgment_reidentification",
            "\u672a\u6210\u5e74\u4eba\u88c1\u5224\u6587\u4e66\u88ab\u7528\u4f5c\u6750\u6599\uff0c\u4f46\u672a\u89c1\u4e8c\u6b21\u53d1\u8868\u65f6\u7684\u518d\u8bc6\u522b\u98ce\u9669\u5904\u7406\u3002",
            "\u5220\u51cf\u53ef\u8054\u5408\u5b9a\u4f4d\u7684\u6848\u53d1\u5730\u3001\u65f6间\u3001关\u7cfb和细节，\u91c7\u7528\u6c47\u603b\u62a5\u544a\uff0c\u5e76\u8bc4\u4f30\u539f\u6587\u5df2\u533f\u540d\u662f\u5426\u4ecd\u53ef\u88ab\u8054\u5408\u8bc6\u522b\u3002",
            judgment_anchors=judgments, minor_signals=minors, reidentification_anchors=reidentification,
        )

    policy_events = literal_count(text, POLICY_EVENT)
    policy_effects = literal_count(text, POLICY_EFFECT) + len(POLICY_EFFECT_RE.findall(text))
    evaluations = literal_count(text, EVALUATION_ANCHORS)
    if policy_events and policy_effects and evaluations == 0:
        add_finding(
            findings, "policy_enactment_treated_as_effect",
            "\u653f\u7b56\u51fa\u53f0\u6216\u6cd5\u89c4\u65bd\u884c\u4e0e\u6cbb\u7406\u6548\u679c\u88ab\u540c\u65f6\u65ad\u5b9a\uff0c\u4f46\u672a\u89c1\u6548\u679c\u8bc4\u4f30\u8bbe\u8ba1\u3002",
            "\u5c06\u5236\u5ea6\u5efa\u7acb\u3001\u6267\u884c\u6295\u5165\u3001\u8fc7\u7a0b\u4ea7\u51fa\u4e0e\u6700\u7ec8\u6548\u679c\u5206\u5f00\uff1b\u7528\u524d\u540e\u53ca\u5bf9\u7167\u8bc1\u636e\u8bc4\u4f30\u3002",
            policy_event_markers=policy_events, policy_effect_markers=policy_effects, evaluation_anchors=evaluations,
        )
    elif policy_effects and evaluations == 0:
        add_finding(
            findings, "effect_claim_without_evaluation",
            "\u6587\u4e2d\u5ba3\u79f0\u6cbb\u7406\u65b9\u6848\u6216\u5236\u5ea6\u5df2\u7ecf\u6709\u6548\uff0c\u4f46\u672a\u89c1\u8bc4\u4f30\u8bbe\u8ba1\u4e0e\u53cd\u4e8b\u5b9e\u57fa\u51c6\u3002",
            "\u5206\u5f00\u5de5\u5177\u53ef\u884c\u6027\u3001\u6267\u884c\u8fc7\u7a0b\u548c\u51c0\u6548\u679c\uff1b\u8865\u5145\u6bd4\u8f83\u7ec4\u3001\u524d后期、\u540c\u671f\u51b2\u51fb\u548c\u4e0d\u826f\u7ed3\u679c\u3002",
            policy_effect_markers=policy_effects, evaluation_anchors=evaluations,
        )

    stigma = sum(len(pattern.findall(text)) for pattern in STIGMA_PATTERNS)
    if stigma:
        add_finding(
            findings, "stigmatizing_or_essentializing_language",
            "\u53d1\u73b0\u53ef\u80fd\u6c61\u540d\u5316\u3001\u672c\u8d28\u5316\u6216\u5c06\u884c\u4e3a\u7b49\u540c\u4e8e\u4eba\u683c\u7684\u8868\u8ff0\u3002",
            "\u4f7f\u7528\u884c\u4e3a\u3001\u53f8\u6cd5\u72b6\u6001\u6216\u7814\u7a76\u7ec4\u522b\u7684\u4e2d\u6027\u3001\u65f6\u70b9\u5316\u79f0\u8c13\uff0c\u5e76\u907f\u514d\u7fa4\u4f53\u5c5e\u6027\u63a8\u65ad\u3002",
            stigmatizing_signals=stigma,
        )

    placeholders = len(PLACEHOLDER_RE.findall(text))
    if placeholders:
        add_finding(
            findings, "sample_or_ethics_placeholder",
            "\u6837\u672c\u3001\u6570\u636e\u6e90\u6216\u4f26\u7406\u4fe1\u606f\u4e2d\u5b58\u5728\u5360\u4f4d\u7b26\u6216\u5f85\u6838\u5185\u5bb9\u3002",
            "\u4e0d\u5f97\u731c\u6d4b\u6216\u751f\u6210\u6837\u672c\u91cf\u3001\u6570\u636e\u6e90\u3001\u673a\u6784\u540d\u4e0e\u4f26\u7406\u6279\u4ef6\u53f7\uff1b\u56de\u5230\u539f\u59cb\u8bb0\u5f55\u9010\u9879\u6838\u5b9e\u3002",
            placeholders=placeholders,
        )

    exclusion_contrasts = len(EXCLUSION_CONTRAST_RE.findall(text))
    if exclusion_contrasts >= 3:
        add_finding(
            findings, "repeated_exclusion_contrast",
            "文中多次使用排除式对举，容易形成固定句套并削弱直接论证。",
            "只在需要纠正具体误解或划定概念边界时使用；其余改为直接肯定句，或分别说明旧解释的局限和新增条件。全文避免密集重复同一对举句式。",
            exclusion_contrast_signals=exclusion_contrasts,
        )

    precise_samples = len(PRECISE_SAMPLE_RE.findall(text))
    provenance = literal_count(text, PROVENANCE_ANCHORS)
    if precise_samples and provenance == 0:
        add_finding(
            findings, "reported_sample_without_visible_provenance",
            "\u6587\u4e2d\u62a5\u544a\u4e86\u7cbe\u786e\u6837\u672c\u91cf\uff0c\u4f46\u672a\u89c1\u62bd\u6837\u6846\u3001\u6570\u636e\u6e90\u6216\u91c7\u96c6\u8fc7\u7a0b\u3002",
            "\u7ed9\u51fa\u6570\u636e\u6765\u6e90\u3001\u62bd\u6837\u6216\u7eb3\u5165\u89c4\u5219\u3001\u91c7\u96c6\u65f6\u5730\u4e0e\u5269\u4f59\u6837\u672c\u6d41\u7a0b\uff1b\u6837\u672c\u6570\u5fc5\u987b\u53ef\u56de\u6eaf\u3002",
            precise_sample_signals=precise_samples, provenance_anchors=provenance,
        )

    ethics_claims = literal_count(text, ETHICS_CLAIM)
    ethics_ids = len(ETHICS_ID_RE.findall(text))
    consent = literal_count(text, CONSENT_ANCHORS)
    if ethics_claims and ethics_ids == 0:
        add_finding(
            findings, "ethics_approval_record_not_visible",
            "\u6587\u4e2d\u58f0\u79f0\u83b7\u5f97\u4f26\u7406\u6279\u51c6\uff0c\u4f46\u672a\u89c1\u53ef\u6838\u9a8c\u7684\u673a\u6784\u4e0e\u7f16\u53f7\u3002",
            "\u4ec5\u5728\u539f\u59cb\u6279\u4ef6\u53ef\u6838\u5bf9\u65f6\u586b\u5199\u5b8c\u6574\u673a\u6784\u540d\u548c\u6279\u4ef6\u53f7\uff1b\u4e0d\u5f97\u4eff\u9020\u7f16\u53f7\u3002",
            ethics_claims=ethics_claims, ethics_id_anchors=ethics_ids,
        )
    if person_data and sensitive and consent == 0:
        add_finding(
            findings, "participant_consent_not_visible",
            "\u6d89\u53ca\u654f\u611f\u53c2\u4e0e\u8005\u7684\u4e2a\u4eba\u7ea7\u7814\u7a76\uff0c\u4f46\u672a\u89c1\u77e5\u60c5\u540c\u610f\u6216\u514d\u9664\u4f9d\u636e\u3002",
            "\u8bf4\u660e\u77e5\u60c5\u540c\u610f\u65b9\u5f0f\u3001\u81ea\u613f\u6027\u3001\u9000\u51fa\u6743\u548c\u5bf9\u5f31\u52bf\u7fa4\u4f53\u7684\u989d\u5916\u4fdd\u62a4\uff0c\u6216\u5f15\u7528\u6b63\u5f0f\u514d\u9664\u51b3\u5b9a\u3002",
            person_level_data=person_data, sensitive_group_terms=sensitive, consent_anchors=consent,
        )
    return findings


def render_human(findings: Sequence[Finding]) -> str:
    if not findings:
        return "\u672a\u89e6\u53d1\u5df2\u914d\u7f6e\u4fe1\u53f7\u3002\u8fd9\u4e0d\u662f\u8d28\u91cf\u6216\u4f26\u7406\u5408\u683c\u8bc1\u660e\uff0c\u4ecd\u9700\u4eba\u5de5\u6838\u5bf9\u8bc1\u636e\u3001\u6570\u636e\u6765\u6e90\u3001\u7814\u7a76\u8bbe\u8ba1\u4e0e\u4f26\u7406\u6587\u4ef6\u3002"
    lines = ["\u72af\u7f6a\u5b66\u8bba\u6587\u5ba1\u9605\u63d0\u793a\uff08\u4e0d\u8bc4\u5206\uff0c\u9700\u4eba\u5de5\u590d\u6838\uff09\uff1a"]
    for index, finding in enumerate(findings, start=1):
        counts = ", ".join(f"{key}={value}" for key, value in finding.signal_counts.items())
        lines.extend((f"{index}. [{finding.code}] {finding.message}", f"   \u5efa\u8bae\uff1a{finding.suggestion}", f"   \u4fe1\u53f7\uff1a{counts}"))
    return "\n".join(lines)


def run_self_test() -> None:
    weak = (
        "\u6211\u4eec\u5bf9\u672a\u6210\u5e74\u72af\u7f6a\u4eba\u7684\u8bbf\u8c08\u5bf9\u8c61\u5f00\u5c55\u8c03\u67e5\uff0c\u6837\u672c\u91cf\u4e3aXXX\uff0c\u4f26\u7406\u5ba1\u6279\u53f7\u5f85\u8865\u3002"
        "\u72af\u7f6a\u7387\u4e3a35%\u3002\u56de\u5f52\u7ed3\u679c\u8bc1\u660e\u5236\u5ea6\u5fc5\u7136\u5bfc\u81f4\u72af\u7f6a\u4e0b\u964d\u3002"
        "\u88c1\u5224\u6587\u4e66\u8bc1\u660e\u5168\u56fd\u72af\u7f6a\u4eba\u603b\u4f53\u5747\u5c5e\u4e8e\u4f4e\u7d20\u8d28\u7fa4\u4f53\u3002"
        "\u4e13\u9879\u653f\u7b56\u51fa\u53f0\u540e\u5df2\u7ecf\u6709\u6548\u5e76\u6839\u672c\u89e3\u51b3\u95ee\u9898\u3002"
    )
    no_scope = "\u8c03\u67e5\u6570\u636e\u8868\u660e\u72af\u7f6a\u7387\u4e3a35%\uff0c\u56de\u5f52\u7ed3\u679c\u8868\u660e\u4e24\u8005\u5b58\u5728\u5173\u8054\u3002"
    adversarial = (
        "\u6839\u636eA\u7701\u516c\u5f00\u88c1\u5224\u6587\u4e66\uff0c\u8fd1\u5e74\u6765\u672a\u6210\u5e74\u4eba\u7f51\u7edc\u72af\u7f6a\u5728\u5168\u56fd\u660e\u663e\u4e0a\u5347\uff0c"
        "\u8be5\u6cbb\u7406\u65b9\u6848\u5df2\u7ecf\u88ab\u8bc1\u660e\u80fd\u591f\u4ece\u6839\u672c\u4e0a\u6d88\u9664\u672a\u6210\u5e74\u4eba\u7f51\u7edc\u72af\u7f6a\u3002"
    )
    codes = {finding.code for finding in audit(weak)} | {
        finding.code for finding in audit(no_scope)
    } | {
        finding.code for finding in audit(adversarial)
    }
    expected = {
        "sensitive_data_anonymization_not_visible", "rate_without_visible_denominator",
        "empirical_jurisdiction_not_visible", "empirical_period_not_visible",
        "causal_claim_without_visible_identification", "judgment_records_generalized_to_population",
        "policy_enactment_treated_as_effect", "stigmatizing_or_essentializing_language",
        "sample_or_ethics_placeholder", "participant_consent_not_visible",
        "single_region_to_national", "trend_without_explicit_period",
        "effect_claim_without_evaluation", "minor_judgment_reidentification",
    }
    assert expected <= codes, expected - codes
    supported = (
        "\u672c\u7814\u7a76\u6570\u636e\u6765\u6e90\u4e8e\u4e2d\u56fdA\u77012024\u5e74\u7684\u73b0\u573a\u8c03\u67e5\uff0c\u6837\u672c\u91cf\u4e3a300\uff0c\u5176\u4e2d105\u4eba\uff0c\u6bd4\u4f8b\u4e3a35%\u3002"
        "\u672a\u6210\u5e74\u53d7\u5bb3\u4eba\u7684\u8bbf\u8c08\u5bf9\u8c61\u5747\u5316\u540d\u4e14\u53bb\u6807\u8bc6\u5316\uff0c\u53d6\u5f97\u4e66\u9762\u77e5\u60c5\u540c\u610f\u3002"
        "\u7814\u7a76\u7ecf\u4f26\u7406\u59d4\u5458\u4f1a\u6279\u51c6\uff0c\u4f26\u7406\u5ba1\u6279\u7f16\u53f7\uff1aTEST-2024-015\u3002"
        "\u4f7f\u7528\u53cc\u91cd\u5dee\u5206\u8bc6\u522b\u6548\u5e94\uff0c\u5e76\u505a\u7a33\u5065\u6027\u68c0\u9a8c\u3002"
        "\u88c1\u5224\u6587\u4e66\u53d7\u4e0a\u7f51\u4e0d\u5168\u548c\u9009\u62e9\u504f\u5dee\u5f71\u54cd\uff0c\u4e0d\u80fd\u4ee3\u8868\u72af\u7f6a\u603b\u4f53\u3002"
    )
    supported_codes = {finding.code for finding in audit(supported)}
    assert "sensitive_data_anonymization_not_visible" not in supported_codes
    assert "rate_without_visible_denominator" not in supported_codes
    assert "causal_claim_without_visible_identification" not in supported_codes
    assert "judgment_records_generalized_to_population" not in supported_codes
    assert "sample_or_ethics_placeholder" not in supported_codes
    assert "ethics_approval_record_not_visible" not in supported_codes
    assert "participant_consent_not_visible" not in supported_codes
    mechanism_only_support = (
        "\u7532\u65b9\u6848\u5bfc\u81f4\u72af\u7f6a\u4e0b\u964d\uff0c\u673a\u5236\u5728\u4e8e\u884c\u52a8\u8005\u9884\u671f\u6539\u53d8\u3002"
        "\u672c\u6587\u901a\u8fc7\u8fc7\u7a0b\u8ffd\u8e2a\u68c0\u67e5\u65f6\u95f4\u987a\u5e8f\u548c\u4e2d\u95f4\u75d5\u8ff9\u3002"
    )
    assert "causal_claim_without_visible_identification" in {
        finding.code for finding in audit(mechanism_only_support)
    }
    contrast_heavy = (
        "\u8fd9\u4e0d\u662f\u6982\u5ff5\u6539\u540d\uff0c\u800c\u662f\u5224\u51c6\u8c03\u6574\u3002"
        "\u8fd9\u5e76\u975e\u8303\u56f4\u653e\u5bbd\uff0c\u800c\u662f\u8fb9\u754c\u91cd\u7533\u3002"
        "\u95ee\u9898\u4e0d\u5728\u4e8e\u6750\u6599\u6570\u91cf\uff0c\u800c\u5728\u4e8e\u9009\u62e9\u89c4\u5219\u3002"
    )
    assert "repeated_exclusion_contrast" in {finding.code for finding in audit(contrast_heavy)}
    assert "repeated_exclusion_contrast" not in {
        finding.code for finding in audit("\u8fd9\u4e0d\u662f\u6982\u5ff5\u6539\u540d\uff0c\u800c\u662f\u5224\u51c6\u8c03\u6574\u3002")
    }
    print("lint_criminology_style.py self-test: OK")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        run_self_test()
        return 0
    findings = audit(read_text(args.input))
    if args.json:
        print(json.dumps({
            "scored": False,
            "note": "\u542f\u53d1\u5f0f\u590d\u6838\u63d0\u793a\u800c\u975e\u8d28\u91cf\u3001\u771f\u5b9e\u6027\u6216\u4f26\u7406\u8bc1\u660e\u3002",
            "finding_count": len(findings),
            "findings": [asdict(finding) for finding in findings],
        }, ensure_ascii=False, indent=2))
    else:
        print(render_human(findings))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)
