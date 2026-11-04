#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_pptx.py — 由页面规范 JSON 生成原生可编辑 PPTX

路线 A 的实现（见 references/pptx-output.md）。所有几何以 1280x720 px 表述，
内部精确换算为 EMU（1 px = 9525 EMU，无累积误差）。

生成前强制跑一遍门禁校验，指标与 scripts/validate_svg.py 对齐：
卡片数、卡片间距、圆角区间、粗边框、正文字数、字号层级、图片占比与最短边、越界。

用法:
    python3 build_pptx.py deck.json -o 输出.pptx
    python3 build_pptx.py deck.json --check-only        # 只校验不生成
    python3 build_pptx.py deck.json -o out.pptx --strict  # WARN 也算失败
    python3 build_pptx.py --emit-sample > deck.json     # 输出样例规范

退出码:
    0  通过
    1  校验失败（存在 ERROR，或 --strict 下存在 WARN）
    2  用法或环境错误：缺依赖、文件不存在、JSON 结构非法
"""

import argparse
import base64
import binascii
import json
import os
import re
import sys

try:
    from pptx import Presentation
    from pptx.util import Emu, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
except ImportError:
    sys.stderr.write(
        "缺少依赖 python-pptx。安装：pip install python-pptx\n")
    sys.exit(2)

# ------------------------------------------------------------------ 换算
PX = 9525                     # 1 px 的 EMU 值
CANVAS_W, CANVAS_H = 1280.0, 720.0
CANVAS_AREA = CANVAS_W * CANVAS_H


def px(v):
    """px → EMU（位置与尺寸）"""
    return Emu(int(round(float(v) * PX)))


def fpt(v):
    """px → pt（字号，96dpi → 72pt/in）"""
    return Pt(float(v) * 0.75)


# ------------------------------------------------------- 规范阈值（与 validate_svg.py 一致）
MIN_CARD_GAP = 20.0
MAX_CARDS = 6
RADIUS_MIN, RADIUS_MAX = 8.0, 16.0
BORDER_HARD_LIMIT = 2.0
DARK_STROKE_LUMA = 0.35

MAX_BODY_CHARS = 180
MAX_BODY_CHARS_HERO = 90
MAX_FONT_SIZES = 6
MIN_FONT_SCALE = 1.5
MIN_READABLE_FONT = 12.0

IMG_MIN_SHORT_SIDE = 360.0
IMG_AREA_MIN = 0.40
IMG_AREA_HERO_MIN = 0.70
IMG_ICON_MAX_SIDE = 64.0
IMG_SMALL_AREA_RATIO = 0.08
MAX_SMALL_IMAGES = 3

CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿　-〿＀-￯]")

# PPTX 不嵌入字体，默认取 Windows/macOS 都常见的字体，避免替换后版面崩坏
DEFAULT_FONT_EA = "Microsoft YaHei"
DEFAULT_FONT_LATIN = "Arial"


# ------------------------------------------------------------------ 颜色
NAMED_COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "blue": (0, 0, 255), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "silver": (192, 192, 192), "navy": (0, 0, 128),
    "none": None, "transparent": None,
}


def parse_color(v):
    """'#RGB' / '#RRGGBB' / rgb() / 命名色 → (r,g,b)；none 或无法解析 → None"""
    if v is None:
        return None
    s = str(v).strip().lower()
    if not s:
        return None
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", s)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(([^)]+)\)", s)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        if len(parts) >= 3:
            try:
                return tuple(
                    max(0, min(255, int(round(float(p.rstrip("%")) * 2.55))))
                    if p.endswith("%") else
                    max(0, min(255, int(round(float(p)))))
                    for p in parts[:3])
            except ValueError:
                return None
    return None


def rgb(v, default=(17, 24, 39)):
    c = parse_color(v)
    return RGBColor(*(c if c else default))


def luma(c):
    """相对亮度 0..1，用于判定描边是否过深"""
    r, g, b = (x / 255.0 for x in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def count_chars(s):
    """中文按字计，无中文时按字符计 —— 与 validate_svg.py 同口径"""
    s = (s or "").strip()
    if not s:
        return 0
    cjk = len(CJK_RE.findall(s))
    return cjk if cjk else len(s)



# ------------------------------------------------------------------ 报告
class Report:
    def __init__(self):
        self.items = []

    def _add(self, level, page, code, msg, hint=None):
        self.items.append({"level": level, "page": page, "code": code,
                           "msg": msg, "hint": hint})

    def error(self, page, code, msg, hint=None):
        self._add("ERROR", page, code, msg, hint)

    def warn(self, page, code, msg, hint=None):
        self._add("WARN", page, code, msg, hint)

    def info(self, page, code, msg, hint=None):
        self._add("INFO", page, code, msg, hint)

    def count(self, level):
        return sum(1 for i in self.items if i["level"] == level)

    def render(self, quiet=False):
        order = {"ERROR": 0, "WARN": 1, "INFO": 2}
        icon = {"ERROR": "✗", "WARN": "!", "INFO": "·"}
        lines = []
        for it in sorted(self.items,
                         key=lambda x: (order[x["level"]], x["page"] or 0)):
            if quiet and it["level"] == "INFO":
                continue
            loc = ("第 %s 页" % it["page"]) if it["page"] else "整体"
            lines.append("%s [%s] %s %s: %s"
                         % (icon[it["level"]], it["level"], loc,
                            it["code"], it["msg"]))
            if it["hint"] and it["level"] != "INFO":
                lines.append("    → 建议：%s" % it["hint"])
        return "\n".join(lines)



# ------------------------------------------------------------------ 几何
def rect_of(o):
    return (float(o.get("x", 0)), float(o.get("y", 0)),
            float(o.get("w", 0)), float(o.get("h", 0)))


def gap_between(a, b):
    """两矩形最小间距；重叠返回负值"""
    ax, ay, aw, ah = rect_of(a)
    bx, by, bw, bh = rect_of(b)
    dx = max(bx - (ax + aw), ax - (bx + bw))
    dy = max(by - (ay + ah), ay - (by + bh))
    return max(dx, dy)


def check_cards(page, idx, rep):
    cards = page.get("cards") or []
    if len(cards) > MAX_CARDS:
        rep.error(idx, "CARD-COUNT",
                  "卡片 %d 张，超过单页上限 %d 张" % (len(cards), MAX_CARDS),
                  "合并同类卡片，或按阶段五拆页")

    min_gap = None
    for i in range(len(cards)):
        for j in range(i + 1, len(cards)):
            g = gap_between(cards[i], cards[j])
            min_gap = g if min_gap is None else min(min_gap, g)
            if g < 0:
                rep.error(idx, "CARD-OVERLAP",
                          "卡片 #%d 与 #%d 重叠" % (i + 1, j + 1),
                          "调整坐标，卡片之间不得叠压")
            elif g < MIN_CARD_GAP:
                rep.error(idx, "CARD-GAP",
                          "卡片 #%d 与 #%d 间距 %.0fpx，低于下限 %.0fpx"
                          % (i + 1, j + 1, g, MIN_CARD_GAP),
                          "拉开到至少 %.0fpx" % MIN_CARD_GAP)
    if min_gap is not None and min_gap >= MIN_CARD_GAP:
        rep.info(idx, "CARD-GAP", "最小卡片间距 %.0fpx" % min_gap)

    for i, c in enumerate(cards):
        x, y, w, h = rect_of(c)
        if x < 0 or y < 0 or x + w > CANVAS_W + 0.5 or y + h > CANVAS_H + 0.5:
            rep.error(idx, "CARD-BOUNDS",
                      "卡片 #%d 超出画布 (%.0f,%.0f %.0fx%.0f)"
                      % (i + 1, x, y, w, h),
                      "全部元素须落在 %.0fx%.0f 内" % (CANVAS_W, CANVAS_H))

    radii = {round(float(c.get("radius", 12)), 1)
             for c in cards if c.get("radius") is not None}
    for r in sorted(radii):
        if not (RADIUS_MIN <= r <= RADIUS_MAX):
            rep.error(idx, "CARD-RADIUS",
                      "卡片圆角 %.1fpx 超出规范区间 %.0f–%.0fpx"
                      % (r, RADIUS_MIN, RADIUS_MAX),
                      "统一到 %.0f–%.0fpx" % (RADIUS_MIN, RADIUS_MAX))
    if len(radii) > 1:
        rep.warn(idx, "CARD-RADIUS",
                 "同页出现 %d 种圆角：%s"
                 % (len(radii), "、".join("%.0f" % r for r in sorted(radii))),
                 "同一套 PPT 圆角保持一致")

    for i, c in enumerate(cards):
        bw = c.get("border_width")
        bc = parse_color(c.get("border_color"))
        if bw is None or float(bw) <= 0 or bc is None:
            continue
        bwf = float(bw)
        if c.get("border_side"):
            if bwf > 4.0:
                rep.warn(idx, "CARD-BORDER",
                         "卡片 #%d 单边强调线 %.1fpx 偏粗" % (i + 1, bwf),
                         "单边强调线建议 3–4px")
            continue
        if bwf >= BORDER_HARD_LIMIT:
            rep.error(idx, "CARD-BORDER",
                      "卡片 #%d 四边闭合描边 %.1fpx，达到禁止阈值 %.0fpx"
                      % (i + 1, bwf, BORDER_HARD_LIMIT),
                      "改为背景色差 / 留白 / ≤1px 极细线 / 柔和阴影，"
                      "或改单边强调线（设 border_side）")
        elif luma(bc) < DARK_STROKE_LUMA:
            rep.error(idx, "CARD-BORDER",
                      "卡片 #%d 使用深色四边框 %s（亮度 %.2f）"
                      % (i + 1, c.get("border_color"), luma(bc)),
                      "深色闭合边框一律禁止，改用背景色差或极细浅色线")



# ------------------------------------------------------------------ 文本与图片校验
def iter_texts(page):
    """产出 (角色, 文本, 字号)。角色 body 的计入正文字数。"""
    for key, role, dsz in (("title", "title", 36),
                           ("subtitle", "subtitle", 24)):
        v = page.get(key)
        if v:
            yield role, str(v), float(page.get(key + "_size", dsz))
    for t in page.get("texts") or []:
        yield (t.get("role", "body"), str(t.get("text", "")),
               float(t.get("size", 16)))
    for c in page.get("cards") or []:
        if c.get("title"):
            yield "card_title", str(c["title"]), float(c.get("title_size", 20))
        if c.get("value"):
            yield "value", str(c["value"]), float(c.get("value_size", 40))
        for line in (c.get("body") or []):
            yield "body", str(line), float(c.get("body_size", 16))
        if c.get("note"):
            yield "note", str(c["note"]), float(c.get("note_size", 12))


def check_text(page, idx, rep, hero):
    entries = list(iter_texts(page))
    limit = MAX_BODY_CHARS_HERO if hero else MAX_BODY_CHARS
    body_chars = sum(count_chars(t) for role, t, _ in entries
                     if role in ("body", "subtitle"))
    total_chars = sum(count_chars(t) for _, t, _ in entries)

    if body_chars > limit:
        rep.error(idx, "TEXT-DENSITY",
                  "正文约 %d 字，超过%s上限 %d 字"
                  % (body_chars, "大图页" if hero else "单页", limit),
                  "删内容 → 合并 → 移入演讲者备注 → 拆页（阶段五）")
    else:
        rep.info(idx, "TEXT-DENSITY",
                 "正文约 %d 字（上限 %d），全页共 %d 字"
                 % (body_chars, limit, total_chars))

    sizes = sorted({round(s, 1) for _, _, s in entries if s > 0})
    for s in sizes:
        if s < MIN_READABLE_FONT:
            rep.error(idx, "FONT-SIZE",
                      "出现 %.1fpx 字号，低于可读下限 %.0fpx"
                      % (s, MIN_READABLE_FONT),
                      "正文不低于 %gpx" % MIN_READABLE_FONT)
    if len(sizes) > MAX_FONT_SIZES:
        rep.warn(idx, "FONT-LEVELS",
                 "字号种类 %d 种，超过 %d 种" % (len(sizes), MAX_FONT_SIZES),
                 "收敛到标题 / 副标题 / 正文 / 注释 4–6 级")
    if len(sizes) >= 2 and sizes[-1] / sizes[0] < MIN_FONT_SCALE:
        rep.warn(idx, "FONT-CONTRAST",
                 "最大/最小字号比 %.2f，层级不明显" % (sizes[-1] / sizes[0]),
                 "拉开主标题与正文的字号差")
    return body_chars


def check_images(page, idx, rep, hero):
    images = page.get("images") or []
    if not images:
        if hero:
            rep.error(idx, "IMG-MISSING",
                      "标记为大图主导页但未提供图片",
                      "补图，或去掉 hero_image 标记")
        return

    small = 0
    main_ratio = 0.0
    for i, im in enumerate(images):
        x, y, w, h = rect_of(im)
        if w <= 0 or h <= 0:
            rep.error(idx, "IMG-SIZE", "图片 #%d 缺少有效宽高" % (i + 1),
                      "补 w/h（px）")
            continue
        if x < 0 or y < 0 or x + w > CANVAS_W + 0.5 or y + h > CANVAS_H + 0.5:
            rep.error(idx, "IMG-BOUNDS",
                      "图片 #%d 超出画布 (%.0f,%.0f %.0fx%.0f)"
                      % (i + 1, x, y, w, h), "调整到画布内")
        src = im.get("src")
        if not src:
            rep.error(idx, "IMG-SRC", "图片 #%d 缺少 src" % (i + 1),
                      "填本地文件路径；PPTX 不支持网络外链")
        elif re.match(r"^https?://", str(src)):
            rep.error(idx, "IMG-SRC",
                      "图片 #%d 使用网络外链" % (i + 1),
                      "先下载到本地再引用，PPTX 不能嵌入远程图片")
        elif is_data_uri(src):
            # materialize_data_uris 已就地回填真实路径；仍是 data URI 说明
            # 解码/落盘失败，那边已记 IMG-DATAURI ERROR，此处不重复报错。
            pass
        elif not os.path.isfile(str(src)):
            rep.error(idx, "IMG-SRC",
                      "图片 #%d 文件不存在：%s" % (i + 1, src),
                      "确认路径，或改用相对 JSON 所在目录的路径")

        area = (w * h) / CANVAS_AREA
        main_ratio = max(main_ratio, area)
        longest = max(w, h)
        if longest <= IMG_ICON_MAX_SIDE:
            continue                        # 图标不做主视觉考核
        if area < IMG_SMALL_AREA_RATIO:
            small += 1
        if min(w, h) < IMG_MIN_SHORT_SIDE:
            rep.warn(idx, "IMG-SHORT-SIDE",
                     "图片 #%d 最短边 %.0fpx，低于 %.0fpx"
                     % (i + 1, min(w, h), IMG_MIN_SHORT_SIDE),
                     "图片是主视觉，能大就大")

    if small > MAX_SMALL_IMAGES:
        rep.error(idx, "IMG-SMALL-PILE",
                  "小图 %d 张（每张不足画布 %.0f%%）"
                  % (small, IMG_SMALL_AREA_RATIO * 100),
                  "禁止一页堆 4 张以上小图，选一张放大或改矢量图示")

    need = IMG_AREA_HERO_MIN if hero else IMG_AREA_MIN
    if main_ratio > 0 and main_ratio < need:
        rep.warn(idx, "IMG-AREA",
                 "最大图片占页 %.0f%%，低于%s下限 %.0f%%"
                 % (main_ratio * 100, "大图页" if hero else "一般内容页",
                    need * 100),
                 "放大主图，或减少文字给图腾位置")
    elif main_ratio > 0:
        rep.info(idx, "IMG-AREA", "最大图片占页 %.0f%%" % (main_ratio * 100))



# --------------------------------------------------------- data URI 图片落地
# 自包含 HTML（references/html-output.md）要求图片以 data:image/*;base64 内嵌，
# 因此从 HTML 编辑态导出的 deck.json 里图片是 data URI 而非文件路径。
# python-pptx 只能 add_picture(文件路径)，所以转换前必须把 data URI 解码落盘。
DATA_URI_RE = re.compile(
    r"^data:(image/(?:png|jpe?g|gif|webp|bmp|svg\+xml));base64,(.+)$",
    re.I | re.S)

DATA_URI_EXT = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
    "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp",
    "image/svg+xml": ".svg",
}


def is_data_uri(src):
    return isinstance(src, str) and src[:11].lower() == "data:image/"


def sniff_image_mime(raw):
    """按魔术字节判定真实图片类型，识别不出返回 None。

    仅靠 data URI 里声明的 MIME 不可信：字段被截断或手工编辑后，
    base64 仍可能解出一段非图片字节，落盘会得到 PowerPoint 打不开的裂图。
    """
    if len(raw) < 12:
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:2] == b"BM":
        return "image/bmp"
    head = raw[:512].lstrip()[:256].lower()
    if head.startswith(b"<?xml") or head.startswith(b"<svg"):
        return "image/svg+xml" if b"<svg" in head else None
    return None


def materialize_data_uris(deck, base_dir, rep=None):
    """把 deck 内的 data URI 图片解码写入 base_dir/assets/extracted/，回填真实路径。

    HTML→PPTX 路线（路线 D）的必经步骤。返回落盘计数。
    解码失败时记 ERROR 并保留原值，交由 validate_deck 的 IMG-SRC 兜住。
    """
    out_dir = os.path.join(base_dir, "assets", "extracted")
    made = 0
    for pi, page in enumerate(deck.get("pages") or [], start=1):
        for ii, im in enumerate(page.get("images") or [], start=1):
            src = im.get("src")
            if not is_data_uri(src):
                continue
            m = DATA_URI_RE.match(str(src).strip())
            if not m:
                if rep:
                    rep.error(pi, "IMG-DATAURI",
                              "图片 #%d 是 data URI 但无法解析（仅支持 "
                              "data:image/<png|jpeg|gif|webp|bmp|svg+xml>;"
                              "base64,...）" % ii,
                              "确认 HTML 导出的 deck.json 未截断该字段")
                continue
            mime, b64 = m.group(1).lower(), m.group(2)
            ext = DATA_URI_EXT.get(mime, ".png")
            if mime == "image/svg+xml":
                if rep:
                    rep.warn(pi, "IMG-DATAURI-SVG",
                             "图片 #%d 是内嵌 SVG，PowerPoint 对 SVG 图片"
                             "支持不稳定" % ii,
                             "转换前先把该 SVG 光栅化为 PNG，或改走路线 B")
            try:
                raw = base64.b64decode(re.sub(r"\s+", "", b64), validate=True)
            except (binascii.Error, ValueError) as e:
                if rep:
                    rep.error(pi, "IMG-DATAURI",
                              "图片 #%d base64 解码失败：%s" % (ii, e),
                              "重新从 HTML 导出 deck.json，避免手工编辑该字段")
                continue
            if not raw:
                if rep:
                    rep.error(pi, "IMG-DATAURI",
                              "图片 #%d data URI 解码后为空" % ii,
                              "确认原图未损坏")
                continue
            sniffed = sniff_image_mime(raw)
            if sniffed is None:
                if rep:
                    rep.error(pi, "IMG-DATAURI",
                              "图片 #%d 解码后不是可识别的图片数据（%d 字节）"
                              % (ii, len(raw)),
                              "该 data URI 已损坏或被截断，重新从 HTML 导出")
                continue
            if sniffed != mime and not (
                    sniffed == "image/jpeg" and mime == "image/jpg"):
                if rep:
                    rep.warn(pi, "IMG-DATAURI-MIME",
                             "图片 #%d 声明 %s，实际内容是 %s"
                             % (ii, mime, sniffed),
                             "按实际类型落盘，建议修正 HTML 中的 data URI 声明")
                mime = sniffed
                ext = DATA_URI_EXT.get(mime, ext)
            name = "%s%s" % (im.get("id") or "p%d-img%d" % (pi, ii), ext)
            name = re.sub(r"[^0-9A-Za-z._-]", "_", name)
            path = os.path.join(out_dir, name)
            try:
                os.makedirs(out_dir, exist_ok=True)
                with open(path, "wb") as f:
                    f.write(raw)
            except OSError as e:
                if rep:
                    rep.error(pi, "IMG-DATAURI",
                              "图片 #%d 落盘失败：%s" % (ii, e),
                              "确认对 %s 有写权限" % out_dir)
                continue
            im["src"] = path
            im["_extracted_from_data_uri"] = True
            made += 1
    return made


# ------------------------------------------------------------------ 整体校验
def resolve_paths(deck, base_dir):
    """把图片相对路径按 JSON 所在目录解析，就地改写为绝对路径"""
    for page in deck.get("pages") or []:
        for im in page.get("images") or []:
            src = im.get("src")
            if not src or re.match(r"^https?://", str(src)) or is_data_uri(src):
                continue
            if not os.path.isabs(str(src)):
                cand = os.path.normpath(os.path.join(base_dir, str(src)))
                if os.path.isfile(cand):
                    im["src"] = cand


def validate_deck(deck, rep):
    pages = deck.get("pages") or []
    if not pages:
        rep.error(None, "DECK-EMPTY", "pages 为空", "至少提供 1 页")
        return

    expected = deck.get("expected_pages")
    if expected and int(expected) != len(pages):
        rep.warn(None, "PAGE-COUNT",
                 "实际 %d 页，与门禁约定的 %s 页不一致"
                 % (len(pages), expected),
                 "交付说明中写明「期望页数 → 实际页数 → 调整原因」")

    if not deck.get("font_ea") and not deck.get("font_latin"):
        rep.info(None, "FONT-EMBED",
                 "未指定字体，默认 %s / %s；PPTX 不嵌入字体，"
                 "非系统字体在对方电脑会被替换"
                 % (DEFAULT_FONT_EA, DEFAULT_FONT_LATIN))

    ai_generated = 0
    for i, page in enumerate(pages, 1):
        hero = bool(page.get("hero_image"))
        check_cards(page, i, rep)
        check_text(page, i, rep, hero)
        check_images(page, i, rep, hero)
        for im in page.get("images") or []:
            if im.get("ai_generated"):
                ai_generated += 1
                label = str(im.get("disclosure_label") or im.get("caption") or "").strip()
                if "示意图" not in label:
                    rep.error(i, "IMG-AI-LABEL",
                              "AI 生成图缺少可见“示意图”披露标签",
                              "设置 disclosure_label 为“AI 生成示意图”，并确保标签位于图片区域内")
                elif not im.get("disclosure_label"):
                    rep.warn(i, "IMG-AI-LABEL",
                             "AI 生成图仅使用 caption 作为披露标签",
                             "建议单独设置 disclosure_label，不要与图片说明混用")
                if not im.get("asset_id"):
                    rep.warn(i, "IMG-AI-PROVENANCE",
                             "AI 生成图缺少 asset_id",
                             "记录 asset_id、本地路径、生成时间和复核状态")
                if not im.get("source_kind"):
                    rep.warn(i, "IMG-AI-PROVENANCE",
                             "AI 生成图缺少 source_kind",
                             "设置 source_kind 为 ai_generated")
                if im.get("source_kind") and im.get("source_kind") != "ai_generated":
                    rep.error(i, "IMG-AI-PROVENANCE",
                              "AI 生成图 source_kind 不是 ai_generated",
                              "纠正来源类型，避免与网络真实素材混淆")
                if not im.get("review_status"):
                    rep.warn(i, "IMG-AI-PROVENANCE",
                             "AI 生成图缺少 review_status",
                             "完成畸形、文字、水印、构图和色调检查后记录 passed/rejected")
                ix, iy, iw, ih = rect_of(im)
                if iy + ih > CANVAS_H + 0.5:
                    rep.error(i, "IMG-AI-LABEL-BOUNDS",
                              "AI 图片底部超出画布，标签可能不可见",
                              "将 disclosure_label 放入图片区域内或调整图片高度")
        if not (page.get("title") or page.get("texts") or page.get("cards")):
            rep.warn(i, "PAGE-EMPTY", "本页没有任何标题、文本或卡片")

    if ai_generated:
        rep.info(None, "IMG-AI",
                 "共 %d 张 AI 生成图，须在交付说明的来源清单中逐张标注"
                 % ai_generated)



# ------------------------------------------------------------------ 生成
DML = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def set_font(run, size_px, color, bold=False,
             font_ea=DEFAULT_FONT_EA, font_latin=DEFAULT_FONT_LATIN):
    run.font.size = fpt(size_px)
    run.font.bold = bool(bold)
    run.font.color.rgb = color
    run.font.name = font_latin
    # 中英文分别设置，否则中文走 latin 字体会被回退替换
    rPr = run._r.get_or_add_rPr()
    for tag in ("ea", "cs"):
        rPr.append(rPr.makeelement(DML + tag, {"typeface": font_ea}))


def add_textbox(slide, x, y, w, h, lines, deck, align="left",
                anchor=MSO_ANCHOR.TOP):
    """lines: [(text, size_px, RGBColor, bold, space_after_px), ...]"""
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = px(0)
    tf.margin_top = tf.margin_bottom = px(0)
    # 关掉 PowerPoint 的“溢出自动缩小字号”，否则字号层级会失效
    bodyPr = tf._txBody.find(DML + "bodyPr")
    if bodyPr is not None:
        for child in list(bodyPr):
            if child.tag.endswith(("normAutofit", "spAutoFit")):
                bodyPr.remove(child)

    font_ea = deck.get("font_ea", DEFAULT_FONT_EA)
    font_latin = deck.get("font_latin", DEFAULT_FONT_LATIN)
    first = True
    for text, size, color, bold, sp in lines:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                       "right": PP_ALIGN.RIGHT}.get(align, PP_ALIGN.LEFT)
        p.line_spacing = 1.35
        if sp:
            p.space_after = fpt(sp)
        run = p.add_run()
        run.text = str(text)
        set_font(run, size, color, bold, font_ea, font_latin)
    return tb



def add_card(slide, card):
    """卡片主体：默认完全无边框，靠背景色差建立边界"""
    x, y, w, h = rect_of(card)
    radius = float(card.get("radius", 12))
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                   px(x), px(y), px(w), px(h))
    shape.shadow.inherit = False
    fill_c = parse_color(card.get("fill", "#F6F7F9"))
    if fill_c is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*fill_c)

    # 圆角 adjustment 以较短边为基准
    try:
        shape.adjustments[0] = max(0.0, min(0.5, radius / max(min(w, h), 1)))
    except (IndexError, ValueError):
        pass

    bw = card.get("border_width")
    bc = parse_color(card.get("border_color"))
    if bw and float(bw) > 0 and bc and not card.get("border_side"):
        # 校验已拦截 >=2px 与深色；这里再兜底压到 ≤1px 极细线
        shape.line.color.rgb = RGBColor(*bc)
        shape.line.width = px(min(float(bw), 1.0))
    else:
        shape.line.fill.background()
    shape.text_frame.word_wrap = True
    return shape


def add_accent_bar(slide, card):
    """单边强调线：用细矩形实现，避免四边闭合描边"""
    side = card.get("border_side")
    if not side:
        return
    x, y, w, h = rect_of(card)
    t = float(card.get("border_width", 4))
    c = parse_color(card.get("border_color", "#2563EB")) or (37, 99, 235)
    geo = {"left": (x, y, t, h), "top": (x, y, w, t),
           "right": (x + w - t, y, t, h), "bottom": (x, y + h - t, w, t)}
    if side not in geo:
        return
    bx, by, bw_, bh = geo[side]
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,
                                 px(bx), px(by), px(bw_), px(bh))
    bar.shadow.inherit = False
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor(*c)
    bar.line.fill.background()


def add_image_fill(slide, im):
    """aspect-fill：按目标框裁切，不拉伸变形（PPTX 用 crop 属性实现）"""
    x, y, w, h = rect_of(im)
    pic = slide.shapes.add_picture(str(im["src"]), px(x), px(y))
    nw, nh = float(pic.width), float(pic.height)
    target = w / h if h else 1.0
    native = nw / nh if nh else 1.0
    if im.get("fit", "fill") == "fill" and nw > 0 and nh > 0:
        if native > target:              # 原图偏宽 → 裁左右
            keep = target / native
            c = (1.0 - keep) / 2.0
            pic.crop_left = pic.crop_right = c
        elif native < target:            # 原图偏高 → 裁上下
            keep = native / target
            c = (1.0 - keep) / 2.0
            pic.crop_top = pic.crop_bottom = c
    pic.left, pic.top = px(x), px(y)
    pic.width, pic.height = px(w), px(h)
    return pic



def render_page(prs, page, deck):
    slide = prs.slides.add_slide(prs.slide_layouts[6])   # 空白版式

    theme = deck.get("theme") or {}
    c_text = rgb(theme.get("text", "#111827"))
    c_muted = rgb(theme.get("muted", "#6B7280"), (107, 114, 128))
    c_accent = rgb(theme.get("accent", "#2563EB"), (37, 99, 235))
    bg = parse_color(page.get("background") or theme.get("background")
                     or "#FFFFFF")

    if bg:
        board = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(0), px(0),
                                       px(CANVAS_W), px(CANVAS_H))
        board.shadow.inherit = False
        board.fill.solid()
        board.fill.fore_color.rgb = RGBColor(*bg)
        board.line.fill.background()

    # 图片先铺底，卡片与文字压在其上
    for im in page.get("images") or []:
        if im.get("src") and os.path.isfile(str(im["src"])):
            add_image_fill(slide, im)
            ix, iy, iw, ih = rect_of(im)
            if im.get("ai_generated"):
                label = str(im.get("disclosure_label") or "AI 生成示意图")
                # 披露标签固定放在图片区域内部，避免贴近页面底部时越界。
                label_h = 18
                add_textbox(slide, ix + 10, iy + ih - label_h - 10,
                            max(iw - 20, 40), label_h,
                            [(label, 12, c_muted, False, 0)], deck)
            elif im.get("caption"):
                add_textbox(slide, ix, iy + ih + 6, iw, 20,
                            [(im["caption"], 12, c_muted, False, 0)], deck)

    # 页头
    y_cursor = float(page.get("title_y", 56))
    tx = float(page.get("title_x", 60))
    tw = float(page.get("title_w", CANVAS_W - 120))
    if page.get("title"):
        ts = float(page.get("title_size", 36))
        add_textbox(slide, tx, y_cursor, tw, ts * 1.5,
                    [(page["title"], ts, c_text, True, 0)], deck)
        y_cursor += ts * 1.5
    if page.get("subtitle"):
        ss = float(page.get("subtitle_size", 24))
        add_textbox(slide, tx, y_cursor + 4, tw, ss * 1.6,
                    [(page["subtitle"], ss, c_muted, False, 0)], deck)

    # 自由文本
    for t in page.get("texts") or []:
        size = float(t.get("size", 16))
        if t.get("color"):
            color = rgb(t["color"])
        elif t.get("role") == "note":
            color = c_muted
        else:
            color = c_text
        add_textbox(slide, float(t.get("x", 60)), float(t.get("y", 0)),
                    float(t.get("w", 400)), float(t.get("h", size * 2)),
                    [(t.get("text", ""), size, color,
                      bool(t.get("bold")), 0)], deck,
                    align=t.get("align", "left"))

    # 卡片
    for card in page.get("cards") or []:
        add_card(slide, card)
        add_accent_bar(slide, card)
        x, y, w, h = rect_of(card)
        pad = float(card.get("padding", 24))
        lines = []
        if card.get("value"):
            lines.append((card["value"], float(card.get("value_size", 40)),
                          c_accent, True, 6))
        if card.get("title"):
            lines.append((card["title"], float(card.get("title_size", 20)),
                          c_text, True, 8))
        for b in (card.get("body") or []):
            lines.append((b, float(card.get("body_size", 16)),
                          c_text, False, 6))
        if card.get("note"):
            lines.append((card["note"], float(card.get("note_size", 12)),
                          c_muted, False, 0))
        if lines:
            add_textbox(slide, x + pad, y + pad,
                        max(w - pad * 2, 40), max(h - pad * 2, 20),
                        lines, deck, align=card.get("align", "left"))

    # 演讲者备注：超量文字与来源都放这里，不塞版面
    notes = []
    if page.get("notes"):
        notes.append(str(page["notes"]))
    srcs = page.get("sources") or []
    if srcs:
        notes.append("资料来源：")
        notes.extend("- %s" % s for s in srcs)
    ai = [im.get("caption") or "(未命名)"
          for im in (page.get("images") or []) if im.get("ai_generated")]
    if ai:
        notes.append("AI 生成示意图：" + "、".join(ai))
    if notes:
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)
    return slide


def build(deck, out_path):
    prs = Presentation()
    prs.slide_width = px(CANVAS_W)
    prs.slide_height = px(CANVAS_H)
    for page in deck.get("pages") or []:
        render_page(prs, page, deck)
    prs.save(out_path)
    return len(prs.slides._sldIdLst)



# ------------------------------------------------------------------ 样例
SAMPLE = {
    "title": "示例：巡检无人机行业汇报",
    "expected_pages": 2,
    "font_ea": "Microsoft YaHei",
    "font_latin": "Arial",
    "theme": {"background": "#FFFFFF", "text": "#111827",
              "muted": "#6B7280", "accent": "#2563EB"},
    "pages": [
        {
            "title": "巡检无人机已从试点走向规模化作业",
            "subtitle": "2024 年电网巡检场景渗透率首次过半",
            "cards": [
                {"x": 60, "y": 150, "w": 380, "h": 510, "radius": 12,
                 "fill": "#F6F7F9", "value": "56%",
                 "title": "电网巡检渗透率",
                 "body": ["较 2022 年提升 21 个百分点",
                          "国网与南网合计覆盖 27 个省级单位",
                          "县域配网仍是主要增量空间"],
                 "note": "来源：行业协会年报"},
                {"x": 460, "y": 150, "w": 380, "h": 510, "radius": 12,
                 "fill": "#F6F7F9", "value": "3.4 倍",
                 "title": "单机日均巡检里程",
                 "body": ["相比人工巡检效率倍数",
                          "单机日均可覆盖 42 公里线路",
                          "缺陷复核环节仍需人工介入"]},
                {"x": 860, "y": 150, "w": 360, "h": 510, "radius": 12,
                 "fill": "#EFF6FF",
                 "title": "规模化的前提",
                 "body": ["自动机巢与航线复用",
                          "缺陷识别模型达到可用精度",
                          "空域申报流程线上化",
                          "运维人员完成执照培训"]}
            ],
            "notes": "开场页，先给结论再展开三项依据。",
            "sources": ["行业协会《2024 电力巡检无人机白皮书》"]
        },
        {
            "title": "典型作业场景",
            "images": [
                {"x": 60, "y": 140, "w": 760, "h": 520,
                 "src": "./assets/inspection.jpg", "fit": "fill"}
            ],
            "cards": [
                {"x": 860, "y": 140, "w": 360, "h": 520, "radius": 12,
                 "fill": "#F6F7F9", "title": "作业要点",
                 "body": ["固定航线自动起降", "红外与可见光双载荷"]}
            ]
        }
    ]
}


# ------------------------------------------------------------------ CLI
def main():
    ap = argparse.ArgumentParser(
        description="由页面规范 JSON 生成原生可编辑 PPTX（1280x720，16:9），"
                    "生成前强制跑硬指标门禁。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="JSON 结构见 --emit-sample；字段说明见 "
               "references/pptx-output.md")
    ap.add_argument("spec", nargs="?", help="页面规范 JSON 路径")
    ap.add_argument("-o", "--output", help="输出 .pptx 路径")
    ap.add_argument("--check-only", action="store_true",
                    help="只校验不生成")
    ap.add_argument("--strict", action="store_true",
                    help="WARN 也视为失败")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="机器可读结果")
    ap.add_argument("--quiet", action="store_true", help="隐藏 INFO")
    ap.add_argument("--emit-sample", action="store_true",
                    help="输出样例规范 JSON 到 stdout")
    args = ap.parse_args()

    if args.emit_sample:
        print(json.dumps(SAMPLE, ensure_ascii=False, indent=2))
        return 0
    if not args.spec:
        ap.print_usage(sys.stderr)
        sys.stderr.write("错误：缺少 spec 参数（或用 --emit-sample）\n")
        return 2
    if not os.path.isfile(args.spec):
        sys.stderr.write("错误：文件不存在 %s\n" % args.spec)
        return 2
    if not args.check_only and not args.output:
        sys.stderr.write("错误：需要 -o 输出路径，或加 --check-only\n")
        return 2

    try:
        with open(args.spec, encoding="utf-8") as f:
            deck = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        sys.stderr.write("错误：JSON 解析失败：%s\n" % e)
        return 2
    if not isinstance(deck, dict):
        sys.stderr.write("错误：顶层必须是对象，且含 pages 数组\n")
        return 2

    base_dir = os.path.dirname(os.path.abspath(args.spec))
    resolve_paths(deck, base_dir)
    rep = Report()
    n_extracted = materialize_data_uris(deck, base_dir, rep)
    if n_extracted:
        rep.info(None, "IMG-DATAURI",
                 "已将 %d 张内嵌 data URI 图片解码落盘到 assets/extracted/"
                 "（HTML→PPTX 路线 D 的必经步骤）" % n_extracted)
    validate_deck(deck, rep)

    n_err, n_warn = rep.count("ERROR"), rep.count("WARN")
    failed = n_err > 0 or (args.strict and n_warn > 0)

    built = None
    if not failed and not args.check_only:
        try:
            built = build(deck, args.output)
        except Exception as e:                      # noqa: BLE001
            sys.stderr.write("错误：生成 PPTX 失败：%s: %s\n"
                             % (type(e).__name__, e))
            return 1

    if args.as_json:
        print(json.dumps({
            "spec": args.spec, "pages": len(deck.get("pages") or []),
            "errors": n_err, "warnings": n_warn,
            "passed": not failed, "output": args.output if built else None,
            "slides": built, "items": rep.items,
        }, ensure_ascii=False, indent=2))
        return 1 if failed else 0

    body = rep.render(quiet=args.quiet)
    if body:
        print(body)
    print("-" * 60)
    print("规范：%s ｜ %d 页 ｜ ERROR %d ｜ WARN %d"
          % (os.path.basename(args.spec), len(deck.get("pages") or []),
             n_err, n_warn))
    if failed:
        print("✗ 未通过门禁，未生成 PPTX。请修正 ERROR "
              + ("（--strict 下 WARN 同样阻断）" if args.strict else "")
              + "后重跑。")
        return 1
    if args.check_only:
        print("✓ 校验通过（--check-only，未生成文件）")
    else:
        print("✓ 已生成 %s（%d 页）" % (args.output, built))
        print("  提醒：PPTX 不嵌入字体，且脚本按字数估算无法测真实换行，"
              "交付前请打开 PowerPoint 目视复核一次溢出与字体替换。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
