#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""轻量 SVG 光栅化器（纯 Pillow 实现，无系统级依赖）。

只覆盖 vector_redraw.py 生成的图元子集：rect / circle / line / polygon / path /
text，并支持 fill、stroke、stroke-width、opacity、text-anchor、font-size、
font-weight、dominant-baseline。

cairosvg 依赖系统级 cairo 库，在 Windows 上通常不可用，因此内置本渲染器
作为 SVG→PNG 的默认通道。

用法:
    python svg_to_png.py 输入.svg -o 输出.png --scale 2
"""

import argparse
import math
import os
import re
import sys

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("[错误] 需要 Pillow。安装：pip install pillow", file=sys.stderr)
    sys.exit(1)

FONT_CANDIDATES = [
    ("C:/Windows/Fonts/msyh.ttc", 400),
    ("C:/Windows/Fonts/msyhbd.ttc", 700),
    ("C:/Windows/Fonts/simhei.ttf", 700),
    ("/System/Library/Fonts/PingFang.ttc", 400),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 400),
]
_font_cache = {}


def get_font(size, bold=False):
    key = (int(size), bool(bold))
    if key in _font_cache:
        return _font_cache[key]
    for path, w in FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        if (w == 700) != bool(bold):
            # 粗体请求优先落在 msyhbd/simhei
            if bold and w != 700:
                continue
            if not bold and w == 700:
                continue
        try:
            f = ImageFont.truetype(path, int(size))
            _font_cache[key] = f
            return f
        except Exception:
            continue
    f = ImageFont.load_default()
    _font_cache[key] = f
    return f


ATTR_RE = re.compile(r'([a-zA-Z_:][\w:.-]*)\s*=\s*"([^"]*)"')


def parse_attrs(tag):
    return {k: v for k, v in ATTR_RE.findall(tag)}


def hex2rgba(c, opacity=1.0):
    c = (c or "none").strip()
    if c in ("none", ""):
        return None
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        try:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except ValueError:
            return None
        return (r, g, b, int(255 * opacity))
    m = re.match(r"rgba?\(([^)]+)\)", c)
    if m:
        p = [x.strip() for x in m.group(1).split(",")]
        try:
            r, g, b = int(float(p[0])), int(float(p[1])), int(float(p[2]))
            a = float(p[3]) if len(p) > 3 else 1.0
        except ValueError:
            return None
        return (r, g, b, int(255 * a * opacity))
    return None


def fnum(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def rrect(dr, x, y, w, h, r, fill, outline, width, scale):
    r = min(r, w / 2, h / 2) if r > 0 else 0
    box = [x * scale, y * scale, (x + w) * scale, (y + h) * scale]
    if r <= 0:
        dr.rectangle(box, fill=fill, outline=outline, width=int(width * scale))
    else:
        dr.rounded_rectangle(box, radius=r * scale, fill=fill,
                             outline=outline, width=max(1, int(width * scale)))


def flatten_cubic(p0, p1, p2, p3, steps=18):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1 - t
        x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
             + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
        y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
             + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
        pts.append((x, y))
    return pts


def arc_points(cx, cy, r, a0, a1, steps=48):
    """SVG 椭圆弧采样（仅支持本项目用到的等半径弧）。"""
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / steps),
             cy + r * math.sin(a0 + (a1 - a0) * i / steps)) for i in range(steps + 1)]


def render_path(d, dr, scale, fill, outline, width):
    """解析本项目生成的 path 子集：M/L/H/V/A/Z 及其相对小写变体。"""
    toks = re.findall(r"([MmLlHhVvAaZz])|(-?\d*\.?\d+)", d)
    cmds, cur = [], []
    op = None
    for c, num in toks:
        if c:
            if op:
                cmds.append((op, cur))
            op, cur = c, []
        else:
            cur.append(float(num))
    if op:
        cmds.append((op, cur))

    pts = []
    cx = cy = sx = sy = 0.0
    for op, nums in cmds:
        if op == "M":
            for i in range(0, len(nums) - 1, 2):
                x, y = nums[i], nums[i + 1]
                if i == 0:
                    cx, cy = x, y
                    sx, sy = x, y
                    pts.append((x, y))
                else:
                    pts.append((x, y)); cx, cy = x, y
        elif op == "m":
            for i in range(0, len(nums) - 1, 2):
                cx += nums[i]; cy += nums[i + 1]
                pts.append((cx, cy))
                sx, sy = cx, cy
        elif op == "L":
            for i in range(0, len(nums) - 1, 2):
                cx, cy = nums[i], nums[i + 1]
                pts.append((cx, cy))
        elif op == "l":
            for i in range(0, len(nums) - 1, 2):
                cx += nums[i]; cy += nums[i + 1]
                pts.append((cx, cy))
        elif op == "H":
            for v in nums:
                cx = v; pts.append((cx, cy))
        elif op == "V":
            for v in nums:
                cy = v; pts.append((cx, cy))
        elif op in ("A", "a"):
            for i in range(0, len(nums) - 6, 7):
                rx, ry = nums[i], nums[i + 1]
                rot = nums[i + 2]
                laf = int(nums[i + 3])
                sweep = int(nums[i + 4])
                x, y = nums[i + 5], nums[i + 6]
                if op == "a":
                    x, y = cx + x, cy + y
                r = max(abs(rx), abs(ry)) or 1
                # 简化处理：按起止点构造圆弧（忽略旋转与大弧标志的精确性）
                dx, dy = x - cx, y - cy
                dist = math.hypot(dx, dy)
                if dist < 1e-6:
                    continue
                half = dist / 2 / r
                half = max(-1.0, min(1.0, half))
                a_off = math.acos(half)
                base = math.atan2(dy, dx)
                a0, a1 = base - a_off, base + a_off
                if sweep == 0:
                    a0, a1 = base + a_off, base - a_off
                pts.extend(arc_points(cx, cy, r, a0, a1))
                cx, cy = x, y
        elif op in ("Z", "z"):
            pts.append((sx, sy))
            cx, cy = sx, sy

    if len(pts) < 2:
        return
    sp = [(x * scale, y * scale) for x, y in pts]
    if fill:
        dr.polygon(sp, fill=fill)
    if outline:
        dr.line(sp, fill=outline, width=max(1, int(width * scale)), joint="curve")


def draw_text(dr, s, a, scale, x, y):
    fs = fnum(a.get("font-size", "16"), 16) * scale
    bold = str(a.get("font-weight", "")).startswith("7") or \
        a.get("font-weight") == "bold"
    color = hex2rgba(a.get("fill", "#000"), fnum(a.get("opacity", "1"), 1.0))
    if color is None:
        return
    font = get_font(fs, bold)
    anchor = a.get("text-anchor", "start")
    try:
        bbox = dr.textbbox((0, 0), s, font=font)
        tw = bbox[2] - bbox[0]
    except Exception:
        tw = len(s) * fs * 0.55
    tx = x * scale
    if anchor == "middle":
        tx -= tw / 2
    elif anchor == "end":
        tx -= tw
    ty = y * scale
    if a.get("dominant-baseline") == "middle":
        try:
            bb = font.getbbox(s)
            ty += fs * 0.32
        except Exception:
            ty -= fs * 0.1
    dr.text((tx, ty - fs * 0.82), s, font=font, fill=color)


def rasterize(svg_path, png_path, scale=2.0, bg="#FFFFFF"):
    with open(svg_path, "r", encoding="utf-8") as f:
        svg = f.read()

    m = re.search(r'<svg[^>]*width="(\d+(?:\.\d+)?)"[^>]*height="(\d+(?:\.\d+)?)"', svg)
    if not m:
        raise ValueError("无法从 SVG 读取尺寸")
    W, H = float(m.group(1)), float(m.group(2))
    IW, IH = int(W * scale), int(H * scale)

    img = Image.new("RGBA", (IW, IH), hex2rgba(bg) or (255, 255, 255, 255))
    dr = ImageDraw.Draw(img, "RGBA")

    for tag in re.findall(r"<(?:rect|circle|line|polygon|polyline|path|text)\b[^>]*?(?:/>|>.*?</text>)",
                          svg, re.S):
        name = re.match(r"<(\w+)", tag).group(1)
        a = parse_attrs(tag)
        op = fnum(a.get("opacity", "1"), 1.0)
        # fill-opacity / stroke-opacity 叠加到元素 opacity
        fop = fnum(a.get("fill-opacity", "1"), 1.0)
        sop = fnum(a.get("stroke-opacity", "1"), 1.0)
        fill = hex2rgba(a.get("fill", "none"), op * fop)
        stroke_raw = a.get("stroke", "none")
        outline = hex2rgba(stroke_raw, op * sop) if stroke_raw != "none" else None
        sw = fnum(a.get("stroke-width", "1"), 1.0)

        if name == "rect":
            rrect(dr, fnum(a.get("x")), fnum(a.get("y")),
                  fnum(a.get("width")), fnum(a.get("height")),
                  fnum(a.get("rx", "0")), fill, outline, sw, scale)
        elif name == "circle":
            cx, cy, r = fnum(a.get("cx")), fnum(a.get("cy")), fnum(a.get("r"))
            box = [(cx - r) * scale, (cy - r) * scale, (cx + r) * scale, (cy + r) * scale]
            dr.ellipse(box, fill=fill, outline=outline,
                       width=max(1, int(sw * scale)) if outline else 1)
        elif name == "line":
            dr.line([fnum(a.get("x1")) * scale, fnum(a.get("y1")) * scale,
                     fnum(a.get("x2")) * scale, fnum(a.get("y2")) * scale],
                    fill=outline or (0, 0, 0, 255), width=max(1, int(sw * scale)))
        elif name in ("polygon", "polyline"):
            raw = a.get("points", "")
            nums = [float(x) for x in re.findall(r"-?\d*\.?\d+", raw)]
            sp = [(nums[i] * scale, nums[i + 1] * scale)
                  for i in range(0, len(nums) - 1, 2)]
            if len(sp) >= 2:
                if name == "polygon":
                    dr.polygon(sp, fill=fill)
                if outline:
                    sp2 = sp + ([sp[0]] if name == "polygon" else [])
                    dr.line(sp2, fill=outline, width=max(1, int(sw * scale)), joint="curve")
        elif name == "path":
            render_path(a.get("d", ""), dr, scale, fill, outline, sw)
        elif name == "text":
            txt = re.sub(r"<[^>]+>", "", tag[tag.index(">") + 1:tag.rindex("</text>")])
            txt = (txt.replace("&lt;", "<").replace("&gt;", ">")
                      .replace("&amp;", "&").strip())
            if txt:
                draw_text(dr, txt, a, scale, fnum(a.get("x")), fnum(a.get("y")))

    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    img.convert("RGB").save(png_path, optimize=True)
    return IW, IH


def main():
    ap = argparse.ArgumentParser(description="轻量 SVG 光栅化（纯 Pillow）")
    ap.add_argument("svg", help="输入 SVG")
    ap.add_argument("-o", "--out", required=True, help="输出 PNG")
    ap.add_argument("--scale", type=float, default=2.0, help="缩放倍数")
    ap.add_argument("--bg", default="#FFFFFF", help="画布底色")
    args = ap.parse_args()
    if not os.path.isfile(args.svg):
        print(f"[错误] 找不到 {args.svg}", file=sys.stderr)
        sys.exit(1)
    w, h = rasterize(args.svg, args.out, args.scale, args.bg)
    print(f"[完成] {args.svg} -> {args.out} ({w}x{h})")


if __name__ == "__main__":
    main()
