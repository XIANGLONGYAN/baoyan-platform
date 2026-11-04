#!/usr/bin/env python3
"""
自安装脚本 — 检测/安装 Python 依赖，不绑定特定 AI 平台
用法：
  python install_deps.py            # 只检测
  python install_deps.py --install   # 检测 + 安装
  python install_deps.py --check     # 输出检测报告
"""
import importlib
import json
import os
import subprocess
import sys

DEPENDENCIES = {
    # 网络/PDF
    "requests": ("requests", ">=2.25.0"),
    "PyMuPDF": ("fitz", ">=1.23.0"),
    # 文本解析/文献
    "beautifulsoup4": ("bs4", ">=4.9.0"),
    "rapidfuzz": ("rapidfuzz", ">=2.0.0"),
    # 数据分析
    "openpyxl": ("openpyxl", ">=3.0.0"),
    "pandas": ("pandas", ">=1.3.0"),
    "numpy": ("numpy", ">=1.20.0"),
    "matplotlib": ("matplotlib", ">=3.4.0"),
    # 机器学习/知识图谱/绘图增强（卡21/22/06 选装）
    "scikit-learn": ("sklearn", ">=1.0.0"),   # 卡21 学术知识图谱、卡22 跨文献主题
    "networkx": ("networkx", ">=2.8.0"),       # 卡21 知识图谱构图
    "seaborn": ("seaborn", ">=0.12.0"),        # 卡06 数据可视化配色
    "python-docx": ("docx", ">=0.8.11"),        # format_paper.py 生成 Word 必装
}

def check_dep(pkg_name, mod_name, ver_req):
    """检查单个依赖"""
    try:
        mod = importlib.import_module(mod_name)
        version = getattr(mod, "__version__", "?")
        return {"status": "ok", "version": version}
    except ImportError:
        return {"status": "missing", "version": None}

def install_dep(pkg_name):
    """安装单个依赖"""
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", pkg_name, "-q"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except subprocess.CalledProcessError:
        return False

def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="依赖安装脚本")
    parser.add_argument("--install", action="store_true", help="检测并安装缺失依赖")
    parser.add_argument("--check", action="store_true", help="输出 JSON 检测报告")
    args = parser.parse_args(argv)

    report = {}
    all_ok = True

    print("📦 依赖检测:")
    print("=" * 40)

    for pkg_name, (mod_name, ver_req) in DEPENDENCIES.items():
        result = check_dep(pkg_name, mod_name, ver_req)
        report[pkg_name] = result

        if result["status"] == "ok":
            print(f"  ✅ {pkg_name} v{result['version']}")
        else:
            print(f"  ❌ {pkg_name} — 未安装")
            all_ok = False

    if args.install:
        if all_ok:
            print("\n✅ 所有依赖已就绪")
        else:
            print("\n📥 安装缺失依赖:")
            for pkg_name, (mod_name, ver_req) in DEPENDENCIES.items():
                if report[pkg_name]["status"] == "missing":
                    print(f"  → 安装 {pkg_name}...")
                    if install_dep(pkg_name):
                        print(f"    ✅ 完成")
                    else:
                        print(f"    ❌ 失败（请手动安装: pip install {pkg_name}）")
    else:
        if not all_ok:
            print(f"\n💡 安装缺失依赖: python {__file__} --install")

    if args.check:
        print(json.dumps(report, indent=2))

    return 0 if all_ok else 1

if __name__ == "__main__":
    sys.exit(main())
