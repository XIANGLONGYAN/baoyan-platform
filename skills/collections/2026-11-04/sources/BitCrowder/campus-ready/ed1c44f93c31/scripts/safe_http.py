#!/usr/bin/env python3
"""Bounded, DNS-pinned HTTPS GET transport for public recruiting sources."""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import ipaddress
import socket
import ssl
from typing import Callable, Iterable
from urllib.parse import urljoin, urlsplit, urlunsplit


class SafeHttpError(RuntimeError):
    """Raised when a request crosses a public-read safety boundary."""


@dataclass(frozen=True)
class HttpLimits:
    timeout: float = 10.0
    max_redirects: int = 5
    max_bytes: int = 5 * 1024 * 1024


@dataclass(frozen=True)
class HttpResponse:
    final_url: str
    status: int
    content_type: str
    body: bytes
    redirects: tuple[str, ...]


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(
        self,
        host: str,
        ip: str,
        port: int,
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(host=host, port=port, timeout=timeout, context=context)
        self._validated_ip = ip

    def connect(self) -> None:
        raw = socket.create_connection(
            (self._validated_ip, self.port), self.timeout, self.source_address
        )
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def _default_connector(
    host: str,
    ip: str,
    port: int,
    timeout: float,
    context: ssl.SSLContext,
):
    return _PinnedHTTPSConnection(host, ip, port, timeout, context)


class SafeHttpClient:
    def __init__(
        self,
        *,
        resolver: Callable[..., Iterable[object]] = socket.getaddrinfo,
        connector: Callable[..., object] | None = None,
        limits: HttpLimits | None = None,
    ) -> None:
        self._resolver = resolver
        self._connector = connector or _default_connector
        self.limits = limits or HttpLimits()
        if (
            self.limits.timeout <= 0
            or self.limits.max_redirects < 0
            or self.limits.max_bytes < 1
        ):
            raise ValueError("HTTP limits must be positive")

    @staticmethod
    def _normalized_url(url: str) -> tuple[str, str, int, str]:
        if not isinstance(url, str) or not url:
            raise SafeHttpError("E_URL: URL must be non-empty")
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise SafeHttpError("E_URL_SCHEME: only HTTPS is allowed")
        if not parts.hostname or parts.username is not None or parts.password is not None:
            raise SafeHttpError("E_URL_AUTHORITY: host is missing or credentials are present")
        host = parts.hostname.rstrip(".").lower()
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
            raise SafeHttpError("E_URL_LOCAL: local hostnames are forbidden")
        try:
            port = parts.port or 443
        except ValueError as exc:
            raise SafeHttpError("E_URL_PORT: invalid port") from exc
        if port != 443:
            raise SafeHttpError("E_URL_PORT: only the default HTTPS port is allowed")
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        normalized = urlunsplit(("https", host, parts.path or "/", parts.query, ""))
        return normalized, host, port, path

    def _resolve_public_ip(self, host: str, port: int) -> str:
        try:
            answers = list(
                self._resolver(host, port, type=socket.SOCK_STREAM)
            )
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            raise SafeHttpError(f"E_DNS: cannot resolve public source: {exc}") from exc
        addresses: list[str] = []
        for answer in answers:
            try:
                sockaddr = answer[4]  # getaddrinfo contract
                address = sockaddr[0]
            except (IndexError, TypeError):
                try:
                    address = answer[0]
                except (IndexError, TypeError) as exc:
                    raise SafeHttpError("E_DNS: resolver returned an invalid address") from exc
            if not isinstance(address, str):
                raise SafeHttpError("E_DNS: resolver returned a non-string address")
            addresses.append(address)
        if not addresses:
            raise SafeHttpError("E_DNS: source resolved to no addresses")
        parsed = []
        for address in addresses:
            try:
                candidate = ipaddress.ip_address(address)
            except ValueError as exc:
                raise SafeHttpError("E_DNS: resolver returned an invalid IP") from exc
            if not candidate.is_global:
                raise SafeHttpError(f"E_URL_PRIVATE: non-public address {address} is forbidden")
            parsed.append(candidate)
        return str(sorted(parsed, key=lambda item: (item.version, int(item)))[0])

    def get(
        self, url: str, *, allowed_content_types: set[str]
    ) -> HttpResponse:
        if not isinstance(allowed_content_types, set) or not allowed_content_types:
            raise ValueError("allowed_content_types must be a non-empty set")
        return self._get(url, frozenset(value.lower() for value in allowed_content_types), ())

    def _get(
        self,
        url: str,
        allowed_content_types: frozenset[str],
        redirects: tuple[str, ...],
    ) -> HttpResponse:
        if len(redirects) > self.limits.max_redirects:
            raise SafeHttpError("E_REDIRECT_LIMIT: too many redirects")
        normalized, host, port, path = self._normalized_url(url)
        ip = self._resolve_public_ip(host, port)
        context = ssl.create_default_context()
        connection = self._connector(
            host, ip, port, self.limits.timeout, context
        )
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Host": host,
                    "Accept": ", ".join(sorted(allowed_content_types)),
                    "Accept-Encoding": "identity",
                    "User-Agent": "Campus-Ready-Public-Job-Scanner/1",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            status = response.status
            if status in {301, 302, 303, 307, 308}:
                location = response.getheader("location")
                if not isinstance(location, str) or not location:
                    raise SafeHttpError("E_REDIRECT_LOCATION: redirect has no location")
                if len(redirects) >= self.limits.max_redirects:
                    raise SafeHttpError("E_REDIRECT_LIMIT: too many redirects")
                next_url = urljoin(normalized, location)
                return self._get(
                    next_url,
                    allowed_content_types,
                    redirects + (normalized,),
                )
            if status != 200:
                raise SafeHttpError(f"E_HTTP_STATUS: source returned HTTP {status}")
            encoding = response.getheader("content-encoding", "identity")
            if not isinstance(encoding, str) or encoding.lower().strip() not in {"", "identity"}:
                raise SafeHttpError("E_CONTENT_ENCODING: compressed responses are not accepted")
            raw_type = response.getheader("content-type", "")
            content_type = raw_type.split(";", 1)[0].strip().lower() if isinstance(raw_type, str) else ""
            if content_type not in allowed_content_types:
                raise SafeHttpError(f"E_CONTENT_TYPE: unsupported content type {content_type!r}")
            body = response.read(self.limits.max_bytes + 1)
            if len(body) > self.limits.max_bytes:
                raise SafeHttpError("E_RESPONSE_SIZE: response exceeds byte limit")
            return HttpResponse(
                final_url=normalized,
                status=status,
                content_type=content_type,
                body=body,
                redirects=redirects,
            )
        except SafeHttpError:
            raise
        except (OSError, RuntimeError, ssl.SSLError, http.client.HTTPException) as exc:
            raise SafeHttpError(f"E_HTTP_IO: public source request failed: {exc}") from exc
        finally:
            connection.close()
