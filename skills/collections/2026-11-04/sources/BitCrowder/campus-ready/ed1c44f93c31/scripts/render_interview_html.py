#!/usr/bin/env python3
"""Render an optional self-contained interview preparation report."""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime
from html import escape
import json
from pathlib import Path
import re
import secrets
from typing import Any
import unicodedata
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = ROOT / "assets/interview-report-template.html"
PRACTICE_SCHEMA_VERSION = 1
PRACTICE_ID_PATTERN = re.compile(r"^practice-[0-9a-f]{64}$")
INITIAL_CARD_LIMIT = 100


def safe_json(payload: dict[str, Any]) -> str:
    """Encode JSON without allowing data to become HTML markup."""

    return (
        json.dumps(payload, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _render_priorities(priorities: list[Any]) -> str:
    if not priorities:
        priorities = ["登记现有材料", "确定面试轮次", "选择首个练习问题"]
    items = []
    for index, priority in enumerate(priorities[:3], start=1):
        items.append(
            '<li><span class="priority-index">'
            f"{index:02d}</span><span>{escape(_text(priority))}</span></li>"
        )
    return "\n".join(items)


def _render_answer(label: str, length: str, value: Any) -> str:
    content = escape(_text(value, "待补充"))
    status = "pending" if content == "待补充" else "complete"
    return (
        f'<section class="answer answer-{length}" data-answer-status="{status}">'
        f'<h4>{escape(label)}</h4><p>{content}</p></section>'
    )


def _render_question(question: dict[str, Any]) -> str:
    question_id = escape(_text(question.get("id"), "question"), quote=True)
    practice_id = escape(_text(question.get("practice_id")), quote=True)
    company = escape(_text(question.get("company"), "当前公司"), quote=True)
    round_name = escape(_text(question.get("round"), "未分轮"), quote=True)
    question_type = escape(_text(question.get("type"), "未分类"), quote=True)
    status = escape(_text(question.get("status"), "待补充"), quote=True)
    keywords = question.get("keywords") or []
    keyword_html = "".join(
        f"<li>{escape(_text(keyword))}</li>" for keyword in keywords
    )
    if not keyword_html:
        keyword_html = "<li>待补充</li>"

    missing_evidence = (
        question.get("status") == "缺少证据"
        or question.get("answer_status") == "missing_evidence"
    )
    answer_30 = "待补充" if missing_evidence else question.get("answer_30")
    answer_90 = "待补充" if missing_evidence else question.get("answer_90")
    answer_deep = "待补充" if missing_evidence else question.get("answer_deep")

    return f"""
<article id="question-{question_id}" class="question-card" data-id="{question_id}" data-company="{company}" data-round="{round_name}" data-type="{question_type}" data-status="{status}">
  <header class="question-header">
    <div class="question-meta">
      <span>{company}</span><span>{round_name}</span><span>{question_type}</span><span>{status}</span>
    </div>
    <label class="practice-check"><input type="checkbox" data-practice-id="{practice_id}"> 已练习</label>
  </header>
  <h3>{escape(_text(question.get("question"), "待补充问题"))}</h3>
  <p class="source"><span class="source-badge">来源｜{escape(_text(question.get("source"), "待补充"))}</span></p>
  <ul class="keywords">{keyword_html}</ul>
  <details class="answer-details" open>
    <summary>查看与折叠答案</summary>
    <div class="answers">
      {_render_answer("30 秒", "30", answer_30)}
      {_render_answer("90 秒", "90", answer_90)}
      {_render_answer("2–3 分钟", "deep", answer_deep)}
    </div>
  </details>
  <label class="practice-note-label">练习备注
    <textarea class="practice-note" data-practice-note="{practice_id}" maxlength="2000" rows="2" placeholder="记录要改进的一点"></textarea>
  </label>
</article>
""".strip()


def _render_pending_items(questions: list[Any]) -> str:
    items = []
    for question in questions:
        if not isinstance(question, dict) or question.get("status") not in {
            "待补充",
            "缺少证据",
        }:
            continue
        question_id = escape(_text(question.get("id"), "question"), quote=True)
        label = escape(_text(question.get("question"), "待补充问题"))
        items.append(f'<li><a href="#question-{question_id}">{label}</a></li>')
    if not items:
        return '<li class="pending-empty">暂无待补充问题</li>'
    return "\n".join(items)


def _normalized_search_text(question: dict[str, Any]) -> str:
    """Build one safe, normalized search index entry outside the browser hot path."""

    values: list[Any] = [
        question.get("company"),
        question.get("question"),
        question.get("round"),
        question.get("type"),
        question.get("status"),
        question.get("source"),
        question.get("answer_30"),
        question.get("answer_90"),
        question.get("answer_deep"),
    ]
    values.extend(question.get("keywords") or [])
    normalized = unicodedata.normalize(
        "NFKC", " ".join(_text(value) for value in values)
    ).casefold()
    return " ".join(normalized.split())


def _validated_report_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the practice namespace and remove blocked answer bodies defensively."""

    if not isinstance(payload, dict):
        raise ValueError("report payload must be an object")
    if (
        type(payload.get("practice_schema_version")) is not int
        or payload.get("practice_schema_version") != PRACTICE_SCHEMA_VERSION
    ):
        raise ValueError("practice_schema_version must be exact integer 1")
    workspace_id = payload.get("workspace_id")
    target_id = payload.get("target_id")
    if not isinstance(workspace_id, str) or not workspace_id:
        raise ValueError("workspace_id is required")
    if not isinstance(target_id, str) or not target_id:
        raise ValueError("target_id is required")
    expected_key = (
        f"campus-ready:{quote(workspace_id, safe='')}:{quote(target_id, safe='')}:practice"
    )
    if payload.get("practice_storage_key") != expected_key:
        raise ValueError("practice_storage_key does not match workspace and target")
    questions = payload.get("questions")
    if not isinstance(questions, list):
        raise ValueError("questions must be a list")
    seen_practice_ids: set[str] = set()
    safe_payload = deepcopy(payload)
    for position, question in enumerate(safe_payload["questions"]):
        if not isinstance(question, dict):
            raise ValueError(f"questions[{position}] must be an object")
        practice_id = question.get("practice_id")
        if not isinstance(practice_id, str) or not PRACTICE_ID_PATTERN.fullmatch(practice_id):
            raise ValueError(f"questions[{position}].practice_id is invalid")
        if practice_id in seen_practice_ids:
            raise ValueError(f"duplicate practice_id '{practice_id}'")
        seen_practice_ids.add(practice_id)
        display_status = question.get("status")
        answer_status = question.get("answer_status")
        explicitly_ready = (
            display_status == "已完成"
            and answer_status == "ready"
            and not question.get("missing_evidence", False)
        )
        if not explicitly_ready:
            missing = (
                display_status == "缺少证据"
                or answer_status == "missing_evidence"
                or bool(question.get("missing_evidence", False))
            )
            question["status"] = "缺少证据" if missing else "待补充"
            question["answer_status"] = "missing_evidence" if missing else "pending"
            for field in list(question):
                lowered = field.lower()
                if field != "answer_status" and (
                    "answer" in lowered or "回答" in field
                ):
                    question.pop(field, None)
            for field in ("answer_30", "answer_90", "answer_deep"):
                question[field] = "待补充"
        question["search_text"] = _normalized_search_text(question)
    return safe_payload


def render_report(payload: dict[str, Any], template_path: Path) -> str:
    """Return one offline HTML document for a validated report payload."""

    payload = _validated_report_payload(payload)
    template = Path(template_path).read_text(encoding="utf-8")
    title = escape(_text(payload.get("title"), "Campus Ready 面试准备"))
    priorities = _render_priorities(list(payload.get("priorities") or []))
    questions = payload.get("questions") or []
    cards = "\n".join(
        _render_question(question)
        for question in questions[:INITIAL_CARD_LIMIT]
        if isinstance(question, dict)
    )
    if not cards:
        cards = '<p class="empty">尚无问题卡。请先在 Codex 对话中完成材料整理。</p>'

    replacements = {
        "__REPORT_TITLE__": title,
        "__PRIORITIES__": priorities,
        "__QUESTION_CARDS__": cards,
        "__PENDING_ITEMS__": _render_pending_items(questions),
        "__REPORT_DATA__": safe_json(payload),
        "__CSP_NONCE__": secrets.token_urlsafe(18),
    }
    pattern = re.compile("|".join(map(re.escape, replacements)))
    return pattern.sub(lambda match: replacements[match.group(0)], template)


def _filename_component(value: Any, field: str) -> str:
    component = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", _text(value)).strip(" .-")
    if not component:
        raise ValueError(f"'{field}' is required for automatic version naming")
    return component


def next_versioned_output(directory: Path, payload: dict[str, Any]) -> Path:
    """Return the next non-overwriting <company>-<role>-<date>-vN.html path."""

    company = _filename_component(payload.get("company"), "company")
    role = _filename_component(payload.get("role"), "role")
    date = _filename_component(payload.get("date"), "date")
    if not re.fullmatch(r"\d{8}", date):
        raise ValueError("'date' must use YYYYMMDD for automatic version naming")
    try:
        datetime.strptime(date, "%Y%m%d")
    except ValueError as exc:
        raise ValueError("'date' must be a valid calendar date") from exc
    stem = f"{company}-{role}-{date}"
    pattern = re.compile(rf"^{re.escape(stem)}-v(\d+)\.html$")
    versions = [
        int(match.group(1))
        for path in directory.glob(f"{stem}-v*.html")
        if (match := pattern.fullmatch(path.name))
    ]
    return directory / f"{stem}-v{max(versions, default=0) + 1}.html"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render a self-contained offline interview report."
    )
    parser.add_argument("input", help="Report JSON")
    parser.add_argument("output", help="New HTML output path")
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    html = render_report(payload, Path(args.template))
    requested_output = Path(args.output)
    automatic = requested_output.is_dir() or not requested_output.suffix
    if automatic:
        requested_output.mkdir(parents=True, exist_ok=True)
        try:
            output = next_versioned_output(requested_output, payload)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        output = requested_output
        output.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            with output.open("x", encoding="utf-8") as handle:
                handle.write(html)
            break
        except FileExistsError:
            if not automatic:
                parser.error(f"output already exists: {output}")
            output = next_versioned_output(requested_output, payload)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
