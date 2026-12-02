"""One layout in points for PDF, PNG preview, and editable PPTX text boxes.

Wrapping and line positions are computed once. Neither exporter delegates line wrapping or
font shrinking to the document viewer; overfull content is rejected instead of being clipped.
"""
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from threading import Lock

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from ..resume.layout import BOLD, REGULAR, Style, break_lines, ensure_fonts
from ..resume.templates import page_image
from .model import PptContent, Slide, TEMPLATES

WIDTH, HEIGHT = 960, 540
RENDER_LOCK = Lock()
INK, MUTED, LINE, GREEN = '#151b18', '#5b6561', '#dce1de', '#1b6a4f'


@dataclass(frozen=True)
class Text:
    text: str
    x: float
    top: float
    size: float
    bold: bool = False
    color: str = INK


@dataclass(frozen=True)
class Rect:
    x: float
    top: float
    width: float
    height: float
    color: str


def wrapped(text, size, width, bold=False):
    return [''.join(atom.text for atom in line) for line in
            break_lines([(text, Style(BOLD if bold else REGULAR, size))], width)] if text else []


def block(text, x, top, width, size, bold=False, color=INK):
    return [Text(line, x, top + i * size * 1.45, size, bold, color)
            for i, line in enumerate(wrapped(text, size, width, bold))]


def scene(slide: Slide, template: str, index: int, count: int):
    if template not in TEMPLATES:
        raise ValueError('TEMPLATE_NOT_FOUND')
    ensure_fonts()
    modern = template == 'ppt-modern'
    rects = [Rect(0, 0, WIDTH, HEIGHT, '#ffffff')]
    rects += ([Rect(0, 0, 12, HEIGHT, GREEN), Rect(56, 66, 44, 4, GREEN)] if modern
              else [Rect(56, 54, 848, 1.3, INK)])
    cover = slide.layout in ('cover', 'section', 'closing')
    title_top, title_size = (122, 38) if cover else (78, 29)
    title = block(slide.title, 56, title_top, 848, title_size, True)
    if len(title) > 2:
        title_size = 26 if cover else 22
        title = block(slide.title, 56, title_top, 848, title_size, True)
    if len(title) > 3:
        raise ValueError('PPT_LAYOUT_OVERFLOW')
    bottom = title[-1].top + title_size * 1.45 if title else title_top + title_size
    start = max(204 if cover else 156, bottom + 24)
    texts = title
    # Largest readable size that fits. Every bullet retains its complete text.
    for size in (24, 22, 20, 18, 16, 14):
        bullets, top = [], start
        for value in slide.bullets:
            lines = block(value, 80, top, 824, size)
            if not lines:
                continue
            bullets.append(Text('•', 56, top, size, color=GREEN if modern else INK))
            bullets.extend(lines)
            top += len(lines) * size * 1.45 + size * .55
        if top <= 476:
            texts += bullets
            break
    else:
        raise ValueError('PPT_LAYOUT_OVERFLOW')
    rects.append(Rect(56, 494, 848, .6, LINE))
    texts.append(Text(f'{index} / {count}', 846, 503, 10, color=MUTED))
    return rects, texts


def validate_layout(content, template):
    if template not in TEMPLATES:
        from ..templates.engine import native
        native(content, template)
        return
    for index, slide in enumerate(content.slides, 1):
        scene(slide, template, index, len(content.slides))


def render_pdf(content: PptContent, template: str, title='PPT', strict=False):
    glyphs = ensure_fonts()
    missing = sorted({ch for s in content.slides for value in [s.title, *s.bullets]
                      for ch in value if not ch.isspace() and ord(ch) not in glyphs})
    if strict and missing:
        raise ValueError('PDF_GLYPH_UNSUPPORTED')
    output = BytesIO()
    # ReportLab font subsetting has shared state; serialize it like the resume renderer.
    with RENDER_LOCK:
        canvas = Canvas(output, pagesize=(WIDTH, HEIGHT), pageCompression=1)
        canvas.setTitle(title)
        canvas.setAuthor('研路 AI')
        for index, slide in enumerate(content.slides, 1):
            rects, texts = scene(slide, template, index, len(content.slides))
            for rect in rects:
                canvas.setFillColor(HexColor(rect.color))
                canvas.rect(rect.x, HEIGHT - rect.top - rect.height, rect.width, rect.height, stroke=0, fill=1)
            for line in texts:
                canvas.setFillColor(HexColor(line.color))
                canvas.setFont(BOLD if line.bold else REGULAR, line.size)
                text = ''.join('□' if ch in missing else ch for ch in line.text)
                canvas.drawString(line.x, HEIGHT - line.top - line.size * 1.16, text)
            canvas.showPage()
        canvas.save()
    return output.getvalue(), len(content.slides), missing


def render_pptx(content: PptContent, template: str, title='PPT'):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Pt
    from pptx.oxml.xmlchemy import OxmlElement
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Pt(WIDTH), Pt(HEIGHT)
    presentation.core_properties.title = title
    for index, item in enumerate(content.slides, 1):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        rects, texts = scene(item, template, index, len(content.slides))
        for rect in rects:
            shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(rect.x), Pt(rect.top), Pt(rect.width), Pt(rect.height))
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(rect.color[1:])
            shape.line.fill.background()
        for line in texts:
            shape = slide.shapes.add_textbox(Pt(line.x), Pt(line.top), Pt(WIDTH - line.x - 30), Pt(line.size * 1.6))
            frame = shape.text_frame
            frame.word_wrap = False
            frame.margin_left = frame.margin_top = frame.margin_right = frame.margin_bottom = 0
            paragraph = frame.paragraphs[0]
            paragraph.space_before = paragraph.space_after = Pt(0)
            paragraph.line_spacing = 1.0
            run = paragraph.add_run()
            run.text = line.text
            run.font.name = 'Noto Sans SC'
            run.font.size, run.font.bold = Pt(line.size), line.bold
            run.font.color.rgb = RGBColor.from_string(line.color[1:])
            east_asian = OxmlElement('a:ea')
            east_asian.set('typeface', 'Noto Sans SC')
            run._r.get_or_add_rPr().append(east_asian)
        slide.notes_slide.notes_text_frame.text = item.notes
    output = BytesIO()
    presentation.save(output)
    return output.getvalue()


def sample():
    return PptContent(slides=[Slide(id='example-cover', layout='cover', title='【示例】科研与成长',
                                   bullets=['新闻传播学 · 林知远', '从问题出发，整理研究与实践'], notes='【示例】大家好，我是林知远。'),
                              Slide(id='example-research', title='【示例】研究与实践',
                                    bullets=['围绕公共议题传播，梳理文献与研究问题',
                                             '参与访谈提纲设计，整理转录与编码',
                                             '在课题组交流发现，明确后续研究方向'], notes='【示例】这一页介绍我的研究与实践。')])


@lru_cache(maxsize=2)
def template_preview(template):
    return page_image(render_pdf(sample(), template, title='【示例】PPT模板')[0], 1, 1280)[0]
