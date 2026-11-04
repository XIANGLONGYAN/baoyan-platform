"""确保依赖装在受管理 venv 中，并打印 venv 解释器绝对路径。

用法（在 SKILL.md Phase 5 中调用）：
    PY=$(python scripts/ensure_env.py)
    $PY scripts/md_to_docx.py 输入.md 输出.docx

设计原则（对齐 prism-style-plot 的 ensure_env）：
  1. 依赖齐全时秒退，返回已建好的 venv 解释器路径，避免反复重装。
  2. venv 路径从 sys.executable 动态推导，不硬编码用户名，跨机器可移植。
  3. 判定"装没装"一律用 venv 解释器本身，绝不用基础解释器误报。
"""
import subprocess
import sys
import pathlib

# pip 安装名 → import 顶层模块名（python-docx 的导入名是 docx，不是 python-docx）
DEPS = ["python-docx", "scipy"]
IMPORT_NAMES = {"python-docx": "docx", "scipy": "scipy"}


def main():
    base = pathlib.Path(sys.executable)
    # 受管理结构：<root>/binaries/python/versions/<ver>/python[.exe]
    # 推导出：      <root>/binaries/python/envs/default
    versions_dir = base.parent.parent          # <root>/binaries/python/versions
    python_dir = versions_dir.parent           # <root>/binaries/python
    env_dir = python_dir / "envs" / "default"
    env_dir.mkdir(parents=True, exist_ok=True)

    if sys.platform.startswith("win"):
        venv_py = env_dir / "Scripts" / "python.exe"
    else:
        venv_py = env_dir / "bin" / "python"

    if not venv_py.exists():
        subprocess.run([str(base), "-m", "venv", str(env_dir)], check=True)

    # 用 venv 自己的解释器检查依赖
    check = "import importlib; " + ",".join(
        f"importlib.import_module({IMPORT_NAMES[d]!r})" for d in DEPS
    )
    rc = subprocess.run([str(venv_py), "-c", check], capture_output=True).returncode
    if rc != 0:
        subprocess.run([str(venv_py), "-m", "pip", "install", "--quiet", *DEPS], check=True)

    # 再次确认，避免 pip 后仍未装上的情况
    rc = subprocess.run([str(venv_py), "-c", check], capture_output=True).returncode
    if rc != 0:
        sys.stderr.write("依赖安装后仍无法导入，请检查网络或 py 版本。\n")
        sys.exit(1)

    print(str(venv_py))


if __name__ == "__main__":
    main()
