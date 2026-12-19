"""The deployment gate must disclose a fixed stage, never a platform payload."""

from contextlib import asynccontextmanager
import importlib.util
from pathlib import Path
import re
import sys
from unittest.mock import AsyncMock

import httpx2
from mcp.types import CallToolResult, TextContent
import pytest

from baoyan.modules.xiaohongshu import sessions
from baoyan.modules.xiaohongshu.connector import client as connector

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "检查登录状态失败: "
STAGE = "login_domestic_dom_timeout"
PRIVATE = "synthetic-private-marker"


def response(*texts, error=True):
    return CallToolResult(content=[TextContent(text=text) for text in texts], is_error=error)


def installer():
    if sys.platform != "linux":
        pytest.skip("Collector installation is Linux-only")
    path = ROOT / "tools/diagnostics/install_qr_collector.py"
    spec = importlib.util.spec_from_file_location("test_installer", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reviewed_stage_names_agree_with_pinned_browser_and_legacy_installer():
    go = (ROOT / "scripts/xhs-patches/qr_navigation.go").read_text(encoding="utf-8")
    setup = (ROOT / "scripts/xhs-patches/scan_observe.go").read_text(encoding="utf-8")
    stages = set(re.findall(r'"(login_[a-z_]+)"', go))
    # Startup constants only. "login_observed" is a successful scan event.
    stages.update(re.findall(r'= "(login_[a-z_]+)"', setup))
    assert stages == connector.LOGIN_FAILURE_STAGES
    ops = installer()
    assert stages == set(ops.LOGIN_STAGES)
    for code, stage in ops.CONNECTOR_STAGES.items():
        assert sessions.deployment_failure_stage(connector.ConnectorError(code, PRIVATE)) == stage


@pytest.mark.parametrize("stage", sorted(connector.LOGIN_FAILURE_STAGES))
async def test_fixed_stage_survives_only_for_deployment(stage):
    client = connector.XiaohongshuClient()
    client._session = AsyncMock()
    client._session.call_tool.return_value = response(PREFIX + stage)
    with pytest.raises(connector.ConnectorError) as caught:
        await client.check_login()
    error = caught.value
    assert sessions.deployment_failure_stage(error) == stage
    assert error.code == "UPSTREAM_ERROR"
    assert stage not in str(error.as_result())
    assert stage not in str(error)
    with pytest.raises(connector.ConnectorError) as other:
        await client._request("search_feeds", {})
    assert sessions.deployment_failure_stage(other.value) == "probe_upstream_error"


@pytest.mark.parametrize("blocks", [
    [PREFIX + STAGE + "\n" + PRIVATE],
    [PRIVATE + PREFIX + STAGE],
    [PREFIX + STAGE + "\n"],
    [PREFIX + "login_unreviewed_stage"],
    [PREFIX + STAGE, PRIVATE],
    ["login status could not be determined"],
    ["工具 check_login_status 执行时发生内部错误: " + PRIVATE],
])
async def test_wrong_wire_format_is_never_replayed(blocks):
    client = connector.XiaohongshuClient()
    client._session = AsyncMock()
    client._session.call_tool.return_value = response(*blocks)
    with pytest.raises(connector.ConnectorError) as caught:
        await client.check_login()
    assert sessions.deployment_failure_stage(caught.value) == "probe_upstream_error"
    assert PRIVATE not in repr(caught.value.as_result())


@pytest.mark.parametrize(("failure", "expected"), [
    (RuntimeError(PRIVATE), "probe_inconclusive"),
    (connector.ConnectorError("UPSTREAM_ERROR", PRIVATE, probe_stage=STAGE), STAGE),
    (connector.ConnectorError("UPSTREAM_ERROR", PRIVATE, probe_stage=PRIVATE), "probe_upstream_error"),
    (connector.ConnectorError("CONNECTION_FAILED", PRIVATE), "probe_connection_failed"),
])
def test_probe_command_withholds_output_and_tracebacks(monkeypatch, capsys, failure, expected):
    async def probe():
        print(PRIVATE)
        print(PRIVATE, file=sys.stderr)
        raise failure
    monkeypatch.setattr(sessions, "probe_deployment", probe)
    with pytest.raises(SystemExit) as error:
        sessions._probe_main()
    assert str(error.value) == f"XHS deployment probe failed [{expected}]"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("legacy", [False, True], ids=["current", "pre-stage-release"])
@pytest.mark.parametrize(("blocks", "error", "stage"), [
    (["❌ 未登录"], False, None),
    (["✅ 已登录"], False, None),
    (["unrecognized"], False, "probe_inconclusive"),
    ([PREFIX + STAGE], True, STAGE),
    ([PREFIX + STAGE + PRIVATE], True, "probe_upstream_error"),
    ([PREFIX + STAGE, PRIVATE], True, "probe_upstream_error"),
    (["检查登录状态失败: login status could not be determined"], True, "probe_upstream_error"),
])
def test_installer_uses_one_sdk_call_and_releases_the_probe_owner(monkeypatch, legacy, blocks, error, stage):
    from mcp.server.mcpserver import MCPServer

    ops = installer()
    server = MCPServer("fixture-collector")
    calls = []

    @server.tool()
    def check_login_status() -> CallToolResult:
        calls.append("check_login_status")
        return response(*blocks, error=error)

    @server.tool()
    def search_feeds() -> str:
        pytest.fail("a deployment probe cannot search")

    @server.tool()
    def get_feed_detail() -> str:
        pytest.fail("a deployment probe cannot read a note")

    app = server.streamable_http_app(stateless_http=True, json_response=True)
    http_client = httpx2.AsyncClient

    @asynccontextmanager
    async def lease(owner, action):
        calls.append((owner, action))
        # The fixture server normally runs in another process. Keep the
        # client's exception outside the server's AnyIO task group.
        failure = None
        async with app.router.lifespan_context(app):
            try:
                yield {"port": 18060, "token": PRIVATE, "prior_login": False}
            except Exception as exc:
                failure = exc
            finally:
                calls.append("release")
        if failure is not None:
            raise failure

    def transport(**kwargs):
        return http_client(transport=httpx2.ASGITransport(app=app), **kwargs)

    monkeypatch.setenv("XHS_SESSION_SOCKET", "synthetic-socket")
    monkeypatch.setattr(sessions, "session_request", lease)
    monkeypatch.setattr(connector.httpx2, "AsyncClient", transport)
    if legacy:
        monkeypatch.delattr(sessions, "deployment_failure_stage")
    sdk = connector.ClientSession
    assert ops._service_probe() == (ops.PROBE_EXIT[stage] if stage else ops.PROBE_SUCCESS)
    assert connector.ClientSession is sdk
    assert calls == [("deployment-health-check", "lease"), "check_login_status", "release"]
