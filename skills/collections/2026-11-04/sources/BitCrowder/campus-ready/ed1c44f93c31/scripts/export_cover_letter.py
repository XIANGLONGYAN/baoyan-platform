#!/usr/bin/env python3
"""Publish four claim-gated cover-letter variants as local files only."""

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
    from .render_pdf import PdfRenderError, render_local_pdf
    from .validate_claims import CLAIM_PATTERN, parse_claim_markers
    from .workspace_state import ensure_workspace_directory, exclusive_file_lock, locate_workspace
else:
    from application_approvals import ApprovalError, approval_guard
    from render_pdf import PdfRenderError, render_local_pdf
    from validate_claims import CLAIM_PATTERN, parse_claim_markers
    from workspace_state import ensure_workspace_directory, exclusive_file_lock, locate_workspace


SECTIONS = {
    "中文正式求职信": "zh_formal",
    "English Cover Letter": "en_cover_letter",
    "招聘系统精简版": "portal_short",
    "招聘者或内推人短消息": "recruiter_message",
}
LINE_ROLES = {
    "岗位原因：": "reason",
    "Role reason: ": "reason",
    "证据一：": "evidence_one",
    "Evidence 1: ": "evidence_one",
    "证据二：": "evidence_two",
    "Evidence 2: ": "evidence_two",
    "可解决问题：": "contribution",
    "Contribution: ": "contribution",
    "行动邀请：": "invitation",
    "Invitation: ": "invitation",
}
REQUIRED_ROLES = {"reason", "evidence_one", "evidence_two", "contribution", "invitation"}
VARIANT_LIMITS = {
    "zh_formal": 5000,
    "en_cover_letter": 6000,
    "portal_short": 1000,
    "recruiter_message": 600,
}
PROHIBITED_UNVERIFIED_PHRASES = (
    "长期关注",
    "认同贵司文化",
    "内部推荐",
    "内推关系",
    "long followed",
    "culture fit",
    "internal referral",
)
VERSION_PATTERN = re.compile(r"^v([0-9]{3})$")


class CoverLetterExportError(RuntimeError):
    """Raised when a cover letter cannot be safely published."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_sections(audit_text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in audit_text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading not in SECTIONS or heading in sections:
                raise CoverLetterExportError(
                    f"E_COVER_STRUCTURE: unknown or duplicate section '{heading}'"
                )
            current = heading
            sections[current] = []
        elif line:
            if current is None:
                raise CoverLetterExportError("E_COVER_STRUCTURE: content appears before a section")
            sections[current].append(line)
    if set(sections) != set(SECTIONS):
        missing = sorted(set(SECTIONS) - set(sections))
        raise CoverLetterExportError(f"E_COVER_STRUCTURE: missing sections {missing}")

    rendered: dict[str, str] = {}
    for heading, lines in sections.items():
        roles: dict[str, str] = {}
        claims_by_role: dict[str, set[str]] = {}
        for line in lines:
            match = next(
                ((prefix, role) for prefix, role in LINE_ROLES.items() if line.startswith(prefix)),
                None,
            )
            if match is None:
                raise CoverLetterExportError(
                    f"E_COVER_STRUCTURE: unlabelled line in '{heading}'"
                )
            prefix, role = match
            if role in roles or not line[len(prefix) :].strip():
                raise CoverLetterExportError(
                    f"E_COVER_STRUCTURE: duplicate or empty {role} in '{heading}'"
                )
            markers = parse_claim_markers(line)
            if markers.malformed_markers:
                raise CoverLetterExportError("E_COVER_CLAIM: malformed claim marker")
            marker_ids = set(markers.referenced_ids)
            if role in {"evidence_one", "evidence_two", "contribution"} and not marker_ids:
                raise CoverLetterExportError(
                    f"E_COVER_STRUCTURE: {role} needs a claim marker"
                )
            if role in {"reason", "invitation"} and marker_ids:
                raise CoverLetterExportError(
                    f"E_COVER_STRUCTURE: {role} must not contain personal evidence"
                )
            roles[role] = line
            claims_by_role[role] = marker_ids
        if set(roles) != REQUIRED_ROLES:
            raise CoverLetterExportError(
                f"E_COVER_STRUCTURE: '{heading}' needs reason, two evidence points, contribution, and invitation"
            )
        evidence_ids = claims_by_role["evidence_one"] | claims_by_role["evidence_two"]
        if len(evidence_ids) < 2:
            raise CoverLetterExportError(
                f"E_COVER_STRUCTURE: '{heading}' needs two distinct evidence claims"
            )
        reason_body = next(
            roles["reason"][len(prefix) :].strip()
            for prefix, role in LINE_ROLES.items()
            if role == "reason" and roles["reason"].startswith(prefix)
        )
        invitation_body = next(
            roles["invitation"][len(prefix) :].strip()
            for prefix, role in LINE_ROLES.items()
            if role == "invitation" and roles["invitation"].startswith(prefix)
        )
        if not reason_body.casefold().startswith(
            ("该岗位", "this role", "the role", "this position")
        ):
            raise CoverLetterExportError(
                f"E_COVER_STRUCTURE: '{heading}' reason must stay role-specific"
            )
        if not invitation_body.casefold().startswith(
            ("期待", "i would welcome", "i look forward")
        ):
            raise CoverLetterExportError(
                f"E_COVER_STRUCTURE: '{heading}' invitation must stay concise"
            )
        lowered = "\n".join(lines).casefold()
        if any(phrase.casefold() in lowered for phrase in PROHIBITED_UNVERIFIED_PHRASES):
            raise CoverLetterExportError(
                "E_COVER_FABRICATION: unsupported interest, culture, or referral language"
            )
        rendered[SECTIONS[heading]] = "\n".join(
            CLAIM_PATTERN.sub("", roles[role]).rstrip()
            for role in ("reason", "evidence_one", "evidence_two", "contribution", "invitation")
        ) + "\n"
        variant_key = SECTIONS[heading]
        if len(rendered[variant_key]) > VARIANT_LIMITS[variant_key]:
            raise CoverLetterExportError(
                f"E_COVER_LENGTH: '{heading}' exceeds its channel limit"
            )
    return rendered


def _build_html(variants: dict[str, str]) -> str:
    sections = []
    labels = {value: key for key, value in SECTIONS.items()}
    for key in ("zh_formal", "en_cover_letter", "portal_short", "recruiter_message"):
        paragraphs = "\n".join(
            f"<p>{html.escape(line)}</p>" for line in variants[key].splitlines()
        )
        sections.append(f"<section><h2>{html.escape(labels[key])}</h2>{paragraphs}</section>")
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src 'none'">
<title>求职信本地交付</title><style>
@page { size: A4; margin: 18mm; } body { font-family: Arial, 'PingFang SC', sans-serif; color: #111; line-height: 1.6; }
section { break-after: page; } section:last-child { break-after: auto; } h2 { font-size: 18pt; } p { white-space: pre-wrap; }
</style></head><body><main>""" + "".join(sections) + "</main></body></html>\n"


def _next_version(output_root: Path) -> tuple[int, Path]:
    versions: list[int] = []
    for entry in output_root.iterdir():
        if entry.name.startswith("."):
            continue
        match = VERSION_PATTERN.fullmatch(entry.name)
        if not match or not entry.is_dir() or entry.is_symlink():
            raise CoverLetterExportError(
                f"E_COVER_VERSION: unexpected output entry '{entry.name}'"
            )
        versions.append(int(match.group(1)))
    version = max(versions, default=0) + 1
    if version > 999:
        raise CoverLetterExportError("E_COVER_VERSION: version limit reached")
    return version, output_root / f"v{version:03d}"


def _write_publication(stage: Path, variants: dict[str, str], html_text: str) -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for key, text in variants.items():
        path = stage / f"{key}.md"
        path.write_text(text, encoding="utf-8")
        paths[key] = path
    html_path = stage / "print.html"
    html_path.write_text(html_text, encoding="utf-8")
    paths["html"] = html_path
    return paths


def export_cover_letter(
    root: Path, audit_path: Path, target_id: str, approval_id: str
) -> dict[str, object]:
    """Publish four local variants while holding the approval dependency lock."""

    workspace = locate_workspace(root)
    try:
        audit_text = Path(audit_path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise CoverLetterExportError(f"E_COVER_INPUT: {exc}") from exc
    variants = _parse_sections(audit_text)
    html_text = _build_html(variants)
    output_root = workspace / "targets" / target_id / "outputs/cover-letters"
    stage: Path | None = None
    published = False
    try:
        with approval_guard(root, approval_id, audit_path) as guarded:
            approval = guarded["approval"]
            if approval["target_id"] != target_id or approval["artifact_type"] != "cover_letter":
                raise CoverLetterExportError(
                    "E_COVER_APPROVAL: approval belongs to another target or artifact"
                )
            target = workspace / "targets" / target_id
            outputs = target / "outputs"
            ensure_workspace_directory(
                workspace, outputs, label="target outputs", create=True
            )
            ensure_workspace_directory(
                workspace, output_root, label="cover-letter output", create=True
            )
            lock = output_root / ".cover-letter.lock"
            with exclusive_file_lock(lock, workspace=workspace):
                version, final = _next_version(output_root)
                stage = Path(tempfile.mkdtemp(prefix=".cover-stage-", dir=output_root))
                paths = _write_publication(stage, variants, html_text)
                pdf_result = render_local_pdf(paths["html"], stage / "cover-letter.pdf")
                artifacts: dict[str, dict[str, Any]] = {}
                for kind, path in paths.items():
                    data = path.read_bytes()
                    artifacts[kind] = {
                        "path": path.name,
                        "sha256": _sha(data),
                        "size": len(data),
                    }
                if pdf_result["status"] == "generated":
                    pdf = stage / "cover-letter.pdf"
                    data = pdf.read_bytes()
                    artifacts["pdf"] = {
                        "path": pdf.name,
                        "sha256": _sha(data),
                        "size": len(data),
                    }
                manifest = {
                    "schema_version": 1,
                    "version": version,
                    "target_id": target_id,
                    "approval_id": approval_id,
                    "approval_record_sha256": approval["record_sha256"],
                    "content_sha256": approval["content_sha256"],
                    "claim_ids": approval["claim_ids"],
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "artifacts": artifacts,
                    "pdf_status": pdf_result["status"],
                    "pdf_reason": pdf_result.get("reason"),
                    "delivery": "local_only",
                }
                (stage / "manifest.json").write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                os.replace(stage, final)
                stage = None
                published = True
        variant_paths = {
            key: str((final / f"{key}.md").resolve()) for key in variants
        }
        return {
            "status": "published",
            "version": version,
            "target_id": target_id,
            "variants": variant_paths,
            "html": str((final / "print.html").resolve()),
            "pdf": str((final / "cover-letter.pdf").resolve())
            if (final / "cover-letter.pdf").is_file()
            else None,
            "pdf_status": pdf_result["status"],
            "manifest": str((final / "manifest.json").resolve()),
            "next_action": "检查文本后自行粘贴到目标渠道",
        }
    except CoverLetterExportError:
        raise
    except (ApprovalError, PdfRenderError) as exc:
        raise CoverLetterExportError(f"E_COVER_APPROVAL: {exc}") from exc
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        raise CoverLetterExportError(f"E_COVER_DELIVERY: {exc}") from exc
    finally:
        if not published and stage is not None and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
