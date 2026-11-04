#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""教学示意图矢量重绘：流程图 / 结构图 / 几何图 / 数据图表。

对应 SKILL.md 阶段 4 的路线二。输出 SVG（可无损缩放），可同时导出 PNG。
结构图、流程图、几何图这类内容本身就该是矢量——教材扫描图放大必糊，
重绘是唯一正解。

用法:
    # 流程图
    python vector_redraw.py --type flow --title "光合作用过程" \
      --nodes "光捕获|水分解|CO2固定|有机物合成" --theme junior -o 流程.svg

    # 链式流程（带方向箭头）
    python vector_redraw.py --type flow --nodes "A|B|C|D" --arrow-style chevron -o f.svg

    # 结构图（带标注引线）
    python vector_redraw.py --type structure --title "叶绿体结构" \
      --parts "外膜:最外层薄膜|内膜:内侧薄膜|基质:内含酶和DNA|基粒:膜囊堆叠" \
      --theme junior -o 叶绿体.svg

    # 几何图
    python vector_redraw.py --type geometry --title "三角形内角和" \
      --labels "A|B|C|α|β|γ" --theme primary -o 三角.svg

    # 数据图表
    python vector_redraw.py --type chart --title "月度气温" \
      --data "1月:5|2月:8|3月:15" --chart-type line --theme senior -o 气温.svg

    # 同时导出 PNG
    python vector_redraw.py --type flow --nodes "A|B|C" -o f.svg --png f.png
"""

import argparse
import math
import os
import sys

THEMES = {
    "primary": {
        "bg": "#FFF9F0", "ink": "#3A3226", "accent": "#FF8A3D", "fill": "#FFE0B2",
        "fill2": "#D6F0FF", "stroke": 3.5, "fs_title": 30, "fs_label": 20, "radius": 14,
    },
    "junior": {
        "bg": "#FFFFFF", "ink": "#26313F", "accent": "#3B6FD4", "fill": "#D6E4F7",
        "fill2": "#D9F0EA", "stroke": 2.6, "fs_title": 24, "fs_label": 16, "radius": 8,
    },
    "senior": {
        "bg": "#FFFFFF", "ink": "#1C2530", "accent": "#1F4E79", "fill": "#DDE6EE",
        "fill2": "#EAEFF3", "stroke": 1.8, "fs_title": 20, "fs_label": 14, "radius": 4,
    },
    "academic": {
        "bg": "#FFFFFF", "ink": "#1A1A1A", "accent": "#16697A", "fill": "#EDEDED",
        "fill2": "#F5F5F5", "stroke": 1.2, "fs_title": 17, "fs_label": 12, "radius": 2,
    },
}

FONT = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif"


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def head(w, h, t, title, sub=""):
    p = [f'<rect width="{w}" height="{h}" fill="{t["bg"]}"/>']
    if title:
        p.append(f'<text x="{w/2}" y="46" font-family="{FONT}" font-size="{t["fs_title"]}" '
                 f'font-weight="700" fill="{t["ink"]}" text-anchor="middle">{esc(title)}</text>')
    if sub:
        p.append(f'<text x="{w/2}" y="{46 + t["fs_title"] * 0.9:.0f}" font-family="{FONT}" '
                 f'font-size="{t["fs_label"]}" fill="{t["ink"]}" opacity="0.65" '
                 f'text-anchor="middle">{esc(sub)}</text>')
    return p


def svg_wrap(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}">{chr(10).join(body)}</svg>')


# ---------------- 流程图 ----------------

def draw_flow(nodes, t, title, arrow_style="arrow", w=960):
    if not nodes:
        raise ValueError("流程图需要至少 1 个节点")
    n = len(nodes)
    box_h = max(72, min(110, int(760 / max(n, 1))))
    gap = 40
    h = box_h + 150
    p = head(w, h, t, title)

    total = n * 200 + (n - 1) * gap
    x = (w - total) / 2
    y = 95

    for i, label in enumerate(nodes):
        fill = t["fill"] if i % 2 == 0 else t["fill2"]
        p.append(f'<rect x="{x:.1f}" y="{y}" width="200" height="{box_h}" rx="{t["radius"]}" '
                 f'fill="{fill}" stroke="{t["accent"]}" stroke-width="{t["stroke"]}"/>')
        p.append(f'<text x="{x+100:.1f}" y="{y + box_h/2 + t["fs_label"]*0.36:.1f}" '
                 f'font-family="{FONT}" font-size="{t["fs_label"]+2}" fill="{t["ink"]}" '
                 f'text-anchor="middle" dominant-baseline="middle">{esc(label)}</text>')
        # 序号圆点
        p.append(f'<circle cx="{x+18:.1f}" cy="{y+18}" r="12" fill="{t["accent"]}"/>')
        p.append(f'<text x="{x+18:.1f}" y="{y+18+5:.1f}" font-family="{FONT}" font-size="13" '
                 f'fill="#fff" text-anchor="middle" font-weight="700">{i+1}</text>')

        if i < n - 1:
            ax = x + 200
            ay = y + box_h / 2
            if arrow_style == "chevron":
                cw, ch = 30, 26
                p.append(f'<path d="M {ax+6} {ay-ch/2} L {ax+gap-6+cw} {ay-ch/2} '
                         f'L {ax+gap-6} {ay} L {ax+gap-6+cw} {ay+ch/2} L {ax+6} {ay+ch/2} '
                         f'L {ax+6+cw*0.55} {ay} Z" fill="{t["accent"]}"/>')
            else:
                p.append(f'<line x1="{ax+6}" y1="{ay}" x2="{ax+gap-8}" y2="{ay}" '
                         f'stroke="{t["accent"]}" stroke-width="{t["stroke"]}"/>')
                p.append(f'<path d="M {ax+gap-8} {ay-6} L {ax+gap-1} {ay} '
                         f'L {ax+gap-8} {ay+6} Z" fill="{t["accent"]}"/>')
        x += 200 + gap
    return svg_wrap(w, h, p)


# ---------------- 结构图 ----------------

def draw_structure(parts, t, title, sub="", w=900):
    if not parts:
        raise ValueError("结构图需要至少 1 个部件")
    p = head(w, 120 + len(parts) * 78, t, title, sub)
    y = 100
    bw, bh = 420, 58
    for i, item in enumerate(parts):
        seg = item.split(":", 1)
        name = seg[0].strip()
        desc = seg[1].strip() if len(seg) > 1 else ""
        bx = 70
        fill = t["fill"] if i % 2 == 0 else t["fill2"]
        p.append(f'<rect x="{bx}" y="{y}" width="{bw}" height="{bh}" rx="{t["radius"]}" '
                 f'fill="{fill}" stroke="{t["accent"]}" stroke-width="{t["stroke"]}"/>')
        p.append(f'<text x="{bx+20}" y="{y+bh/2+t["fs_label"]*0.3:.1f}" font-family="{FONT}" '
                 f'font-size="{t["fs_label"]+3}" font-weight="700" fill="{t["ink"]}">{esc(name)}</text>')

        if desc:
            dx = bx + bw + 90
            p.append(f'<line x1="{bx+bw}" y1="{y+bh/2}" x2="{dx-12}" y2="{y+bh/2}" '
                     f'stroke="{t["ink"]}" stroke-width="{t["stroke"]*0.7}" opacity="0.55"/>')
            p.append(f'<circle cx="{dx-8}" cy="{y+bh/2}" r="3.5" fill="{t["accent"]}"/>')
            p.append(f'<text x="{dx}" y="{y+bh/2+t["fs_label"]*0.3:.1f}" font-family="{FONT}" '
                     f'font-size="{t["fs_label"]}" fill="{t["ink"]}" opacity="0.8">{esc(desc)}</text>')
        y += 78
    return svg_wrap(w, y + 40, p)


# ---------------- 几何图 ----------------

def draw_geometry(labels, t, title, sub="", w=760):
    h = 640
    p = head(w, h, t, title, sub)
    cx, cy, R = w / 2, 350, 190
    arc_r = 46

    pts = {
        "top": (cx, cy - R),
        "left": (cx - R * 0.866, cy + R * 0.5),
        "right": (cx + R * 0.866, cy + R * 0.5),
    }
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in
                    (pts["top"], pts["left"], pts["right"]))
    p.append(f'<polygon points="{poly}" fill="{t["fill"]}" stroke="{t["accent"]}" '
             f'stroke-width="{t["stroke"]*1.4}" stroke-linejoin="round"/>')

    ls = labels or ["A", "B", "C"]
    fs_v = t["fs_label"] + 8
    fs_a = t["fs_label"] + 2

    # 顶点标签放在三角形外侧，避免与角弧重叠
    for key, lab in zip(("top", "left", "right"), ls[:3]):
        vx, vy = pts[key]
        if key == "top":
            lx, ly, anch = vx, vy - 30, "middle"
        elif key == "left":
            lx, ly, anch = vx - 28, vy + 6, "end"
        else:
            lx, ly, anch = vx + 28, vy + 6, "start"
        p.append(f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="{FONT}" '
                 f'font-size="{fs_v}" font-weight="700" fill="{t["accent"]}" '
                 f'text-anchor="{anch}">{esc(lab)}</text>')

    # 内角：以顶点为圆心沿角平分线画小弧，并把角名放到弧线外侧
    sweep = 74
    s = arc_r
    angle_lab = {"top": (0, -1), "left": (-0.86, 0.5), "right": (0.86, 0.5)}
    for i, key in enumerate(("top", "left", "right")):
        vx, vy = pts[key]
        inward = angle_lab[key]
        # 角平分线方向（指向三角形形心）
        gx, gy = cx - vx, cy - vy
        glen = (gx * gx + gy * gy) ** 0.5 or 1
        gx, gy = gx / glen, gy / glen
        # 与两条邻边方向的角平分线（两条邻边单位向量之和）
        others = [k for k in ("top", "left", "right") if k != key]
        v1 = (pts[others[0]][0] - vx, pts[others[0]][1] - vy)
        v2 = (pts[others[1]][0] - vx, pts[others[1]][1] - vy)
        n1 = (v1[0] ** 2 + v1[1] ** 2) ** 0.5 or 1
        n2 = (v2[0] ** 2 + v2[1] ** 2) ** 0.5 or 1
        bx = v1[0] / n1 + v2[0] / n2
        by = v1[1] / n1 + v2[1] / n2
        bl = (bx * bx + by * by) ** 0.5 or 1
        bx, by = bx / bl, by / bl

        a0 = math.atan2(by, bx)
        half = math.radians(sweep / 2)
        # 用采样折线绘制角弧，避免依赖 SVG 弧线的方向语义
        seg = 16
        arc_pts = []
        for k in range(seg + 1):
            aa = a0 - half + (2 * half) * k / seg
            arc_pts.append(f"{vx + s * math.cos(aa):.1f} {vy + s * math.sin(aa):.1f}")
        p.append(f'<polyline points="{" ".join(arc_pts)}" fill="none" '
                 f'stroke="{t["ink"]}" stroke-width="{max(1.2, t["stroke"]*0.7)}" '
                 f'opacity="0.5" stroke-linecap="round" stroke-linejoin="round"/>')

        if len(ls) > 3 + i:
            ang_name = ls[3 + i]
            lr = arc_r + 24
            tx = vx + lr * bx
            ty = vy + lr * by + fs_a * 0.35
            p.append(f'<text x="{tx:.1f}" y="{ty:.1f}" font-family="{FONT}" '
                     f'font-size="{fs_a}" fill="{t["ink"]}" opacity="0.8" '
                     f'text-anchor="middle">{esc(ang_name)}</text>')

    p.append(f'<text x="{cx}" y="{h-34}" font-family="{FONT}" font-size="{t["fs_label"]}" '
             f'fill="{t["ink"]}" opacity="0.6" text-anchor="middle">'
             f'α + β + γ = 180°</text>')
    return svg_wrap(w, h, p)


# ---------------- 数据图表 ----------------

def draw_pie(data, t, title, w=720, h=540):
    """饼图。独立成函数并用采样扇形多边形绘制，避免弧线路径的渲染歧义。"""
    rows = []
    for item in data:
        if ":" in item:
            k, v = item.split(":", 1)
            try:
                rows.append((k.strip(), float(v)))
            except ValueError:
                continue
    if not rows:
        raise ValueError("数据格式应为 '标签:数值'，用 | 分隔")

    p = head(w, h, t, title)
    total = sum(abs(v) for _, v in rows) or 1
    cx, cy = w / 2, 130 + (h - 190) / 2
    r = min(w * 0.30, (h - 210) / 2)
    shades = [t["accent"], t["fill"], t["fill2"], "#9AA5AE", "#C8B79A", "#7E9BC4"]

    ang = -math.pi / 2
    legend_x = w - 26
    for i, (label, v) in enumerate(rows):
        sweep = 2 * math.pi * abs(v) / total
        # 采样为扇形多边形：中心 -> 圆弧点列 -> 闭合
        seg = max(6, int(sweep / math.pi * 40))
        poly = [f"{cx:.1f} {cy:.1f}"]
        for k in range(seg + 1):
            aa = ang + sweep * k / seg
            poly.append(f"{cx + r * math.cos(aa):.1f} {cy + r * math.sin(aa):.1f}")
        p.append(f'<polygon points="{" ".join(poly)}" fill="{shades[i % len(shades)]}" '
                 f'stroke="#ffffff" stroke-width="2"/>')

        am = ang + sweep / 2
        pct = abs(v) / total * 100
        lx, ly = cx + r * 0.66 * math.cos(am), cy + r * 0.66 * math.sin(am)
        p.append(f'<text x="{lx:.1f}" y="{ly+4:.1f}" font-family="{FONT}" '
                 f'font-size="{t["fs_label"]}" fill="#ffffff" font-weight="700" '
                 f'text-anchor="middle">{pct:.0f}%</text>')

        # 右侧图例
        ly2 = 130 + (h - 190) / 2 - (len(rows) - 1) * 15 + i * 30
        p.append(f'<rect x="{legend_x-140}" y="{ly2-11:.1f}" width="14" height="14" rx="3" '
                 f'fill="{shades[i % len(shades)]}"/>')
        p.append(f'<text x="{legend_x-118}" y="{ly2+1:.1f}" font-family="{FONT}" '
                 f'font-size="{t["fs_label"]}" fill="{t["ink"]}" opacity="0.82">'
                 f'{esc(label)}</text>')
        ang = ang2 = ang + sweep
    return svg_wrap(w, h, p)


def draw_chart(data, t, title, chart_type="line", w=920, h=520):
    p = head(w, h, t, title)
    if not data:
        raise ValueError("图表需要数据")
    rows = []
    for item in data:
        if ":" in item:
            k, v = item.split(":", 1)
            try:
                rows.append((k.strip(), float(v)))
            except ValueError:
                continue
    if not rows:
        raise ValueError("数据格式应为 '标签:数值'，用 | 分隔")

    m_l, m_r, m_t, m_b = 78, 30, 100, 66
    pw, ph = w - m_l - m_r, h - m_t - m_b
    vmax = max(v for _, v in rows) * 1.18 or 1
    vmin = min(0, min(v for _, v in rows) * 1.1)
    span = vmax - vmin or 1

    def X(i): return m_l + pw * (i / max(len(rows) - 1, 1))
    def Y(v): return m_t + ph * (1 - (v - vmin) / span)

    # 网格与 Y 轴刻度
    for k in range(5):
        v = vmin + span * k / 4
        y = Y(v)
        p.append(f'<line x1="{m_l}" y1="{y:.1f}" x2="{m_l+pw}" y2="{y:.1f}" '
                 f'stroke="{t["ink"]}" stroke-width="0.7" opacity="0.13"/>')
        p.append(f'<text x="{m_l-10}" y="{y+5:.1f}" font-family="{FONT}" '
                 f'font-size="{t["fs_label"]-2}" fill="{t["ink"]}" opacity="0.6" '
                 f'text-anchor="end">{v:.0f}</text>')
    p.append(f'<line x1="{m_l}" y1="{m_t}" x2="{m_l}" y2="{m_t+ph}" stroke="{t["ink"]}" '
             f'stroke-width="{t["stroke"]}" opacity="0.75"/>')
    p.append(f'<line x1="{m_l}" y1="{m_t+ph}" x2="{m_l+pw}" y2="{m_t+ph}" stroke="{t["ink"]}" '
             f'stroke-width="{t["stroke"]}" opacity="0.75"/>')

    pts = [(X(i), Y(v)) for i, (_, v) in enumerate(rows)]

    if chart_type == "bar":
        bw = pw / len(rows) * 0.56
        for i, ((label, v), (x, y)) in enumerate(zip(rows, pts)):
            y0 = Y(0)
            top = min(y, y0)
            hh = abs(y0 - y)
            p.append(f'<rect x="{x-bw/2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{hh:.1f}" '
                     f'rx="{min(t["radius"],6)}" fill="{t["accent"]}" opacity="0.88"/>')
    else:  # line
        path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        area = (f"M {pts[0][0]:.1f} {Y(0):.1f} L " +
                " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts) +
                f" L {pts[-1][0]:.1f} {Y(0):.1f} Z")
        # 面积层用预混淡色，避免依赖 opacity 属性
        area_fill = t["fill2"] if t["fill2"] != t["bg"] else t["fill"]
        p.append(f'<path d="{area}" fill="{area_fill}" opacity="0.55"/>')
        p.append(f'<path d="{path}" fill="none" stroke="{t["accent"]}" '
                 f'stroke-width="{t["stroke"]*1.5}" stroke-linejoin="round" '
                 f'stroke-linecap="round"/>')
        for (x, y) in pts:
            p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#ffffff" '
                     f'stroke="{t["accent"]}" stroke-width="{t["stroke"]*1.1}"/>')

    if chart_type != "pie":
        for i, ((label, v), (x, y)) in enumerate(zip(rows, pts)):
            p.append(f'<text x="{x:.1f}" y="{m_t+ph+24:.1f}" font-family="{FONT}" '
                     f'font-size="{t["fs_label"]-1}" fill="{t["ink"]}" opacity="0.72" '
                     f'text-anchor="middle">{esc(label)}</text>')
            # 首末点标签水平内收，避免被 Y 轴或画布边缘裁切
            dx = 0
            if i == 0:
                dx = 14
            elif i == len(rows) - 1:
                dx = -14
            p.append(f'<text x="{x+dx:.1f}" y="{y-15:.1f}" font-family="{FONT}" '
                     f'font-size="{t["fs_label"]-1}" fill="{t["accent"]}" font-weight="700" '
                     f'text-anchor="middle">{v:g}</text>')
    return svg_wrap(w, h, p)


def to_png(svg_path, png_path, scale=2.0):
    """SVG → PNG。优先用内置 Pillow 渲染器（无系统依赖），失败则回退 cairosvg。"""
    try:
        from svg_to_png import rasterize
        w, h = rasterize(svg_path, png_path, scale)
        print(f"       PNG -> {png_path} ({w}x{h})")
        return True
    except Exception as exc:
        print(f"[提示] 内置渲染器失败（{exc}），尝试 cairosvg ...", file=sys.stderr)
    try:
        import cairosvg
    except ImportError:
        print("[错误] PNG 导出失败。SVG 本身可用，或安装 pillow 后重试。", file=sys.stderr)
        return False
    try:
        cairosvg.svg2png(url=svg_path, write_to=png_path, scale=scale)
        return True
    except Exception as exc:
        print(f"[警告] PNG 导出失败: {exc}（SVG 文件仍可正常使用）", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser(description="教学示意图矢量重绘")
    ap.add_argument("--type", required=True,
                    choices=["flow", "structure", "geometry", "chart"], help="图形类型")
    ap.add_argument("--title", default="", help="标题")
    ap.add_argument("--sub", default="", help="副标题")
    ap.add_argument("--nodes", default="", help="流程图节点，用 | 分隔")
    ap.add_argument("--arrow-style", default="arrow", choices=["arrow", "chevron"])
    ap.add_argument("--parts", default="", help="结构图部件，格式 '名称:说明'，用 | 分隔")
    ap.add_argument("--labels", default="", help="几何图标注，用 | 分隔（如 A|B|C|α|β|γ）")
    ap.add_argument("--data", default="", help="图表数据，格式 '标签:数值'，用 | 分隔")
    ap.add_argument("--chart-type", default="line", choices=["line", "bar", "pie"])
    ap.add_argument("--theme", default="junior", choices=list(THEMES), help="风格档位")
    ap.add_argument("-o", "--out", required=True, help="输出 SVG 路径")
    ap.add_argument("--png", default="", help="同时导出 PNG 到该路径")
    args = ap.parse_args()

    t = THEMES[args.theme]
    split = lambda s: [x.strip() for x in s.split("|") if x.strip()]

    try:
        if args.type == "flow":
            svg = draw_flow(split(args.nodes), t, args.title, args.arrow_style)
        elif args.type == "structure":
            svg = draw_structure(split(args.parts), t, args.title, args.sub)
        elif args.type == "geometry":
            svg = draw_geometry(split(args.labels), t, args.title, args.sub)
        else:
            if args.chart_type == "pie":
                svg = draw_pie(split(args.data), t, args.title)
            else:
                svg = draw_chart(split(args.data), t, args.title, args.chart_type)
    except ValueError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        sys.exit(1)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"[完成] {args.type} -> {args.out}  (theme={args.theme})")

    if args.png:
        if to_png(args.out, args.png):
            print(f"       PNG -> {args.png}")


if __name__ == "__main__":
    main()
