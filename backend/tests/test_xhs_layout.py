"""Compatibility invariants for the move into a self-contained feature module."""

from pathlib import Path
import runpy
import subprocess
import sys

from huey import SqliteHuey

from baoyan.modules.xiaohongshu import paths
from baoyan.modules.xiaohongshu.connector import client, service
from baoyan.modules.xiaohongshu.queue import build_queue
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu import settings
from baoyan.modules.xiaohongshu import worker


def test_checkout_runtime_defaults_do_not_depend_on_cwd(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.chdir(tmp_path)
    assert paths.project_root() == root
    assert client.PROJECT_ROOT == root
    assert service.ROOT == root
    assert service.LOCK == root / "backend/src/baoyan/modules/xiaohongshu/connector/upstream.json"


def test_legacy_queue_message_runs_with_new_module(tmp_path, monkeypatch):
    old = SqliteHuey("baoyan-xhs-v01", filename=str(tmp_path / "legacy.sqlite3"), results=False)

    def old_execute(task_id):
        raise AssertionError("old source implementation must not execute")

    old_execute.__module__ = "baoyan.xhs_research.queue"
    old_wrapper = old.task(name="baoyan.xhs_research.execute", retries=0)(old_execute)
    serialized = old.serialize_task(old_wrapper.s("synthetic-legacy-task"))

    new, _ = build_queue(Settings(tmp_path, "synthetic-only"))
    calls = []
    monkeypatch.setattr(worker, "execute_task", lambda task_id, store: calls.append(task_id))
    new.enqueue(new.deserialize_task(serialized))
    new.execute(new.dequeue())
    assert calls == ["synthetic-legacy-task"]


def test_service_launcher_works_without_installed_sdk(tmp_path):
    root = Path(__file__).resolve().parents[2]
    # -S disables site-packages: the installer must still run using stdlib only.
    result = subprocess.run([sys.executable, "-S", str(root / "scripts/xhs_service.py"), "--help"],
                            cwd=tmp_path, capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert "install" in result.stdout and "status" in result.stdout


def test_project_without_old_scaffold_keeps_runtime_locations(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    package = root / "backend/src/baoyan"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (root / "backend/pyproject.toml").write_text('[project]\nname="synthetic-project"\n')
    source = package / "modules/xiaohongshu/paths.py"
    source.parent.mkdir(parents=True)
    source.write_text("")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(paths, "__file__", str(source))
    monkeypatch.chdir(elsewhere)
    located = paths.project_root()
    assert located == root
    assert not any((root / item).exists() for item in ("scripts", "contracts", "apps", ".git"))

    monkeypatch.setattr(paths, "PROJECT_ROOT", located)
    monkeypatch.setattr(settings, "PROJECT_ROOT", located)
    monkeypatch.setattr(client, "PROJECT_ROOT", located)
    for name in ("XHS_APP_DATA_DIR", "XHS_RUNTIME_DIR", "XHS_MCP_URL", "XHS_CONNECTOR_BASE_URL",
                 "XHS_CONNECTOR_TOKEN", "XHS_CONNECTOR_TOKEN_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XHS_API_KEY", "synthetic-path-test-api-token-only")
    assert Settings.from_env().database == root / "var/xhs-app/tasks.sqlite3"
    state = root / "var/xhs-mcp"
    state.mkdir(parents=True)
    (state / "auth_token").write_text("synthetic-path-test-mcp-token")
    assert client.XiaohongshuClient.from_env()._token == "synthetic-path-test-mcp-token"
    launcher = runpy.run_path(service.__file__)
    assert launcher["STATE"] == state


def test_installed_package_without_checkout_uses_working_directory(tmp_path, monkeypatch):
    source = tmp_path / "venv/lib/site-packages/baoyan/modules/xiaohongshu/paths.py"
    source.parent.mkdir(parents=True)
    source.write_text("")
    working = tmp_path / "deployment"
    working.mkdir()
    monkeypatch.setattr(paths, "__file__", str(source))
    monkeypatch.chdir(working)
    assert paths.project_root() == working
