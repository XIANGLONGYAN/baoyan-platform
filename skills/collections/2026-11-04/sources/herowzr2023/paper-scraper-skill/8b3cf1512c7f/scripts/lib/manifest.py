from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .metadata import normalize_doi

STATUSES = {
    "verified_cached",
    "publisher_open_access",
    "institutional_download",
    "provider_browseract_download",
    "local_api_download",
    "accepted_manuscript_download",
    "working_paper_download",
    "preprint_download",
    "waiting_for_human_verification",
    "library_no_permission",
    "login_failed",
    "rate_limited",
    "pdf_verification_failed",
    "si_complete",
    "si_partial",
    "si_not_found",
    "public_version_not_found",
    "doi_not_found",
    "failed_transient",
    "failed_permanent",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_doi(doi: str) -> str:
    return normalize_doi(doi).replace("/", "_").replace(":", "_")


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def doi_manifest_path(root: Path, doi: str) -> Path:
    return root / "manifests" / f"{safe_doi(doi)}.json"


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def write_doi_manifest(root: Path, record: dict[str, Any]) -> str:
    record = dict(record)
    record["updated_at"] = utc_now()
    path = doi_manifest_path(root, str(record.get("doi") or ""))
    atomic_json(path, record)
    return str(path)


def summarize(results: list[dict[str, Any]], total: int) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    for item in results:
        status = str(item.get("status") or "failed_permanent")
        status_counts[status] = status_counts.get(status, 0) + 1

    def count(*statuses: str) -> int:
        return sum(status_counts.get(status, 0) for status in statuses)

    si_statuses = [str((item.get("si") or {}).get("status") or "") for item in results]
    return {
        "total": total,
        "processed": len(results),
        "remaining": max(0, total - len(results)),
        "valid_cache": count("verified_cached"),
        "publisher_open_access": count("publisher_open_access"),
        "institutional_download": count("institutional_download"),
        "provider_browseract_download": count(
            "provider_browseract_download", "provider_profile_download"
        ),
        "local_api_download": count("local_api_download"),
        "accepted_manuscript": count("accepted_manuscript_download"),
        "working_paper": count("working_paper_download"),
        "preprint": count("preprint_download"),
        "main_pdf_failed": sum(
            1
            for item in results
            if not item.get("pdf_path") and item.get("status") != "dry_run"
        ),
        "dry_run": count("dry_run"),
        "si_complete": si_statuses.count("si_complete"),
        "si_partial": si_statuses.count("si_partial"),
        "si_not_found": si_statuses.count("si_not_found"),
        "waiting_for_human_verification": count("waiting_for_human_verification")
        + sum(
            1
            for item in results
            if str((item.get("si") or {}).get("status") or "")
            == "waiting_for_human_verification"
        ),
        "library_no_permission": count("library_no_permission"),
        "login_failed": count("login_failed"),
        "rate_limited": count("rate_limited"),
        "status_counts": status_counts,
        "failures": [
            {
                "doi": item.get("doi"),
                "status": item.get("status"),
                "reason": item.get("failure_reason") or item.get("reason") or "",
            }
            for item in results
            if not item.get("pdf_path") and item.get("status") != "dry_run"
        ],
    }
