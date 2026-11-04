#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
学位论文标引审核工具 · 本地服务启动器

做三件事：环境自检 → 起本地服务（127.0.0.1）→ 自动打开浏览器。

用法：
    python start_server.py                      # 默认 8765 端口
    python start_server.py --port 9000
    python start_server.py --data-dir ../references   # 只是提示路径，也可在页面里填
    python start_server.py --check-only          # 只体检，不起服务
"""
import argparse
import os
import runpy
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "audit_tool.py")
DRIVER_URL = "https://www.microsoft.com/download/details.aspx?id=54920"


def check_env():
    """返回 (是否可启动, 是否有致命问题)"""
    fatal = False
    print("[1/2] 检查 Python 数据库驱动 pyodbc ...")
    try:
        import pyodbc
        print("      OK  pyodbc %s" % getattr(pyodbc, "version", "?"))
    except Exception as e:
        fatal = True
        print("      失败：%s" % e)
        print("      请先安装：pip install pyodbc")
        return False, fatal

    print("[2/2] 检查 Microsoft Access 驱动 ...")
    try:
        drv = [d for d in pyodbc.drivers() if "Microsoft Access Driver" in d]
    except Exception as e:
        drv = []
        print("      检查异常：%s" % e)
    if drv:
        print("      OK  %s" % drv[0])
    else:
        print("      未检测到 Microsoft Access 驱动 —— 服务能起，但导入 .mdb 会失败。")
        print("      装了 Office/Access，或与 Office 位数一致的 Access Database Engine 才有：")
        print("      %s" % DRIVER_URL)
    return True, fatal


def main():
    ap = argparse.ArgumentParser(description="学位论文标引审核工具 · 启动器")
    ap.add_argument("--port", type=int, default=8765, help="本地端口，默认 8765")
    ap.add_argument("--data-dir", default="", help="数据包所在目录（会在启动后提示填入页面）")
    ap.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--check-only", action="store_true", help="只做环境自检")
    a = ap.parse_args()

    print("=== 学位论文标引审核工具 ===")
    ok, fatal = check_env()
    if a.check_only:
        return 0 if ok else 1
    if fatal:
        print("\n环境未就绪，请先按上面提示装好 pyodbc。")
        return 1

    if a.data_dir:
        print("\n提示：数据包目录 = %s" % os.path.abspath(a.data_dir))

    os.environ["AUDIT_TOOL_LAUNCHED"] = "1"   # 经启动器放行主程序的防误触闸门
    sys.argv = ["audit_tool.py", "--port=%d" % a.port] + (["--no-browser"] if a.no_browser else [])
    print("\n启动中：http://127.0.0.1:%d/   （Ctrl+C 停止）\n" % a.port)
    runpy.run_path(TOOL, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
