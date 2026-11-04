#!/usr/bin/env python3
"""格式转换层：本机有什么就用什么，逐级降级，不让用户卡在「转不了」。

优先级设计：

    PDF 导出   LibreOffice（保真）→ 无头 Chrome 打印 HTML（可用）→ 明确报错

刻意不做的：为了转一个 PDF 去自动下载几百兆的 LibreOffice。
转不了就告诉用户装什么，或者先用别的格式——把选择权交回去。
"""

from __future__ import annotations

import html as _html
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from common import OfficeError

# ---------------------------------------------------------------------------
# LibreOffice
# ---------------------------------------------------------------------------

_SOFFICE_HINTS = [
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/usr/bin/soffice",
    "/usr/local/bin/soffice",
    "/opt/homebrew/bin/soffice",
    "/snap/bin/libreoffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]


def soffice() -> Path | None:
    env = os.environ.get("OFC_SOFFICE")
    if env and Path(env).exists():
        return Path(env)
    for cmd in ("soffice", "libreoffice"):
        hit = shutil.which(cmd)
        if hit:
            return Path(hit)
    for p in _SOFFICE_HINTS:
        if Path(p).exists():
            return Path(p)
    return None


def soffice_convert(src: Path, to: str, outdir: Path) -> Path | None:
    """用 LibreOffice 转格式。不可用/失败返回 None，由调用方决定降级。"""
    exe = soffice()
    if not exe:
        return None
    Path(outdir).mkdir(parents=True, exist_ok=True)
    # 独立 profile：避免和用户开着的 LibreOffice 窗口抢锁
    profile = Path(tempfile.mkdtemp(prefix="ofc-lo-"))
    cmd = [
        str(exe),
        "--headless",
        "--norestore",
        "--invisible",
        f"-env:UserInstallation=file://{profile}",
        "--convert-to",
        to,
        "--outdir",
        str(outdir),
        str(src),
    ]
    try:
        subprocess.run(cmd, check=False, capture_output=True, timeout=180)
    except Exception:
        return None
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    cand = Path(outdir) / (Path(src).stem + "." + to.split(":")[0])
    return cand if cand.exists() else None


# ---------------------------------------------------------------------------
# 无头 Chrome
# ---------------------------------------------------------------------------

_CHROME_HINTS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/snap/bin/chromium",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def chrome() -> Path | None:
    env = os.environ.get("OFC_CHROME")
    if env and Path(env).exists():
        return Path(env)
    for cmd in ("google-chrome", "chromium", "chromium-browser", "msedge"):
        hit = shutil.which(cmd)
        if hit:
            return Path(hit)
    for p in _CHROME_HINTS:
        if Path(p).exists():
            return Path(p)
    return None


def _pdf_complete(p: Path) -> bool:
    """PDF 尾部应当有 %%EOF。文件系统里出现半截文件时靠这个判完成。"""
    try:
        size = p.stat().st_size
        if size < 512:
            return False
        with p.open("rb") as fh:
            fh.seek(max(0, size - 2048))
            return b"%%EOF" in fh.read()
    except OSError:
        return False


def _kill_tree(proc) -> None:
    """连子进程一起收掉。Chrome 会派一堆子进程，只杀父进程会留一堆孤儿。"""
    import signal
    import time as _t

    if proc.poll() is not None:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(os.getpgid(proc.pid), sig)
        except Exception:
            try:
                proc.send_signal(sig)
            except Exception:
                pass
        try:
            proc.wait(timeout=3)
            return
        except Exception:
            continue


def html_to_pdf(html_text: str, pdf_path: Path, *, landscape: bool = False,
                timeout: int = 120) -> Path:
    """HTML 字符串 -> PDF，靠无头 Chrome 打印，不联网。

    ⚠️ 关键实现细节：**不能等 Chrome 进程退出**。
    实测（macOS + Chrome 2026）PDF 早已落盘，进程却因为拉起了 updater
    子进程而长期不退出，`subprocess.run` 会一直等到超时。所以这里改成
    「起进程 → 轮询 PDF 是否写完 → 主动杀进程树」。
    """
    exe = chrome()
    if not exe:
        raise OfficeError(
            "本机既没有 LibreOffice 也没有 Chrome/Chromium，无法生成 PDF。\n"
            "      · 想最高保真：装 LibreOffice（免费），本工具会自动优先用它\n"
            "      · 只想快速可用：装 Chrome 或 Chromium 即可\n"
            "      · 两条都不方便：先导出为 html / md 格式，自行打印"
        )

    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()

    tmp = Path(tempfile.mkdtemp(prefix="ofc-pdf-"))
    src = tmp / "doc.html"
    src.write_text(html_text, encoding="utf-8")
    profile = tmp / "profile"
    profile.mkdir(exist_ok=True)

    cmd = [
        str(exe),
        "--headless=old",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--disable-component-update",
        "--disable-background-networking",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-scrollbars",
        f"--user-data-dir={profile}",
        "--no-pdf-header-footer",
        "--print-to-pdf-no-header",
        "--virtual-time-budget=4000",
        f"--print-to-pdf={pdf_path}",
    ]
    if landscape:
        cmd.append("--landscape")
    cmd.append(src.as_uri())

    devnull = subprocess.DEVNULL
    try:
        proc = subprocess.Popen(
            cmd, stdout=devnull, stderr=devnull, stdin=devnull, start_new_session=True
        )
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise OfficeError(f"调用 Chrome 失败：{e}")

    ok = False
    try:
        deadline = time.time() + timeout
        last_size = -1
        stable = 0
        while time.time() < deadline:
            if pdf_path.exists():
                size = pdf_path.stat().st_size
                if size > 0 and size == last_size:
                    stable += 1
                    if stable >= 2 and _pdf_complete(pdf_path):
                        ok = True
                        break
                else:
                    stable = 0
                last_size = size
            elif proc.poll() is not None:
                # 进程退了却什么都没产出，再等也没用
                break
            time.sleep(0.4)
    finally:
        _kill_tree(proc)
        shutil.rmtree(tmp, ignore_errors=True)

    if not ok:
        raise OfficeError(
            "Chrome 没能在限时内产出完整 PDF。\n"
            "      · 文档是不是特别大？可先用 --format html 导出再自行打印\n"
            "      · 或装 LibreOffice（PDF 会走它，更快更保真）"
        )
    return pdf_path


# ---------------------------------------------------------------------------
# HTML 脚手架
# ---------------------------------------------------------------------------

ASCII_FONT = (
    '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", '
    '"Source Han Sans SC", "Noto Sans CJK SC", -apple-system, "Segoe UI", '
    '"Helvetica Neue", Arial, sans-serif'
)

DOC_CSS = """
@page { size: A4; margin: 20mm 18mm; }
* { box-sizing: border-box; }
body {
  margin: 0; padding: 0;
  font-family: %(font)s;
  font-size: 14px; line-height: 1.75; color: #23262b;
  -webkit-font-smoothing: antialiased;
}
.wrap { max-width: 780px; margin: 0 auto; padding: 8px 4px 40px; }
h1, h2, h3, h4, h5, h6 { line-height: 1.35; margin: 1.4em 0 .55em; font-weight: 650; }
h1 { font-size: 24px; border-bottom: 2px solid #2f6fd0; padding-bottom: .3em; }
h2 { font-size: 20px; border-bottom: 1px solid #e3e6ec; padding-bottom: .25em; }
h3 { font-size: 17px; }
h4 { font-size: 15px; }
h5, h6 { font-size: 14px; color: #5b6270; }
p { margin: .7em 0; }
ul, ol { margin: .7em 0; padding-left: 1.9em; }
li { margin: .28em 0; }
blockquote {
  margin: 1em 0; padding: .6em 1em; border-left: 3px solid #2f6fd0;
  background: #f5f7fb; color: #4a5160; border-radius: 0 4px 4px 0;
}
code {
  font-family: "SF Mono", Menlo, Consolas, "Courier New", monospace;
  font-size: .9em; background: #f1f3f7; padding: .12em .38em; border-radius: 3px;
}
pre {
  background: #f7f8fa; border: 1px solid #e3e6ec; border-radius: 6px;
  padding: .8em 1em; overflow-x: auto;
}
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%%; margin: 1em 0; font-size: 13px; }
th, td { border: 1px solid #d8dce4; padding: .5em .7em; text-align: left; vertical-align: top; }
th { background: #f2f5fa; font-weight: 650; }
hr { border: none; border-top: 1px solid #e3e6ec; margin: 1.8em 0; }
img { max-width: 100%%; height: auto; }
a { color: #2f6fd0; }
.pagebreak { page-break-after: always; break-after: page; }
.foot { margin-top: 3em; padding-top: .8em; border-top: 1px solid #e3e6ec;
        color: #9aa1ad; font-size: 11px; }
""" % {"font": ASCII_FONT}


def esc(s) -> str:
    return _html.escape(str(s), quote=True)


def wrap_html(title: str, body: str, css: str | None = None) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        f"<title>{esc(title)}</title>\n"
        f"<style>{css if css is not None else DOC_CSS}</style>\n"
        "</head>\n<body>\n<div class=\"wrap\">\n"
        f"{body}\n"
        "</div>\n</body>\n</html>\n"
    )


def runs_to_html(runs) -> str:
    out = []
    for r in runs or []:
        t = esc(r.get("text", ""))
        if not t:
            continue
        if r.get("code"):
            t = f"<code>{t}</code>"
        if r.get("bold"):
            t = f"<strong>{t}</strong>"
        if r.get("italic"):
            t = f"<em>{t}</em>"
        if r.get("link"):
            t = f'<a href="{esc(r["link"])}">{t}</a>'
        out.append(t)
    return "".join(out)


def render_list(items: list[dict]) -> str:
    """把同级/嵌套的列表项渲染成正确的 <ul>/<ol> 树。

    items 是 mdlite 摊平后的项列表，每项带 level。嵌套列表要落在父 <li> 内部，
    所以得跟踪「当前 <li> 是否还开着」。
    """
    out: list[str] = []
    stack: list[dict] = []

    for it in items:
        lvl = int(it.get("level", 0))
        tag = "ol" if it.get("ordered") else "ul"
        body = runs_to_html(it.get("runs") or [])

        while stack and lvl < stack[-1]["level"]:
            fr = stack.pop()
            if fr["li_open"]:
                out.append("</li>")
            out.append(f"</{fr['tag']}>")

        if not stack:
            out.append(f"<{tag}>")
            stack.append({"level": lvl, "tag": tag, "li_open": False})
        elif lvl > stack[-1]["level"]:
            # 子列表，直接开在父 <li> 里面，父 li 先不闭合
            out.append(f"<{tag}>")
            stack.append({"level": lvl, "tag": tag, "li_open": False})
        else:
            top = stack[-1]
            if top["tag"] != tag:
                if top["li_open"]:
                    out.append("</li>")
                out.append(f"</{top['tag']}>")
                stack.pop()
                out.append(f"<{tag}>")
                stack.append({"level": lvl, "tag": tag, "li_open": False})
            elif top["li_open"]:
                out.append("</li>")
                top["li_open"] = False

        out.append(f"<li>{body}")
        stack[-1]["li_open"] = True

    while stack:
        fr = stack.pop()
        if fr["li_open"]:
            out.append("</li>")
        out.append(f"</{fr['tag']}>")
    return "".join(out)


def blocks_to_html(blocks: list[dict]) -> str:
    """mdlite 的 block 列表 -> HTML 片段。连续 list 项自动并成一个列表。"""
    out: list[str] = []
    i = 0
    n = len(blocks)
    while i < n:
        b = blocks[i]
        t = b["type"]

        if t == "list":
            j = i
            items = []
            while j < n and blocks[j]["type"] == "list":
                items.append(blocks[j])
                j += 1
            out.append(render_list(items))
            i = j
            continue

        if t == "heading":
            lv = max(1, min(6, b["level"]))
            out.append(f"<h{lv}>{runs_to_html(b.get('runs'))}</h{lv}>")
        elif t == "para":
            out.append(f"<p>{runs_to_html(b.get('runs'))}</p>")
        elif t == "code":
            out.append(f"<pre><code>{esc(b['text'])}</code></pre>")
        elif t == "quote":
            out.append(f"<blockquote>{esc(b['text'])}</blockquote>")
        elif t == "hr":
            out.append("<hr>")
        elif t == "table":
            th = "".join(f"<th>{esc(c)}</th>" for c in b["header"])
            tr = "".join(
                "<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>"
                for row in b["rows"]
            )
            out.append(
                f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"
            )
        elif t == "pagebreak":
            out.append('<div class="pagebreak"></div>')
        i += 1
    return "\n".join(out)


def md_to_html(md: str, title: str = "") -> str:
    import mdlite

    return wrap_html(title, blocks_to_html(mdlite.parse(md)))


# ---------------------------------------------------------------------------
# 文本编码
# ---------------------------------------------------------------------------


def detect_text_encoding(raw: bytes) -> str:
    """中文 CSV 十有八九不是 UTF-8。先试 BOM，再试 utf-8，最后交给 chardet。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        import chardet

        guess = chardet.detect(raw[:200000]) or {}
        if guess.get("encoding"):
            return guess["encoding"]
    except Exception:
        pass
    return "gb18030"


def read_text_auto(p: Path) -> str:
    raw = Path(p).read_bytes()
    return raw.decode(detect_text_encoding(raw), errors="replace")


def strip_ext(name: str) -> str:
    return re.sub(r"\.[^.]+$", "", str(name))
