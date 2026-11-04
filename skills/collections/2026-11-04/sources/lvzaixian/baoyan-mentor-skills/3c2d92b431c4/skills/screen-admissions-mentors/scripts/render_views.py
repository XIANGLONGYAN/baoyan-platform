from __future__ import annotations

import argparse
import hashlib
import os
import tempfile
from html import escape
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from validate_screening import ScreeningValidationError, validate_document


VIEW_NAMES = (
    Path("导师筛选总览.md"),
    Path("筛选证据/来源记录.md"),
    Path("待核实问题.md"),
)
HEADER = (
    "<!-- generated-from: mentor-outreach/screening.yaml -->\n"
    "<!-- screening-sha256: {digest} -->\n"
    "<!-- generated-by: screen-admissions-mentors/render_views.py -->\n"
)


def _load_validated(path: Path) -> tuple[Mapping[str, Any], str]:
    source = path.read_bytes()
    document = yaml.safe_load(source)
    validate_document(document)
    if not isinstance(document, Mapping):  # validate_document always raises first
        raise AssertionError("validated screening must be a mapping")
    return document, hashlib.sha256(source).hexdigest()


def _value(value: Any, default: str = "未知") -> str:
    if value is None or value == "":
        return default
    if isinstance(value, list):
        return "、".join(_value(item) for item in value) or default
    return (
        escape(str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " "))
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(_value(item) for item in row) + " |" for row in rows)
    return "\n".join(lines)


def _verification_priority(candidate: Mapping[str, Any]) -> str:
    if any(candidate.get(field) != "confirmed" for field in ("identity_status", "eligibility_status", "direction_status")):
        return "高：先核实身份、资格和方向"
    if candidate.get("unknown_dimensions"):
        return "中：核实未知培养维度"
    return "低：无待核实项"


def _summary(document: Mapping[str, Any]) -> str:
    candidates = document.get("candidates", [])
    rows = [
        (
            candidate.get("mentor_key"),
            candidate.get("display_name"),
            candidate.get("identity_status"),
            candidate.get("eligibility_status"),
            candidate.get("direction_status"),
            candidate.get("recommendation_layer"),
            candidate.get("workflow_state"),
            candidate.get("contact_readiness"),
            _verification_priority(candidate),
        )
        for candidate in candidates
        if isinstance(candidate, Mapping)
    ]
    return (
        "# 导师筛选总览\n\n"
        + _table(
            ("导师键", "展示名称", "身份", "资格", "方向", "建议层", "筛选状态", "联系准备度", "核实优先级"),
            rows,
        )
        + "\n\n本文仅是 `screening.yaml` 的派生阅读视图，不是培养质量排名或发送顺序。\n"
    )


def _sources(document: Mapping[str, Any]) -> str:
    sources = document.get("sources", [])
    claims = document.get("claims", [])
    source_rows = [
        (
            source.get("source_key"),
            source.get("mentor_key"),
            source.get("channel_id"),
            source.get("locator"),
            source.get("retrieved_at"),
            source.get("access_status"),
            source.get("disposition"),
        )
        for source in sources
        if isinstance(source, Mapping)
    ]
    claim_rows = [
        (
            claim.get("claim_key"),
            claim.get("mentor_key"),
            claim.get("dimension"),
            claim.get("claim_type"),
            claim.get("confidence"),
            claim.get("freshness"),
            claim.get("source_keys"),
        )
        for claim in claims
        if isinstance(claim, Mapping)
    ]
    return (
        "# 筛选证据与来源记录\n\n"
        "## 来源\n\n"
        + _table(("来源键", "导师键", "渠道", "URL", "获取日期", "访问状态", "处置"), source_rows)
        + "\n\n## Claim\n\n"
        + _table(("Claim 键", "导师键", "维度", "类型", "置信度", "时效", "来源键"), claim_rows)
        + "\n\n本文仅是 `screening.yaml` 的派生阅读视图，不是培养质量排名或发送顺序。\n"
    )


def _questions(document: Mapping[str, Any]) -> str:
    candidates = document.get("candidates", [])
    claims = document.get("claims", [])
    unknown_rows = [
        (candidate.get("mentor_key"), candidate.get("display_name"), candidate.get("unknown_dimensions"))
        for candidate in candidates
        if isinstance(candidate, Mapping) and candidate.get("unknown_dimensions")
    ]
    risk_rows = [
        (
            claim.get("claim_key"),
            claim.get("mentor_key"),
            claim.get("dimension"),
            claim.get("claim_type"),
            claim.get("confidence"),
            claim.get("freshness"),
        )
        for claim in claims
        if isinstance(claim, Mapping)
        and (
            claim.get("claim_type") in {"rumor", "unknown", "absence"}
            or claim.get("confidence") in {"low", "none"}
            or claim.get("freshness") in {"stale", "possibly_stale"}
        )
    ]
    next_rows = [
        (
            candidate.get("mentor_key"),
            candidate.get("display_name"),
            "核实身份、资格、方向及未知维度的当前同层次公开证据",
        )
        for candidate in candidates
        if isinstance(candidate, Mapping)
        and (
            candidate.get("unknown_dimensions")
            or candidate.get("identity_status") != "confirmed"
            or candidate.get("eligibility_status") != "confirmed"
            or candidate.get("direction_status") != "confirmed"
        )
    ]
    return (
        "# 待核实问题\n\n"
        "## 未知维度\n\n"
        + _table(("导师键", "展示名称", "未知维度"), unknown_rows)
        + "\n\n## 风险或不足证据\n\n"
        + _table(("Claim 键", "导师键", "维度", "类型", "置信度", "时效"), risk_rows)
        + "\n\n## 下一核实问题\n\n"
        + _table(("导师键", "展示名称", "下一步"), next_rows)
        + "\n\n本文仅是 `screening.yaml` 的派生阅读视图，不是培养质量排名或发送顺序。\n"
    )


def _contents(document: Mapping[str, Any], digest: str) -> dict[Path, str]:
    prefix = HEADER.format(digest=digest)
    return {
        VIEW_NAMES[0]: prefix + _summary(document),
        VIEW_NAMES[1]: prefix + _sources(document),
        VIEW_NAMES[2]: prefix + _questions(document),
    }


def render_views(screening_path: Path, output_dir: Path) -> str:
    document, digest = _load_validated(screening_path)
    contents = _contents(document, digest)
    if output_dir.exists() and not output_dir.is_dir():
        raise NotADirectoryError(output_dir)

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir.parent, prefix=".screening-views-") as staged_directory:
        staged = Path(staged_directory)
        for name, content in contents.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            if not path.read_text(encoding="utf-8").startswith(HEADER.format(digest=digest)):
                raise RuntimeError(f"staged header mismatch: {name}")

        output_dir.mkdir(parents=True, exist_ok=True)
        for name in VIEW_NAMES:
            destination = output_dir / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged / name, destination)
    return digest


def check_views(screening_path: Path, output_dir: Path) -> list[str]:
    _, digest = _load_validated(screening_path)
    expected_header = HEADER.format(digest=digest)
    findings: list[str] = []
    for name in VIEW_NAMES:
        try:
            current = (output_dir / name).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append(str(name))
            continue
        if not current.startswith(expected_header):
            findings.append(str(name))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成或检查 screening.yaml 的派生阅读视图")
    parser.add_argument("screening", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="只检查是否缺失或过期，不写文件")
    arguments = parser.parse_args(argv)
    try:
        if arguments.check:
            findings = check_views(arguments.screening, arguments.output)
            if findings:
                print("VIEWS=STALE paths=" + ",".join(findings))
                return 1
            print("VIEWS=PASS views=3")
            return 0
        digest = render_views(arguments.screening, arguments.output)
    except (OSError, yaml.YAMLError, ScreeningValidationError, ValueError):
        print("VIEWS=ERROR")
        return 1
    print(f"VIEWS=PASS views=3 screening_sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
