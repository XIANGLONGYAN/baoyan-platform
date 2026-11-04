# -*- coding: utf-8 -*-
"""
推免保研简历优化工作流 v1.0
=====================================================================
引擎逻辑来源：推免保研简历优化提示词.md（核心模块：跨专业方向推荐引擎）
功能：
  1. 读取学员简历 PDF（单个文件或整个目录批量）
  2. 按"能力底座六维模型"扫描信号（Q量化/F田野/P政策/M管理/C传播/I身份）
  3. 套用"专业方向匹配矩阵"自动推荐非本方向可参考专业（三档）
  4. 执行"硬伤检测清单"（成绩排名空缺为阻断级）
  5. 输出：每位学员一份 Markdown 优化报告 + 全部学员汇总 HTML

用法：
  python 简历优化工作流.py [输入路径] [输出目录]
  输入路径可为单个 .pdf，或为含多个 .pdf 的目录（默认 ./学员简历）
  输出目录默认 ./学员优化报告
=====================================================================
"""
import os
import re
import sys
import glob
import datetime
import pdfplumber

# ------------------------------------------------------------------
# 1. 专业方向匹配矩阵（与提示词 md 4.2 保持同步）
#    (方向名, 适配档位, 触发维度, 典型信号)
# ------------------------------------------------------------------
MATRIX = [
    ("工商管理（企管/技经/产业管理）", "高", ["Q", "M"], "量化课高分、团队统筹、项目管理"),
    ("应用经济学（产业/区域经济学）",     "高", ["Q", "F"], "产业分析、区域/行业数据、统计方法"),
    ("旅游管理（文旅融合/会展）",         "高", ["F", "C"], "文旅调研、业态数据、融合路径分析"),
    ("公共管理（行政/教育经济与管理/健康政策）", "高", ["P", "M"], "党政/基层/政策采纳、跨部门协调"),
    ("社会学/民俗学/人类学",              "中", ["F", "P"], "田野调查、非遗、社区/社会研究"),
    ("新闻传播学（健康/体育传播）",        "中", ["C"],     "新闻稿、推文、公开汇报产出"),
    ("马克思主义理论（思政）",            "中", ["I", "P"], "党员、党务/思政经历"),
    ("管理科学与工程（数据科学）",         "潜力", ["Q"],    "统计好但缺实证作品集"),
    ("农林经济管理/农村发展",             "潜力", ["P"],    "乡村、振兴、基层治理"),
    ("教育学（高教/课程论）",             "潜力", ["C"],    "教学、教育宣传经历"),
]
TIER_ORDER = {"高": 0, "中": 1, "潜力": 2}
DIM_NAME = {"Q": "量化基础", "F": "田野与调研", "P": "政策与公共部门",
            "M": "组织与管理", "C": "传播与写作", "I": "身份资本"}


# ------------------------------------------------------------------
# 2. 六维信号扫描
# ------------------------------------------------------------------
def scan_signals(text):
    ev = {k: [] for k in DIM_NAME}

    # Q 量化基础
    for kw in ["微积分", "统计学", "统计", "数学", "概率", "线性代数",
               "Python", "SPSS", "Stata", "数据分析", "量化"]:
        if kw in text:
            ev["Q"].append(kw)
    for m in re.findall(r"(微积分|统计学?|数学)[（(]?\s*(\d{1,3})\s*[分)]", text):
        ev["Q"].append(f"{m[0]}{m[1]}分")

    # F 田野与调研
    for kw in ["访谈", "调研", "问卷", "田野", "样本", "实地", "地市",
               "传承人", "数据采集", "调查"]:
        if kw in text:
            ev["F"].append(kw)
    for n in re.findall(r"(\d+)\s*(?:位|家|项|人|支|份|篇)?\s*(?:访谈|机构|项目|传承人|分队|调研)", text):
        ev["F"].append(f"{n}样本量")

    # P 政策与公共部门
    for kw in ["党委", "党务", "党员", "预备党员", "村委", "基层", "政府",
               "政策", "机关", "宣传部门", "国网", "税务局", "街道", "街道办"]:
        if kw in text:
            ev["P"].append(kw)

    # M 组织与管理
    for kw in ["负责人", "统筹", "团队", "分队", "分管", "协调", "项目管理",
               "培训", "组建", "牵头"]:
        if kw in text:
            ev["M"].append(kw)

    # C 传播与写作
    for kw in ["新闻稿", "推文", "宣传", "汇报", "报告撰写", "简报",
               "公众号", "宣讲", "推文及"]:
        if kw in text:
            ev["C"].append(kw)

    # I 身份资本
    for kw in ["党员", "预备党员", "团支书", "团干部", "奖学金", "优秀学生",
               "优秀团干", "优秀学生干部", "荣誉", "社会实践之星", "十佳", "三好"]:
        if kw in text:
            ev["I"].append(kw)

    return ev


def signals_hit(ev):
    return {k: (len(v) > 0) for k, v in ev.items()}


# ------------------------------------------------------------------
# 3. 硬伤检测（阻断级）
# ------------------------------------------------------------------
def detect_flaws(text):
    flaws = []

    # 成绩排名 / 加权平均分空缺（阻断级）
    m = re.search(r"(?:专业排名|加权平均分)[：: ]*([^\n，。；,;]{0,14})", text)
    rank_val = m.group(1).strip() if m else ""
    if not re.search(r"\d", rank_val):
        flaws.append("【阻断】专业排名/加权平均分空缺——推免外校首看排名百分比，必须补齐")

    # 英语六级 / 雅思
    m6 = re.search(r"(?:英语六级|CET-?6|六级)[^0-9]{0,6}(\d{2,3})", text)
    if not m6:
        flaws.append("【重要】未检索到英语六级/雅思成绩，建议补明（目标六级≥500）")
    else:
        s = int(m6.group(1))
        if s < 500:
            flaws.append(f"【提示】英语六级 {s} 分，建议刷分或补雅思 6.5")

    # 论文
    if not re.search(r"作者|发表|DOI|期刊|论文|报告会", text):
        flaws.append("【重要】未检索到论文/期刊发表记录")

    # 省部级以上竞赛 / 项目
    if not re.search(r"挑战杯|大创|互联网\+|竞赛|三等奖|一等奖|立项|结项", text):
        flaws.append("【提示】未检索到省部级以上竞赛/项目记录")

    return flaws


# ------------------------------------------------------------------
# 4. 跨专业方向推荐
# ------------------------------------------------------------------
def recommend(ev_hit):
    recs = []
    for name, tier, dims, signal in MATRIX:
        hit = sum(1 for d in dims if ev_hit.get(d))
        # 高适配要求维度全中（≥2）；中/潜力档单维度命中即可
        if (tier == "高" and hit >= 2) or (tier != "高" and hit >= 1):
            recs.append((name, tier, signal))
    recs.sort(key=lambda x: TIER_ORDER[x[1]])
    return recs


# ------------------------------------------------------------------
# 5. 报告生成
# ------------------------------------------------------------------
def extract_name(text):
    m = re.search(r"([\u4e00-\u9fa5]{2,4})\s*\n?\s*电话", text)
    if m:
        return m.group(1)
    for line in text.splitlines():
        line = line.strip()
        if line and not re.search(r"电话|邮箱|政治|教育背景", line):
            return line[:4]
    return "未知学员"


def build_md(name, ev, ev_hit, recs, flaws):
    L = []
    L.append(f"# 推免保研简历优化报告 · {name}\n")
    L.append(f"> 生成时间：{datetime.date.today()} ｜ 引擎：推免保研简历优化提示词 v1.0\n")

    L.append("## 一、能力底座六维画像")
    for k in ["Q", "F", "P", "M", "C", "I"]:
        status = "✅ 命中" if ev_hit[k] else "⬜ 未显见"
        evd = "；".join(ev[k][:6]) if ev[k] else "—"
        L.append(f"- **{DIM_NAME[k]}（{k}）**：{status} ｜ 证据：{evd}")

    L.append("\n## 二、跨专业方向推荐（非本方向可参考）")
    L.append("| 方向 | 适配度 | 典型信号 |")
    L.append("|---|---|---|")
    if recs:
        for n, tier, signal in recs:
            L.append(f"| {n} | {tier} | {signal} |")
    else:
        L.append("| — | — | 证据不足，建议补充量化/调研/党政类经历 |")

    L.append("\n## 三、硬伤检测清单（阻断级）")
    if flaws:
        for f in flaws:
            L.append(f"- {f}")
    else:
        L.append("- 未发现明显阻断级硬伤")

    L.append("\n## 四、优化行动清单（按优先级）")
    pri = 1
    for f in flaws:
        if "阻断" in f:
            L.append(f"{pri}. 【阻断·学生】补齐成绩排名/加权平均分并注明百分比（推免外校首看排名百分比，必须补齐）")
            pri += 1
    L.append(f"{pri}. 【叙事·学管师】按提示词4.3软化专业边界，把体育类经历改写为交叉学科叙事，前置硬证据（分数/样本量/采纳层级）")
    pri += 1
    L.append(f"{pri}. 【补强·学生】针对高适配方向（工商/应经/旅管/公管）补充对应该方向课程或作品集")
    return "\n".join(L)


def build_html(rows):
    cards = ""
    for r in rows:
        rec_html = "".join(f'<span class="tag {t}">{n.split("（")[0]}</span>' for n, t, _ in r["recs"])
        flaws_html = "".join(f"<li>{f}</li>" for f in r["flaws"]) or "<li>无明显阻断硬伤</li>"
        cards += f"""
        <div class="card">
          <h3>{r['name']}</h3>
          <div class="recs">{rec_html or '证据不足，建议补充经历'}</div>
          <ul class="flaws">{flaws_html}</ul>
        </div>"""
    return f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
    <title>推免保研简历优化 · 学员汇总</title>
    <style>
    body{{font-family:-apple-system,'Segoe UI','PingFang SC',sans-serif;background:#f5f7fa;margin:0;padding:24px;color:#1f2937}}
    h1{{font-size:22px;margin:0 0 4px}} .sub{{color:#6b7280;font-size:13px;margin-bottom:20px}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}}
    .card{{background:#fff;border-radius:12px;padding:16px;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
    .card h3{{margin:0 0 10px;font-size:16px}}
    .recs{{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;min-height:28px}}
    .tag{{font-size:12px;padding:3px 9px;border-radius:999px;color:#fff}}
    .tag.高{{background:#2563eb}} .tag.中{{background:#7c3aed}} .tag.潜力{{background:#0891b2}}
    .flaws{{margin:0;padding-left:18px;font-size:12px;color:#b91c1c;line-height:1.6}}
    </style></head><body>
    <h1>推免保研简历优化 · 学员汇总</h1>
    <div class="sub">引擎：推免保研简历优化提示词 v1.0 ｜ 生成：{datetime.date.today()}</div>
    <div class="grid">{cards}</div></body></html>"""


# ------------------------------------------------------------------
# 6. 主流程
# ------------------------------------------------------------------
def process_pdf(path, out_dir):
    with pdfplumber.open(path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    name = extract_name(text)
    ev = scan_signals(text)
    ev_hit = signals_hit(ev)
    flaws = detect_flaws(text)
    recs = recommend(ev_hit)
    md = build_md(name, ev, ev_hit, recs, flaws)
    os.makedirs(out_dir, exist_ok=True)
    md_path = os.path.join(out_dir, f"{name}_优化报告.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    return {"name": name, "recs": recs, "flaws": flaws, "md": md_path}


def main():
    args = sys.argv[1:]
    inp = args[0] if args else os.path.join(os.getcwd(), "学员简历")
    out = args[1] if len(args) > 1 else os.path.join(os.getcwd(), "学员优化报告")

    files = []
    if os.path.isdir(inp):
        files = sorted(glob.glob(os.path.join(inp, "*.pdf")))
    elif os.path.isfile(inp):
        files = [inp]

    if not files:
        print("未找到简历 PDF。请把学员简历放入 '学员简历/' 目录，或传入单个 PDF 路径。")
        return

    rows = []
    for fp in files:
        print("处理：", fp)
        rows.append(process_pdf(fp, out))

    html = build_html(rows)
    html_path = os.path.join(out, "汇总.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"\n完成：{len(rows)} 份报告 → {out}")
    for r in rows:
        print(f"  - {r['name']}: 推荐 {len(r['recs'])} 个方向, 硬伤 {len(r['flaws'])} 项")


if __name__ == "__main__":
    main()
