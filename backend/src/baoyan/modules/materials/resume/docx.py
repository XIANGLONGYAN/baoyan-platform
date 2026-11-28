"""Editable Word versions of the two templates (python-docx). Approximates the PDF: same sizes, colours,
rules and columns, built from tab stops and hanging indents so the text stays editable and reflows in
Word. Fonts are not embedded; 微软雅黑 is named because Office and WPS ship it."""
from io import BytesIO

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .model import ROW_KINDS, ResumeContent, contact_items, dates, is_empty, pair_text, section_title

FONT = '微软雅黑'
INK, GREEN = '111111', '1B6A4F'
# Element order inside w:rPr / w:pPr after the elements we add (OOXML schema sequence).
AFTER_SPACING = ('w:w', 'w:kern', 'w:position', 'w:sz', 'w:szCs', 'w:highlight', 'w:u', 'w:effect', 'w:bdr', 'w:shd',
                 'w:fitText', 'w:vertAlign', 'w:rtl', 'w:cs', 'w:em', 'w:lang', 'w:eastAsianLayout')
AFTER_BORDER = ('w:shd', 'w:tabs', 'w:suppressAutoHyphens', 'w:kinsoku', 'w:wordWrap', 'w:overflowPunct', 'w:topLinePunct',
                'w:autoSpaceDE', 'w:autoSpaceDN', 'w:bidi', 'w:adjustRightInd', 'w:snapToGrid', 'w:spacing', 'w:ind',
                'w:contextualSpacing', 'w:mirrorIndents', 'w:suppressOverlap', 'w:jc', 'w:textDirection',
                'w:textAlignment', 'w:textboxTightWrap', 'w:outlineLvl', 'w:divId', 'w:cnfStyle', 'w:rPr', 'w:sectPr')


class Writer:
    def __init__(self, margins):
        self.document = Document()
        section = self.document.sections[0]
        section.page_width, section.page_height = Mm(210), Mm(297)
        section.top_margin, section.right_margin, section.bottom_margin, section.left_margin = [Mm(v) for v in margins]
        self.width = Mm(210 - margins[1] - margins[3])
        style = self.document.styles['Normal']
        style.font.name, style.font.size = FONT, Pt(10)
        style.font.color.rgb = RGBColor.from_string(INK)
        style.element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
        style.paragraph_format.space_before = style.paragraph_format.space_after = Pt(0)

    def paragraph(self, leading=16.5, before=0, align=None, indent=0, hanging=0, tabs=(), keep=False, container=None):
        paragraph = (container or self.document).add_paragraph()
        fmt = paragraph.paragraph_format
        fmt.line_spacing_rule, fmt.line_spacing = WD_LINE_SPACING.EXACTLY, Pt(leading)
        fmt.space_before, fmt.space_after, fmt.keep_with_next = Pt(before), Pt(0), keep
        fmt.left_indent, fmt.first_line_indent = Pt(indent), Pt(-hanging) if hanging else None
        if align:
            paragraph.alignment = align
        for position, alignment in tabs:
            fmt.tab_stops.add_tab_stop(position, alignment)
        return paragraph

    @staticmethod
    def run(paragraph, text, size=10, bold=False, color=INK, spacing=0):
        run = paragraph.add_run(text)
        run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, RGBColor.from_string(color)
        run.font.name = FONT
        run._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), FONT)
        if spacing:
            element = OxmlElement('w:spacing')
            element.set(qn('w:val'), str(round(spacing * 20)))
            run._element.get_or_add_rPr().insert_element_before(element, *AFTER_SPACING)
        return run

    @staticmethod
    def rule(paragraph, side, size_pt, color, space=1):
        borders = OxmlElement('w:pBdr')
        line = OxmlElement(f'w:{side}')
        for key, value in (('val', 'single'), ('sz', str(round(size_pt * 8))), ('space', str(space)), ('color', color)):
            line.set(qn(f'w:{key}'), value)
        borders.append(line)
        paragraph._p.get_or_add_pPr().insert_element_before(borders, *AFTER_BORDER)

    def save(self, title, reviewed):
        self.document.core_properties.title = title
        self.document.core_properties.comments = '本人已核对' if reviewed else 'AI辅助或手工草稿，尚待本人核对'
        output = BytesIO()
        self.document.save(output)
        return output.getvalue()


def _entry_text(entry):
    return '　'.join(v for v in (entry.title, entry.subtitle) if v)


def _classic(content: ResumeContent, w: Writer):
    right = [(w.width, WD_TAB_ALIGNMENT.RIGHT)]
    b = content.basics
    if b.name:
        w.run(w.paragraph(28, align=WD_ALIGN_PARAGRAPH.CENTER), b.name, 22, True, spacing=6.6)
    if items := contact_items(b):
        paragraph = w.paragraph(14, 4, WD_ALIGN_PARAGRAPH.CENTER)
        for index, item in enumerate(items):
            if index:
                w.run(paragraph, '  |  ', 9.5, color='888888')
            w.run(paragraph, item, 9.5, color='222222')
    for line in (v for v in b.extra_lines if v):
        w.run(w.paragraph(14, align=WD_ALIGN_PARAGRAPH.CENTER), line, 9.5, color='222222')
    for number, section in enumerate(content.sections):
        heading = w.paragraph(18.75, 16 if number == 0 else 15, keep=True)
        w.run(heading, section_title(section), 11, True, spacing=0.88)
        w.rule(heading, 'bottom', 0.75, INK, 3)
        for index, entry in enumerate(e for e in section.entries if not is_empty(e)):
            first = (6 + (8 if index and section.kind not in ROW_KINDS else 2.5 if index else 0))
            when = dates(entry)
            if section.kind in ROW_KINDS:
                paragraph = w.paragraph(before=first, indent=11, hanging=11, tabs=[(Pt(11), WD_TAB_ALIGNMENT.LEFT)] + right)
                w.run(paragraph, '•\t', 7)
                w.run(paragraph, _entry_text(entry))
                if when:
                    w.run(paragraph, '\t' + when, 9.5)
                lines = [entry.meta] + [pair_text(p) for p in entry.pairs]
                for text in (t for t in lines if t):
                    w.run(w.paragraph(before=1, indent=11), text)
                for text in (t for t in entry.bullets if t):
                    paragraph = w.paragraph(before=1.5, indent=22, hanging=11, tabs=[(Pt(22), WD_TAB_ALIGNMENT.LEFT)])
                    w.run(paragraph, '•\t', 7)
                    w.run(paragraph, text)
                continue
            parts = []
            if entry.title or entry.subtitle or when:
                paragraph = w.paragraph(before=first, tabs=right, keep=True)
                if entry.title:
                    w.run(paragraph, entry.title, bold=True)
                if entry.subtitle:
                    w.run(paragraph, ('　' if entry.title else '') + entry.subtitle, color='222222')
                if when:
                    w.run(paragraph, '\t' + when, 9.5)
                parts.append(paragraph)
            lines = [entry.meta] if entry.meta else []
            if section.kind != 'skills':
                lines += [pair_text(p) for p in entry.pairs if p.label or p.value]
            for text in lines:
                parts.append(w.paragraph(before=1 if parts else first, keep=True))
                w.run(parts[-1], text)
            if section.kind == 'skills':
                for p in entry.pairs:
                    if p.label or p.value:
                        parts.append(w.paragraph(before=2.5 if parts else first, indent=54, hanging=54,
                                                 tabs=[(Pt(54), WD_TAB_ALIGNMENT.LEFT)], keep=True))
                        w.run(parts[-1], p.label, bold=True)
                        w.run(parts[-1], '\t' + p.value)
            for text in (t for t in entry.bullets if t):
                parts.append(w.paragraph(before=1.5 if parts else first, indent=11, hanging=11,
                                         tabs=[(Pt(11), WD_TAB_ALIGNMENT.LEFT)], keep=True))
                w.run(parts[-1], '•\t', 7)
                w.run(parts[-1], text)
            if parts:
                parts[-1].paragraph_format.keep_with_next = False


def _modern(content: ResumeContent, w: Writer):
    column = Mm(30)
    b = content.basics
    extra, contact = [v for v in b.extra_lines if v], contact_items(b)
    if b.name or extra or contact:
        _modern_header(b, extra, contact, w)
    for section in content.sections:
        _modern_section(section, column, w)


def _modern_header(b, extra, contact, w: Writer):
    table = w.document.add_table(rows=1, cols=2)
    table.autofit = False
    left, right = table.rows[0].cells
    left.width, right.width = w.width - Mm(62), Mm(62)
    table.columns[0].width, table.columns[1].width = w.width - Mm(62), Mm(62)
    left.paragraphs[0].paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    left.paragraphs[0].paragraph_format.line_spacing = Pt(34)
    w.run(left.paragraphs[0], b.name, 28, True, spacing=1.68)
    for line in extra:
        w.run(w.paragraph(15, 3, container=left), line, 10.5, color='444444')
    right.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
    first = True
    for item in contact:
        paragraph = right.paragraphs[0] if first else w.paragraph(15, container=right)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        paragraph.paragraph_format.line_spacing_rule, paragraph.paragraph_format.line_spacing = WD_LINE_SPACING.EXACTLY, Pt(15)
        w.run(paragraph, item, 9.5, color='222222')
        first = False
    borders = OxmlElement('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        line = OxmlElement(f'w:{side}')
        line.set(qn('w:val'), 'single' if side == 'bottom' else 'nil')
        if side == 'bottom':
            line.set(qn('w:sz'), '8'), line.set(qn('w:space'), '0'), line.set(qn('w:color'), INK)
        borders.append(line)
    table._tbl.tblPr.insert_element_before(borders, 'w:shd', 'w:tblLayout', 'w:tblCellMar', 'w:tblLook',
                                           'w:tblCaption', 'w:tblDescription')
    for cell in (left, right):
        # 12pt below the header text before the rule, no side padding (mockup padding-bottom: 12pt).
        margins = OxmlElement('w:tcMar')
        for side, value in (('left', 0), ('bottom', 240), ('right', 0)):
            element = OxmlElement(f'w:{side}')
            element.set(qn('w:w'), str(value)), element.set(qn('w:type'), 'dxa')
            margins.append(element)
        cell._tc.get_or_add_tcPr().insert_element_before(margins, 'w:textDirection', 'w:tcFitText', 'w:vAlign', 'w:hideMark')


def _modern_section(section, column, w: Writer):
    heading = w.paragraph(15, 15, keep=True)
    w.run(heading, section_title(section), 10.5, True, GREEN, spacing=0.84)
    w.rule(heading, 'bottom', 0.5, 'BDBDBD', 2)
    rows = section.kind in ROW_KINDS or section.kind == 'skills'
    for index, entry in enumerate(e for e in section.entries if not is_empty(e)):
        first = 6 + ((3 if rows else 8) if index else 0)
        tabs = [(column, WD_TAB_ALIGNMENT.LEFT)]
        parts = []
        if section.kind in ROW_KINDS:
            paragraph = w.paragraph(before=first, indent=column.pt, hanging=column.pt, tabs=tabs, keep=True)
            w.run(paragraph, dates(entry), 9, color='555555')
            w.run(paragraph, '\t' + _entry_text(entry))
            parts.append(paragraph)
            for text in [entry.meta] + [pair_text(p) for p in entry.pairs]:
                if text:
                    parts.append(w.paragraph(indent=column.pt, keep=True))
                    w.run(parts[-1], text)
        else:
            if entry.title or entry.subtitle or dates(entry):
                paragraph = w.paragraph(before=first, indent=column.pt, hanging=column.pt, tabs=tabs, keep=True)
                w.run(paragraph, dates(entry), 9, color='555555')
                w.run(paragraph, '\t')
                if entry.title:
                    w.run(paragraph, entry.title, 10.5, True)
                if entry.subtitle:
                    w.run(paragraph, ('　' if entry.title else '') + entry.subtitle, color='444444')
                parts.append(paragraph)
            if entry.meta:
                parts.append(w.paragraph(before=0 if parts else first, indent=column.pt, keep=True))
                w.run(parts[-1], entry.meta, color='222222')
            for p in (q for q in entry.pairs if q.label or q.value):
                if section.kind == 'skills':
                    parts.append(w.paragraph(before=3 if parts else first, indent=column.pt, hanging=column.pt,
                                             tabs=tabs, keep=True))
                    w.run(parts[-1], p.label, 9.5, color='444444')
                    w.run(parts[-1], '\t' + p.value)
                else:
                    parts.append(w.paragraph(before=0 if parts else first, indent=column.pt, keep=True))
                    w.run(parts[-1], pair_text(p))
        for text in (t for t in entry.bullets if t):
            parts.append(w.paragraph(before=1.5 if parts else first, indent=column.pt + 10, hanging=10,
                                     tabs=[(Pt(column.pt + 10), WD_TAB_ALIGNMENT.LEFT)], keep=True))
            w.run(parts[-1], '•\t', 7, color='777777')
            w.run(parts[-1], text)
        if parts:
            parts[-1].paragraph_format.keep_with_next = False


def resume_docx(content: ResumeContent, template: str, *, title='', reviewed=False):
    writer = Writer((17, 19, 15, 19) if template == 'classic' else (17, 17, 15, 17))
    (_classic if template == 'classic' else _modern)(content, writer)
    if not writer.document.paragraphs and not writer.document.tables:
        writer.paragraph()  # empty content: one empty paragraph, like a new Word document
    return writer.save(title or content.basics.name or '简历', reviewed)
