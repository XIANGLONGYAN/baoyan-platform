#!/usr/bin/env python3
"""环境体检。

分两类结论，措辞上要分清——不然用户会以为「没装 LibreOffice」就是坏了：

    必须项  缺了就跑不起来（Python 版本、三个 office 库）
    加分项  缺了只是某些能力降级（LibreOffice 保真转换、Chrome 打 PDF）

`--fix` 只动必须项，加分项只提示怎么装，不替用户做决定。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SKILL_ROOT = Path(__file__).resolve().parent.parent
VENV = SKILL_ROOT / ".venv"
REQUIRED = [
    ("docx", "python-docx", "读写 Word"),
    ("openpyxl", "openpyxl", "读写 Excel"),
    ("pptx", "python-pptx", "读写 PPT"),
    ("PIL", "Pillow", "图片处理"),
    ("chardet", "chardet", "中文 CSV 编码探测"),
]

OK = "  \033[32m✓\033[0m"
BAD = "  \033[31m✗\033[0m"
INFO = "  \033[2m·\033[0m"
WARN = "  \033[33m!\033[0m"


def _venv_python() -> Path | None:
    for cand in (VENV / "bin" / "python", VENV / "Scripts" / "python.exe"):
        if cand.exists():
            return cand
    return None


def _missing(py: Path) -> list[str]:
    """在目标解释器里逐个 import，返回缺的模块名。"""
    mods = [m for m, _, _ in REQUIRED]
    script = (
        "import importlib\n"
        f"mods={mods!r}\n"
        "out=[]\n"
        "for m in mods:\n"
        "    try:\n"
        "        importlib.import_module(m)\n"
        "    except Exception:\n"
        "        out.append(m)\n"
        "print(','.join(out))\n"
    )
    try:
        r = subprocess.run(
            [str(py), "-c", script], capture_output=True, text=True, timeout=60
        )
        return [x for x in r.stdout.strip().split(",") if x]
    except Exception:
        return mods


def _create_venv() -> bool:
    sys_py = shutil.which("python3") or shutil.which("python")
    if not sys_py:
        print(f"{BAD} 找不到 python3，无法创建环境")
        return False
    print(f"\n{INFO} 创建独立环境：{VENV}")
    r = subprocess.run([sys_py, "-m", "venv", str(VENV)], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"{BAD} 创建失败：{r.stderr.strip()[:300]}")
        return False
    return True


def _pip_install(py: Path, pkgs: list[str]) -> bool:
    print(f"{INFO} 安装：" + "、".join(pkgs))
    # 刻意不升级 pip —— venv 里 pip 自升级会把 site-packages 写坏
    r = subprocess.run(
        [str(py), "-m", "pip", "install", "--no-input", "--quiet", *pkgs],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-6:]
        print(f"{BAD} 安装失败：")
        for line in tail:
            print(f"      {line}")
        return False
    return True


def run(fix: bool = False) -> int:
    print("\n办公指令台 · 环境体检")
    print("=" * 52)

    problems = 0

    # ---- Python 版本 ----
    print("\n[必须] 运行环境")
    v = sys.version_info
    if v >= (3, 9):
        print(f"{OK} Python {v.major}.{v.minor}.{v.micro}")
    else:
        print(f"{BAD} Python {v.major}.{v.minor} 太旧，需要 3.9 或更高")
        problems += 1

    py = _venv_python()
    if py:
        print(f"{OK} 独立环境 {VENV.relative_to(SKILL_ROOT)}")
    else:
        print(f"{WARN} 还没有独立环境，依赖会装到系统 Python 里")

    # ---- 依赖 ----
    print("\n[必须] 办公文档库")
    probe = py or Path(sys.executable)
    missing = _missing(probe)
    for mod, pkg, what in REQUIRED:
        if mod in missing:
            print(f"{BAD} {pkg:<12} 缺（{what}）")
        else:
            print(f"{OK} {pkg:<12} {what}")

    if missing:
        problems += 1
        if fix:
            if py is None and not _create_venv():
                return 1
            py = _venv_python() or probe
            pkgs = [pkg for mod, pkg, _ in REQUIRED if mod in missing]
            if not _pip_install(py, pkgs):
                return 1
            still = _missing(py)
            if still:
                print(f"{BAD} 仍有缺失：{','.join(still)}")
                return 1
            print(f"{OK} 依赖补齐完成")
            problems -= 1
        else:
            print(f"\n      跑一次  run.sh doctor --fix  就会自动装好")

    # ---- 加分项 ----
    print("\n[加分] 保真转换（缺了只是降级，不是坏了）")
    try:
        import convert

        so = convert.soffice()
    except Exception:
        so = None
    if so:
        print(f"{OK} LibreOffice  {so}")
        print(f"{INFO} PDF 导出走它，版式保真最高；也能读老 .doc / .xls / .ppt")
    else:
        print(f"{WARN} 没有 LibreOffice")
        print(f"{INFO} 影响：PDF 改走 HTML + Chrome 打印；老格式 .doc/.xls/.ppt 读不了")
        print(f"{INFO} 想要最高保真就装一个（免费）：https://www.libreoffice.org/download/")
        print(f"{INFO} 只想快速可用：装了 Chrome 也能出 PDF")

    try:
        import convert

        ch = convert.chrome()
    except Exception:
        ch = None
    if ch:
        print(f"{OK} Chrome / Chromium  {ch}")
    else:
        print(f"{WARN} 没有 Chrome / Chromium —— 没有 LibreOffice 时就没法出 PDF 了")

    # ---- 输出目录 ----
    print("\n[必须] 输出目录")
    try:
        import common

        out = common.DEFAULT_OUTDIR
        out.mkdir(parents=True, exist_ok=True)
        probe_file = out / ".ofc-write-test"
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink()
        print(f"{OK} {out} 可写")
    except Exception as e:
        print(f"{BAD} 输出目录不可写：{e}")
        problems += 1

    print("\n" + "=" * 52)
    if problems == 0:
        print("结论：可以正常使用。\n")
        print("下一步： run.sh ls     看全部命令")
        print("         run.sh panel  开窗口化面板\n")
        return 0
    print(f"结论：有 {problems} 项必须项没达标，跑 run.sh doctor --fix\n")
    return 1


if __name__ == "__main__":
    sys.exit(run(fix="--fix" in sys.argv))
