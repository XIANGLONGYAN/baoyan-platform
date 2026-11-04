from __future__ import annotations

# Every third-party PDF/parser failure is converted into explicit validation evidence.
# ruff: noqa: BLE001
import hashlib
import io
import mimetypes
import re
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .metadata import bibliographic_match, normalize_doi

HTML_SIGNALS = (
    b"<!doctype html",
    b"<html",
    b"verify you are human",
    b"captcha",
    b"access denied",
    b"sign in",
)


@dataclass
class PDFVerification:
    valid: bool
    message: str
    pages: int = 0
    size_bytes: int = 0
    sha256: str = ""
    doi_verified: bool = False
    bibliographic_match: bool = False
    title_score: float = 0.0
    author_score: float = 0.0
    year_match: bool = False
    journal_match: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_pdf_text(payload: bytes, max_pages: int = 5) -> tuple[int, str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(payload), strict=False)
    pages = len(reader.pages)
    text = "\n".join(
        (reader.pages[index].extract_text() or "")
        for index in range(min(max_pages, pages))
    )
    metadata = reader.metadata or {}
    text += "\n" + " ".join(str(value or "") for value in metadata.values())
    return pages, text


def validate_pdf_bytes(
    payload: bytes,
    expected_doi: str = "",
    metadata: dict[str, Any] | None = None,
    *,
    min_size_bytes: int = 4096,
) -> PDFVerification:
    size = len(payload or b"")
    digest = hashlib.sha256(payload or b"").hexdigest()
    if not payload.startswith(b"%PDF-"):
        prefix = (payload or b"")[:4096].lower()
        reason = (
            "HTML/login/challenge content"
            if any(s in prefix for s in HTML_SIGNALS)
            else "missing %PDF- signature"
        )
        return PDFVerification(False, reason, size_bytes=size, sha256=digest)
    if size < min_size_bytes:
        return PDFVerification(
            False, "PDF is unexpectedly small", size_bytes=size, sha256=digest
        )
    if b"%%EOF" not in payload[-8192:]:
        return PDFVerification(
            False,
            "PDF end-of-file marker is missing; download may be incomplete",
            size_bytes=size,
            sha256=digest,
        )
    try:
        pages, text = _extract_pdf_text(payload)
    except Exception as exc:
        return PDFVerification(
            False,
            f"PDF parser rejected the file: {exc}",
            size_bytes=size,
            sha256=digest,
        )
    if pages < 1:
        return PDFVerification(
            False, "PDF contains no pages", size_bytes=size, sha256=digest
        )
    expected = normalize_doi(expected_doi)
    compact = re.sub(r"\s+", "", text).lower()
    doi_verified = bool(expected and expected in compact)
    match = (
        bibliographic_match(metadata or {}, text)
        if metadata
        else {
            "matched": False,
            "title_score": 0.0,
            "author_score": 0.0,
            "year_match": False,
            "journal_match": False,
        }
    )
    if expected and not doi_verified and not match["matched"]:
        return PDFVerification(
            False,
            f"expected DOI {expected} was not found and bibliographic match was insufficient",
            pages=pages,
            size_bytes=size,
            sha256=digest,
            title_score=float(match["title_score"]),
            author_score=float(match["author_score"]),
            year_match=bool(match["year_match"]),
            journal_match=bool(match["journal_match"]),
        )
    return PDFVerification(
        True,
        "PDF structure and identity verified",
        pages=pages,
        size_bytes=size,
        sha256=digest,
        doi_verified=doi_verified,
        bibliographic_match=bool(match["matched"]),
        title_score=float(match["title_score"]),
        author_score=float(match["author_score"]),
        year_match=bool(match["year_match"]),
        journal_match=bool(match["journal_match"]),
    )


def validate_pdf_file(
    path: Path, expected_doi: str = "", metadata: dict[str, Any] | None = None
) -> PDFVerification:
    try:
        return validate_pdf_bytes(path.read_bytes(), expected_doi, metadata)
    except OSError as exc:
        return PDFVerification(False, f"file read failed: {exc}")


def detect_file_type(payload: bytes, filename: str = "", content_type: str = "") -> str:
    head = payload[:32]
    lowered = content_type.lower()
    suffix = Path(filename.split("?", 1)[0]).suffix.lower()
    if payload.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = {name.lower() for name in archive.namelist()}
            if "[content_types].xml" in names:
                if any(name.startswith("xl/") for name in names):
                    return "xlsx"
                if any(name.startswith("word/") for name in names):
                    return "docx"
            return "zip"
        except zipfile.BadZipFile:
            return "invalid"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        if suffix == ".xls" or "excel" in lowered or "spreadsheet" in lowered:
            return "xls"
        if suffix == ".doc" or "msword" in lowered:
            return "doc"
        return "ole"
    if (
        any(signal in payload[:4096].lower() for signal in HTML_SIGNALS)
        or "text/html" in lowered
    ):
        return "html"
    if lowered.startswith("image/"):
        return "image"
    if lowered.startswith("audio/"):
        return "audio"
    if lowered.startswith("video/"):
        return "video"
    guessed = mimetypes.guess_type(filename)[0] or ""
    if "json" in lowered or guessed == "application/json":
        return "json"
    if "xml" in lowered or guessed in {"application/xml", "text/xml"}:
        return "xml"
    if lowered.startswith("text/"):
        return "csv" if suffix == ".csv" or "csv" in lowered else "text"
    return "binary"
