#!/usr/bin/env python3
"""
search_social.py — 中国社交平台搜索工具（导师评价专用）
基于 Web-Rooter (MIT License, github.com/baojiachen0214/web-rooter) 的社交搜索理念改写。

通过搜索引擎中转搜索知乎、小红书、小木虫、百度贴吧等平台的导师评价，
无需登录、无需 Cookie、无需专用 API。

用法:
  python search_social.py "导师名 学校" [--platforms zhihu,xiaohongshu,emuch,tieba] [--top 10]

原理:
  不直接爬社交平台（需要登录/签名），而是通过搜索引擎 site: 搜索来获取公开内容。
  搜索摘要可能过时、截断或脱离上下文，只能作为待核验线索，不能直接作为指控证据。
  查询词会发送给 Bing，并可能回退到搜狗；不要输入私密或敏感信息。
"""

from __future__ import annotations

import argparse
import json
import re
import time
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlsplit

try:
    from .robust_fetch import fetch as fetch_public_url
except ImportError:  # Direct execution: python scripts/search_social.py ...
    from robust_fetch import fetch as fetch_public_url

# ---------------------------------------------------------------------------
# 平台配置
# ---------------------------------------------------------------------------

PLATFORMS = {
    "zhihu": {
        "name": "知乎",
        "site": "zhihu.com",
        "keywords": ["评价", "怎么样", "读研", "课题组", "实验室"],
    },
    "xiaohongshu": {
        "name": "小红书",
        "site": "xiaohongshu.com",
        "keywords": ["导师", "读研", "课题组", "实验室"],
    },
    "emuch": {
        "name": "小木虫",
        "site": "muchong.com",
        "keywords": ["导师", "实验室", "课题组", "评价"],
    },
    "tieba": {
        "name": "百度贴吧",
        "site": "tieba.baidu.com",
        "keywords": ["导师", "评价", "怎么样"],
    },
    "baoyan": {
        "name": "保研论坛",
        "site": "eeban.com",
        "keywords": ["导师", "推免", "夏令营"],
    },
    "kaoyan": {
        "name": "考研帮",
        "site": "kaoyan.com",
        "keywords": ["导师", "选导师", "研究生"],
    },
}

def is_target_url(url: str, site: str) -> bool:
    """Require HTTP(S) on the requested site or one of its subdomains."""
    clean_url = unescape(url).strip()
    if "\\" in clean_url or any(ord(char) <= 0x20 or ord(char) == 0x7F for char in clean_url):
        return False
    try:
        parsed = urlsplit(clean_url)
        parsed.port  # Force validation of a malformed or out-of-range port.
        if parsed.username is not None or parsed.password is not None:
            return False
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        site = site.encode("idna").decode("ascii").lower().rstrip(".")
    except (UnicodeError, ValueError):
        return False
    return parsed.scheme.lower() in {"http", "https"} and (host == site or host.endswith(f".{site}"))


def filter_relevant_results(results: list[dict], query: str, top: int) -> list[dict]:
    """Require every multi-character identifying term in the title or snippet."""
    terms = [term.lower() for term in re.findall(r"[\w\u3400-\u9fff]+", query) if len(term) >= 2]
    if not terms:
        return results[:top]
    filtered = []
    for result in results:
        if "error" in result:
            continue
        haystack = f"{result.get('title', '')} {result.get('snippet', '')}".lower()
        if all(term in haystack for term in terms):
            filtered.append(result)
    return filtered[:top]


# ---------------------------------------------------------------------------
# 搜索引擎中转
# ---------------------------------------------------------------------------

def _fetch_search_page(url: str) -> str:
    """Fetch a search page through the same pinned-public-IP boundary."""
    result = fetch_public_url(url, timeout=15)
    if not result.get("success"):
        raise OSError(result.get("error") or f"HTTP status {result.get('status', 0)}")
    return result.get("html", "")

def search_via_bing(query: str, site: str, top: int = 5) -> list[dict]:
    """
    通过 Bing 搜索获取指定平台的公开内容。
    Bing 对 site: 搜索的限制比 Google 宽松，不容易触发验证码。
    """
    search_query = f"site:{site} {query}"
    encoded = quote_plus(search_query)
    count = max(top * 5, 10)
    url = (
        f"https://www.bing.com/search?format=rss&q={encoded}&count={count}"
        "&mkt=zh-CN&setlang=zh-hans&cc=cn"
    )

    try:
        xml = _fetch_search_page(url)
        return parse_bing_rss(xml, site)
    except (OSError, TimeoutError, ValueError) as e:
        return [{"error": f"Bing search failed: {e}"}]


def parse_bing_results(html: str, site: str) -> list[dict]:
    """从 Bing 搜索结果 HTML 中提取标题、链接、摘要。"""
    results = []

    # 匹配 Bing 搜索结果块（<li class="b_algo" ...>）
    blocks = re.findall(r'<li class="b_algo"[^>]*>(.*?)</li>', html, re.DOTALL)

    for block in blocks:
        # 提取链接和标题
        link_match = re.search(r'<a\s[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
        if not link_match:
            continue

        url = unescape(link_match.group(1))
        title = unescape(re.sub(r"<[^>]+>", "", link_match.group(2))).strip()

        # 只保留目标平台的结果
        if not is_target_url(url, site):
            continue

        # 清理标题：移除 Bing 添加的域名前缀（如 "zhihu.comhttps://..."）
        title = re.sub(r'^[a-z]+\.[a-z]+\.?[a-z]*https?://[^\s]*', '', title).strip()
        if not title:
            title = "(无标题)"

        # 提取摘要
        snippet_match = re.search(r'<p[^>]*>(.*?)</p>', block, re.DOTALL)
        snippet = ""
        if snippet_match:
            snippet = unescape(re.sub(r"<[^>]+>", "", snippet_match.group(1))).strip()

        results.append({
            "title": title,
            "url": url,
            "snippet": snippet,
        })

    return results


class _BingRSSParser(HTMLParser):
    """Extract the small RSS subset we need without expanding XML entities."""

    _FIELDS = {"title", "link", "description"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict[str, str]] = []
        self._in_item = False
        self._field: str | None = None
        self._current: dict[str, list[str]] = {}

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "item":
            self._in_item = True
            self._field = None
            self._current = {field: [] for field in self._FIELDS}
        elif self._in_item and tag in self._FIELDS:
            self._field = tag

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._in_item and tag == self._field:
            self._field = None
        if tag == "item" and self._in_item:
            self.items.append({key: "".join(parts) for key, parts in self._current.items()})
            self._in_item = False
            self._field = None
            self._current = {}

    def handle_data(self, data):
        if self._in_item and self._field:
            self._current[self._field].append(data)

    def unknown_decl(self, data):
        if self._in_item and self._field and data.startswith("CDATA["):
            self._current[self._field].append(data[6:])


def parse_bing_rss(xml: bytes | str, site: str) -> list[dict]:
    """Parse Bing RSS without general-purpose XML entity expansion."""
    if isinstance(xml, bytes):
        xml = xml.decode("utf-8-sig", errors="replace")
    parser = _BingRSSParser()
    try:
        parser.feed(xml)
        parser.close()
    except (AssertionError, ValueError):
        return []

    results = []
    for item in parser.items:
        url = item.get("link", "").strip()
        if not is_target_url(url, site):
            continue
        title = unescape(item.get("title", "")).strip() or "(无标题)"
        description = item.get("description", "")
        snippet = unescape(re.sub(r"<[^>]+>", "", description)).strip()
        results.append({"title": title, "url": url, "snippet": snippet})
    return results


def search_via_sogou(query: str, site: str, top: int = 5) -> list[dict]:
    """
    搜狗搜索备用方案。搜狗是微信公众号的官方搜索引擎，
    对中文内容的覆盖比 Bing 更好。
    """
    search_query = f"site:{site} {query}"
    encoded = quote_plus(search_query)
    url = f"https://www.sogou.com/web?query={encoded}&num={top}"

    try:
        html = _fetch_search_page(url)
        return parse_sogou_results(html, site)
    except (OSError, TimeoutError, ValueError) as e:
        return [{"error": f"Sogou search failed: {e}"}]


def parse_sogou_results(html: str, site: str) -> list[dict]:
    """从搜狗搜索结果中提取内容。"""
    results = []
    blocks = re.findall(r'<div class="vrwrap">(.*?)</div>\s*</div>', html, re.DOTALL)
    if not blocks:
        blocks = re.findall(r'<div class="rb">(.*?)</div>', html, re.DOTALL)

    for block in blocks:
        link_match = re.search(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
        if not link_match:
            continue

        url = unescape(link_match.group(1))
        if not is_target_url(url, site):
            continue
        title = unescape(re.sub(r"<[^>]+>", "", link_match.group(2))).strip()

        snippet = ""
        for pattern in [r'<p class="str[^"]*">(.*?)</p>', r'<div class="ft">(.*?)</div>']:
            match = re.search(pattern, block, re.DOTALL)
            if match:
                snippet = unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
                break

        results.append({"title": title, "url": url, "snippet": snippet})

    return results


# ---------------------------------------------------------------------------
# 主搜索逻辑
# ---------------------------------------------------------------------------

def search_professor_reviews(
    query: str,
    platforms: list[str] | None = None,
    top: int = 5,
) -> dict:
    """
    在指定的中国社交平台上搜索导师评价。

    Args:
        query: 搜索词（如 "张教授 北京大学"）
        platforms: 平台列表（默认全部）
        top: 每个平台返回的最大结果数

    Returns:
        dict: {platform_name: [results], ...}
    """
    if platforms is None:
        platforms = list(PLATFORMS.keys())

    all_results = {}

    for platform_key in platforms:
        if platform_key not in PLATFORMS:
            all_results[platform_key] = [{"error": f"Unknown platform: {platform_key}"}]
            continue

        platform = PLATFORMS[platform_key]
        # 构建搜索词：原始查询 + 平台特定关键词（取前2个）
        keywords = " ".join(platform["keywords"][:2])
        full_query = f"{query} {keywords}"

        # 优先 Bing，失败则 搜狗
        bing_results = search_via_bing(full_query, platform["site"], top)
        results = filter_relevant_results(bing_results, query, top)
        if not results:
            time.sleep(0.5)
            sogou_results = search_via_sogou(full_query, platform["site"], top)
            results = filter_relevant_results(sogou_results, query, top)
            if not results:
                errors = [item for item in bing_results + sogou_results if "error" in item]
                if errors:
                    results = errors

        all_results[platform["name"]] = results

        # 礼貌性延迟，避免被搜索引擎封
        time.sleep(0.75)

    return all_results


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Search Chinese social platforms for professor reviews"
    )
    parser.add_argument("query", help="Search query (e.g., '张教授 北京大学')")
    parser.add_argument(
        "--platforms",
        default="zhihu,xiaohongshu,emuch",
        help="Comma-separated platform list (default: zhihu,xiaohongshu,emuch)",
    )
    parser.add_argument("--top", type=int, default=5, help="Max results per platform (default: 5)")
    parser.add_argument("--format", choices=["json", "text"], default="text", help="Output format")
    args = parser.parse_args()

    if args.top < 1:
        parser.error("--top must be at least 1")

    platforms = [p.strip() for p in args.platforms.split(",")]
    results = search_professor_reviews(args.query, platforms, args.top)

    if args.format == "json":
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for platform_name, items in results.items():
            print(f"\n{'='*60}")
            print(f" {platform_name}")
            print(f"{'='*60}")
            if not items:
                print("  (无结果)")
                continue
            for i, item in enumerate(items, 1):
                if "error" in item:
                    print(f"  Error: {item['error']}")
                    continue
                print(f"\n  [{i}] {item.get('title', '(无标题)')}")
                print(f"      {item.get('url', '')}")
                if item.get("snippet"):
                    print(f"      {item['snippet'][:200]}")


if __name__ == "__main__":
    main()
