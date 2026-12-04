"""Linux integration: real supervisor, HTTP MCP, web accounts, worker and durable store."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time

from fastapi.testclient import TestClient
import pytest

from baoyan.modules.xiaohongshu.worker import execute_task
from test_web import COLLECT, HEADERS, ORIGIN, PASSWORD, signup, web


pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deployment")
FAKE = '''
import base64, os, sys, time
from pathlib import Path
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, ImageContent, TextContent
server = MCPServer("personal-collector-test")
cookie = Path(os.environ["COOKIES_PATH"])
@server.tool()
def check_login_status() -> str:
    if Path("hold-probe").exists():
        Path("probe-started").touch()
        deadline = time.monotonic() + 8
        while Path("hold-probe").exists() and time.monotonic() < deadline:
            time.sleep(.02)
    return "✅ 已登录" if cookie.exists() else "❌ 未登录"
@server.tool()
def search_feeds(keyword: str, filters: dict) -> CallToolResult:
    failure = Path("search-error")
    if failure.exists():
        return CallToolResult(is_error=True, content=[TextContent(type="text", text=failure.read_text())])
    if not cookie.exists():
        return CallToolResult(is_error=True, content=[TextContent(type="text", text="重定向到登录页")])
    return CallToolResult(content=[], structured_content={"feeds": []})
@server.tool()
def get_feed_detail() -> str:
    return ""
@server.tool()
def get_login_qrcode() -> CallToolResult:
    with open("qr-count", "a") as f:
        f.write("Q")
    if Path("lose-qr-response").exists():
        raise RuntimeError("synthetic lost QR response")
    data = base64.b64encode(b"\\x89PNG\\r\\n\\x1a\\n" + os.urandom(8)).decode()
    if Path("repeat-image").exists():
        data = Path("last-test-image").read_text()
    else:
        Path("last-test-image").write_text(data)
    return CallToolResult(content=[ImageContent(type="image", mime_type="image/png", data=data)])
app = server.streamable_http_app(stateless_http=True, json_response=True)
async def authorized(scope, receive, send):
    if scope["type"] == "http":
        headers = dict(scope["headers"])
        assert headers.get(b"authorization") == ("Bearer " + os.environ["AUTH_TOKEN"]).encode()
    await app(scope, receive, send)
uvicorn.run(authorized, host="127.0.0.1", port=int(sys.argv[-1].split(":")[-1]), log_level="error")
'''


def test_personal_sessions_through_web_and_worker(web, tmp_path, monkeypatch):
    client, store, queued, _, directory, account = web
    monkeypatch.setenv("XHS_SESSION_LIMIT", "2")
    sock = tmp_path / "s"
    binary = tmp_path / "collector"
    binary.write_text("#!" + sys.executable + "\n" + FAKE)
    binary.chmod(0o700)
    root = tmp_path / "owners"
    monkeypatch.setenv("XHS_SESSION_ROOT", str(root))
    monkeypatch.setenv("XHS_SESSION_SOCKET", str(sock))
    monkeypatch.setenv("XHS_SESSION_BINARY", str(binary))

    def start():
        process = subprocess.Popen([sys.executable, "-m", "baoyan.modules.xiaohongshu.session_service"])
        for _ in range(150):
            if sock.exists():
                return process
            time.sleep(.04)
        process.kill()
        pytest.fail("supervisor did not start")

    def submit(browser):
        response = browser.post("/web-api/xhs/tasks", headers=HEADERS, json=COLLECT)
        assert response.status_code == 202
        task = response.json()["id"]
        assert queued.pop(0) == task
        execute_task(task, store)
        return "/web-api/xhs/tasks/" + task

    def state(owner):
        return root / hashlib.sha256(owner.encode()).hexdigest()

    status_path = "/web-api/xhs/connection/status"
    qr_path = "/web-api/xhs/connection/qr"
    service = start()
    try:
        assert client.post(status_path, headers=HEADERS).json() == {"status": "not_logged_in"}
        standalone = client.post(qr_path, headers=HEADERS).json()
        assert standalone["qr_id"] and standalone["image"]
        assert not queued and store.list(account["id"]) == []
        cookie = state(account["id"]) / "cookies.json"
        cookie.write_text("synthetic")
        assert client.post(status_path, headers=HEADERS).json() == {"status": "logged_in"}
        assert client.get(submit(client), headers=HEADERS).json()["status"] == "succeeded"
        cookie.unlink()
        path = submit(client)
        assert client.get(path, headers=HEADERS).json()["login_demo_qr_available"]
        url = path + "/demo-login-qr"
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: client.post(url, headers=HEADERS), range(2)))
        assert responses[0].json() == standalone
        assert responses[0].status_code == 200
        assert responses[0].json()["image"] == responses[1].json()["image"]
        first = state(account["id"])
        assert (first / "qr-count").read_text() == "Q"
        replace = {"replace_qr": responses[0].json()["qr_id"]}
        with ThreadPoolExecutor(2) as pool:
            updates = list(pool.map(lambda endpoint: client.post(endpoint, params=replace, headers=HEADERS).json(), [qr_path, url]))
        assert updates[0] == updates[1] == client.post(url, headers=HEADERS).json()
        assert updates[0]["image"] != responses[0].json()["image"]
        assert (first / "qr-count").read_text() == "QQ"
        lost_reply = first / "lose-qr-response"
        lost_reply.touch()
        assert client.post(url, headers=HEADERS, params={"replace_qr": updates[0]["qr_id"]}).status_code == 503
        lost_reply.unlink()
        reopened = client.post(url, headers=HEADERS).json()
        assert reopened["image"] != updates[0]["image"]
        assert (first / "qr-count").read_text() == "QQQQ"
        with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as other:
            other_id = signup(other, directory, "personal-second@example.com")["id"]
            assert other.post(url, headers=HEADERS).status_code == 404
            other_path = submit(other)
            assert other.post(status_path, headers=HEADERS).json() == {"status": "not_logged_in"}
            other_qr = other.post(other_path + "/demo-login-qr", headers=HEADERS)
            assert other_qr.json()["image"] != responses[0].json()["image"]
            assert other.post(qr_path, headers=HEADERS).json() == other_qr.json()
            second = state(other_id)
            assert (second / "qr-count").read_text() == "Q"
            # Complete an in-flight probe only after revoking this real Web session.
            (second / "cookies.json").write_text("synthetic")
            hold = second / "hold-probe"
            hold.touch()
            with ThreadPoolExecutor(1) as pool:
                pending = pool.submit(other.post, other_path + "/retry-login", headers=HEADERS)
                try:
                    for _ in range(150):
                        if (second / "probe-started").exists():
                            break
                        time.sleep(.02)
                    assert (second / "probe-started").exists()
                    assert other.post("/web-api/auth/logout", headers=HEADERS).status_code == 204
                finally:
                    hold.unlink()
                assert pending.result().status_code == 401
            assert not queued and not (second / "confirmed-login").exists()
            assert other.post("/web-api/auth/login", headers=HEADERS, data={
                "username": "personal-second@example.com", "password": PASSWORD
            }).status_code == 204
            assert other.post(other_path + "/demo-login-qr", headers=HEADERS).json() == other_qr.json()
            assert (second / "qr-count").read_text() == "Q"
            (second / "cookies.json").unlink()
        with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12346)) as third:
            signup(third, directory, "personal-capacity@example.com")
            full = third.get(submit(third), headers=HEADERS).json()
            assert full["error"]["code"] == "TASK_LIMIT_REACHED"
            assert not full["login_demo_qr_available"]
        # Simulated official scan writes to the collector's own persistent location.
        (first / "cookies.json").write_text("synthetic")
        assert client.post(status_path, headers=HEADERS).json() == {"status": "logged_in"}
        assert not queued
        resumed = client.post(path + "/retry-login", headers=HEADERS)
        assert resumed.status_code == 202
        assert path.endswith(queued[0]) and not (first / "confirmed-login").exists()
        execute_task(queued.pop(), store)
        assert (first / "confirmed-login").exists()
        assert client.get(path, headers=HEADERS).json()["status"] == "succeeded"
        assert client.get(submit(client), headers=HEADERS).json()["status"] == "succeeded"
        service.terminate()
        service.wait(10)
        sock.unlink(missing_ok=True)
        service = start()
        assert client.get(submit(client), headers=HEADERS).json()["status"] == "succeeded"
        assert client.post(status_path, headers=HEADERS).json() == {"status": "logged_in"}
        assert (first / "qr-count").read_text() == "QQQQ"
        assert not (state(other_id) / "cookies.json").exists()
        (first / "cookies.json").unlink()
        assert client.post(status_path, headers=HEADERS).json() == {"status": "unknown"}
        failure = first / "search-error"
        for reason, code in [("ERR_TIMED_OUT", "UPSTREAM_TIMEOUT"),
                             ("小红书要求安全验证", "VERIFICATION_REQUIRED"),
                             ("HTTP 429", "UPSTREAM_RATE_LIMITED")]:
            failure.write_text(reason)
            failure_path = submit(client)
            record = client.get(failure_path, headers=HEADERS).json()
            assert record["error"]["code"] == code
            assert not record["login_demo_qr_available"]
            assert client.post(failure_path + "/demo-login-qr", headers=HEADERS).status_code == 404
        failure.unlink()
        expired = submit(client)
        assert client.get(expired, headers=HEADERS).json()["login_demo_qr_available"]
        original = client.post(expired + "/demo-login-qr", headers=HEADERS).json()
        assert original["image"]
        (first / "repeat-image").touch()
        stale = client.post(qr_path, headers=HEADERS, params={"replace_qr": original["qr_id"]})
        assert stale.status_code == 503 and stale.json()["detail"]["code"] == "LOGIN_QR_STALE"
        (first / "repeat-image").unlink()
        next_qr = client.post(qr_path, headers=HEADERS).json()
        assert next_qr["image"] != original["image"] and next_qr["qr_id"] != original["qr_id"]
        (first / "cookies.json").write_text("synthetic renewed")
        assert client.post(expired + "/retry-login", headers=HEADERS).status_code == 202
        assert expired.endswith(queued[0])
        execute_task(queued.pop(), store)
        assert client.get(expired, headers=HEADERS).json()["status"] == "succeeded"
    finally:
        service.terminate()
        service.wait(10)

    # An unavailable personal service fails closed, even when a shared URL is configured.
    monkeypatch.setenv("XHS_MCP_URL", "http://127.0.0.1:18060/mcp")
    unavailable = client.get(submit(client), headers=HEADERS).json()
    assert unavailable["error"]["code"] == "CONNECTION_FAILED"
    assert not unavailable["login_demo_qr_available"]


def test_idle_status_probes_are_reclaimed_before_live_qr(web, tmp_path, monkeypatch):
    client, store, queued, _, directory, account = web
    monkeypatch.setenv("XHS_SESSION_LIMIT", "1")
    sock = tmp_path / "s"
    binary = tmp_path / "collector"
    binary.write_text("#!" + sys.executable + "\n" + FAKE)
    binary.chmod(0o700)
    root = tmp_path / "owners"
    monkeypatch.setenv("XHS_SESSION_ROOT", str(root))
    monkeypatch.setenv("XHS_SESSION_SOCKET", str(sock))
    monkeypatch.setenv("XHS_SESSION_BINARY", str(binary))
    service = subprocess.Popen([sys.executable, "-m", "baoyan.modules.xiaohongshu.session_service"])
    try:
        for _ in range(150):
            if sock.exists():
                break
            time.sleep(.04)
        else:
            pytest.fail("supervisor did not start")
        status_path = "/web-api/xhs/connection/status"
        qr_path = "/web-api/xhs/connection/qr"
        assert client.post(status_path, headers=HEADERS).json() == {"status": "not_logged_in"}
        with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12347)) as other:
            signup(other, directory, "probe-reclaim@example.com")
            qr = other.post(qr_path, headers=HEADERS)
            assert qr.status_code == 200 and qr.json()["qr_id"] and qr.json()["image"]
            assert other.post(qr_path, headers=HEADERS).json() == qr.json()
            with TestClient(client.app, base_url=ORIGIN, client=("127.0.0.1", 12348)) as third:
                signup(third, directory, "probe-busy@example.com")
                busy = third.post(status_path, headers=HEADERS)
                assert busy.status_code == 503
                assert busy.json()["detail"]["code"] == "LOGIN_CHECK_UNAVAILABLE"
            assert other.post(qr_path, headers=HEADERS).json() == qr.json()
    finally:
        service.terminate()
        service.wait(10)
