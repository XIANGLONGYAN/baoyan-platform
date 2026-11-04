#!/usr/bin/env python3
"""办公指令台 · 公共层。

只管四件事：定位自身、认文件、定输出、打日志。
所有模块（doc / sheet / slide）都从这里取工具，不各自造轮子。
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 定位自身
# ---------------------------------------------------------------------------


def locate_skill_root() -> Path:
    """往上找第一个含 SKILL.md 的目录。

    刻意不数层数——目录层级一变（比如打包时拍平子包），数层数的写法会静默指错。
    """
    here = Path(__file__).resolve().parent
    for cand in (here, *here.parents):
        if (cand / "SKILL.md").is_file():
            return cand
    return here.parent  # 兜底：scripts/ 的上一层


SKILL_ROOT = locate_skill_root()
SCRIPTS = SKILL_ROOT / "scripts"
TEMPLATES = SKILL_ROOT / "templates"

# 默认输出目录。可用 OFC_OUTDIR 覆盖，或用 -o 显式指定。
DEFAULT_OUTDIR = Path(
    os.environ.get("OFC_OUTDIR") or (Path.home() / "Documents" / "office-kit-output")
)

# ---------------------------------------------------------------------------
# 扩展名
# ---------------------------------------------------------------------------

DOC_EXT = {".docx", ".doc", ".rtf", ".odt"}
DOCX_EXT = {".docx"}
SHEET_EXT = {".xlsx", ".xlsm", ".xltx", ".xls", ".csv", ".tsv"}
PPTX_EXT = {".pptx", ".ppt"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp"}

MODULE_EXT = {
    "doc": DOC_EXT,
    "sheet": SHEET_EXT,
    "slide": PPTX_EXT,
    "image": IMAGE_EXT,
}

MODULE_CN = {"doc": "文字", "sheet": "表格", "slide": "演示"}
MODULE_ICON = {"doc": "📄", "sheet": "📊", "slide": "📽"}


# ---------------------------------------------------------------------------
# 错误
# ---------------------------------------------------------------------------


class OfficeError(Exception):
    """可预期的业务错误。CLI 会把它渲染成一行可读提示，而不是 traceback。"""


# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------


class Log:
    """统一输出样式。面板会把这些行原样抓走当实时日志。"""

    def __init__(self, stream=None, quiet: bool = False):
        self.stream = stream or sys.stdout
        self.quiet = quiet
        self._n = 0

    def _emit(self, text: str) -> None:
        if not self.quiet:
            print(text, file=self.stream, flush=True)

    def head(self, text: str) -> None:
        self._emit(f"\n=== {text} ===")

    def step(self, text: str) -> None:
        self._n += 1
        self._emit(f"  [{self._n}] {text}")

    def ok(self, text: str = "") -> None:
        self._emit(f"      ✓ {text}" if text else "      ✓")

    def info(self, text: str) -> None:
        self._emit(f"      · {text}")

    def warn(self, text: str) -> None:
        self._emit(f"      ! {text}")

    def done(self, text: str) -> None:
        self._emit(f"\n完成：{text}")


# ---------------------------------------------------------------------------
# 文件与路径
# ---------------------------------------------------------------------------


def ensure_dir(p: Path) -> Path:
    p = Path(p).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def human_size(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if x < 1024 or unit == "GB":
            return f"{x:.0f} {unit}" if unit == "B" else f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} GB"


def expand_inputs(items, exts=None, *, name: str = "输入") -> list[Path]:
    """把「文件 / 目录 / 通配符」统一摊成一串文件。

    目录只扫一层，不做递归——办公场景里递归扫盘几乎总是误伤。
    """
    if isinstance(items, (str, Path)):
        items = [items]
    exts = {e.lower() for e in exts} if exts else None
    out: list[Path] = []
    seen: set[Path] = set()

    for raw in items:
        s = str(raw)
        p = Path(s).expanduser()
        cands: list[Path] = []
        if any(ch in s for ch in "*?["):
            import glob

            cands = [Path(x) for x in sorted(glob.glob(os.path.expanduser(s)))]
            if not cands:
                raise OfficeError(f"通配符没匹配到任何文件：{s}")
        elif p.is_dir():
            cands = sorted(
                q for q in p.iterdir() if q.is_file() and not q.name.startswith(".")
            )
            if exts:
                cands = [q for q in cands if q.suffix.lower() in exts]
            if not cands:
                raise OfficeError(f"目录里没有可用文件：{p}")
        elif p.is_file():
            cands = [p]
        else:
            raise OfficeError(f"{name}不存在：{p}")

        for q in cands:
            q = q.resolve()
            if exts and q.suffix.lower() not in exts:
                continue
            if q in seen:
                continue
            seen.add(q)
            out.append(q)

    if not out:
        raise OfficeError(f"没有有效的{name}。")
    return out


def out_file(out, default_name: str, outdir: Path | None = None) -> Path:
    """定输出文件。给了 -o 就用，但若 -o 是目录则把 default_name 塞进去。"""
    if out:
        p = Path(str(out)).expanduser()
        if p.is_dir() or str(out).endswith(("/", os.sep)):
            return ensure_dir(p) / default_name
        ensure_dir(p.parent)
        return p
    return ensure_dir(outdir or DEFAULT_OUTDIR) / default_name


def out_dir(out, default_name: str, outdir: Path | None = None) -> Path:
    """定输出目录（拆分类命令用）。"""
    if out:
        return ensure_dir(Path(str(out)).expanduser())
    return ensure_dir((outdir or DEFAULT_OUTDIR) / default_name)


def unique_path(p: Path) -> Path:
    """同名不覆盖，追加 -2 / -3。"""
    if not p.exists():
        return p
    stem, suf, i = p.stem, p.suffix, 2
    while True:
        q = p.with_name(f"{stem}-{i}{suf}")
        if not q.exists():
            return q
        i += 1


def safe_name(s: str, fallback: str = "未命名", limit: int = 60) -> str:
    """把任意文本变成安全的文件名。"""
    s = str(s).strip()
    s = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = s[:limit].strip(" .")
    return s or fallback


def open_in_finder(p: Path) -> None:
    """在访达/资源管理器里定位文件。仅做锦上添花，失败不报错。"""
    import subprocess

    try:
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", str(p)], check=False)
        elif os.name == "nt":
            subprocess.run(["explorer", "/select,", str(p)], check=False)
        else:
            subprocess.run(["xdg-open", str(p.parent)], check=False)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 文本
# ---------------------------------------------------------------------------

_NUMPY_LIKE = re.compile(r"^-?\d{1,3}(,\d{3})*(\.\d+)?$|^-?\d+(\.\d+)?$")


def to_number(s):
    """像数字就返回数字，否则原样。给表格用。"""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return s
    t = str(s).strip()
    if not t:
        return None
    if _NUMPY_LIKE.match(t.replace(" ", "")):
        try:
            return int(float(t.replace(",", "")))
        except ValueError:
            pass
    return s


def clip(s, n: int = 40) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"
