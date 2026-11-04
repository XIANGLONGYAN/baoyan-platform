#!/usr/bin/env python3
"""Search, deduplicate, DOI-check, and export competition references.

Uses only Python's standard library. OpenAlex and Crossref are discovery and
metadata services: matching metadata never upgrades a source to full-text
evidence, so automated DOI checks stop at ``partially_verified``.

Adapted and substantially modified from nature-skills commit
17a8b719963b6fa92351ebb27d039a2714fa1b29 under Apache-2.0. See
THIRD_PARTY_NOTICES.md and licenses/nature-skills-Apache-2.0.txt.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


OPENALEX = "https://api.openalex.org/works"
CROSSREF = "https://api.crossref.org/works"
STATUSES = {"verified", "partially_verified", "unverifiable", "rejected"}
USER_AGENT = "math-model-agent-plus/1.0 (personal non-commercial research)"
CITE_KEY_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_.:+-]{0,127}\Z")
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s{}]+\Z", re.I)
EXPORT_FIELDS = {
    "cite_key",
    "title",
    "authors",
    "year",
    "venue",
    "doi",
    "url",
    "discovery_source",
    "verification_status",
    "verification_source",
    "metadata_status",
    "claim_ids",
    "notes",
}


class LiteratureError(ValueError):
    """Invalid reference data or unsafe output request."""


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def request_json(url: str, mailto: str | None, timeout: int) -> Any:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if mailto:
        headers["User-Agent"] = f"{USER_AGENT}; mailto:{mailto}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise LiteratureError(f"request failed for {urllib.parse.urlsplit(url).netloc}: {exc}") from exc


def clean_doi(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    return value.rstrip(" .").lower()


def normalize_title(raw: Any) -> str:
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    return re.sub(r"\s+", " ", str(raw or "")).strip()


def title_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def year_from_parts(parts: Any) -> int | None:
    try:
        return int(parts[0][0])
    except (IndexError, TypeError, ValueError):
        return None


def cite_key(authors: list[str], year: int | None, title: str) -> str:
    family = authors[0].split()[-1] if authors else "source"
    family = re.sub(r"[^A-Za-z0-9]", "", family).lower() or "source"
    word = next((re.sub(r"[^A-Za-z0-9]", "", item).lower() for item in title.split() if len(item) > 3), "work")
    key = f"{family}{year or 'nd'}{word}"[:64]
    return key if key[0].isalpha() else f"ref{key}"[:64]


def inverted_abstract(index: Any) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, offsets in index.items():
        if isinstance(offsets, list):
            positions.extend((int(offset), str(word)) for offset in offsets if isinstance(offset, int))
    return " ".join(word for _, word in sorted(positions))


def openalex_search(query: str, limit: int, year_from: int | None, mailto: str | None, timeout: int) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"search": query, "per-page": min(limit, 100)}
    if mailto:
        params["mailto"] = mailto
    if year_from:
        params["filter"] = f"from_publication_date:{year_from}-01-01"
    payload = request_json(f"{OPENALEX}?{urllib.parse.urlencode(params)}", mailto, timeout)
    output: list[dict[str, Any]] = []
    for work in payload.get("results", []):
        authors = [
            str(item.get("author", {}).get("display_name", "")).strip()
            for item in work.get("authorships", [])
            if item.get("author", {}).get("display_name")
        ]
        venue = (
            work.get("primary_location", {}).get("source", {}) or {}
        ).get("display_name", "") or ""
        output.append(
            make_record(
                title=work.get("title", ""),
                authors=authors,
                year=work.get("publication_year"),
                venue=venue,
                doi=work.get("doi", ""),
                url=work.get("primary_location", {}).get("landing_page_url", "") or work.get("id", ""),
                source="openalex",
                source_id=work.get("id", ""),
                abstract=inverted_abstract(work.get("abstract_inverted_index")),
            )
        )
    return output


def crossref_search(query: str, limit: int, year_from: int | None, mailto: str | None, timeout: int) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"query": query, "rows": min(limit, 100), "select": "DOI,title,author,published,container-title,URL,abstract,type"}
    if year_from:
        params["filter"] = f"from-pub-date:{year_from}-01-01"
    if mailto:
        params["mailto"] = mailto
    payload = request_json(f"{CROSSREF}?{urllib.parse.urlencode(params)}", mailto, timeout)
    output: list[dict[str, Any]] = []
    for item in payload.get("message", {}).get("items", []):
        authors = []
        for author in item.get("author", []):
            name = " ".join(part for part in (author.get("given", ""), author.get("family", "")) if part).strip()
            if name:
                authors.append(name)
        published = item.get("published") or item.get("published-print") or item.get("published-online") or {}
        output.append(
            make_record(
                title=item.get("title", ""),
                authors=authors,
                year=year_from_parts(published.get("date-parts")),
                venue=item.get("container-title", ""),
                doi=item.get("DOI", ""),
                url=item.get("URL", ""),
                source="crossref",
                source_id=item.get("DOI", ""),
                abstract=re.sub(r"<[^>]+>", " ", str(item.get("abstract", ""))),
            )
        )
    return output


def make_record(*, title: Any, authors: Any, year: Any, venue: Any, doi: Any, url: Any, source: str, source_id: Any, abstract: Any) -> dict[str, Any]:
    normalized_title = normalize_title(title)
    normalized_authors = [normalize_title(value) for value in (authors or []) if normalize_title(value)]
    normalized_year = int(year) if isinstance(year, int) or (isinstance(year, str) and year.isdigit()) else None
    if isinstance(venue, list):
        venue = venue[0] if venue else ""
    record = {
        "cite_key": cite_key(normalized_authors, normalized_year, normalized_title),
        "title": normalized_title,
        "authors": normalized_authors,
        "year": normalized_year,
        "venue": normalize_title(venue),
        "doi": clean_doi(doi),
        "url": str(url or "").strip(),
        "abstract": normalize_title(abstract),
        "discovery_source": source,
        "discovery_id": str(source_id or ""),
        "retrieved_at": now(),
        "verification_status": "unverifiable",
        "verification_source": "",
        "metadata_status": "discovered",
        "claim_ids": [],
        "notes": "Discovery metadata or abstract is not full-text evidence.",
    }
    return record


def merge_record(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    result = dict(left)
    for field in ("title", "authors", "year", "venue", "doi", "url", "abstract"):
        if not result.get(field) and right.get(field):
            result[field] = right[field]
    sources = []
    for value in (left.get("discovery_source"), right.get("discovery_source")):
        for item in str(value or "").split("+"):
            if item and item not in sources:
                sources.append(item)
    result["discovery_source"] = "+".join(sources)
    return result


def deduplicate(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    doi_index: dict[str, int] = {}
    fallback_index: dict[tuple[str, str, Any], int] = {}
    title_year_index: dict[tuple[str, Any], int] = {}
    for raw in records:
        if not isinstance(raw, dict):
            continue
        record = dict(raw)
        record["doi"] = clean_doi(record.get("doi"))
        record["title"] = normalize_title(record.get("title"))
        authors = record.get("authors") if isinstance(record.get("authors"), list) else []
        first_author = title_key(str(authors[0])) if authors else ""
        fallback = (title_key(record["title"]), first_author, record.get("year"))
        fallback_usable = bool(fallback[0])
        title_year = (fallback[0], record.get("year"))
        index = doi_index.get(record["doi"]) if record["doi"] else None
        fallback_match = fallback_index.get(fallback) if fallback_usable else None
        if index is None and fallback_match is not None:
            existing_doi = clean_doi(merged[fallback_match].get("doi"))
            if not record["doi"] or not existing_doi or record["doi"] == existing_doi:
                index = fallback_match
        if index is None and fallback_usable and record.get("year") is not None:
            title_match = title_year_index.get(title_year)
            if title_match is not None:
                existing = merged[title_match]
                existing_doi = clean_doi(existing.get("doi"))
                existing_authors = existing.get("authors") if isinstance(existing.get("authors"), list) else []
                existing_first = title_key(str(existing_authors[0])) if existing_authors else ""
                compatible_author = not first_author or not existing_first or first_author == existing_first
                compatible_doi = not record["doi"] or not existing_doi or record["doi"] == existing_doi
                if compatible_author and compatible_doi:
                    index = title_match
        if index is None:
            index = len(merged)
            merged.append(record)
        else:
            merged[index] = merge_record(merged[index], record)
        merged_doi = clean_doi(merged[index].get("doi"))
        if merged_doi:
            doi_index[merged_doi] = index
        if fallback_usable:
            fallback_index[fallback] = index
            if record.get("year") is not None:
                title_year_index[title_year] = index
    used_keys: set[str] = set()
    for record in merged:
        base = str(record.get("cite_key") or cite_key(record.get("authors", []), record.get("year"), record.get("title", "")))
        candidate = base
        serial = 1
        while candidate in used_keys:
            suffix = chr(ord("a") + serial - 1) if serial <= 26 else str(serial)
            candidate = f"{base[: max(1, 128 - len(suffix))]}{suffix}"
            serial += 1
        record["cite_key"] = candidate
        used_keys.add(candidate)
    return merged


def reject_control_text(value: str, label: str) -> None:
    if any(ord(char) < 32 for char in value):
        raise LiteratureError(f"{label} contains a control character")


def validate_export_record(record: Any, index: int) -> None:
    label = f"references[{index}]"
    if not isinstance(record, dict):
        raise LiteratureError(f"{label} must be an object")
    missing = sorted(EXPORT_FIELDS - set(record))
    if missing:
        raise LiteratureError(f"{label} missing required fields: {', '.join(missing)}")
    key = record.get("cite_key")
    if not isinstance(key, str) or not CITE_KEY_PATTERN.fullmatch(key):
        raise LiteratureError(f"{label}.cite_key is not a safe BibTeX key: {key!r}")
    title = record.get("title")
    if not isinstance(title, str) or not title.strip():
        raise LiteratureError(f"{label}.title must be a non-empty string")
    authors = record.get("authors")
    if not isinstance(authors, list) or any(not isinstance(item, str) or not item.strip() for item in authors):
        raise LiteratureError(f"{label}.authors must be an array of non-empty strings")
    year = record.get("year")
    maximum_year = datetime.now(timezone.utc).year + 1
    if year is not None and (
        isinstance(year, bool) or not isinstance(year, int) or year < 1000 or year > maximum_year
    ):
        raise LiteratureError(f"{label}.year must be null or an integer from 1000 to {maximum_year}")
    for field in (
        "venue", "doi", "url", "discovery_source", "verification_source",
        "metadata_status", "notes",
    ):
        value = record.get(field)
        if not isinstance(value, str):
            raise LiteratureError(f"{label}.{field} must be a string")
        reject_control_text(value, f"{label}.{field}")
    reject_control_text(title, f"{label}.title")
    for author_index, author in enumerate(authors):
        reject_control_text(author, f"{label}.authors[{author_index}]")
    doi = clean_doi(record.get("doi"))
    if doi and not DOI_PATTERN.fullmatch(doi):
        raise LiteratureError(f"{label}.doi is invalid: {record.get('doi')!r}")
    url = record.get("url", "")
    if url:
        try:
            parsed = urllib.parse.urlsplit(url)
        except ValueError as exc:
            raise LiteratureError(f"{label}.url is invalid: {exc}") from exc
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise LiteratureError(f"{label}.url must be an absolute http(s) URL")
    status = record.get("verification_status")
    if status not in STATUSES:
        raise LiteratureError(f"{label}.verification_status is invalid: {status!r}")
    if status in {"verified", "partially_verified"} and not record.get("verification_source"):
        raise LiteratureError(f"{label}.verification_source is required for status {status}")
    for field in ("discovery_source", "metadata_status"):
        if not record[field].strip():
            raise LiteratureError(f"{label}.{field} must not be empty")
    claim_ids = record.get("claim_ids")
    if not isinstance(claim_ids, list) or any(
        not isinstance(item, str) or not item.strip() for item in claim_ids
    ):
        raise LiteratureError(f"{label}.claim_ids must be an array of non-empty strings")
    for claim_index, claim_id in enumerate(claim_ids):
        reject_control_text(claim_id, f"{label}.claim_ids[{claim_index}]")


def validate_export_records(records: list[Any], require_unique: bool = True) -> None:
    seen: set[str] = set()
    for index, record in enumerate(records):
        validate_export_record(record, index)
        key = record["cite_key"]
        if require_unique and key in seen:
            raise LiteratureError(f"duplicate cite_key after normalization: {key}")
        seen.add(key)


def reference_payload(records: list[dict[str, Any]], **metadata: Any) -> dict[str, Any]:
    return {"schema_version": "1.0", "generated_at": now(), **metadata, "references": records}


def load_reference_file(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LiteratureError(f"file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise LiteratureError(f"invalid JSON in {path}: {exc}") from exc
    if isinstance(payload, list):
        return {}, payload
    if not isinstance(payload, dict) or not isinstance(payload.get("references"), list):
        raise LiteratureError("reference JSON must be an array or an object with references")
    return payload, payload["references"]


def metadata_compare(local: dict[str, Any], remote: dict[str, Any]) -> tuple[str, list[str]]:
    differences: list[str] = []
    local_title = title_key(normalize_title(local.get("title")))
    remote_title = title_key(normalize_title(remote.get("title")))
    ratio = SequenceMatcher(None, local_title, remote_title).ratio() if local_title and remote_title else 0.0
    if ratio < 0.82:
        differences.append(f"title similarity {ratio:.2f}")
    if local.get("year") and remote.get("year") and int(local["year"]) != int(remote["year"]):
        differences.append(f"year {local['year']} != {remote['year']}")
    local_authors = local.get("authors") if isinstance(local.get("authors"), list) else []
    remote_authors = remote.get("authors") if isinstance(remote.get("authors"), list) else []
    if local_authors and remote_authors:
        left = title_key(str(local_authors[0]).split()[-1])
        right = title_key(str(remote_authors[0]).split()[-1])
        if left and right and left != right:
            differences.append(f"first author {local_authors[0]!r} != {remote_authors[0]!r}")
    return ("rejected" if differences else "partially_verified"), differences


def crossref_by_doi(doi: str, mailto: str | None, timeout: int) -> dict[str, Any]:
    params = f"?{urllib.parse.urlencode({'mailto': mailto})}" if mailto else ""
    payload = request_json(f"{CROSSREF}/{urllib.parse.quote(doi, safe='')}{params}", mailto, timeout)
    item = payload.get("message", {})
    authors = [" ".join(filter(None, (entry.get("given"), entry.get("family")))) for entry in item.get("author", [])]
    published = item.get("published") or item.get("published-print") or item.get("published-online") or {}
    return make_record(
        title=item.get("title", ""), authors=authors,
        year=year_from_parts(published.get("date-parts")), venue=item.get("container-title", ""),
        doi=item.get("DOI", doi), url=item.get("URL", ""), source="crossref-doi",
        source_id=doi, abstract=item.get("abstract", ""),
    )


def bibtex_escape(value: Any) -> str:
    mapping = {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "&": r"\&",
        "%": r"\%",
        "#": r"\#",
        "_": r"\_",
    }
    return "".join(mapping.get(char, char) for char in str(value or ""))


def to_bibtex(records: list[dict[str, Any]], include_unverified: bool) -> str:
    validate_export_records(records)
    chunks: list[str] = []
    for record in records:
        status = record.get("verification_status", "unverifiable")
        if status not in STATUSES:
            raise LiteratureError(f"invalid verification_status: {status!r}")
        if status in {"rejected", "unverifiable"} and not include_unverified:
            continue
        fields = {
            "title": record.get("title"),
            "author": " and ".join(record.get("authors", [])),
            "year": record.get("year"),
            "journal": record.get("venue"),
            "doi": clean_doi(record.get("doi")),
            "url": record.get("url"),
            "note": f"verification_status={status}",
        }
        lines = [f"@article{{{record['cite_key']},"]
        for field, value in fields.items():
            if value not in (None, ""):
                lines.append(f"  {field} = {{{bibtex_escape(value)}}},")
        lines.append("}")
        chunks.append("\n".join(lines))
    return "\n\n".join(chunks) + ("\n" if chunks else "")


def backup_path(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    serial = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}.{serial}")
        serial += 1
    return candidate


def write_safe(path: Path, content: str, replace: bool, backup: bool) -> str:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return "unchanged"
    if path.exists():
        if not replace and not backup:
            raise LiteratureError(f"refusing to overwrite differing output: {path}")
        if backup:
            shutil.copy2(path, backup_path(path))
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return "written"


def emit(payload: dict[str, Any], args: argparse.Namespace) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        disposition = write_safe(args.output, text, args.replace, args.backup)
        print(f"{disposition}: {args.output}", file=sys.stderr)
    else:
        print(text, end="")


def cmd_search(args: argparse.Namespace) -> int:
    if args.limit < 1 or args.limit > 100:
        raise LiteratureError("--limit must be between 1 and 100")
    errors: list[str] = []
    records: list[dict[str, Any]] = []
    sources = [args.source] if args.source != "auto" else ["openalex", "crossref"]
    if args.offline:
        payload = reference_payload([], query=args.query, status="offline", sources=[], errors=["network disabled by --offline"])
        emit(payload, args)
        return 0
    for source in sources:
        try:
            if source == "openalex":
                records.extend(openalex_search(args.query, args.limit, args.year_from, args.mailto, args.timeout))
            else:
                records.extend(crossref_search(args.query, args.limit, args.year_from, args.mailto, args.timeout))
        except LiteratureError as exc:
            errors.append(f"{source}: {exc}")
    records = deduplicate(records)[: args.limit]
    status = "ok" if not errors else "partial" if records else "unavailable"
    payload = reference_payload(records, query=args.query, status=status, sources=sources, errors=errors)
    emit(payload, args)
    return 0 if records or args.allow_empty else 3


def cmd_dedupe(args: argparse.Namespace) -> int:
    base, records = load_reference_file(args.input)
    payload = {**base, "schema_version": "1.0", "generated_at": now(), "references": deduplicate(records)}
    emit(payload, args)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    base, records = load_reference_file(args.input)
    output: list[dict[str, Any]] = []
    errors: list[str] = []
    for raw in deduplicate(records):
        record = dict(raw)
        current = record.get("verification_status", "unverifiable")
        if current == "verified" and not args.recheck_verified:
            output.append(record)
            continue
        doi = clean_doi(record.get("doi"))
        if not doi or args.offline:
            record.update({"verification_status": "unverifiable", "metadata_status": "not_checked", "verification_source": ""})
            output.append(record)
            continue
        try:
            remote = crossref_by_doi(doi, args.mailto, args.timeout)
            status, differences = metadata_compare(record, remote)
            record.update(
                {
                    "verification_status": status,
                    "metadata_status": "matched" if status == "partially_verified" else "conflict",
                    "verification_source": f"https://api.crossref.org/works/{doi}",
                    "verified_at": now(),
                    "metadata_differences": differences,
                    "notes": "DOI metadata checked; inspect the original content before marking verified.",
                }
            )
        except LiteratureError as exc:
            errors.append(f"{record.get('cite_key', doi)}: {exc}")
            record.update({"verification_status": "unverifiable", "metadata_status": "request_failed", "verification_source": ""})
        output.append(record)
    payload = {**base, "schema_version": "1.0", "generated_at": now(), "verification_errors": errors, "references": output}
    emit(payload, args)
    return 0 if not errors or args.offline else 3


def cmd_bibtex(args: argparse.Namespace) -> int:
    _, records = load_reference_file(args.input)
    validate_export_records(records, require_unique=False)
    normalized = deduplicate(records)
    validate_export_records(normalized)
    content = to_bibtex(normalized, args.include_unverified)
    if args.output:
        disposition = write_safe(args.output, content, args.replace, args.backup)
        print(f"{disposition}: {args.output}")
    else:
        print(content, end="")
    return 0


def add_output_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", type=Path)
    replacement = parser.add_mutually_exclusive_group()
    replacement.add_argument("--replace", action="store_true")
    replacement.add_argument("--backup", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search", help="search OpenAlex/Crossref and normalize results")
    search.add_argument("query")
    search.add_argument("--source", choices=("auto", "openalex", "crossref"), default="auto")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--year-from", type=int)
    search.add_argument("--mailto", default=os.environ.get("OPENALEX_MAILTO") or os.environ.get("CROSSREF_MAILTO"))
    search.add_argument("--timeout", type=int, default=30)
    search.add_argument("--offline", action="store_true")
    search.add_argument("--allow-empty", action="store_true")
    add_output_options(search)
    search.set_defaults(func=cmd_search)

    dedupe = sub.add_parser("dedupe", help="deduplicate an existing reference ledger")
    dedupe.add_argument("input", type=Path)
    add_output_options(dedupe)
    dedupe.set_defaults(func=cmd_dedupe)

    verify = sub.add_parser("verify", help="check DOI metadata through Crossref")
    verify.add_argument("input", type=Path)
    verify.add_argument("--mailto", default=os.environ.get("CROSSREF_MAILTO"))
    verify.add_argument("--timeout", type=int, default=30)
    verify.add_argument("--offline", action="store_true")
    verify.add_argument("--recheck-verified", action="store_true")
    add_output_options(verify)
    verify.set_defaults(func=cmd_verify)

    bibtex = sub.add_parser("bibtex", help="export eligible references as BibTeX")
    bibtex.add_argument("input", type=Path)
    bibtex.add_argument("--include-unverified", action="store_true")
    add_output_options(bibtex)
    bibtex.set_defaults(func=cmd_bibtex)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (LiteratureError, OSError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
