#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mlx-finetune 环境自检 / 安装脚本

用法：
    python3 install.py --doctor        # 只检查，不改动任何环境（默认）
    python3 install.py                 # 检查 + 尝试安装缺失依赖

设计原则（跨平台）：
    - 不擅自改用户系统；只在显式允许时尝试 pip install
    - 检测当前 python 是否具备 mlx-lm / pandas / openpyxl / requests
    - 按平台打印对应的安装命令，让用户自己决定怎么装
"""

import argparse
import importlib.util
import shutil
import sys


def have(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


def main():
    ap = argparse.ArgumentParser(description="mlx-finetune 环境自检")
    ap.add_argument("--doctor", action="store_true",
                    help="只检查不安装（默认行为，加不加都一样安全）")
    ap.add_argument("--install", action="store_true",
                    help="允许尝试 pip install 缺失的包")
    args = ap.parse_args()

    print("=" * 56)
    print("  mlx-finetune 环境自检")
    print("=" * 56)

    checks = []
    # 1) mlx-lm（训练与推理）
    mlx = have("mlx_lm")
    checks.append(("mlx-lm (训练/推理)", mlx,
                   "pip3 install \"mlx-lm[train]\"   # Apple Silicon 专用"))
    # 2) pandas / openpyxl / requests（造数据脚本依赖）
    checks.append(("pandas", have("pandas"),
                   "pip3 install pandas"))
    checks.append(("openpyxl", have("openpyxl"),
                   "pip3 install openpyxl"))
    checks.append(("requests", have("requests"),
                   "pip3 install requests"))

    all_ok = True
    for name, ok, hint in checks:
        mark = "[OK]" if ok else "[缺失]"
        print(f"  {mark}  {name}")
        if not ok:
            all_ok = False
            print(f"          → {hint}")

    print("-" * 56)

    if all_ok:
        print("  环境就绪，可以直接开始训练流程。")
        return

    # 缺失时给出平台化安装建议
    print("  缺少上述依赖。按你的平台选择安装方式：")
    print("  • macOS / Linux：")
    print("      pip3 install \"mlx-lm[train]\" pandas openpyxl requests")
    print("  • 建议装进虚拟环境（避免污染系统）：")
    print("      python3 -m venv .venv && source .venv/bin/activate")
    print("      pip install \"mlx-lm[train]\" pandas openpyxl requests")
    print("  • Windows：mlx-lm 仅支持 Apple Silicon，Windows 请改用")
    print("      LLama-Factory / unsloth（同样消费 messages 格式数据）")

    if args.install:
        print("-" * 56)
        print("  正在尝试安装（仅在当前 python 环境内，不改系统全局）...")
        try:
            import subprocess
            subprocess.check_call([sys.executable, "-m", "pip", "install",
                                  "mlx-lm[train]", "pandas", "openpyxl", "requests"])
            print("  安装完成，请重新运行 --doctor 确认。")
        except Exception as e:
            print(f"  安装失败：{e}")
            print("  请按上面的命令手动安装。")
    else:
        print("-" * 56)
        print("  本次未改动任何环境（默认 --doctor）。需要自动安装请加 --install")


if __name__ == "__main__":
    main()
