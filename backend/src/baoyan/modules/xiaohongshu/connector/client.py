"""Thin, read-only adapter for xpzouying/xiaohongshu-mcp v2.7.0.

Uses the official MCP SDK for transport and negotiation. No crawling, cookie
extraction, business prompts, posting, or custom MCP implementation lives here.
"""

from __future__ import annotations

import base64
import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
from typing import Any
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ValidationError

from baoyan.modules.xiaohongshu.note_url import note_page_url, usable_token
from .schemas import TOOLS, ReadNoteInput, SearchInput, tool_definitions
from baoyan.paths import PROJECT_ROOT


READ_TOOLS = frozenset({"check_login_status", "search_feeds", "get_feed_detail"})
NOTE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")


def isolated_demo_owner() -> str | None:
    """Return the assigned owner, an empty string for invalid binding, or None for shared mode."""
    declared = os.environ.get("XHS_RECOVERY_DEMO_MCP_URL")
    if not declared:
        return None
    configured = os.environ.get("XHS_MCP_URL") or os.environ.get(
        "XHS_CONNECTOR_BASE_URL", "http://127.0.0.1:18060",
    ).rstrip("/") + "/mcp"
    loopback = {"127.0.0.1", "::1", "localhost"}
    try:
        demo, actual = urlsplit(declared), urlsplit(configured)
        same_listener = (demo.hostname in loopback and actual.hostname in loopback
                         and demo.port is not None and demo.port == actual.port)
        if declared != configured and not same_listener:
            return None
        if (same_listener and demo.scheme == actual.scheme == "http"
                and 1024 < demo.port != 18060):
            return os.environ.get("XHS_RECOVERY_DEMO_OWNER_ID") or ""
    except ValueError:
        if declared != configured:
            return None
    return ""


# Exact wire strings from the pinned MCP check_login_status handler. These
# diagnostics stay internal, separate from the user-facing error contract.
LOGIN_FAILURE_STAGES = frozenset({
    "login_dom_inspection_failed",
    "login_domestic_document_timeout",
    "login_domestic_dom_timeout",
    "login_domestic_navigation_failed",
    "login_initial_document_timeout",
    "login_initial_dom_timeout",
    "login_initial_navigation_failed",
    "login_qr_hidden",
    "login_qr_source_missing",
    "login_regional_redirect_repeated",
    "login_signal_unstable",
    "login_signals_conflict",
    "login_unexpected_origin",
    "login_browser_start_failed",
    "login_page_open_failed",
})


def _login_failure_stage(result: Any) -> str | None:
    if getattr(result, "is_error", None) is not True or len(result.content) != 1:
        return None
    block = result.content[0]
    if block.type != "text":
        return None
    prefix = "检查登录状态失败: "
    if block.text.startswith(prefix):
        stage = block.text[len(prefix):]
        if stage in LOGIN_FAILURE_STAGES:
            return stage
    return None


class ConnectorError(Exception):
    def __init__(self, code: str, message: str, *, probe_stage: str | None = None):
        self.code = code
        self.message = message
        self.probe_stage = probe_stage
        super().__init__(message)

    def as_result(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message}}


@dataclass(frozen=True)
class NoteAccess:
    note_id: str
    token: str = field(repr=False)


class XiaohongshuClient:
    def __init__(self, url: str = "http://127.0.0.1:18060/mcp", *, token: str | None = None,
                 timeout: float = 180, corroborate_logout: bool = False):
        parsed = urlsplit(url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("MCP URL must not contain credentials, query parameters or fragments")
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("A valid HTTP(S) MCP URL is required")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Remote MCP connections require HTTPS")
        if not 1 <= timeout <= 600:
            raise ValueError("Timeout must be between 1 and 600 seconds")
        self.url, self._token, self.timeout = url, token, timeout
        self.corroborate_logout = corroborate_logout
        self._stack: AsyncExitStack | None = None
        self._session: Any = None
        self._access: dict[str, NoteAccess] = {}
        self._by_id: dict[str, str] = {}

    @classmethod
    def from_env(cls) -> XiaohongshuClient:
        url = os.environ.get("XHS_MCP_URL")
        if not url:
            url = os.environ.get("XHS_CONNECTOR_BASE_URL", "http://127.0.0.1:18060").rstrip("/") + "/mcp"
        token = os.environ.get("XHS_CONNECTOR_TOKEN") or None
        token_file = os.environ.get("XHS_CONNECTOR_TOKEN_FILE")
        if not token_file and urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}:
            state = Path(os.environ.get("XHS_RUNTIME_DIR", str(PROJECT_ROOT / "var/xhs-mcp")))
            token_file = str(state / "auth_token")
        if not token and token_file and Path(token_file).is_file():
            token = Path(token_file).read_text().strip() or None
        return cls(url, token=token, timeout=float(os.environ.get("XHS_TIMEOUT_SECONDS", "180")))

    async def __aenter__(self) -> XiaohongshuClient:
        if self._stack is not None:
            raise RuntimeError("Client is already connected")
        stack = AsyncExitStack()
        self._stack = stack
        try:
            headers = {"Authorization": "Bearer " + self._token} if self._token else {}
            http = await stack.enter_async_context(httpx2.AsyncClient(
                headers=headers, timeout=httpx2.Timeout(self.timeout, connect=10),
                follow_redirects=False, trust_env=False,
            ))
            read, write = await stack.enter_async_context(streamable_http_client(self.url, http_client=http))
            self._session = await stack.enter_async_context(ClientSession(read, write, read_timeout_seconds=self.timeout))
            await self._session.initialize()
            available = await self._session.list_tools()
            if not READ_TOOLS.issubset({tool.name for tool in available.tools}):
                raise ConnectorError("INCOMPATIBLE_SERVER", "MCP服务缺少所需的小红书读取工具。")
            return self
        except BaseException as exc:
            cleanup_error = None
            try:
                await stack.aclose()
            except Exception as close_exc:
                cleanup_error = close_exc
            finally:
                self._stack, self._session = None, None
            if isinstance(exc, ConnectorError):
                raise
            if not isinstance(exc, Exception):
                # An MCP transport task-group failure temporarily cancels its
                # caller, then reports the actual ConnectError during cleanup.
                # Map that internal cancellation only after its scope unwinds;
                # an outstanding caller cancellation must still propagate.
                task = asyncio.current_task()
                internal_cancel = (isinstance(exc, asyncio.CancelledError)
                                   and cleanup_error is not None
                                   and task is not None and task.cancelling() == 0)
                if not internal_cancel:
                    raise
            raise ConnectorError("CONNECTION_FAILED", "无法连接MCP服务；请检查服务地址、访问令牌及运行状态。") from None

    async def __aexit__(self, *args) -> None:
        try:
            if self._stack:
                await self._stack.__aexit__(*args)
        except BaseException as closing:
            original = args[1] if len(args) > 1 else None
            task = asyncio.current_task()
            if isinstance(original, asyncio.CancelledError) and task is not None and task.cancelling():
                raise original
            if not isinstance(closing, Exception):
                raise
            if isinstance(original, ConnectorError):
                raise original from None
            if original is not None and not isinstance(original, asyncio.CancelledError):
                raise original from None
            # SDK task-group failures can surface only during close, hiding the
            # safe call error and leaking an HTTP traceback through the CLI.
            raise ConnectorError("CONNECTION_FAILED", "MCP连接已中断，请检查采集服务后重试。") from None
        finally:
            self._session, self._stack = None, None
            self._access.clear()
            self._by_id.clear()

    def tool_definitions(self) -> list[dict]:
        return tool_definitions()

    async def call_tool(self, name: str, arguments: dict) -> dict:
        if name not in TOOLS:
            return ConnectorError("TOOL_NOT_ALLOWED", "此接入只允许登录检查、搜索和读取笔记。").as_result()
        try:
            args = TOOLS[name][0].model_validate(arguments)
            if name == "xhs_check_login":
                data = await self.check_login()
                # v2.7.3 infers logout from a missing navigation element. For an
                # established session let the requested search confirm a login redirect.
                if self.corroborate_logout and data["status"] == "not_logged_in":
                    data = {"status": "unknown"}
            elif name == "xhs_search":
                data = await self.search(args)
            else:
                data = await self.read_note(args)
            return {"ok": True, "data": data}
        except ValidationError:
            return ConnectorError("INVALID_ARGUMENTS", "工具参数不符合声明的格式或范围。").as_result()
        except ConnectorError as exc:
            return exc.as_result()

    async def _request(self, name: str, arguments: dict) -> Any:
        if name not in READ_TOOLS | {"get_login_qrcode"}:
            raise ConnectorError("TOOL_NOT_ALLOWED", "未开放此工具。")
        if self._session is None:
            raise ConnectorError("NOT_CONNECTED", "请先建立MCP连接。")
        try:
            result = await self._session.call_tool(name, arguments, read_timeout_seconds=self.timeout)
        except Exception:
            # Exceptions may embed headers, source access tokens or note bodies.
            raise ConnectorError("UPSTREAM_FAILURE", "MCP调用失败或超时，请检查采集端状态；未自动重试。") from None
        if getattr(result, "is_error", False):
            # Inspect known signals locally; never forward raw tool text/URLs/tokens.
            text = self._texts(result)
            if "小红书要求安全验证" in text or "重定向到安全验证页" in text:
                raise ConnectorError("VERIFICATION_REQUIRED", "小红书要求采集账号本人完成安全验证，已停止本次采集。")
            if "重定向到登录页" in text or "小红书要求重新登录" in text:
                raise ConnectorError("LOGIN_REQUIRED", "小红书搜索页要求重新登录，请由采集账号本人处理。")
            if "context deadline exceeded" in text or "ERR_TIMED_OUT" in text:
                raise ConnectorError("UPSTREAM_TIMEOUT", "小红书页面等待超时，不能据此认定没有相关笔记。")
            if re.search(r"HTTP\s*429|访问过于频繁|请求过于频繁|触发频率限制", text):
                raise ConnectorError("UPSTREAM_RATE_LIMITED", "小红书提示访问频率限制，已停止本次采集，请稍后再试。")
            if name == "get_feed_detail":
                if re.search(r"(?:该笔记已被删除|该内容因违规已被删除|内容不存在|笔记不存在)", text):
                    raise ConnectorError("NOTE_NOT_FOUND", "平台提示该笔记已删除或不存在。")
                if re.search(r"(?:私密笔记|仅作者可见|因用户设置，你无法查看|因违规无法查看)", text):
                    raise ConnectorError("NOTE_NOT_VISIBLE", "平台提示当前账号不能查看此笔记。")
                if re.search(r"(?:xsec[_ -]?token\s*(?:已)?(?:过期|失效)|分享链接已过期)", text, re.I):
                    raise ConnectorError("NOTE_SHARE_EXPIRED", "平台提示分享访问参数已过期。")
                if "笔记不可访问" in text:
                    raise ConnectorError("NOTE_UNAVAILABLE", "平台暂未提供这篇笔记的正文。")
            stage = _login_failure_stage(result) if name == "check_login_status" else None
            raise ConnectorError("UPSTREAM_ERROR", "小红书工具返回错误，请在采集端检查登录、访问限制或服务状态。",
                                 probe_stage=stage)
        return result

    @staticmethod
    def _texts(result: Any) -> str:
        return "\n".join(block.text for block in result.content if block.type == "text")

    def _json(self, result: Any) -> dict:
        structured = getattr(result, "structured_content", None)
        if isinstance(structured, dict):
            return structured
        try:
            payload = json.loads(self._texts(result))
        except (ValueError, TypeError):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "工具响应不是预期的JSON，不能将其视为搜索无结果。") from None
        if not isinstance(payload, dict):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "工具响应结构与锁定版本不一致。")
        return payload

    async def check_login(self) -> dict:
        text = self._texts(await self._request("check_login_status", {})).strip()
        if text.startswith("✅ 已登录"):
            return {"status": "logged_in"}
        if text.startswith("❌ 未登录"):
            return {"status": "not_logged_in", "next_action": "请操作者运行本地login命令并扫码。"}
        return {"status": "unknown", "next_action": "登录状态返回格式未知，需要检查服务兼容性。"}

    async def search(self, args: SearchInput) -> dict:
        sort = {"relevance": "综合", "latest": "最新", "most_liked": "最多点赞", "most_commented": "最多评论", "most_saved": "最多收藏"}
        note_type = {"all": "不限", "image": "图文", "video": "视频"}
        times = {"all": "不限", "day": "一天内", "week": "一周内", "half_year": "半年内"}
        payload = self._json(await self._request("search_feeds", {
            "keyword": args.keyword,
            "filters": {"sort_by": sort[args.sort_by], "note_type": note_type[args.note_type], "publish_time": times[args.publish_time]},
        }))
        feeds = payload.get("feeds")
        if not isinstance(feeds, list):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "搜索响应缺少笔记列表。")
        notes, seen = [], set()
        skipped = 0
        for feed in feeds:
            if not isinstance(feed, dict) or feed.get("modelType", "note") != "note":
                skipped += 1
                continue
            note_id, token, card = feed.get("id"), feed.get("xsecToken"), feed.get("noteCard")
            if not isinstance(note_id, str) or not NOTE_ID.fullmatch(note_id) or not isinstance(card, dict):
                skipped += 1
                continue
            if note_id in seen:
                continue
            seen.add(note_id)
            ref = None
            if isinstance(token, str) and token:
                ref = self._by_id.get(note_id)
                if ref is None:
                    if len(self._access) >= 1000:
                        raise ConnectorError("REFERENCE_LIMIT", "本次会话已达到笔记引用上限，请开启新任务。")
                    ref = "note_" + secrets.token_hex(12)
                    self._by_id[note_id] = ref
                self._access[ref] = NoteAccess(note_id, token)
            notes.append({"note_ref": ref, "note_id": note_id,
                          "title": self._safe_text(card.get("displayTitle", ""), 500),
                          "source_url": note_page_url(note_id, token if isinstance(token, str) else None),
                          "can_read_detail": ref is not None})
            if len(notes) >= args.limit:
                break
        if feeds and not notes:
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "搜索返回了内容，但没有可识别的笔记；请检查响应格式。")
        return {"notes": notes, "returned_count": len(notes), "upstream_page_items": len(feeds),
                "skipped_non_note_items": skipped,
                "scope": "当前搜索页的有限结果；上游未提供分页，不代表全部匹配内容。",
                "reference_lifetime": "note_ref仅在当前client会话内有效。"}

    async def read_shared_note(self, note_id: str, token: str) -> dict:
        """Read a caller-supplied share in this session using normal ID checks and token redaction."""
        ref = "share_" + secrets.token_hex(12)
        self._access[ref] = NoteAccess(note_id, token)
        try:
            return await self.read_note(ReadNoteInput(note_ref=ref))
        finally:
            self._access.pop(ref, None)

    def is_fresh_note_reference(self, note_ref: str, note_id: str, previous_token: str) -> bool:
        """Check the identity and freshness of a search reference in this client only."""
        access = self._access.get(note_ref)
        return bool(access and access.note_id == note_id and access.token != previous_token)

    async def read_note_to_comment_end(self, note_ref: str) -> dict:
        """Direct Python entry point; requires the patched upstream reader."""
        return await self.read_note(
            ReadNoteInput(note_ref=note_ref, include_comments=True), to_comment_end=True
        )

    async def read_note(self, args: ReadNoteInput, *, to_comment_end: bool = False) -> dict:
        access = self._access.get(args.note_ref)
        if access is None:
            raise ConnectorError("UNKNOWN_NOTE_REFERENCE", "请先在本次会话搜索并使用返回的note_ref。")
        payload = self._json(await self._request("get_feed_detail", {
            "feed_id": access.note_id, "xsec_token": access.token,
            "load_all_comments": to_comment_end,
            **({"limit": -1, "click_more_replies": True, "reply_limit": -1}
               if to_comment_end else {}),
        }))
        data = payload.get("data")
        note = data.get("note") if isinstance(data, dict) else None
        if not isinstance(note, dict) or not isinstance(note.get("desc"), str):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "笔记详情结构与锁定版本不一致。")
        if note.get("noteId") != access.note_id:
            raise ConnectorError("NOTE_ID_MISMATCH", "返回的笔记身份与请求不一致。")
        images = []
        image_list = note.get("imageList")
        if image_list is None:
            image_list = []
        if not isinstance(image_list, list):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "笔记图片列表格式异常。")
        for entry in image_list:
            if isinstance(entry, dict):
                url = self._media_url(entry.get("urlDefault") or entry.get("urlPre"))
                if url:
                    images.append(url)
        fresh = note.get("xsecToken")
        page_token = usable_token(fresh, access.token)
        secrets_in_text = tuple(item for item in (fresh, access.token) if isinstance(item, str) and item)
        text = self._safe_text(note["desc"], 16000, extra=secrets_in_text)
        result = {"note_ref": args.note_ref, "note_id": access.note_id,
                  "source_url": note_page_url(access.note_id, page_token),
                  "title": self._safe_text(note.get("title", ""), 500, extra=secrets_in_text), "text": text,
                  "text_truncated": len(note["desc"]) > 16000,
                  "image_urls": images[:20], "images_read": False,
                  "upstream_time": note.get("time"), "comments_requested": args.include_comments}
        if args.include_comments:
            comments = data.get("comments")
            if to_comment_end and (data.get("commentEndReached") is not True or
                                   not isinstance(comments, dict) or comments.get("hasMore") is not False):
                raise ConnectorError("COMMENTS_END_UNCONFIRMED", "上游未确认已读到评论区末尾。")
            if comments is None:
                comments = {}
            if not isinstance(comments, dict):
                raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "笔记评论格式异常。")
            items = comments.get("list")
            if items is None:
                items = []
            if not isinstance(items, list):
                raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "笔记评论列表格式异常。")
            if to_comment_end:
                def parse_comment(item: dict) -> dict:
                    if not isinstance(item, dict) or not isinstance(item.get("content"), str):
                        raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "评论结构异常。")
                    replies = item.get("subComments")
                    if replies is None:
                        replies = []
                    if not isinstance(replies, list):
                        raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "回复列表结构异常。")
                    expected = item.get("subCommentCount")
                    return {
                        "text": self._safe_text(item["content"], len(item["content"])),
                        "replies": [parse_comment(reply) for reply in replies],
                        "replies_complete": (
                            isinstance(expected, (str, int)) and str(expected).isascii()
                            and str(expected).isdigit() and int(expected) == len(replies)
                        ),
                    }

                result["comments"] = [parse_comment(item) for item in items]
                result["comments_scope"] = "已确认读到一级评论区末尾；回复覆盖情况见 replies_complete。"
                return result
            selected = []
            limit = min(args.comment_limit, 10)
            for item in items:
                if len(selected) >= limit:
                    break
                if not isinstance(item, dict):
                    continue
                content = item.get("content", "")
                selected.append({"text": self._safe_text(content, len(content)) if isinstance(content, str) else ""})
                replies = item.get("subComments") or []
                if not isinstance(replies, list):
                    raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "回复列表格式异常。")
                for reply in replies:
                    if len(selected) >= limit:
                        break
                    if not isinstance(reply, dict):
                        continue
                    text = reply.get("content", "")
                    selected.append({
                        "text": self._safe_text(text, len(text)) if isinstance(text, str) else "",
                        "parent_context": self._safe_text(content, len(content)) if isinstance(content, str) else "",
                    })
            result["comments"] = selected
            result["comments_read_count"] = len(selected)
            result["comments_scope"] = "初始响应顺序的有限评论，每帖最多10条，楼中楼计入上限；未滚动加载。"
        return result

    def _safe_text(self, value: Any, limit: int, extra: tuple[str, ...] = ()) -> str:
        text = value if isinstance(value, str) else ""
        for access in self._access.values():
            text = text.replace(access.token, "[redacted]")
        for secret in extra:
            if secret:
                text = text.replace(secret, "[redacted]")
        if self._token:
            text = text.replace(self._token, "[redacted]")
        return text[:limit]

    def _media_url(self, value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                 if k.lower() not in {"xsec_token", "access_token", "auth_token"}]
        return self._safe_text(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), "")), 3000)

    async def _login_qr(self) -> tuple[bytes | None, str]:
        result = await self._request("get_login_qrcode", {})
        images = [block for block in result.content if block.type == "image" and block.mime_type == "image/png"]
        if not images:
            if "已处于登录状态" in self._texts(result):
                return None, ""
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "未取得可用的登录二维码。")
        if len(images[0].data) > 750_000:
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "登录二维码图片过大。")
        try:
            binary = base64.b64decode(images[0].data, validate=True)
        except ValueError:
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "登录二维码格式无效。") from None
        if not binary.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ConnectorError("INVALID_UPSTREAM_RESPONSE", "登录二维码不是PNG图片。")
        return binary, self._texts(result)

    async def login_qr_image(self) -> bytes | None:
        """Operator-only image access does not depend on the collector's timezone."""
        image, _ = await self._login_qr()
        return image

    async def local_login_qr_challenge(self) -> tuple[bytes | None, int | None]:
        """The personal collector is a local child process with the same timezone."""
        image, text = await self._login_qr()
        if image is None:
            return None, 0
        match = re.search(r"请用小红书 App 在 (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) 前扫码登录", text)
        if match:
            try:
                return image, int(datetime.strptime(match[1], "%Y-%m-%d %H:%M:%S").timestamp())
            except (ValueError, OverflowError, OSError):
                pass
        # Older MCP builds may return a PNG without a deadline.
        return image, None

    async def login_qr(self, output: Path) -> dict:
        """Operator-only helper. Never included in model tool definitions."""
        binary = await self.login_qr_image()
        if binary is None:
            return {"status": "logged_in"}
        output.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            if os.name != "nt":
                os.fchmod(handle.fileno(), 0o600)
            handle.write(binary)
        return {"status": "awaiting_scan", "qr_path": str(output), "message": "请用小红书App扫描本机二维码；上游会话约4分钟后失效。"}
