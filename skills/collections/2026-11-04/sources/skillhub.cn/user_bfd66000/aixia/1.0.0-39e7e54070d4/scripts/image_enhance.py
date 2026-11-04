#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""教学插图艺术化处理：高清放大 / HDR 调色 / 去背 / 色调统一 / 线稿转扁平。

对应 SKILL.md 阶段 4 的路线一与路线四。

用法:
    # 通用增强（4倍 + HDR）
    python image_enhance.py 原图.png -o 输出.png --preset hdr --scale 4
    # 小学低段：更鲜艳
    python image_enhance.py 原图.png -o 输出.png --preset primary
    # 高中/大学：克制专业
    python image_enhance.py 原图.png -o 输出.png --preset academic
    # 去背放到纯色底
    python image_enhance.py 原图.png -o 输出.png --remove-bg --bg-color "#EAF6FF"
    # 把原图色调拉向基准图（混用原图与生成图时必做）
    python image_enhance.py 原图.png -o 输出.png --match 基准图.png
    # 线稿转彩色扁平风
    python image_enhance.py 线稿.png -o 输出.png --style flat-vector --theme junior
"""

import argparse
import os
import sys

try:
    from PIL import Image, ImageEnhance, ImageOps, ImageFilter, ImageChops
except ImportError:
    print("[错误] 需要 Pillow。安装：pip install pillow", file=sys.stderr)
    sys.exit(1)

try:
    import numpy as np
except ImportError:
    np = None

PRESETS = {
    "hdr":      {"sat": 0.08, "con": 0.12, "bri": 0.06},
    "primary":  {"sat": 0.30, "con": 0.10, "bri": 0.10},
    "junior":   {"sat": 0.18, "con": 0.12, "bri": 0.06},
    "senior":   {"sat": -0.10, "con": 0.18, "bri": 0.00},
    "academic": {"sat": -0.18, "con": 0.22, "bri": -0.02},
    "none":     {"sat": 0.0, "con": 0.0, "bri": 0.0},
}

THEMES = {
    "primary":  ["#FFC93C", "#FF8A3D", "#6BCB77", "#4EA8DE", "#FF6B9D", "#C780E3"],
    "junior":   ["#3B6FD4", "#16A085", "#C77B30", "#7B8FA1", "#8E5EA2", "#4B96A8"],
    "senior":   ["#1F4E79", "#5A6B7A", "#E07A2F", "#2C5F7A", "#8A9099", "#3D6B5A"],
    "academic": ["#2C3E50", "#16697A", "#4A6572", "#7B8794", "#A6ADB4", "#34495E"],
}


def load_theme_colors(theme):
    """从 theme 令牌生成完整调色板：主干色 + 明暗变体。"""
    base = THEMES.get(theme, THEMES["junior"])
    pal = list(base)
    for c in base:
        pal.append(shade(c, 1.28))   # 亮
        pal.append(shade(c, 0.72))   # 暗
    return pal


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(t):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(v))) for v in t)


def shade(hex_color, factor):
    r, g, b = hex2rgb(hex_color)
    if factor > 1:
        r, g, b = [int(c + (255 - c) * (factor - 1)) for c in (r, g, b)]
    else:
        r, g, b = [int(c * factor) for c in (r, g, b)]
    return rgb2hex((r, g, b))


def apply_preset(img, preset):
    p = PRESETS.get(preset, PRESETS["hdr"])
    if p["con"]:
        img = ImageEnhance.Contrast(img).enhance(1 + p["con"])
    if p["sat"]:
        img = ImageEnhance.Color(img).enhance(1 + p["sat"])
    if p["bri"]:
        img = ImageEnhance.Brightness(img).enhance(1 + p["bri"])
    # 轻微锐化，找回扫描图的边缘清晰度
    img = img.filter(ImageFilter.UnsharpMask(radius=1.6, percent=48, threshold=3))
    return img


def remove_background(img, bg_color=(255, 255, 255), tolerance=28):
    """亮度阈值去背，适合白底+彩色主体的教材图。"""
    img = img.convert("RGBA")
    w, h = img.size
    base = Image.new("RGBA", (w, h), bg_color + (255,))
    diff = ImageChops.difference(img.convert("RGB"), base.convert("RGB")).convert("L")
    mask = diff.point(lambda v: 255 if v > tolerance else 0)
    mask = mask.filter(ImageFilter.GaussianBlur(0.6))
    out = img.copy()
    out.putalpha(mask)
    flat = Image.new("RGBA", (w, h), bg_color + (255,))
    return Image.alpha_composite(flat, out)


def match_color(img, ref_path, strength=0.55):
    """把图的色调统计量拉向参考图，使混用素材色调统一。"""
    ref = Image.open(ref_path).convert("RGB")
    if np is None:
        return img.convert("RGB")
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    b = np.asarray(ref, dtype=np.float32)
    out = np.empty_like(a)
    for c in range(3):
        am, asd = a[:, :, c].mean(), a[:, :, c].std() + 1e-6
        bm, bsd = b[:, :, c].mean(), b[:, :, c].std() + 1e-6
        out[:, :, c] = np.clip((a[:, :, c] - am) / asd * bsd + bm, 0, 255)
    out = a * (1 - strength) + out * strength
    return Image.fromarray(out.astype("uint8"))


def flat_vector(img, theme="junior", levels=8, outline=2):
    """线稿/黑白图转彩色扁平风：去背 → 提对比 → 边缘 → 主题色填充。"""
    img = img.convert("RGB")
    # 亮度阈值化，逼近矢量的平涂色块
    gray = ImageOps.grayscale(img)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    bw = gray.point(lambda v: 255 if v > 128 else 0)
    bw = bw.filter(ImageFilter.MedianFilter(3))

    pal = load_theme_colors(theme)
    # 用主题色构建查找表，把灰度映射到色板
    lut_r, lut_g, lut_b = [], [], []
    n = len(pal)
    for i in range(256):
        hexc = pal[min(int(i / 256 * n), n - 1)]
        r, g, b = hex2rgb(hexc)
        lut_r.append(r); lut_g.append(g); lut_b.append(b)
    colored = Image.merge("RGB", (
        gray.point(lut_r), gray.point(lut_g), gray.point(lut_b),
    ))

    # 叠加提取出的轮廓线，得到清晰描边
    edges = ImageChops.difference(bw, bw.filter(ImageFilter.MinFilter(3)))
    edges = edges.filter(ImageFilter.MaxFilter(outline + 1))
    edge_rgb = Image.new("RGB", colored.size, (38, 38, 46))
    colored = Image.composite(colored, edge_rgb, edges.convert("L"))
    return colored


def smart_upscale(img, scale, scaler="lanczos"):
    resample = {
        "lanczos": Image.LANCZOS,
        "bicubic": Image.BICUBIC,
        "nearest": Image.NEAREST,
    }.get(scaler, Image.LANCZOS)
    w, h = img.size
    return img.resize((int(w * scale), int(h * scale)), resample)


def main():
    ap = argparse.ArgumentParser(description="教学插图艺术化处理")
    ap.add_argument("image", help="输入图片")
    ap.add_argument("-o", "--out", required=True, help="输出图片路径")
    ap.add_argument("--preset", default="hdr", choices=list(PRESETS), help="调色预设")
    ap.add_argument("--scale", type=float, default=2.0, help="放大倍数（默认 2）")
    ap.add_argument("--scaler", default="lanczos",
                    choices=["lanczos", "bicubic", "nearest"], help="放大算法")
    ap.add_argument("--remove-bg", action="store_true", help="去背")
    ap.add_argument("--tolerance", type=int, default=28, help="去背阈值（越大越保守）")
    ap.add_argument("--bg-color", default="#FFFFFF", help="去背后填充色")
    ap.add_argument("--match", default="", help="色调匹配参考图路径")
    ap.add_argument("--match-strength", type=float, default=0.55, help="色调匹配强度 0-1")
    ap.add_argument("--style", default="", choices=["", "flat-vector"], help="风格化处理")
    ap.add_argument("--theme", default="junior", choices=list(THEMES), help="风格档位")
    ap.add_argument("--size-limit", type=int, default=2600,
                    help="输出最长边像素上限，0=不限（默认 2600，防 PPT 体积膨胀）")
    args = ap.parse_args()

    if not os.path.isfile(args.image):
        print(f"[错误] 找不到文件: {args.image}", file=sys.stderr)
        sys.exit(1)

    img = Image.open(args.image)
    src_w, src_h = img.size
    has_alpha = img.mode in ("RGBA", "LA")

    if args.style == "flat-vector":
        img = flat_vector(img, args.theme)
    else:
        if args.scale and args.scale > 1:
            img = smart_upscale(img, args.scale, args.scaler)
        if has_alpha:
            img = img.convert("RGBA")
            flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
            img = Image.alpha_composite(flat, img)
        img = apply_preset(img, args.preset)
        if args.remove_bg:
            img = remove_background(img, hex2rgb(args.bg_color), args.tolerance)

    if args.match:
        if not os.path.isfile(args.match):
            print(f"[错误] 参考图不存在: {args.match}", file=sys.stderr)
            sys.exit(1)
        bg = Image.new("RGB", img.size, (255, 255, 255))
        img = match_color(Image.alpha_composite(bg, img.convert("RGBA"))
                          if img.mode == "RGBA" else img,
                          args.match, args.match_strength)

    # 限制最长边
    if args.size_limit and max(img.size) > args.size_limit:
        ratio = args.size_limit / max(img.size)
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    img.save(args.out, optimize=True)
    print(f"[完成] {args.image} ({src_w}x{src_h}) -> {args.out} ({img.width}x{img.height})")
    print(f"       preset={args.preset} scale={args.scale} theme={args.theme}")
    if args.size_limit and max(img.size) >= args.size_limit:
        print("       [提示] 输出已按上限压缩。PPT 中物理尺寸约 15cm 宽时 DPI 充足。")


if __name__ == "__main__":
    main()
