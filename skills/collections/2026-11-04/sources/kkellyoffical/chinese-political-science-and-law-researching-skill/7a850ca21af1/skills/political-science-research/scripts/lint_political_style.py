#!/usr/bin/env python3
"""Heuristically review Chinese political-science prose without scoring it.

This lightweight linter emits prompts for human review.  It checks whether
strong evidence claims have visible support signals, whether causal language
is paired with a design or mechanism, and whether variables, cases, and
mechanisms appear to be defined.  Findings are not proof of an error, and the
program never assigns a quality score or rewrites the user's prose.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence


STRONG_CLAIMS = (
    "证明",
    "充分说明",
    "显著影响",
    "必然导致",
    "决定了",
    "毫无疑问",
    "毋庸置疑",
    "完全证实",
)
EVIDENCE_ANCHORS = (
    "数据",
    "样本",
    "调查",
    "访谈",
    "回归",
    "实验",
    "档案",
    "史料",
    "案例显示",
    "研究发现",
    "结果表明",
    "稳健性检验",
)
CAUSAL_MARKERS = (
    "导致",
    "促使",
    "造成",
    "影响",
    "因果",
    "效应",
    "作用机制",
    "传导机制",
)
CAUSAL_DESIGN = (
    "识别策略",
    "自然实验",
    "随机实验",
    "断点回归",
    "双重差分",
    "工具变量",
    "倾向得分",
    "反事实",
    "过程追踪",
    "因果过程观察",
    "时间顺序",
    "机制检验",
)
CORRELATIONAL_MARKERS = ("相关关系", "相关分析", "回归分析", "统计相关")
VARIABLE_TERMS = ("变量", "因变量", "自变量", "中介变量", "调节变量")
VARIABLE_DEFINITIONS = (
    "定义为",
    "界定为",
    "操作化",
    "测量",
    "衡量",
    "指标",
    "编码为",
    "赋值",
)
CASE_TERMS = ("案例研究", "个案研究", "比较案例", "案例选择", "以此为例")
CASE_DEFINITIONS = (
    "选择该案例",
    "选取该案例",
    "案例选择",
    "典型性",
    "代表性",
    "最可能案例",
    "最不可能案例",
    "关键案例",
    "案例边界",
    "时间范围",
)
MECHANISM_DEFINITION_RE = re.compile(
    r"(?:所谓.{0,20}机制|机制(?:是指|在于|表现为)|"
    r"将.{0,20}机制(?:定义|界定)为|作用路径|中介环节|"
    r"通过.{0,35}(?:进而|从而|导致|影响))"
)
BOUNDARY_WORDS = (
    "适用范围",
    "边界条件",
    "研究局限",
    "本文的局限",
    "受限于",
    "仅限于",
    "不能推论",
    "外部效度",
    "仍需进一步",
)
CITATION_RE = re.compile(
    r"(?:\[[0-9]+(?:[-,，][0-9]+)*\]|[①②③④⑤⑥⑦⑧⑨⑩]|"
    r"\([^()\n]{1,30}(?:19|20)\d{2}[a-z]?\)|参见|详见)"
)


@dataclass(frozen=True)
class Finding:
    code: str
    level: str
    message: str
    suggestion: str
    signal_counts: dict[str, int]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Emit non-scoring review hints for Chinese political-science prose."
        )
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="UTF-8 text file, or - for stdin (omit only with --self-test).",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in heuristic tests and exit.",
    )
    args = parser.parse_args(argv)
    if not args.self_test and not args.input:
        parser.error("input is required unless --self-test is used")
    return args


def read_text(source: str) -> str:
    if source == "-":
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is not None:
            return buffer.read().decode("utf-8-sig", errors="strict")
        return sys.stdin.read().lstrip("\ufeff")
    return Path(source).read_text(encoding="utf-8-sig")


def literal_count(text: str, markers: tuple[str, ...]) -> int:
    return sum(text.count(marker) for marker in markers)


def audit(text: str) -> list[Finding]:
    """Return review hints; an empty list does not certify the prose."""

    findings: list[Finding] = []
    strong = literal_count(text, STRONG_CLAIMS)
    evidence = literal_count(text, EVIDENCE_ANCHORS)
    citations = len(CITATION_RE.findall(text))
    causal = literal_count(text, CAUSAL_MARKERS)
    design = literal_count(text, CAUSAL_DESIGN)
    correlational = literal_count(text, CORRELATIONAL_MARKERS)
    boundary = literal_count(text, BOUNDARY_WORDS)

    if strong and evidence + citations == 0:
        findings.append(
            Finding(
                "strong_claim_without_visible_support",
                "review",
                "Strong evidentiary wording appears without a visible data, source, or citation signal.",
                "Attach the relevant evidence and source, or qualify the claim to match what the design supports.",
                {"strong_claims": strong, "evidence_anchors": evidence, "citations": citations},
            )
        )
    elif strong > max(1, evidence + citations):
        findings.append(
            Finding(
                "evidence_wording_may_exceed_support",
                "review",
                "Strong claim signals outnumber visible evidence and citation anchors.",
                "Check each strong conclusion against a specific result, source, or inferential step.",
                {"strong_claims": strong, "evidence_anchors": evidence, "citations": citations},
            )
        )

    if causal and design == 0:
        findings.append(
            Finding(
                "causal_language_without_visible_design",
                "review",
                "Causal language appears without a visible identification strategy, process-tracing step, or mechanism test.",
                "State the causal design and assumptions, or use associational language where causality is not identified.",
                {"causal_markers": causal, "causal_design_anchors": design},
            )
        )
    if correlational and causal and design == 0:
        findings.append(
            Finding(
                "correlation_to_causation_risk",
                "review",
                "Correlational analysis and causal wording appear together without a visible identification anchor.",
                "Separate association from causal inference and explain any identification assumptions.",
                {
                    "correlational_markers": correlational,
                    "causal_markers": causal,
                    "causal_design_anchors": design,
                },
            )
        )

    variables = literal_count(text, VARIABLE_TERMS)
    variable_definitions = literal_count(text, VARIABLE_DEFINITIONS)
    if variables and variable_definitions == 0:
        findings.append(
            Finding(
                "variables_may_be_undefined",
                "review",
                "Variable terms appear without a visible definition, operationalization, measure, or coding rule.",
                "Define each core variable and report its measure, coding, unit, and expected direction.",
                {"variable_terms": variables, "definition_anchors": variable_definitions},
            )
        )

    cases = literal_count(text, CASE_TERMS)
    case_definitions = literal_count(text, CASE_DEFINITIONS)
    if cases and case_definitions == 0:
        findings.append(
            Finding(
                "case_selection_may_be_undefined",
                "review",
                "A case-study signal appears without a visible selection rationale or case boundary.",
                "Explain why the case is probative and delimit the unit, place, and time period.",
                {"case_terms": cases, "selection_or_boundary_anchors": case_definitions},
            )
        )

    mechanism_mentions = text.count("机制")
    mechanism_definitions = len(MECHANISM_DEFINITION_RE.findall(text))
    if mechanism_mentions and mechanism_definitions == 0:
        findings.append(
            Finding(
                "mechanism_may_be_undefined",
                "review",
                "Mechanism language appears without a visible definition or sequence of intervening steps.",
                "Specify actors, incentives or constraints, intervening steps, and observable implications.",
                {
                    "mechanism_mentions": mechanism_mentions,
                    "mechanism_definition_anchors": mechanism_definitions,
                },
            )
        )

    if causal >= 2 and boundary == 0:
        findings.append(
            Finding(
                "causal_scope_boundary_not_visible",
                "review",
                "Repeated causal signals appear without a visible scope condition or limitation.",
                "State the population, period, institutional setting, and conditions under which the inference may travel.",
                {"causal_markers": causal, "boundary_anchors": boundary},
            )
        )
    return findings


def render_human(findings: Sequence[Finding]) -> str:
    if not findings:
        return (
            "No configured signal triggered. This is not a quality certificate; "
            "human review of evidence, design, definitions, and scope is still required."
        )
    lines = [
        "Political-science style review hints (non-scoring; human validation required):"
    ]
    for index, finding in enumerate(findings, start=1):
        counts = ", ".join(
            f"{key}={value}" for key, value in finding.signal_counts.items()
        )
        lines.extend(
            (
                f"{index}. [{finding.code}] {finding.message}",
                f"   Suggestion: {finding.suggestion}",
                f"   Signals: {counts}",
            )
        )
    return "\n".join(lines)


def run_self_test() -> None:
    weak = (
        "回归分析发现两个变量具有统计相关关系，这证明制度必然导致参与上升。"
        "本文提出了作用机制，并采用案例研究。"
    )
    codes = {finding.code for finding in audit(weak)}
    assert "causal_language_without_visible_design" in codes
    assert "correlation_to_causation_risk" in codes
    assert "variables_may_be_undefined" in codes
    assert "case_selection_may_be_undefined" in codes
    assert "mechanism_may_be_undefined" in codes
    supported = (
        "本文将政治参与定义为过去一年中的制度化参与次数，以问卷指标测量。"
        "案例选择基于最不可能案例逻辑，案例边界为2018年至2022年。"
        "采用双重差分识别效应，并通过组织动员进而影响响应的机制。"
        "数据和稳健性检验结果表明存在影响。受限于样本，本研究的外部效度有限。"
    )
    supported_codes = {finding.code for finding in audit(supported)}
    assert "variables_may_be_undefined" not in supported_codes
    assert "case_selection_may_be_undefined" not in supported_codes
    assert "mechanism_may_be_undefined" not in supported_codes
    print("lint_political_style.py self-test: OK")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        run_self_test()
        return 0
    text = read_text(args.input)
    findings = audit(text)
    if args.json:
        print(
            json.dumps(
                {
                    "scored": False,
                    "note": (
                        "Heuristic review prompts only; absence or presence of a "
                        "finding is not a quality judgment."
                    ),
                    "finding_count": len(findings),
                    "findings": [asdict(finding) for finding in findings],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_human(findings))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)
