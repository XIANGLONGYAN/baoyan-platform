#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从教材 PDF 中提取插图，输出图片 + 出处登记表。

用途：阶段 3「提取教材原图」。产出的 manifest.csv 记录每张图的
页码、尺寸、附近文字，供配图清单登记出处使用。

用法:
    python extract_textbook_images.py 教材.pdf -o extracted/
    python extract_textbook_images.py 教材.pdf -o extracted/ --min-size 60000 --pages 40-60
    python extract_textbook_images.py 教材.pdf -o extracted/ --render-fallback
"""

import argparse
import csv
import os
import sys

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        print("[错误] 需要 PyMuPDF。安装：pip install pymupdf", file=sys.stderr)
        sys.exit(1)


def parse_page_range(spec, total):
    """解析 --pages 参数，支持 '5-10,15,20-25'。"""
    if not spec:
        return set(range(total))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                pages.update(range(max(0, int(a) - 1), min(total, int(b))))
            except ValueError:
                continue
        else:
            try:
                idx = int(part) - 1
                if 0 <= idx < total:
                    pages.add(idx)
            except ValueError:
                continue
    return pages


def nearby_text(page, bbox, pad=60):
    """取图片框附近的一圈文字，用于识别图注与图名。"""
    rect = fitz.Rect(bbox)
    clip = fitz.Rect(
        max(0, rect.x0 - pad), max(0, rect.y0 - pad),
        min(page.rect.width, rect.x1 + pad), min(page.rect.height, rect.y1 + pad),
    )
    try:
        return " ".join(page.get_text("text", clip=clip).split())[:200]
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser(description="从教材 PDF 提取插图")
    ap.add_argument("pdf", help="教材 PDF 路径")
    ap.add_argument("-o", "--outdir", default="extracted", help="输出目录")
    ap.add_argument("--min-size", type=int, default=40000,
                    help="最小像素面积，低于此值视为装饰图标/线条而跳过（默认 40000）")
    ap.add_argument("--pages", default="", help="页码范围，如 '40-60,88'（从 1 开始）")
    ap.add_argument("--min-dpi", type=int, default=150,
                    help="低于此有效 DPI 的图标记为需放大（默认 150）")
    ap.add_argument("--render-fallback", action="store_true",
                    help="同时把整页渲染为 PNG，便于人工挑选矢量图")
    ap.add_argument("--render-dpi", type=int, default=200, help="整页渲染 DPI（默认 200）")
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        print(f"[错误] 找不到文件: {args.pdf}", file=sys.stderr)
        sys.exit(1)

    os.makedirs(args.outdir, exist_ok=True)
    doc = fitz.open(args.pdf)
    total = doc.page_count
    want = parse_page_range(args.pages, total)
    print(f"[信息] 教材共 {total} 页，本次处理 {len(want)} 页")

    rows = []
    img_index = 0
    kept_pages = set()

    for pno in sorted(want):
        page = doc.load_page(pno)
        page_w_pt = page.rect.width or 595.0
        for info in page.get_image_info(xrefs=True):
            xref = info.get("xref", 0)
            w, h = info.get("width", 0), info.get("height", 0)
            if w * h < args.min_size:
                continue

            try:
                pix = fitz.Pixmap(doc, xref) if xref else None
            except Exception:
                pix = None

            if pix is not None and pix.n - pix.alpha >= 4:
                try:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                except Exception:
                    pass

            img_index += 1
            name = f"p{pno + 1:04d}_{img_index:03d}.png"
            path = os.path.join(args.outdir, name)
            if pix is not None:
                try:
                    pix.save(path)
                except Exception as exc:
                    print(f"[警告] 保存失败 p{pno + 1}: {exc}")
                    continue
            else:
                # 无法直取时，裁剪页面区域
                try:
                    clip = fitz.Rect(info["bbox"])
                    pm = page.get_pixmap(clip=clip, dpi=args.min_dpi * 2)
                    pm.save(path)
                    w, h = pm.width, pm.height
                except Exception:
                    continue

            bbox = info.get("bbox", [0, 0, 0, 0])
            phys_w_cm = (bbox[2] - bbox[0]) / 72.0 * 2.54
            dpi_x = int(w / max(phys_w_cm / 2.54, 0.01)) if phys_w_cm > 0 else 0
            rows.append({
                "file": name,
                "pdf_page": pno + 1,
                "px_w": w,
                "px_h": h,
                "w_cm": round(phys_w_cm, 2),
                "effective_dpi": dpi_x,
                "need_upscale": "YES" if dpi_x < args.min_dpi else "",
                "nearby_text": nearby_text(page, bbox),
            })
            kept_pages.add(pno)

    # 渲染整页，供人工挑选未被识别为独立对象的矢量图
    if args.render_fallback:
        pdir = os.path.join(args.outdir, "pages")
        os.makedirs(pdir, exist_ok=True)
        for pno in sorted(kept_pages):
            page = doc.load_page(pno)
            pm = page.get_pixmap(dpi=args.render_dpi)
            pm.save(os.path.join(pdir, f"page_{pno + 1:04d}.png"))
        print(f"[信息] 已渲染 {len(kept_pages)} 个整页到 {pdir}/")

    man = os.path.join(args.outdir, "manifest.csv")
    if rows:
        with open(man, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        need = sum(1 for r in rows if r["need_upscale"])
        print(f"[完成] 提取 {len(rows)} 张图 -> {args.outdir}/")
        print(f"       其中 {need} 张有效 DPI 不足 {args.min_dpi}，需先高清放大")
        print(f"       出处登记表: {man}")
        print("\n[下一步] 按配图清单筛选需要的图，删除其余，然后进入阶段 4 图像处理。")
    else:
        print("[警告] 未提取到任何图片。可尝试 --min-size 3000 放宽阈值，"
              "或加 --render-fallback 渲染整页后人工裁剪。")
    doc.close()


if __name__ == "__main__":
    main()
