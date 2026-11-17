"""Real local API/worker processes with an intentionally unavailable synthetic MCP.

No real account, external site or model endpoint is used. Positive research flows
are exercised with synthetic providers in test_xhs_research_integration.py.
"""

import os
import socket
import subprocess
import sys
import time

import httpx


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_actual_process_queue_failure_and_api_restart(tmp_path):
    api_port, mcp_port = unused_port(), unused_port()
    while mcp_port == api_port:
        mcp_port = unused_port()
    env = dict(os.environ)
    env.update({"XHS_APP_DATA_DIR": str(tmp_path / "state"),
                "XHS_API_KEY": "synthetic-process-test-api-key-only",
                "XHS_MCP_URL": f"http://127.0.0.1:{mcp_port}/mcp",
                "XHS_CONNECTOR_TOKEN": "synthetic-process-test-mcp-key",
                "XHS_TIMEOUT_SECONDS": "3", "PYTHONUNBUFFERED": "1"})
    for key in ("MODEL_API_BASE", "MODEL_API_KEY", "MODEL_NAME"):
        env.pop(key, None)
    children = []
    process_logs = {}

    def launch(module, *args):
        output_path = tmp_path / f"process-{len(children)}.log"
        with output_path.open("w") as output:
            process = subprocess.Popen([sys.executable, "-m", module, *args], env=env,
                                       stdout=output, stderr=subprocess.STDOUT)
        process_logs[process.pid] = output_path
        children.append(process)
        return process

    def stop(process):
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    try:
        api = launch("baoyan.modules.xiaohongshu.cli", "serve", "--port", str(api_port))
        with httpx.Client(base_url=f"http://127.0.0.1:{api_port}", timeout=1, trust_env=False,
                          headers={"Authorization": "Bearer " + env["XHS_API_KEY"]}) as client:
            def wait_ready():
                # Cold subprocess imports can be slow on mounted workspaces.
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    assert api.poll() is None, process_logs[api.pid].read_text()
                    try:
                        if client.get("/health").status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.05)
                raise AssertionError("local API process did not start\n" + process_logs[api.pid].read_text())
            wait_ready()
            submitted = client.post("/api/xhs/tasks", json={"mode": "collect", "keywords": ["合成测试"]})
            assert submitted.status_code == 202
            task = submitted.json()
            assert task["status"] == "queued"
            worker = launch("baoyan.modules.xiaohongshu.worker")
            deadline = time.monotonic() + 30
            url = f'/api/xhs/tasks/{task["id"]}'
            while time.monotonic() < deadline:
                task = client.get(url).json()
                if task["status"] == "failed":
                    break
                assert worker.poll() is None, "worker exited before consuming durable task"
                time.sleep(0.1)
            assert task["status"] == "failed"
            assert task["error"]["code"] == "CONNECTION_FAILED"
            assert "synthetic-process-test-mcp-key" not in str(task)
            stop(api)
            api = launch("baoyan.modules.xiaohongshu.cli", "serve", "--port", str(api_port))
            wait_ready()
            assert client.get(url).json() == task
            assert client.get("/api/xhs/tasks").json()[0]["id"] == task["id"]
    finally:
        for process in children:
            if process.poll() is None:
                stop(process)
