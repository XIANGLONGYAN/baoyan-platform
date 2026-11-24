"""Public search through Zhihu's official API, with a free-quota precheck."""

import asyncio
from dataclasses import dataclass, field
import json
import os
import re
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx2


_ORIGIN = "https://developer.zhihu.com"
_QUOTA_API = "/api/v1/quota"
_SEARCH_API = "/api/v1/content/zhihu_search"
_MAX_RESPONSE_BYTES = 1024 * 1024
_SOURCE_PATHS = {
    "question": ("www.zhihu.com", re.compile(r"/question/[0-9]+/?")),
    "answer": ("www.zhihu.com", re.compile(r"/question/[0-9]+/answer/[0-9]+/?")),
    "article": ("zhuanlan.zhihu.com", re.compile(r"/p/[0-9]+/?")),
}


def canonical_content_url(url: str) -> str | None:
    """Stable public URL for a supported question, individual answer or column article."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme not in {"https", "http"}:
        return None
    host = parsed.netloc.lower()
    if host == "zhihu.com":
        host = "www.zhihu.com"
    for expected, pattern in _SOURCE_PATHS.values():
        if host == expected and pattern.fullmatch(parsed.path):
            return f"https://{host}{parsed.path.rstrip('/')}"
    return None


class ZhihuSearchError(RuntimeError):
    """A bounded source error suitable for recording without request metadata."""


@dataclass(frozen=True)
class ZhihuEvidence:
    id: str
    content_type: str
    title: str
    url: str
    author: str
    excerpt: str
    created_at: int | None
    edited_at: int | None
    evidence_level: Literal["search_excerpt"] = field(default="search_excerpt", init=False)
    detail_read: Literal[False] = field(default=False, init=False)


class ZhihuSearch:
    """Reuse one instance per worker to serialize quota checks and searches."""

    def __init__(self, access_secret: str, *, transport: httpx2.AsyncBaseTransport | None = None):
        self._access_secret = access_secret.strip()
        if not self._access_secret or any(char.isspace() for char in self._access_secret):
            raise ValueError("invalid Zhihu configuration")
        self._transport = transport
        self._lock = asyncio.Lock()

    @classmethod
    def from_environment(cls) -> "ZhihuSearch | None":
        secret = os.getenv("ZHIHU_ACCESS_SECRET", "").strip()
        return cls(secret) if secret else None

    async def search(self, query: str, *, count: int = 3) -> list[ZhihuEvidence]:
        query = query.strip()
        if not 1 <= len(query) <= 200:
            raise ValueError("Zhihu search query must contain 1–200 characters")
        if type(count) is not int or not 1 <= count <= 10:
            raise ValueError("Zhihu search count must be an integer from 1 to 10")

        async with self._lock, httpx2.AsyncClient(
            timeout=10, trust_env=False, follow_redirects=False, transport=self._transport,
        ) as client:
            quotas = await self._get(client, _QUOTA_API, {"APIIDs": "zhihu_search"})
            if not isinstance(quotas, list) or not any(
                isinstance(quota, dict)
                and quota.get("APIID") == "zhihu_search"
                and type(quota.get("RemainingQuota")) is int
                and quota["RemainingQuota"] > 0
                for quota in quotas
            ):
                raise ZhihuSearchError("ZHIHU_FREE_QUOTA_UNAVAILABLE")
            data = await self._get(client, _SEARCH_API, {"Query": query, "Count": count})

        if not isinstance(data, dict) or not isinstance(data.get("Items"), list):
            raise ZhihuSearchError("ZHIHU_INVALID_RESPONSE")
        hits: dict[str, ZhihuEvidence] = {}
        for item in data["Items"]:
            hit = _evidence(item)
            if hit is not None:
                hits.setdefault(hit.id, hit)
                if len(hits) == count:
                    break
        return list(hits.values())

    async def _get(self, client: httpx2.AsyncClient, path: str, params: dict[str, str | int]):
        try:
            async with client.stream("GET", _ORIGIN + path, params=params, headers={
                "Authorization": f"Bearer {self._access_secret}",
                "X-Request-Timestamp": str(int(time.time())),
                "Accept": "application/json",
                "Content-Type": "application/json",
            }) as response:
                if response.status_code != 200:
                    raise ZhihuSearchError(f"ZHIHU_HTTP_{response.status_code}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                        raise ZhihuSearchError("ZHIHU_INVALID_RESPONSE")
                    body.extend(chunk)
        except httpx2.HTTPError:
            raise ZhihuSearchError("ZHIHU_UNAVAILABLE") from None

        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            raise ZhihuSearchError("ZHIHU_INVALID_RESPONSE") from None
        if not isinstance(payload, dict) or type(payload.get("Code")) is not int:
            raise ZhihuSearchError("ZHIHU_INVALID_RESPONSE")
        if payload["Code"] != 0:
            raise ZhihuSearchError(f"ZHIHU_API_{payload['Code']}")
        return payload.get("Data")


def _evidence(item) -> ZhihuEvidence | None:
    if not isinstance(item, dict):
        return None
    kind = _text(item.get("ContentType"), 20).lower()
    content_id = item.get("ContentID")
    url = item.get("Url")
    title = _text(item.get("Title"), 300)
    if kind not in _SOURCE_PATHS or not isinstance(content_id, str) or not 1 <= len(content_id) <= 100:
        return None
    if not title or not isinstance(url, str) or len(url) > 2048:
        return None
    host, path_pattern = _SOURCE_PATHS[kind]
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc != host or not path_pattern.fullmatch(parsed.path):
        return None
    return ZhihuEvidence(
        id=f"zhihu:{kind}:{content_id}",
        content_type=kind,
        title=title,
        url=url,
        author=_text(item.get("AuthorName"), 200),
        excerpt=_text(item.get("ContentText"), 2000),
        created_at=_timestamp(item.get("CreateTime")),
        edited_at=_timestamp(item.get("EditTime")),
    )


def _text(value, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _timestamp(value) -> int | None:
    return value if type(value) is int and value > 0 else None
