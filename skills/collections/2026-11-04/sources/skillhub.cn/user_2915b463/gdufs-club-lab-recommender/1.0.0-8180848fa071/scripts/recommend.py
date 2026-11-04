#!/usr/bin/env python3
"""广外社团实验室推荐 + 导师匹配算法（确定性脚本）

数据来自 references/mentors.md, clubs.md, labs.md。
标签权重来自 tag-system.md。

用法示例：
    python recommend.py --interests "编程:5,数据:4,AI:5" --campus 大学城 --goal 科研经历
    python recommend.py --mentor --interests "AI,NLP,大创项目" --campus 大学城
"""

import json
import sys
from pathlib import Path
from math import sqrt

# ============ 数据加载 ============
DATA_DIR = Path(__file__).parent.parent / "references"


def parse_interests(s):
    """解析兴趣字符串。 支持 "编程:5,数据:4,AI:5" 格式。"""
    if not s:
        return {}
    result = {}
    for item in s.split(','):
        item = item.strip()
        if not item:
            continue
        if ':' in item:
            k, v = item.split(':')
            result[k.strip()] = int(v.strip())
        else:
            result[item] = 3  # 默认权重 3
    return result


def cosine_similarity(user_tags, obj_tags):
    """计算余弦相似度。"""
    all_keys = set(user_tags.keys()) | set(obj_tags.keys())
    if not all_keys:
        return 0.0
    dot = sum(user_tags.get(k, 0) * obj_tags.get(k, 0) for k in all_keys)
    norm_u = sqrt(sum(user_tags.get(k, 0) ** 2 for k in all_keys))
    norm_o = sqrt(sum(obj_tags.get(k, 0) ** 2 for k in all_keys))
    if norm_u == 0 or norm_o == 0:
        return 0.0
    return dot / (norm_u * norm_o)


# ============ 社团 / 实验室 / 导师数据 ============
# 简化版数据；完整版见 references/*.md
CLUBS = [
    {"name": "QuantaCenter 量子信息技术服务中心", "type": "学生工作室", "campus": "大学城",
     "tags": {"编程": 5, "数据": 4, "科研": 3, "就业": 4, "AI": 3}, "source": "信息学院"},
    {"name": "校数学建模协会", "type": "学生社团", "campus": "大学城",
     "tags": {"数学": 5, "数据": 4, "科研": 4, "比赛": 5}, "source": "校级"},
    {"name": "校机器人协会", "type": "学生社团", "campus": "大学城",
     "tags": {"编程": 5, "硬件": 4, "科研": 3, "比赛": 5}, "source": "校级"},
    {"name": "大学生创新创业实践中心", "type": "校级基地", "campus": "大学城",
     "tags": {"创业": 5, "商赛": 5, "编程": 3}, "source": "创业学院"},
    {"name": "校辩论队", "type": "学生社团", "campus": "两校区",
     "tags": {"主持": 5, "法学": 3, "思维": 4, "比赛": 5}, "source": "校级"},
    {"name": "霏阳吉他协会", "type": "学生社团", "campus": "大学城",
     "tags": {"音乐": 5, "文艺": 3, "朋友": 3}, "source": "校级"},
    {"name": "校街舞协会", "type": "学生社团", "campus": "大学城",
     "tags": {"舞蹈": 5, "文艺": 4, "朋友": 3}, "source": "校级"},
    {"name": "校摄影协会", "type": "学生社团", "campus": "两校区",
     "tags": {"摄影": 5, "文艺": 3, "设计": 2}, "source": "校级"},
    {"name": "校主持队", "type": "学生社团", "campus": "大学城",
     "tags": {"主持": 5, "文学": 3, "朋友": 3}, "source": "校级"},
    {"name": "校青年志愿者协会", "type": "学生社团", "campus": "两校区",
     "tags": {"志愿": 5, "公益": 4, "朋友": 3}, "source": "校级"},
    {"name": "校红十字会", "type": "学生社团", "campus": "两校区",
     "tags": {"志愿": 5, "公益": 4}, "source": "校级"},
    {"name": "联合利华俱乐部", "type": "学生社团", "campus": "大学城",
     "tags": {"商赛": 5, "营销": 4, "就业": 4}, "source": "校级"},
    {"name": "CCF 广外学生分会", "type": "学生社团", "campus": "大学城",
     "tags": {"编程": 5, "科研": 3, "比赛": 4}, "source": "信息学院"},
    {"name": "网络空间安全协会", "type": "学生社团", "campus": "大学城",
     "tags": {"编程": 5, "AI": 3}, "source": "信息学院"},
    {"name": "法学院辩论队", "type": "学生社团", "campus": "大学城",
     "tags": {"法学": 5, "主持": 5}, "source": "法学院"},
]

LABS = [
    {"name": "计算语言学实验室（语言工程与计算广东省重点实验室）", "type": "省级重点实验室",
     "campus": "大学城", "tags": {"AI": 5, "数据": 4, "科研": 5, "编程": 3}, "source": "信息学院"},
    {"name": "广州市非通用语种智能处理重点实验室", "type": "市级重点实验室",
     "campus": "大学城", "tags": {"AI": 5, "数据": 4, "科研": 5, "外语": 3}, "source": "信息学院"},
    {"name": "广东省网络空间内容安全工程技术研究中心", "type": "省级工程中心",
     "campus": "大学城", "tags": {"AI": 4, "数据": 4, "科研": 5, "法学": 2}, "source": "信息学院"},
    {"name": "数据说工作室", "type": "学生工作室",
     "campus": "大学城", "tags": {"数据": 5, "编程": 4, "科研": 3, "比赛": 5}, "source": "数统+经贸"},
    {"name": "广东法治研究院", "type": "智库", "campus": "大学城",
     "tags": {"法学": 5, "科研": 5, "国际": 3}, "source": "法学院"},
    {"name": "土地法制研究院", "type": "研究院", "campus": "大学城",
     "tags": {"法学": 5, "科研": 5, "社会调研": 3}, "source": "法学院"},
    {"name": "多语种国际舆情研究中心", "type": "研究中心", "campus": "大学城",
     "tags": {"外语": 5, "科研": 5, "国际": 4, "文学": 2}, "source": "新闻学院"},
    {"name": "政府传播与国际舆情研究中心", "type": "研究中心", "campus": "大学城",
     "tags": {"科研": 5, "社会调研": 4, "管理": 3}, "source": "新闻学院"},
    {"name": "社会文化理论与外语教育教学研究中心", "type": "研究中心", "campus": "大学城",
     "tags": {"外语": 5, "教育": 5, "科研": 5}, "source": "英语教育学院"},
    {"name": "广外双语认知与发展实验室", "type": "实验室", "campus": "大学城",
     "tags": {"外语": 5, "科研": 5, "教育": 3}, "source": "英文学院"},
    {"name": "南粤古驿道艺术文化研究中心", "type": "研究中心", "campus": "大学城",
     "tags": {"艺术": 5, "文化": 4, "科研": 3}, "source": "艺术学院"},
]

# 导师数据（精选 28 位）
MENTORS = [
    {"name": "刘景发", "title": "教授、博导、云山杰出学者", "college": "信息科学与技术学院",
     "campus": "大学城", "tags": {"AI": 5, "数据": 5, "科研": 5, "编程": 4}, "contact": "jfliu@gdufs.edu.cn"},
    {"name": "李霞", "title": "教授、博导、副院长", "college": "信息科学与技术学院",
     "campus": "大学城", "tags": {"AI": 5, "数据": 4, "科研": 5, "外语": 3}, "contact": "xiali@gdufs.edu.cn"},
    {"name": "蒋盛益", "title": "教授、博导、院长", "college": "信息科学与技术学院",
     "campus": "大学城", "tags": {"AI": 5, "数据": 5, "科研": 5, "管理": 3}, "contact": "通过学院官网"},
    {"name": "彭三城", "title": "教授、博导、云山杰出学者", "college": "信息科学与技术学院",
     "campus": "大学城", "tags": {"AI": 4, "数据": 3, "科研": 5, "法学": 2}, "contact": "通过学院官网"},
    {"name": "冯然", "title": "教授", "college": "商学院", "campus": "大学城",
     "tags": {"数据": 4, "营销": 4, "商赛": 4, "科研": 3}, "contact": "carolfung@oamail.gdufs.edu.cn"},
    {"name": "谢俊", "title": "教授", "college": "商学院", "campus": "大学城",
     "tags": {"管理": 5, "科研": 4}, "contact": "通过学院官网"},
    {"name": "杨菁菁", "title": "教授、副院长", "college": "金融学院", "campus": "大学城",
     "tags": {"数据": 4, "管理": 4, "科研": 4, "商赛": 3}, "contact": "通过学院官网"},
    {"name": "庄明明", "title": "副教授", "college": "会计学院", "campus": "大学城",
     "tags": {"数据": 4, "管理": 4, "科研": 4}, "contact": "通过学院官网"},
    {"name": "李晓宇", "title": "讲师", "college": "法学院", "campus": "大学城",
     "tags": {"法学": 5, "科研": 3, "比赛": 4}, "contact": "1017196614@qq.com"},
    {"name": "于凤瑞", "title": "教授", "college": "法学院", "campus": "大学城",
     "tags": {"法学": 5, "科研": 4, "社会调研": 3}, "contact": "通过学院官网"},
    {"name": "曾丽红", "title": "教授、博导、云山杰出学者", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"管理": 4, "科研": 5, "数据": 4, "比赛": 5}, "contact": "通过学院官网"},
    {"name": "侯迎忠", "title": "教授、博导、院长", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"管理": 4, "科研": 5, "国际": 4}, "contact": "通过学院官网"},
    {"name": "罗坤瑾", "title": "教授、副院长", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"管理": 4, "科研": 5, "数据": 3}, "contact": "通过学院官网"},
    {"name": "朱颖", "title": "教授、副院长", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"科研": 4, "管理": 4, "国际": 4}, "contact": "通过学院官网"},
    {"name": "唐佳梅", "title": "教授", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"外语": 5, "科研": 4, "社会调研": 3}, "contact": "通过学院官网"},
    {"name": "李峻岭", "title": "教授", "college": "新闻与传播学院",
     "campus": "大学城", "tags": {"主持": 5, "科研": 3, "比赛": 4}, "contact": "通过学院官网"},
    {"name": "欧阳护华", "title": "教授、博导", "college": "英语语言文化学院",
     "campus": "白云山", "tags": {"外语": 5, "教育": 5, "科研": 5, "国际": 4}, "contact": "198310517@oamail.gdufs.edu.cn"},
    {"name": "梁利娟", "title": "教授", "college": "英语语言文化学院",
     "campus": "白云山", "tags": {"外语": 5, "科研": 5, "教育": 4}, "contact": "通过学院官网"},
    {"name": "杨洋", "title": "教授、云山青年学者", "college": "英语语言文化学院",
     "campus": "白云山", "tags": {"外语": 5, "科研": 5, "教育": 3}, "contact": "通过学院官网"},
    {"name": "董金伟", "title": "教授、前院长", "college": "英语教育学院",
     "campus": "大学城", "tags": {"外语": 5, "教育": 5, "科研": 4, "管理": 3}, "contact": "dongjinwei@gdufs.edu.cn"},
    {"name": "秦丽莉", "title": "教授、博导、云山杰出学者", "college": "英语教育学院",
     "campus": "大学城", "tags": {"外语": 5, "教育": 5, "科研": 5, "AI": 3}, "contact": "qinlili@gdufs.edu.cn"},
    {"name": "杨贝", "title": "教授", "college": "英语教育学院",
     "campus": "大学城", "tags": {"外语": 5, "科研": 5, "教育": 3}, "contact": "bei_yang@gdufs.edu.cn"},
    {"name": "袁瑾", "title": "教授", "college": "中国语言文化学院",
     "campus": "白云山", "tags": {"文学": 5, "科研": 4, "比赛": 5}, "contact": "通过学院官网"},
    {"name": "毛国民", "title": "教授、院长", "college": "马克思主义学院",
     "campus": "大学城", "tags": {"科研": 5, "管理": 4, "国际": 3}, "contact": "mgm520520@gdufs.edu.cn"},
    {"name": "薛俊强", "title": "教授、云山杰出学者", "college": "马克思主义学院",
     "campus": "大学城", "tags": {"科研": 5, "教育": 3}, "contact": "xuejunqiang503@126.com"},
    {"name": "曾荣", "title": "教授、云山学者", "college": "马克思主义学院",
     "campus": "大学城", "tags": {"科研": 5, "文学": 3, "教育": 3}, "contact": "通过学院官网"},
    {"name": "朱倩渝", "title": "副教授", "college": "马克思主义学院（创新创业学院）",
     "campus": "大学城", "tags": {"商赛": 5, "比赛": 5, "科研": 3, "管理": 3}, "contact": "2545355065@qq.com"},
    {"name": "王凯宏", "title": "教授、院长", "college": "艺术学院",
     "campus": "大学城", "tags": {"艺术": 5, "科研": 4, "比赛": 4}, "contact": "通过学院官网"},
    {"name": "关雪仑", "title": "教授、副院长", "college": "艺术学院",
     "campus": "大学城", "tags": {"设计": 5, "艺术": 5, "比赛": 4, "科研": 3}, "contact": "通过学院官网"},
    {"name": "唐艺芸", "title": "讲师", "college": "亚非语言文化学院",
     "campus": "白云山", "tags": {"外语": 5, "科研": 3}, "contact": "通过学院官网"},
    {"name": "周栋", "title": "教授", "college": "高级翻译学院",
     "campus": "白云山", "tags": {"外语": 5, "科研": 4, "国际": 3}, "contact": "通过学院官网"},
    {"name": "刘海春", "title": "教授、博导、副校长", "college": "创新创业学院",
     "campus": "大学城", "tags": {"商赛": 5, "比赛": 5, "教育": 5}, "contact": "通过学院官网"},
]


# ============ 推荐算法 ============
def recommend_clubs_labs(user_tags, campus="不限", goal=None, top_n=8):
    """推荐社团和实验室。"""
    items = [{"category": "社团", **c} for c in CLUBS] + [{"category": "实验室", **c} for c in LABS]

    # 校区过滤
    if campus != "不限":
        items = [c for c in items if c["campus"] in (campus, "两校区")]

    # 计算相似度
    for item in items:
        item["score"] = cosine_similarity(user_tags, item["tags"])

    # 目标加成
    if goal == "科研经历":
        for item in items:
            if item["category"] == "实验室":
                item["score"] *= 1.2
    elif goal == "评奖加分":
        for item in items:
            if item.get("tags", {}).get("比赛", 0) >= 4:
                item["score"] *= 1.15
    elif goal == "学技能":
        for item in items:
            if item.get("tags", {}).get("编程", 0) >= 3:
                item["score"] *= 1.15
    elif goal == "交朋友":
        for item in items:
            if item.get("category") == "社团":
                item["score"] *= 1.1

    items.sort(key=lambda x: x["score"], reverse=True)
    return items[:top_n]


def recommend_mentors(user_tags, campus="不限", top_n=5):
    """推荐导师（用于做项目/打比赛）。"""
    mentors = MENTORS.copy()
    if campus != "不限":
        mentors = [m for m in mentors if m["campus"] in (campus, "两校区")]

    for m in mentors:
        m["score"] = cosine_similarity(user_tags, m["tags"])

    mentors.sort(key=lambda x: x["score"], reverse=True)
    return mentors[:top_n]


def render_markdown(results, mentors, user_tags, campus, goal):
    """输出 Markdown 推荐报告。"""
    output = []
    output.append(f"# 广外社团实验室 + 导师推荐报告\n")
    output.append(f"**输入**：校区 `{campus}`、目标 `{goal or '不限'}`、兴趣标签 `{user_tags}`\n")

    # 社团实验室
    output.append("\n## 一、社团 / 实验室推荐（Top {}）\n".format(len(results)))
    output.append("| # | 名称 | 类型 | 校区 | 匹配度 | 核心标签 | 来源 |")
    output.append("|---|---|---|---|---|---|---|")
    for i, r in enumerate(results, 1):
        tags_top = sorted(r["tags"].items(), key=lambda x: -x[1])[:3]
        tags_str = "、".join(f"{k}({v})" for k, v in tags_top)
        output.append(f"| {i} | {r['name']} | {r['category']} | {r['campus']} | {r['score']:.0%} | {tags_str} | {r['source']} |")

    # 导师
    output.append(f"\n## 二、导师推荐（Top {len(mentors)} - 可指导项目/竞赛）\n")
    output.append("| # | 姓名 | 职称 | 学院 | 校区 | 匹配度 | 联系方式 |")
    output.append("|---|---|---|---|---|---|---|")
    for i, m in enumerate(mentors, 1):
        output.append(f"| {i} | {m['name']} | {m['title']} | {m['college']} | {m['campus']} | {m['score']:.0%} | {m['contact']} |")

    output.append("\n## 三、下一步建议\n")
    output.append("1. **社团**：看招新推文（9 月），关注招新群（招新季临时建立）")
    output.append("2. **实验室**：直接联系导师，发套磁邮件（参考 experiences.md 中的模板）")
    output.append("3. **导师**：套磁邮件附简历 + 兴趣简述，等待回复")

    output.append("\n---\n*数据来源：广外各学院官网、广外研究生院导师风采、校团委挑战杯获奖名单、教务部大创项目展*")
    return "\n".join(output)


# ============ CLI ============
def main():
    import argparse
    parser = argparse.ArgumentParser(description="广外社团实验室 + 导师推荐")
    parser.add_argument("--interests", required=True, help="兴趣标签，如 '编程:5,数据:4,AI:5'")
    parser.add_argument("--campus", default="不限", help="大学城/白云山/不限")
    parser.add_argument("--goal", default=None, help="科研经历/评奖加分/学技能/交朋友")
    parser.add_argument("--mentor", action="store_true", help="只输出导师推荐")
    args = parser.parse_args()

    user_tags = parse_interests(args.interests)

    if args.mentor:
        mentors = recommend_mentors(user_tags, args.campus, top_n=8)
        print(json.dumps(mentors, ensure_ascii=False, indent=2))
        return

    results = recommend_clubs_labs(user_tags, args.campus, args.goal, top_n=8)
    mentors = recommend_mentors(user_tags, args.campus, top_n=5)
    print(render_markdown(results, mentors, user_tags, args.campus, args.goal))


if __name__ == "__main__":
    main()