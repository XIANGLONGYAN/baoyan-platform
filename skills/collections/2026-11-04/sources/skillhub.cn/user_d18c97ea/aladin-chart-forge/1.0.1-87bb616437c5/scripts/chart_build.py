#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aladin-chart-forge :: chart_build.py
第 2 步 · 分析与制图：读取 IR (aladin.chart/v1)，完成
  - 数据体检（缺失 / 异常值 IQR / 分布 / 维度）
  - 智能图表选型（按数据形态推荐最优图表族）
  - 纯标准库 SVG 渲染引擎（柱状 / 水平柱 / 折线 / 面积 / 饼 / 环 / 堆叠柱 / 雷达 / 散点 共 9 类）
  - 数据质量评分（A-D 门禁）

纯 Python 标准库，零第三方依赖，离线可跑；确定性（同输入同输出）。

退出码：
  0 = 成功（含 REVIEW 门禁）
  2 = 缺 IR / 解析失败 / 无可用数值列
"""
import argparse
import json
import math
import re
import sys

SCHEMA = "aladin.chart/v1"

# 色盲安全调色板（Okabe-Ito 扩展）
PALETTE = ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2",
           "#D55E00", "#CC79A7", "#999999", "#882255", "#44AA99"]
GRID = "#d9d9d9"
AXIS = "#444444"
TXT = "#222222"

W, H = 680, 420
ML, MR, MT, MB = 64, 24, 48, 56  # margins


# ----------------------------------------------------------------------------
# 工具
# ----------------------------------------------------------------------------
def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return ("%.2f" % v).rstrip("0").rstrip(".")
    return str(v)


def color(i):
    return PALETTE[i % len(PALETTE)]


def _to_float(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("，", "").replace(
        "¥", "").replace("￥", "").replace("$", "").replace("%", "")
    try:
        return float(s)
    except ValueError:
        return None


def is_ordinal(cats):
    """类别是否像时间/月份/序号（适合折线/面积）。"""
    if not cats:
        return False
    pat = re.compile(r"^\d{4}[-/年]\d{1,2}|^\d{1,2}月$|^\d+$|^Q[1-4]$|周|星期|季度")
    hit = sum(1 for c in cats if pat.search(str(c)))
    return hit / len(cats) >= 0.6


# ----------------------------------------------------------------------------
# 数据准备
# ----------------------------------------------------------------------------
def prepare(ir):
    cols = ir["columns"]
    rows = ir["rows"]
    num_cols = [c["name"] for c in cols if c["dtype"] == "num"]
    cat_cols = [c["name"] for c in cols if c["dtype"] == "str"]

    def distinct(col):
        return len(set(str(r.get(col, "")) for r in rows))

    # 形状判定（关键：区分「分类多指标」与「两变量相关性散点」）
    # 规则：数值列 >=3 -> 分类多指标；数值列 ==2 -> 散点（字符串列作点标签）；
    #       数值列 ==1 -> 分类单指标（有类别）或序列；数值列 0 -> 频次。
    if len(num_cols) >= 3:
        cat_col = cat_cols[0] if cat_cols else None
        if cat_col:
            seen = []
            for r in rows:
                v = r.get(cat_col, "")
                if v not in seen:
                    seen.append(v)
            categories = seen
        else:
            categories = [str(i + 1) for i in range(len(rows))]
        measures = []
        for nc in num_cols:
            vals = []
            for c in categories:
                cell = None
                for r in rows:
                    if (cat_col and r.get(cat_col, "") == c) or (not cat_col):
                        cell = r.get(nc, "")
                        if not cat_col:
                            break
                vals.append(_to_float(cell))
            measures.append({"name": nc, "values": vals})
        shape = "category+measures"
        ordinal = is_ordinal(categories)
        scatter = None
    elif len(num_cols) == 2:
        xc, yc = num_cols[0], num_cols[1]
        label_col = cat_cols[0] if cat_cols else None
        pts = []
        for r in rows:
            x, y = _to_float(r.get(xc, "")), _to_float(r.get(yc, ""))
            if x is not None and y is not None:
                lab = str(r.get(label_col, "")) if label_col else ""
                pts.append((x, y, lab))
        categories = ["点%d" % (i + 1) for i in range(len(rows))]
        measures = [{"name": nc, "values": [_to_float(r.get(nc, "")) for r in rows]}
                    for nc in num_cols]
        shape = "scatter"
        ordinal = False
        scatter = {"x_name": xc, "y_name": yc, "points": pts}
    elif len(num_cols) == 1:
        nc = num_cols[0]
        if cat_cols:
            cat_col = cat_cols[0]
            seen = []
            for r in rows:
                v = r.get(cat_col, "")
                if v not in seen:
                    seen.append(v)
            categories = seen
            vals = []
            for c in categories:
                v = None
                for r in rows:
                    if r.get(cat_col, "") == c:
                        v = _to_float(r.get(nc, ""))
                        break
                vals.append(v)
            measures = [{"name": nc, "values": vals}]
            shape = "category+measures"
            ordinal = is_ordinal(categories)
        else:
            categories = [str(i + 1) for i in range(len(rows))]
            measures = [{"name": nc, "values": [_to_float(r.get(nc, "")) for r in rows]}]
            shape = "index+measure"
            ordinal = True
        scatter = None
    else:
        # 仅类别列：做频次柱
        from collections import Counter
        cc = cat_cols[0] if cat_cols else None
        cnt = Counter(str(r.get(cc, "")) for r in rows) if cc else Counter()
        categories = list(cnt.keys())
        measures = [{"name": "频次", "values": [cnt[c] for c in categories]}]
        shape = "frequency"
        ordinal = False
        scatter = None
        cat_col = cc

    return {
        "categories": categories,
        "measures": measures,
        "shape": shape,
        "ordinal": ordinal,
        "cat_col": cat_col if "cat_col" in dir() else (cat_cols[0] if cat_cols and len(num_cols) == 1 else None),
        "scatter": scatter,
        "num_cols": num_cols,
        "cat_cols": cat_cols,
    }


# ----------------------------------------------------------------------------
# 体检 + 评分
# ----------------------------------------------------------------------------
def profile(ir):
    prof = []
    for c in ir["columns"]:
        name, dtype = c["name"], c["dtype"]
        raw = [r.get(name, "") for r in ir["rows"]]
        if dtype == "num":
            vals = [_to_float(v) for v in raw]
            nonmiss = [v for v in vals if v is not None]
            missing = sum(1 for v in vals if v is None)
            rec = {
                "name": name, "dtype": "num", "missing": missing,
                "missing_pct": round(missing / len(vals) * 100, 1) if vals else 0,
                "count": len(nonmiss),
            }
            if nonmiss:
                rec["min"] = min(nonmiss)
                rec["max"] = max(nonmiss)
                rec["mean"] = sum(nonmiss) / len(nonmiss)
                sd = (sum((x - rec["mean"]) ** 2 for x in nonmiss) /
                      max(1, len(nonmiss) - 1)) ** 0.5
                rec["std"] = sd
                sv = sorted(nonmiss)
                q1 = sv[len(sv) // 4]
                q3 = sv[3 * len(sv) // 4]
                iqr = q3 - q1
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                outs = [x for x in nonmiss if x < lo or x > hi]
                rec["outliers"] = outs
            else:
                rec["outliers"] = []
            prof.append(rec)
        else:
            from collections import Counter
            nonmiss = [v for v in raw if str(v).strip() != ""]
            missing = sum(1 for v in raw if str(v).strip() == "")
            cnt = Counter(str(v) for v in nonmiss)
            prof.append({
                "name": name, "dtype": "str", "missing": missing,
                "missing_pct": round(missing / len(raw) * 100, 1) if raw else 0,
                "distinct": len(cnt),
                "top": cnt.most_common(3),
                "outliers": [],
            })
    return prof


def score(ir, prof, prep):
    n_rows = max(1, ir["source"]["row_count"])
    n_cols = max(1, ir["source"]["col_count"])
    total_cells = n_rows * n_cols
    miss_cells = sum(p["missing"] for p in prof)
    miss_rate = miss_cells / total_cells if total_cells else 0
    out_cells = sum(len(p.get("outliers", [])) for p in prof)
    has_num = any(p["dtype"] == "num" for p in prof)

    issues = []
    if not has_num:
        issues.append({"level": "P0", "msg": "无数值列，无法绘制量化图表（仅可做频次统计）"})
    if miss_rate > 0.1:
        issues.append({"level": "P1", "msg": "缺失率 %.1f%%，建议先补齐或标注" % (miss_rate * 100)})
    elif miss_rate > 0:
        issues.append({"level": "P2", "msg": "缺失率 %.1f%%" % (miss_rate * 100)})
    if out_cells > 0:
        issues.append({"level": "P1", "msg": "检测到 %d 个疑似异常值（IQR 1.5 倍）" % out_cells})

    val = 100
    val -= min(40, miss_rate * 100)
    val -= min(20, out_cells * 2)
    if not has_num:
        val -= 30
    val = max(0, round(val))
    grade = "A" if val >= 90 else "B" if val >= 75 else "C" if val >= 60 else "D"
    return {"value": val, "grade": grade, "issues": issues,
            "missing_rate": round(miss_rate, 4)}


# ----------------------------------------------------------------------------
# SVG 渲染
# ----------------------------------------------------------------------------
def _axis_frame():
    return ('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.2"/>'
            % (ML, H - MB, W - MR, H - MB, AXIS) +
            '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.2"/>'
            % (ML, MT, ML, H - MB, AXIS))


def render_bar(prep, title, grouped=True):
    cats = prep["categories"]
    measures = prep["measures"]
    n = len(cats)
    if n == 0:
        return ""
    plot_w = W - ML - MR
    plot_h = H - MT - MB
    maxv = max([v for m in measures for v in m["values"] if v is not None] or [1])
    maxv = max(maxv, 1e-9)
    # y 网格
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    svg.append(_axis_frame())
    ticks = 4
    for t in range(ticks + 1):
        yv = maxv * t / ticks
        y = (H - MB) - plot_h * t / ticks
        svg.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s"/>' % (ML, y, W - MR, y, GRID))
        svg.append('<text x="%d" y="%d" font-size="10" fill="%s" text-anchor="end">%s</text>' % (ML - 6, y + 3, TXT, fmt(yv)))
    group_w = plot_w / n
    mcount = len(measures)
    bw = group_w * 0.7 / max(1, mcount)
    for i, c in enumerate(cats):
        gx = ML + group_w * i + group_w * 0.15
        for j, m in enumerate(measures):
            v = m["values"][i]
            if v is None:
                continue
            bh = plot_h * v / maxv
            x = gx + bw * j
            y = (H - MB) - bh
            svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"><title>%s: %s=%s</title></rect>'
                       % (x, y, bw * 0.92, bh, color(j), esc(c), esc(m["name"]), fmt(v)))
    # x 标签
    for i, c in enumerate(cats):
        x = ML + group_w * i + group_w / 2
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>'
                   % (x, H - MB + 16, TXT, esc(str(c)[:8])))
    if mcount > 1:
        lx = ML
        for j, m in enumerate(measures):
            svg.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, MT - 6, color(j)))
            svg.append('<text x="%d" y="%d" font-size="10" fill="%s">%s</text>' % (lx + 14, MT + 3, TXT, esc(m["name"])))
            lx += 16 + len(m["name"]) * 7 + 10
    svg.append('</svg>')
    return "".join(svg)


def render_hbar(prep, title):
    cats = prep["categories"]
    measures = prep["measures"]
    n = len(cats)
    if n == 0:
        return ""
    plot_w = W - ML - MR
    plot_h = H - MT - MB
    maxv = max([v for m in measures for v in m["values"] if v is not None] or [1])
    maxv = max(maxv, 1e-9)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    svg.append(_axis_frame())
    row_h = plot_h / n
    for t in range(5):
        xv = maxv * t / 4
        x = ML + plot_w * t / 4
        svg.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s"/>' % (x, MT, x, H - MB, GRID))
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>' % (x, H - MB + 16, TXT, fmt(xv)))
    mcount = len(measures)
    for i, c in enumerate(cats):
        y = MT + row_h * i + row_h * 0.18
        bh = row_h * 0.64 / max(1, mcount)
        for j, m in enumerate(measures):
            v = m["values"][i]
            if v is None:
                continue
            bw = plot_w * v / maxv
            svg.append('<rect x="%d" y="%.1f" width="%.1f" height="%.1f" fill="%s"><title>%s: %s=%s</title></rect>'
                       % (ML, y + bh * j, bw, bh * 0.92, color(j), esc(c), esc(m["name"]), fmt(v)))
        svg.append('<text x="%d" y="%.1f" font-size="10" fill="%s" text-anchor="end">%s</text>'
                   % (ML - 6, y + row_h * 0.64 / 2, TXT, esc(str(c)[:14])))
    svg.append('</svg>')
    return "".join(svg)


def render_line(prep, title, area=False):
    cats = prep["categories"]
    measures = prep["measures"]
    n = len(cats)
    if n == 0:
        return ""
    plot_w = W - ML - MR
    plot_h = H - MT - MB
    allv = [v for m in measures for v in m["values"] if v is not None] or [0, 1]
    maxv, minv = max(allv), min(allv)
    if maxv == minv:
        maxv += 1
    span = maxv - minv
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    svg.append(_axis_frame())
    for t in range(5):
        yv = minv + span * t / 4
        y = (H - MB) - plot_h * t / 4
        svg.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s"/>' % (ML, y, W - MR, y, GRID))
        svg.append('<text x="%d" y="%.1f" font-size="10" fill="%s" text-anchor="end">%s</text>' % (ML - 6, y + 3, TXT, fmt(yv)))
    for j, m in enumerate(measures):
        pts = []
        for i, c in enumerate(cats):
            v = m["values"][i]
            if v is None:
                continue
            x = ML + plot_w * (i / max(1, n - 1))
            y = (H - MB) - plot_h * (v - minv) / span
            pts.append((x, y))
        if area and len(pts) > 1:
            dpath = "M%.1f %.1f " % pts[0] + " ".join("L%.1f %.1f" % p for p in pts[1:])
            dpath += " L%.1f %.1f L%.1f %.1f Z" % (pts[-1][0], H - MB, pts[0][0], H - MB)
            svg.append('<path d="%s" fill="%s" fill-opacity="0.18" stroke="none"/>' % (dpath, color(j)))
        dpath = "M%.1f %.1f " % pts[0] + " ".join("L%.1f %.1f" % p for p in pts[1:]) if pts else ""
        svg.append('<path d="%s" fill="none" stroke="%s" stroke-width="2"/>' % (dpath, color(j)))
        for (x, y) in pts:
            svg.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="%s"/>' % (x, y, color(j)))
    for i, c in enumerate(cats):
        x = ML + plot_w * (i / max(1, n - 1))
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>'
                   % (x, H - MB + 16, TXT, esc(str(c)[:8])))
    lx = ML
    for j, m in enumerate(measures):
        svg.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, MT - 6, color(j)))
        svg.append('<text x="%d" y="%d" font-size="10" fill="%s">%s</text>' % (lx + 14, MT + 3, TXT, esc(m["name"])))
        lx += 16 + len(m["name"]) * 7 + 10
    svg.append('</svg>')
    return "".join(svg)


def render_pie(prep, title, donut=False):
    measures = prep["measures"]
    cats = prep["categories"]
    if not measures:
        return ""
    vals = [(c, v) for c, v in zip(cats, measures[0]["values"]) if v is not None and v > 0]
    total = sum(v for _, v in vals)
    if total <= 0:
        return ""
    cx, cy, r = W / 2, H / 2 + 10, 130
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    a0 = -math.pi / 2
    for k, (c, v) in enumerate(vals):
        a1 = a0 + 2 * math.pi * v / total
        large = 1 if (a1 - a0) > math.pi else 0
        x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        if donut:
            ri = r * 0.55
            xi0, yi0 = cx + ri * math.cos(a0), cy + ri * math.sin(a0)
            xi1, yi1 = cx + ri * math.cos(a1), cy + ri * math.sin(a1)
            d = ('M%.1f %.1f A%.1f %.1f 0 %d 1 %.1f %.1f L%.1f %.1f A%.1f %.1f 0 %d 0 %.1f %.1f Z'
                 % (x0, y0, r, r, large, x1, y1, xi1, yi1, ri, ri, large, xi0, yi0))
        else:
            d = 'M%.1f %.1f A%.1f %.1f 0 %d 1 %.1f %.1f L%.1f %.1f Z' % (cx, cy, r, r, large, x1, y1, x0, y0)
        pct = v / total * 100
        svg.append('<path d="%s" fill="%s"><title>%s: %s (%.1f%%)</title></path>' % (d, color(k), esc(c), fmt(v), pct))
        # 标签
        mid = (a0 + a1) / 2
        lx, ly = cx + (r + 16) * math.cos(mid), cy + (r + 16) * math.sin(mid)
        svg.append('<text x="%.1f" y="%.1f" font-size="10" fill="%s" text-anchor="middle">%s %.0f%%</text>'
                   % (lx, ly, TXT, esc(str(c)[:6]), pct))
        a0 = a1
    svg.append('</svg>')
    return "".join(svg)


def render_stacked(prep, title):
    cats = prep["categories"]
    measures = prep["measures"]
    n = len(cats)
    if n == 0 or not measures:
        return ""
    plot_w = W - ML - MR
    plot_h = H - MT - MB
    totals = []
    for i in range(n):
        totals.append(sum(m["values"][i] for m in measures if m["values"][i] is not None))
    maxv = max(totals) if totals else 1
    maxv = max(maxv, 1e-9)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    svg.append(_axis_frame())
    for t in range(5):
        yv = maxv * t / 4
        y = (H - MB) - plot_h * t / 4
        svg.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s"/>' % (ML, y, W - MR, y, GRID))
        svg.append('<text x="%d" y="%.1f" font-size="10" fill="%s" text-anchor="end">%s</text>' % (ML - 6, y + 3, TXT, fmt(yv)))
    group_w = plot_w / n
    bw = group_w * 0.6
    for i, c in enumerate(cats):
        x = ML + group_w * i + (group_w - bw) / 2
        base = 0.0
        for j, m in enumerate(measures):
            v = m["values"][i]
            if v is None:
                continue
            bh = plot_h * v / maxv
            y = (H - MB) - plot_h * (base + v) / maxv
            svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"><title>%s: %s=%s</title></rect>'
                       % (x, y, bw, bh, color(j), esc(c), esc(m["name"]), fmt(v)))
            base += v
    for i, c in enumerate(cats):
        x = ML + group_w * i + group_w / 2
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>' % (x, H - MB + 16, TXT, esc(str(c)[:8])))
    lx = ML
    for j, m in enumerate(measures):
        svg.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, MT - 6, color(j)))
        svg.append('<text x="%d" y="%d" font-size="10" fill="%s">%s</text>' % (lx + 14, MT + 3, TXT, esc(m["name"])))
        lx += 16 + len(m["name"]) * 7 + 10
    svg.append('</svg>')
    return "".join(svg)


def render_radar(prep, title):
    cats = prep["categories"]
    measures = prep["measures"]
    if not cats or not measures:
        return ""
    cx, cy, R = W / 2, H / 2 + 10, 140
    nax = len(cats)
    # 每轴按该轴上所有系列最大值归一
    maxes = []
    for i in range(nax):
        mx = max([m["values"][i] for m in measures if m["values"][i] is not None] or [1])
        maxes.append(max(mx, 1e-9))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    # 网格圈
    for ring in range(1, 5):
        rr = R * ring / 4
        pts = []
        for i in range(nax):
            ang = -math.pi / 2 + 2 * math.pi * i / nax
            pts.append("%.1f,%.1f" % (cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        svg.append('<polygon points="%s" fill="none" stroke="%s"/>' % (" ".join(pts), GRID))
    # 轴线 + 标签
    for i in range(nax):
        ang = -math.pi / 2 + 2 * math.pi * i / nax
        x, y = cx + R * math.cos(ang), cy + R * math.sin(ang)
        svg.append('<line x1="%d" y1="%d" x2="%.1f" y2="%.1f" stroke="%s"/>' % (cx, cy, x, y, GRID))
        lx, ly = cx + (R + 14) * math.cos(ang), cy + (R + 14) * math.sin(ang)
        svg.append('<text x="%.1f" y="%.1f" font-size="9" fill="%s" text-anchor="middle">%s</text>' % (lx, ly, TXT, esc(str(cats[i])[:8])))
    # 多边形
    for j, m in enumerate(measures):
        pts = []
        for i in range(nax):
            v = m["values"][i]
            norm = (v / maxes[i]) if v is not None else 0
            ang = -math.pi / 2 + 2 * math.pi * i / nax
            rr = R * norm
            pts.append("%.1f,%.1f" % (cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        svg.append('<polygon points="%s" fill="%s" fill-opacity="0.18" stroke="%s" stroke-width="2"/>' % (" ".join(pts), color(j), color(j)))
    lx = ML
    for j, m in enumerate(measures):
        svg.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, MT - 6, color(j)))
        svg.append('<text x="%d" y="%d" font-size="10" fill="%s">%s</text>' % (lx + 14, MT + 3, TXT, esc(m["name"])))
        lx += 16 + len(m["name"]) * 7 + 10
    svg.append('</svg>')
    return "".join(svg)


def render_scatter(prep, title):
    sc = prep["scatter"]
    if not sc or not sc["points"]:
        return ""
    pts = sc["points"]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    plot_w = W - ML - MR
    plot_h = H - MT - MB
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmax == xmin:
        xmax += 1
    if ymax == ymin:
        ymax += 1
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Segoe UI,Microsoft YaHei,sans-serif">' % (W, H)]
    svg.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ML, TXT, esc(title)))
    svg.append('<text x="%d" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>' % (ML + plot_w / 2, H - 6, TXT, esc(sc["x_name"])))
    svg.append('<text x="%d" y="%d" font-size="10" fill="%s" text-anchor="middle" transform="rotate(-90 14 %d)">%s</text>' % (14, MT + plot_h / 2, TXT, MT + plot_h / 2, esc(sc["y_name"])))
    svg.append(_axis_frame())
    for t in range(5):
        xv = xmin + (xmax - xmin) * t / 4
        yv = ymin + (ymax - ymin) * t / 4
        gx = ML + plot_w * t / 4
        gy = (H - MB) - plot_h * t / 4
        svg.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s"/>' % (gx, MT, gx, H - MB, GRID))
        svg.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s"/>' % (ML, gy, W - MR, gy, GRID))
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>' % (gx, H - MB + 16, TXT, fmt(xv)))
        svg.append('<text x="%d" y="%.1f" font-size="10" fill="%s" text-anchor="end">%s</text>' % (ML - 6, gy + 3, TXT, fmt(yv)))
    for (x, y, lab) in pts:
        px = ML + plot_w * (x - xmin) / (xmax - xmin)
        py = (H - MB) - plot_h * (y - ymin) / (ymax - ymin)
        tip = ("%s: " % esc(lab)) if lab else ""
        svg.append('<circle cx="%.1f" cy="%.1f" r="4" fill="%s" fill-opacity="0.7"><title>%s(%s, %s)</title></circle>'
                   % (px, py, PALETTE[0], tip, fmt(x), fmt(y)))
    svg.append('</svg>')
    return "".join(svg)


# ----------------------------------------------------------------------------
# 推荐 + 制图
# ----------------------------------------------------------------------------
def recommend(prep):
    recs = []
    shape = prep["shape"]
    mcount = len(prep["measures"])
    ncat = len(prep["categories"])
    if shape == "scatter":
        recs.append({"type": "scatter", "title": "散点图 · %s vs %s" % (prep["scatter"]["x_name"], prep["scatter"]["y_name"]),
                     "reason": "检测到两列数值且无类别列，适合看相关性与离群点", "priority": 1})
    elif shape == "frequency":
        recs.append({"type": "bar", "title": "频次分布柱状图", "reason": "仅类别列，按出现频次统计", "priority": 1})
    elif shape == "index+measure":
        recs.append({"type": "bar", "title": "数值序列柱状图", "reason": "单列数值，按行序号分布", "priority": 1})
        if ncat >= 3:
            recs.append({"type": "line", "title": "数值序列折线图", "reason": "序列适合看趋势", "priority": 2})
    else:  # category+measures
        if mcount == 1:
            recs.append({"type": "bar", "title": "分类柱状图", "reason": "单指标 × 类别，柱状最直观", "priority": 1})
            if ncat <= 8 and all((prep["measures"][0]["values"][i] or 0) >= 0 for i in range(ncat)):
                recs.append({"type": "pie", "title": "占比饼图", "reason": "类别少且非负，适合看占比", "priority": 2})
                recs.append({"type": "donut", "title": "占比环图", "reason": "饼图变体，中心可放总量", "priority": 3})
            if ncat > 6:
                recs.append({"type": "hbar", "title": "分类水平柱状图", "reason": "类别多，横向更易读", "priority": 2})
        else:
            recs.append({"type": "grouped", "title": "分组柱状图", "reason": "多指标 × 类别，分组对比", "priority": 1})
            recs.append({"type": "stacked", "title": "堆叠柱状图", "reason": "看总量与构成", "priority": 2})
            recs.append({"type": "radar", "title": "多维雷达图", "reason": "多指标综合对比形态", "priority": 3})
            if prep["ordinal"]:
                recs.append({"type": "line", "title": "趋势折线图", "reason": "类别含时间/序号，看趋势", "priority": 1})
                recs.append({"type": "area", "title": "趋势面积图", "reason": "趋势+体量感", "priority": 2})
            else:
                recs.append({"type": "line", "title": "多序列折线图", "reason": "多指标走势对比", "priority": 2})
                recs.append({"type": "area", "title": "多序列面积图", "reason": "多指标体量对比", "priority": 3})
    return recs


def render_by_type(prep, rtype, title):
    if rtype == "scatter":
        return render_scatter(prep, title)
    if rtype == "pie":
        return render_pie(prep, title, donut=False)
    if rtype == "donut":
        return render_pie(prep, title, donut=True)
    if rtype == "stacked":
        return render_stacked(prep, title)
    if rtype == "radar":
        return render_radar(prep, title)
    if rtype == "line":
        return render_line(prep, title, area=False)
    if rtype == "area":
        return render_line(prep, title, area=True)
    if rtype == "hbar":
        return render_hbar(prep, title)
    # bar / grouped
    return render_bar(prep, title)


def main():
    ap = argparse.ArgumentParser(description="aladin-chart-forge 分析与制图")
    ap.add_argument("--ir", required=True, help="IR JSON 路径")
    ap.add_argument("--out", required=True, help="输出 build JSON 路径")
    ap.add_argument("--chart", help="强制只生成指定类型（scatter/pie/donut/stacked/radar/line/area/hbar/bar/grouped）")
    ap.add_argument("--max-charts", type=int, default=8, help="最多生成图表数（默认 8）")
    args = ap.parse_args()

    try:
        ir = json.load(open(args.ir, encoding="utf-8"))
    except Exception as e:
        sys.stderr.write("错误：读取 IR 失败 - %s\n" % e)
        return 2
    if ir.get("schema") != SCHEMA:
        sys.stderr.write("错误：IR schema 不匹配\n")
        return 2

    prof = profile(ir)
    prep = prepare(ir)
    sc = score(ir, prof, prep)
    recs = recommend(prep)

    # 选定要生成的图表
    if args.chart:
        chosen = [r for r in recs if r["type"] == args.chart] or \
                 [{"type": args.chart, "title": args.chart, "reason": "手动指定", "priority": 0}]
    else:
        chosen = sorted(recs, key=lambda r: r["priority"])[:args.max_charts]

    charts = []
    for idx, r in enumerate(chosen, 1):
        svg = render_by_type(prep, r["type"], r["title"])
        if not svg:
            continue
        charts.append({"id": "chart_%d" % idx, "type": r["type"],
                       "title": r["title"], "reason": r["reason"], "svg": svg})

    # 数据矩阵（供报告导出 CSV）
    data_matrix = {"columns": [c["name"] for c in ir["columns"]],
                   "rows": [[r.get(c["name"], "") for c in ir["columns"]] for r in ir["rows"]]}

    build = {
        "schema": SCHEMA,
        "ir_summary": ir["source"],
        "shape": prep["shape"],
        "profile": prof,
        "recommendations": recs,
        "charts": charts,
        "score": sc,
        "data_matrix": data_matrix,
        "meta": {"deterministic": True},
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(build, f, ensure_ascii=False, sort_keys=True, indent=2)
    grade = sc["grade"]
    print("分析完成：形态=%s，图表=%d 张，数据质量=%s(%d分)，问题=%d 条"
          % (prep["shape"], len(charts), grade, sc["value"], len(sc["issues"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
