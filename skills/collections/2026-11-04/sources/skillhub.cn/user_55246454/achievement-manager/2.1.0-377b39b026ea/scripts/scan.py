#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
扫描工作区脚本
检测文件变化，返回新增、修改、删除的文件列表
"""

import os
import sys
from pathlib import Path
from typing import Dict, List, Tuple

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import (
    scan_directory,
    load_json,
    save_json,
    init_achievements_json,
    is_supported_file,
)


def detect_file_changes(workspace: str, json_path: str) -> Dict:
    """
    检测文件变化

    返回：
    {
        "new_files": [...],      # 新增文件
        "modified_files": [...], # 修改文件
        "deleted_files": [...],  # 删除文件
        "unchanged_files": [...] # 未变化文件
    }
    """
    # 确保目录存在
    achievements_dir = os.path.join(workspace, ".achievements")
    os.makedirs(achievements_dir, exist_ok=True)

    # 加载现有数据
    if os.path.exists(json_path):
        data = load_json(json_path)
    else:
        data = init_achievements_json(workspace)
        save_json(json_path, data)

    existing_files = data.get("files", {})

    # 扫描当前文件
    current_files = scan_directory(workspace)
    current_file_map = {f["name"]: f for f in current_files}

    # 检测变化
    new_files = []
    modified_files = []
    deleted_files = []
    unchanged_files = []

    # 检查新增和修改
    for file_info in current_files:
        file_name = file_info["name"]
        file_hash = file_info["hash"]

        if file_name not in existing_files:
            new_files.append(file_info)
        elif existing_files[file_name].get("hash") != file_hash:
            modified_files.append(file_info)
        else:
            unchanged_files.append(file_info)

    # 检查删除
    for file_name in existing_files:
        if file_name not in current_file_map:
            deleted_files.append({"name": file_name, "info": existing_files[file_name]})

    return {
        "new_files": new_files,
        "modified_files": modified_files,
        "deleted_files": deleted_files,
        "unchanged_files": unchanged_files,
        "total_current": len(current_files),
        "total_existing": len(existing_files),
    }


def print_changes_report(changes: Dict):
    """打印变化报告"""
    new_count = len(changes["new_files"])
    modified_count = len(changes["modified_files"])
    deleted_count = len(changes["deleted_files"])

    if new_count == 0 and modified_count == 0 and deleted_count == 0:
        print("[OK] 无文件变化")
        return

    print("\n[!] 发现文件变化\n")
    print("+" + "-" * 50 + "+")
    print("| 变化   | 文件名                         | 建议    |")
    print("+" + "-" * 50 + "+")

    for f in changes["new_files"]:
        name = f["name"][:28] + "..." if len(f["name"]) > 28 else f["name"].ljust(28)
        print(f"| 新增   | {name} | 提取信息 |")

    for f in changes["modified_files"]:
        name = f["name"][:28] + "..." if len(f["name"]) > 28 else f["name"].ljust(28)
        print(f"| 修改   | {name} | 重新提取 |")

    for f in changes["deleted_files"]:
        name = f["name"][:28] + "..." if len(f["name"]) > 28 else f["name"].ljust(28)
        print(f"| 删除   | {name} | 移除记录 |")

    print("+" + "-" * 50 + "+")


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("用法: python scan.py <工作区路径>")
        sys.exit(1)

    workspace = sys.argv[1]
    json_path = os.path.join(workspace, ".achievements", "achievements.json")

    if not os.path.isdir(workspace):
        print(f"错误: 工作区不存在: {workspace}")
        sys.exit(1)

    changes = detect_file_changes(workspace, json_path)
    print_changes_report(changes)

    # 输出JSON格式供AI解析
    print("\n--- JSON OUTPUT ---")
    import json

    print(json.dumps(changes, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
