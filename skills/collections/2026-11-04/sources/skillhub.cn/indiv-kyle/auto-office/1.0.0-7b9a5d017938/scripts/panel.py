#!/usr/bin/env python3
"""窗口化面板的本地服务端。

只监听 127.0.0.1，只读写本机文件，不联网、不上传。

界面本身不写死任何字段——它从 ofc.build_manifest() 拿命令定义再渲染，
所以命令行加了参数，面板自动就有，不会出现两套定义对不上的情况。

任务用子进程跑而不是线程，原因有两个：一条命令崩了不会带倒整个面板；
取消可以直接杀进程组（Chrome 这类会派生子进程的尤其需要）。
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ofc
from common import DEFAULT_OUTDIR, SKILL_ROOT, TEMPLATES, OfficeError, ensure_dir

HOST = "127.0.0.1"
MAX_LOG_LINES = 4000

_JOBS: dict[str, "Job"] = {}
_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# 任务
# ---------------------------------------------------------------------------


class Job:
    def __init__(self, argv: list[str]):
        self.id = uuid.uuid4().hex[:12]
        self.argv = argv
        self.lines: list[str] = []
        self.status = "running"
        self.result: dict | None = None
        self.returncode: int | None = None
        self.started = time.time()
        self.proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def add(self, line: str) -> None:
        with self._lock:
            if line.startswith("@@RESULT@@"):
                try:
                    self.result = json.loads(line[len("@@RESULT@@"):])
                except Exception:
                    pass
                return
            self.lines.append(line.rstrip("\n"))
            if len(self.lines) > MAX_LOG_LINES:
                del self.lines[: len(self.lines) - MAX_LOG_LINES]

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "status": self.status,
                "returncode": self.returncode,
                "elapsed": round(time.time() - self.started, 1),
                "lines": list(self.lines),
                "result": self.result,
                "argv": self.argv,
            }

    def cancel(self) -> None:
        p = self.proc
        if not p or p.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except Exception:
            try:
                p.terminate()
            except Exception:
                pass
        self.add("—— 已请求取消 ——")


def _start_job(argv: list[str], emit_json: bool = True) -> Job:
    job = Job(argv)
    with _LOCK:
        _JOBS[job.id] = job
        # 只留最近 40 个任务，避免长时间开着面板把内存吃满
        if len(_JOBS) > 40:
            for k in sorted(_JOBS, key=lambda k: _JOBS[k].started)[: len(_JOBS) - 40]:
                if _JOBS[k].status != "running":
                    _JOBS.pop(k, None)

    py = sys.executable
    script = str(SKILL_ROOT / "scripts" / "ofc.py")
    cmd = [py, script, *argv]
    if emit_json:
        cmd.append("--emit-json")

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    def worker():
        try:
            job.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=str(SKILL_ROOT),
                env=env,
                start_new_session=True,
            )
        except Exception as e:
            job.add(f"[面板] 启动失败：{e}")
            job.status = "failed"
            job.returncode = -1
            return
        try:
            assert job.proc.stdout is not None
            for line in job.proc.stdout:
                job.add(line)
        except Exception:
            pass
        finally:
            rc = job.proc.wait()
            job.returncode = rc
            if job.status == "running":
                job.status = "done" if rc == 0 else "failed"

    threading.Thread(target=worker, daemon=True).start()
    return job


# ---------------------------------------------------------------------------
# 原生文件选择器（macOS）
# ---------------------------------------------------------------------------


def _osascript(script: str) -> list[str]:
    try:
        r = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=300
        )
    except Exception:
        return []
    if r.returncode != 0:
        return []
    return [p.strip() for p in (r.stdout or "").split("\n") if p.strip()]


def _pick(mode: str, prompt: str, exts: list[str]) -> list[str]:
    if sys.platform != "darwin":
        raise OfficeError(
            "原生文件选择器目前只支持 macOS。直接把路径粘到输入框里即可。"
        )
    safe_prompt = str(prompt).replace('"', "'")[:60] or "请选择"
    if mode == "dir":
        script = (
            f'set fs to (choose folder with prompt "{safe_prompt}" '
            "with multiple selections allowed)\n"
            "set out to {}\n"
            "repeat with f in fs\n"
            "  set end of out to POSIX path of f\n"
            "end repeat\n"
            'set AppleScript\'s text item delimiters to linefeed\n'
            "return out as text\n"
        )
    else:
        types = ", ".join('"%s"' % e.lstrip(".").lower() for e in (exts or []) if e)
        type_clause = (
            " of type {" + types + "}" if types else ""
        )
        script = (
            f'set fs to (choose file with prompt "{safe_prompt}"{type_clause} '
            "with multiple selections allowed)\n"
            "set out to {}\n"
            "repeat with f in fs\n"
            "  set end of out to POSIX path of f\n"
            "end repeat\n"
            'set AppleScript\'s text item delimiters to linefeed\n'
            "return out as text\n"
        )
    return _osascript(script)


def _reveal(path: str) -> None:
    p = Path(path).expanduser()
    target = p if p.exists() else p.parent
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", str(target)], check=False)
        elif os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            subprocess.run(["xdg-open", str(target)], check=False)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 环境状态
# ---------------------------------------------------------------------------


def _status() -> dict:
    import convert

    so = convert.soffice()
    ch = convert.chrome()
    missing = []
    for mod in ("docx", "openpyxl", "pptx", "PIL"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return {
        "python": sys.version.split()[0],
        "venv": sys.prefix != sys.base_prefix,
        "libreoffice": str(so) if so else None,
        "chrome": str(ch) if ch else None,
        "outdir": str(DEFAULT_OUTDIR),
        "missing": missing,
    }


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "OFC-Panel"
    protocol_version = "HTTP/1.1"

    # ---- 基础 ----
    def log_message(self, fmt, *args):  # 静音，别把请求刷到终端
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code: int = 200):
        self._send(
            code, json.dumps(obj, ensure_ascii=False).encode("utf-8")
        )

    def _err(self, msg: str, code: int = 400):
        self._json({"ok": False, "error": str(msg)}, code)

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if not n:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    # ---- 路由 ----
    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        q = parse_qs(u.query)

        if path in ("/", "/index.html"):
            return self._serve_file(TEMPLATES / "panel.html")
        if path.startswith("/static/"):
            name = os.path.basename(path)
            return self._serve_file(TEMPLATES / name)
        if path == "/api/manifest":
            return self._json({"ok": True, "commands": ofc.build_manifest()})
        if path == "/api/status":
            return self._json({"ok": True, "status": _status()})
        if path == "/api/job":
            jid = (q.get("id") or [""])[0]
            with _LOCK:
                job = _JOBS.get(jid)
            if not job:
                return self._err("没有这个任务", 404)
            return self._json({"ok": True, **job.snapshot()})
        if path == "/api/help":
            mod = (q.get("module") or [""])[0]
            act = (q.get("action") or [""])[0]
            return self._json(self._help(mod, act))
        return self._err("没有这个地址", 404)

    def do_POST(self):
        u = urlparse(self.path)
        body = self._body()
        try:
            if u.path == "/api/run":
                return self._api_run(body)
            if u.path == "/api/cancel":
                with _LOCK:
                    job = _JOBS.get(str(body.get("id") or ""))
                if job:
                    job.cancel()
                return self._json({"ok": True})
            if u.path == "/api/pick":
                paths = _pick(
                    body.get("mode") or "file",
                    body.get("prompt") or "请选择",
                    body.get("exts") or [],
                )
                return self._json({"ok": True, "paths": paths})
            if u.path == "/api/reveal":
                _reveal(str(body.get("path") or DEFAULT_OUTDIR))
                return self._json({"ok": True})
            if u.path == "/api/open-outdir":
                ensure_dir(DEFAULT_OUTDIR)
                _reveal(str(DEFAULT_OUTDIR))
                return self._json({"ok": True})
        except OfficeError as e:
            return self._err(e)
        except Exception as e:
            return self._err(f"{type(e).__name__}: {e}", 500)
        return self._err("没有这个地址", 404)

    # ---- 具体实现 ----
    def _serve_file(self, p: Path):
        if not p.is_file():
            return self._err(f"找不到 {p.name}", 404)
        ctype = _MIME.get(p.suffix.lower(), "application/octet-stream")
        self._send(200, p.read_bytes(), ctype)

    def _help(self, mod: str, act: str) -> dict:
        if not mod:
            return {"ok": True, "text": ""}
        argv = [mod, act, "--help"]
        try:
            r = subprocess.run(
                [sys.executable, str(SKILL_ROOT / "scripts" / "ofc.py"), *argv],
                capture_output=True,
                text=True,
                timeout=30,
            )
            text = (r.stdout or "") + (r.stderr or "")
        except Exception as e:
            text = f"取帮助失败：{e}"
        return {"ok": True, "text": text}

    def _api_run(self, body: dict):
        mod = str(body.get("module") or "")
        act = str(body.get("action") or "")
        positional = body.get("positional") or []
        options = body.get("options") or []
        raw = bool(body.get("raw"))
        if not act:
            return self._err("缺少 action")

        # 选项部分由前端按命令自身的 flag 拼好再传过来。
        # 服务端不根据字段名反推 flag —— --keep-empty-rows 这类
        # 「选项名 ≠ 目标变量名」的参数那样必错。
        argv: list[str] = []
        if mod:
            argv.append(mod)
        argv.append(act)
        for v in positional:
            if v not in (None, ""):
                argv.append(str(v))
        argv.extend(str(o) for o in options if o not in (None, ""))

        job = _start_job(argv, emit_json=not raw)
        return self._json({"ok": True, "id": job.id, "argv": job.argv})


# ---------------------------------------------------------------------------
# 启动
# ---------------------------------------------------------------------------


def serve(port: int = 8790, open_files=None, open_browser: bool = True) -> int:
    ensure_dir(DEFAULT_OUTDIR)

    for f in open_files or []:
        p = Path(f).expanduser()
        if not p.exists():
            print(f"  ! 载入项不存在：{p}")

    httpd = None
    last_err = None
    for attempt in range(12):
        try:
            httpd = ThreadingHTTPServer((HOST, port), Handler)
            break
        except OSError as e:
            last_err = e
            port += 1
    if httpd is None:
        print(f"起服务失败：{last_err}", file=sys.stderr)
        return 1

    url = f"http://{HOST}:{port}/"
    print("\n办公指令台 · 窗口化面板")
    print("=" * 46)
    print(f"  地址：{url}")
    print(f"  输出目录：{DEFAULT_OUTDIR}")
    print("  只监听本机，不联网、不上传。Ctrl+C 退出。")
    print("=" * 46 + "\n")

    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出面板。")
    finally:
        with _LOCK:
            for job in _JOBS.values():
                job.cancel()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    sys.exit(serve(port=port))
