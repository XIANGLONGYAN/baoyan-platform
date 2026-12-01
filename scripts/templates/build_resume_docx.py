#!/usr/bin/env python3
"""Rebuild the six original Word resumes and their LibreOffice previews.

Run from the repository root with the existing project Python, PYTHONPATH=backend/src,
TMPDIR on the mounted work volume and BAOYAN_SOFFICE pointing to soffice. Optional:
BAOYAN_TEMPLATE_FONT_DIR points to a directory containing Noto Sans CJK SC.
No packages, fonts or external assets are downloaded by this script.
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
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from docxtpl import DocxTemplate, InlineImage
from lxml import etree
from PIL import Image, ImageDraw
import pypdfium2 as pdfium

from baoyan.modules.materials.resume.model import ResumeContent
from baoyan.modules.materials.templates.context import resume_context


ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / 'backend/src/baoyan/modules/materials/templates'


@dataclass(frozen=True)
class Design:
    id: str
    name: str
    tags: tuple[str, ...]
    order: int
    color: str = '000000'
    language: str = 'zh'
    size: float = 10.5


DESIGNS = (
    Design('resume-cn-classic', '中文单栏·经典', ('单栏',), 10),
    Design('resume-cn-photo', '中文单栏·带照片', ('单栏', '带照片'), 20),
    Design('resume-cn-sidebar', '中文双栏', ('双栏',), 30, '1F4E5F'),
    Design('resume-cn-academic', '中文学术型', ('单栏', '学术'), 40, '1F3864', size=10),
    Design('resume-cn-accent', '中文简约彩条', ('单栏', '彩色', '简约'), 50, '1B6A4F'),
    Design('resume-en-cv', '英文 CV', ('单栏', '英文'), 60, language='en'),
)


def font(run, *, size=None, bold=False, color='000000'):
    run.font.name = 'Arial'
    run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '微软雅黑')
    if size is not None:
        run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return run


def line(parent, text='', *, size=None, bold=False, color='000000', align=None,
         before=0, after=0, keep=False):
    p = parent.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.keep_with_next = keep
    p.paragraph_format.widow_control = True
    if size is not None:
        p.paragraph_format.line_spacing = Pt(size * 1.15)
    if align is not None:
        p.alignment = align
    if text:
        font(p.add_run(text), size=size, bold=bold, color=color)
    return p


def control(parent, text):
    return line(parent, '{%p ' + text + ' %}')


def optional_line(parent, condition, text, **kwargs):
    control(parent, 'if ' + condition)
    p = line(parent, text, **kwargs)
    control(parent, 'endif')
    return p


def border(p, color, width):
    borders = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    for key, value in {'val': 'single', 'sz': str(width), 'space': '3', 'color': color}.items():
        bottom.set(qn('w:' + key), value)
    borders.append(bottom)
    p._p.get_or_add_pPr().append(borders)


def shade(element, color):
    shd = OxmlElement('w:shd')
    shd.set(qn('w:fill'), color)
    if element.tag == qn('w:tcPr'):
        element.insert_element_before(shd, 'w:noWrap', 'w:tcMar', 'w:textDirection', 'w:tcFitText', 'w:vAlign')
    else:
        element.append(shd)


def cell_margins(cell, *, top=0, left=0, bottom=0, right=0):
    props = cell._tc.get_or_add_tcPr()
    for previous in props.findall(qn('w:tcMar')):
        props.remove(previous)
    margins = OxmlElement('w:tcMar')
    # Physical left/right are understood by both Word and LibreOffice. Using
    # logical start/end here leaves LO's default cell padding around the photo.
    for edge, value in dict(top=top, left=left, bottom=bottom, right=right).items():
        child = OxmlElement('w:' + edge)
        child.set(qn('w:w'), str(round(value * 1440 / 25.4)))
        child.set(qn('w:type'), 'dxa')
        margins.append(child)
    props.insert_element_before(
        margins, 'w:textDirection', 'w:tcFitText', 'w:vAlign', 'w:hideMark')


def table(parent, widths):
    result = parent.add_table(rows=1, cols=len(widths))
    result.autofit = False
    result.alignment = WD_TABLE_ALIGNMENT.CENTER
    result._tbl.tblPr.find(qn('w:tblW')).set(qn('w:type'), 'dxa')
    result._tbl.tblPr.find(qn('w:tblW')).set(qn('w:w'), str(round(sum(widths) * 1440 / 25.4)))
    defaults = OxmlElement('w:tblCellMar')
    for edge in ('top', 'left', 'bottom', 'right'):
        child = OxmlElement('w:' + edge)
        child.set(qn('w:w'), '0')
        child.set(qn('w:type'), 'dxa')
        defaults.append(child)
    result._tbl.tblPr.insert_element_before(defaults, 'w:tblLook')
    for column, width in zip(result.columns, widths):
        column.width = Mm(width)
    for cell, width in zip(result.rows[0].cells, widths):
        cell.width = Mm(width)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
        cell_margins(cell)
    return result


def remove_initial(cell):
    p = cell.paragraphs[0]
    p._element.getparent().remove(p._element)


def heading(parent, design):
    title = '{{ section.title | upper }}' if design.language == 'en' else '{{ section.title }}'
    p = line(parent, before=5 if design.id.endswith('academic') else 7,
             after=4, keep=True)
    if design.id.endswith('accent'):
        font(p.add_run('■  '), size=6, color=design.color)
    run = font(p.add_run(title), size=11, bold=True, color=design.color)
    if design.language == 'en':
        spacing = OxmlElement('w:spacing')
        spacing.set(qn('w:val'), '20')  # twentieths of a point
        run._element.get_or_add_rPr().append(spacing)
    if design.id.endswith('photo'):
        shade(p._p.get_or_add_pPr(), 'F2F2F2')
        borders = OxmlElement('w:pBdr')
        left = OxmlElement('w:left')
        for key, value in {'val': 'single', 'sz': '24', 'space': '6', 'color': '404040'}.items():
            left.set(qn('w:' + key), value)
        borders.append(left)
        p._p.get_or_add_pPr().append(borders)
        p.paragraph_format.left_indent = Mm(2.5)
    elif not design.id.endswith('accent'):
        width = 8 if design.id.endswith('academic') else 4 if design.id.endswith('sidebar') else 6
        border(p, design.color, width)


def entries(parent, design, width):
    control(parent, 'for entry in section.entries')
    control(parent, 'if entry.title or entry.subtitle or entry.dates')
    p = line(parent, before=2, after=1)
    p.paragraph_format.tab_stops.add_tab_stop(Mm(width), WD_TAB_ALIGNMENT.RIGHT)
    # Row kinds remain a single flowing paragraph. Very long entries wrap rather
    # than being clipped or squeezed to an unreadable font size.
    font(p.add_run('{{ entry.title }}'), bold=True)
    sep = '  ' if design.language == 'en' else '　　'
    font(p.add_run('{% if entry.title and entry.subtitle %}' + sep + '{% endif %}'), color='333333')
    font(p.add_run('{{ entry.subtitle }}'), color='333333')
    date = "{{ entry.dates | replace(' ', '\u00a0') }}" if design.language == 'en' else '{{ entry.dates }}'
    font(p.add_run('{% if entry.dates %}\t' + date + '{% endif %}'),
         color='777777' if design.id.endswith('accent') else '000000')
    if design.id.endswith('academic'):
        # Hanging indent only for publications; use a separate conditional branch
        # so non-publication paragraphs retain the normal left edge.
        original = p._p
        from copy import deepcopy
        indented = deepcopy(original)
        ppr = indented.find(qn('w:pPr'))
        indent = OxmlElement('w:ind')
        indent.set(qn('w:left'), '200')
        indent.set(qn('w:hanging'), '200')
        ppr.append(indent)
        before = control(parent, "if section.kind == 'publications'")._p
        original.addprevious(before)
        original.addprevious(indented)
        otherwise = control(parent, 'else')._p
        original.addprevious(otherwise)
        control(parent, 'endif')
    control(parent, 'endif')
    optional_line(parent, 'entry.meta', '{{ entry.meta }}', after=1)
    control(parent, 'for pair in entry.pairs')
    p = line(parent, after=1)
    font(p.add_run('{{ pair.label }}'), bold=True)
    colon = ': ' if design.language == 'en' else '：'
    font(p.add_run('{% if pair.label and pair.value %}' + colon + '{% endif %}{{ pair.value }}'))
    control(parent, 'endfor')
    control(parent, 'for bullet in entry.bullets')
    p = line(parent, after=1)
    p.paragraph_format.left_indent = Mm(3.5)
    p.paragraph_format.first_line_indent = Mm(-3.5)
    font(p.add_run('•  '), color=design.color if design.id.endswith('accent') else '000000')
    font(p.add_run('{{ bullet }}'))
    control(parent, 'endfor')
    control(parent, 'endfor')


def sections(parent, design, width, condition=''):
    control(parent, 'for section in sections' + condition)
    heading(parent, design)
    entries(parent, design, width)
    control(parent, 'endfor')


def header(parent, design, *, align=WD_ALIGN_PARAGRAPH.CENTER, color='000000',
           name_size=22, stacked=False, academic=False):
    if academic:
        control(parent, 'if name or intent')
        p = line(parent, size=20, after=3)
        p.paragraph_format.tab_stops.add_tab_stop(Mm(174), WD_TAB_ALIGNMENT.RIGHT)
        font(p.add_run('{{ name }}'), size=20, bold=True)
        font(p.add_run('{% if intent %}\t{{ intent }}{% endif %}'), size=10, color=design.color)
        control(parent, 'endif')
        optional_line(parent, 'phone or email',
                      "{{ [phone, email] | reject('equalto', '') | join(' | ') }}",
                      align=align, size=9.5, color='555555', after=2)
    else:
        optional_line(parent, 'name', '{{ name }}', align=align, size=name_size,
                      bold=True, color=color, after=3)
        if stacked:
            control(parent, 'for contact in contacts')
            line(parent, '{{ contact }}', size=9.5, color=color, after=1)
            control(parent, 'endfor')
        else:
            sep = ' · ' if design.language == 'en' else ' | '
            optional_line(parent, 'contacts', "{{ contacts | join('" + sep + "') }}",
                          align=align, size=9.5, color=color if color == 'FFFFFF' else '555555', after=2)
    control(parent, 'for extra in extra_lines')
    line(parent, '{{ extra }}', align=align, size=9.5, color=color, after=1)
    control(parent, 'endfor')


def normalize_docx(path):
    """Use approved fonts and explicit zero spacing for inline pictures.

    LibreOffice otherwise imports docxtpl's unspecified inline spacing as 9pt,
    shifting a full-width 25mm picture outside its 25mm frame.
    """
    with ZipFile(path) as package:
        files = [(item, package.read(item.filename)) for item in package.infolist()]
    with ZipFile(path, 'w', compression=ZIP_DEFLATED) as package:
        for item, data in files:
            if item.filename.endswith('.xml'):
                root = etree.fromstring(data)
                if item.filename == 'word/fontTable.xml':
                    for child in list(root):
                        root.remove(child)
                    for family in ('Arial', '微软雅黑'):
                        node = OxmlElement('w:font')
                        node.set(qn('w:name'), family)
                        root.append(node)
                for node in root.iter(qn('w:rFonts')):
                    node.attrib.clear()
                    for key in ('ascii', 'hAnsi', 'cs'):
                        node.set(qn('w:' + key), 'Arial')
                    node.set(qn('w:eastAsia'), '微软雅黑')
                for node in root.iter():
                    if etree.QName(node).localname == 'inline' and etree.QName(node).namespace == (
                            'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'):
                        for edge in ('distT', 'distB', 'distL', 'distR'):
                            node.set(edge, '0')
                    if 'typeface' in node.attrib:
                        node.set('typeface', '微软雅黑' if etree.QName(node).localname == 'ea' else 'Arial')
                    if node.tag == qn('w:sym') and qn('w:font') in node.attrib:
                        node.set(qn('w:font'), 'Arial')
                    if etree.QName(node).localname == 'mathFont':
                        node.set(node.tag.replace('mathFont', 'val'), 'Arial')
                data = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
            package.writestr(item, data)


def build_template(design, path):
    doc = Document()
    # Override bundled table padding as well as direct cell padding; renderers
    # differ in how they inherit the default table style for inline pictures.
    for margin in doc.styles['Normal Table']._element.iter(qn('w:tblCellMar')):
        for edge in margin:
            edge.set(qn('w:w'), '0')
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Mm(18)
    normal = doc.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(design.size)
    # Use a 1.15-em baseline in points: Noto's taller fallback metrics and Word's
    # default CJK document grid otherwise expand nominal 1.15 spacing in LO.
    normal.paragraph_format.line_spacing = Pt(design.size * 1.15)
    normal.paragraph_format.space_after = Pt(0)
    snap = OxmlElement('w:snapToGrid')
    snap.set(qn('w:val'), '0')
    normal._element.get_or_add_pPr().append(snap)
    normal._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '微软雅黑')
    if design.id.endswith('sidebar'):
        control(doc, 'if name or contacts or extra_lines or sections')
        grid = table(doc, (60, 114))
        left, right = grid.rows[0].cells
        shade(left._tc.get_or_add_tcPr(), 'F3F5F7')
        cell_margins(left, top=3, left=4, bottom=3, right=4)
        cell_margins(right, left=6)
        remove_initial(left)
        remove_initial(right)
        header(left, design, align=WD_ALIGN_PARAGRAPH.LEFT, name_size=18, stacked=True)
        sections(left, design, 52, " if section.kind in ['skills', 'awards']")
        sections(right, design, 108, " if section.kind not in ['skills', 'awards']")
        for cell in (left, right):
            line(cell, size=1).paragraph_format.line_spacing = Pt(1)
        control(doc, 'endif')
        # No cantSplit: a single row can continue onto subsequent pages.
    elif design.id.endswith('photo'):
        grid = table(doc, (149, 25))
        left, photo = grid.rows[0].cells
        remove_initial(left)
        header(left, design, align=WD_ALIGN_PARAGRAPH.LEFT, stacked=True)
        line(left, size=1).paragraph_format.line_spacing = Pt(1)
        photo.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = photo.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.left_indent = Mm(0)
        p.paragraph_format.right_indent = Mm(0)
        p.paragraph_format.first_line_indent = Mm(0)
        p.paragraph_format.line_spacing = 1
        font(p.add_run("{% if has_photo %}{{ photo }}{% endif %}"), size=1)
        height = OxmlElement('w:trHeight')
        height.set(qn('w:val'), str(round(35 * 1440 / 25.4)))
        height.set(qn('w:hRule'), 'atLeast')
        grid.rows[0]._tr.get_or_add_trPr().append(height)
        borders = OxmlElement('w:tcBorders')
        for edge in ('top', 'left', 'bottom', 'right'):
            node = OxmlElement('w:' + edge)
            for key, value in {'val': 'single', 'sz': '4', 'color': '999999'}.items():
                node.set(qn('w:' + key), value)
            borders.append(node)
        photo._tc.get_or_add_tcPr().insert_element_before(
            borders, 'w:shd', 'w:noWrap', 'w:tcMar', 'w:textDirection', 'w:tcFitText', 'w:vAlign')
        sections(doc, design, 174)
    elif design.id.endswith('accent'):
        # Hide the decorative block too when the entire header is empty.
        control(doc, 'if name or contacts or extra_lines')
        grid = table(doc, (174,))
        cell = grid.cell(0, 0)
        remove_initial(cell)
        shade(cell._tc.get_or_add_tcPr(), design.color)
        cell_margins(cell, top=3, bottom=3, left=4, right=4)
        header(cell, design, align=WD_ALIGN_PARAGRAPH.LEFT, color='FFFFFF')
        control(doc, 'endif')
        sections(doc, design, 174)
    else:
        header(doc, design, align=WD_ALIGN_PARAGRAPH.LEFT if design.id.endswith('academic')
               else WD_ALIGN_PARAGRAPH.CENTER, name_size=20 if design.language == 'en' else 22,
               academic=design.id.endswith('academic'))
        sections(doc, design, 174)
    doc.core_properties.title = design.name
    doc.core_properties.author = '研路 AI'
    doc.core_properties.subject = '原创虚构示例 / Original fictional sample'
    doc.save(path)
    normalize_docx(path)


def build_photo(path):
    image = Image.new('RGB', (300, 400), '#F2F2F2')
    draw = ImageDraw.Draw(image)
    draw.ellipse((91, 61, 209, 193), fill='#A5A5A5')
    draw.rounded_rectangle((123, 167, 177, 235), radius=17, fill='#A5A5A5')
    draw.ellipse((34, 211, 266, 473), fill='#A5A5A5')
    image.save(path)


def fontconfig(work, font_dir):
    cache = work / 'font-cache'
    cache.mkdir()
    config = work / 'fonts.conf'
    config.write_text('<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
                      '<fontconfig><dir>' + escape(str(font_dir)) + '</dir><cachedir>' +
                      escape(str(cache)) + '</cachedir>' + ''.join(
                          '<alias binding="strong"><family>' + family + '</family><prefer>'
                          '<family>Noto Sans CJK SC</family></prefer></alias>'
                          for family in ('微软雅黑', 'Arial')) + '</fontconfig>\n', encoding='utf-8')
    return config


def convert_pdf(source, work, config, soffice, timeout):
    output = work / source.parent.name
    output.mkdir()
    env = dict(os.environ, FONTCONFIG_FILE=str(config))
    process = subprocess.Popen([soffice, '-env:UserInstallation=' + (output / 'profile').as_uri(),
                                '--headless', '--convert-to', 'pdf', '--outdir', str(output), str(source)],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        # soffice's launcher can have children. Reap the entire group we started,
        # including on Ctrl-C, before the temporary profile directory is removed.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    pdf = output / (source.stem + '.pdf')
    if process.returncode or not pdf.is_file():
        raise RuntimeError(f'LibreOffice failed for {source}: {stdout}\n{stderr}')
    return pdf


def preview_images(pdf_path, output):
    for old in output.glob('preview-*.png'):
        old.unlink()
    with pdfium.PdfDocument(pdf_path) as pdf:
        pages = len(pdf)
        if not 1 <= pages <= 7:
            raise ValueError(f'Sample must have 1–7 pages, got {pages}: {output}')
        for i in range(pages):
            page = pdf[i]
            bitmap = page.render(scale=1240 / page.get_width())
            image = bitmap.to_pil().convert('RGB')
            # Pdfium rounds the pixel width up; normalize the public image size.
            image = image.resize((1240, round(image.height * 1240 / image.width)), Image.Resampling.LANCZOS)
            image.save(output / f'preview-{i + 1}.png')
            if i == 0:
                image.resize((480, round(image.height * 480 / 1240)), Image.Resampling.LANCZOS).save(output / 'thumbnail.png')
            bitmap.close()
            page.close()
    return pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', nargs='+', choices=[design.id for design in DESIGNS],
                        help='Rebuild selected designs; the default rebuilds all six.')
    parser.add_argument('--timeout', type=int, default=120,
                        help='Seconds allowed per offline LibreOffice build (default: 120).')
    parser.add_argument('--font-dir', type=Path, default=Path(os.environ.get(
        'BAOYAN_TEMPLATE_FONT_DIR', '/volume/pt-dev/users/yxiang03/tools/browser-cache/fonts')))
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error('--timeout must be positive')
    soffice = os.environ.get('BAOYAN_SOFFICE') or shutil.which('soffice')
    if not soffice:
        parser.error('Set BAOYAN_SOFFICE to LibreOffice soffice.')
    if not args.font_dir.is_dir():
        parser.error('Set --font-dir to the installed Noto Sans CJK SC font directory.')
    temp = os.environ.get('TMPDIR')
    if not temp or not Path(temp).is_dir():
        parser.error('Set TMPDIR to an existing directory on the mounted work volume.')
    build_photo(TEMPLATES / '_samples/photo.png')
    with tempfile.TemporaryDirectory(prefix='word-build-', dir=temp) as scratch:
        work = Path(scratch)
        config = fontconfig(work, args.font_dir.resolve())
        for design in DESIGNS:
            if args.only and design.id not in args.only:
                continue
            output = TEMPLATES / design.id
            output.mkdir(exist_ok=True)
            build_template(design, output / 'template.docx')
            content = ResumeContent.model_validate_json((TEMPLATES / '_samples' / f'resume-{design.language}.json').read_text())
            doc = DocxTemplate(output / 'template.docx')
            context = resume_context(content, design.language)
            if '带照片' in design.tags:
                context.update(has_photo=True, photo=InlineImage(doc, str(TEMPLATES / '_samples/photo.png'), width=Mm(25), height=Mm(35)))
            doc.render(context, autoescape=True)
            doc.save(output / 'sample.docx')
            normalize_docx(output / 'sample.docx')
            pdf = convert_pdf(output / 'sample.docx', work, config, soffice, args.timeout)
            pages = preview_images(pdf, output)
            meta = dict(id=design.id, kind='resume_docx', name=design.name, language=design.language,
                        tags=list(design.tags), photo='带照片' in design.tags, order=design.order,
                        pages=pages, license=dict(name='原创', source='', file=''))
            (output / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'{design.id}: {pages} page(s)', flush=True)


if __name__ == '__main__':
    main()
