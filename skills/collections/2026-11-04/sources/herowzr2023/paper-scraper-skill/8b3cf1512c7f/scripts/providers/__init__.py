"""Publisher adapters derived from GAO-pooh/paper-scraper."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from lib.metadata import normalize_doi

from .base import Provider
from .cnki import PROVIDER as CNKI
from .generic import PROVIDER as GENERIC
from .ieee import PROVIDER as IEEE
from .informs import PROVIDER as INFORMS
from .sciencedirect import PROVIDER as SCIENCEDIRECT
from .springer import PROVIDER as SPRINGER
from .wiley import PROVIDER as WILEY

PROVIDERS: tuple[Provider, ...] = (
    SCIENCEDIRECT,
    SPRINGER,
    IEEE,
    WILEY,
    CNKI,
    INFORMS,
    GENERIC,
)


def get_provider(name: str) -> Provider:
    for provider in PROVIDERS:
        if provider.name == name:
            return provider
    raise KeyError(name)


def detect_provider(
    doi: str,
    *,
    url: str = "",
    metadata: dict[str, Any] | None = None,
    override: str = "auto",
) -> Provider:
    if override != "auto":
        return get_provider(override)
    normalized = normalize_doi(doi)
    host = (urlparse(url).hostname or "").lower()
    for provider in PROVIDERS:
        if provider.name != "generic" and provider.matches(normalized, url, metadata):
            return provider
    if "pubsonline.informs.org" in host or normalized.startswith("10.1287/"):
        return INFORMS
    return GENERIC
