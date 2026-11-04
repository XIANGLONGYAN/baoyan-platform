#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把配图按版式规范写入教学 PPT。

对应 SKILL.md 阶段 6。自动完成：
  - 按四种标准版式计算图片区域（等比缩放，绝不拉伸）
  - 检测文字占位区，避免图片覆盖正文
  - 统一圆角 / 描边 / 投影
  - 插入图注
  - 把图片出处写入该页备注页

用法:
    python apply_to_pptx.py 原.pptx -m assets/illustration_manifest.json \
        --assets images/ -o 优化后.pptx

    # 只处理指定页
    python apply_to_pptx.py 原.pptx -m manifest.json --assets images/ \
        -o out.pptx --slides 3,7,12

    # 试运行，不写文件，只看版式冲突报告
    python apply_to_pptx.py 原.pptx -m manifest.json --assets images/ --dry-run
"""

import argparse
import copy
import json
import os
import sys

try:
    from pptx import Presentation
    from pptx.util import Cm, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE
except ImportError:
    print("[错误] 需要 python-pptx。安装：pip install python-pptx", file=sys.stderr)
    sys.exit(1)

try:
    from PIL import Image
except ImportError:
    Image = None

MARGIN = Cm(1.2)
THEME = {
    "primary": {"radius": 0.16, "line": "D9D9D9", "caption": 14, "font": "微软雅黑"},
    "junior":  {"radius": 0.08, "line": "DDDDDD", "caption": 14, "font": "微软雅黑"},
    "senior":  {"radius": 0.06, "line": "E0E0E0", "caption": 14, "font": "微软雅黑"},
    "academic":{"radius": 0.03, "line": "E8E8E8", "caption": 13, "font": "微软雅黑"},
}


def apply_rounded_corners(pic, ratio):
    """给图片加圆角。python-pptx 无原生 API，通过改 preset geometry 实现。"""
    try:
        sp_pr = pic._element.spPr
        for tag in ("a:prstGeom", "a:custGeom"):
            for el in sp_pr.findall(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{tag.split(':')[1]}"):
                sp_pr.remove(el)
        val = max(0, min(0.5, ratio))
        xml = (
            '<a:prstGeom xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            f'prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {int(val * 100000)}"/>'
            '</a:avLst></a:prstGeom>'
        )
        from pptx.oxml import parse_xml
        sp_pr.insert(0, parse_xml(xml))
        return True
    except Exception:
        return False


def add_border(pic, color_hex):
    try:
        pic.line.color.rgb = RGBColor.from_string(color_hex)
        pic.line.width = Pt(0.75)
        return True
    except Exception:
        return False


def add_caption(slide, left, top, width, text, size_pt, font_name):
    box = slide.shapes.add_textbox(left, top, width, Cm(0.8))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size_pt)
    run.font.name = font_name
    run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    return box


def _text_width_hint(sh):
    """估算文字实际占用宽度（cm）。文本框常声明得比实际文字宽得多，
    直接用声明宽度会导致避让误判。"""
    try:
        max_pt = 0
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size:
                    max_pt = max(max_pt, r.font.size.pt)
        if not max_pt:
            max_pt = 18.0
        # 中文按字号 em 估宽，西文按 0.55em
        em_cm = max_pt * 0.0353  # pt -> cm
        widest = 0.0
        for p in sh.text_frame.paragraphs:
            line = "".join(r.text for r in p.runs)
            if not line:
                continue
            units = sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in line)
            widest = max(widest, units * em_cm)
        return min(widest, sh.width / 360000)
    except Exception:
        return sh.width / 360000


def text_regions(slide):
    """返回该页文本框的实际文字区域（cm），用于避让判断。"""
    regions = []
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        txt = (sh.text_frame.text or "").strip()
        if not txt:
            continue
        try:
            L, T = sh.left / 360000, sh.top / 360000
            W, H = sh.width / 360000, sh.height / 360000
        except Exception:
            continue
        w_real = _text_width_hint(sh)
        if w_real < W * 0.92:
            # 文字靠左，按实际宽度收缩
            if (sh.text_frame.paragraphs and
                    str(sh.text_frame.paragraphs[0].alignment or "").startswith("CENTER")):
                cx = L + W / 2
                regions.append((cx - w_real / 2, T, cx + w_real / 2, T + H, txt[:40]))
            else:
                regions.append((L, T, L + w_real, T + H, txt[:40]))
        else:
            regions.append((L, T, L + W, T + H, txt[:40]))
    return regions


def overlap_area(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    w = max(0, min(ax2, bx2) - max(ax1, bx1))
    h = max(0, min(ay2, by2) - max(ay1, by1))
    return w * h


def real_conflict(box, regions, thresh=0.30):
    """判断图片框与文字是否构成实质冲突。
    面积重叠低于图片面积的 thresh 视为可接受（视觉上仍能分辨）。"""
    ax1, ay1, ax2, ay2 = box
    img_area = max(1.0, (ax2 - ax1) * (ay2 - ay1))
    hit = 0
    names = []
    for r in regions:
        ov = overlap_area(box, (r[0], r[1], r[2], r[3]))
        if ov > 0:
            hit += ov
            names.append(r[4])
    if hit / img_area < thresh:
        return []
    return names


def fit(box_w, box_h, img_ratio):
    """在框内等比缩放，返回 (w, h)。"""
    if img_ratio >= box_w / box_h:
        w = box_w
        h = int(box_w / img_ratio)
    else:
        h = box_h
        w = int(box_h * img_ratio)
    return w, h


def img_ratio(path):
    if Image:
        try:
            with Image.open(path) as im:
                return im.width / im.height
        except Exception:
            pass
    return 4 / 3


def main():
    ap = argparse.ArgumentParser(description="把配图写入教学 PPT")
    ap.add_argument("pptx", help="原始 PPT")
    ap.add_argument("-m", "--manifest", required=True, help="配图清单 JSON")
    ap.add_argument("--assets", default="images/", help="图片目录")
    ap.add_argument("-o", "--out", default="", help="输出 PPT（dry-run 时可省）")
    ap.add_argument("--slides", default="", help="仅处理这些页（1 基页码，逗号分隔）")
    ap.add_argument("--theme", default="junior", choices=list(THEME), help="配图风格档位")
    ap.add_argument("--radius", type=float, default=-1, help="圆角比例，-1 用档位默认")
    ap.add_argument("--no-caption", action="store_true", help="不插入图注")
    ap.add_argument("--no-border", action="store_true", help="不加描边")
    ap.add_argument("--dry-run", action="store_true", help="只输出检查报告，不写文件")
    args = ap.parse_args()

    if not os.path.isfile(args.pptx):
        print(f"[错误] 找不到 PPT: {args.pptx}", file=sys.stderr)
        sys.exit(1)
    if not os.path.isfile(args.manifest):
        print(f"[错误] 找不到配图清单: {args.manifest}", file=sys.stderr)
        sys.exit(1)

    with open(args.manifest, "r", encoding="utf-8") as f:
        data = json.load(f)
    items = data if isinstance(data, list) else data.get("slides", [])

    only = set()
    if args.slides:
        only = {int(x) for x in args.slides.split(",") if x.strip()}

    prs = Presentation(args.pptx)
    SW, SH = prs.slide_width, prs.slide_height
    th = THEME[args.theme]
    radius = args.radius if args.radius >= 0 else th["radius"]

    usable_w = SW - 2 * MARGIN
    usable_h = SH - 2 * MARGIN
    warnings, inserted, skipped = [], 0, 0

    print(f"[信息] 页面 {SW/360000:.2f} x {SH/360000:.2f} cm，"
          f"版式：{args.theme}，圆角 {radius}")
    print("-" * 62)

    for it in items:
        sidx = int(it.get("slide", 0))
        if sidx < 1 or sidx > len(prs.slides):
            warnings.append(f"第 {sidx} 页：页码超出范围（共 {len(prs.slides)} 页）")
            continue
        if only and sidx not in only:
            continue
        if not it.get("need_image", True):
            skipped += 1
            continue

        fname = it.get("file") or it.get("image") or ""
        if not fname:
            fname = f"slide{sidx:02d}.png"
        path = os.path.join(args.assets, fname)
        if not os.path.isfile(path):
            warnings.append(f"第 {sidx} 页：图片缺失 {path}")
            continue

        slide = prs.slides[sidx - 1]
        layout = it.get("layout", "left-text-right-image")
        caption = it.get("caption", "")
        cap_h = Cm(0.85) if (caption and not args.no_caption) else 0

        # --- 计算图片区域 ---
        if layout == "full-bleed":
            area = (0, 0, SW, SH)
        elif layout == "image-top-text-bottom":
            area = (MARGIN, MARGIN, usable_w, int(usable_h * 0.54) - cap_h)
        elif layout == "three-column":
            gap = Cm(0.6)
            cw = int((usable_w - 2 * gap) / 3)
            area = (MARGIN + cw + gap, MARGIN, cw, usable_h - cap_h)
        else:  # left-text-right-image
            area = (int(SW - MARGIN - usable_w * 0.45), MARGIN,
                    int(usable_w * 0.45), usable_h - cap_h)

        # --- 避让检查（全出血页为背景图，允许压在文字下方）---
        if layout == "full-bleed":
            conflict = []
        else:
            regions = text_regions(slide)
            box = (area[0] / 360000, area[1] / 360000,
                   (area[0] + area[2]) / 360000, (area[1] + area[3]) / 360000)
            conflict = real_conflict(box, regions)

        ratio = img_ratio(path)
        w, h = fit(area[2], area[3], ratio)

        if conflict:
            # 缩到 85% 再试，仍冲突则记录并跳过
            w2, h2 = int(w * 0.85), int(h * 0.85)
            box2 = ((area[0] + (area[2] - w2) / 2) / 360000,
                    (area[1] + (area[3] - h2) / 2) / 360000,
                    (area[0] + (area[2] - w2) / 2 + w2) / 360000,
                    (area[1] + (area[3] - h2) / 2 + h2) / 360000)
            conflict2 = real_conflict(box2, regions) if layout != "full-bleed" else []
            if conflict2:
                names = "; ".join(repr(n) for n in conflict2[:2])
                warnings.append(
                    f"第 {sidx} 页：图片与文字重叠（{names}）→ 已跳过，需人工调整该页版式")
                continue
            w, h = w2, h2
            warnings.append(f"第 {sidx} 页：图片已自动缩小至 85% 以避开文字")

        left = area[0] + (area[2] - w) // 2
        top = area[1] + (area[3] - h) // 2

        if args.dry_run:
            print(f"[试运行] P{sidx:<3} {layout:<24} {fname:<28} "
                  f"{w/360000:.1f}x{h/360000:.1f}cm")
            inserted += 1
            continue

        pic = slide.shapes.add_picture(path, left, top, width=w, height=h)

        is_photo = fname.lower().endswith((".jpg", ".jpeg"))
        if radius > 0 and not is_photo:
            apply_rounded_corners(pic, radius)
        if not is_photo and not args.no_border:
            add_border(pic, th["line"])

        # 全出血页给文字加一层暗色遮罩底，保证可读性
        if layout == "full-bleed":
            band_h = Cm(4.2)
            band = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, 0, SH - band_h, int(SW * 0.42), band_h)
            band.fill.solid()
            band.fill.fore_color.rgb = RGBColor(0x00, 0x00, 0x00)
            band.fill.fore_color.brightness = -0.45
            band.line.fill.background()
            band.shadow.inherit = False
            band.text_frame.text = ""

        if caption and not args.no_caption:
            add_caption(slide, area[0], top + h + Cm(0.3), area[2],
                        caption, th["caption"], th["font"])

        # 出处写入备注页
        src = it.get("source", "")
        if src:
            note = slide.notes_slide.notes_text_frame
            line = f"[配图出处] {src}"
            note.text = (note.text + "\n" + line) if note.text else line
            if it.get("method") and "二次创作" in it["method"]:
                note.text += "\n[配图说明] 基于教材原图二次创作"
            elif it.get("method"):
                note.text += f"\n[配图处理] {it['method']}"

        inserted += 1
        print(f"[插入] P{sidx:<3} {layout:<24} {fname:<28} {w/360000:.1f}x{h/360000:.1f}cm")

    print("-" * 62)
    print(f"[统计] 插入 {inserted} 张，跳过（无需配图）{skipped} 张")

    if warnings:
        print(f"\n[需人工处理 {len(warnings)} 项]")
        for wmsg in warnings:
            print(f"  - {wmsg}")

    if args.dry_run:
        print("\n[试运行结束] 未写入任何文件。去掉 --dry-run 执行实际写入。")
        return

    out = args.out or "优化后.pptx"
    prs.save(out)
    print(f"\n[完成] 已保存 -> {out}")
    if warnings:
        print("[提醒] 存在需人工处理的版式冲突项，请查看上方列表。")


if __name__ == "__main__":
    main()
