"""Personal folders and explicitly saved public links."""

import json
import re
from hashlib import sha256
from urllib.parse import quote, urljoin, urlsplit
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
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
    title: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=40000)
    excerpt: str = Field(default="", max_length=2000)


class Body(Input):
    text: str = Field(min_length=1, max_length=40000)
    expected_revision: int = Field(ge=1)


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


ANSWER_PATH = re.compile(r"/question/([0-9]+)/answer/([0-9]+)/?")


def zhihu_answer_ids(url):
    parsed = urlsplit(url)
    match = ANSWER_PATH.fullmatch(parsed.path)
    if parsed.netloc in {"www.zhihu.com", "zhihu.com"} and match:
        return match.groups()
    return None


def zhihu_body(soup, requested, final):
    wanted = zhihu_answer_ids(requested)
    if not wanted:
        # Column articles have their own body. A question page alone identifies no answer.
        source, target = urlsplit(requested), urlsplit(final)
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

    upstream_truncated = False
    try:
        if snapshot.kind == "official":
            page = direct_read(snapshot.url, DEFAULT_DOMAINS, attachments=False)
            title, text = page["title"], page["text"]
            upstream_truncated = page["text_truncated"]
        else:
            final_url, mime, content = download(snapshot.url, PLATFORMS[snapshot.kind])
            if "html" not in mime:
                return snapshot
            try:
                from bs4 import BeautifulSoup
            except ImportError:
                return snapshot
            soup = BeautifulSoup(content, "html.parser")
            title_selector, body_selector = {
                "wechat": ("#activity-name", "#js_content"),
                "zhihu": ("h1", None),
                "xhs": ("#detail-title", "#detail-desc"),
            }[snapshot.kind]
            body = zhihu_body(soup, snapshot.url, final_url) if snapshot.kind == "zhihu" else soup.select_one(body_selector)
            if body is None:
                return snapshot
            text = body.get_text(" ", strip=True)
            heading = soup.select_one(title_selector)
            title = heading.get_text(" ", strip=True) if heading else ""
        if not text.strip():
            return snapshot
        data = snapshot.model_dump(exclude={"sha256"})
        data.update(
            title=title or snapshot.title,
            text=text[:40000],
            text_truncated=upstream_truncated or len(text) > 40000,
            warnings=[],
        )
        return freeze(data)
    except (WebError, ValueError):
        return snapshot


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


def add_routes(router, store, owner_dependency, message_path):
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

    @router.post("/links", response_model=Item)
    def save_link(payload: LinkInput, owner: str = Depends(owner_dependency)):
        try:
            source = link_data(payload)
            if not payload.text and not store.by_key(owner, source.key):
                source = read_public_link(source)
            destination = payload.folder_id if 'folder_id' in payload.model_fields_set else UNSPECIFIED_FOLDER
            return store.capture(owner, source, folder=destination)
        except Conflict as error:
            raise HTTPException(409, detail={"code": str(error)}) from None

    @router.patch("/items/{identifier}/body", response_model=Item)
    def complete_body(
        identifier: UUID, payload: Body, owner: str = Depends(owner_dependency)
    ):
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT snapshot,revision FROM information_items WHERE owner=? AND id=?",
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
            data.update(text=payload.text, warnings=["用户补充的正文"])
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
