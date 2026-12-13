"""Exercise the optional CLI boundary without accounts, models or network."""
import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu.connector.codex import CodexChatClient
from baoyan.modules.xiaohongshu.connector.model import ModelConfigurationError, ModelProtocolError, ModelSettings, run_model


@pytest.fixture(autouse=True)
def windows_script_runner(monkeypatch, tmp_path):
    # Windows cannot launch a shebang script directly. Keep a real child
    # process so the timeout and cancellation tests can verify termination.
    if os.name != "nt":
        return
    original = asyncio.create_subprocess_exec

    async def launch(program, *args, **kwargs):
        if program == sys.executable:
            args = ("-X", "utf8", str(tmp_path / "fake-codex"), *args)
        return await original(program, *args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)


def executable(tmp_path, body):
    path = tmp_path / "fake-codex"
    path.write_text("#!/usr/bin/env python3\nimport json,os,sys,time\nfrom pathlib import Path\n" + body, encoding="utf-8")
    path.chmod(0o700)
    return sys.executable if os.name == "nt" else str(path)


def test_cli_reuses_host_tool_loop_and_does_not_inherit_application_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("ACCOUNT_SECRET", "synthetic-do-not-pass")
    monkeypatch.setenv("MODEL_API_KEY", "synthetic-do-not-pass")
    binary = executable(tmp_path, '''
assert 'ACCOUNT_SECRET' not in os.environ and 'MODEL_API_KEY' not in os.environ
assert '--ignore-user-config' in sys.argv and '--ephemeral' in sys.argv
assert '--sandbox' in sys.argv and sys.argv[sys.argv.index('--sandbox')+1] == 'read-only'
for feature in ['shell_tool','unified_exec','apps','plugins']:
    assert any(sys.argv[i:i+2] == ['--disable',feature] for i in range(len(sys.argv)-1))
p=json.load(sys.stdin)
if any(m['role']=='tool' for m in p['conversation']):
    result={'content':'已找到资料。','tool_calls':[]}
else:
    result={'content':None,'tool_calls':[{'name':'xhs_search','arguments':'{"keyword":"新闻传播 保研"}'}]}
Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps(result))
''')

    class Connector:
        def __init__(self):
            self.calls = []

        def tool_definitions(self):
            return [{"type": "function", "function": {"name": "xhs_search", "parameters": {"type": "object"}}}]

        async def call_tool(self, name, args):
            self.calls.append((name, args))
            return {"ok": True, "data": {"notes": []}}

    connector = Connector()
    result = asyncio.run(run_model("查询保研资料", connector=connector,
        model_client=CodexChatClient(binary), model_name="codex-default", max_rounds=2))
    assert result.answer == "已找到资料。"
    assert result.model_rounds == 2 and result.tool_calls == 1
    assert connector.calls == [("xhs_search", {"keyword": "新闻传播 保研"})]


@pytest.mark.parametrize("reply", [
    '{"content":"first","content":"second","tool_calls":[]}',
    '{"content":null,"tool_calls":[]}',
    '{"content":null,"tool_calls":[{"name":"publish_content","arguments":"{}"}]}',
])
def test_cli_rejects_malformed_or_unoffered_calls(tmp_path, reply):
    binary = executable(tmp_path, f"sys.stdin.read()\nPath(sys.argv[sys.argv.index('--output-last-message')+1]).write_text({reply!r})\n")
    with pytest.raises(ModelProtocolError):
        asyncio.run(CodexChatClient(binary).create(model="codex-default", messages=[]))


def test_codex_settings_need_an_executable_but_no_api_key(tmp_path):
    binary = executable(tmp_path, "pass\n")
    settings = ModelSettings.from_env({"MODEL_PROVIDER": "codex", "CODEX_BINARY": binary})
    assert settings.provider == "codex" and settings.codex_binary == binary
    assert settings.api_key == settings.api_base == ""
    assert settings.model == "codex-default"
    with pytest.raises(ModelConfigurationError):
        ModelSettings.from_env({"MODEL_PROVIDER": "codex", "CODEX_BINARY": str(tmp_path / "missing")})
    with pytest.raises(ModelConfigurationError):
        ModelSettings.from_env({"MODEL_PROVIDER": "codex", "CODEX_BINARY": binary, "CODEX_TIMEOUT_SECONDS": "nan"})


@pytest.mark.parametrize("cancel", [False, True])
def test_timeout_and_cancellation_terminate_the_cli_process(tmp_path, monkeypatch, cancel):
    binary = executable(tmp_path, "time.sleep(30)\n")
    spawned = []
    original = asyncio.create_subprocess_exec

    async def exercise():
        started = asyncio.Event()

        async def spawn(*args, **kwargs):
            process = await original(*args, **kwargs)
            spawned.append(process)
            started.set()
            return process

        monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
        task = asyncio.create_task(CodexChatClient(binary, timeout=30 if cancel else 0.05).create(
            model="codex-default", messages=[]))
        if cancel:
            await asyncio.wait_for(started.wait(), timeout=10)
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else asyncio.TimeoutError):
            await task
        assert len(spawned) == 1 and spawned[0].returncode is not None

    asyncio.run(exercise())
