#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文件重命名脚本
根据成果信息生成规范文件名，批量重命名工作区文件

命名格式：日期_类型-级别-标题.扩展名
论文特殊：标题后备注期刊名，如 2024-02-05_论文-CN论文-标题（期刊名）.pdf
"""

import os
import sys
import re
from typing import Dict, List, Tuple, Optional
from pathlib import Path

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import load_json, save_json, ACHIEVEMENT_TYPES


def generate_new_filename(achievement: Dict, original_extension: str) -> str:
    """
    根据成果信息生成规范文件名

    格式：日期_类型-级别-标题.扩展名
    论文特殊：日期_论文-CN论文-标题（期刊名）.扩展名
    """
    # 日期
    date_parsed = achievement.get("date_parsed", "")
    if date_parsed:
        # 有具体日期用完整日期，否则用年月
        if len(date_parsed) >= 10 and not date_parsed.endswith("-01"):
            date_str = date_parsed
        elif len(date_parsed) >= 7:
            date_str = date_parsed[:7]
        else:
            date_str = date_parsed
    else:
        date_str = achievement.get("date", "")

    # 类型
    ach_type = achievement.get("type", "其他")

    # 级别
    level = achievement.get("level", "")
    # 论文特殊处理：有公开发表 -> CN论文
    if ach_type == "论文" and level == "CN论文":
        level_str = "CN论文"
    elif level and level != "校级":
        level_str = level
    else:
        level_str = ""

    # 标题
    title = achievement.get("title", "未识别标题")
    # 清理标题中的非法文件名字符
    title = re.sub(r'[<>:"/\\|?*]', "", title)
    # 限制标题长度
    if len(title) > 50:
        title = title[:50]

    # 组装文件名
    parts = [date_str, ach_type]
    if level_str:
        parts.append(level_str)
    name_core = "-".join(parts)
    # date 和 type 之间用 _ 分隔
    filename = f"{date_str}_{ach_type}"
    if level_str:
        filename += f"-{level_str}"
    filename += f"-{title}"

    # 论文特殊：标题后备注期刊名
    if ach_type == "论文":
        journal = achievement.get("journal", "")
        if journal:
            filename += f"({journal})"

    filename += original_extension
    return filename


def check_filename_conflict(
    workspace: str, new_filename: str, old_filename: str
) -> str:
    """
    检查文件名冲突，如果冲突则添加后缀 _2, _3 等
    """
    if new_filename == old_filename:
        return new_filename

    filepath = os.path.join(workspace, new_filename)
    if not os.path.exists(filepath):
        return new_filename

    # 文件名冲突，添加后缀
    name, ext = os.path.splitext(new_filename)
    counter = 2
    while True:
        candidate = f"{name}_{counter}{ext}"
        candidate_path = os.path.join(workspace, candidate)
        if not os.path.exists(candidate_path) or candidate == old_filename:
            return candidate
        counter += 1


def generate_rename_plan(
    workspace: str, json_path: str
) -> List[Dict]:
    """
    生成重命名计划

    返回：[{old, new, achievement_id, status}]
    """
    data = load_json(json_path)
    files = data.get("files", {})
    achievements = data.get("achievements", [])

    # 建立文件名到成果的映射
    ach_by_file = {}
    for ach in achievements:
        source_file = ach.get("source_file", "")
        if source_file:
            ach_by_file[source_file] = ach

    plan = []
    for filename, file_info in files.items():
        ach = ach_by_file.get(filename)
        if not ach:
            # 没有对应的成果记录，跳过
            plan.append(
                {
                    "old": filename,
                    "new": filename,
                    "achievement_id": None,
                    "status": "no_achievement",
                    "message": "无对应成果记录，跳过",
                }
            )
            continue

        # 已经重命名过且文件名已符合规范
        existing_new = file_info.get("new_filename", "")
        if existing_new and existing_new == filename:
            plan.append(
                {
                    "old": filename,
                    "new": filename,
                    "achievement_id": ach.get("id", ""),
                    "status": "already_renamed",
                    "message": "已重命名，跳过",
                }
            )
            continue

        # 生成新文件名
        ext = os.path.splitext(filename)[1]
        new_filename = generate_new_filename(ach, ext)

        # 检查冲突
        new_filename = check_filename_conflict(
            workspace, new_filename, filename
        )

        if new_filename == filename:
            plan.append(
                {
                    "old": filename,
                    "new": filename,
                    "achievement_id": ach.get("id", ""),
                    "status": "no_change",
                    "message": "文件名无需修改",
                }
            )
        else:
            plan.append(
                {
                    "old": filename,
                    "new": new_filename,
                    "achievement_id": ach.get("id", ""),
                    "status": "pending",
                    "message": "待重命名",
                }
            )

    return plan


def print_rename_plan(plan: List[Dict]):
    """打印重命名计划"""
    pending = [p for p in plan if p["status"] == "pending"]
    if not pending:
        print("[OK] 无文件需要重命名")
        return

    print(f"\n[!] 发现 {len(pending)} 个文件需要重命名\n")
    print("+" + "-" * 70 + "+")
    print(f"| {'原文件名':<30} | {'新文件名':<30} |")
    print("+" + "-" * 70 + "+")

    for item in pending:
        old = item["old"]
        new = item["new"]
        # 截断过长的文件名
        old_display = (old[:27] + "...") if len(old) > 30 else old.ljust(30)
        new_display = (new[:27] + "...") if len(new) > 30 else new.ljust(30)
        print(f"| {old_display} | {new_display} |")

    print("+" + "-" * 70 + "+")


def execute_rename(
    workspace: str, json_path: str, plan: List[Dict]
) -> Tuple[int, int, List[Dict]]:
    """
    执行重命名计划

    返回：(成功数, 失败数, 失败列表)
    """
    data = load_json(json_path)
    files = data.get("files", {})
    achievements = data.get("achievements", [])

    # 建立成果ID到成果的映射
    ach_by_id = {ach.get("id", ""): ach for ach in achievements}

    success_count = 0
    fail_count = 0
    failed = []

    for item in plan:
        if item["status"] != "pending":
            continue

        old_filename = item["old"]
        new_filename = item["new"]
        old_path = os.path.join(workspace, old_filename)
        new_path = os.path.join(workspace, new_filename)

        try:
            os.rename(old_path, new_path)
            success_count += 1

            # 更新 files 记录
            if old_filename in files:
                file_info = files.pop(old_filename)
                file_info["new_filename"] = new_filename
                files[new_filename] = file_info

            # 更新 achievements 中的 source_file
            ach_id = item.get("achievement_id", "")
            if ach_id and ach_id in ach_by_id:
                ach_by_id[ach_id]["source_file"] = new_filename

        except Exception as e:
            fail_count += 1
            failed.append(
                {"filename": old_filename, "error": str(e)}
            )

    # 保存更新后的 JSON
    data["files"] = files
    data["achievements"] = list(ach_by_id.values())
    data["meta"]["last_rename_batch"] = os.path.basename(json_path)
    save_json(json_path, data)

    return success_count, fail_count, failed


def main():
    """命令行入口"""
    if len(sys.argv) < 2:
        print("用法: python rename.py <workspace> [--plan|--execute]")
        print("  --plan     仅生成重命名计划（默认）")
        print("  --execute  执行重命名")
        sys.exit(1)

    workspace = sys.argv[1]
    mode = "--execute" if len(sys.argv) > 2 and sys.argv[2] == "--execute" else "--plan"

    json_path = os.path.join(workspace, ".achievements", "achievements.json")
    if not os.path.exists(json_path):
        print(f"[ERROR] 数据库不存在: {json_path}")
        sys.exit(1)

    print(f"工作区: {workspace}")
    print(f"模式: {'执行重命名' if mode == '--execute' else '生成计划'}")

    plan = generate_rename_plan(workspace, json_path)
    print_rename_plan(plan)

    if mode == "--execute":
        success, fail, failed = execute_rename(workspace, json_path, plan)
        print(f"\n重命名完成: 成功 {success} 个, 失败 {fail} 个")
        if failed:
            print("失败列表:")
            for item in failed:
                print(f"  {item['filename']}: {item['error']}")


if __name__ == "__main__":
    main()
