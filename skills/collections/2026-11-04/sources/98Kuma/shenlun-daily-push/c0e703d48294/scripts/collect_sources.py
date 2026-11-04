#!/usr/bin/env python3
"""Collect candidate Shenlun daily-digest articles from official web sources."""

from __future__ import annotations

import argparse
import email.utils
import html
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


LAW_KEYWORDS = (
    "法治",
    "依法",
    "法规",
    "司法",
    "检察",
    "法院",
    "普法",
    "执法",
    "营商环境",
    "基层治理",
    "社会治理",
    "平安建设",
    "法治政府",
)

THEORY_SOURCES = {"人民网评论员观察", "求是网", "中共江苏省委新闻网-大讲堂"}
JIANGSU_SOURCES = {
    "人民网江苏频道",
    "中共江苏省委新闻网",
    "中共江苏省委新闻网-党员心语",
    "中共江苏省委新闻网-大讲堂",
    "江苏宣传网",
}


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    link_pattern: str | None = None
    fallback_limit: int | None = None


SOURCES = (
    Source("人民网主站", "https://www.people.com.cn/"),
    Source("人民网江苏频道", "http://js.people.com.cn/"),
    Source("人民网评论员观察", "http://opinion.people.com.cn/GB/8213/49160/457597/index.html"),
    Source("中共江苏省委新闻网", "https://www.zgjssw.gov.cn/"),
    Source(
        "中共江苏省委新闻网-党员心语",
        "https://www.zgjssw.gov.cn/dangyuanxinyu/",
        r"^https://www\.zgjssw\.gov\.cn/dangyuanxinyu/20\d{4}/",
        5,
    ),
    Source(
        "中共江苏省委新闻网-大讲堂",
        "https://www.zgjssw.gov.cn/dajiangtang/",
        r"^https://www\.xuexi\.cn/lgpage/detail/",
        5,
    ),
    Source("求是网", "https://www.qstheory.cn/"),
    Source("江苏宣传网", "https://www.jsxc.gov.cn/"),
)


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self._current_href: str | None = None
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        attrs_dict = {k.lower(): v for k, v in attrs if v is not None}
        href = attrs_dict.get("href")
        if href:
            self._current_href = href
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or not self._current_href:
            return
        title = normalize_text("".join(self._current_text))
        if title:
            self.links.append({"title": title, "href": self._current_href})
        self._current_href = None
        self._current_text = []


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def decode_body(raw: bytes, headers) -> str:
    content_type = headers.get("Content-Type", "")
    match = re.search(r"charset=([\w.-]+)", content_type, re.I)
    encodings = []
    if match:
        encodings.append(match.group(1))
    encodings.extend(["utf-8", "gb18030", "gbk"])
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def fetch(url: str, timeout: int) -> tuple[str, str | None]:
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
            )
        },
    )
    with urlopen(request, timeout=timeout) as response:
        body = decode_body(response.read(), response.headers)
        last_modified = response.headers.get("Last-Modified")
        return body, last_modified


def fetch_with_browser(url: str, timeout: int) -> tuple[str, str | None]:
    browser = shutil.which("agent-browser")
    if not browser:
        raise RuntimeError("agent-browser is required for browser fallback")
    subprocess.run([browser, "open", url], check=True, capture_output=True, text=True, timeout=timeout)
    subprocess.run([browser, "wait", "2500"], check=True, capture_output=True, text=True, timeout=timeout)
    result = subprocess.run(
        [browser, "eval", "document.documentElement.outerHTML"],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return json.loads(result.stdout), None


def parse_links(body: str, base_url: str) -> list[dict[str, str]]:
    parser = LinkParser()
    parser.feed(body)
    seen: set[tuple[str, str]] = set()
    results = []
    for link in parser.links:
        title = clean_title(link["title"])
        if not is_candidate_title(title):
            continue
        href = clean_href(link["href"])
        if not href:
            continue
        url = urljoin(base_url, href)
        if not url.startswith(("http://", "https://")):
            continue
        key = (title, url)
        if key in seen:
            continue
        seen.add(key)
        results.append({"title": title, "url": url})
    return results


def clean_title(title: str) -> str:
    title = normalize_text(title)
    title = re.sub(r"^(更多|详细|查看详情|点击进入)\s*", "", title)
    return title.strip(" -_｜|")


def clean_href(href: str) -> str:
    href = html.unescape(href).strip()
    href = re.sub(r"\s+", "", href)
    matches = re.findall(r"https?://[^\s\"'<>]+", href)
    if matches:
        return matches[-1]
    return href


def is_candidate_title(title: str) -> bool:
    if len(title) < 6 or len(title) > 120:
        return False
    noise = (
        "登录",
        "注册",
        "搜索",
        "邮箱",
        "English",
        "客户端",
        "版权",
        "联系我们",
        "许可证",
        "ICP备",
        "公网安备",
        "人员名单",
        "点击查看往期",
        "人民日报社概况",
    )
    return not any(word in title for word in noise)


def extract_date_from_text(*values: str) -> str | None:
    text = " ".join(v for v in values if v)
    patterns = (
        r"(20\d{2})/(\d{2})(\d{2})",
        r"(20\d{2})(\d{2})(\d{2})",
        r"t(20\d{2})(\d{2})(\d{2})",
        r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        if len(match.groups()) == 3:
            year, month, day = match.groups()
        else:
            year = str(date.today().year)
            month, day = match.groups()
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            continue
    return None


def parse_http_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.date().isoformat()


def categorize(source: str, title: str) -> tuple[str, str]:
    if any(keyword in title for keyword in LAW_KEYWORDS):
        return "法治专题", "title matched rule-of-law keyword"
    if source in THEORY_SOURCES:
        return "理论评论与高分表达", "theory/commentary source"
    if source in JIANGSU_SOURCES:
        return "江苏省考本地素材", "Jiangsu-local source"
    return "要闻与政策风向", "official news source"


def collect_source(source: Source, days: int, fallback_limit: int, max_per_source: int, timeout: int) -> tuple[list[dict], dict]:
    status = {"source": source.name, "url": source.url, "ok": False, "message": ""}
    used_browser = False
    try:
        body, last_modified = fetch(source.url, timeout)
    except HTTPError as exc:
        if exc.code != 403:
            raise
        body, last_modified = fetch_with_browser(source.url, timeout)
        used_browser = True
    status["ok"] = True
    http_date = parse_http_date(last_modified)
    links = parse_links(body, source.url)
    if source.link_pattern:
        links = [link for link in links if re.search(source.link_pattern, link["url"])]
    cutoff = date.today() - timedelta(days=days)
    recent = []
    fallback = []

    for link in links:
        item_date = extract_date_from_text(link["url"], link["title"])
        category, reason = categorize(source.name, link["title"])
        item = {
            "source": source.name,
            "title": link["title"],
            "url": link["url"],
            "date": item_date or "",
            "category": category,
            "reason": reason,
        }
        fallback.append(item)
        if item_date:
            try:
                if date.fromisoformat(item_date) >= cutoff:
                    recent.append(item)
            except ValueError:
                pass

    source_fallback_limit = source.fallback_limit or fallback_limit
    if not recent and http_date:
        for item in fallback[:source_fallback_limit]:
            item["date"] = item["date"] or http_date

    selected = (recent if recent else fallback[:source_fallback_limit])[:max_per_source]
    method = "browser fallback" if used_browser else "HTTP"
    status["message"] = f"{method}: found {len(links)} links, selected {len(selected)} items"
    return selected, status


def collect(days: int, fallback_limit: int, max_per_source: int, timeout: int, sources: Iterable[Source]) -> dict:
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "window_days": days,
        "items": [],
        "source_status": [],
        "errors": [],
    }
    seen_urls: set[str] = set()

    for source in sources:
        try:
            items, status = collect_source(source, days, fallback_limit, max_per_source, timeout)
            for item in items:
                if item["url"] in seen_urls:
                    continue
                seen_urls.add(item["url"])
                payload["items"].append(item)
            payload["source_status"].append(status)
        except (HTTPError, URLError, TimeoutError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            message = f"{source.name}: 未能访问 ({exc})"
            payload["source_status"].append(
                {"source": source.name, "url": source.url, "ok": False, "message": message}
            )
            payload["errors"].append(message)

    payload["items"].sort(key=lambda item: (item.get("date") or "", item.get("source") or ""), reverse=True)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=2, help="recent window in days; default: 2")
    parser.add_argument("--fallback-limit", type=int, default=3, help="items kept per source when no recent date is found")
    parser.add_argument("--max-per-source", type=int, default=12, help="maximum selected items per source; default: 12")
    parser.add_argument("--timeout", type=int, default=12, help="HTTP timeout per source in seconds")
    parser.add_argument("--simulate-failure-url", help="append a deliberately failing source URL for failure-path tests")
    args = parser.parse_args()

    sources = list(SOURCES)
    if args.simulate_failure_url:
        sources.append(Source("模拟失败源", args.simulate_failure_url))

    json.dump(
        collect(args.days, args.fallback_limit, args.max_per_source, args.timeout, sources),
        sys.stdout,
        ensure_ascii=False,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
