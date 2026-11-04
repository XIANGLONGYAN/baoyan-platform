from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import quote

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)


def normalize_doi(value: object) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi:\s*", "", text)
    match = DOI_RE.search(text)
    return (match.group(0) if match else text).rstrip(".,;:)]}")


def normalize_text(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9\u4e00-\u9fff]+", str(value or "").lower()))


def title_similarity(left: object, right: object) -> float:
    a, b = normalize_text(left), normalize_text(right)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return round(SequenceMatcher(None, a, b).ratio(), 4)


def author_overlap(expected: object, observed: object) -> float:
    def tokens(value: object) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-z\u4e00-\u9fff]{2,}", str(value or "").lower())
            if token not in {"and", "the"}
        }

    left, right = tokens(expected), tokens(observed)
    if not left or not right:
        return 0.0
    return round(len(left & right) / max(1, len(left)), 4)


def bibliographic_match(
    expected: dict[str, Any],
    observed_text: str,
    *,
    minimum_title: float = 0.88,
) -> dict[str, Any]:
    title_score = title_similarity(expected.get("title"), observed_text)
    author_score = author_overlap(
        expected.get("authors") or expected.get("author"), observed_text
    )
    year = str(expected.get("year") or "").strip()
    year_match = bool(year and year in observed_text)
    journal = normalize_text(expected.get("journal") or expected.get("venue"))
    journal_match = bool(journal and journal in normalize_text(observed_text))
    enough_secondary = author_score >= 0.5 or (year_match and journal_match)
    return {
        "matched": bool(title_score >= minimum_title and enough_secondary),
        "title_score": title_score,
        "author_score": author_score,
        "year_match": year_match,
        "journal_match": journal_match,
    }


def crossref_url(doi: str) -> str:
    return f"https://api.crossref.org/works/{quote(normalize_doi(doi), safe='')}"


def crossref_record(payload: dict[str, Any]) -> dict[str, Any]:
    message = payload.get("message") if isinstance(payload, dict) else {}
    if not isinstance(message, dict):
        return {}
    title = next(iter(message.get("title") or []), "")
    authors = []
    for author in message.get("author") or []:
        if isinstance(author, dict):
            authors.append(
                " ".join(filter(None, [author.get("given"), author.get("family")]))
            )
    date_parts = (message.get("published") or {}).get("date-parts") or [[]]
    year = date_parts[0][0] if date_parts and date_parts[0] else ""
    return {
        "doi": normalize_doi(message.get("DOI") or ""),
        "title": title,
        "authors": authors,
        "year": year,
        "journal": next(iter(message.get("container-title") or []), ""),
        "publisher": message.get("publisher") or "",
        "url": message.get("URL") or "",
    }
