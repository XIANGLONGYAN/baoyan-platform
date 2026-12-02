"""File-level contract and real LibreOffice checks, independent of the fill engine."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
from xml.sax.saxutils import escape
from zipfile import ZipFile

from lxml import etree
from PIL import Image
import pytest
from pypdf import PdfReader
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.util import Pt


ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "backend/src/baoyan/modules/materials/templates"
THEMES = ("ppt-academic-blue", "ppt-minimal-white", "ppt-dark", "ppt-fresh-green")
NAMES = {"title", "subtitle", "body", "left", "right", "number"}
REQUIRED = (
    {"title", "subtitle"}, {"title", "body"}, {"title", "number"},
    {"title", "body"}, {"title", "left", "right"}, {"title", "body"},
    {"title", "subtitle"},
)
SAMPLES = json.loads((LIBRARY / "_samples/ppt-zh.json").read_text())["slides"]


@pytest.mark.parametrize("theme", THEMES)
def test_template_metadata_and_artifacts(theme):
    directory = LIBRARY / theme
    meta = json.loads((directory / "meta.json").read_text())
    assert set(meta) == {"id", "kind", "name", "language", "tags", "photo", "order", "pages", "license"}
    assert meta["id"] == theme and meta["kind"] == "ppt"
    assert meta["language"] == "zh" and meta["photo"] is False
    assert meta["pages"] == 7 and meta["order"] == (THEMES.index(theme) + 1) * 10
    assert meta["name"] == ("学术蓝", "简约白", "深色", "清新绿")[THEMES.index(theme)]
    assert meta["tags"] == [("简约", "简约", "深色", "彩色")[THEMES.index(theme)]]
    assert meta["license"] == {"name": "原创", "source": "", "file": ""}
    previews = sorted(directory.glob("preview-*.png"))
    assert [p.name for p in previews] == [f"preview-{i}.png" for i in range(1, 8)]
    for path in [directory / "thumbnail.png", *previews]:
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert image.width == (480 if path.name == "thumbnail.png" else 1240)
            assert image.width / image.height == pytest.approx(16 / 9, abs=.01)
            assert image.convert("RGB").getextrema() != ((255, 255),) * 3
    assert (directory / "template.pptx").stat().st_size < 1_000_000


@pytest.mark.parametrize("theme", THEMES)
def test_editable_shapes_sample_content_notes_and_styles(theme):
    path = LIBRARY / theme / "template.pptx"
    prs = Presentation(path)
    assert prs.slide_width / prs.slide_height == pytest.approx(16 / 9)
    assert len(prs.slides) == 7
    for index, (slide, item, required) in enumerate(zip(prs.slides, SAMPLES, REQUIRED)):
        assert slide.name == item["layout"]
        assert slide.notes_slide.notes_text_frame.text == item["notes"]
        names = Counter(s.name for s in slide.shapes if s.name in NAMES)
        assert set(names) == required and all(count == 1 for count in names.values())
        expected = {"title": [item["title"]]}
        if index in (0, 6):
            expected["subtitle"] = item["bullets"]
        elif index == 2:
            expected["number"] = ["01"]
        elif index == 4:
            expected.update(left=item["bullets"][:2], right=item["bullets"][2:])
        else:
            expected["body"] = item["bullets"]
        for shape in slide.shapes:
            assert shape.shape_type != MSO_SHAPE_TYPE.PICTURE
            assert 0 <= shape.left < prs.slide_width
            assert 0 <= shape.top < prs.slide_height
            assert shape.left + shape.width <= prs.slide_width + 2
            assert shape.top + shape.height <= prs.slide_height + 2
            if shape.name not in NAMES:
                assert shape.name.startswith("deco-")
                assert not shape.has_text_frame or not shape.text
                continue
            assert shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX and not shape.is_placeholder
            frame = shape.text_frame
            assert frame.auto_size == MSO_AUTO_SIZE.NONE and frame.word_wrap is True
            assert frame.vertical_anchor == MSO_ANCHOR.TOP
            assert [p.text for p in frame.paragraphs] == expected[shape.name]
            assert frame.paragraphs[0]._p.find(qn("a:pPr")) is not None
            for p in frame.paragraphs:
                assert "•" not in p.text
                for properties in (p._p.pPr.find(qn("a:defRPr")), *(r._r.rPr for r in p.runs)):
                    assert properties is not None
                    assert properties.find(qn("a:latin")).get("typeface") in {"微软雅黑", "Arial"}
                    assert properties.find(qn("a:ea")).get("typeface") == "微软雅黑"
            if shape.name == "body":
                assert shape.width >= 10 * 914400 and shape.height >= 4.4 * 914400
                assert frame.paragraphs[0]._p.pPr.find(qn("a:buChar" if index != 1 else "a:buAutoNum")) is not None
    with ZipFile(path) as archive:
        assert not any(n.startswith("ppt/media/") or n.endswith((".jpeg", ".jpg", ".png"))
                       for n in archive.namelist())
        assert not any(b'TargetMode="External"' in archive.read(n)
                       for n in archive.namelist() if n.endswith(".rels"))
        for name in archive.namelist():
            if name.endswith(".xml"):
                for node in etree.fromstring(archive.read(name)).iter():
                    if "typeface" in node.attrib:
                        assert node.get("typeface") in {"微软雅黑", "Arial"}


@pytest.fixture
def convert(tmp_path):
    soffice = os.environ.get("BAOYAN_SOFFICE") or shutil.which("soffice")
    if not soffice:
        pytest.skip("LibreOffice is unavailable")
    fonts = Path(os.environ.get("BAOYAN_TEMPLATE_FONT_DIR", "/volume/pt-dev/users/yxiang03/tools/browser-cache/fonts"))
    # System font files may be read on CI, but all font caches stay in tmp_path.
    if not fonts.is_dir():
        fonts = Path("/usr/share/fonts")
    config = tmp_path / "fonts.conf"
    config.write_text(f'''<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig><dir>{escape(str(fonts))}</dir><cachedir>{escape(str(tmp_path / 'font-cache'))}</cachedir>
<alias><family>微软雅黑</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
</fontconfig>''')

    def run(source):
        output = tmp_path / (source.parent.name + "-pdf")
        output.mkdir()
        snapshot = output / source.name
        shutil.copy2(source, snapshot)
        env = {**os.environ, "FONTCONFIG_FILE": str(config), "TMPDIR": str(tmp_path),
               "TMP": str(tmp_path), "TEMP": str(tmp_path), "SAL_USE_VCLPLUGIN": "svp"}
        process = subprocess.Popen([soffice, f"-env:UserInstallation={(output / 'profile').as_uri()}",
                                    "--headless", "--convert-to", "pdf", "--outdir", str(output), str(snapshot)],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=180)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise
        assert process.returncode == 0, stdout + stderr
        assert (output / f"{source.stem}.pdf").is_file(), stdout + stderr
        return PdfReader(output / f"{source.stem}.pdf")

    return run


def compact(text):
    return "".join(text.split())


@pytest.mark.parametrize("theme", THEMES)
def test_real_libreoffice_pdf_keeps_all_sample_text(theme, convert):
    pdf = convert(LIBRARY / theme / "template.pptx")
    assert len(pdf.pages) == 7
    for page, sample in zip(pdf.pages, SAMPLES):
        extracted = compact(page.extract_text())
        assert compact(sample["title"]) in extracted
        for bullet in sample["bullets"]:
            assert compact(bullet) in extracted
        assert float(page.mediabox.width) / float(page.mediabox.height) == pytest.approx(16 / 9, abs=.001)


@pytest.mark.parametrize("theme", THEMES)
def test_body_can_render_six_thirty_character_paragraphs_at_eighteen_points(theme, tmp_path, convert):
    prs = Presentation(LIBRARY / theme / "template.pptx")
    lines = [f"第{number}项" + "研究方法数据分析实践成果未来方向能力提升" + "能力提升与表达" for number in "一二三四五六"]
    assert all(len(line) == 30 for line in lines)
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.name != "body":
                continue
            frame = shape.text_frame
            original = frame.paragraphs[0]
            ppr = deepcopy(original._p.pPr)
            rpr = deepcopy(original.runs[0]._r.rPr)
            frame.clear()
            for index, line in enumerate(lines):
                p = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
                if p._p.pPr is not None:
                    p._p.remove(p._p.pPr)
                p._p.insert(0, deepcopy(ppr))
                r = p.add_run()
                r.text = line
                r._r.insert(0, deepcopy(rpr))
                r.font.size = Pt(18)
                p.font.size = Pt(18)
    directory = tmp_path / "stress"
    directory.mkdir()
    target = directory / "filled.pptx"
    prs.save(target)
    pdf = convert(target)
    assert len(pdf.pages) == 7
    for index in (1, 3, 5):
        extracted = compact(pdf.pages[index].extract_text())
        for line in lines:
            assert compact(line) in extracted
