#!/usr/bin/env python3
"""Rebuild four original PPT decks and their LibreOffice-rendered previews.

Run from any directory using the existing project Python (no new dependencies)::

    BAOYAN_SOFFICE=/path/to/soffice TMPDIR=/mounted/task/tmp python scripts/templates/build_ppt.py

TMPDIR must already exist on a mounted volume. Conversion profiles, font caches,
and PDFs are temporary; only PPTX, metadata and PNGs enter the template library.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from xml.sax.saxutils import escape

from lxml import etree
import pypdfium2 as pdfium
from pypdf import PdfReader
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "backend/src/baoyan/modules/materials/templates"
FONT = "微软雅黑"
LAYOUTS = ("cover", "agenda", "section", "bullets", "two_column", "timeline", "closing")
FONT_DIR = Path("/volume/pt-dev/users/yxiang03/tools/browser-cache/fonts")


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    tag: str
    order: int
    ink: str
    accent: str
    soft: str
    background: str = "FFFFFF"
    text: str = "333333"
    muted: str = "666666"
    line: str = "D0D0D0"


THEMES = (
    Theme("ppt-academic-blue", "学术蓝", "简约", 10, "1F3A5F", "2E75B6", "F4F7FB"),
    Theme("ppt-minimal-white", "简约白", "简约", 20, "111111", "1B6A4F", "F7F7F7"),
    Theme("ppt-dark", "深色", "深色", 30, "FFFFFF", "F2A33A", "2A2F36",
          "1E2227", "C9CDD2", "C9CDD2", "484E56"),
    Theme("ppt-fresh-green", "清新绿", "彩色", 40, "2E8B57", "2E8B57", "EEF6F0"),
)


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def block(slide, x, y, w, h, color, *, rounded=False, oval=False):
    kind = MSO_SHAPE.OVAL if oval else (
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE)
    shape = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = f"deco-{len(slide.shapes)}"
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color)
    shape.line.fill.background()
    # Stock Office shape styles otherwise inherit a visible drop shadow.
    shape._element.spPr.append(OxmlElement("a:effectLst"))
    shape._element.find("p:style/a:effectRef", shape._element.nsmap).set("idx", "0")
    if rounded:
        shape.adjustments[0] = 0.08
    return shape


def text(slide, name, lines, x, y, w, h, *, size=22, color="333333", bold=False,
         bullet=False, numbered=False, after=18, line_spacing=1.25):
    """Only normal textboxes are writable. First paragraph is the engine's style."""
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = name
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    for index, value in enumerate(lines or [""]):
        p = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        p.space_before = Pt(0)
        p.space_after = Pt(after)
        p.line_spacing = line_spacing
        p.font.name = FONT
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = rgb(color)
        ppr = p._p.get_or_add_pPr()
        if bullet or numbered:
            ppr.set("marL", str(Pt(29)))
            ppr.set("indent", str(-Pt(29)))
            bullet_color = OxmlElement("a:buClr")
            color_node = OxmlElement("a:srgbClr")
            # Bullet color is deliberately independent of the paragraph text.
            color_node.set("val", getattr(slide, "_template_accent", color))
            bullet_color.append(color_node)
            ppr.insert_element_before(bullet_color, "a:defRPr", "a:extLst")
            bullet_font = OxmlElement("a:buFont")
            bullet_font.set("typeface", FONT)
            ppr.insert_element_before(bullet_font, "a:defRPr", "a:extLst")
            marker = OxmlElement("a:buAutoNum" if numbered else "a:buChar")
            marker.set("type" if numbered else "char", "arabicPeriod" if numbered else "•")
            ppr.insert_element_before(marker, "a:defRPr", "a:extLst")
        else:
            ppr.insert_element_before(OxmlElement("a:buNone"), "a:defRPr", "a:extLst")
        run = p.add_run()
        run.text = value
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = rgb(color)
        for properties in (ppr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}defRPr"),
                           run._r.get_or_add_rPr()):
            properties.set("lang", "zh-CN")
            for tag in ("a:latin", "a:ea", "a:cs"):
                node = properties.find(qn(tag))
                if node is None:
                    node = OxmlElement(tag)
                    properties.append(node)
                node.set("typeface", FONT)
    return shape


def furniture(slide, theme):
    """Quiet header and footer; no fixed page numbers survive slide copying."""
    if theme.id == "ppt-academic-blue":
        block(slide, 0, 0, 13.333, .08, theme.ink)
        block(slide, .76, 1.62, .5, .045, theme.accent)
    elif theme.id == "ppt-minimal-white":
        block(slide, .82, 1.62, 11.69, .012, theme.line)
    elif theme.id == "ppt-dark":
        block(slide, .76, .76, .065, .46, theme.accent)
    else:
        block(slide, 10.9, 0, 2.433, .17, theme.soft)
        block(slide, .8, 1.61, .55, .055, theme.accent, rounded=True)
    block(slide, .8, 7.02, 11.7, .012, theme.line if theme.id == "ppt-dark" else "E4E7EB")


def heading(slide, theme, title):
    text(slide, "title", [title], .94 if theme.id == "ppt-dark" else .8,
         .73, 11.58, .75, size=28, color=theme.ink, bold=True, after=0)


def cover(slide, theme, item):
    if theme.id == "ppt-academic-blue":
        block(slide, 0, 0, 5.333, 7.5, theme.ink)
        block(slide, .72, 1.58, .64, .06, "7DAED7")
        text(slide, "title", [item["title"]], .72, 2.2, 4.28, 2.5,
             size=36, color="FFFFFF", bold=True, line_spacing=1.3)
        block(slide, 6.18, 2.72, .56, .05, theme.accent)
        text(slide, "subtitle", item["bullets"], 6.18, 3.2, 6.28, 2.55,
             size=23, color=theme.ink, after=15)
        block(slide, 11.98, 6.55, .46, .46, theme.soft)
    elif theme.id == "ppt-minimal-white":
        block(slide, .9, 3.15, .5, .055, theme.accent)
        text(slide, "title", [item["title"]], .9, 3.65, 11.5, 1.15,
             size=40, color=theme.ink, bold=True)
        text(slide, "subtitle", item["bullets"], .94, 5.18, 11.2, 1.8,
             size=21, color=theme.text, after=9)
    elif theme.id == "ppt-dark":
        block(slide, 10.65, .9, 1.74, .035, "484E56")
        text(slide, "title", [item["title"]], .9, 2.05, 11.55, 1.5,
             size=40, color=theme.ink, bold=True)
        block(slide, .94, 3.69, .85, .055, theme.accent)
        text(slide, "subtitle", item["bullets"], .94, 4.25, 11.1, 2.25,
             size=23, color=theme.text, after=12)
    else:
        block(slide, 7.9, 3.6, 5.433, 3.9, theme.soft, rounded=True)
        block(slide, .88, 1.74, .52, .09, theme.accent, rounded=True)
        text(slide, "title", [item["title"]], .88, 2.3, 11.55, 1.3,
             size=40, color=theme.ink, bold=True)
        text(slide, "subtitle", item["bullets"], .92, 4.1, 10.8, 2.4,
             size=23, color=theme.text, after=14)


def section(slide, theme, item):
    if theme.id == "ppt-academic-blue":
        block(slide, 0, 0, 13.333, 7.5, theme.ink)
        text(slide, "number", ["01"], .84, 1.12, 4, 1.9, size=100, color="7DAED7", bold=True)
        block(slide, .9, 3.48, .65, .055, "7DAED7")
        text(slide, "title", [item["title"]], .84, 4.05, 11.6, 1.7,
             size=44, color="FFFFFF", bold=True)
    elif theme.id == "ppt-minimal-white":
        text(slide, "number", ["01"], .75, 1.5, 5.4, 2.4,
             size=120, color="E6E6E6", bold=True)
        # The pale number sits behind the title, preserving readable editable text.
        text(slide, "title", [item["title"]], 1.1, 3.32, 11.2, 1.8,
             size=44, color=theme.ink, bold=True)
        block(slide, 1.14, 5.26, .5, .045, theme.accent)
    elif theme.id == "ppt-dark":
        text(slide, "number", ["01"], .86, 1.3, 4.6, 1.8,
             size=96, color=theme.accent, bold=True)
        block(slide, .92, 3.55, .07, 1.03, theme.accent)
        text(slide, "title", [item["title"]], 1.3, 3.53, 11, 1.8,
             size=44, color=theme.ink, bold=True)
    else:
        block(slide, .66, .72, 12, 6.05, theme.soft, rounded=True)
        text(slide, "number", ["01"], 1.18, 1.45, 4.4, 1.85,
             size=96, color=theme.accent, bold=True)
        text(slide, "title", [item["title"]], 1.23, 3.94, 10.8, 1.8,
             size=44, color=theme.ink, bold=True)


def content(slide, theme, item):
    furniture(slide, theme)
    heading(slide, theme, item["title"])
    layout = item["layout"]
    if layout == "two_column":
        if theme.id in ("ppt-dark", "ppt-fresh-green"):
            for x in (.8, 6.88):
                block(slide, x, 2.08, 5.66, 4.34, theme.soft,
                      rounded=theme.id == "ppt-fresh-green")
        else:
            block(slide, 6.67, 2.15, .012, 4.12, theme.line)
        for name, lines, x in (("left", item["bullets"][:2], 1.08),
                               ("right", item["bullets"][2:], 7.16)):
            block(slide, x, 2.43, .43, .045, theme.accent)
            text(slide, name, lines, x, 2.95, 5.02, 3.12,
                 size=23, color=theme.text, after=24)
    elif layout == "timeline":
        # One continuous axis, with markers in paragraph XML so arbitrary item
        # counts remain valid when the engine replaces the sample paragraphs.
        block(slide, 1.015, 2.3, .025, 4.23, theme.accent)
        if theme.id == "ppt-fresh-green":
            # Kept behind the axis and all writable content.
            panel = block(slide, 11.98, 2.1, .45, 4.45, theme.soft, rounded=True)
            panel.name = "deco-timeline-end"
        text(slide, "body", item["bullets"], .92, 2.16, 11.15, 4.62,
             size=22, color=theme.text, bullet=True, after=22, line_spacing=1.3)
    elif layout == "agenda":
        if theme.id == "ppt-academic-blue":
            block(slide, 9.78, 2.12, 2.7, 4.5, theme.soft)
        elif theme.id == "ppt-fresh-green":
            block(slide, .8, 1.98, 11.72, 4.72, theme.soft, rounded=True)
        text(slide, "body", item["bullets"], 1.08, 2.17, 10.8, 4.58,
             size=26, color=theme.text, numbered=True, after=22)
    else:
        if theme.id == "ppt-fresh-green":
            block(slide, .8, 1.98, 11.72, 4.72, theme.soft, rounded=True)
        text(slide, "body", item["bullets"], 1.08, 2.22, 11.05, 4.48,
             size=23, color=theme.text, bullet=True, after=22, line_spacing=1.3)


def closing(slide, theme, item):
    if theme.id == "ppt-academic-blue":
        block(slide, 0, 0, 13.333, .16, theme.ink)
        block(slide, 0, 5.8, 13.333, 1.7, theme.soft)
    elif theme.id == "ppt-fresh-green":
        block(slide, 7.9, 3.6, 5.433, 3.9, theme.soft, rounded=True)
    block(slide, .94, 2.03, .62, .055, theme.accent)
    text(slide, "title", [item["title"]], .9, 2.65, 11.6, 1.4,
         size=40, color=theme.ink, bold=True)
    text(slide, "subtitle", item["bullets"], .94, 4.35, 11.1, 2.4,
         size=24, color=theme.text)


def build_deck(theme: Theme, samples: list[dict], target: Path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
    prs.core_properties.title = theme.name
    prs.core_properties.subject = "虚构示例 · 保研面试演示模板"
    prs.core_properties.author = "研路 AI"
    # python-pptx's stock package carries an unrelated JPEG thumbnail.
    # These decks deliberately contain no bitmap assets, even in docProps.
    for relation in list(prs.part.package._rels.values()):
        if relation.reltype.endswith("/thumbnail"):
            prs.part.package.drop_rel(relation.rId)
    for item in samples:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.name = item["layout"]
        slide._template_accent = theme.accent
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = rgb(theme.background)
        if item["layout"] == "cover":
            cover(slide, theme, item)
        elif item["layout"] == "section":
            section(slide, theme, item)
        elif item["layout"] == "closing":
            closing(slide, theme, item)
        else:
            content(slide, theme, item)
        slide.notes_slide.notes_text_frame.text = item["notes"]
    # Avoid hidden Calibri/theme fallbacks in masters, layouts and notes.
    for part in prs.part.package.iter_parts():
        if part.content_type.endswith("+xml"):
            element = part._element if hasattr(part, "_element") else etree.fromstring(part.blob)
            for node in element.iter():
                if "typeface" in node.attrib:
                    node.set("typeface", FONT)
            if not hasattr(part, "_element"):
                part._blob = etree.tostring(element, encoding="UTF-8", xml_declaration=True, standalone=True)
    prs.save(target)


def font_config(directory: Path, fonts: Path) -> Path:
    path = directory / "fonts.conf"
    path.write_text(f'''<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>{escape(str(fonts.resolve()))}</dir>
  <cachedir>{escape(str(directory / 'font-cache'))}</cachedir>
  <alias><family>微软雅黑</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
  <alias><family>Microsoft YaHei</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
  <alias><family>Arial</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
  <alias><family>sans-serif</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
</fontconfig>
''', encoding="utf-8")
    return path


def convert_pdf(pptx: Path, output: Path, soffice: str, fonts: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    config = font_config(output, fonts)
    env = {**os.environ, "FONTCONFIG_FILE": str(config), "TMPDIR": str(output),
           "TMP": str(output), "TEMP": str(output), "SAL_USE_VCLPLUGIN": "svp"}
    process = subprocess.Popen(
        [soffice, f"-env:UserInstallation={(output / 'profile').as_uri()}",
         "--headless", "--convert-to", "pdf", "--outdir", str(output), str(pptx)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=180)
    except BaseException:
        # The launcher spawns soffice.bin: kill the whole private group on timeout
        # or interruption so no orphan converter keeps writing its profile.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    pdf = output / f"{pptx.stem}.pdf"
    if process.returncode or not pdf.is_file():
        raise RuntimeError(f"LibreOffice conversion failed: {stdout}\n{stderr}")
    reader = PdfReader(pdf)
    expected = Presentation(pptx)
    if len(reader.pages) != len(expected.slides):
        raise ValueError("LibreOffice changed the slide count")
    for page, slide in zip(reader.pages, expected.slides):
        extracted = "".join(page.extract_text().split())
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    if "".join(paragraph.text.split()) not in extracted:
                        raise ValueError(f"LibreOffice dropped text from {slide.name}/{shape.name}")
    return pdf


def render_previews(pdf: Path, target: Path):
    with pdfium.PdfDocument(pdf) as document:
        if len(document) != 7:
            raise ValueError(f"Expected 7 PDF pages, got {len(document)}")
        for index in range(7):
            page = document[index]
            try:
                widths = (480, 1240) if index == 0 else (1240,)
                for width in widths:
                    bitmap = page.render(scale=width / page.get_width())
                    try:
                        image = bitmap.to_pil()
                        if image.width != width:
                            resized = image.resize((width, round(width * 9 / 16)))
                            image.close()
                            image = resized
                        name = "thumbnail.png" if width == 480 else f"preview-{index + 1}.png"
                        image.save(target / name)
                        image.close()
                    finally:
                        bitmap.close()
            finally:
                page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--soffice", default=os.environ.get("BAOYAN_SOFFICE") or shutil.which("soffice"))
    parser.add_argument("--font-dir", type=Path, default=FONT_DIR)
    args = parser.parse_args()
    if not args.soffice:
        parser.error("Set BAOYAN_SOFFICE or install LibreOffice")
    if not args.font_dir.is_dir():
        parser.error("--font-dir must point to the existing Noto Sans CJK font directory")
    temporary = Path(os.environ.get("TMPDIR", "")).resolve()
    if not os.environ.get("TMPDIR") or not temporary.is_dir() or not temporary.is_relative_to("/volume"):
        parser.error("TMPDIR must be an existing directory on the mounted /volume")
    samples = json.loads((TEMPLATES / "_samples/ppt-zh.json").read_text())["slides"]
    if tuple(item["layout"] for item in samples) != LAYOUTS:
        raise ValueError("Sample layouts do not match CONTRACT.md")
    for theme in THEMES:
        target = TEMPLATES / theme.id
        target.mkdir(parents=True, exist_ok=True)
        meta = dict(id=theme.id, kind="ppt", name=theme.name, language="zh", tags=[theme.tag],
                    photo=False, order=theme.order, pages=7,
                    license=dict(name="原创", source="", file=""))
        with tempfile.TemporaryDirectory(prefix=theme.id + "-", dir=temporary) as work:
            staging = Path(work) / "assets"
            staging.mkdir()
            build_deck(theme, samples, staging / "template.pptx")
            pdf = convert_pdf(staging / "template.pptx", Path(work) / "office", args.soffice, args.font_dir)
            render_previews(pdf, staging)
            (staging / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            # Publish only verified complete files; a concurrent reader must
            # never see a half-written PPTX or a preview from a failed export.
            for artifact in staging.iterdir():
                artifact.replace(target / artifact.name)
        print(f"Built {theme.id}: template.pptx, thumbnail.png, 7 previews", flush=True)


if __name__ == "__main__":
    main()
