from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

SENSITIVE_QUERY_MARKERS = (
    "token=",
    "signature=",
    "credential=",
    "x-amz-",
    "password=",
    "cookie=",
    "authorization=",
    "sid=",
    "auth=",
    "ticket=",
)


def redact_url(value: object) -> str:
    parsed = urlsplit(str(value or ""))
    if not parsed.scheme or not parsed.netloc:
        return str(value or "")[:500]
    query = parsed.query
    if len(query) > 180 or any(
        marker in query.lower() for marker in SENSITIVE_QUERY_MARKERS
    ):
        query = "[REDACTED_QUERY]"
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, ""))[:1000]
