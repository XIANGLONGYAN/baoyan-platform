#!/usr/bin/env python3
"""Install and manage a pinned upstream MCP binary on this development machine.

Private runtime state stays in ignored var/xhs-mcp. No global MCP registration,
shell startup modification, or user-browser cookie import is performed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from baoyan.paths import PROJECT_ROOT


ROOT = PROJECT_ROOT
LOCK = Path(__file__).with_name("upstream.json")
STATE = Path(os.environ.get("XHS_RUNTIME_DIR", str(ROOT / "var/xhs-mcp"))).resolve()
PORT = 18060


def config():
    manifest = json.loads(LOCK.read_text())
    arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine(), platform.machine())
    key = platform.system().lower() + "-" + arch
    if key not in manifest["assets"]:
        raise RuntimeError("本启动工具当前支持macOS ARM64与Linux AMD64。")
    asset = manifest["assets"][key]
    return manifest, asset, STATE / "bin" / asset["name"]


def private_write(path: Path, content: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(content)


def checksum(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install(artifact: Path | None = None) -> None:
    manifest, asset, binary = config()
    binary.parent.mkdir(parents=True, exist_ok=True)
    if binary.is_file() and checksum(binary) == asset["sha256"]:
        print("Pinned binary already installed:", manifest["tag"])
        return
    fd, temporary = tempfile.mkstemp(prefix="download-", dir=binary.parent)
    os.close(fd)
    temp = Path(temporary)
    try:
        if artifact is not None:
            temp.write_bytes(artifact.read_bytes())
        elif "url" not in asset:
            raise RuntimeError("请从本PR的Collector artifact下载构建产物，并使用install --binary指定；不会回退旧版。")
        else:
            subprocess.run(["curl", "--fail", "--location", "--show-error", "--silent",
                        "--max-time", "180", "--output", str(temp), asset["url"]], check=True)
        if checksum(temp) != asset["sha256"]:
            raise RuntimeError("上游二进制校验失败，未安装。")
        temp.chmod(0o700)
        temp.replace(binary)
        print("Installed and SHA256 verified:", manifest["tag"])
    finally:
        temp.unlink(missing_ok=True)


def tracked_process(binary: Path) -> int | None:
    pid_file = STATE / "service.pid"
    if not pid_file.exists():
        return None
    try:
        pid = int(pid_file.read_text().strip())
    except ValueError:
        return None
    proc = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    expected = str(binary) + " -port 127.0.0.1:" + str(PORT)
    return pid if proc.returncode == 0 and proc.stdout.strip() == expected else None


def health() -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{PORT}/health", timeout=2) as response:
            payload = json.load(response)
        return (payload.get("success") is True
                and payload.get("data", {}).get("service") == "xiaohongshu-mcp"
                and payload.get("data", {}).get("status") == "healthy")
    except Exception:
        return False


def start() -> None:
    manifest, asset, binary = config()
    if not binary.is_file() or checksum(binary) != asset["sha256"]:
        raise RuntimeError("请先运行 install 安装并校验锁定的上游程序。")
    existing = tracked_process(binary)
    if existing:
        print(json.dumps({"status": "running", "pid": existing, "health": health()}))
        return
    with socket.socket() as test:
        if test.connect_ex(("127.0.0.1", PORT)) == 0:
            raise RuntimeError("18060端口已被占用，请检查现有服务；未停止其他进程。")
    token_file = STATE / "auth_token"
    if not token_file.exists():
        private_write(token_file, secrets.token_urlsafe(32))
    if token_file.is_symlink():
        raise RuntimeError("认证文件不能是符号链接。")
    token_file.chmod(0o600)
    token = token_file.read_text().strip()
    if not token:
        raise RuntimeError("认证文件为空，拒绝以无鉴权模式启动。")
    env = os.environ.copy()
    env.update(AUTH_TOKEN=token, COOKIES_PATH=str(STATE / "cookies.json"))
    # Upstream's own logs and cookies inherit private file permissions.
    with (STATE / "service.log").open("ab") as log:
        proc = subprocess.Popen([str(binary), "-port", f"127.0.0.1:{PORT}"],
                                cwd=STATE, env=env, stdout=log, stderr=log,
                                stdin=subprocess.DEVNULL, start_new_session=True, umask=0o077)
    private_write(STATE / "service.pid", str(proc.pid))
    for _ in range(40):
        if proc.poll() is not None:
            raise RuntimeError("上游服务启动失败，请查看本机私有service.log。")
        if health():
            print(json.dumps({"status": "running", "version": manifest["tag"], "pid": proc.pid,
                              "url": f"http://127.0.0.1:{PORT}/mcp", "authenticated": True}))
            return
        time.sleep(0.25)
    print(json.dumps({"status": "starting", "pid": proc.pid,
                      "message": "首次启动会下载上游内置浏览器；稍后运行status，health为true后再连接。"}, ensure_ascii=False))


def stop() -> None:
    _, _, binary = config()
    pid = tracked_process(binary)
    if not pid:
        print("No matching managed process; nothing stopped.")
        return
    os.kill(pid, signal.SIGTERM)
    print("Stop requested for managed process:", pid)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "start", "stop", "status"])
    parser.add_argument("--binary", type=Path, help="Reviewed collector CI artifact, verified against upstream.json")
    args = parser.parse_args()
    try:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        STATE.chmod(0o700)
        if args.command == "install":
            install(args.binary)
        elif args.command == "start":
            start()
        elif args.command == "stop":
            stop()
        else:
            manifest, _, binary = config()
            print(json.dumps({"version": manifest["tag"], "pid": tracked_process(binary), "health": health()}))
        return 0
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        # Only RuntimeError strings authored above are displayed; never print environment data.
        print(str(exc) if isinstance(exc, RuntimeError) else "操作失败，请检查网络、权限或运行环境。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
