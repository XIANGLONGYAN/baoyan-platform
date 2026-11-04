#!/usr/bin/env python3
"""分类器：把 verified 仓库记录判定为 cat1/cat2/stage/tags。
证据分层加权：目录名 > 描述/名称 > 查询词 > 文件路径（路径数量多、逐条小权重）。
"""
import re

# ---------------- 学科规则（cat1, cat2, 关键词） ----------------
SUBJECT_RULES = [
    ("高等教育", "计算机与人工智能", [
        "计算机", "数据结构", "操作系统", "计算机网络", "编译原理", "数据库", "算法",
        "机器学习", "深度学习", "人工智能", "神经网络", "python", "java", "c++", "cpp",
        "前端开发", "后端", "软件工程", "网络安全", "信息安全", "嵌入式", "单片机", "汇编语言",
        "微机原理", "数字逻辑", "计算机组成", "linux", "爬虫", "自然语言处理", "计算机视觉",
        "computer science", "data structure", "operating system", "computer network",
        "machine learning", "deep learning", "algorithm", "database", "compiler",
        "software engineering", "artificial intelligence", "programming", "neural network",
        "computer vision", "nlp", "distributed system"]),
    ("高等教育", "数学与统计", [
        "高等数学", "线性代数", "概率论", "数理统计", "离散数学", "数值分析", "复变函数",
        "数学分析", "微积分", "运筹学", "拓扑学", "抽象代数", "常微分方程", "偏微分方程",
        "数学建模", "linear algebra", "calculus", "probability theory", "statistics",
        "discrete math", "numerical analysis", "optimization", "mathematical model",
        "mathematics", "algebra", "topology"]),
    ("高等教育", "理工与工程", [
        "大学物理", "普通物理", "化学", "化工", "材料科学", "机械", "土木", "建筑学",
        "电路", "电气", "自动化", "通信原理", "环境工程", "能源", "理论力学", "热力学",
        "流体力学", "光学", "控制理论", "信号与系统", "数字电路", "模拟电路", "工程制图",
        "航空航天", "船舶", "采矿", "冶金", "水利",
        "physics", "chemistry", "mechanical engineering", "civil engineering",
        "circuit", "electronic", "thermodynamics", "signal processing", "control system",
        "material science", "robotics", "electrical engineering", "fluid mechanics"]),
    ("高等教育", "医学与生命科学", [
        "医学", "解剖学", "生理学", "病理学", "药理学", "内科学", "外科学", "妇产科",
        "儿科学", "护理学", "中医学", "药学", "针灸", "医学影像", "诊断学", "公共卫生",
        "生物化学", "分子生物学", "遗传学", "细胞生物学", "免疫学", "微生物学", "流行病",
        "medicine", "anatomy", "physiology", "nursing", "pharmacology", "biology",
        "biochemistry", "genetics", "pathology", "neuroscience", "clinical"]),
    ("高等教育", "经济与管理", [
        "经济学", "金融学", "会计学", "财务管理", "管理学", "市场营销", "人力资源",
        "审计", "电子商务", "物流管理", "国际贸易", "保险学", "证券投资", "公司理财",
        "微观经济", "宏观经济", "计量经济",
        "economics", "finance", "accounting", "marketing", "management", "business",
        "investment", "e-commerce", "supply chain", "entrepreneur"]),
    ("高等教育", "人文与社会科学", [
        "文学", "历史学", "哲学", "法学", "法律", "社会学", "心理学", "新闻学", "传播学",
        "教育学", "外语", "英语专业", "翻译", "政治学", "考古学", "美学", "伦理学",
        "语言学", "文学理论", "史学",
        "history", "philosophy", "literature", "psychology", "law", "sociology",
        "linguistics", "humanities", "political science", "anthropology"]),
    ("思政与通识", "思政与党建", [
        "思政", "党课", "党建", "党史", "马克思主义", "毛泽东思想", "习近平新时代",
        "形势与政策", "团课", "主题教育", "意识形态", "四史", "红色文化", "党风廉政",
        "课程思政", "党的二十"]),
    ("职业教育", "职业技能培训", [
        "职业技能", "技能培训", "职业培训", "技工", "电工培训", "焊工", "汽修", "烹饪",
        "美容美发", "数控", "保育员", "家政", "叉车", "消防培训", "安全生产", "岗前培训",
        "vocational", "apprenticeship", "technical training"]),
    ("职业教育", "考证与升学", [
        "考研", "四六级", "雅思", "托福", "公务员考试", "教师资格证", "会计证",
        "计算机等级", "软考", "司法考试", "专升本", "自学考试", "考编", "面试技巧"]),
    ("教师发展", "教学法与教研", [
        "教学法", "教研", "说课", "微课", "教案", "备课", "班主任", "教师培训",
        "课程标准", "教学反思", "课题研究", "课堂管理", "教学设计",
        "pedagogy", "teaching method", "lesson plan", "curriculum design"]),
    ("模板与工具", "PPT 模板与主题", [
        "ppt模板", "课件模板", "幻灯片模板", "主题模板", "版式设计", "模板下载",
        "powerpoint template", "slide theme", "pptx template", "beautiful slides",
        "ppt theme", "模板合集"]),
    ("模板与工具", "课件制作工具", [
        "ppt生成", "生成ppt", "ai生成ppt", "slides generator", "presentation generator",
        "ppt maker", "markdown to ppt", "ppt转换", "提取ppt", "ppt to ", "slide generator"]),
]

K12_STAGE = [
    ("小学", ["小学", "一年级", "二年级", "三年级", "四年级", "五年级", "六年级",
             "primary school", "elementary school", "小学英语", "小学数学", "小学语文"]),
    ("初中", ["初中", "七年级", "八年级", "九年级", "中考", "初一", "初二", "初三",
             "junior high", "middle school"]),
    ("高中", ["高中", "高一", "高二", "高三", "高考", "人教版必修", "选择性必修",
             "senior high", "high school"]),
    ("中职高职", ["中职", "职高", "高职", "技校", "中专", "职业院校"]),
]

K12_SUBJECT = [
    ("语文", ["语文", "古诗词", "作文教学", "阅读理解", "课文"]),
    ("数学", ["数学", "函数", "几何", "代数", "应用题"]),
    ("英语", ["英语", "语法", "单词", "听力", "english lesson", "english course"]),
    ("物理", ["物理", "physics", "力学", "电磁学"]),
    ("化学", ["化学", "chemistry", "化学方程式", "元素"]),
    ("生物", ["生物", "biology", "细胞", "遗传"]),
    ("历史", ["历史", "history", "朝代"]),
    ("地理", ["地理", "geography", "地图"]),
    ("道德与法治", ["道德与法治", "思想政治", "政治课"]),
    ("科学", ["科学课", "science", "自然"]),
    ("信息技术", ["信息技术", "信息科技", "编程教育", "人工智能教育", "scratch"]),
    ("音体美", ["音乐", "美术", "体育", "艺术"]),
]

UNI_SIGNAL = ["大学", "学院", "本科", "研究生", "硕士", "课程资料", "课程共享", "课程攻略",
              "专业课", "必修", "学分", "lecture", "course material", "course slides",
              "university", "college", "undergraduate", "semester", "syllabus", "tutorial"]

TOOL_SIGNAL = ["generator", "生成器", "生成ppt", "爬虫", "scraper", "converter", "转换器",
               "sdk", "api", "framework", "插件", "plugin", "cli"]
# 名称/描述里出现即视为"工具/应用"仓库（含 ppt 只是副作用）
TOOL_NAME = ["viewer", "reader", "builder", "converter", "generator", "parser", "library",
             "cli", "sdk", "plugin", "skill", "template engine", "to pdf", "to pdf",
             "查看器", "转换器", "生成器", "解析器", "组件", "插件", "工具箱"]
TRAIN_SIGNAL = ["training", "培训", "workshop", "内训", "onboarding", "岗位"]

COURSEWARE_SIGNAL = ["课件", "courseware", "讲义", "教案", "lecture notes", "slides",
                     "ppt", "教学资料", "课程资料", "共享"]

BLACKLIST = ["awesome-", "leetcode", "面试题", "面经", "cheatsheet", "node_modules"]


def hits(text, kws, w, cap=6):
    """命中计分：每个关键词按长度给权重，同类命中数封顶，避免路径刷分。"""
    s, got = 0, []
    for k in kws:
        if k in text:
            s += w * min(len(k), 5)
            got.append(k)
            if len(got) >= cap:
                break
    return s, got


def classify(r):
    name = (r["full_name"] or "").lower()
    desc = (r.get("desc") or "").lower()
    qs = " ".join(r.get("q") or []).lower()
    dirs = " ".join(list((r.get("top_dirs") or {}).keys())).lower()
    paths = " ".join(p for p, _ in (r.get("ppt_paths") or []))
    paths_l = paths.lower()
    pdfs = " ".join(p for p, _ in (r.get("pdf_paths") or [])).lower()

    def total(kws):
        s = 0
        s += hits(dirs, kws, 4)[0]
        s += hits(name, kws, 3)[0]
        s += hits(desc, kws, 3)[0]
        s += hits(qs, kws, 2)[0]
        # 路径：逐关键词计数，权重低但覆盖广
        for k in kws:
            c = paths_l.count(k)
            if c:
                s += min(c, 8)
        return s

    # 1) 工具类优先（否则"AI 生成 PPT"会被归成人文社科）
    tool_s = total(TOOL_SIGNAL)
    gen_s, _ = 0, None
    for c1, c2, kws in SUBJECT_RULES:
        if c2 == "课件制作工具":
            gen_s = total(kws)

    # 2) 学科判定
    scores = sorted(((total(kws), c1, c2) for c1, c2, kws in SUBJECT_RULES),
                    key=lambda t: -t[0])
    subj_s, cat1, cat2 = scores[0][0], scores[0][1], scores[0][2]
    second = scores[1][0] if len(scores) > 1 else 0
    strong = [t for t in scores if t[0] >= 25]
    # 学科分散（前二接近且多个学科都有料）→ 判为综合合集，避免误挂单一学科
    multi = (subj_s >= 40 and second >= 25 and subj_s < second * 1.8 and len(strong) >= 3)

    # 3) 学段
    stage, stage_s = "未标注", 0
    for st, kws in K12_STAGE:
        s = total(kws)
        if s > stage_s:
            stage, stage_s = st, s
    uni_s = total(UNI_SIGNAL)
    is_uni = uni_s >= max(stage_s, 1) or stage_s < 6
    if not is_uni and stage in ("小学", "初中", "高中", "中职高职"):
        subj = "未分科"
        bs = 0
        for sj, kws in K12_SUBJECT:
            s = total(kws)
            if s > bs:
                bs, subj = s, sj
        cat1, cat2 = "基础教育", f"{stage}·{subj}"
    else:
        stage = "大学" if uni_s >= 6 else ("大学" if is_uni and uni_s > stage_s else stage)
        if stage not in ("未标注",) and cat2 not in ("待归类",) and stage in ("小学", "初中", "高中"):
            cat2 = f"{cat2}（{stage}）"

    # 3.5) 培训类仓库（有明确 training/培训 语义，且不是高校课程攻略）
    train_s = 0
    for k in TRAIN_SIGNAL:
        if k in name:
            train_s += 6
        if k in desc:
            train_s += 3
    if train_s >= 6 and "课程攻略" not in desc and "course sharing" not in desc:
        if cat2 not in ("职业技能培训", "考证与升学"):
            cat1, cat2 = "职业教育", "职业技能培训"

    # 4) 工具类覆盖
    if gen_s >= 6 or (tool_s >= 8 and subj_s < gen_s + 6):
        if "模板" in (name + desc) or "template" in (name + desc):
            cat1, cat2 = "模板与工具", "PPT 模板与主题"
        elif gen_s >= 6:
            cat1, cat2 = "模板与工具", "课件制作工具"

    # 4.5) 工具/应用型仓库：本身几乎不含课件，PPT 只是附带样本
    tool_name_s = sum(4 for k in TOOL_NAME if k in name) + sum(2 for k in TOOL_NAME if k in desc[:90])
    if tool_name_s >= 4 and r.get("n_ppt", 0) <= 5 and cat2 != "PPT 模板与主题":
        cat1, cat2 = "模板与工具", "课件制作工具"

    # 5) 兜底
    if multi and cat1 == "高等教育":
        cat1, cat2 = "综合课件库", "高校课程资料合集"
    if subj_s < 6 and cat2 == "待归类":
        cw_s = total(COURSEWARE_SIGNAL)
        if is_uni and (uni_s >= 6 or cw_s >= 10):
            cat1, cat2 = "综合课件库", "高校课程资料合集"
        elif r.get("n_ppt", 0) >= 10:
            cat1, cat2 = "综合课件库", "跨学科大合集"
        elif cw_s >= 4 or r.get("n_ppt", 0) >= 3:
            cat1, cat2 = "综合课件库", "零散课件仓库"
        else:
            cat1, cat2 = "其他", "待归类"

    tags = []
    if r.get("n_ppt", 0) >= 100:
        tags.append("大型库")
    if r.get("n_pdf", 0) >= 50:
        tags.append("含PDF讲义")
    if r.get("archived"):
        tags.append("已归档")
    for t in (r.get("topics") or [])[:8]:
        t = str(t)
        if re.fullmatch(r"[a-z0-9\-\+\.]{2,24}", t):
            tags.append(t)
    # 次要分类（同名学科多样性：一个仓库常同时含多学科课件）
    alt = []
    for sc, c1, c2 in scores[1:4]:
        if sc >= 20 and sc >= subj_s * 0.35 and f"{c1}/{c2}" != f"{cat1}/{cat2}":
            alt.append(f"{c1}/{c2}")
    return cat1, cat2, stage, sorted(set(tags)), alt
