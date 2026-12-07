"""Build the modified OFL font from the official v2.0.1 zip (fonttools[woff]).
Usage: python scripts/subset-brand-font.py /path/to/smiley-sans-v2.0.1.zip
Only fixed brand glyphs belong here: the 研路 wordmark and the 不迷路 intro tagline.
Dynamic names must use the system font.
"""
from pathlib import Path
from io import BytesIO
import sys
from zipfile import ZipFile
from fontTools import subset
from fontTools.ttLib import TTFont

with ZipFile(sys.argv[1]) as archive:
    source = next(name for name in archive.namelist() if name.endswith("SmileySans-Oblique.ttf"))
    font = TTFont(BytesIO(archive.read(source)))
# Keep copyright/license entries; rename all family and identifying name records.
names = {1: "Yanlu Display", 2: "Regular", 3: "Yanlu Display 1.0", 4: "Yanlu Display",
         6: "YanluDisplay-Regular", 16: "Yanlu Display", 17: "Regular", 18: "Yanlu Display", 21: "Yanlu Display", 22: "Regular"}
for record in font["name"].names:
    if record.nameID in names:
        record.string = names[record.nameID].encode(record.getEncoding())
options = subset.Options()
options.flavor = "woff2"
options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17]
subsetter = subset.Subsetter(options=options)
subsetter.populate(text="研路不迷路夜深了早上好中午下午晚")
subsetter.subset(font)
font.flavor = "woff2"
output = Path(__file__).resolve().parents[1] / "src/assets/fonts/yanlu-display.woff2"
font.save(output)
print(f"{output}: {output.stat().st_size} bytes")
