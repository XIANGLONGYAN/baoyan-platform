#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
数据同步脚本
更新JSON并同步生成Excel
"""

import os
import sys
from datetime import datetime
from typing import Dict, List

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import (
    load_json,
    save_json,
    init_achievements_json,
    ACHIEVEMENT_TYPES,
    TYPE_ORDER,
    generate_achievement_id,
)


def update_json_with_new_files(
    json_path: str, new_files: List[Dict], extracted_data: List[Dict]
) -> Dict:
    """
    更新JSON：添加新文件和成果

    Args:
        json_path: JSON文件路径
        new_files: 新文件列表
        extracted_data: 提取的成果数据列表

    Returns:
        更新后的JSON数据
    """
    data = load_json(json_path)

    # 添加文件记录
    for file_info in new_files:
        file_name = file_info["name"]
        data["files"][file_name] = {
            "hash": file_info["hash"],
            "size": file_info["size"],
            "modified": file_info["modified"],
            "status": "extracted",
            "achievements": [],
        }

    # 添加成果记录
    existing_ids = [a["id"] for a in data.get("achievements", [])]

    for achievement in extracted_data:
        # 生成唯一ID（确保不重复）
        if "id" not in achievement or achievement["id"] in existing_ids:
            achievement["id"] = generate_achievement_id(existing_ids)

        # 更新时间戳
        achievement["created_at"] = datetime.now().isoformat()
        achievement["modified_at"] = datetime.now().isoformat()

        # 添加到成果列表
        data["achievements"].append(achievement)
        existing_ids.append(achievement["id"])  # 更新已用ID列表

        # 更新文件的成果关联
        source_file = achievement.get("source_file")
        if source_file and source_file in data["files"]:
            data["files"][source_file]["achievements"].append(achievement["id"])

    # 更新元数据
    data["meta"]["last_scan"] = datetime.now().isoformat()
    data["meta"]["total_achievements"] = len(data["achievements"])

    # 保存JSON
    save_json(json_path, data)

    # 自动同步到Excel
    excel_path = json_path.replace("achievements.json", "achievements.xlsx")
    generate_excel(data, excel_path)

    return data


def update_json_with_modified_files(
    json_path: str, modified_files: List[Dict], extracted_data: List[Dict]
) -> Dict:
    """
    更新JSON：处理修改的文件
    删除旧成果，添加新成果
    """
    data = load_json(json_path)

    for file_info in modified_files:
        file_name = file_info["name"]

        # 获取旧的成果ID列表
        old_achievement_ids = data["files"].get(file_name, {}).get("achievements", [])

        # 删除旧成果
        data["achievements"] = [
            a for a in data["achievements"] if a["id"] not in old_achievement_ids
        ]

        # 更新文件记录
        data["files"][file_name] = {
            "hash": file_info["hash"],
            "size": file_info["size"],
            "modified": file_info["modified"],
            "status": "extracted",
            "achievements": [],
        }

    # 添加新成果
    existing_ids = [a["id"] for a in data.get("achievements", [])]

    for achievement in extracted_data:
        # 生成唯一ID（确保不重复）
        if "id" not in achievement or achievement["id"] in existing_ids:
            achievement["id"] = generate_achievement_id(existing_ids)

        achievement["created_at"] = datetime.now().isoformat()
        achievement["modified_at"] = datetime.now().isoformat()
        data["achievements"].append(achievement)
        existing_ids.append(achievement["id"])  # 更新已用ID列表

        source_file = achievement.get("source_file")
        if source_file and source_file in data["files"]:
            data["files"][source_file]["achievements"].append(achievement["id"])

    # 更新元数据
    data["meta"]["last_scan"] = datetime.now().isoformat()
    data["meta"]["total_achievements"] = len(data["achievements"])

    # 保存JSON
    save_json(json_path, data)

    # 自动同步到Excel
    excel_path = json_path.replace("achievements.json", "achievements.xlsx")
    generate_excel(data, excel_path)

    return data


def remove_deleted_files(json_path: str, deleted_file_names: List[str]) -> Dict:
    """
    更新JSON：移除已删除文件的记录
    注意：成果记录保留，只标记来源文件已删除
    """
    data = load_json(json_path)

    for file_name in deleted_file_names:
        if file_name in data["files"]:
            # 标记成果的来源文件已删除
            achievement_ids = data["files"][file_name].get("achievements", [])
            for aid in achievement_ids:
                for achievement in data["achievements"]:
                    if achievement["id"] == aid:
                        achievement["note"] = (
                            achievement.get("note", "") + " [来源文件已删除]"
                        ).strip()

            # 删除文件记录
            del data["files"][file_name]

    data["meta"]["last_scan"] = datetime.now().isoformat()

    # 保存JSON
    save_json(json_path, data)

    # 自动同步到Excel
    excel_path = json_path.replace("achievements.json", "achievements.xlsx")
    generate_excel(data, excel_path)

    return data


def generate_excel(data: Dict, output_path: str):
    """
    从JSON生成Excel文件
    包含明细表和汇总表
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("错误: openpyxl未安装")
        return False

    wb = openpyxl.Workbook()

    # ========== 明细表 ==========
    ws_detail = wb.active
    ws_detail.title = "明细表"

    # 表头
    headers = [
        "ID",
        "类型",
        "标题",
        "日期",
        "主办单位",
        "级别",
        "本人角色",
        "获奖等级",
        "备注",
        "来源文件",
    ]
    ws_detail.append(headers)

    # 表头样式
    header_fill = PatternFill(
        start_color="366092", end_color="366092", fill_type="solid"
    )
    header_font = Font(bold=True, color="FFFFFF")
    for col in range(1, len(headers) + 1):
        cell = ws_detail.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 数据
    for achievement in data.get("achievements", []):
        row = [
            achievement.get("id", ""),
            achievement.get("type", ""),
            achievement.get("title", ""),
            achievement.get("date", ""),
            achievement.get("organizer", ""),
            achievement.get("level", ""),
            achievement.get("role", ""),
            achievement.get("award", ""),
            achievement.get("note", ""),
            achievement.get("source_file", ""),
        ]
        ws_detail.append(row)

    # 设置列宽
    col_widths = [10, 12, 50, 15, 30, 10, 12, 12, 25, 30]
    for i, width in enumerate(col_widths, 1):
        ws_detail.column_dimensions[get_column_letter(i)].width = width

    # 边框
    thin = Side(style="thin")
    for row in ws_detail.iter_rows(min_row=2, max_row=ws_detail.max_row):
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    # 冻结首行
    ws_detail.freeze_panes = "A2"

    # ========== 汇总表 ==========
    ws_summary = wb.create_sheet("汇总表")

    # 按类型统计
    type_counts = {}
    for achievement in data.get("achievements", []):
        atype = achievement.get("type", "其他")
        type_counts[atype] = type_counts.get(atype, 0) + 1

    # 按级别统计
    level_counts = {}
    for achievement in data.get("achievements", []):
        level = achievement.get("level", "其他")
        level_counts[level] = level_counts.get(level, 0) + 1

    # 按年份统计
    year_counts = {}
    for achievement in data.get("achievements", []):
        date_parsed = achievement.get("date_parsed", "")
        if date_parsed:
            year = date_parsed[:4]
            year_counts[year] = year_counts.get(year, 0) + 1

    # 写入汇总表
    ws_summary["A1"] = "成果统计汇总"
    ws_summary["A1"].font = Font(bold=True, size=14)

    # 按类型
    ws_summary["A3"] = "按类型统计"
    ws_summary["A3"].font = Font(bold=True)
    ws_summary["A4"] = "类型"
    ws_summary["B4"] = "数量"

    # 按TYPE_ORDER排序，未在列表中的类型放最后
    sorted_types = sorted(type_counts.keys(), key=lambda x: TYPE_ORDER.get(x, 999))

    row = 5
    for atype in sorted_types:
        ws_summary[f"A{row}"] = atype
        ws_summary[f"B{row}"] = type_counts[atype]
        row += 1
    ws_summary[f"A{row}"] = "总计"
    ws_summary[f"B{row}"] = sum(type_counts.values())
    ws_summary[f"A{row}"].font = Font(bold=True)

    # 按级别
    ws_summary["D3"] = "按级别统计"
    ws_summary["D3"].font = Font(bold=True)
    ws_summary["D4"] = "级别"
    ws_summary["E4"] = "数量"

    # 级别排序：国家级 > 省级 > CN论文 > 市级 > 县级 > 校级 > 其他
    level_order = ["国家级", "省级", "CN论文", "市级", "县级", "校级", "其他"]
    sorted_levels = sorted(
        level_counts.keys(),
        key=lambda x: level_order.index(x) if x in level_order else 999,
    )

    row = 5
    for level in sorted_levels:
        ws_summary[f"D{row}"] = level
        ws_summary[f"E{row}"] = level_counts[level]
        row += 1

    # 按年份
    ws_summary["G3"] = "按年份统计"
    ws_summary["G3"].font = Font(bold=True)
    ws_summary["G4"] = "年份"
    ws_summary["H4"] = "数量"
    row = 5
    for year in sorted(year_counts.keys(), reverse=True):
        ws_summary[f"G{row}"] = year
        ws_summary[f"H{row}"] = year_counts[year]
        row += 1

    # 设置列宽
    for col in ["A", "B", "D", "E", "G", "H"]:
        ws_summary.column_dimensions[col].width = 12

    # 保存
    wb.save(output_path)
    return True


def sync_all(workspace: str) -> Dict:
    """
    同步所有数据：JSON → Excel
    """
    json_path = os.path.join(workspace, ".achievements", "achievements.json")
    excel_path = os.path.join(workspace, ".achievements", "achievements.xlsx")

    if not os.path.exists(json_path):
        print(f"错误: JSON文件不存在: {json_path}")
        return {"success": False, "error": "JSON文件不存在"}

    data = load_json(json_path)

    # 生成Excel
    success = generate_excel(data, excel_path)

    if success:
        return {
            "success": True,
            "json_path": json_path,
            "excel_path": excel_path,
            "total_achievements": data.get("meta", {}).get("total_achievements", 0),
        }
    else:
        return {"success": False, "error": "Excel生成失败"}


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("用法: python sync.py <工作区路径>")
        sys.exit(1)

    workspace = sys.argv[1]
    result = sync_all(workspace)

    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
