"""Read one caller-specified public note through the configured read-only collector."""

import asyncio
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from ..connector import ConnectorError, XiaohongshuClient
from ..connector.client import isolated_demo_owner
from ..sessions import owner_client, personal_sessions
from ..connector.schemas import ReadNoteInput, SearchInput

NOTE_PATH = re.compile(r"/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?")
NOTE_HOSTS = {"www.xiaohongshu.com", "xiaohongshu.com", "www.rednote.com", "rednote.com"}
DEADLINE_SECONDS = 35


async def _detail(note_id, token, owner, *, refresh_expired=False, recovery_hint=None):
    candidate_title = ""
    try:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with owner_client(owner) as client:
                detail = expired_error = None
                if token:
                    try:
                        detail = await client.read_shared_note(note_id, token)
                    except ConnectorError as error:
                        if (error.code != "NOTE_SHARE_EXPIRED" or not refresh_expired
                                or (await client.check_login())["status"] != "logged_in"):
                            raise
                        expired_error = error
                if detail is None:
                    hint = ''
                    if recovery_hint:
                        if expired_error is None:
                            hint = await asyncio.to_thread(recovery_hint, note_id)
                        else:
                            hint = await asyncio.to_thread(recovery_hint, note_id, expired=True)
                    results = await client.search(SearchInput(keyword=hint or note_id, limit=20 if hint else 8))
                    card = next((row for row in results["notes"] if row["note_id"] == note_id), None)
                    if not card:
                        if expired_error is not None:
                            raise expired_error
                        return None
                    candidate_title = card["title"].strip()
                    ref = card.get("note_ref")
                    if expired_error is not None and (not ref or not client.is_fresh_note_reference(ref, note_id, token)):
                        raise expired_error
                    if not ref:
                        return (candidate_title, "") if candidate_title else None
                    detail = await client.read_note(ReadNoteInput(note_ref=ref))
                if detail["note_id"] != note_id:
                    return None
                title = detail["title"].strip() or candidate_title
                if detail["text"].strip() and not detail["text_truncated"]:
                    return title, detail["text"]
                return (title, "") if title else None
    except ConnectorError as error:
        if candidate_title and error.code != "NOTE_ID_MISMATCH":
            error.verified_title = candidate_title
        raise
    except TimeoutError:
        error = ConnectorError("UPSTREAM_TIMEOUT", "小红书原文读取超时，请稍后重试。")
        error.verified_title = candidate_title
        raise error from None
    except OSError:
        error = ConnectorError("CONNECTION_FAILED", "小红书采集连接暂不可用。")
        error.verified_title = candidate_title
        raise error from None
    except ValueError:
        error = ConnectorError("INVALID_UPSTREAM_RESPONSE", "小红书原文响应无法核验。")
        error.verified_title = candidate_title
        raise error from None


async def read_xhs_link(url: str, *, owner: str | None = None, recovery_hint=None) -> tuple[str, str] | None:
    """Read in the collection worker; pass the resolved URL for a short share."""
    personal = personal_sessions()
    bound_owner = None if personal else isolated_demo_owner()
    if bound_owner is not None and (not bound_owner or owner != bound_owner):
        return None
    try:
        parsed = urlsplit(url)
        note_id = _page_note(url)
        if not note_id:
            return None
        tokens = parse_qs(parsed.query, keep_blank_values=True).get("xsec_token", [])
        if len(tokens) > 1:
            return None
        return await _detail(note_id, tokens[0] if tokens else None, owner,
                             refresh_expired=bool(owner and (personal or bound_owner)),
                             recovery_hint=recovery_hint)
    except (TimeoutError, OSError, ValueError):
        return None

SHORT_HOSTS = {"xhslink.com", "www.xhslink.com"}
PUBLIC_DOMAINS = ("xiaohongshu.com", "rednote.com", "xhslink.com")
GATE = re.compile(r"安全验证|访问验证|登录后查看|打开(?:小红书)?(?:App|客户端)查看全文|内容暂时无法查看", re.I)


def _page_note(url):
    parsed = urlsplit(url)
    if parsed.scheme in {"http", "https"} and parsed.netloc.lower() in NOTE_HOSTS:
        match = NOTE_PATH.fullmatch(parsed.path)
        if match:
            return match[1].lower()
    return None


def can_collect_link(url: str) -> bool:
    return bool(_page_note(url) or urlsplit(url).netloc.lower() in SHORT_HOSTS)


def _public_page(url: str) -> tuple[tuple[str, str] | None, str | None]:
    """Read public HTML and retain a validated short-share redirect for the worker."""
    from baoyan.modules.official_notices.reader import download
    from baoyan.web_sources import WebError

    try:
        original = _page_note(url)
        if not can_collect_link(url):
            return None, None
        final, mime, content = download(url, PUBLIC_DOMAINS)
        actual = _page_note(final)
        if not actual or (original and actual != original) or "html" not in mime.lower():
            return None, None
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "html.parser", from_encoding="utf-8" if isinstance(content, bytes) else None)
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        if GATE.search(title) or soup.select_one("#captcha, #login-container"):
            return None, None
        markers = soup.select('link[rel~="canonical"][href], meta[property="og:url"][content]')
        for marker in markers:
            address = marker.get("href") or marker.get("content")
            if _page_note(urljoin(final, address)) != actual:
                return None, None
        headings = soup.select("#detail-title")
        heading_title = ""
        if len(headings) == 1:
            heading = headings[0]
            lineage = (heading, *heading.parents)
            identifiers = {node["data-note-id"].lower() for node in lineage if node.has_attr("data-note-id")}
            if identifiers and identifiers != {actual}:
                return None, None
            if (markers or identifiers) and not any(
                node.has_attr("hidden") or node.get("aria-hidden") == "true" for node in lineage
            ):
                heading_title = heading.get_text(" ", strip=True)[:500]
                if GATE.search(heading_title):
                    heading_title = ""
        bodies = soup.select("#detail-desc")
        if len(bodies) > 1:
            return None, None
        if bodies:
            body = bodies[0]
            for node in (body, *body.parents):
                if node.has_attr("data-note-id") and node["data-note-id"].lower() != actual:
                    return None, None
                if node.has_attr("hidden") or node.get("aria-hidden") == "true":
                    return None, None
            for hidden in body.select("script, template, style, noscript, [hidden], [aria-hidden=true]"):
                hidden.decompose()
            text = body.get_text(" ", strip=True)
            if text and len(text) <= 40000 and not GATE.search(text) and not re.search(r"(?:…|\.\.\.)\s*(?:展开(?:全文)?|查看全文)?$", text):
                heading = soup.select_one("#detail-title")
                return ((heading.get_text(" ", strip=True) if heading else ""), text), None
        return ((heading_title, "") if heading_title else None), final if not original else None
    except (WebError, ValueError, ImportError):
        return None, None


def read_public_xhs(url: str) -> tuple[str, str] | None:
    """Read only public HTML; never contact the signed-in collector."""
    return _public_page(url)[0]


def _retain_public_title(error: ConnectorError, public: tuple[str, str] | None) -> None:
    if (error.code != 'NOTE_ID_MISMATCH' and public and public[0]
            and not getattr(error, 'verified_title', '')):
        error.verified_title = public[0]


async def collect_link(url: str, *, owner: str | None = None, recovery_hint=None) -> tuple[str, str] | None:
    """Run inside the sole durable collection worker."""
    original_error = None
    try:
        detail = await read_xhs_link(url, owner=owner, recovery_hint=recovery_hint) if _page_note(url) else None
    except ConnectorError as error:
        if error.code not in {'CONNECTION_FAILED', 'UPSTREAM_TIMEOUT'}:
            raise
        original_error = error
        detail = None
    if detail and detail[1]:
        return detail
    public, resolved = await asyncio.to_thread(_public_page, url)
    if public and public[1]:
        return public
    if original_error is not None:
        _retain_public_title(original_error, public)
        raise original_error
    if resolved:
        try:
            return await read_xhs_link(resolved, owner=owner, recovery_hint=recovery_hint) or public
        except ConnectorError as error:
            _retain_public_title(error, public)
            raise
    return detail or public
