from __future__ import annotations

import re
import time
from urllib.parse import urljoin

from lib.browser_act_session import BrowserActError

from .base import Provider, ProviderSpec


class ScienceDirectProvider(Provider):
    """ScienceDirect adapter using only BrowserAct gestures and capture."""

    VIEW_PDF_SELECTORS = (
        'li.ViewPDF a[href*="/pdfft"]',
        'a[aria-label^="View PDF"][href*="/pdfft"]',
        'a.accessbar-utility-link[href*="/pdfft"]',
        'a[href*="/science/article/pii/"][href*="/pdfft"]',
    )

    @staticmethod
    def _normalized_title(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

    def _wait_for_view_pdf(self, session):
        wait_seconds = float(session.provider_config.get("view_pdf_wait_seconds", 12))
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            for selector in self.VIEW_PDF_SELECTORS:
                try:
                    locator = session.page.locator(selector)
                    if locator.count() and locator.first.is_visible():
                        return locator.first
                except BrowserActError:
                    continue
            time.sleep(0.35)
        return None

    def matches_existing_pdf_page(self, page, metadata: dict) -> bool:
        expected = self._normalized_title(str(metadata.get("title") or ""))
        try:
            actual = self._normalized_title(str(page.title() or ""))
        except BrowserActError:
            return False
        return bool(expected and actual and (expected in actual or actual in expected))

    def _download_from_loaded_viewer(self, session):
        wait_seconds = float(
            session.provider_config.get("pdf_viewer_load_wait_seconds", 12)
        )
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            captured = session.captured_response(allow_attachments=False)
            if captured and captured.get("body", b"").lstrip().startswith(b"%PDF-"):
                captured["capture_method"] = "browseract_pdf_viewer_response"
                return captured
            time.sleep(0.5)
        # Chromium's viewer download is a trusted browser gesture and may not
        # appear as a retrievable network body. Consume the current BrowserAct
        # state index for the local-save control, then read only the new PDF
        # emitted by that click.
        return session.capture_local_pdf_viewer_download(
            wait_seconds=float(
                session.provider_config.get("local_download_wait_seconds", 30)
            )
        )

    def browser_existing_pdf_page_fallback(
        self, session, *, page, doi: str, metadata: dict
    ):
        del doi
        if not self.matches_existing_pdf_page(page, metadata):
            return None
        original = session.page
        session.page = page
        try:
            return self._download_from_loaded_viewer(session)
        finally:
            session.page = original

    def open_article(self, session, doi: str, metadata=None):
        response = super().open_article(session, doi, metadata)
        match = re.search(
            r"linkinghub\.elsevier\.com/retrieve/pii/([A-Z0-9]+)",
            session.page.url,
            re.IGNORECASE,
        )
        if match:
            response = session.goto(
                f"https://www.sciencedirect.com/science/article/pii/{match.group(1)}"
            )
            session.settle_for("redirect_settle_seconds", 1.5)
        return response

    def derived_pdf_candidates(self, doi: str, landing_url: str) -> list[str]:
        values = super().derived_pdf_candidates(doi, landing_url)
        match = re.search(r"/pii/([A-Z0-9]+)", landing_url, re.IGNORECASE)
        if match:
            values.insert(
                0,
                f"https://www.sciencedirect.com/science/article/pii/{match.group(1)}/pdfft?isDTMRedir=true&download=true",
            )
        return values

    def discover_pdf_candidates(self, session, doi: str, metadata=None) -> list[str]:
        """Use the article access-bar View PDF link and ignore unrelated PDFs."""
        del doi, metadata
        locator = self._wait_for_view_pdf(session)
        if locator is None:
            return []
        try:
            href = str(locator.get_attribute("href") or "")
        except BrowserActError:
            return []
        return [urljoin(session.page.url, href)] if href else []

    def browser_pdf_fallback(self, session, *, candidate: str, referer: str):
        del referer
        if "pdfft" not in candidate.lower():
            return None
        locator = self._wait_for_view_pdf(session)
        if locator is None:
            return None
        session.clear_network()
        before_tabs = {page.tab_id for page in session.context.pages}
        try:
            locator.click(timeout=10_000)
        except BrowserActError:
            return None
        session.settle_for("pdf_viewer_load_wait_seconds", 4.0)
        pages = session.context.pages
        new_pages = [page for page in pages if page.tab_id not in before_tabs]
        pdf_pages = [
            page
            for page in (new_pages or pages)
            if ".pdf" in page.url.lower()
            or "pdf.sciencedirectassets.com" in page.url.lower()
        ]
        if pdf_pages:
            session.page = pdf_pages[-1]
        return self._download_from_loaded_viewer(session)

    def acquire_pdf_candidate(self, session, *, candidate: str, referer: str):
        # ScienceDirect must use the article's View PDF gesture first. Directly
        # navigating the /pdfft URL can yield an HTML viewer shell and bypasses
        # the publisher's signed download transition.
        if "pdfft" in candidate.lower():
            response = self.browser_pdf_fallback(
                session, candidate=candidate, referer=referer
            )
            if response is not None:
                return response
        return super().acquire_pdf_candidate(
            session, candidate=candidate, referer=referer
        )


PROVIDER = ScienceDirectProvider(
    ProviderSpec(
        name="sciencedirect",
        domains=("sciencedirect.com", "elsevier.com"),
        extra_download_domains=("sciencedirectassets.com", "els-cdn.com"),
        doi_prefixes=("10.1016/",),
        pdf_patterns=(
            r"pdfft",
            r"sciencedirectassets\.com",
            r"\.pdf(?:[?#]|$)",
            r"download pdf",
        ),
        si_patterns=(r"supplement", r"mmc\d", r"additional file"),
    )
)
