#!/usr/bin/env python3
"""Publish a claim-gated single-column ATS résumé and optional verified PDF."""

from __future__ import annotations

from datetime import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

if __package__:
    from .application_approvals import ApprovalError, approval_guard
    from .render_pdf import PdfRenderError, render_and_validate_pdf
    from .resume_lifecycle import ResumeLifecycleError, register_tailored_draft
    from .validate_claims import CLAIM_PATTERN, parse_claim_markers
    from .workspace_state import ensure_workspace_directory, exclusive_file_lock, locate_workspace
else:
    from application_approvals import ApprovalError, approval_guard
    from render_pdf import PdfRenderError, render_and_validate_pdf
    from resume_lifecycle import ResumeLifecycleError, register_tailored_draft
    from validate_claims import CLAIM_PATTERN, parse_claim_markers
    from workspace_state import ensure_workspace_directory, exclusive_file_lock, locate_workspace


CORE_SECTIONS = ("联系方式", "教育经历", "技能")
EXPERIENCE_SECTIONS = ("项目经历", "实习经历")
VERSION_PATTERN = re.compile(r"^v([0-9]{3})$")
MAX_AUDIT_CHARACTERS = 3000
UNSAFE_MARKUP = re.compile(
    r"<\s*(?:img|svg|table|iframe|script)|!\[[^]]*\]\(|display\s*:\s*none|position\s*:\s*absolute|font-size\s*:\s*[0-9](?:px|pt)",
    re.IGNORECASE,
)


class ATSExportError(RuntimeError):
    """Raised when ATS content, evidence, approval, or delivery is unsafe."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_resume(audit_text: str) -> tuple[str, list[str], str]:
    if UNSAFE_MARKUP.search(audit_text) or "|---" in audit_text:
        raise ATSExportError("E_ATS_LAYOUT: images, tables, hidden, or positioned content is forbidden")
    lines = audit_text.splitlines()
    title: str | None = None
    sections: list[str] = []
    current_section: str | None = None
    clean_lines: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            clean_lines.append("")
            continue
        if line.startswith("# ") and not line.startswith("## "):
            title_markers = parse_claim_markers(line)
            if (
                title is not None
                or title_markers.malformed_markers
                or not title_markers.referenced_ids
            ):
                raise ATSExportError(
                    "E_ATS_STRUCTURE: title must be one claim-backed candidate name"
                )
            title = CLAIM_PATTERN.sub("", line[2:]).strip()
            clean_lines.append("# " + title)
            continue
        if line.startswith("## "):
            current_section = line[3:].strip()
            if current_section in sections or parse_claim_markers(line).referenced_ids:
                raise ATSExportError("E_ATS_STRUCTURE: section heading is duplicate or marked")
            sections.append(current_section)
            clean_lines.append(line)
            continue
        if current_section is None:
            raise ATSExportError("E_ATS_STRUCTURE: résumé content must be inside a section")
        markers = parse_claim_markers(line)
        if markers.malformed_markers or not markers.referenced_ids:
            raise ATSExportError("E_ATS_CLAIM: every résumé content line needs an exact claim marker")
        clean_lines.append(CLAIM_PATTERN.sub("", line).rstrip())
    required_present = all(section in sections for section in CORE_SECTIONS)
    experience_present = any(section in sections for section in EXPERIENCE_SECTIONS)
    standard_order = [
        section
        for section in ("联系方式", "教育经历", "项目经历", "实习经历", "技能")
        if section in sections
    ]
    actual_standard_order = [
        section
        for section in sections
        if section in set(CORE_SECTIONS) | set(EXPERIENCE_SECTIONS)
    ]
    if (
        not title
        or not required_present
        or not experience_present
        or actual_standard_order != standard_order
    ):
        raise ATSExportError(
            "E_ATS_STRUCTURE: résumé needs claim-backed name and ordered 联系方式、教育经历、项目或实习经历、技能"
        )
    return title, sections, "\n".join(clean_lines).strip() + "\n"


def _body_html(clean_markdown: str) -> str:
    output: list[str] = []
    in_list = False
    for raw in clean_markdown.splitlines():
        line = raw.strip()
        if not line:
            if in_list:
                output.append("</ul>")
                in_list = False
            continue
        if line.startswith("## "):
            if in_list:
                output.append("</ul>")
                in_list = False
            output.append(f"<h2>{html.escape(line[3:].strip())}</h2>")
        elif line.startswith("# "):
            output.append(f"<h1>{html.escape(line[2:].strip())}</h1>")
        elif line.startswith("- "):
            if not in_list:
                output.append("<ul>")
                in_list = True
            output.append(f"<li>{html.escape(line[2:].strip())}</li>")
        else:
            if in_list:
                output.append("</ul>")
                in_list = False
            output.append(f"<p>{html.escape(line)}</p>")
    if in_list:
        output.append("</ul>")
    return "\n".join(output)


def build_ats_html(audit_text: str, target: dict[str, Any]) -> str:
    title, _, clean = _parse_resume(audit_text)
    template_path = Path(__file__).resolve().parents[1] / "assets/ats-resume.html"
    try:
        template = template_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ATSExportError(f"E_ATS_TEMPLATE: {exc}") from exc
    if set(re.findall(r"\{\{([A-Z]+)\}\}", template)) != {"TITLE", "BODY"}:
        raise ATSExportError("E_ATS_TEMPLATE: template placeholders are invalid")
    return template.replace("{{TITLE}}", html.escape(title)).replace(
        "{{BODY}}", _body_html(clean)
    )


def _keyword_check(audit_text: str, job: dict[str, Any], claims: dict[str, str]) -> None:
    phrases = [
        value.strip()
        for field in ("requirements", "responsibilities")
        for value in job.get(field, [])
        if isinstance(value, str) and len(value.strip()) >= 2
    ]
    for line in audit_text.splitlines():
        folded = line.casefold()
        marker_ids = parse_claim_markers(line).referenced_ids
        for phrase in phrases:
            count = folded.count(phrase.casefold())
            if not count:
                continue
            if count > 3 or not any(
                phrase.casefold() in claims.get(claim_id, "").casefold()
                for claim_id in marker_ids
            ):
                raise ATSExportError(
                    f"E_ATS_KEYWORD_EVIDENCE: JD keyword '{phrase}' lacks same-line claim evidence or is repeated"
                )


def _next_version(output_root: Path) -> tuple[int, Path]:
    versions: list[int] = []
    for entry in output_root.iterdir():
        if entry.name.startswith("."):
            continue
        match = VERSION_PATTERN.fullmatch(entry.name)
        if not match or not entry.is_dir() or entry.is_symlink():
            raise ATSExportError(f"E_ATS_VERSION: unexpected output entry '{entry.name}'")
        versions.append(int(match.group(1)))
    version = max(versions, default=0) + 1
    if version > 999:
        raise ATSExportError("E_ATS_VERSION: version limit reached")
    return version, output_root / f"v{version:03d}"


def export_ats_resume(
    root: Path, audit_path: Path, target_id: str, approval_id: str
) -> dict[str, object]:
    workspace = locate_workspace(root)
    try:
        audit_text = Path(audit_path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ATSExportError(f"E_ATS_INPUT: {exc}") from exc
    title, sections, clean_markdown = _parse_resume(audit_text)
    if len(clean_markdown) > MAX_AUDIT_CHARACTERS:
        raise ATSExportError(
            "E_ATS_PAGE_BUDGET: 内容超过一页预算；请优先删减低相关、重复或缺少量化价值的条目"
        )
    target_dir = workspace / "targets" / target_id
    try:
        job = json.loads((target_dir / "jd/job.json").read_text(encoding="utf-8"))
        claims_payload = json.loads(
            (workspace / "candidate/claims.json").read_text(encoding="utf-8")
        )
        claims = {
            item["id"]: item["text"]
            for item in claims_payload["claims"]
            if isinstance(item, dict)
        }
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ATSExportError(f"E_ATS_INPUT: target or claims are invalid: {exc}") from exc
    _keyword_check(audit_text, job, claims)
    rendered_html = build_ats_html(audit_text, job)
    output_root = target_dir / "outputs/ats-resumes"
    stage: Path | None = None
    final: Path | None = None
    registered = False
    try:
        with approval_guard(root, approval_id, audit_path) as guarded:
            approval = guarded["approval"]
            if approval["target_id"] != target_id or approval["artifact_type"] != "ats_resume":
                raise ATSExportError("E_ATS_APPROVAL: approval belongs to another target or artifact")
            current_job = json.loads((target_dir / "jd/job.json").read_text(encoding="utf-8"))
            current_claims_payload = json.loads(
                (workspace / "candidate/claims.json").read_text(encoding="utf-8")
            )
            current_claims = {
                item["id"]: item["text"] for item in current_claims_payload["claims"]
            }
            _keyword_check(audit_text, current_job, current_claims)
            outputs = target_dir / "outputs"
            ensure_workspace_directory(workspace, outputs, label="target outputs", create=True)
            ensure_workspace_directory(workspace, output_root, label="ATS output", create=True)
            with exclusive_file_lock(output_root / ".ats-resume.lock", workspace=workspace):
                version, final = _next_version(output_root)
                stage = Path(tempfile.mkdtemp(prefix=".ats-stage-", dir=output_root))
                markdown_path = stage / "resume.md"
                html_path = stage / "resume.html"
                pdf_path = stage / "resume.pdf"
                markdown_path.write_text(clean_markdown, encoding="utf-8")
                html_path.write_text(rendered_html, encoding="utf-8")
                validation = render_and_validate_pdf(
                    html_path,
                    pdf_path,
                    expected_fields=[title],
                    expected_sections=[
                        section
                        for section in sections
                        if section in set(CORE_SECTIONS) | set(EXPERIENCE_SECTIONS)
                    ],
                )
                artifacts: dict[str, dict[str, object]] = {}
                for kind, path in (("markdown", markdown_path), ("html", html_path)):
                    data = path.read_bytes()
                    artifacts[kind] = {"path": path.name, "sha256": _sha(data), "size": len(data)}
                if pdf_path.is_file():
                    data = pdf_path.read_bytes()
                    artifacts["pdf"] = {"path": pdf_path.name, "sha256": _sha(data), "size": len(data)}
                manifest = {
                    "schema_version": 1,
                    "version": version,
                    "target_id": target_id,
                    "approval_id": approval_id,
                    "approval_record_sha256": approval["record_sha256"],
                    "claim_ids": approval["claim_ids"],
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "content_status": "validated",
                    "html_status": "generated",
                    **validation,
                    "artifacts": artifacts,
                    "delivery": "local_only",
                }
                manifest_path = stage / "manifest.json"
                manifest_path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                os.replace(stage, final)
                stage = None
                artifact = final / "resume.pdf" if (final / "resume.pdf").is_file() else final / "resume.html"
                draft = register_tailored_draft(
                    workspace, target_id, artifact, final / "manifest.json"
                )
                registered = True
        return {
            "status": "published",
            "version": version,
            "target_id": target_id,
            "resume_id": draft["resume_id"],
            "kind": "tailored_draft",
            "markdown": str((final / "resume.md").resolve()),
            "html": str((final / "resume.html").resolve()),
            "pdf": str((final / "resume.pdf").resolve()) if (final / "resume.pdf").is_file() else None,
            "manifest": str((final / "manifest.json").resolve()),
            "content_status": "validated",
            "html_status": "generated",
            "pdf_status": validation["pdf_status"],
            "ats_parseability": validation["ats_parseability"],
            "visual_review": validation["visual_review"],
            "user_confirmation": validation["user_confirmation"],
            "messages": validation["messages"],
            "next_action": "检查版面和内容；实际投递后再明确确认提交版本",
        }
    except ATSExportError:
        raise
    except (ApprovalError, PdfRenderError) as exc:
        raise ATSExportError(f"E_ATS_APPROVAL: {exc}") from exc
    except (ResumeLifecycleError, OSError, RuntimeError, ValueError, UnicodeError) as exc:
        raise ATSExportError(f"E_ATS_DELIVERY: {exc}") from exc
    finally:
        if stage is not None and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        if final is not None and final.exists() and not registered:
            shutil.rmtree(final, ignore_errors=True)
