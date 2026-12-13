#!/usr/bin/env python3
"""
robust_fetch.py — 自包含的抗反爬网页获取工具
基于 Web-Rooter (MIT License, github.com/baojiachen0214/web-rooter) 提取并改写。

零强制依赖（仅用 Python 标准库即可运行）：
  - 启用层: 固定已校验公网 IP 的标准库 HTTP(S)
  - 禁用层: curl_cffi / Playwright；当前集成无法证明其所有网络路径维持相同边界

用法:
  python robust_fetch.py <URL> [--js] [--output html|text|json] [--timeout 30]

退出码:
  0: 成功
  1: 固定公网 IP 的标准库请求失败或请求的可选层被安全禁用
"""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import re
import socket
import ssl
import sys
import time
import zlib
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler

# ---------------------------------------------------------------------------
# 配置常量（源自 Web-Rooter core/crawler.py）
# ---------------------------------------------------------------------------

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
]

ACCEPT_LANGUAGES = [
    "zh-CN,zh;q=0.9,en;q=0.8",
    "en-US,en;q=0.9,zh;q=0.7",
]

BLOCKED_STATUS = {401, 403, 406, 429, 451, 503, 520, 521, 522, 523}

BLOCKED_KEYWORDS = [
    "cloudflare", "cf-challenge", "captcha", "access denied",
    "forbidden", "bot detection", "robot check", "please verify you are human",
]

MAX_WIRE_BYTES = 8 * 1024 * 1024
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_REDIRECTS = 5
READ_CHUNK_BYTES = 64 * 1024


def _new_deadline(timeout: float) -> float:
    """Create one monotonic deadline shared by all work in a fetch attempt."""
    return time.monotonic() + max(float(timeout), 0.0)


def _remaining_seconds(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Fetch timeout budget exhausted")
    return remaining

# ---------------------------------------------------------------------------
# HTML → 纯文本转换器（轻量级，无外部依赖）
# ---------------------------------------------------------------------------

class HTMLToText(HTMLParser):
    """将 HTML 转为可读纯文本。"""

    SKIP_TAGS = {"script", "style", "head", "noscript", "svg", "nav", "footer", "header"}

    def __init__(self):
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth += 1
        if tag.lower() in ("br", "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr"):
            self._parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        # 合并多余空行
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


def html_to_text(html: str) -> str:
    parser = HTMLToText()
    parser.feed(html)
    return parser.get_text()


# ---------------------------------------------------------------------------
# 构建请求头（模拟真实浏览器）
# ---------------------------------------------------------------------------

def build_headers(url: str, attempt: int = 0) -> dict:
    """构建接近真实浏览器的请求头。"""
    ua = USER_AGENTS[attempt % len(USER_AGENTS)]
    headers = {
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": ACCEPT_LANGUAGES[attempt % len(ACCEPT_LANGUAGES)],
        "Accept-Encoding": "gzip",
        "Connection": "keep-alive",
        "Sec-Fetch-Site": "none" if attempt == 0 else "same-origin",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    }
    # Chrome 特有的 Client Hints
    if "Chrome" in ua:
        headers["sec-ch-ua"] = '"Chromium";v="126", "Google Chrome";v="126", "Not.A/Brand";v="24"'
        headers["sec-ch-ua-mobile"] = "?0"
        platform = '"Windows"' if "Windows" in ua else '"macOS"' if "Macintosh" in ua else '"Linux"'
        headers["sec-ch-ua-platform"] = platform

    # 构造看起来合理的 Referer
    host = urlparse(url).hostname or ""
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 2:
        headers["Referer"] = f"https://www.google.com/search?q={parts[-2]}"

    return headers


# ---------------------------------------------------------------------------
# URL safety boundary
# ---------------------------------------------------------------------------

def _is_public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        address.is_global
        and not address.is_multicast
        and not address.is_reserved
        and not address.is_unspecified
    )


def _resolve_public_ips(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve once and return only when every answer is globally routable."""
    try:
        addresses = (ipaddress.ip_address(hostname),)
    except ValueError:
        try:
            addresses = tuple(dict.fromkeys(
                ipaddress.ip_address(item[4][0].split("%", 1)[0])
                for item in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
            ))
        except (OSError, ValueError):
            addresses = ()
    if not addresses or not all(_is_public_address(address) for address in addresses):
        raise ValueError("Local, private, link-local, and non-resolving hosts are not allowed")
    return tuple(str(address) for address in addresses)


def _host_is_public(hostname: str, port: int) -> bool:
    """Compatibility predicate for callers that only need a yes/no answer."""
    try:
        _resolve_public_ips(hostname, port)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class _PinnedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    ips: tuple[str, ...]


def _resolve_public_target(url: str) -> _PinnedTarget:
    """Validate a URL and bind it to the result of one DNS lookup."""
    if not isinstance(url, str):
        raise ValueError("URL must be a string")
    clean_url = url.strip()
    try:
        parsed = urlsplit(clean_url)
        scheme = parsed.scheme.lower()
        explicit_port = parsed.port
        port = explicit_port if explicit_port is not None else (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise ValueError(f"Invalid URL: {exc}") from exc
    if scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute http:// or https:// URLs are allowed")
    if port == 0:
        raise ValueError("Port 0 is not allowed")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URLs containing credentials are not allowed")
    try:
        hostname = parsed.hostname.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Invalid hostname") from exc
    if not re.fullmatch(r"[A-Za-z0-9.:-]+", hostname):
        raise ValueError("Invalid hostname")
    ips = _resolve_public_ips(hostname, port)
    return _PinnedTarget(clean_url, scheme, hostname, port, ips)


def validate_public_url(url: str) -> str:
    """Accept only credential-free HTTP(S) URLs resolving to public IP space."""
    return _resolve_public_target(url).url


class _PublicRedirectHandler(HTTPRedirectHandler):
    """Apply the same public-network policy to every urllib redirect hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url = validate_public_url(urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, safe_url)


def is_blocked(status: int, body: str) -> bool:
    """检测是否被反爬拦截。"""
    if status in BLOCKED_STATUS:
        return True
    lowered = body.lower()
    return any(kw in lowered for kw in BLOCKED_KEYWORDS)


# ---------------------------------------------------------------------------
# Layer 1: urllib（标准库，零依赖）
# ---------------------------------------------------------------------------

class _ResponseTooLarge(ValueError):
    pass


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP connection whose socket target is a prevalidated IP address."""

    def __init__(self, hostname: str, port: int, pinned_ip: str, timeout: int):
        super().__init__(hostname, port=port, timeout=timeout)
        self._pinned_ip = pinned_ip

    def connect(self):
        self.sock = socket.create_connection(
            (self._pinned_ip, self.port), self.timeout, self.source_address
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS pinned to an IP while preserving hostname SNI and verification."""

    def __init__(self, hostname: str, port: int, pinned_ip: str, timeout: int):
        super().__init__(hostname, port=port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ip = pinned_ip

    def connect(self):
        raw_sock = socket.create_connection(
            (self._pinned_ip, self.port), self.timeout, self.source_address
        )
        try:
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=self.host)
        except Exception:
            raw_sock.close()
            raise


def _read_limited_body(response: http.client.HTTPResponse, deadline: float | None = None) -> bytes:
    """Read a response with separate compressed and decompressed byte limits."""
    content_length = response.headers.get("Content-Length", "").strip()
    if content_length:
        try:
            declared_length = int(content_length)
        except ValueError:
            declared_length = 0
        if declared_length > MAX_WIRE_BYTES:
            raise _ResponseTooLarge("Response exceeds compressed-body limit")

    encoding = response.headers.get("Content-Encoding", "").strip().lower()
    if encoding not in {"", "identity", "gzip", "x-gzip"}:
        raise ValueError(f"Unsupported Content-Encoding: {encoding}")
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding in {"gzip", "x-gzip"} else None
    wire_bytes = 0
    body = bytearray()
    while True:
        if deadline is not None:
            remaining = _remaining_seconds(deadline)
            try:
                response.fp.raw._sock.settimeout(remaining)
            except AttributeError:
                pass
        chunk = response.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        wire_bytes += len(chunk)
        if wire_bytes > MAX_WIRE_BYTES:
            raise _ResponseTooLarge("Response exceeds compressed-body limit")
        remaining = MAX_BODY_BYTES - len(body)
        decoded = decompressor.decompress(chunk, remaining + 1) if decompressor else chunk
        if len(decoded) > remaining or (decompressor and decompressor.unconsumed_tail):
            raise _ResponseTooLarge("Response exceeds decompressed-body limit")
        body.extend(decoded)
    if decompressor:
        remaining = MAX_BODY_BYTES - len(body)
        tail = decompressor.flush(remaining + 1)
        if len(tail) > remaining:
            raise _ResponseTooLarge("Response exceeds decompressed-body limit")
        body.extend(tail)
    return bytes(body)


def _request_pinned(target: _PinnedTarget, deadline: float, attempt: int = 0):
    """Make one GET using only addresses returned by the target's single lookup."""
    parsed = urlsplit(target.url)
    path = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
    headers = build_headers(target.url, attempt=attempt)
    last_error: OSError | None = None
    for pinned_ip in target.ips:
        remaining = _remaining_seconds(deadline)
        connection_class = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
        connection = connection_class(target.hostname, target.port, pinned_ip, remaining)
        try:
            connection.request("GET", path, headers=headers)
            connection.sock.settimeout(_remaining_seconds(deadline))
            response = connection.getresponse()
            status = response.status
            response_headers = response.headers
            body = b"" if status in {301, 302, 303, 307, 308} else _read_limited_body(response, deadline)
            return status, response_headers, body
        except OSError as exc:
            last_error = exc
        finally:
            connection.close()
    if last_error:
        raise last_error
    raise OSError("No validated public address was available")


def fetch_urllib(
    url: str | _PinnedTarget,
    timeout: int = 30,
    *,
    deadline: float | None = None,
) -> tuple[int, str]:
    """Fetch with stdlib HTTP while pinning every redirect hop to validated IPs."""
    try:
        deadline = _new_deadline(timeout) if deadline is None else deadline
        target = url if isinstance(url, _PinnedTarget) else _resolve_public_target(url)
        for redirect_count in range(MAX_REDIRECTS + 1):
            status, response_headers, data = _request_pinned(target, deadline, redirect_count)
            location = response_headers.get("Location")
            if status in {301, 302, 303, 307, 308} and location:
                if redirect_count >= MAX_REDIRECTS:
                    return 0, "Error: Too many redirects"
                target = _resolve_public_target(urljoin(target.url, location))
                continue
            content_type = response_headers.get("Content-Type", "")
            charset = "utf-8"
            if "charset=" in content_type:
                charset = content_type.split("charset=")[-1].split(";")[0].strip()
            try:
                body = data.decode(charset, errors="replace")
            except LookupError:
                body = data.decode("utf-8", errors="replace")
            return status, body
        return 0, "Error: Too many redirects"
    except (TimeoutError, OSError, ValueError, zlib.error, http.client.HTTPException) as exc:
        return 0, f"Error: {exc}"


# ---------------------------------------------------------------------------
# Layer 2: curl_cffi（保留接口，当前因无法固定 DNS 结果而安全跳过）
# ---------------------------------------------------------------------------

def fetch_curl_cffi(url: str | _PinnedTarget, timeout: int = 30) -> tuple[int, str] | None:
    """Skip curl_cffi until this integration can enforce validated-IP pinning.

    Letting libcurl resolve the hostname independently would reopen the DNS
    rebinding window closed by the standard-library layer.  A missing optional
    enhancement is safer than silently weakening the public-network boundary.
    """
    return None


# ---------------------------------------------------------------------------
# Layer 3: Playwright（保留接口，当前安全禁用）
# ---------------------------------------------------------------------------

def fetch_playwright(
    url: str | _PinnedTarget,
    timeout: int = 30,
    *,
    deadline: float | None = None,
) -> tuple[int, str] | None:
    """Fail closed: browser networking cannot currently preserve the SSRF boundary."""
    return None


# ---------------------------------------------------------------------------
# 主逻辑：分层降级
# ---------------------------------------------------------------------------

def fetch(url: str, use_js: bool = False, timeout: int = 30) -> dict:
    """
    使用固定公网 IP 的标准库 HTTP(S) 获取网页内容。

    返回 dict:
      success: bool
      url: str
      status: int
      html: str
      text: str
      layer: str  — 成功使用的策略层
      error: str | None
    """
    result = {"success": False, "url": url, "status": 0, "html": "", "text": "", "layer": "", "error": None}
    deadline = _new_deadline(timeout)

    if use_js:
        result["error"] = (
            "Playwright JS fetching is disabled for safety: browser network paths cannot "
            "currently be constrained to the validated public IP."
        )
        return result

    try:
        target = _resolve_public_target(url)
    except ValueError as exc:
        result["error"] = f"Unsafe URL rejected: {exc}"
        return result

    # Layer 1: urllib（标准库）
    status, body = fetch_urllib(target, timeout, deadline=deadline)
    if status == 200 and body and not is_blocked(status, body):
        result.update(success=True, status=status, html=body, text=html_to_text(body), layer="urllib")
        return result
    if status == 0:
        result["error"] = body.removeprefix("Error: ")
        return result

    # 所有可安全启用的层均失败
    result["error"] = f"Pinned stdlib fetch failed. Last status: {status}"
    result["status"] = status
    return result


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Web fetcher pinned to validated public IPs")
    parser.add_argument("url", help="URL to fetch")
    parser.add_argument("--js", action="store_true", help="Request JS rendering (currently disabled for safety)")
    parser.add_argument("--output", choices=["html", "text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout in seconds (default: 30)")
    args = parser.parse_args()

    result = fetch(args.url, use_js=args.js, timeout=args.timeout)

    if args.output == "json":
        # json 模式输出完整结果（不含 html 以节省空间）
        out = {k: v for k, v in result.items() if k != "html"}
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.output == "html":
        if result["success"]:
            print(result["html"])
        else:
            print(f"Error: {result['error']}", file=sys.stderr)
            sys.exit(1)
    else:  # text
        if result["success"]:
            print(result["text"])
        else:
            print(f"Error: {result['error']}", file=sys.stderr)
            sys.exit(1)

    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
