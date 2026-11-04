#!/usr/bin/env python3
"""Render a PDF page or crop a percentage-based region to a PNG.

Requires `pdftoppm` on PATH and Pillow (`PIL`) in Python.
Page numbers are 1-based. Crop percentages are left,top,right,bottom in
the rendered page coordinate space, each from 0 to 100.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from PIL import Image


def parse_crop_percent(raw: str) -> tuple[float, float, float, float]:
    parts = [part.strip() for part in raw.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(
            "--crop-percent must be left,top,right,bottom"
        )
    try:
        left, top, right, bottom = [float(part) for part in parts]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("crop values must be numbers") from exc
    if not (0 <= left < right <= 100 and 0 <= top < bottom <= 100):
        raise argparse.ArgumentTypeError(
            "crop values must satisfy 0 <= left < right <= 100 and 0 <= top < bottom <= 100"
        )
    return left, top, right, bottom


def find_rendered_png(temp_dir: Path) -> Path:
    pngs = sorted(temp_dir.glob("page*.png"))
    if not pngs:
        raise RuntimeError("pdftoppm did not produce a PNG")
    return pngs[0]


def render_page(pdf: Path, page: int, dpi: int, temp_dir: Path) -> Path:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm was not found on PATH")

    prefix = temp_dir / "page"
    cmd = [
        pdftoppm,
        "-f",
        str(page),
        "-l",
        str(page),
        "-r",
        str(dpi),
        "-png",
        str(pdf),
        str(prefix),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return find_rendered_png(temp_dir)


def crop_image(
    image_path: Path, crop: tuple[float, float, float, float] | None
) -> Image.Image:
    with Image.open(image_path) as opened:
        image = opened.convert("RGB").copy()
    if crop is None:
        return image
    left, top, right, bottom = crop
    width, height = image.size
    box = (
        round(width * left / 100),
        round(height * top / 100),
        round(width * right / 100),
        round(height * bottom / 100),
    )
    return image.crop(box)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--page", required=True, type=int, help="1-based page number")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=180)
    parser.add_argument("--crop-percent", type=parse_crop_percent)
    parser.add_argument("--full-page", action="store_true")
    args = parser.parse_args()

    if args.page < 1:
        parser.error("--page must be 1-based and >= 1")
    if not args.pdf.exists():
        parser.error(f"PDF not found: {args.pdf}")
    if args.full_page and args.crop_percent is not None:
        parser.error("--full-page cannot be combined with --crop-percent")
    if not args.full_page and args.crop_percent is None:
        parser.error("provide either --full-page or --crop-percent")

    args.output.parent.mkdir(parents=True, exist_ok=True)

    try:
        tmp = args.output.parent / f".{args.output.stem}_render_{uuid.uuid4().hex}"
        tmp.mkdir(parents=True, exist_ok=False)
        try:
            rendered = render_page(args.pdf, args.page, args.dpi, tmp)
            image = crop_image(rendered, None if args.full_page else args.crop_percent)
            image.save(args.output, "PNG")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print(f"Wrote {args.output}")
        return 0
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        print(f"pdftoppm failed: {stderr}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
