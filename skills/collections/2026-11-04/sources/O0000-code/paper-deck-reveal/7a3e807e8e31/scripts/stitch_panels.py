#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stitch_panels.py — reassemble a figure that was extracted as N separate panels into
one image, row by row, with PIL.

WHAT: A paper figure (e.g. SadArt Fig4) sometimes comes out of extraction not as one
      clean image but as several panels — a row of violin plots, a row of scatter
      plots, a legend tile. This stitches them back into the original layout so the
      rebuilt figure renders at the same quality as the paper's other (whole) figures.

WHY PIL, NOT ImageMagick (load-bearing): ImageMagick `montage`/`convert` font config
      breaks on macOS (verified failure in the source project — montage errored on
      missing fonts). PIL has no font dependency for pure image compositing, so it is
      the reliable path. Do NOT shell out to montage/convert for this.

WHY row-grouping + left-align: paper multi-panel figures are laid out by row (all
      violins in one row, all scatters in the next, legend bottom-right). Reproducing
      that means grouping panels into rows and aligning each row's panels left-to-right,
      then stacking rows. A naive grid (fixed cols) distorts when rows have different
      panel counts; explicit per-row lists preserve the original geometry.

INPUT:  rows of panel image paths (one --row per visual row, repeatable), plus optional
        alignment / gap / background.
OUTPUT: one stitched PNG.

USAGE:
    # SadArt Fig4: violin row (4 panels), scatter row (4 panels), legend row (1 tile)
    python3 stitch_panels.py \
        --row violin_a.png violin_l.png violin_e.png violin_p.png \
        --row scatter_a.png scatter_l.png scatter_e.png scatter_p.png \
        --row legend.png \
        --out Fig4_stitched.png

    # control spacing / alignment / background:
    python3 stitch_panels.py --row a.png b.png --row c.png \
        --hgap 12 --vgap 16 --valign top --halign left --bg white --out fig.png

After stitching: ALWAYS eyeball the result (Read the PNG) against the paper's original
figure — panel order, axis sides, legend position. The stitch is mechanical; only your
eyes confirm it reproduces the published layout. See references/paper_correctness.md
Gate 5 (image-audit core inlined there).

Requires: Pillow.
"""
import argparse
import sys
from PIL import Image

BG = {"white": (255, 255, 255), "transparent": (255, 255, 255, 0), "black": (0, 0, 0)}


def load_row(paths):
    imgs = []
    for p in paths:
        try:
            imgs.append(Image.open(p).convert("RGBA"))
        except OSError as e:
            print("ERR cannot open panel %s: %s" % (p, e), file=sys.stderr)
            sys.exit(2)
    return imgs


def compose_row(imgs, hgap, valign):
    """Place a row's panels side by side, left to right. Returns an RGBA image."""
    row_h = max(im.height for im in imgs)
    row_w = sum(im.width for im in imgs) + hgap * (len(imgs) - 1)
    row = Image.new("RGBA", (row_w, row_h), (255, 255, 255, 0))
    x = 0
    for im in imgs:
        if valign == "top":
            y = 0
        elif valign == "bottom":
            y = row_h - im.height
        else:  # center
            y = (row_h - im.height) // 2
        row.alpha_composite(im, (x, y))
        x += im.width + hgap
    return row


def main():
    ap = argparse.ArgumentParser(description="Stitch figure panels into one image, row by row (PIL).")
    ap.add_argument("--row", action="append", nargs="+", dest="rows", required=True,
                    help="one visual row of panel image paths; repeat --row per row")
    ap.add_argument("--out", required=True, help="output PNG path")
    ap.add_argument("--hgap", type=int, default=0, help="horizontal gap between panels in a row (px)")
    ap.add_argument("--vgap", type=int, default=0, help="vertical gap between rows (px)")
    ap.add_argument("--valign", choices=["top", "center", "bottom"], default="bottom",
                    help="vertical alignment of panels within a row (default bottom — keeps x-axes aligned)")
    ap.add_argument("--halign", choices=["left", "center"], default="left",
                    help="horizontal alignment of rows within the canvas (default left = paper layout)")
    ap.add_argument("--bg", choices=list(BG), default="white", help="canvas background")
    args = ap.parse_args()

    composed = [compose_row(load_row(r), args.hgap, args.valign) for r in args.rows]

    canvas_w = max(im.width for im in composed)
    canvas_h = sum(im.height for im in composed) + args.vgap * (len(composed) - 1)
    bg = BG[args.bg]
    mode = "RGBA" if args.bg == "transparent" else "RGB"
    canvas = Image.new("RGBA", (canvas_w, canvas_h), BG["white"] if mode == "RGB" else bg)

    y = 0
    for im in composed:
        x = 0 if args.halign == "left" else (canvas_w - im.width) // 2
        canvas.alpha_composite(im, (x, y))
        y += im.height + args.vgap

    if mode == "RGB":
        flat = Image.new("RGB", canvas.size, bg)
        flat.paste(canvas, mask=canvas.split()[3])
        flat.save(args.out)
    else:
        canvas.save(args.out)

    print("STITCHED: %s  (%dx%d, %d row(s))" % (args.out, canvas_w, canvas_h, len(composed)))
    print("Now Read the PNG and confirm panel order / axis sides / legend position against the paper's original.")


if __name__ == "__main__":
    main()
