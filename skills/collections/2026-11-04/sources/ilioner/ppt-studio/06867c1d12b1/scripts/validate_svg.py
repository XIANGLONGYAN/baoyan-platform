#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_svg.py — AI PPT Production 硬指标校验器

把 references/quality-checklist.md 里可机械判定的条目变成门禁，
而不是依赖模型自觉遵守。纯标准库实现，无第三方依赖。

用法:
    python3 validate_svg.py page.svg
    python3 validate_svg.py slides/                 # 目录批量
    python3 validate_svg.py *.svg --strict          # WARN 也算失败
    python3 validate_svg.py page.svg --json         # 机器可读
    python3 validate_svg.py page.svg --hero-image   # 本页为大图主导页

退出码:
    0  通过（可能含 WARN / INFO）
    1  校验失败：存在 ERROR（含 XML 解析失败），或 --strict 下存在 WARN
    2  用法或环境错误：文件不存在、未找到任何 .svg
"""

import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

# ---------------------------------------------------------------- 规范阈值
SPEC_W, SPEC_H = 1280.0, 720.0   # 规范画布；实际画布从 viewBox 读取

# 当前文件的画布尺寸，由 validate() 按 viewBox 设置。
# 这样 viewBox 不合规的文件仍能得到有意义的间距/占比/越界判定，
# 而不是把每个元素都误报成越界。
CANVAS_W, CANVAS_H = SPEC_W, SPEC_H
CANVAS_AREA = CANVAS_W * CANVAS_H


def set_canvas(w, h):
    global CANVAS_W, CANVAS_H, CANVAS_AREA
    CANVAS_W, CANVAS_H = float(w), float(h)
    CANVAS_AREA = CANVAS_W * CANVAS_H

MIN_CARD_GAP = 20.0          # 卡片间距下限
MAX_CARDS = 6                # 单页卡片数上限
CARD_MIN_AREA_RATIO = 0.02   # 达到画布 2% 才视为卡片
CARD_MAX_AREA_RATIO = 0.85   # 超过 85% 视为背景板，不计入卡片
BORDER_HARD_LIMIT = 2.0      # stroke-width >= 2px 四边闭合描边 → 违规
DARK_STROKE_LUMA = 0.35      # 相对亮度低于此值视为深色描边
RADIUS_MIN, RADIUS_MAX = 8.0, 16.0

MAX_BODY_CHARS = 180         # 单页正文中文字数上限
MAX_BODY_CHARS_HERO = 90     # 大图页正文字数上限
MAX_FONT_SIZES = 6           # 字号种类上限
MIN_FONT_SCALE = 1.5         # 最大/最小字号比下限
MIN_READABLE_FONT = 12.0     # 可读字号下限

IMG_MIN_SHORT_SIDE = 360.0   # 图片最短边下限
IMG_HERO_MIN_H = 560.0       # 全屏型图片高度下限
IMG_AREA_MIN = 0.40          # 一般内容页图片占比下限
IMG_AREA_HERO_MIN = 0.70     # 大图主导页图片占比下限
IMG_ICON_MAX_SIDE = 64.0     # 最长边 ≤64px 视为图标，不做主视觉尺寸考核
IMG_SMALL_AREA_RATIO = 0.08  # 低于画布 8% 计入“小图”
MAX_SMALL_IMAGES = 3         # 小图数量上限（>3 即“4 张以上小图”）

# 页面充实度（防过空）。密度既有上限也有下限：
# 上限防拥挤，下限防“几个小卡片摆在 1280×720 中央、四周大片死白”。
SPARSE_COVER_MIN = 0.45      # 有效内容覆盖率下限（低于此视为偏空）
SPARSE_COVER_BAD = 0.30      # 明显过空
SPARSE_CHARS_MIN = 40        # 正文字数下限（与覆盖率共同判定“明显过空”）
SPARSE_GRID = 20.0           # 覆盖率采样网格边长（px）

CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿　-〿＀-￯]")
NUM_RE = re.compile(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?")

INHERITED = ("stroke", "stroke-width", "fill", "font-size", "font-family",
             "opacity", "stroke-opacity", "text-anchor")

NAMED_COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "blue": (0, 0, 255), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "silver": (192, 192, 192), "navy": (0, 0, 128),
    "darkgray": (169, 169, 169), "darkgrey": (169, 169, 169),
    "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211),
    "dimgray": (105, 105, 105), "dimgrey": (105, 105, 105),
}


# ---------------------------------------------------------------- 工具函数
def local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def to_float(value, default=None):
    """解析 SVG 长度，容忍 px/pt/%/em 等单位后缀。"""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s in ("none", "auto", "inherit", "currentColor"):
        return default
    m = NUM_RE.match(s)
    if not m:
        return default
    try:
        n = float(m.group(0))
    except ValueError:
        return default
    unit = s[m.end():].strip().lower()
    if unit == "%":
        return None                     # 百分比需上下文，交由调用方判定
    return n * {"pt": 1.3333, "pc": 16.0, "mm": 3.7795, "cm": 37.795,
                "in": 96.0, "em": 16.0, "rem": 16.0}.get(unit, 1.0)


def parse_color(value):
    """返回 (r, g, b) 或 None。"""
    if not value:
        return None
    s = str(value).strip().lower()
    if s in ("none", "transparent", "inherit", "currentcolor"):
        return None
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    if s.startswith("url("):
        return None                     # 渐变/图案，不判定亮度
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) in (6, 8):
            try:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                return None
        return None
    m = re.match(r"rgba?\(([^)]+)\)", s)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", ",").split(",")]
        try:
            rgb = []
            for p in parts[:3]:
                rgb.append(float(p[:-1]) * 2.55 if p.endswith("%") else float(p))
            return tuple(int(max(0, min(255, v))) for v in rgb)
        except ValueError:
            return None
    return None


def luminance(rgb):
    """WCAG 相对亮度。"""
    def ch(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def stroke_alpha(style):
    a = to_float(style.get("stroke-opacity"), 1.0)
    o = to_float(style.get("opacity"), 1.0)
    return (1.0 if a is None else a) * (1.0 if o is None else o)


# ---------------------------------------------------------------- CSS / 样式
def parse_style_attr(text):
    out = {}
    if not text:
        return out
    for decl in text.split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def parse_css_blocks(root):
    """解析 <style> 中的 .class / #id / tag 规则（不支持组合选择器）。"""
    rules = {"class": {}, "id": {}, "tag": {}}
    for node in root.iter():
        if local(node.tag) != "style":
            continue
        css = re.sub(r"/\*.*?\*/", "", node.text or "", flags=re.S)
        for sel_blob, body in re.findall(r"([^{}]+)\{([^}]*)\}", css):
            decls = parse_style_attr(body)
            if not decls:
                continue
            for sel in sel_blob.split(","):
                sel = sel.strip()
                if not sel or " " in sel or ">" in sel or ":" in sel:
                    continue
                if sel.startswith("."):
                    rules["class"].setdefault(sel[1:], {}).update(decls)
                elif sel.startswith("#"):
                    rules["id"].setdefault(sel[1:], {}).update(decls)
                elif re.fullmatch(r"[A-Za-z][\w-]*", sel):
                    rules["tag"].setdefault(sel.lower(), {}).update(decls)
    return rules


def scan_css_animation(root):
    """扫描 <style> 里的 CSS 动画静态安全性。

    返回 dict：
      hidden_keyframes: [(名称, 原因)]  起始关键帧不可见的 @keyframes
      has_animation:    bool            是否使用了 animation
      reduced_motion:   bool            是否有 prefers-reduced-motion 降级
    """
    css_text = ""
    for node in root.iter():
        if local(node.tag) == "style":
            css_text += re.sub(r"/\*.*?\*/", "", node.text or "", flags=re.S) + "\n"

    result = {"hidden_keyframes": [], "has_animation": False,
              "reduced_motion": False}
    if not css_text.strip():
        return result

    result["has_animation"] = bool(
        re.search(r"\banimation(-name)?\s*:", css_text)
        or re.search(r"@(-\w+-)?keyframes", css_text))
    result["reduced_motion"] = "prefers-reduced-motion" in css_text

    # 逐个 @keyframes，检查起始帧（from / 0%）是否把元素设为不可见
    for m in re.finditer(r"@(?:-\w+-)?keyframes\s+([\w-]+)\s*\{", css_text):
        name = m.group(1)
        body, depth, i = "", 1, m.end()
        while i < len(css_text) and depth:
            ch = css_text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            body += ch
            i += 1
        # 找起始帧选择器（from 或 0%）对应的声明块
        for sel, decls in re.findall(r"([^{}]+)\{([^}]*)\}", body):
            keys = [s.strip().lower() for s in sel.split(",")]
            if not any(k in ("from", "0%") for k in keys):
                continue
            d = parse_style_attr(decls)
            op = to_float(d.get("opacity"), None)
            if op is not None and op <= 0.01:
                result["hidden_keyframes"].append((name, "起始帧 opacity:0"))
            if (d.get("visibility") or "").strip().lower() == "hidden":
                result["hidden_keyframes"].append((name, "起始帧 visibility:hidden"))
            if (d.get("display") or "").strip().lower() == "none":
                result["hidden_keyframes"].append((name, "起始帧 display:none"))
            tf = (d.get("transform") or "").lower()
            mm = re.search(r"scale\(\s*([\d.]+)", tf)
            if mm and float(mm.group(1)) < 0.01:
                result["hidden_keyframes"].append((name, "起始帧 scale(0)"))
    return result


def resolve_style(el, inherited, css):
    """优先级：继承 < tag 规则 < class 规则 < id 规则 < 属性 < style。"""
    style = {k: v for k, v in inherited.items() if k in INHERITED}
    style.update(css["tag"].get(local(el.tag).lower(), {}))
    for cls in (el.get("class") or "").split():
        style.update(css["class"].get(cls, {}))
    if el.get("id"):
        style.update(css["id"].get(el.get("id"), {}))
    for key in ("stroke", "stroke-width", "fill", "font-size", "font-family",
                "opacity", "stroke-opacity", "text-anchor", "stroke-dasharray",
                "stroke-dashoffset", "visibility", "display", "animation",
                "animation-name"):
        if el.get(key) is not None:
            style[key] = el.get(key)
    style.update(parse_style_attr(el.get("style")))
    return style


# ---------------------------------------------------------------- 变换矩阵
def mat_mul(a, b):
    a0, a1, a2, a3, a4, a5 = a
    b0, b1, b2, b3, b4, b5 = b
    return (a0 * b0 + a2 * b1, a1 * b0 + a3 * b1,
            a0 * b2 + a2 * b3, a1 * b2 + a3 * b3,
            a0 * b4 + a2 * b5 + a4, a1 * b4 + a3 * b5 + a5)


def parse_transform(text):
    """返回 (matrix, exact)；exact=False 表示含旋转/斜切，几何判定放宽。"""
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    exact = True
    if not text:
        return m, exact
    for name, arg in re.findall(r"(\w+)\s*\(([^)]*)\)", text):
        nums = [float(x) for x in NUM_RE.findall(arg)]
        name = name.lower()
        if name == "translate":
            m = mat_mul(m, (1, 0, 0, 1, nums[0] if nums else 0,
                            nums[1] if len(nums) > 1 else 0))
        elif name == "scale":
            sx = nums[0] if nums else 1
            sy = nums[1] if len(nums) > 1 else sx
            m = mat_mul(m, (sx, 0, 0, sy, 0, 0))
        elif name == "matrix" and len(nums) >= 6:
            m = mat_mul(m, tuple(nums[:6]))
            if abs(nums[1]) > 1e-6 or abs(nums[2]) > 1e-6:
                exact = False
        elif name == "rotate" and nums:
            a = math.radians(nums[0])
            cx = nums[1] if len(nums) > 2 else 0.0
            cy = nums[2] if len(nums) > 2 else 0.0
            m = mat_mul(m, (1, 0, 0, 1, cx, cy))
            m = mat_mul(m, (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0))
            m = mat_mul(m, (1, 0, 0, 1, -cx, -cy))
            if abs(nums[0] % 360.0) > 1e-6:
                exact = False
        elif name in ("skewx", "skewy"):
            exact = False
    return m, exact


def apply_pt(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def transform_rect(m, x, y, w, h):
    pts = [apply_pt(m, x, y), apply_pt(m, x + w, y),
           apply_pt(m, x, y + h), apply_pt(m, x + w, y + h)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def avg_scale(m):
    sx = math.hypot(m[0], m[1])
    sy = math.hypot(m[2], m[3])
    return (sx + sy) / 2.0 or 1.0


# ---------------------------------------------------------------- 几何关系
def gap_between(a, b):
    """返回 (关系, 间隙)。关系 ∈ overlap / nested / adjacent / diagonal。"""
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh

    if ax1 <= bx1 and ay1 <= by1 and ax2 >= bx2 and ay2 >= by2:
        return "nested", 0.0
    if bx1 <= ax1 and by1 <= ay1 and bx2 >= ax2 and by2 >= ay2:
        return "nested", 0.0

    dx = max(bx1 - ax2, ax1 - bx2)      # >0 表示水平分离
    dy = max(by1 - ay2, ay1 - by2)      # >0 表示垂直分离
    if dx < 0 and dy < 0:
        return "overlap", min(abs(dx), abs(dy))
    if dx >= 0 and dy >= 0:
        return "diagonal", math.hypot(dx, dy)
    return "adjacent", dx if dx >= 0 else dy


def text_width(content, font_size):
    """按中日韩全宽 1.0em、ASCII 0.55em 估算，仅用于溢出预警。"""
    w = 0.0
    for ch in content:
        w += 1.0 if CJK_RE.match(ch) else (0.55 if ch.strip() else 0.28)
    return w * font_size


# ---------------------------------------------------------------- 收集器
class Collector:
    def __init__(self, root, css):
        self.css = css
        self.rects = []      # 候选卡片
        self.images = []
        self.texts = []
        self.font_sizes = []
        self.radii = []
        self.stroke_issues = []
        self.out_of_canvas = []
        self.anim = []            # 动画静态安全问题
        self.anim_targets = 0     # SMIL 动画元素计数
        self.fast_anim = 0        # 高频闪烁计数
        self.inexact = False
        self.defs_depth = 0
        self.walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), {}, True)

    def walk(self, el, matrix, inherited, exact):
        tag = local(el.tag)
        if tag in ("defs", "clipPath", "mask", "symbol", "marker", "pattern",
                   "linearGradient", "radialGradient", "filter", "style",
                   "metadata", "title", "desc"):
            return

        style = resolve_style(el, inherited, self.css)
        m, ok = parse_transform(el.get("transform"))
        matrix = mat_mul(matrix, m)
        exact = exact and ok
        if not ok:
            self.inexact = True

        if tag == "rect":
            self.on_rect(el, style, matrix, exact)
        elif tag == "image":
            self.on_image(el, matrix)
        elif tag in ("text", "tspan"):
            self.on_text(el, style, matrix)

        self.check_animation(el, style)

        for child in list(el):
            self.walk(child, matrix, style, exact)

    def check_animation(self, el, style):
        """检测 SMIL 动画的静态首帧安全性。

        动画在导入 PowerPoint / 转图片 / 打印时不播放，只渲染静态首帧。
        因此"初始不可见、靠动画才出现"的元素在静态渲染时会空白 → ERROR。
        """
        anims = [c for c in list(el) if local(c.tag)
                 in ("animate", "animateTransform", "animateMotion", "set")]
        if not anims:
            return
        self.anim_targets += len(anims)
        label = el.get("id") or el.get("class") or local(el.tag)

        # 元素的初始可见性（属性 + style + 继承后的 resolved style）
        init_opacity = to_float(style.get("opacity"), None)
        css_vis = (style.get("visibility") or "").strip().lower()
        css_disp = (style.get("display") or "").strip().lower()
        init_hidden_vis = css_vis == "hidden"
        init_hidden_disp = css_disp == "none"

        for a in anims:
            attr = (a.get("attributeName") or a.get("attributeType") or "").strip()
            atype = local(a.tag)
            values = a.get("values")
            frm = a.get("from")
            to = a.get("to")
            dur = to_float(a.get("dur"), None)
            if dur is not None and 0 < dur < 0.8:
                self.fast_anim += 1

            first = None            # 动画起始值
            if values:
                first = values.split(";")[0].strip()
            elif frm is not None:
                first = frm.strip()
            elif atype == "set":
                first = None        # set 不改变首帧，仅在 begin 后生效

            # opacity 靠动画淡入：初始 opacity=0 → 静态永久不可见
            if attr == "opacity":
                start = to_float(first, init_opacity)
                if start is not None and start <= 0.01:
                    self.anim.append(("HIDDEN-OPACITY", label,
                                      "初始 opacity=%s，靠动画淡入" % (first or "0")))
            # visibility / display 靠动画显示
            if attr in ("visibility", "display"):
                if first in ("hidden", "none") or init_hidden_vis or init_hidden_disp:
                    self.anim.append(("HIDDEN-VIS", label,
                                      "初始 %s，靠动画显示" % attr))
            # transform: scale(0) 生长
            if atype == "animateTransform" and (a.get("type") or "").lower() == "scale":
                s0 = None
                if first:
                    n = NUM_RE.findall(first)
                    s0 = float(n[0]) if n else None
                if s0 is not None and abs(s0) < 0.01:
                    self.anim.append(("ZERO-SCALE", label,
                                      "初始 scale=0，靠动画生长（静态是一个点）"))
            # 宽/高从 0 生长
            if attr in ("width", "height", "r", "rx", "ry"):
                start = to_float(first, None)
                if start is not None and start <= 0.01:
                    self.anim.append(("ZERO-SIZE", label,
                                      "初始 %s=0，靠动画生长" % attr))
            # stroke-dashoffset = 全长：线条初始完全隐藏
            if attr == "stroke-dashoffset":
                start = to_float(first, None)
                dash = style.get("stroke-dasharray") or el.get("stroke-dasharray")
                if start is not None and dash:
                    dnums = [n for n in (to_float(x) for x in NUM_RE.findall(dash))
                             if n]
                    seg = sum(dnums) if dnums else 0
                    # 初始 offset 覆盖了整段虚线（首帧线不可见）
                    if seg and abs(start) >= seg * 0.9 and self._path_hidden(el, style):
                        self.anim.append(("DASH-HIDDEN", label,
                                          "初始 dashoffset≈全长，线条首帧不可见"))
        if init_opacity is not None and init_opacity <= 0.01 and not any(
                (a.get("attributeName") or "") == "opacity" for a in anims):
            # 元素本身 opacity:0 但没有 opacity 动画去恢复它
            self.anim.append(("HIDDEN-OPACITY", label,
                              "元素 opacity=0 且无淡入动画，静态与动态都不可见"))

    @staticmethod
    def _path_hidden(el, style):
        """判断该描边元素是否"只有描边、没有填充"——即完全靠线条呈现。"""
        fill = (style.get("fill") or el.get("fill") or "").strip().lower()
        return fill in ("none", "transparent", "")


    def on_rect(self, el, style, matrix, exact):
        x = to_float(el.get("x"), 0.0) or 0.0
        y = to_float(el.get("y"), 0.0) or 0.0
        w = to_float(el.get("width"))
        h = to_float(el.get("height"))
        if w is None or h is None or w <= 0 or h <= 0:
            return
        bx, by, bw, bh = transform_rect(matrix, x, y, w, h)
        area = bw * bh
        ratio = area / CANVAS_AREA

        rx = to_float(el.get("rx"))
        ry = to_float(el.get("ry"))
        radius = rx if rx is not None else ry
        if radius is not None and ratio >= CARD_MIN_AREA_RATIO:
            self.radii.append(round(radius * avg_scale(matrix), 2))

        sw_raw = to_float(style.get("stroke-width"), 1.0)
        sw = (1.0 if sw_raw is None else sw_raw) * avg_scale(matrix)
        color = parse_color(style.get("stroke"))
        has_stroke = color is not None and stroke_alpha(style) > 0.15

        is_card = CARD_MIN_AREA_RATIO <= ratio <= CARD_MAX_AREA_RATIO
        if is_card:
            self.rects.append({"box": (bx, by, bw, bh), "area": area,
                               "exact": exact, "id": el.get("id") or "",
                               "cls": el.get("class") or ""})
        if has_stroke and ratio >= CARD_MIN_AREA_RATIO:
            self.stroke_issues.append({
                "box": (round(bx), round(by), round(bw), round(bh)),
                "width": round(sw, 2),
                "color": style.get("stroke"),
                "luma": round(luminance(color), 3),
                "dashed": bool(style.get("stroke-dasharray")),
            })
        is_backdrop = ratio > CARD_MAX_AREA_RATIO   # 满幅背景板不算越界
        if exact and not is_backdrop and (
                bx < -1 or by < -1 or bx + bw > CANVAS_W + 1
                or by + bh > CANVAS_H + 1):
            self.out_of_canvas.append(("rect", round(bx), round(by),
                                       round(bw), round(bh)))

    def on_image(self, el, matrix):
        x = to_float(el.get("x"), 0.0) or 0.0
        y = to_float(el.get("y"), 0.0) or 0.0
        w = to_float(el.get("width"))
        h = to_float(el.get("height"))
        if w is None or h is None or w <= 0 or h <= 0:
            return
        bx, by, bw, bh = transform_rect(matrix, x, y, w, h)
        href = el.get("href") or el.get("{%s}href" % XLINK_NS) or ""
        self.images.append({
            "box": (bx, by, bw, bh), "area": bw * bh,
            "par": el.get("preserveAspectRatio"),
            "embedded": href.strip().lower().startswith("data:"),
            "external": bool(href) and not href.strip().lower().startswith("data:"),
            "clip": bool(el.get("clip-path")),
        })

    def on_text(self, el, style, matrix):
        content = (el.text or "").strip()
        if not content:
            return
        fs = to_float(style.get("font-size"), 16.0)
        fs = (16.0 if fs is None else fs) * avg_scale(matrix)
        x = to_float(el.get("x"), None)
        y = to_float(el.get("y"), None)
        px, py = apply_pt(matrix, x or 0.0, y or 0.0)
        self.font_sizes.append(round(fs, 1))
        self.texts.append({
            "text": content, "size": fs,
            "x": px if x is not None else None,
            "y": py if y is not None else None,
            "anchor": (style.get("text-anchor") or "start").lower(),
            "cjk": len(CJK_RE.findall(content)),
            "chars": len(content),
        })


def text_box(t):
    """把一条文本估算成包围盒，仅用于充实度采样（非精确排版）。"""
    if t["x"] is None or t["y"] is None:
        return None
    w = text_width(t["text"], t["size"])
    anchor = t["anchor"]
    if anchor == "middle":
        x1 = t["x"] - w / 2
    elif anchor in ("end", "right"):
        x1 = t["x"] - w
    else:
        x1 = t["x"]
    # y 是基线：上沿约为基线减去字号，下沿留 0.2em 降部
    return (x1, t["y"] - t["size"], w, t["size"] * 1.2)


def coverage_ratio(boxes):
    """网格采样法估算若干矩形并集占画布的比例。

    用采样而非精确矩形并集，是因为卡片/图片/文本框大量重叠，
    精确并集实现复杂且对本用途没有额外价值；20px 网格
    在 1280×720 上是 64×36=2304 个采样点，足够稳定且极快。
    """
    if not boxes or CANVAS_AREA <= 0:
        return 0.0
    cols = max(1, int(math.ceil(CANVAS_W / SPARSE_GRID)))
    rows = max(1, int(math.ceil(CANVAS_H / SPARSE_GRID)))
    grid = bytearray(cols * rows)
    for (bx, by, bw, bh) in boxes:
        if bw <= 0 or bh <= 0:
            continue
        c0 = max(0, int(bx // SPARSE_GRID))
        c1 = min(cols - 1, int((bx + bw - 1e-9) // SPARSE_GRID))
        r0 = max(0, int(by // SPARSE_GRID))
        r1 = min(rows - 1, int((by + bh - 1e-9) // SPARSE_GRID))
        if c1 < c0 or r1 < r0:
            continue
        for r in range(r0, r1 + 1):
            base = r * cols
            for cc in range(c0, c1 + 1):
                grid[base + cc] = 1
    return sum(grid) / float(cols * rows)


# ---------------------------------------------------------------- 校验主体
class Report:
    def __init__(self, path):
        self.path = path
        self.items = []

    def add(self, level, code, msg, hint=None):
        self.items.append({"level": level, "code": code,
                           "message": msg, "hint": hint})

    error = lambda self, c, m, h=None: self.add("ERROR", c, m, h)
    warn = lambda self, c, m, h=None: self.add("WARN", c, m, h)
    info = lambda self, c, m, h=None: self.add("INFO", c, m, h)

    def count(self, level):
        return sum(1 for i in self.items if i["level"] == level)


def validate(path, hero=False):
    rep = Report(path)
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        rep.error("SVG-PARSE", "XML 解析失败：%s" % exc,
                  "检查未闭合标签、未转义的 & 或非法属性")
        return rep, None
    root = tree.getroot()

    if local(root.tag) != "svg":
        rep.error("SVG-ROOT", "根元素是 <%s>，不是 <svg>" % local(root.tag))
        return rep, None

    # --- viewBox（同时决定后续几何判定使用的画布尺寸）
    set_canvas(SPEC_W, SPEC_H)
    vb = (root.get("viewBox") or "").strip()
    nums = [float(n) for n in NUM_RE.findall(vb)] if vb else []
    if not vb:
        w = to_float(root.get("width")) or SPEC_W
        h = to_float(root.get("height")) or SPEC_H
        set_canvas(w, h)
        rep.error("VB-MISSING", "缺少 viewBox 属性",
                  '补上 viewBox="0 0 1280 720"')
    elif len(nums) != 4:
        rep.error("VB-VALUE", 'viewBox "%s" 无法解析为 4 个数值' % vb,
                  '改为 viewBox="0 0 1280 720"')
    elif [round(n, 3) for n in nums] != [0, 0, SPEC_W, SPEC_H]:
        set_canvas(nums[2] or SPEC_W, nums[3] or SPEC_H)
        rep.error("VB-VALUE", 'viewBox 为 "%s"，规范要求 "0 0 1280 720"' % vb,
                  "改为 0 0 1280 720，否则导入 PowerPoint 后比例错乱")

    css = parse_css_blocks(root)
    css_anim = scan_css_animation(root)
    c = Collector(root, css)

    # --- 卡片数量
    cards = sorted(c.rects, key=lambda r: -r["area"])
    if len(cards) > MAX_CARDS:
        rep.error("CARD-COUNT", "识别到 %d 张卡片，超过单页上限 %d"
                  % (len(cards), MAX_CARDS),
                  "按「删内容 → 合并要点 → 移入备注 → 拆页」处理")
    elif cards:
        rep.info("CARD-COUNT", "识别到 %d 张卡片" % len(cards))

    # --- 卡片间距 / 重叠
    gap_bad, overlap_bad, min_gap = [], [], None
    for i in range(len(cards)):
        for j in range(i + 1, len(cards)):
            a, b = cards[i], cards[j]
            rel, dist = gap_between(a["box"], b["box"])
            if rel == "nested":
                continue
            if rel == "overlap":
                if a["exact"] and b["exact"]:
                    overlap_bad.append((a["box"], b["box"], round(dist, 1)))
                continue
            if rel != "adjacent":
                continue
            min_gap = dist if min_gap is None else min(min_gap, dist)
            if dist < MIN_CARD_GAP - 0.5 and a["exact"] and b["exact"]:
                gap_bad.append((a["box"], b["box"], round(dist, 1)))

    for a, b, d in overlap_bad[:6]:
        rep.error("CARD-OVERLAP", "卡片重叠 %.1fpx：%s 与 %s"
                  % (d, fmt_box(a), fmt_box(b)),
                  "重叠会遮挡内容，重排这两张卡片")
    for a, b, d in gap_bad[:8]:
        rep.error("CARD-GAP", "卡片间距 %.1fpx < %.0fpx：%s 与 %s"
                  % (d, MIN_CARD_GAP, fmt_box(a), fmt_box(b)),
                  "拉开到至少 20px，间距是主要的边界表达手段")
    if min_gap is not None and not gap_bad:
        rep.info("CARD-GAP", "最小卡片间距 %.1fpx" % min_gap)

    # --- 卡片边框（硬性）
    thick = [s for s in c.stroke_issues if s["width"] >= BORDER_HARD_LIMIT]
    dark = [s for s in c.stroke_issues
            if s["width"] < BORDER_HARD_LIMIT and s["luma"] <= DARK_STROKE_LUMA]
    for s in thick[:8]:
        rep.error("BORDER-THICK",
                  "卡片四边描边 %.1fpx（stroke=%s）：%s"
                  % (s["width"], s["color"], fmt_box(s["box"])),
                  "改用背景色差 / 留白 / ≤1px 中性细线 / 柔和阴影，"
                  "或只在左侧留 3–4px 单边强调线")
    for s in dark[:6]:
        rep.warn("BORDER-DARK",
                 "描边偏深（stroke=%s，亮度 %.2f）：%s"
                 % (s["color"], s["luma"], fmt_box(s["box"])),
                 "换成 #E5E7EB 或 rgba(0,0,0,0.06) 一类低对比中性色")
    if c.stroke_issues and not thick and not dark:
        rep.info("BORDER", "%d 处卡片描边均为细中性线，符合规范"
                 % len(c.stroke_issues))

    # --- 圆角一致性
    radii = [r for r in c.radii if r > 0]
    if radii:
        uniq = sorted(set(radii))
        bad = [r for r in uniq if not (RADIUS_MIN - 0.5 <= r <= RADIUS_MAX + 0.5)]
        if bad:
            rep.warn("RADIUS-RANGE", "圆角 %s 超出建议区间 %g–%gpx"
                     % (bad, RADIUS_MIN, RADIUS_MAX),
                     "全套统一到 8–16px")
        if len(uniq) > 2:
            rep.warn("RADIUS-MIX", "出现 %d 种卡片圆角：%s" % (len(uniq), uniq),
                     "同一套 PPT 的卡片圆角应保持一致")

    # --- 正文字数
    limit = MAX_BODY_CHARS_HERO if hero else MAX_BODY_CHARS
    body = [t for t in c.texts if t["size"] < 28]
    body_chars = sum(max(t["cjk"], 0) or t["chars"] for t in body)
    total_chars = sum(max(t["cjk"], 0) or t["chars"] for t in c.texts)
    if body_chars > limit:
        rep.error("TEXT-DENSITY",
                  "正文约 %d 字，超过%s上限 %d 字"
                  % (body_chars, "大图页" if hero else "单页", limit),
                  "删无关内容 → 合并同义要点 → 移入演讲者备注 → 仍超限则拆页")
    else:
        rep.info("TEXT-DENSITY", "正文约 %d 字（上限 %d），全页共 %d 字"
                 % (body_chars, limit, total_chars))

    # --- 字号层级
    sizes = sorted(set(s for s in c.font_sizes if s > 0))
    if sizes:
        tiny = [s for s in sizes if s < MIN_READABLE_FONT]
        if tiny:
            rep.error("FONT-TINY", "存在过小字号 %s（投影下不可读）" % tiny,
                      "正文不低于 %gpx" % MIN_READABLE_FONT)
        if len(sizes) > MAX_FONT_SIZES:
            rep.warn("FONT-VARIETY", "使用 %d 种字号：%s" % (len(sizes), sizes),
                     "收敛到标题 / 副标题 / 正文 / 注释 4–6 级")
        if len(sizes) >= 2 and sizes[-1] / sizes[0] < MIN_FONT_SCALE:
            rep.warn("FONT-HIERARCHY",
                     "最大与最小字号比 %.2f < %.1f，层级不明显"
                     % (sizes[-1] / sizes[0], MIN_FONT_SCALE),
                     "拉开主标题与正文的字号差")

    # --- 文字溢出预警
    over = []
    for t in c.texts:
        label = t["text"][:24]
        if t["x"] is not None:
            w = text_width(t["text"], t["size"])
            anchor = t["anchor"]
            x1 = t["x"] - w / 2 if anchor == "middle" else (
                t["x"] - w if anchor in ("end", "right") else t["x"])
            if x1 + w > CANVAS_W + 2 or x1 < -2:
                over.append("%s（估算横向 %.0f→%.0f，画布宽 %.0f）"
                            % (label, x1, x1 + w, CANVAS_W))
        if t["y"] is not None and (t["y"] > CANVAS_H + 2 or t["y"] < -2):
            over.append("%s（基线 y=%.0f 超出画布高 %.0f）"
                        % (label, t["y"], CANVAS_H))
    for msg in over[:6]:
        rep.warn("TEXT-OVERFLOW", "文字可能溢出画布：%s" % msg,
                 "宽度按中文 1em、ASCII 0.55em 估算，请人工复核该行")

    # --- 越界元素
    for item in c.out_of_canvas[:6]:
        rep.error("OUT-OF-CANVAS", "元素超出画布：%s %s" % (item[0], item[1:]),
                  "所有元素必须落在 1280×720 内")

    # --- 图片
    imgs = c.images
    if imgs:
        real = [i for i in imgs
                if max(i["box"][2], i["box"][3]) > IMG_ICON_MAX_SIDE]
        icons = len(imgs) - len(real)
        total_ratio = sum(i["area"] for i in real) / CANVAS_AREA
        need = IMG_AREA_HERO_MIN if hero else IMG_AREA_MIN

        if real:
            biggest = max(real, key=lambda i: i["area"])
            bw, bh = biggest["box"][2], biggest["box"][3]
            if total_ratio < need:
                rep.error("IMG-SMALL",
                          "图片仅占页面 %.1f%%，低于%s下限 %.0f%%"
                          % (total_ratio * 100,
                             "大图主导页" if hero else "内容页",
                             need * 100),
                          "图片是主视觉：改用左图右文（图占 55%–60%）、"
                          "上图下文或整页背景图")
            else:
                rep.info("IMG-AREA", "图片占页面 %.1f%%（下限 %.0f%%）"
                         % (total_ratio * 100, need * 100))
            if min(bw, bh) < IMG_MIN_SHORT_SIDE:
                rep.error("IMG-SHORTSIDE",
                          "主图最短边 %.0fpx < %.0fpx（%.0f×%.0f）"
                          % (min(bw, bh), IMG_MIN_SHORT_SIDE, bw, bh),
                          "放大主图，禁止缩成缩略图塞进卡片角落")
            if hero and bh < IMG_HERO_MIN_H:
                rep.warn("IMG-HERO-H", "全屏型图片高 %.0fpx < %.0fpx"
                         % (bh, IMG_HERO_MIN_H))
        if icons:
            rep.info("IMG-ICON", "%d 张图标（最长边 ≤%.0fpx）已排除主视觉考核"
                     % (icons, IMG_ICON_MAX_SIDE))

        small = [i for i in real
                 if i["area"] / CANVAS_AREA < IMG_SMALL_AREA_RATIO]
        if len(small) > MAX_SMALL_IMAGES:
            rep.error("IMG-TOO-MANY", "单页出现 %d 张小图" % len(small),
                      "改为一张主图或换成矢量图表")
        if any(i["external"] for i in imgs):
            rep.warn("IMG-EXTERNAL", "图片使用外链引用",
                     "导入 PowerPoint 前转为 base64 data: URI，避免外链失效")
        missing_par = [i for i in real if not i["par"]]
        if missing_par:
            rep.warn("IMG-ASPECT", "%d 张图片未设置 preserveAspectRatio"
                     % len(missing_par),
                     '加 preserveAspectRatio="xMidYMid slice" 防拉伸变形')
    else:
        rep.info("IMG-NONE", "本页无位图；若内容适合配图，按 Bing 图片 → "
                            "百度百科 → 百度图片 的顺序检索")

    # --- 动画静态首帧安全性
    # SMIL 问题（去重后报告）
    seen = set()
    smil_hidden = []
    for code, label, why in c.anim:
        key = (code, label, why)
        if key in seen:
            continue
        seen.add(key)
        smil_hidden.append((code, label, why))
    for code, label, why in smil_hidden[:10]:
        rep.error("ANIM-STATIC",
                  "「%s」%s" % (label, why),
                  "动画在导入 PowerPoint / 转图片 / 打印时不播放，只渲染首帧。"
                  "改成「首帧完备 + 纯强调动画」：初始就可见，动画只做脉冲/流动/"
                  "高亮。详见 references/motion-graphics.md 黄金法则")
    # CSS keyframes 起始帧不可见
    for name, why in css_anim["hidden_keyframes"][:8]:
        rep.error("ANIM-STATIC-CSS",
                  "@keyframes %s：%s（静态渲染时元素不可见）" % (name, why),
                  "起始关键帧就设为可见目标态，或用 prefers-reduced-motion 兜底")
    # 动画数量与高频闪烁
    total_anim = c.anim_targets + (1 if css_anim["has_animation"] else 0)
    if c.anim_targets > 12:
        rep.warn("ANIM-BUSY", "单页 %d 个 SMIL 动画目标，超过建议上限 12"
                 % c.anim_targets, "动画过多会卡顿并分散注意力，收敛动效数量")
    if c.fast_anim:
        rep.warn("ANIM-FAST", "%d 个动画时长 < 0.8s（高频闪烁）" % c.fast_anim,
                 "呼吸/脉冲用 2–3s，流动用 1.5–2.5s")
    if css_anim["has_animation"] and not css_anim["reduced_motion"]:
        rep.warn("ANIM-A11Y", "使用了 CSS 动画但缺少 prefers-reduced-motion 降级",
                 "补 @media (prefers-reduced-motion: reduce) 关闭动画且保持可见")
    if (c.anim_targets or css_anim["has_animation"]) and not smil_hidden \
            and not css_anim["hidden_keyframes"]:
        rep.info("ANIM-OK", "检测到动画，静态首帧安全性检查通过"
                 "（仍建议导入 PPT 或禁用动画后人工确认首帧完整）")

    if c.inexact:
        rep.info("GEOM-INEXACT", "存在旋转或斜切变换，相关几何判定已放宽")

    # --- 页面充实度（防过空）
    # 只统计“承载信息”的元素：卡片、真实图片、文本包围盒。
    # 满幅背景板已在卡片识别阶段按 CARD_MAX_AREA_RATIO 排除，
    # 因此纯色底不会把覆盖率刷满。
    cover_boxes = [r["box"] for r in cards]
    cover_boxes += [i["box"] for i in imgs
                    if max(i["box"][2], i["box"][3]) > IMG_ICON_MAX_SIDE]
    for t in c.texts:
        tb = text_box(t)
        if tb:
            cover_boxes.append(tb)
    cover = coverage_ratio(cover_boxes)
    has_hero_img = any(
        i["area"] >= IMG_AREA_HERO_MIN * CANVAS_AREA for i in imgs)
    if c.inexact:
        rep.info("SPARSE-SKIP", "存在旋转/斜切变换，充实度判定仅供参考"
                 "（有效内容覆盖约 %.0f%%）" % (cover * 100))
    elif has_hero_img:
        rep.info("SPARSE-OK", "大图承载页，有效内容覆盖约 %.0f%%（不做过空判定）"
                 % (cover * 100))
    elif cover < SPARSE_COVER_MIN and body_chars < SPARSE_CHARS_MIN:
        # 覆盖低且字少 → 主因是内容不足，应当充实内容
        rep.warn("SPARSE-PAGE",
                 "页面偏空：有效内容覆盖约 %.0f%%（建议 ≥%.0f%%），正文仅约 %d 字"
                 % (cover * 100, SPARSE_COVER_MIN * 100, body_chars),
                 "先扩充自有逻辑（背景/机理/影响/示例）→ 联网补权威资料 → "
                 "放大卡片与配图占满画布 → 仍单薄则与相邻页合并；"
                 "充实后不得超过正文 %d 字上限" % limit)
    elif cover < SPARSE_COVER_MIN:
        # 字数够但覆盖低 → 主因是版面没放大，不要靠加字解决
        level = rep.warn
        extra = ""
        if cover < SPARSE_COVER_BAD:
            extra = "（覆盖低于 %.0f%%，版面明显偏空）" % (SPARSE_COVER_BAD * 100)
        level("SPARSE-LAYOUT",
              "内容量尚可但版面偏空：有效内容覆盖约 %.0f%%（建议 ≥%.0f%%），"
              "正文约 %d 字%s" % (cover * 100, SPARSE_COVER_MIN * 100,
                                 body_chars, extra),
              "让卡片与配图尺寸随内容放大、占满画布，避免小卡片摆在大画布中央、"
              "四周留下大片死白；本页不需要再加字")
    else:
        rep.info("SPARSE-OK", "有效内容覆盖约 %.0f%%，版面饱满度正常"
                 % (cover * 100))

    stats = {
        "cards": len(cards), "min_gap": min_gap, "body_chars": body_chars,
        "total_chars": total_chars, "font_sizes": sizes,
        "images": len(imgs), "thick_borders": len(thick),
        "anim_targets": c.anim_targets,
        "anim_hidden": len(smil_hidden) + len(css_anim["hidden_keyframes"]),
        "coverage": round(cover, 4),
    }
    return rep, stats


def fmt_box(box):
    x, y, w, h = box
    return "(%.0f,%.0f %.0f×%.0f)" % (x, y, w, h)


# ---------------------------------------------------------------- CLI
ICON = {"ERROR": "✗", "WARN": "!", "INFO": "·"}
ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}


def collect_paths(args):
    paths = []
    for raw in args:
        if os.path.isdir(raw):
            for name in sorted(os.listdir(raw)):
                if name.lower().endswith(".svg"):
                    paths.append(os.path.join(raw, name))
        else:
            paths.append(raw)
    return paths


def main():
    ap = argparse.ArgumentParser(
        description="AI PPT Production — SVG 硬指标校验器")
    ap.add_argument("paths", nargs="+", help="SVG 文件或目录")
    ap.add_argument("--hero-image", action="store_true",
                    help="按大图主导页标准校验（图 ≥70%%、正文 ≤90 字）")
    ap.add_argument("--strict", action="store_true", help="WARN 也视为失败")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--quiet", action="store_true", help="只显示 ERROR 与 WARN")
    args = ap.parse_args()

    paths = collect_paths(args.paths)
    if not paths:
        print("未找到任何 .svg 文件", file=sys.stderr)
        return 2

    results, errors, warns, missing = [], 0, 0, 0
    for path in paths:
        if not os.path.isfile(path):
            print("✗ 文件不存在：%s" % path, file=sys.stderr)
            missing += 1
            continue
        rep, stats = validate(path, hero=args.hero_image)
        errors += rep.count("ERROR")
        warns += rep.count("WARN")
        results.append((rep, stats))

    if args.json:
        print(json.dumps({
            "summary": {"files": len(results), "errors": errors,
                        "warnings": warns, "missing": missing,
                        "passed": errors == 0 and missing == 0},
            "files": [{"path": r.path, "stats": s, "findings": r.items}
                      for r, s in results],
        }, ensure_ascii=False, indent=2))
    else:
        for rep, _ in results:
            print("\n=== %s ===" % rep.path)
            items = sorted(rep.items, key=lambda i: ORDER[i["level"]])
            for it in items:
                if args.quiet and it["level"] == "INFO":
                    continue
                print("  %s [%s] %s" % (ICON[it["level"]], it["code"],
                                        it["message"]))
                if it["hint"] and it["level"] != "INFO":
                    print("      → %s" % it["hint"])
            if rep.count("ERROR") == 0 and rep.count("WARN") == 0:
                print("  ✓ 全部硬指标通过")
        print("\n%s 文件 %d ｜ ERROR %d ｜ WARN %d%s"
              % ("─" * 4, len(results), errors, warns,
                 " ｜ 缺失 %d" % missing if missing else ""))
        print("注：本脚本只覆盖可机械判定的项，事实准确性、逻辑递进和审美"
              "仍需按 references/quality-checklist.md 人工复核。")

    if missing:
        return 2
    if errors or (args.strict and warns):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
