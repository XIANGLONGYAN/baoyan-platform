#!/usr/bin/env python3
"""Render trusted local HTML with a locally installed Chromium browser."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile


BROWSER_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/microsoft-edge",
)
REMOTE_RESOURCE_PATTERN = re.compile(
    r"(?:src|href)\s*=\s*['\"]\s*(?:https?:|//|file:|ftp:)"
    r"|url\s*\(\s*['\"]?\s*(?:https?:|//|file:|ftp:)"
    r"|@import\s+(?:url\s*\()?\s*['\"]?\s*(?:https?:|//|file:|ftp:)",
    re.IGNORECASE,
)


class PdfRenderError(RuntimeError):
    """Raised when local HTML violates a render safety boundary."""


def discover_browser() -> Path | None:
    for candidate in BROWSER_CANDIDATES:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return path
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        discovered = shutil.which(name)
        if discovered:
            return Path(discovered)
    return None


def _safe_html(path: Path) -> tuple[Path, str]:
    candidate = Path(path).expanduser()
    try:
        info = candidate.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError("input must be a regular non-symlink file")
        resolved = candidate.resolve(strict=True)
        text = candidate.read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as exc:
        raise PdfRenderError(f"E_PDF_INPUT: {exc}") from exc
    if REMOTE_RESOURCE_PATTERN.search(text):
        raise PdfRenderError("E_PDF_REMOTE_RESOURCE: remote or file subresource is blocked")
    return resolved, text


def render_local_pdf(
    html_path: Path, pdf_path: Path, *, timeout: float = 20.0
) -> dict[str, object]:
    """Return generated or an honest unavailable result; never install dependencies."""

    html, _ = _safe_html(Path(html_path))
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise PdfRenderError("E_PDF_TIMEOUT: timeout must be positive")
    raw_output = Path(pdf_path).expanduser()
    try:
        if raw_output.exists() and raw_output.is_symlink():
            raise PdfRenderError("E_PDF_OUTPUT: output cannot be a symlink")
        output = raw_output.resolve()
    except OSError as exc:
        raise PdfRenderError(f"E_PDF_OUTPUT: {exc}") from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    browser = discover_browser()
    if browser is None:
        return {"status": "unavailable", "reason": "browser_not_found"}
    output.unlink(missing_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="campus-ready-pdf-") as profile:
            command = [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-extensions",
                "--disable-sync",
                "--no-first-run",
                "--no-pdf-header-footer",
                f"--user-data-dir={profile}",
                f"--print-to-pdf={output}",
                html.as_uri(),
            ]
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=float(timeout),
                check=False,
            )
    except subprocess.TimeoutExpired:
        output.unlink(missing_ok=True)
        return {"status": "unavailable", "reason": "browser_timeout"}
    except OSError as exc:
        output.unlink(missing_ok=True)
        return {"status": "unavailable", "reason": f"browser_launch_failed:{type(exc).__name__}"}
    if completed.returncode != 0:
        output.unlink(missing_ok=True)
        return {"status": "unavailable", "reason": "browser_failed"}
    try:
        data = output.read_bytes()
    except OSError:
        data = b""
    if not data.startswith(b"%PDF-"):
        output.unlink(missing_ok=True)
        return {"status": "unavailable", "reason": "invalid_pdf_output"}
    return {"status": "generated", "path": str(output), "size": len(data)}


def validate_ats_pdf(
    pdf_path: Path,
    expected_fields: list[str],
    expected_sections: list[str],
    *,
    tools: dict[str, str | None] | None = None,
    timeout: float = 15.0,
) -> dict[str, object]:
    """Verify page count, text layer, required fields, and reading order."""

    pdf = Path(pdf_path).expanduser().resolve()
    try:
        data = pdf.read_bytes()
    except OSError as exc:
        raise PdfRenderError(f"E_ATS_PDF_INPUT: {exc}") from exc
    if not data.startswith(b"%PDF-"):
        raise PdfRenderError("E_ATS_PDF_INPUT: file does not have a PDF signature")
    discovered = tools or {
        "pdfinfo": shutil.which("pdfinfo"),
        "pdftotext": shutil.which("pdftotext"),
    }
    result: dict[str, object] = {
        "pdf_status": "generated",
        "page_count_status": "not_verified",
        "text_layer": "not_verified",
        "required_fields": "not_verified",
        "section_order": "not_verified",
        "ats_parseability": "not_verified",
        "visual_review": "not_completed",
        "user_confirmation": "pending",
        "messages": [],
    }
    if not discovered.get("pdfinfo") or not discovered.get("pdftotext"):
        result["messages"] = [
            "缺少 pdfinfo 或 pdftotext，未完成 ATS 可解析性检查。"
        ]
        return result
    try:
        info = subprocess.run(
            [str(discovered["pdfinfo"]), str(pdf)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        extracted = subprocess.run(
            [str(discovered["pdftotext"]), "-layout", str(pdf), "-"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        result["messages"] = [f"PDF 本地验证工具不可用：{type(exc).__name__}"]
        return result
    if info.returncode != 0 or extracted.returncode != 0:
        result["messages"] = ["PDF 本地验证工具执行失败，未完成可解析性检查。"]
        return result
    page_match = re.search(r"^Pages:\s*([0-9]+)\s*$", info.stdout, re.MULTILINE)
    pages = int(page_match.group(1)) if page_match else None
    result["page_count"] = pages
    result["page_count_status"] = "passed" if pages == 1 else "failed"
    text = extracted.stdout.strip()
    result["text_layer"] = "passed" if text else "failed"
    fields_ok = bool(expected_fields) and all(value in text for value in expected_fields)
    result["required_fields"] = "passed" if fields_ok else "failed"
    positions = [text.find(section) for section in expected_sections]
    order_ok = bool(expected_sections) and all(position >= 0 for position in positions) and positions == sorted(positions)
    result["section_order"] = "passed" if order_ok else "failed"
    checks = (
        result["page_count_status"],
        result["text_layer"],
        result["required_fields"],
        result["section_order"],
    )
    if all(value == "passed" for value in checks):
        result["ats_parseability"] = "passed"
        result["messages"] = ["ATS 可解析性检查通过"]
    else:
        result["ats_parseability"] = "failed"
        result["messages"] = ["ATS 可解析性检查未通过；请检查页数、文本层、关键字段和阅读顺序。"]
    return result


def render_and_validate_pdf(
    html_path: Path,
    pdf_path: Path,
    *,
    expected_fields: list[str],
    expected_sections: list[str],
    tools: dict[str, str | None] | None = None,
    timeout: float = 20.0,
) -> dict[str, object]:
    rendered = render_local_pdf(html_path, pdf_path, timeout=timeout)
    if rendered["status"] != "generated":
        return {
            "pdf_status": "unavailable",
            "page_count_status": "not_verified",
            "text_layer": "not_verified",
            "required_fields": "not_verified",
            "section_order": "not_verified",
            "ats_parseability": "not_verified",
            "visual_review": "not_completed",
            "user_confirmation": "pending",
            "messages": [f"PDF 未生成：{rendered.get('reason', 'unknown')}"],
        }
    return validate_ats_pdf(
        pdf_path,
        expected_fields,
        expected_sections,
        tools=tools,
        timeout=timeout,
    )
