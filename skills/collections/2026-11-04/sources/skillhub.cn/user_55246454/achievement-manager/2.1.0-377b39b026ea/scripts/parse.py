#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
信息解析脚本
从OCR文本中解析结构化信息
"""

import os
import sys
import re
from typing import Dict, List, Optional

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import (
    parse_chinese_date,
    detect_achievement_type,
    detect_level,
    detect_role,
    generate_achievement_id,
)


def extract_title(text: str, achievement_type: str) -> str:
    """提取成果标题"""

    if achievement_type == "论文":
        # 论文标题通常在开头或"题目"后
        patterns = [
            r"题目[：:]\s*([^\n]+)",
            r"标题[：:]\s*([^\n]+)",
            r"^([^\n]{10,50})\n",  # 第一行较长文本
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.MULTILINE)
            if match:
                return match.group(1).strip()

    elif achievement_type == "讲座":
        # 讲座主题
        patterns = [
            r"课题[为是]?[《\"]([^》\"]+)[》\"]",
            r"课题[：:]\s*([^\n]+)",
            r"开设[了]?[《\"]([^》\"]+)[》\"]",
            r"作[（(]?专题[)）]?讲座[，,]?课题[为是]?[《\"]([^》\"]+)[》\"]",
            r"承担专题讲座[，,]课题[为是]?[《\"]([^》\"]+)[》\"]",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()

    elif achievement_type in ["教学比赛", "荣誉表彰"]:
        # 获奖名称
        patterns = [
            r"荣获?([^\n]+一等奖)",
            r"荣获?([^\n]+二等奖)",
            r"荣获?([^\n]+三等奖)",
            r"评为[《\"]?([^》\"\n]+)[》\"]?",
            r"你(?:参评|报送|执教)的[《\"]([^》\"]+)[》\"]",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                title = match.group(1).strip()
                # 清理标题
                if "荣获" in title:
                    title = title.replace("荣获", "")
                return title

    elif achievement_type == "指导教师":
        # 指导的作品/课程
        patterns = [
            r"指导([^\n]+)老师",
            r"《([^》]+)》[微课作品课程]",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()

    # 默认：提取第一个较长的句子
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    for line in lines:
        if len(line) > 10 and len(line) < 100:
            return line

    return "未识别标题"


def extract_date(text: str) -> tuple:
    """
    提取日期

    返回：(原始日期, 解析后日期YYYY-MM-DD)
    """
    # 尝试各种日期格式
    date_patterns = [
        # 2024年2月15日
        (r"(\d{4}年\d{1,2}月\d{1,2}日)", None),
        # 2024年2月
        (r"(\d{4}年\d{1,2}月)", None),
        # 二〇二四年二月
        (r"(二[〇O零]二[三四五六七八九]年[九十一二三四五六七八]月)", None),
        # 2024.02.15
        (r"(\d{4}\.\d{1,2}\.\d{1,2})", None),
        # 2024-02-15
        (r"(\d{4}-\d{1,2}-\d{1,2})", None),
    ]

    for pattern, _ in date_patterns:
        match = re.search(pattern, text)
        if match:
            raw_date = match.group(1)
            parsed_date = parse_chinese_date(raw_date)
            return (raw_date, parsed_date)

    return (None, None)


def extract_organizer(text: str) -> str:
    """提取主办单位"""

    # 常见的主办单位关键词
    organizers = []

    # 从印章提取
    seal_patterns = [
        r"印章[文字]?[：:]\s*([^\n]+)",
    ]

    # 从落款提取
    signature_patterns = [
        r"落款[单位]?[：:]\s*([^\n]+)",
        r"(?:颁发|主办|发证)[单位]?[：:]\s*([^\n]+)",
    ]

    # 常见机构名称
    org_patterns = [
        r"(教育部[^\n]+中心)",
        r"(省级[^\n]+)",
        r"(市级[^\n]+)",
        r"(县级[^\n]+)",
        r"([^\n]+教师进修[学院学校])",
        r"([^\n]+教育局)",
        r"([^\n]+中学)",
    ]

    for pattern in org_patterns:
        match = re.search(pattern, text)
        if match:
            org = match.group(1).strip()
            if org not in organizers:
                organizers.append(org)

    return "、".join(organizers[:3]) if organizers else ""


def extract_award(text: str, achievement_type: str) -> str:
    """提取获奖等级"""

    if achievement_type not in ["教学比赛", "指导教师"]:
        return ""

    award_patterns = [
        (r"一等奖", "一等奖"),
        (r"二等奖", "二等奖"),
        (r"三等奖", "三等奖"),
        (r"优秀奖", "优秀奖"),
    ]

    for pattern, award in award_patterns:
        if re.search(pattern, text):
            return award

    return ""


def parse_achievement(
    text: str, source_file: str, existing_ids: List[str] = None
) -> Dict:
    """
    解析成果信息

    返回：结构化的成果信息
    """
    if existing_ids is None:
        existing_ids = []

    # 判断类型
    achievement_type = detect_achievement_type(text)

    # 提取各字段
    title = extract_title(text, achievement_type)
    raw_date, parsed_date = extract_date(text)
    organizer = extract_organizer(text)
    level = detect_level(text, achievement_type)
    role = detect_role(text, achievement_type)
    award = extract_award(text, achievement_type)

    # 生成ID
    achievement_id = generate_achievement_id(existing_ids)

    return {
        "id": achievement_id,
        "type": achievement_type,
        "title": title,
        "date": raw_date or "",
        "date_parsed": parsed_date or "",
        "organizer": organizer,
        "level": level,
        "role": role,
        "award": award,
        "note": "",
        "source_file": source_file,
        "source_pages": [],
        "created_at": None,
        "modified_at": None,
        "raw_text": text[:500],  # 保留部分原文用于验证
    }


def parse_multiple_achievements(
    text: str, source_file: str, existing_ids: List[str] = None
) -> List[Dict]:
    """
    从长文本中解析多个成果
    适用于包含多份证书的PDF
    """
    # 简单分割：按"证书"、"证明"等关键词分割
    # 这是一个简化实现，实际可能需要更复杂的逻辑

    # 尝试识别多个成果
    achievements = []

    # 先尝试整体解析
    achievement = parse_achievement(text, source_file, existing_ids)

    # 如果文本很长，可能包含多个成果
    if len(text) > 2000:
        # 按页面分割标记
        parts = re.split(r"--- 第\d+页 ---", text)

        for i, part in enumerate(parts):
            if len(part.strip()) > 100:
                sub_achievement = parse_achievement(
                    part, source_file, existing_ids + [a["id"] for a in achievements]
                )
                if sub_achievement["title"] != "未识别标题":
                    sub_achievement["source_pages"] = [i + 1]
                    achievements.append(sub_achievement)

    # 如果没有分割出多个，返回单个
    if not achievements:
        achievements = [achievement]

    return achievements


def main():
    """主函数"""
    if len(sys.argv) < 3:
        print("用法: python parse.py <文本文件> <来源文件名>")
        sys.exit(1)

    text_file = sys.argv[1]
    source_file = sys.argv[2]

    with open(text_file, "r", encoding="utf-8") as f:
        text = f.read()

    result = parse_achievement(text, source_file)

    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
