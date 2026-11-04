#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
contact_sheet.py — build a labeled thumbnail grid to verify what each image
ACTUALLY shows, before you place it in a deck.

WHY this is non-negotiable: file numbers != figure numbers. Source decks reuse
images, and original captions often describe a minor element, not the picture's
main subject. The only reliable caption is the one you write after LOOKING at the
picture. This sheet lets you eyeball many images at once (then open any suspect
one at full resolution to confirm). It's the tool that catches "a gold relief wall
mislabeled as a photo-spot" class errors.

Usage:
    # from a directory of images:
    python3 contact_sheet.py --dir /path/to/images [--out /tmp/contact.png]

    # from an explicit list (label defaults to the file stem):
    python3 contact_sheet.py --files a.jpg b.jpg c.png [--out /tmp/contact.png]

    # with custom labels (label=path pairs):
    python3 contact_sheet.py --pairs "entrance=img3.jpg" "map=img5.jpg"

Then: Read the output PNG, write a manifest (file | real subject | correct
caption | severity), and place ONLY verified images with corrected captions.
See references/paper_correctness.md (Gate 5) for the manifest format and the
paper-specific extensions (content-hash files, y-axis/legend fingerprinting,
eyes-on color semantics).

Reuse note: this is a verbatim reuse of deck-craft's contact_sheet.py (the
figure-triage mechanism is mature there). For a paper deck the dominant input is
a directory of content-hashed JPGs (e.g. 91a516….jpg) whose filename carries no
figure number at all — the RED filename label below is what lets you pin each
hash to a figure by looking at its y-axis label / legend text.

Requires: Pillow.
"""
import argparse
import os
from PIL import Image, ImageDraw, ImageFont

EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")


def gather(args):
    """Return a list of (label, path)."""
    items = []
    if args.dir:
        for name in sorted(os.listdir(args.dir)):
            if name.lower().endswith(EXTS):
                items.append((os.path.splitext(name)[0], os.path.join(args.dir, name)))
    for f in args.files:
        items.append((os.path.splitext(os.path.basename(f))[0], f))
    for pair in args.pairs:
        if "=" in pair:
            label, path = pair.split("=", 1)
            items.append((label, path))
    return items


def pick_font(size):
    for cand in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        if os.path.exists(cand):
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                pass
    return ImageFont.load_default()


def build(items, out, cols, cw, ch, lab):
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw, rows * (ch + lab)), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    f = pick_font(16)
    for i, (name, p) in enumerate(items):
        r, c = divmod(i, cols)
        x, y = c * cw, r * (ch + lab)
        d.rectangle([x, y, x + cw - 1, y + ch + lab - 1], outline=(200, 200, 200))
        # Red label so the filename is unmistakable when cross-checking the subject.
        d.text((x + 5, y + 4), name, fill=(148, 7, 10), font=f)
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((cw - 10, ch - 10))
            sheet.paste(im, (x + 5, y + lab))
        except Exception:
            d.text((x + 5, y + lab + 5), "ERR (cannot open)", fill=(255, 0, 0), font=f)
    sheet.save(out)
    print("CONTACT SHEET:", out, "(%d images)" % len(items))


def main():
    ap = argparse.ArgumentParser(description="Build a labeled thumbnail contact sheet.")
    ap.add_argument("--dir", help="directory of images")
    ap.add_argument("--files", nargs="*", default=[], help="explicit image paths")
    ap.add_argument("--pairs", nargs="*", default=[], help='label=path pairs')
    ap.add_argument("--out", default="/tmp/contact.png")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--cw", type=int, default=300, help="cell width px")
    ap.add_argument("--ch", type=int, default=230, help="cell image height px")
    ap.add_argument("--lab", type=int, default=26, help="label strip height px")
    args = ap.parse_args()

    items = gather(args)
    if not items:
        print("No images found. Use --dir, --files, or --pairs.")
        return
    build(items, args.out, args.cols, args.cw, args.ch, args.lab)


if __name__ == "__main__":
    main()
