"""Build Xiaohongshu note links that the website can open.

Search and detail responses include a note-scoped ``xsecToken``. The public
note page stays unavailable unless that token and ``xsec_source`` are on the
URL. The value is not an account cookie or the MCP credential. It expires,
and a note id alone cannot recreate it.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, quote, urlsplit

NOTE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,512}={0,2}\Z")
SOURCE = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")
PATH = re.compile(r"/(?:explore|discovery/item)/([A-Za-z0-9_-]{1,128})/?\Z")
HOSTS = frozenset({"www.xiaohongshu.com", "xiaohongshu.com"})


def usable_token(*candidates: object) -> str | None:
    for candidate in candidates:
        if isinstance(candidate, str) and TOKEN.fullmatch(candidate):
            return candidate
    return None


def note_page_url(note_id: str, token: str | None, source: str = "pc_search") -> str:
    """Search-result page. Tokens that could change the query are omitted."""
    base = "https://www.xiaohongshu.com/explore/" + note_id
    chosen = usable_token(token)
    if chosen is None:
        return base
    if not isinstance(source, str) or not SOURCE.fullmatch(source):
        source = "pc_search"
    return f"{base}?xsec_token={quote(chosen, safe='=')}&xsec_source={source}"


def canonical_note_url(note_id: str, raw: str | None) -> str | None:
    """Keep a link only when it is this note on Xiaohongshu's own web host.

    ``explore`` and ``discovery/item`` are both accepted. A valid access query
    stays on the path that supplied it. Tracking parameters are removed.
    A different host or note id is rejected instead of being rewritten.
    """
    if not isinstance(note_id, str) or not NOTE_ID.fullmatch(note_id) or not isinstance(raw, str):
        return None
    try:
        parsed = urlsplit(raw.strip())
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.username or parsed.password:
        return None
    match = PATH.fullmatch(parsed.path)
    if not match or match.group(1) != note_id:
        return None
    token = source = None
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        if key == "xsec_token" and token is None and TOKEN.fullmatch(value):
            token = value
        elif key == "xsec_source" and source is None and SOURCE.fullmatch(value):
            source = value
    if token is None:
        return "https://www.xiaohongshu.com/explore/" + note_id
    channel = source or "pc_search"
    encoded = quote(token, safe="=")
    if parsed.path.startswith("/discovery/"):
        return f"https://www.xiaohongshu.com/discovery/item/{note_id}?xsec_token={encoded}&xsec_source={channel}"
    return note_page_url(note_id, token, channel)
