"""Personal folders and explicitly saved public links."""

import asyncio
import json
import re
from concurrent.futures import Future
from threading import Lock
from hashlib import sha256
from urllib.parse import quote, urljoin, urlsplit
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query, Request
from pydantic import Field

from baoyan.web_sources import DEFAULT_DOMAINS

from .schemas import Entry, Input, Item, Snapshot, Summary
from .store import Conflict, UNSPECIFIED_FOLDER, freeze, now

PLATFORMS = {
    "wechat": ("mp.weixin.qq.com",),
    "zhihu": ("zhihu.com",),
    "xhs": ("xiaohongshu.com", "xhslink.com", "rednote.com"),
}


class FolderName(Input):
    name: str = Field(min_length=1, max_length=80)


class Move(Input):
    ids: list[UUID] = Field(min_length=1, max_length=2000)
    folder_id: UUID | None = None


class LinkInput(Input):
    folder_id: UUID | None = None
    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=40000)
    excerpt: str = Field(default="", max_length=2000)


class Body(Input):
    text: str = Field(min_length=1, max_length=40000)
    expected_revision: int = Field(ge=1)
    browser_source: str | None = Field(default=None, min_length=1, max_length=2048)
    truncated: bool = False


def link_data(link):
    try:
        url = urlsplit(link.url)
        host = url.hostname or ""
    except ValueError:
        raise HTTPException(422, detail={"code": "LIBRARY_LINK_UNSUPPORTED"}) from None
    kind = next(
        (
            kind
            for kind, domains in PLATFORMS.items()
            if any(host == domain or host.endswith("." + domain) for domain in domains)
        ),
        None,
    )
    if any(host == domain or host.endswith('.'+domain) for domain in DEFAULT_DOMAINS):
        kind = "official"
    if (
        not kind
        or url.scheme not in {"https", "http"}
        or any(ord(c) < 32 for c in link.url)
        or url.username
        or url.password
        or url.netloc.lower() != host
    ):
        raise HTTPException(422, detail={"code": "LIBRARY_LINK_UNSUPPORTED"})
    address = url._replace(
        scheme="https",
        netloc=host,
        fragment="",
        path=quote(url.path, safe="/!$&'()*+,;=:@%"),
        query=quote(url.query, safe="/?!$&'()*+,;=:@%"),
    ).geturl()
    key = "link:" + sha256(address.encode()).hexdigest()
    if kind == "wechat" and host == "mp.weixin.qq.com":
        from baoyan.modules.message_sources.wechat_search import article_key
        from .store import dump
        identity = article_key(address)
        if isinstance(identity, tuple) or url.path.startswith('/s/'):
            key = 'wechat:' + sha256(dump(identity).encode()).hexdigest()
    if kind == "xhs" and host in {
        "xiaohongshu.com",
        "www.xiaohongshu.com",
        "www.rednote.com",
        "rednote.com",
    }:
        note = re.fullmatch(
            r"/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?", url.path
        )
        if note:
            key = "xhs:" + note[1].lower()
    return freeze(
        dict(
            kind=kind,
            key=key,
            title=link.title or address,
            url=address,
            origin_path="",
            fetched_at=now(),
            text=link.text,
            preview=link.excerpt,
            warnings=["用户提供的正文"] if link.text else [],
        )
    )


def with_public_body(snapshot, title, text, *, upstream_truncated=False):
    return freeze({
        **snapshot.model_dump(exclude={"sha256"}),
        "title": title or snapshot.title,
        "text": text[:40000],
        "text_truncated": upstream_truncated or len(text) > 40000,
        "warnings": [],
    })


def with_xhs_read(snapshot, article):
    if article is None:
        return snapshot
    title, text = article
    if text:
        return with_public_body(snapshot, title, text)
    if not title:
        return snapshot
    from .store import XHS_TITLE_ONLY

    return freeze({
        **snapshot.model_dump(exclude={"sha256"}),
        "title": title,
        "warnings": [*snapshot.warnings, XHS_TITLE_ONLY],
    })


ANSWER_PATH = re.compile(r"/question/([0-9]+)/answer/([0-9]+)/?")


def zhihu_answer_ids(url):
    parsed = urlsplit(url)
    match = ANSWER_PATH.fullmatch(parsed.path)
    if parsed.netloc in {"www.zhihu.com", "zhihu.com"} and match:
        return match.groups()
    return None


def zhihu_body(soup, requested, final):
    wanted = zhihu_answer_ids(requested)
    source, target = urlsplit(requested), urlsplit(final)
    for marker in soup.select('head link[rel="canonical"], head meta[property="og:url"]'):
        href = marker.get("content") or marker.get("href")
        if not href:
            continue
        advertised = urlsplit(urljoin(final, href))
        if advertised.scheme != "https":
            return None
        path = advertised.path.rstrip("/")
        if wanted:
            if advertised.netloc not in {"www.zhihu.com", "zhihu.com"} or path not in {
                source.path.rstrip("/"), f"/question/{wanted[0]}",
            }:
                return None
        elif advertised.netloc != source.netloc or path != source.path.rstrip("/"):
            return None
    if not wanted:
        # Column articles have their own body. A question page alone identifies no answer.
        if (source.netloc == target.netloc == "zhuanlan.zhihu.com"
                and re.fullmatch(r"/p/[0-9]+/?", source.path)
                and source.path.rstrip("/") == target.path.rstrip("/")):
            return soup.select_one(".Post-RichText")
        return None
    if zhihu_answer_ids(final) != wanted:
        return None
    for card in soup.select('.AnswerItem, [itemtype$="/Answer"]'):
        ids = set()
        if answer_id := card.get("data-answer-id"):
            ids.add(answer_id)
        try:
            details = json.loads(card.get("data-zop", "{}"))
            if isinstance(details, dict) and details.get("itemId"):
                ids.add(str(details["itemId"]))
        except (TypeError, ValueError):
            pass
        for marker in card.select('meta[itemprop="url"], link[itemprop="url"]'):
            parent = marker.find_parent(
                lambda tag: "AnswerItem" in tag.get("class", ()) or tag.get("itemtype", "").endswith("/Answer")
            )
            if parent is not card:
                continue
            url = marker.get("content") or marker.get("href")
            if url:
                ids.add(wanted[1] if zhihu_answer_ids(urljoin(final, url)) == wanted else None)
        if ids == {wanted[1]}:
            for nested in card.select('.AnswerItem, [itemtype$="/Answer"]'):
                nested.decompose()
            return card.select_one(".RichContent-inner .RichText") or card.select_one(".RichContent-inner")
    return None


def read_public_link(snapshot):
    from baoyan.modules.official_notices.reader import direct_read, download
    from baoyan.web_sources import WebError
    from .public_article_body import download_public_article, parse_public_article

    try:
        if snapshot.kind == "official":
            page = direct_read(snapshot.url, DEFAULT_DOMAINS, attachments=False)
            return with_public_body(snapshot, page["title"], page["text"], upstream_truncated=page["text_truncated"])
        if snapshot.kind == "zhihu":
            final_url, mime, content = download(snapshot.url, PLATFORMS["zhihu"])
            if "html" not in mime:
                return snapshot
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(content, "html.parser")
            body = zhihu_body(soup, snapshot.url, final_url)
            if body is None:
                return snapshot
            heading = soup.select_one("h1")
            return with_public_body(snapshot, heading.get_text(" ", strip=True) if heading else "",
                                    body.get_text(" ", strip=True))
        if snapshot.kind != "wechat":
            return snapshot
        domains = PLATFORMS[snapshot.kind]
        document = download_public_article(snapshot.kind, snapshot.url)
        final_url, mime, html = document
        if "html" not in mime.lower():
            return snapshot
        article = parse_public_article(snapshot.kind, snapshot.url, final_url, html, mime)
        if not article:
            from baoyan.modules.information_search.browser import render_public_article
            rendered = asyncio.run(render_public_article(snapshot.url, domains, document))
            article = parse_public_article(snapshot.kind, snapshot.url, final_url, rendered)
        return with_public_body(snapshot, *article) if article else snapshot
    except (WebError, ValueError):
        return snapshot


def same_browser_article(snapshot, reported_url):
    reported = link_data(LinkInput(url=reported_url))
    if snapshot.kind != reported.kind:
        return False
    original = link_data(LinkInput(url=snapshot.url))
    return original.key.startswith(snapshot.kind + ":") and original.key == reported.key


def check_folder(db, owner, folder):
    if (
        folder
        and not db.execute(
            "SELECT 1 FROM library_folders WHERE owner=? AND id=?", (owner, str(folder))
        ).fetchone()
    ):
        raise HTTPException(404, detail={"code": "LIBRARY_FOLDER_NOT_FOUND"})


def check_message(message_path, owner, identifier):
    from baoyan.modules.message_sources.inbox import allowed, database

    if not message_path or not 0 < identifier < 2**63:
        raise HTTPException(404, detail={"code": "MESSAGE_NOT_FOUND"})
    with database(message_path) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT source FROM alerts WHERE owner=? AND id=?", (owner, identifier)
        ).fetchone()
        if not row or row["source"] not in allowed(owner, db=db):
            raise HTTPException(404, detail={"code": "MESSAGE_NOT_FOUND"})


def add_routes(router, store, owner_dependency, message_path, tasks, xhs_link_reader):
    @router.post("/message-bookmarks/{identifier}", response_model=Item)
    def bookmark_message(identifier: int, owner: str = Depends(owner_dependency)):
        check_message(message_path, owner, identifier)
        snapshot = freeze(
            dict(
                kind="message",
                key="message:" + str(identifier),
                title="工作台消息",
                url="",
                origin_path=f"/research/messages?alert={identifier}#source-message",
                fetched_at=now(),
                text="",
                warnings=["打开来源时重新核验消息权限"],
            )
        )
        try:
            return store.capture(owner, snapshot)
        except Conflict as error:
            raise HTTPException(409, detail={"code": str(error)}) from None

    @router.get("/folders")
    def folders(owner: str = Depends(owner_dependency)) -> list[dict[str, str]]:
        with store.db() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,name FROM library_folders WHERE owner=? ORDER BY name",
                    (owner,),
                )
            ]

    @router.post("/folders")
    def create_folder(
        payload: FolderName, owner: str = Depends(owner_dependency)
    ) -> dict[str, str]:
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT OR IGNORE INTO library_folders VALUES(?,?,?)",
                (str(uuid4()), owner, payload.name),
            )
            return dict(
                db.execute(
                    "SELECT id,name FROM library_folders WHERE owner=? AND name=?",
                    (owner, payload.name),
                ).fetchone()
            )

    @router.post("/move", status_code=204)
    def move(payload: Move, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            check_folder(db, owner, payload.folder_id)
            for identifier in set(map(str, payload.ids)):
                if not db.execute(
                    "SELECT 1 FROM information_items WHERE id=? AND owner=? AND active=1",
                    (identifier, owner),
                ).fetchone():
                    raise HTTPException(
                        409, detail={"code": "LIBRARY_SELECTION_CHANGED"}
                    )
                if payload.folder_id:
                    db.execute(
                        "INSERT OR REPLACE INTO library_placements VALUES(?,?)",
                        (identifier, str(payload.folder_id)),
                    )
                else:
                    db.execute(
                        "DELETE FROM library_placements WHERE item_id=?", (identifier,)
                    )

    @router.get("/saved-link", response_model=Entry | None)
    def saved_link(
        url: str = Query(min_length=1, max_length=2048),
        owner: str = Depends(owner_dependency),
    ):
        item = store.by_key(owner, link_data(LinkInput(url=url)).key)
        return Entry(**item.model_dump(exclude={"snapshot"})) if item else None

    reads = {}
    reads_lock = Lock()

    def fetch_body(owner, source):
        if source.kind != "xhs":
            return read_public_link(source)
        from .service import owned_note_snapshot
        saved = owned_note_snapshot(tasks, owner, source.key)
        if saved:
            return saved
        from .xhs_link_body import read_public_xhs
        body = read_public_xhs(source.url)
        return with_xhs_read(source, body)

    def shared_fetch(owner, source):
        key = (owner, source.url)
        with reads_lock:
            pending = reads.get(key)
            if pending is None:
                reads[key] = future = Future()
        if pending is not None:
            return pending.result()
        try:
            fetched = fetch_body(owner, source)
            future.set_result(fetched)
            return fetched
        except BaseException as error:
            future.set_exception(error)
            raise
        finally:
            with reads_lock:
                del reads[key]

    @router.post("/links", response_model=Item)
    async def save_link(payload: LinkInput, request: Request, owner: str = Depends(owner_dependency)):
        try:
            source = link_data(payload)
            existing = store.by_key(owner, source.key)
            expected_revision = None
            if not payload.text and not (existing and existing.snapshot.text):
                expected_revision = existing.revision if existing else 0
                from .xhs_link_body import can_collect_link

                if source.kind == "xhs" and xhs_link_reader is not None and can_collect_link(source.url):
                    from .service import owned_note_snapshot

                    saved = await asyncio.to_thread(owned_note_snapshot, tasks, owner, source.key)
                    if saved:
                        source = saved
                    else:
                        from ...information_search.xhs import XhsSearchUnavailable
                        try:
                            body = await xhs_link_reader(owner, source.url, disconnected=request.is_disconnected)
                        except XhsSearchUnavailable as error:
                            title = getattr(error, 'verified_title', '')
                            if title and error.code != 'NOTE_ID_MISMATCH':
                                source = with_xhs_read(source, (title, ''))
                            # Preserve the supplied link before reporting why original reading failed.
                            item = store.capture(owner, source, folder=payload.folder_id if "folder_id" in payload.model_fields_set else UNSPECIFIED_FOLDER, fill_missing=True, expected_revision=expected_revision)
                            if error.code == "XHS_WORKER_BUSY":
                                return item
                            raise HTTPException(409, detail={"code": error.code, "saved_item_id": str(item.id)}) from None
                        source = with_xhs_read(source, body)
                else:
                    source = await asyncio.to_thread(shared_fetch, owner, source)
            destination = payload.folder_id if 'folder_id' in payload.model_fields_set else UNSPECIFIED_FOLDER
            return store.capture(owner, source, folder=destination, fill_missing=not payload.text,
                                 expected_revision=expected_revision)
        except Conflict as error:
            raise HTTPException(409, detail={"code": str(error)}) from None

    @router.patch("/items/{identifier}/body", response_model=Item)
    def complete_body(
        identifier: UUID, payload: Body, owner: str = Depends(owner_dependency)
    ):
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT snapshot,revision,active FROM information_items WHERE owner=? AND id=?",
                (owner, str(identifier)),
            ).fetchone()
            if not row:
                raise HTTPException(404, detail={"code": "LIBRARY_ITEM_NOT_FOUND"})
            snapshot = Snapshot.model_validate_json(row["snapshot"])
            if snapshot.kind == "message":
                raise HTTPException(409, detail={"code": "LIBRARY_PRIVATE_REFERENCE"})
            if snapshot.text or row["revision"] != payload.expected_revision:
                raise HTTPException(409, detail={"code": "LIBRARY_REVISION_CONFLICT"})
            data = snapshot.model_dump(exclude={"sha256"})
            if payload.browser_source is not None:
                # A browser import is private evidence. Keep it distinct from a server-verified public page.
                if not row["active"] or snapshot.kind not in {"wechat", "xhs"}:
                    raise HTTPException(409, detail={"code": "LIBRARY_REVISION_CONFLICT"})
                if not same_browser_article(snapshot, payload.browser_source):
                    raise HTTPException(409, detail={"code": "LIBRARY_SOURCE_MISMATCH"})
            data.update(text=payload.text, text_truncated=payload.truncated,
                        warnings=["个人浏览器读取的正文"] if payload.browser_source else ["用户补充的正文"])
            db.execute(
                "UPDATE information_items SET snapshot=?,search_text=search_text||char(10)||?,"
                "revision=revision+1,updated_at=? WHERE owner=? AND id=?",
                (
                    freeze(data).model_dump_json(),
                    payload.text.casefold(),
                    now(),
                    owner,
                    str(identifier),
                ),
            )
        return store.get(owner, identifier)

    @router.post("/folders/{folder}/notes/{record}", status_code=204)
    def save_note(folder: UUID, record: UUID, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            check_folder(db, owner, folder)
            if not db.execute(
                "SELECT 1 FROM information_summaries WHERE owner=? AND id=? AND status='succeeded'",
                (owner, str(record)),
            ).fetchone():
                raise HTTPException(404, detail={"code": "LIBRARY_SUMMARY_NOT_FOUND"})
            db.execute(
                "INSERT OR IGNORE INTO library_folder_notes VALUES(?,?,?)",
                (owner, str(folder), str(record)),
            )

    @router.get("/folders/{folder}/notes", response_model=list[Summary])
    def notes(folder: UUID, owner: str = Depends(owner_dependency)):
        with store.db() as db:
            check_folder(db, owner, folder)
            rows = db.execute(
                "SELECT s.body FROM information_summaries s JOIN library_folder_notes n "
                "ON s.id=n.summary_id AND s.owner=n.owner WHERE n.owner=? AND n.folder_id=? "
                "ORDER BY n.rowid DESC",
                (owner, str(folder)),
            )
            return [Summary.model_validate_json(row[0]) for row in rows]
