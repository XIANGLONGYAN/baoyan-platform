from __future__ import annotations

from pathlib import Path
from typing import Any

from .manifest import atomic_json, load_json, safe_doi, utc_now
from .security import redact_url


def resume_path(root: Path, doi: str) -> Path:
    return root / "resume" / f"{safe_doi(doi)}.json"


def save_resume_state(
    root: Path,
    *,
    doi: str,
    provider: str,
    account_id: str,
    institution: str,
    current_url: str,
    stage: str,
    browser_id: str,
    browseract_session: str,
) -> str:
    path = resume_path(root, doi)
    atomic_json(
        path,
        {
            "doi": doi,
            "provider": provider,
            "account_id": account_id,
            "institution": institution,
            "current_url": redact_url(current_url),
            "stage": stage,
            "browser_id": browser_id,
            "browseract_session": browseract_session,
            "saved_at": utc_now(),
        },
    )
    return str(path)


def load_resume_state(root: Path, doi: str) -> dict[str, Any]:
    return load_json(resume_path(root, doi))


def clear_resume_state(root: Path, doi: str) -> None:
    resume_path(root, doi).unlink(missing_ok=True)
