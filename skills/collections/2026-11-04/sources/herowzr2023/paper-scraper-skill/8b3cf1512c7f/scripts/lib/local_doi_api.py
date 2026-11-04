from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_LOCAL_DOI_API_URL = "http://127.0.0.1:8800/v1/downloads/dois"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_SECRET_KEY_RE = re.compile(
    r"(?:api[_-]?key|authorization|cookie|password|secret|session|token)",
    re.IGNORECASE,
)
_SECRET_QUERY_RE = re.compile(
    r"([?&](?:api[_-]?key|authorization|password|secret|token)=)"
    r"[^&#\s\"']*",
    re.IGNORECASE,
)


class LocalDoiApiError(RuntimeError):
    """Raised when the configured local DOI service cannot be used safely."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _redact(value: Any) -> Any:
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _SECRET_QUERY_RE.sub(r"\1[REDACTED]", value)
    if not isinstance(value, dict):
        return value
    return {
        key: _redact(child)
        for key, child in value.items()
        if not _SECRET_KEY_RE.search(str(key))
    }


def validate_endpoint_url(url: str, *, allow_remote: bool = False) -> str:
    endpoint = str(url or DEFAULT_LOCAL_DOI_API_URL).strip()
    parsed = urlparse(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise LocalDoiApiError(
            "local DOI API URL must be an absolute http:// or https:// URL."
        )
    loopback_hosts = {"127.0.0.1", "::1", "localhost"}
    if parsed.hostname.lower() not in loopback_hosts and not allow_remote:
        raise LocalDoiApiError(
            "local DOI API URL is not loopback. Set "
            "local_doi_api_allow_remote = true only for a trusted service."
        )
    return endpoint


def call_local_doi_api(
    dois: list[str],
    *,
    endpoint_url: str = DEFAULT_LOCAL_DOI_API_URL,
    force: bool = False,
    verify_cache: bool = True,
    timeout_seconds: int = 180,
    allow_remote: bool = False,
    audit_dir: Path | None = None,
) -> dict[str, Any]:
    """POST DOI requests without following redirects and save an audit response."""
    cleaned = [str(doi).strip() for doi in dois if str(doi).strip()]
    if not cleaned:
        raise LocalDoiApiError("local DOI API requires at least one DOI.")
    endpoint = validate_endpoint_url(endpoint_url, allow_remote=allow_remote)
    payload = {
        "dois": cleaned,
        "force": bool(force),
        "verify_cache": bool(verify_cache),
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            status = int(getattr(response, "status", 200))
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise LocalDoiApiError(
            f"local DOI API returned HTTP {exc.code}; redirects are not followed."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LocalDoiApiError(f"local DOI API request failed: {exc}") from exc
    if status < 200 or status >= 300:
        raise LocalDoiApiError(f"local DOI API returned HTTP {status}.")
    if len(raw) > MAX_RESPONSE_BYTES:
        raise LocalDoiApiError(
            f"local DOI API response exceeds {MAX_RESPONSE_BYTES} bytes."
        )
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, TypeError) as exc:
        raise LocalDoiApiError(
            "local DOI API did not return valid UTF-8 JSON."
        ) from exc
    if not isinstance(result, dict):
        raise LocalDoiApiError("local DOI API response must be a JSON object.")

    response_path = ""
    if audit_dir is not None:
        target_dir = audit_dir.resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / "response.json"
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(_redact(result), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
        response_path = str(target)

    return {
        "endpoint": endpoint,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "request": payload,
        "response": result,
        "response_path": response_path,
    }
