from __future__ import annotations

# Candidate probing treats all transport/parser failures as a rejected candidate.
# ruff: noqa: BLE001
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from .manifest import safe_doi
from .metadata import normalize_doi
from .security import redact_url
from .verification import detect_file_type, validate_pdf_bytes

PUBLIC_HOST_TYPES = {
    "arxiv.org": "preprint",
    "ssrn.com": "working_paper",
    "papers.ssrn.com": "working_paper",
    "repec.org": "working_paper",
    "nber.org": "working_paper",
    "hal.science": "accepted_manuscript",
    "ncbi.nlm.nih.gov": "accepted_manuscript",
    "pmc.ncbi.nlm.nih.gov": "accepted_manuscript",
    "zenodo.org": "accepted_manuscript",
    "osf.io": "preprint",
}


@dataclass
class PublicVersionResult:
    status: str = "public_version_not_found"
    version_type: str = ""
    pdf_path: str = ""
    source_page: str = ""
    pdf_url: str = ""
    pages: int = 0
    size_bytes: int = 0
    sha256: str = ""
    doi_verified: bool = False
    bibliographic_match: bool = False
    title_score: float = 0.0
    author_score: float = 0.0
    year_match: bool = False
    journal_match: bool = False
    possible_version_differences: bool = True
    failure_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _version_type(url: str, oa_status: str = "") -> str:
    host = (urlparse(url).hostname or "").lower()
    for domain, kind in PUBLIC_HOST_TYPES.items():
        if host == domain or host.endswith(f".{domain}"):
            return kind
    lowered = f"{url} {oa_status}".lower()
    if "accepted" in lowered:
        return "accepted_manuscript"
    if "working" in lowered:
        return "working_paper"
    return "preprint"


def _collect_candidates(
    session: Any, doi: str, email: str = ""
) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []

    def add(url: Any, source: str, oa_status: str = "") -> None:
        value = str(url or "").strip()
        if value.startswith(("http://", "https://")) and all(
            item["url"] != value for item in candidates
        ):
            candidates.append(
                {
                    "url": value,
                    "source": source,
                    "version_type": _version_type(value, oa_status),
                }
            )

    openalex = session.request_json(
        f"https://api.openalex.org/works/https://doi.org/{quote(normalize_doi(doi), safe='')}"
    )
    for location in [
        openalex.get("best_oa_location"),
        *(openalex.get("locations") or []),
    ]:
        if not isinstance(location, dict):
            continue
        add(location.get("pdf_url"), "openalex", str(location.get("version") or ""))
        add(
            location.get("landing_page_url"),
            "openalex",
            str(location.get("version") or ""),
        )

    if email:
        unpaywall = session.request_json(
            f"https://api.unpaywall.org/v2/{quote(normalize_doi(doi), safe='')}?email={quote(email)}"
        )
        for location in [
            unpaywall.get("best_oa_location"),
            *(unpaywall.get("oa_locations") or []),
        ]:
            if not isinstance(location, dict):
                continue
            add(
                location.get("url_for_pdf"),
                "unpaywall",
                str(location.get("version") or ""),
            )
            add(location.get("url"), "unpaywall", str(location.get("version") or ""))
    return candidates


def resolve_public_version(
    session: Any,
    *,
    doi: str,
    metadata: dict[str, Any],
    destination: Path,
    unpaywall_email: str = "",
) -> PublicVersionResult:
    failures: list[str] = []
    for candidate in _collect_candidates(session, doi, unpaywall_email):
        try:
            response = session.fetch(candidate["url"])
        except Exception as exc:
            failures.append(f"{candidate['source']}: {type(exc).__name__}: {exc}")
            continue
        payload = response.get("body") or b""
        content_type = str(response.get("headers", {}).get("content-type") or "")
        if int(response.get("status") or 0) >= 400:
            failures.append(f"{candidate['source']}: HTTP {response.get('status')}")
            continue
        if (
            detect_file_type(payload, str(response.get("url") or ""), content_type)
            != "pdf"
        ):
            failures.append(f"{candidate['source']}: candidate is not a direct PDF")
            continue
        verification = validate_pdf_bytes(payload, doi, metadata)
        if not verification.valid:
            failures.append(f"{candidate['source']}: {verification.message}")
            continue
        version_type = candidate["version_type"]
        pdf_dir = destination / "pdfs"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        target = pdf_dir / f"{safe_doi(doi)}.pdf"
        target.write_bytes(payload)
        status = {
            "accepted_manuscript": "accepted_manuscript_download",
            "working_paper": "working_paper_download",
            "preprint": "preprint_download",
        }[version_type]
        return PublicVersionResult(
            status=status,
            version_type=version_type,
            pdf_path=str(target),
            source_page=redact_url(candidate["url"]),
            pdf_url=redact_url(str(response.get("url") or candidate["url"])),
            pages=verification.pages,
            size_bytes=verification.size_bytes,
            sha256=verification.sha256,
            doi_verified=verification.doi_verified,
            bibliographic_match=verification.bibliographic_match,
            title_score=verification.title_score,
            author_score=verification.author_score,
            year_match=verification.year_match,
            journal_match=verification.journal_match,
            possible_version_differences=True,
        )
    return PublicVersionResult(failure_reason="; ".join(failures)[:1200])
