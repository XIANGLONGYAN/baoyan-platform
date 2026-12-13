"""Offline connector checks using upstream-shaped fixtures, never real notes."""

import base64
import asyncio
import json
from urllib.parse import urlsplit

import httpx2
from mcp.types import CallToolResult, ImageContent, TextContent
import pytest
from private_file_checks import assert_private_file

from baoyan.modules.xiaohongshu.connector import client as client_module
from baoyan.modules.xiaohongshu.connector.client import ConnectorError, XiaohongshuClient
from baoyan.modules.xiaohongshu.note_url import note_page_url


NOTE_ID = "synthetic_note_1"
SOURCE_TOKEN = "synthetic-source-access-token"
AUTH_TOKEN = "synthetic-server-auth-token"


def without_note_links(value):
    if isinstance(value, dict):
        return {key: without_note_links(item) for key, item in value.items() if key != "source_url"}
    if isinstance(value, list):
        return [without_note_links(item) for item in value]
    return value


@pytest.mark.parametrize("body_error", [None, ConnectorError("UPSTREAM_FAILURE", "safe failure")])
async def test_transport_close_failure_stays_safe_and_preserves_domain_error(body_error):
    class BrokenStack:
        async def __aexit__(self, *_args):
            raise ExceptionGroup("private transport trace", [RuntimeError(AUTH_TOKEN)])

    client = XiaohongshuClient(token=AUTH_TOKEN)
    client._stack = BrokenStack()
    client._session = object()
    with pytest.raises(ConnectorError) as caught:
        await client.__aexit__(type(body_error), body_error, None)
    assert caught.value.code == (body_error.code if body_error else "CONNECTION_FAILED")
    assert AUTH_TOKEN not in str(caught.value)
    assert client._stack is None and client._session is None


async def test_external_cancellation_wins_over_transport_close_failure():
    class BrokenStack:
        async def __aexit__(self, *_args):
            raise ExceptionGroup("transport", [RuntimeError("failed close")])

    client = XiaohongshuClient()
    client._stack = BrokenStack()
    ready = asyncio.Event()

    async def cancelled():
        try:
            ready.set()
            await asyncio.Event().wait()
        except asyncio.CancelledError as original:
            await client.__aexit__(type(original), original, None)

    task = asyncio.create_task(cancelled())
    await ready.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert client._stack is None


def text_result(text, *, error=False):
    return CallToolResult(content=[TextContent(text=text)], is_error=error)


def json_result(payload):
    return text_result(json.dumps(payload, ensure_ascii=False))


def feed(note_id=NOTE_ID, *, token=SOURCE_TOKEN):
    return {
        "id": note_id, "xsecToken": token, "modelType": "note", "index": 0,
        "noteCard": {
            "type": "normal", "displayTitle": "合成测试标题",
            "user": {"userId": "synthetic_user", "nickname": "测试作者"},
            "interactInfo": {"likedCount": "10"},
            "cover": {"urlDefault": "https://images.example.test/cover.png"},
        },
    }


def detail(note_id=NOTE_ID):
    return {
        "feed_id": note_id,
        "data": {
            "note": {
                "noteId": note_id, "xsecToken": SOURCE_TOKEN,
                "title": "合成测试标题", "desc": "合成测试正文",
                "time": 0, "type": "normal",
                "imageList": [{"urlDefault": "https://images.example.test/page.png", "width": 100, "height": 200}],
            },
            "comments": {
                "list": [{"id": str(i), "content": f"合成评论{i}", "subComments": []} for i in range(25)],
                "cursor": "synthetic_cursor", "hasMore": True,
            },
        },
    }


class FakeSession:
    def __init__(self, *results):
        self.results = iter(results)
        self.calls = []

    async def call_tool(self, name, arguments, **kwargs):
        self.calls.append((name, arguments, kwargs))
        result = next(self.results)
        if isinstance(result, Exception):
            raise result
        return result


def connected(*results):
    client = XiaohongshuClient(token=AUTH_TOKEN)
    client._session = FakeSession(*results)
    return client


async def search_ref(client):
    response = await client.call_tool("xhs_search", {"keyword": "合成测试"})
    assert response["ok"], response
    return response["data"]["notes"][0]["note_ref"]


@pytest.mark.parametrize("text,status", [
    ("✅ 已登录\n用户名: 测试\n\n你可以使用其他功能了。", "logged_in"),
    ("❌ 未登录\n\n请使用 get_login_qrcode 工具获取二维码进行登录。", "not_logged_in"),
    ("upstream changed format", "unknown"),
])
async def test_login_is_normalized_without_exposing_upstream_text(text, status):
    client = connected(text_result(text))
    result = await client.call_tool("xhs_check_login", {})
    assert result["ok"] is True
    assert result["data"]["status"] == status
    assert client._session.calls[0][0:2] == ("check_login_status", {})


async def test_search_maps_filters_deduplicates_and_hides_access_tokens():
    first = feed()
    first["noteCard"]["displayTitle"] += f" {SOURCE_TOKEN} {AUTH_TOKEN}"
    client = connected(json_result({"feeds": [first, first, {"modelType": "hot_query"}, feed("second", token="")], "count": 4}))
    result = await client.call_tool("xhs_search", {
        "keyword": "新闻传播", "sort_by": "latest", "note_type": "image", "publish_time": "week", "limit": 20,
    })
    assert result["ok"] is True
    data = result["data"]
    assert data["returned_count"] == 2
    assert data["upstream_page_items"] == 4
    assert data["skipped_non_note_items"] == 1
    assert data["notes"][0]["note_ref"].startswith("note_")
    assert data["notes"][0]["can_read_detail"] is True
    assert data["notes"][1]["note_ref"] is None
    assert data["notes"][1]["can_read_detail"] is False
    assert data["notes"][0]["source_url"] == note_page_url(NOTE_ID, SOURCE_TOKEN)
    assert SOURCE_TOKEN not in data["notes"][0]["title"]
    assert SOURCE_TOKEN not in json.dumps(without_note_links(result))
    assert AUTH_TOKEN not in json.dumps(result)
    assert client._session.calls[0][0:2] == ("search_feeds", {
        "keyword": "新闻传播", "filters": {"sort_by": "最新", "note_type": "图文", "publish_time": "一周内"},
    })


async def test_search_limit_only_caps_returned_results_not_upstream_pagination():
    client = connected(json_result({"feeds": [feed(str(i)) for i in range(6)], "count": 6}))
    result = await client.call_tool("xhs_search", {"keyword": "测试", "limit": 2})
    assert result["data"]["returned_count"] == 2
    assert result["data"]["upstream_page_items"] == 6
    assert "分页" in result["data"]["scope"]
    assert "limit" not in client._session.calls[0][1]


async def test_empty_valid_search_and_structured_response_are_supported():
    client = connected(CallToolResult(content=[], structured_content={"feeds": [], "count": 0}))
    result = await client.call_tool("xhs_search", {"keyword": "测试"})
    assert result["ok"] is True
    assert result["data"]["notes"] == []


@pytest.mark.parametrize("response", [
    text_result("❌ 未登录"), text_result("not json"), text_result("[]"),
    json_result({}), json_result({"feeds": None}), json_result({"feeds": "wrong"}),
    json_result({"feeds": [{}]}), json_result({"feeds": [{"modelType": "note", "id": "../invalid", "noteCard": {}}]}),
])
async def test_bad_search_response_is_an_error_instead_of_empty_success(response):
    result = await connected(response).call_tool("xhs_search", {"keyword": "测试"})
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_UPSTREAM_RESPONSE"


@pytest.mark.parametrize("response,code", [
    (text_result(f"failed with {SOURCE_TOKEN} {AUTH_TOKEN}", error=True), "UPSTREAM_ERROR"),
    (RuntimeError(f"headers: {AUTH_TOKEN}; body {SOURCE_TOKEN}"), "UPSTREAM_FAILURE"),
])
async def test_upstream_errors_never_expose_source_or_auth_secrets(response, code):
    result = await connected(response).call_tool("xhs_check_login", {})
    assert result["ok"] is False
    assert result["error"]["code"] == code
    assert SOURCE_TOKEN not in json.dumps(result)
    assert AUTH_TOKEN not in json.dumps(result)


async def test_read_restores_token_and_exposes_text_and_image_links_without_ocr_claim():
    payload = detail()
    payload["data"]["note"]["desc"] += f" {SOURCE_TOKEN} {AUTH_TOKEN}"
    payload["data"]["note"]["imageList"] += [
        {"urlDefault": f"https://images.example.test/signed.png?width=100&xsec_token={SOURCE_TOKEN}#private"},
        {"urlDefault": "file:///tmp/private.png"},
        {"urlDefault": "https://user:password@images.example.test/private.png"},
    ]
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {"note_ref": ref})
    assert result["ok"] is True
    data = result["data"]
    assert data["images_read"] is False
    assert data["image_urls"] == ["https://images.example.test/page.png", "https://images.example.test/signed.png?width=100"]
    assert data["comments_requested"] is False
    assert "comments" not in data
    assert data["note_id"] == NOTE_ID
    assert data["source_url"] == note_page_url(NOTE_ID, SOURCE_TOKEN)
    assert SOURCE_TOKEN not in data["text"]
    assert SOURCE_TOKEN not in "".join(data["image_urls"])
    assert SOURCE_TOKEN not in json.dumps(without_note_links(result))
    assert AUTH_TOKEN not in json.dumps(result)
    assert client._session.calls[1][0:2] == ("get_feed_detail", {
        "feed_id": NOTE_ID, "xsec_token": SOURCE_TOKEN, "load_all_comments": False,
    })


async def test_repeated_search_updates_access_token_for_existing_reference():
    client = connected(
        json_result({"feeds": [feed()], "count": 1}),
        json_result({"feeds": [feed(token="updated-token")], "count": 1}), json_result(detail()),
    )
    ref = await search_ref(client)
    assert await search_ref(client) == ref
    await client.call_tool("xhs_read_note", {"note_ref": ref})
    assert client._session.calls[-1][1]["xsec_token"] == "updated-token"


async def test_note_reference_is_client_scoped_and_removed_on_exit():
    client = connected(json_result({"feeds": [feed()], "count": 1}))
    ref = await search_ref(client)
    other = connected()
    result = await other.call_tool("xhs_read_note", {"note_ref": ref})
    assert result["error"]["code"] == "UNKNOWN_NOTE_REFERENCE"
    assert other._session.calls == []
    await client.__aexit__(None, None, None)
    assert client._access == client._by_id == {}
    assert client._session is None
    result = await client.call_tool("xhs_read_note", {"note_ref": ref})
    assert result["error"]["code"] == "UNKNOWN_NOTE_REFERENCE"


async def test_comments_are_opt_in_and_limited_without_requesting_scroll():
    payload = detail()
    payload["data"]["comments"]["list"][0]["content"] += SOURCE_TOKEN
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {"note_ref": ref, "include_comments": True, "comment_limit": 3})
    assert len(result["data"]["comments"]) == 3
    assert "有限评论" in result["data"]["comments_scope"]
    assert client._session.calls[-1][1]["load_all_comments"] is False
    assert result["data"]["source_url"] == note_page_url(NOTE_ID, SOURCE_TOKEN)
    assert SOURCE_TOKEN not in json.dumps(without_note_links(result))


async def test_expanded_comments_keep_more_than_twenty_and_report_partial_replies():
    payload = detail()
    payload["data"]["commentEndReached"] = True
    payload["data"]["comments"] = {
        "hasMore": False,
        "list": [{"content": "comment", "subCommentCount": "2",
                  "subComments": [{"content": "reply", "subCommentCount": "0"}]}] * 27,
    }
    client = connected(json_result({"feeds": [feed()]}), json_result(payload))
    result = await client.read_note_to_comment_end(await search_ref(client))
    assert len(result["comments"]) == 27
    assert result["comments"][0]["replies"] == [
        {"text": "reply", "replies": [], "replies_complete": True},
    ]
    assert result["comments"][0]["replies_complete"] is False
    assert client._session.calls[-1][1] == {
        "feed_id": NOTE_ID, "xsec_token": SOURCE_TOKEN, "load_all_comments": True,
        "limit": -1, "click_more_replies": True, "reply_limit": -1,
    }


@pytest.mark.parametrize("marker,has_more", [(False, False), (True, True)])
async def test_expanded_comments_require_confirmed_end(marker, has_more):
    payload = detail()
    payload["data"]["commentEndReached"] = marker
    payload["data"]["comments"]["hasMore"] = has_more
    client = connected(json_result({"feeds": [feed()]}), json_result(payload))
    with pytest.raises(ConnectorError) as exc:
        await client.read_note_to_comment_end(await search_ref(client))
    assert exc.value.code == "COMMENTS_END_UNCONFIRMED"


async def test_text_and_images_are_bounded():
    payload = detail()
    payload["data"]["note"]["desc"] = "字" * 16_001
    payload["data"]["note"]["imageList"] *= 25
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {"note_ref": ref})
    assert len(result["data"]["text"]) == 16_000
    assert result["data"]["text_truncated"] is True
    assert len(result["data"]["image_urls"]) == 20


@pytest.mark.parametrize("payload,code", [
    ({}, "INVALID_UPSTREAM_RESPONSE"),
    ({"data": {"note": {"noteId": NOTE_ID}}}, "INVALID_UPSTREAM_RESPONSE"),
    ({"data": {"note": {"noteId": "other", "desc": "wrong note"}}}, "NOTE_ID_MISMATCH"),
])
async def test_bad_detail_identity_and_missing_body_are_errors(payload, code):
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {"note_ref": ref})
    assert result["error"]["code"] == code


@pytest.mark.parametrize("field,bad_value", [("imageList", 42), ("imageList", {}), ("comments", {"list": 42})])
async def test_malformed_detail_collections_return_typed_error(field, bad_value):
    payload = detail()
    if field == "comments":
        payload["data"][field] = bad_value
    else:
        payload["data"]["note"][field] = bad_value
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {"note_ref": ref, "include_comments": True})
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_UPSTREAM_RESPONSE"


@pytest.mark.parametrize("name", ["publish_content", "post_comment_to_feed", "like_feed", "delete_cookies", "get_login_qrcode", "arbitrary_tool"])
async def test_write_and_operator_only_tools_are_not_model_callable(name):
    client = connected()
    result = await client.call_tool(name, {})
    assert result["error"]["code"] == "TOOL_NOT_ALLOWED"
    assert client._session.calls == []
    assert {item["function"]["name"] for item in client.tool_definitions()} == {"xhs_check_login", "xhs_search", "xhs_read_note"}
    with pytest.raises(ConnectorError) as error:
        await client._request("publish_content", {})
    assert error.value.code == "TOOL_NOT_ALLOWED"


@pytest.mark.parametrize("name,args", [
    ("xhs_search", {"keyword": ""}), ("xhs_search", {"keyword": "字" * 201}),
    ("xhs_search", {"keyword": "测试", "limit": 0}), ("xhs_search", {"keyword": "测试", "limit": 21}),
    ("xhs_search", {"keyword": "测试", "limit": True}), ("xhs_search", {"keyword": "测试", "limit": "2"}),
    ("xhs_search", {"keyword": "测试", "sort_by": "invalid"}),
    ("xhs_search", {"keyword": "测试", "xsec_token": "secret"}),
    ("xhs_read_note", {"note_ref": "r", "include_comments": "true"}),
    ("xhs_read_note", {"note_ref": "r", "comment_limit": 21}),
    ("xhs_read_note", {"note_ref": "r", "comment_limit": 0}),
    ("xhs_check_login", {"unknown": True}),
])
async def test_invalid_tool_arguments_fail_before_upstream_call(name, args):
    client = connected()
    result = await client.call_tool(name, args)
    assert result["error"]["code"] == "INVALID_ARGUMENTS"
    assert client._session.calls == []


@pytest.mark.parametrize("url", ["file:///tmp/mcp", "http://example.test/mcp", "https://user:password@example.test/mcp", "https://example.test/mcp?token=secret", "https://example.test/mcp#fragment"])
def test_endpoint_constraints(url):
    with pytest.raises(ValueError):
        XiaohongshuClient(url)


async def test_login_qr_is_operator_only_and_saved_privately(tmp_path):
    binary = b"\x89PNG\r\n\x1a\nsynthetic-image-data"
    client = connected(CallToolResult(content=[
        TextContent(text="扫码登录"), ImageContent(data=base64.b64encode(binary).decode(), mime_type="image/png"),
    ]))
    output = tmp_path / "operator" / "login.png"
    result = await client.login_qr(output)
    assert result["status"] == "awaiting_scan"
    assert output.read_bytes() == binary
    assert_private_file(output)
    assert client._session.calls[0][0] == "get_login_qrcode"
    assert "synthetic-image-data" not in json.dumps(result)


async def test_login_qr_already_logged_in_does_not_create_file(tmp_path):
    output = tmp_path / "login.png"
    result = await connected(text_result("你当前已处于登录状态")).login_qr(output)
    assert result == {"status": "logged_in"}
    assert not output.exists()


@pytest.mark.parametrize("content", [
    [TextContent(text="unknown")],
    [ImageContent(data="not base64", mime_type="image/png")],
    [ImageContent(data=base64.b64encode(b"not png").decode(), mime_type="image/png")],
])
async def test_invalid_qr_is_not_written(content, tmp_path):
    output = tmp_path / "login.png"
    with pytest.raises(ConnectorError) as error:
        await connected(CallToolResult(content=content)).login_qr(output)
    assert error.value.code == "INVALID_UPSTREAM_RESPONSE"
    assert not output.exists()


async def test_actual_mcp_sdk_handshake_and_tool_roundtrip_with_inprocess_http(monkeypatch):
    """Official MCP client+server exercise HTTP framing without sockets/network."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("synthetic-xhs-upstream")
    invoked = []

    @server.tool()
    def check_login_status() -> CallToolResult:
        invoked.append("check_login_status")
        return text_result("✅ 已登录\n用户名: 测试")

    @server.tool()
    def search_feeds(keyword: str, filters: dict) -> CallToolResult:
        invoked.append("search_feeds")
        return json_result({"feeds": [feed()], "count": 1})

    @server.tool()
    def get_feed_detail(feed_id: str, xsec_token: str, load_all_comments: bool) -> CallToolResult:
        assert feed_id == NOTE_ID
        assert xsec_token == SOURCE_TOKEN
        assert load_all_comments is False
        invoked.append("get_feed_detail")
        return json_result(detail())

    app = server.streamable_http_app(stateless_http=True, json_response=True)
    requests = []

    async def record_request(request):
        requests.append({"auth": request.headers.get("authorization"), "body": json.loads(request.content)})

    real_client = httpx2.AsyncClient

    def client_factory(**kwargs):
        return real_client(transport=httpx2.ASGITransport(app=app), event_hooks={"request": [record_request]}, **kwargs)

    monkeypatch.setattr(client_module.httpx2, "AsyncClient", client_factory)
    client = XiaohongshuClient("http://127.0.0.1:18060/mcp", token=AUTH_TOKEN)
    async with app.router.lifespan_context(app):
        async with client:
            assert (await client.call_tool("xhs_check_login", {}))["data"]["status"] == "logged_in"
            ref = await search_ref(client)
            result = await client.call_tool("xhs_read_note", {"note_ref": ref})
            assert result["data"]["text"] == "合成测试正文"
    assert invoked == ["check_login_status", "search_feeds", "get_feed_detail"]
    assert any(r["body"].get("method") == "initialize" for r in requests)
    assert any(r["body"].get("method") == "tools/list" for r in requests)
    assert all(r["auth"] == f"Bearer {AUTH_TOKEN}" for r in requests)
    assert client._session is None
    assert client._access == {}


async def test_transport_failure_during_handshake_is_normalized_after_sdk_cleanup(monkeypatch):
    async def unavailable(request):
        raise httpx2.ConnectError("synthetic private transport detail", request=request)
    real_client = httpx2.AsyncClient
    monkeypatch.setattr(client_module.httpx2, "AsyncClient", lambda **kwargs:
        real_client(transport=httpx2.MockTransport(unavailable), **kwargs))
    client = XiaohongshuClient(token=AUTH_TOKEN)
    with pytest.raises(ConnectorError) as caught:
        await client.__aenter__()
    assert caught.value.code == "CONNECTION_FAILED"
    assert "synthetic private transport detail" not in str(caught.value)
    assert client._session is None and client._stack is None


async def test_explicit_cancellation_during_sdk_handshake_still_propagates(monkeypatch):
    entered = asyncio.Event()
    async def waiting(request):
        entered.set()
        await asyncio.Event().wait()
    real_client = httpx2.AsyncClient
    monkeypatch.setattr(client_module.httpx2, "AsyncClient", lambda **kwargs:
        real_client(transport=httpx2.MockTransport(waiting), **kwargs))
    client = XiaohongshuClient(token=AUTH_TOKEN)
    task = asyncio.create_task(client.__aenter__())
    await asyncio.wait_for(entered.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=2)
    assert client._session is None and client._stack is None


@pytest.mark.parametrize('text,code',[
 ('搜索Feeds失败: 等待搜索结果失败: 小红书要求安全验证：当前会话被判定可疑，已重定向到安全验证页。','VERIFICATION_REQUIRED'),
 ('未登录或登录态已失效：请求被重定向到登录页，请重新扫码登录','LOGIN_REQUIRED'),
 ('等待搜索结果失败: context deadline exceeded','UPSTREAM_TIMEOUT'),
 ('搜索请求失败（HTTP 429）','UPSTREAM_RATE_LIMITED'),
])
async def test_upstream_actionable_failures_are_classified_without_forwarding_text(text,code):
    result=await connected(text_result(text+' '+AUTH_TOKEN+' '+SOURCE_TOKEN,error=True)).call_tool('xhs_search',{'keyword':'合成'})
    assert result['ok'] is False and result['error']['code']==code
    assert AUTH_TOKEN not in json.dumps(result) and SOURCE_TOKEN not in json.dumps(result)

@pytest.mark.parametrize("text,code", [
    ("获取Feed详情失败: 笔记不可访问: 当前笔记暂时无法浏览", "NOTE_UNAVAILABLE"),
    ("获取Feed详情失败: 笔记不可访问: 已失效", "NOTE_UNAVAILABLE"),
    ("获取Feed详情失败: xsec_token 已过期", "NOTE_SHARE_EXPIRED"),
    ("获取Feed详情失败: 笔记不可访问: 笔记不存在", "NOTE_NOT_FOUND"),
    ("获取Feed详情失败: 笔记不可访问: 仅作者可见", "NOTE_NOT_VISIBLE"),
    ("小红书要求安全验证 xsec_token 已过期", "VERIFICATION_REQUIRED"),
])
async def test_link_detail_failure_classification_does_not_treat_ambiguous_error_as_token_expiry(text, code):
    client = connected(text_result(text + " " + SOURCE_TOKEN, error=True))
    with pytest.raises(ConnectorError) as failure:
        await client.read_shared_note("a" * 24, SOURCE_TOKEN)
    assert failure.value.code == code
    assert SOURCE_TOKEN not in failure.value.message


async def test_comment_limit_clamps_legacy_twenty_and_counts_replies():
    payload = detail()
    payload["data"]["comments"]["list"] = [
        {"content": "parent", "subComments": [{"content": str(i)} for i in range(20)]},
    ]
    client = connected(json_result({"feeds": [feed()]}), json_result(payload))
    ref = await search_ref(client)
    result = await client.call_tool("xhs_read_note", {
        "note_ref": ref, "include_comments": True, "comment_limit": 20,
    })
    assert result["ok"]
    comments = result["data"]["comments"]
    assert len(comments) == 10
    assert comments[0]["text"] == "parent"
    assert comments[-1]["text"] == "8"
    assert comments[-1]["parent_context"] == "parent"
    assert client._session.calls[-1][1]["load_all_comments"] is False


async def test_search_link_keeps_token_padding_and_does_not_interpolate_query():
    token = "ABn7gPN5J4oeAIlgTdlZx3IIhXzM2qsoX_JqbPYCoYYjg="
    hostile = "aaaaaaaa&xsec_source=pc_feed&next=https://evil.example"
    client = connected(json_result({"feeds": [feed(token=token), feed("second", token=hostile)], "count": 2}))
    result = await client.call_tool("xhs_search", {"keyword": "测试"})
    notes = result["data"]["notes"]
    assert notes[0]["source_url"] == note_page_url(NOTE_ID, token)
    assert urlsplit(notes[0]["source_url"]).query.endswith("xsec_source=pc_search")
    assert "%3D" not in notes[0]["source_url"]
    assert notes[1]["source_url"] == "https://www.xiaohongshu.com/explore/second"
    assert notes[1]["can_read_detail"] is True
    assert "evil.example" not in json.dumps(result)


async def test_read_link_prefers_detail_token_and_keeps_it_out_of_the_body(tmp_path):
    fresh = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
    payload = detail()
    payload["data"]["note"]["xsecToken"] = fresh
    payload["data"]["note"]["title"] += " " + fresh
    payload["data"]["note"]["desc"] += " " + fresh
    client = connected(json_result({"feeds": [feed()], "count": 1}), json_result(payload))
    result = await client.call_tool("xhs_read_note", {"note_ref": await search_ref(client)})
    data = result["data"]
    assert data["source_url"] == note_page_url(NOTE_ID, fresh)
    assert fresh not in data["title"]
    assert fresh not in data["text"]
    assert client._session.calls[-1][1]["xsec_token"] == SOURCE_TOKEN

    from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data
    from baoyan.modules.xiaohongshu.library.store import LibraryStore

    path = tmp_path / "library.sqlite3"
    store = LibraryStore(path)
    store.init()
    saved = store.capture("owner", link_data(LinkInput(url=data["source_url"], title=data["title"])))
    reopened = LibraryStore(path).get("owner", saved.id)
    assert reopened.url == reopened.snapshot.url == note_page_url(NOTE_ID, fresh)
