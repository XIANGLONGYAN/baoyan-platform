"""Public search through Zhihu's official API, with a free-quota precheck."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from time import monotonic
from typing import Callable, Literal
from urllib.parse import urlsplit

import httpx2


_ORIGIN = "https://developer.zhihu.com"
_QUOTA_API = "/api/v1/quota"
_SEARCH_API = "/api/v1/content/zhihu_search"
_RANKING_API = "/v1/chat/completions"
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


def _retry_seconds(value: str) -> float:
    if re.fullmatch(r'[0-9]{1,9}', value):
        return int(value)
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError):
        return 60


class ZhihuSearch:
    """Reuse one instance per worker to serialize quota checks and searches."""

    def __init__(self, access_secret: str, *, transport: httpx2.AsyncBaseTransport | None = None,
                 quota_lock: Path | None = None):
        self._access_secret = access_secret.strip()
        if not self._access_secret or any(char.isspace() for char in self._access_secret):
            raise ValueError("invalid Zhihu configuration")
        self._transport = transport
        self._lock = asyncio.Lock()
        self._quota_lock = quota_lock
        self._ranking_after = 0.0

    @classmethod
    def from_environment(cls, *, quota_lock: Path | None = None) -> "ZhihuSearch | None":
        secret = os.getenv("ZHIHU_ACCESS_SECRET", "").strip()
        return cls(secret, quota_lock=quota_lock) if secret else None

    @asynccontextmanager
    async def _reserve_quota_check(self):
        # A private SQLite write transaction coordinates cooperating web/worker processes.
        # The lock database is independent of follows and does not contain a credential.
        if self._quota_lock is None:
            yield
            return
        try:
            descriptor = os.open(self._quota_lock, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            os.close(descriptor)
            connection = sqlite3.connect(self._quota_lock, timeout=0, isolation_level=None)
        except (OSError, sqlite3.Error) as error:
            raise ZhihuSearchError("ZHIHU_QUOTA_LOCK_UNAVAILABLE") from error
        try:
            async with asyncio.timeout(5):
                while True:
                    try:
                        connection.execute("BEGIN IMMEDIATE")
                    except sqlite3.OperationalError as error:
                        if error.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                            raise ZhihuSearchError("ZHIHU_QUOTA_LOCK_UNAVAILABLE") from error
                        await asyncio.sleep(.10)
                    else:
                        break
            yield
        except TimeoutError as error:
            raise ZhihuSearchError("ZHIHU_QUOTA_BUSY") from error
        finally:
            connection.close()

    async def search(self, query: str, *, count: int = 3,
                     before_search: Callable[[], None] | None = None) -> list[ZhihuEvidence]:
        query = query.strip()
        if not 1 <= len(query) <= 200:
            raise ValueError("Zhihu search query must contain 1–200 characters")
        if type(count) is not int or not 1 <= count <= 10:
            raise ValueError("Zhihu search count must be an integer from 1 to 10")

        async with self._lock, self._reserve_quota_check(), httpx2.AsyncClient(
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
            if before_search is not None:
                before_search()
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

    async def select_excerpts(self, prompt: str):
        """One optional ranking call, outside the free-search quota transaction."""
        if monotonic() < self._ranking_after:
            raise ZhihuSearchError("ZHIHU_HTTP_429")
        async with httpx2.AsyncClient(timeout=12, trust_env=False, follow_redirects=False,
                                      transport=self._transport) as client:
            return await self._request(client, "POST", _RANKING_API, json={
                "model": "zhida-agent", "stream": False,
                "messages": [{"role": "user", "content": prompt}],
            })

    async def _request(self, client: httpx2.AsyncClient, method: str, path: str, **options):
        try:
            async with client.stream(method, _ORIGIN + path, **options, headers={
                "Authorization": f"Bearer {self._access_secret}",
                "X-Request-Timestamp": str(int(time.time())),
                "Accept": "application/json",
                "Content-Type": "application/json",
            }) as response:
                if response.status_code == 429 and path == _RANKING_API:
                    # Do not hold the student's request or block normal search.
                    after = monotonic() + _retry_seconds(response.headers.get('Retry-After', '').strip())
                    self._ranking_after = max(self._ranking_after, after)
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
            return json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            raise ZhihuSearchError("ZHIHU_INVALID_RESPONSE") from None

    async def _get(self, client: httpx2.AsyncClient, path: str, params: dict[str, str | int]):
        payload = await self._request(client, "GET", path, params=params)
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
