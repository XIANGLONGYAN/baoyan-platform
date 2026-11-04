#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Excel导出脚本
按用户指定时间段导出成果汇总表
"""

import os
import sys
from datetime import datetime
from typing import Dict, List
from pathlib import Path

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import load_json, TYPE_ORDER


def filter_achievements(data: Dict, start_date: str, end_date: str) -> List[Dict]:
    """
    按时间筛选成果
    """
    filtered = []
    for achievement in data.get("achievements", []):
        date_parsed = achievement.get("date_parsed", "")
        if not date_parsed:
            continue
        if start_date <= date_parsed <= end_date:
            filtered.append(achievement)
    return filtered


def sort_achievements(achievements: List[Dict]) -> List[Dict]:
    """
    按类型排序：荣誉表彰 → 聘书 → 讲座 → 公开课 → 课题 → 论文 → 命题 → 教学比赛 → 指导教师 → 指导学生 → 继续教育 → 校本课程 → 其他
    同类型按时间倒序（近期到以前）
    """

    def sort_key(a):
        type_order = TYPE_ORDER.get(a.get("type", ""), 99)
        date = a.get("date_parsed", "0000-00-00")
        return (type_order, date)

    # 先按类型排序，同类型内按时间倒序
    sorted_list = sorted(achievements, key=sort_key)

    # 同类型内按时间倒序
    result = []
    current_type = None
    current_group = []

    for a in sorted_list:
        atype = a.get("type", "")
        if atype != current_type:
            if current_group:
                # 当前组按时间倒序
                current_group.sort(
                    key=lambda x: x.get("date_parsed", "0000-00-00"), reverse=True
                )
                result.extend(current_group)
            current_type = atype
            current_group = [a]
        else:
            current_group.append(a)

    # 处理最后一组
    if current_group:
        current_group.sort(
            key=lambda x: x.get("date_parsed", "0000-00-00"), reverse=True
        )
        result.extend(current_group)

    return result


def export_excel(
    workspace: str, start_date: str, end_date: str, output_path: str
) -> Dict:
    """
    导出成果汇总Excel

    Args:
        workspace: 工作区路径
        start_date: 开始日期 YYYY-MM-DD
        end_date: 结束日期 YYYY-MM-DD
        output_path: 输出Excel路径

    Returns:
        结果字典
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return {"success": False, "error": "openpyxl未安装"}

    json_path = os.path.join(workspace, ".achievements", "achievements.json")

    if not os.path.exists(json_path):
        return {"success": False, "error": "成果数据不存在，请先同步"}

    # 加载数据
    data = load_json(json_path)

    # 筛选成果
    achievements = filter_achievements(data, start_date, end_date)

    if not achievements:
        return {"success": False, "error": "指定时间范围内没有成果"}

    # 排序
    achievements = sort_achievements(achievements)

    # 创建Excel
    wb = openpyxl.Workbook()

    # ========== 封面页 ==========
    ws_cover = wb.active
    ws_cover.title = "封面"

    # 标题
    ws_cover["A5"] = "成果汇总表"
    ws_cover["A5"].font = Font(name="黑体", size=24, bold=True)
    ws_cover["A5"].alignment = Alignment(horizontal="center")
    ws_cover.merge_cells("A5:F5")

    # 时间范围
    time_range = f"{start_date[:7]} - {end_date[:7]}"
    ws_cover["A7"] = f"时间范围：{time_range}"
    ws_cover["A7"].font = Font(size=14)
    ws_cover["A7"].alignment = Alignment(horizontal="center")
    ws_cover.merge_cells("A7:F7")

    # 导出时间
    ws_cover["A9"] = f"导出时间：{datetime.now().strftime('%Y年%m月%d日')}"
    ws_cover["A9"].font = Font(size=12)
    ws_cover["A9"].alignment = Alignment(horizontal="center")
    ws_cover.merge_cells("A9:F9")

    # 成果总数
    ws_cover["A11"] = f"成果总数：{len(achievements)}项"
    ws_cover["A11"].font = Font(size=12)
    ws_cover["A11"].alignment = Alignment(horizontal="center")
    ws_cover.merge_cells("A11:F11")

    # 设置列宽
    for col in "ABCDEF":
        ws_cover.column_dimensions[col].width = 15

    # ========== 明细表 ==========
    ws_detail = wb.create_sheet("明细表")

    # 表头
    headers = ["序号", "类型", "标题", "日期", "主办单位", "级别", "获奖等级", "备注"]
    ws_detail.append(headers)

    # 表头样式
    header_fill = PatternFill(
        start_color="366092", end_color="366092", fill_type="solid"
    )
    header_font = Font(bold=True, color="FFFFFF", name="微软雅黑", size=11)
    for col in range(1, len(headers) + 1):
        cell = ws_detail.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 数据
    for i, a in enumerate(achievements, 1):
        row = [
            i,
            a.get("type", ""),
            a.get("title", ""),
            a.get("date", ""),
            a.get("organizer", ""),
            a.get("level", ""),
            a.get("award", ""),
            a.get("note", ""),
        ]
        ws_detail.append(row)

    # 设置列宽
    col_widths = [6, 12, 50, 12, 30, 10, 12, 30]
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

    # 标题
    ws_summary["A1"] = "成果统计汇总"
    ws_summary["A1"].font = Font(bold=True, size=16)
    ws_summary.merge_cells("A1:D1")

    # 按类型统计
    ws_summary["A3"] = "按类型统计"
    ws_summary["A3"].font = Font(bold=True, size=12)
    ws_summary["A4"] = "类型"
    ws_summary["B4"] = "数量"

    type_counts = {}
    for a in achievements:
        t = a.get("type", "其他")
        type_counts[t] = type_counts.get(t, 0) + 1

    # 按TYPE_ORDER排序
    sorted_types = sorted(type_counts.keys(), key=lambda x: TYPE_ORDER.get(x, 99))

    row = 5
    for t in sorted_types:
        ws_summary[f"A{row}"] = t
        ws_summary[f"B{row}"] = type_counts[t]
        row += 1

    ws_summary[f"A{row}"] = "总计"
    ws_summary[f"B{row}"] = len(achievements)
    ws_summary[f"A{row}"].font = Font(bold=True)

    # 按级别统计
    ws_summary["D3"] = "按级别统计"
    ws_summary["D3"].font = Font(bold=True, size=12)
    ws_summary["D4"] = "级别"
    ws_summary["E4"] = "数量"

    level_counts = {}
    for a in achievements:
        l = a.get("level", "其他")
        level_counts[l] = level_counts.get(l, 0) + 1

    # 级别排序
    level_order = ["国家级", "省级", "CN论文", "市级", "县级", "校级", "其他"]
    sorted_levels = sorted(
        level_counts.keys(),
        key=lambda x: level_order.index(x) if x in level_order else 999,
    )

    row = 5
    for l in sorted_levels:
        ws_summary[f"D{row}"] = l
        ws_summary[f"E{row}"] = level_counts[l]
        row += 1

    # 设置列宽
    for col in "ABCDE":
        ws_summary.column_dimensions[col].width = 12

    # 保存
    wb.save(output_path)

    return {
        "success": True,
        "output_path": output_path,
        "total_achievements": len(achievements),
        "time_range": time_range,
    }


def main():
    """主函数"""
    if len(sys.argv) < 5:
        print(
            "用法: python export_excel.py <工作区路径> <开始日期> <结束日期> <输出路径>"
        )
        print("日期格式: YYYY-MM-DD")
        sys.exit(1)

    workspace = sys.argv[1]
    start_date = sys.argv[2]
    end_date = sys.argv[3]
    output_path = sys.argv[4]

    result = export_excel(workspace, start_date, end_date, output_path)

    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
