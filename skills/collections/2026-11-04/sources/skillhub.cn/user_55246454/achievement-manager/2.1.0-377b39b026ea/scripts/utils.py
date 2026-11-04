#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
工具函数模块
"""

import os
import re
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Any


# ==================== 文件工具 ====================


def calculate_file_hash(file_path: str) -> str:
    """计算文件的MD5哈希值"""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()


def get_file_info(file_path: str) -> Dict[str, Any]:
    """获取文件基本信息"""
    path = Path(file_path)
    stat = path.stat()
    return {
        "name": path.name,
        "path": str(path.absolute()),
        "size": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        "hash": calculate_file_hash(file_path),
    }


def is_supported_file(file_path: str) -> bool:
    """检查文件是否为支持的格式"""
    supported_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".docx", ".doc"}
    return Path(file_path).suffix.lower() in supported_extensions


def scan_directory(directory: str) -> List[Dict[str, Any]]:
    """扫描目录中的所有支持文件"""
    files = []
    exclude_dirs = {".achievements", "temp_pdf_images", ".dumate", "__pycache__"}

    for root, dirs, filenames in os.walk(directory):
        # 跳过排除目录
        dirs[:] = [d for d in dirs if d not in exclude_dirs]

        for filename in filenames:
            file_path = os.path.join(root, filename)
            if is_supported_file(file_path):
                files.append(get_file_info(file_path))
    return files


# ==================== 日期解析工具 ====================


def parse_chinese_date(text: str) -> Optional[str]:
    """
    解析中文日期格式
    支持：二〇二四年二月、2024年2月、2024.02、2024-02-15 等
    返回：YYYY-MM-DD 格式
    """
    # 中文数字映射
    chinese_nums = {
        "〇": "0",
        "零": "0",
        "一": "1",
        "二": "2",
        "三": "3",
        "四": "4",
        "五": "5",
        "六": "6",
        "七": "7",
        "八": "8",
        "九": "9",
        "十": "1",
    }

    # 尝试匹配各种日期格式
    patterns = [
        # 2024年2月15日 / 2024年2月
        (
            r"(\d{4})年(\d{1,2})月(\d{1,2})日?",
            lambda m: (
                f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
                if m.group(3)
                else f"{m.group(1)}-{m.group(2).zfill(2)}-01"
            ),
        ),
        # 二〇二四年二月
        (
            r"([二三四五六七八九〇零一二三四五六七八九]+)年([一二三四五六七八九十]+)月",
            lambda m: parse_chinese_year_month(m.group(1), m.group(2), chinese_nums),
        ),
        # 2024.02.15 / 2024.02
        (
            r"(\d{4})\.(\d{1,2})(?:\.(\d{1,2}))?",
            lambda m: (
                f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
                if m.group(3)
                else f"{m.group(1)}-{m.group(2).zfill(2)}-01"
            ),
        ),
        # 2024-02-15 / 2024-02
        (
            r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?",
            lambda m: (
                f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
                if m.group(3)
                else f"{m.group(1)}-{m.group(2).zfill(2)}-01"
            ),
        ),
    ]

    for pattern, formatter in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                return formatter(match)
            except:
                continue

    return None


def parse_chinese_year_month(
    year_text: str, month_text: str, chinese_nums: dict
) -> str:
    """解析中文年月"""
    # 转换年份
    year = ""
    for char in year_text:
        year += chinese_nums.get(char, char)

    # 转换月份
    month = ""
    if "十" in month_text:
        if month_text == "十":
            month = "10"
        elif month_text.startswith("十"):
            month = "1" + chinese_nums.get(month_text[1], "0")
        else:
            month = str(int(chinese_nums.get(month_text[0], "0")) + 10)
    else:
        for char in month_text:
            month += chinese_nums.get(char, char)

    return f"{year}-{month.zfill(2)}-01"


def parse_time_range(text: str) -> tuple:
    """
    解析时间范围
    支持：2023年6月至今、去年、近三年、2023-2024
    返回：(start_date, end_date) 格式 YYYY-MM-DD
    """
    today = datetime.now()

    # 2023年6月至今
    match = re.search(r"(\d{4})年(\d{1,2})月至今", text)
    if match:
        start = f"{match.group(1)}-{match.group(2).zfill(2)}-01"
        end = today.strftime("%Y-%m-%d")
        return (start, end)

    # 去年
    if "去年" in text:
        last_year = today.year - 1
        return (f"{last_year}-01-01", f"{last_year}-12-31")

    # 近三年
    match = re.search(r"近(\d+)年", text)
    if match:
        years = int(match.group(1))
        start_year = today.year - years
        return (f"{start_year}-01-01", today.strftime("%Y-%m-%d"))

    # 2023-2024
    match = re.search(r"(\d{4})-(\d{4})", text)
    if match:
        start_year = match.group(1)
        end_year = match.group(2)
        return (f"{start_year}-01-01", f"{end_year}-12-31")

    # 默认：全部
    return ("1900-01-01", today.strftime("%Y-%m-%d"))


# ==================== 类型判断工具 ====================


def detect_achievement_type(text: str) -> str:
    """
    根据文本内容判断成果类型
    返回：论文|课题|讲座|公开课|送教送培|优质课|教学比赛|命题|指导教师|指导学生|荣誉表彰|聘书|继续教育|校本课程|其他
    """
    # 课题：课题结题、课题研究、课题主持人等
    if any(kw in text for kw in [
        "课题结题", "课题研究", "课题主持人", "课题组成员", "核心成员",
        "结题证书", "课题编号", "立项", "结题",
    ]):
        return "课题"

    # 命题：命题工作、试卷命制
    if any(kw in text for kw in [
        "命题工作", "命题证书", "试卷命制", "命题人", "命题专家", "命题",
    ]):
        return "命题"

    # 聘书：聘任证书
    if any(kw in text for kw in ["聘任", "聘书", "聘请", "聘期", "续聘"]):
        return "聘书"

    # 校本课程：校本教材/课程开发
    if any(kw in text for kw in ["校本课程", "校本教材"]):
        return "校本课程"

    # 论文：发表、期刊、ISSN、CN等
    if any(kw in text for kw in [
        "发表", "期刊", "ISSN", "CN", "第一作者", "通讯作者", "刊号",
    ]):
        return "论文"

    # 指导学生：学生竞赛（中学生英语能力竞赛、学科能力测试、思维导图比赛等）
    if "指导" in text and any(kw in text for kw in [
        "学生", "中学生", "学科能力", "英语能力竞赛", "思维导图", "测评", "竞赛",
    ]):
        return "指导学生"

    # 指导教师：教师比赛（微课、优质课等教师教学比赛）
    if "指导" in text and any(kw in text for kw in [
        "老师", "教师", "微课", "作品", "教学评", "实践能力",
    ]):
        return "指导教师"

    # 继续教育：培训参加记录，角色为学员或发言人
    if any(kw in text for kw in [
        "学时", "继续教育", "培训记录", "学员", "培训证明", "进修", "研修",
    ]):
        return "继续教育"

    # 讲座：培训讲座，角色为主讲
    if any(kw in text for kw in [
        "讲座", "开课证明", "专题讲座", "主讲", "授课证明", "学术报告",
    ]):
        return "讲座"

    # 送教送培：送教下乡、送培活动（非比赛性质）
    if any(kw in text for kw in ["送教", "送培", "送教下乡", "送教送培"]):
        return "送教送培"

    # 公开课：公开课、观摩课、示范课（非比赛性质）
    if any(kw in text for kw in ["公开课", "观摩课", "示范课"]):
        return "公开课"

    # 优质课：优质课评选（比赛性质，先于教学比赛检查）
    if "优质课" in text:
        return "优质课"

    # 教学比赛：比赛、获奖等
    if any(kw in text for kw in [
        "比赛", "一等奖", "二等奖", "三等奖", "技能大赛", "评比", "评选",
    ]):
        return "教学比赛"

    # 荣誉表彰：优秀、先进、表彰等
    if any(kw in text for kw in [
        "优秀", "先进", "表彰", "荣誉证书", "荣誉称号", "先进个人",
        "优秀校长", "优秀教师",
    ]):
        return "荣誉表彰"

    # 默认
    return "其他"


def detect_level(text: str, achievement_type: str = "") -> str:
    """
    根据主办单位或文本内容判断级别
    论文类型特殊处理：有公开发表信息返回CN论文
    返回：国家级|省级|市级|县级|校级|CN论文
    """
    # 论文特殊处理：有公开发表信息 -> CN论文
    if achievement_type == "论文":
        if any(kw in text for kw in ["ISSN", "CN", "期刊", "发表", "刊号"]):
            return "CN论文"

    # 尝试提取主办单位/颁发单位
    organizer_patterns = [
        r"(?:主办单位|颁发单位|组织单位|主管单位|发证机关|承办单位)[：:\s]*"
        r"([^\n，。、]+)",
        r"(?:由)([^\n，。、]+?)(?:主办|组织|颁发|承办)",
    ]

    organizer = ""
    for pattern in organizer_patterns:
        match = re.search(pattern, text)
        if match:
            organizer = match.group(1)
            break

    # 如果找到主办单位，根据单位名称判断级别
    if organizer:
        if any(kw in organizer for kw in ["教育部", "国家级", "中央", "全国"]):
            return "国家级"
        if any(kw in organizer for kw in ["省", "省级"]):
            return "省级"
        if any(kw in organizer for kw in ["市", "市级"]):
            return "市级"
        if any(kw in organizer for kw in ["县", "区", "县级", "区级"]):
            return "县级"
        if any(kw in organizer for kw in ["校", "学校", "学院"]):
            return "校级"

    # 回退：从全文关键词辅助判断
    if any(kw in text for kw in ["教育部", "国家级", "全国"]):
        return "国家级"
    if any(kw in text for kw in ["省", "省级"]):
        return "省级"
    if any(kw in text for kw in ["市", "市级"]):
        return "市级"
    if any(kw in text for kw in ["县", "县级", "区", "区级"]):
        return "县级"

    return "校级"


def detect_role(text: str, achievement_type: str) -> str:
    """
    根据文本内容和类型判断本人角色
    """
    if achievement_type == "论文":
        if "第一作者" in text:
            return "第一作者"
        if "通讯作者" in text:
            return "通讯作者"
        return "作者"

    if achievement_type == "课题":
        if "课题主持人" in text or "主持人" in text:
            return "课题主持人"
        if "核心成员" in text:
            return "核心成员"
        if "课题组成员" in text or "成员" in text:
            return "课题组成员"
        return "课题主持人"

    if achievement_type == "讲座":
        return "主讲"

    if achievement_type == "公开课":
        return "执教"

    if achievement_type == "送教送培":
        return "主讲"

    if achievement_type == "优质课":
        return "独立"

    if achievement_type == "教学比赛":
        return "独立"

    if achievement_type == "命题":
        return "命题人"

    if achievement_type == "指导教师":
        return "指导教师"

    if achievement_type == "指导学生":
        return "指导教师"

    if achievement_type == "荣誉表彰":
        return "独立"

    if achievement_type == "聘书":
        return "受聘人"

    if achievement_type == "继续教育":
        if "主讲" in text or "发言" in text:
            return "发言人"
        return "学员"

    if achievement_type == "校本课程":
        if "主编" in text:
            return "主编"
        if "参编" in text:
            return "参编"
        return "参编"

    return "参与"


# ==================== JSON 工具 ====================


def load_json(file_path: str) -> Dict:
    """加载JSON文件"""
    if not os.path.exists(file_path):
        return {}
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(file_path: str, data: Dict):
    """保存JSON文件"""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def init_achievements_json(workspace: str) -> Dict:
    """初始化成果JSON结构"""
    return {
        "meta": {
            "workspace": workspace,
            "last_scan": datetime.now().isoformat(),
            "total_achievements": 0,
        },
        "files": {},
        "achievements": [],
    }


# ==================== ID 生成工具 ====================


def generate_achievement_id(existing_ids: List[str]) -> str:
    """生成唯一的成果ID"""
    num = 1
    while True:
        new_id = f"ach_{num:03d}"
        if new_id not in existing_ids:
            return new_id
        num += 1


# ==================== 常量 ====================

ACHIEVEMENT_TYPES = [
    "论文",
    "课题",
    "讲座",
    "公开课",
    "送教送培",
    "优质课",
    "教学比赛",
    "命题",
    "指导教师",
    "指导学生",
    "荣誉表彰",
    "聘书",
    "继续教育",
    "校本课程",
    "其他",
]
ACHIEVEMENT_LEVELS = ["国家级", "省级", "CN论文", "市级", "县级", "校级", "其他"]

# 导出PDF时类型排序（按用户要求的顺序）
TYPE_ORDER = {
    "荣誉表彰": 1,
    "聘书": 2,
    "讲座": 3,
    "公开课": 4,
    "送教送培": 5,
    "优质课": 6,
    "课题": 7,
    "论文": 8,
    "命题": 9,
    "教学比赛": 10,
    "指导教师": 11,
    "指导学生": 12,
    "继续教育": 13,
    "校本课程": 14,
    "其他": 15,
}
