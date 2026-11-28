import json

import pytest

pytest.importorskip("bs4")
from starlette.testclient import TestClient

from baoyan.modules.message_sources import server
from baoyan.modules.message_sources.qq import app


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("BAOYAN_MESSAGE_DB", str(tmp_path / "messages.db"))
    monkeypatch.setenv("BAOYAN_MESSAGE_USER", "alice")
    monkeypatch.setenv("BAOYAN_QQ_GROUPS", '{"alice":["g"]}')
    monkeypatch.setenv("BAOYAN_QQ_SECRET", "s")
    monkeypatch.setenv("BAOYAN_QQ_APP_ID", "app")


def test_wechat_forward(monkeypatch):
    server.set_subscription("wechat", ["报名"])
    monkeypatch.setenv("BAOYAN_MESSAGE_USER", "bob")
    server.set_subscription("wechat", ["报名"])
    server.import_wechat_message("今日报名")
    assert len(server.list_alerts()) == 1
    monkeypatch.setenv("BAOYAN_MESSAGE_USER", "alice")
    assert server.list_alerts() == []
    with pytest.raises(ValueError):
        server.import_wechat_article("https://example.org/s/foo")


def test_wechat_article(monkeypatch):
    from baoyan.modules.message_sources import wechat

    def article(url, domains, *, max_bytes, check_redirect):
        assert url == "https://mp.weixin.qq.com/s/example"
        assert domains == ("mp.weixin.qq.com",) and max_bytes == wechat.MAX_ARTICLE_BYTES
        return url, 'text/html', '<h1 id="activity-name">夏令营</h1><div id="js_content">报名截止 6 月 8 日。</div>'.encode()

    monkeypatch.setattr(wechat, "download", article)
    server.set_subscription("wechat", ["夏令营", "报名"])
    result = server.import_wechat_article("https://mp.weixin.qq.com/s/example")
    assert result["title"] == "夏令营" and result["text"] == "报名截止 6 月 8 日。"
    assert result["deadline_excerpts"] == ["报名截止 6 月 8 日"]
    assert server.list_alerts()[0]["event"] == result["url"]


@pytest.mark.asyncio
async def test_stdio_session():
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable,
                                  args=["-m", "baoyan.modules.message_sources.server"],
                                  env={k: v for k, v in os.environ.items() if k.startswith("BAOYAN_MESSAGE")})
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        result = await client.call_tool("set_subscription", {"source": "wechat", "keywords": ["报名"]})
        assert not result.is_error
        await client.call_tool("import_wechat_message", {"text": "报名开始"})
        result = await client.call_tool("list_alerts", {})
        assert "报名开始" in str(result)

def test_standalone_qq_callback_and_stdio_subscription_retired():
    with TestClient(app) as client:
        assert client.post("/qq/events", json={}).status_code == 404
    assert server.list_sources()["available"] == ["wechat"]
    with pytest.raises(ValueError):
        server.set_subscription("qq:g", ["报名"])
