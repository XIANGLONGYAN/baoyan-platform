#!/usr/bin/env python3
"""Adapters for documented public recruiting job-board GET endpoints."""

from __future__ import annotations

import hashlib
from html import unescape
from html.parser import HTMLParser
import json
import re
from typing import Any
from urllib.parse import quote, urlsplit

if __package__:
    from .safe_http import SafeHttpClient
else:
    from safe_http import SafeHttpClient


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


class _JsonLdExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.in_jsonld = False
        self.parts: list[str] = []
        self.blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        values = {key.lower(): value for key, value in attrs}
        if (values.get("type") or "").lower() == "application/ld+json":
            self.in_jsonld = True
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.in_jsonld:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.in_jsonld:
            self.blocks.append("".join(self.parts))
            self.in_jsonld = False


def _plain(value: object) -> str:
    if not isinstance(value, str):
        return ""
    parser = _TextExtractor()
    parser.feed(unescape(value))
    return " ".join(parser.parts) or " ".join(unescape(value).split())


def _source_id(source_type: str, token: str) -> str:
    digest = hashlib.sha256(f"{source_type}\0{token}".encode("utf-8")).hexdigest()[:12]
    return f"source-{source_type}-{digest}"


def detect_source(url: str) -> dict[str, str]:
    if not isinstance(url, str) or not url:
        raise ValueError("source URL must be non-empty")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("source URL must use HTTPS")
    host = parts.hostname.lower()
    segments = [segment for segment in parts.path.split("/") if segment]
    source_type = "jsonld"
    token = host + parts.path
    fetch_url = url
    company = segments[0] if segments else host.split(".")[0]
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        if not segments:
            raise ValueError("Greenhouse URL requires a board token")
        source_type, token = "greenhouse", segments[0]
        fetch_url = (
            "https://boards-api.greenhouse.io/v1/boards/"
            f"{quote(token, safe='')}/jobs?content=true"
        )
        company = token
    elif host == "boards-api.greenhouse.io":
        try:
            token = segments[segments.index("boards") + 1]
        except (ValueError, IndexError) as exc:
            raise ValueError("Greenhouse API URL requires a board token") from exc
        source_type = "greenhouse"
        fetch_url = (
            "https://boards-api.greenhouse.io/v1/boards/"
            f"{quote(token, safe='')}/jobs?content=true"
        )
        company = token
    elif host in {"jobs.lever.co", "jobs.eu.lever.co"}:
        if not segments:
            raise ValueError("Lever URL requires a site name")
        source_type, token = "lever", segments[0]
        api_host = "api.eu.lever.co" if host.startswith("jobs.eu") else "api.lever.co"
        fetch_url = f"https://{api_host}/v0/postings/{quote(token, safe='')}?mode=json"
        company = token
    elif host in {"jobs.ashbyhq.com", "api.ashbyhq.com"}:
        if not segments:
            raise ValueError("Ashby URL requires a board name")
        if host == "api.ashbyhq.com":
            try:
                token = segments[segments.index("job-board") + 1]
            except (ValueError, IndexError) as exc:
                raise ValueError("Ashby API URL requires a board name") from exc
        else:
            token = segments[0]
        source_type = "ashby"
        fetch_url = (
            "https://api.ashbyhq.com/posting-api/job-board/"
            f"{quote(token, safe='')}?includeCompensation=true"
        )
        company = token
    return {
        "source_id": _source_id(source_type, token),
        "source_type": source_type,
        "url": url,
        "fetch_url": fetch_url,
        "company": company,
    }


def _base_job(
    *, url: object, company: object, title: object, location: object,
    employment_type: object = None, description: object = "", deadline: object = None,
) -> dict[str, object] | None:
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    if not isinstance(company, str) or not company.strip():
        return None
    if not isinstance(title, str) or not title.strip():
        return None
    locations = [location] if isinstance(location, str) and location.strip() else []
    body = _plain(description)
    return {
        "canonical_url": url,
        "company": company,
        "title": title,
        "locations": locations,
        "employment_type": employment_type if isinstance(employment_type, str) and employment_type.strip() else None,
        "graduation_window": None,
        "requirements": [body] if body else [],
        "responsibilities": [],
        "application_deadline": deadline if isinstance(deadline, str) and deadline.strip() else None,
    }


def _greenhouse(payload: object, source: dict[str, str]) -> list[dict[str, object]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("E_GREENHOUSE_SCHEMA: jobs list is missing")
    result = []
    for record in payload["jobs"]:
        if not isinstance(record, dict):
            continue
        location = record.get("location")
        location_name = location.get("name") if isinstance(location, dict) else None
        job = _base_job(
            url=record.get("absolute_url"), company=record.get("company_name") or source["company"],
            title=record.get("title"), location=location_name, description=record.get("content"),
            deadline=record.get("application_deadline"),
        )
        if job is not None:
            result.append({"source_job_id": str(record.get("id")), "job": job})
    return result


def _lever(payload: object, source: dict[str, str]) -> list[dict[str, object]]:
    if not isinstance(payload, list):
        raise ValueError("E_LEVER_SCHEMA: postings list is missing")
    result = []
    for record in payload:
        if not isinstance(record, dict):
            continue
        categories = record.get("categories") if isinstance(record.get("categories"), dict) else {}
        job = _base_job(
            url=record.get("hostedUrl"), company=source["company"], title=record.get("text"),
            location=categories.get("location"), employment_type=categories.get("commitment"),
            description=record.get("descriptionPlain") or record.get("description"),
        )
        if job is not None:
            result.append({"source_job_id": str(record.get("id")), "job": job})
    return result


def _ashby(payload: object, source: dict[str, str]) -> list[dict[str, object]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("E_ASHBY_SCHEMA: jobs list is missing")
    result = []
    for record in payload["jobs"]:
        if not isinstance(record, dict) or record.get("isListed") is False:
            continue
        url = record.get("jobUrl") or record.get("applyUrl")
        source_job_id = record.get("id") or url
        job = _base_job(
            url=url, company=source["company"], title=record.get("title"),
            location=record.get("location"), employment_type=record.get("employmentType"),
            description=record.get("descriptionPlain") or record.get("descriptionHtml"),
        )
        if job is not None:
            result.append({"source_job_id": str(source_job_id), "job": job})
    return result


def _jsonld(body: str, source: dict[str, str]) -> list[dict[str, object]]:
    parser = _JsonLdExtractor()
    parser.feed(body)
    records: list[object] = []
    for block in parser.blocks:
        try:
            value = json.loads(block)
        except json.JSONDecodeError:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, dict) and isinstance(item.get("@graph"), list):
                records.extend(item["@graph"])
            else:
                records.append(item)
    result = []
    for record in records:
        if not isinstance(record, dict) or record.get("@type") != "JobPosting":
            continue
        organization = record.get("hiringOrganization")
        company = organization.get("name") if isinstance(organization, dict) else source["company"]
        location = record.get("jobLocation")
        if isinstance(location, list):
            location = location[0] if location else None
        address = location.get("address") if isinstance(location, dict) else None
        locality = address.get("addressLocality") if isinstance(address, dict) else None
        identifier = record.get("identifier")
        source_job_id = identifier.get("value") if isinstance(identifier, dict) else identifier
        url = record.get("url") or source["url"]
        job = _base_job(
            url=url, company=company, title=record.get("title"), location=locality,
            employment_type=record.get("employmentType"), description=record.get("description"),
            deadline=record.get("validThrough"),
        )
        if job is not None:
            result.append({"source_job_id": str(source_job_id or url), "job": job})
    return result


def scan_source(source: dict[str, str], client: SafeHttpClient) -> dict[str, object]:
    source_type = source.get("source_type")
    if source_type in {"greenhouse", "lever", "ashby"}:
        response = client.get(
            source["fetch_url"], allowed_content_types={"application/json"}
        )
        try:
            payload = json.loads(response.body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"E_SOURCE_JSON: invalid UTF-8 JSON: {exc}") from exc
        jobs = {
            "greenhouse": _greenhouse,
            "lever": _lever,
            "ashby": _ashby,
        }[source_type](payload, source)
    elif source_type == "jsonld":
        response = client.get(
            source["fetch_url"],
            allowed_content_types={"text/html", "application/xhtml+xml"},
        )
        try:
            body = response.body.decode("utf-8")
        except UnicodeError as exc:
            raise ValueError(f"E_SOURCE_HTML: invalid UTF-8 HTML: {exc}") from exc
        jobs = _jsonld(body, source)
        if not jobs:
            return {"status": "partial", "jobs": [], "error_code": "E_JOBPOSTING_MISSING"}
    else:
        raise ValueError("E_SOURCE_TYPE: unsupported source type")
    if not jobs:
        return {"status": "partial", "jobs": [], "error_code": "E_SOURCE_EMPTY"}
    return {"status": "verified", "jobs": jobs, "error_code": None}
