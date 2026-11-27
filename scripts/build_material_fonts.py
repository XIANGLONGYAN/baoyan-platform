"""Rebuild the bundled Yanlu Material Sans static fonts from the pinned Noto Sans SC variable font.

Offline tooling only; the web app never imports FontTools. Requires fonttools==4.68.0
(the version recorded in backend/src/baoyan/modules/materials/fonts/source.json).

usage: python -I scripts/build_material_fonts.py <NotoSansSC[wght].ttf> <output-dir>

Download the source first from the pinned google/fonts commit in source.json and
check its git blob SHA (`git hash-object`). With that input this script reproduces
YanluMaterialSans-Regular.ttf byte for byte and YanluMaterialSans-Bold.ttf as recorded.
"""
import hashlib
from pathlib import Path
import sys

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FAMILY = 'Yanlu Material Sans'
WEIGHTS = {'Regular': 400, 'Bold': 700}


def build(source, style, output):
    # Keep the source head.modified so the result is reproducible.
    font = instantiateVariableFont(TTFont(source, recalcTimestamp=False), {'wght': WEIGHTS[style]}, static=True)
    # Renamed per OFL 1.1 (modified version); copyright, license and OFL URL records are kept as in the source.
    names = {1: FAMILY, 2: style, 4: f'{FAMILY} {style}', 6: 'YanluMaterialSans-' + style, 16: FAMILY, 17: style}
    for record in font['name'].names:
        if record.nameID in names:
            record.string = names[record.nameID]
    if style == 'Bold':
        # RIBBI style bits for the bold member: OS/2 BOLD on, REGULAR off, head.macStyle bold.
        font['OS/2'].fsSelection = (font['OS/2'].fsSelection | 0x20) & ~0x40
        font['head'].macStyle |= 0x01
    font.save(output)


if __name__ == '__main__':
    source, directory = sys.argv[1], Path(sys.argv[2])
    for style in WEIGHTS:
        path = directory / f'YanluMaterialSans-{style}.ttf'
        build(source, style, path)
        print(path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
