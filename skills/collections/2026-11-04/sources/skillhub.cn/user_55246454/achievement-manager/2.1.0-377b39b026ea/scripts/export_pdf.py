#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
PDF导出脚本
生成带目录的成果汇总PDF

新逻辑：
1. 收集素材PDF并统计页数（从1开始）
2. 生成内容PDF（带页码，从1开始）
3. 生成目录PDF（包含正确的页码）
4. 合并目录PDF和内容PDF
"""

import os
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from pathlib import Path

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import load_json, parse_time_range, TYPE_ORDER


def filter_achievements(data: Dict, start_date: str, end_date: str) -> List[Dict]:
    """
    按时间筛选成果
    """
    filtered = []

    for achievement in data.get("achievements", []):
        date_parsed = achievement.get("date_parsed", "")
        if not date_parsed:
            continue

        # 比较日期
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


def get_pdf_page_count(pdf_path: str) -> int:
    """
    获取PDF文件的页数
    """
    try:
        import fitz

        doc = fitz.open(pdf_path)
        page_count = len(doc)
        doc.close()
        return page_count
    except Exception as e:
        print(f"获取PDF页数错误: {e}")
        return 0


def generate_toc_pdf(
    achievements: List[Dict],
    page_info: List[Tuple[int, int]],
    time_range: str,
    output_path: str,
) -> bool:
    """
    生成目录页PDF

    Args:
        achievements: 成果列表
        page_info: 每项成果的页码信息 [(起始页码, 结束页码), ...]
        time_range: 时间范围
        output_path: 输出路径
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        print("错误: reportlab未安装")
        return False

    try:
        # 注册中文字体
        font_path = r"C:\Windows\Fonts\simhei.ttf"
        pdfmetrics.registerFont(TTFont("SimHei", font_path))

        # 创建样式
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "Title",
            parent=styles["Heading1"],
            fontName="SimHei",
            fontSize=20,
            alignment=1,  # 居中
            spaceAfter=30,
        )
        heading_style = ParagraphStyle(
            "Heading",
            parent=styles["Heading2"],
            fontName="SimHei",
            fontSize=14,
            spaceAfter=10,
            spaceBefore=10,
        )
        normal_style = ParagraphStyle(
            "Normal",
            parent=styles["Normal"],
            fontName="SimHei",
            fontSize=11,
            leading=18,
        )

        # 创建PDF
        doc = SimpleDocTemplate(output_path, pagesize=A4)
        story = []

        # 标题
        story.append(Paragraph("成果汇总目录", title_style))
        story.append(Paragraph(f"时间范围：{time_range}", normal_style))
        story.append(
            Paragraph(
                f"导出时间：{datetime.now().strftime('%Y年%m月%d日')}", normal_style
            )
        )
        story.append(Paragraph(f"成果总数：{len(achievements)}项", normal_style))
        story.append(Spacer(1, 1 * cm))

        # 按类型分组
        grouped = {}
        for achievement in achievements:
            atype = achievement.get("type", "其他")
            if atype not in grouped:
                grouped[atype] = []
            grouped[atype].append(achievement)

        # 创建成果ID到页码的映射
        achievement_pages = {}
        for i, achievement in enumerate(achievements):
            if i < len(page_info):
                achievement_pages[achievement.get("id", "")] = page_info[i]

        # 生成目录（按TYPE_ORDER顺序）
        type_counter = 1
        chinese_numerals = [
            "一",
            "二",
            "三",
            "四",
            "五",
            "六",
            "七",
            "八",
            "九",
            "十",
            "十一",
            "十二",
            "十三",
        ]

        sorted_types = sorted(grouped.keys(), key=lambda x: TYPE_ORDER.get(x, 99))

        for atype in sorted_types:
            items = grouped[atype]
            heading = f"{chinese_numerals[type_counter - 1]}、{atype}（{len(items)}项）"
            story.append(Paragraph(heading, heading_style))

            for i, item in enumerate(items, 1):
                title = item.get("title", "未知标题")
                level = item.get("level", "")
                aid = item.get("id", "")

                # 提取年月（如2026-02）
                date_parsed = item.get("date_parsed", "")
                year_month = date_parsed[:7] if date_parsed else ""

                # 页码信息
                page_data = achievement_pages.get(aid)
                page_info = ""
                if page_data:
                    start_page, end_page = page_data
                    if start_page == end_page:
                        page_info = f"（页码：{start_page}）"
                    else:
                        page_info = f"（页码：{start_page}-{end_page}）"

                # 成果详情行：序号 + 年月 + 等级 + 标题 + 页码
                detail_line = f"   {i}. {year_month} {level} {title}{page_info}"
                story.append(Paragraph(detail_line, normal_style))

                story.append(Spacer(1, 0.2 * cm))

            type_counter += 1

        # 生成PDF
        doc.build(story)
        return True

    except Exception as e:
        print(f"目录PDF生成错误: {e}")
        return False


def generate_content_pdf(
    content_pdfs: List[str],
    output_path: str,
) -> Tuple[bool, int]:
    """
    生成内容PDF（带页码，从1开始）
    所有页面调整为A4大小，保持原始方向

    Args:
        content_pdfs: 内容PDF路径列表
        output_path: 输出路径

    Returns:
        (success, total_pages): 是否成功，总页数
    """
    try:
        import fitz
        from reportlab.lib.pagesizes import A4
    except ImportError:
        print("错误: PyMuPDF或reportlab未安装")
        return False, 0

    try:
        a4_width, a4_height = A4  # 595.27 x 841.89 点

        # 创建内容PDF
        content_doc = fitz.open()

        for pdf_path in content_pdfs:
            if os.path.exists(pdf_path):
                source_doc = fitz.open(pdf_path)

                # 逐页处理，调整为A4大小
                for page_num in range(len(source_doc)):
                    page = source_doc[page_num]

                    # 获取原始页面尺寸
                    orig_rect = page.rect
                    orig_width = orig_rect.width
                    orig_height = orig_rect.height

                    # 判断页面方向
                    is_landscape = orig_width > orig_height

                    # 根据方向选择A4尺寸
                    if is_landscape:
                        target_width = a4_height
                        target_height = a4_width
                    else:
                        target_width = a4_width
                        target_height = a4_height

                    # 计算缩放比例
                    scale_x = target_width / orig_width
                    scale_y = target_height / orig_height
                    scale = min(scale_x, scale_y)

                    # 计算居中偏移
                    scaled_width = orig_width * scale
                    scaled_height = orig_height * scale
                    offset_x = (target_width - scaled_width) / 2
                    offset_y = (target_height - scaled_height) / 2

                    # 创建新页面
                    new_page = content_doc.new_page(
                        width=target_width, height=target_height
                    )

                    # 计算目标矩形
                    dest_rect = fitz.Rect(
                        offset_x,
                        offset_y,
                        offset_x + scaled_width,
                        offset_y + scaled_height,
                    )

                    # 将原页面内容绘制到新页面
                    new_page.show_pdf_page(dest_rect, source_doc, page_num)

                source_doc.close()

        # 添加页码（从1开始）
        total_pages = len(content_doc)
        for page_num in range(total_pages):
            page = content_doc[page_num]

            # 页码从1开始
            page_text = str(page_num + 1)

            # 获取页面尺寸
            rect = page.rect

            # 在页面底部居中添加页码
            text_point = fitz.Point(rect.width / 2 - 10, rect.height - 30)

            # 添加页码（字体大小14）
            page.insert_text(text_point, page_text, fontsize=14, color=(0, 0, 0))

        # 保存
        content_doc.save(output_path)
        content_doc.close()

        return True, total_pages

    except Exception as e:
        print(f"内容PDF生成错误: {e}")
        return False, 0


def merge_toc_and_content(
    toc_pdf: str, content_pdf: str, output_path: str
) -> Tuple[bool, int, int]:
    """
    合并目录PDF和内容PDF

    Args:
        toc_pdf: 目录PDF路径
        content_pdf: 内容PDF路径
        output_path: 输出路径

    Returns:
        (success, toc_page_count, content_page_count): 是否成功，目录页数，内容页数
    """
    try:
        import fitz
    except ImportError:
        print("错误: PyMuPDF未安装")
        return False, 0, 0

    try:
        # 打开目录PDF
        toc_doc = fitz.open(toc_pdf)
        toc_page_count = len(toc_doc)

        # 打开内容PDF
        content_doc = fitz.open(content_pdf)
        content_page_count = len(content_doc)

        # 创建最终PDF
        final_doc = fitz.open()

        # 添加目录页
        final_doc.insert_pdf(toc_doc)
        toc_doc.close()

        # 添加内容页
        final_doc.insert_pdf(content_doc)
        content_doc.close()

        # 保存
        final_doc.save(output_path)
        final_doc.close()

        return True, toc_page_count, content_page_count

    except Exception as e:
        print(f"PDF合并错误: {e}")
        return False, 0, 0


def export_pdf(
    workspace: str, start_date: str, end_date: str, output_path: str
) -> Dict:
    """
    导出PDF主函数

    新逻辑：
    1. 收集素材PDF并统计页数（从1开始）
    2. 生成内容PDF（带页码，从1开始）
    3. 生成目录PDF（包含正确的页码）
    4. 合并目录PDF和内容PDF
    """
    json_path = os.path.join(workspace, ".achievements", "achievements.json")
    temp_dir = os.path.join(workspace, ".achievements", "temp")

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

    # 创建临时目录
    os.makedirs(temp_dir, exist_ok=True)

    # 第一步：收集素材PDF并统计页数
    content_pdfs = []
    page_info = []  # [(start_page, end_page), ...]
    current_page = 1  # 内容页从1开始编号

    for achievement in achievements:
        # 优先使用 new_filename，如果不存在则使用 source_file
        source_file = achievement.get("new_filename", "") or achievement.get(
            "source_file", ""
        )
        source_pages = achievement.get("source_pages", None)  # [start, end]

        if not source_file:
            continue

        source_path = None
        # 在工作区中查找源文件
        for root, _, files in os.walk(workspace):
            if source_file in files:
                source_path = os.path.join(root, source_file)
                break

        if not source_path or not os.path.exists(source_path):
            continue

        # 根据文件类型处理
        ext = Path(source_path).suffix.lower()
        pdf_path = None

        if ext == ".pdf":
            if source_pages:
                # 提取指定页码范围
                # TODO: 实现页码范围提取
                pdf_path = source_path
            else:
                # 使用整个PDF
                pdf_path = source_path
        elif ext in [".png", ".jpg", ".jpeg"]:
            # 图片转PDF
            img_pdf = os.path.join(temp_dir, f"{Path(source_path).stem}.pdf")
            if image_to_pdf(source_path, img_pdf):
                pdf_path = img_pdf
        elif ext in [".docx", ".doc"]:
            # Word转PDF
            word_pdf = os.path.join(temp_dir, f"{Path(source_path).stem}.pdf")
            if word_to_pdf(source_path, word_pdf):
                pdf_path = word_pdf

        if pdf_path and os.path.exists(pdf_path):
            page_count = get_pdf_page_count(pdf_path)

            if page_count > 0:
                content_pdfs.append(pdf_path)
                start_page = current_page
                end_page = current_page + page_count - 1
                page_info.append((start_page, end_page))
                current_page = end_page + 1

    # 检查是否有内容
    if not content_pdfs:
        return {"success": False, "error": "没有可用的素材文件"}

    # 第二步：生成内容PDF（带页码，从1开始）
    content_pdf = os.path.join(temp_dir, "content.pdf")
    content_result = generate_content_pdf(content_pdfs, content_pdf)

    if not content_result[0]:
        return {"success": False, "error": "内容PDF生成失败"}

    total_content_pages = content_result[1]

    # 第三步：生成目录PDF（带正确页码）
    time_range = f"{start_date[:7]} - {end_date[:7]}"
    toc_pdf = os.path.join(temp_dir, "toc.pdf")

    if not generate_toc_pdf(achievements, page_info, time_range, toc_pdf):
        return {"success": False, "error": "目录PDF生成失败"}

    # 第四步：合并目录PDF和内容PDF
    merge_result = merge_toc_and_content(toc_pdf, content_pdf, output_path)

    if not merge_result[0]:
        return {"success": False, "error": "PDF合并失败"}

    toc_page_count = merge_result[1]

    return {
        "success": True,
        "output_path": output_path,
        "total_achievements": len(achievements),
        "toc_pages": toc_page_count,
        "content_pages": total_content_pages,
        "total_pages": toc_page_count + total_content_pages,
    }


def image_to_pdf(image_path: str, output_pdf: str) -> bool:
    """
    将图片转换为PDF
    """
    try:
        from PIL import Image
    except ImportError:
        print("错误: Pillow未安装")
        return False

    try:
        img = Image.open(image_path)

        # 转换为RGB模式
        if img.mode != "RGB":
            img = img.convert("RGB")

        # 保存为PDF
        img.save(output_pdf, "PDF", resolution=100.0)
        return True

    except Exception as e:
        print(f"图片转PDF错误: {e}")
        return False


def word_to_pdf(word_path: str, output_pdf: str) -> bool:
    """
    将Word文档转换为PDF（需要LibreOffice）
    """
    import subprocess

    # 检查LibreOffice是否可用
    try:
        result = subprocess.run(
            ["soffice", "--version"], capture_output=True, text=True, timeout=5
        )
        has_libreoffice = result.returncode == 0
    except:
        has_libreoffice = False

    if has_libreoffice:
        output_dir = os.path.dirname(output_pdf)
        try:
            result = subprocess.run(
                [
                    "soffice",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    output_dir,
                    word_path,
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode == 0:
                pdf_name = Path(word_path).stem + ".pdf"
                generated_pdf = os.path.join(output_dir, pdf_name)
                if os.path.exists(generated_pdf):
                    if generated_pdf != output_pdf:
                        os.rename(generated_pdf, output_pdf)
                    return True
        except Exception as e:
            print(f"LibreOffice转换错误: {e}")

    print("警告: LibreOffice不可用，无法转换Word文档")
    return False


def main():
    """主函数"""
    if len(sys.argv) < 5:
        print(
            "用法: python export_pdf.py <工作区路径> <开始日期> <结束日期> <输出路径>"
        )
        print("日期格式: YYYY-MM-DD")
        sys.exit(1)

    workspace = sys.argv[1]
    start_date = sys.argv[2]
    end_date = sys.argv[3]
    output_path = sys.argv[4]

    result = export_pdf(workspace, start_date, end_date, output_path)

    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
