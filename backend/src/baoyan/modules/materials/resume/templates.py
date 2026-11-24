"""经典学术 and 现代简约 PDF templates. Sizes copy the approved CSS mockups 1:1 (pt, mm)."""
from io import BytesIO
import re
from threading import Lock

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate
from reportlab.platypus.flowables import Flowable

from .layout import (BOLD, REGULAR, Block, Dot, SectionTitle, Side, Stack, Style, atoms, baseline, break_lines,
                     draw_line, ensure_fonts, line_width)
from .model import ROW_KINDS, ResumeContent, contact_items, dates, is_empty, pair_text, section_title

TEMPLATES = {'classic': '经典学术', 'modern': '现代简约'}
MAX_PAGES = 12
REPLACEMENT = '□'
RENDER_LOCK = Lock()
INK = '#111111'
BASE = Style(REGULAR, 10, INK)


class Contact(Flowable):
    """Classic contact line: items separated by thin grey bars, wrapped between items, centred."""
    SEPARATOR, BAR = 18.6, 0.6

    def __init__(self, items, style, leading, space_before=0):
        super().__init__()
        self.items, self.style, self.leading, self.spaceBefore = items, style, leading, space_before

    def wrap(self, available_width, available_height):
        self.width, self.lines, current = available_width, [], []
        for item in self.items:
            pieces = break_lines([(item, self.style)], available_width)
            for piece in pieces[:-1]:
                if current:
                    self.lines.append(current)
                self.lines.append([piece])
                current = []
            piece = pieces[-1] if pieces else []
            width = sum(line_width(p) for p in current) + self.SEPARATOR * len(current) + line_width(piece)
            if current and (len(pieces) > 1 or width > available_width):
                self.lines.append(current)
                current = []
            current.append(piece)
        if current:
            self.lines.append(current)
        self.height = len(self.lines) * self.leading
        return self.width, self.height

    def draw(self):
        offset = baseline(self.leading, self.style.size)
        for number, pieces in enumerate(self.lines):
            total = sum(line_width(p) for p in pieces) + self.SEPARATOR * (len(pieces) - 1)
            x, y = (self.width - total) / 2, self.height - number * self.leading - offset
            for index, piece in enumerate(pieces):
                if index:
                    self.canv.setFillColor(HexColor('#888888'))
                    self.canv.rect(x + (self.SEPARATOR - self.BAR) / 2, y - 0.5, self.BAR, 8, stroke=0, fill=1)
                    x += self.SEPARATOR
                draw_line(self.canv, piece, x, y)
                x += line_width(piece)


SCORE = re.compile(r'(\d+(?:\.\d+)?)(?=\s*/\s*\d)')


def _meta_runs(text):
    """Modern meta line: the value of each "value / max" pair in bold 10.5pt; U+3000 becomes a 14pt gap."""
    plain, strong, runs = Style(REGULAR, 10, '#222222'), Style(BOLD, 10.5, '#222222'), []
    for index, part in enumerate(text.split('\u3000')):
        if index:
            runs.append(('', 14))
        position = 0
        for match in SCORE.finditer(part):
            runs += [(part[position:match.start()], plain), (match.group(1), strong)]
            position = match.end()
        runs.append((part[position:], plain))
    return [run for run in runs if run[0] or not isinstance(run[1], Style)]


def _row_text(entry):
    return '　'.join(v for v in (entry.title, entry.subtitle) if v)


def _head_runs(entry, title_style, role_style, gap):
    runs = [(entry.title, title_style)] if entry.title else []
    if entry.subtitle:
        runs += [('', gap)] if runs else []
        runs.append((entry.subtitle, role_style))
    return runs


def _classic(content: ResumeContent, width):
    role, date = Style(REGULAR, 10, '#222222'), Style(REGULAR, 9.5, INK)
    dot = Dot(2.5, 7.15, 2.6, INK)
    b = content.basics
    head = [Block([(b.name, Style(BOLD, 22, INK, space=6.6))], size=22, leading=28, align='center')] if b.name else []
    contact = Style(REGULAR, 9.5, '#222222')
    if items := contact_items(b):
        head.append(Contact(items, contact, 14, space_before=4))
    head += [Block([(line, contact)], size=9.5, leading=14, align='center', space_before=0 if index else 4)
             for index, line in enumerate(v for v in b.extra_lines if v)]
    story = [Stack([(0, width, head)])] if head else []
    for number, section in enumerate(content.sections):
        story.append(SectionTitle(section_title(section), Style(BOLD, 11, INK, space=0.88), leading=15, rule='below',
                                  rule_width=0.75, rule_color=INK, padding=3, space_before=16 if number == 0 else 15,
                                  space_after=6))
        entries = [e for e in section.entries if not is_empty(e)]
        column = max([54] + [min(140, line_width(atoms([(p.label, Style(BOLD))])) + 10) for e in entries for p in e.pairs])
        for index, entry in enumerate(entries):
            parts = []

            def add(block, after, first=8 if index else 0):
                # CSS margins: `after` when following a part of the same entry, else the gap between entries.
                block.spaceBefore = after if parts else first
                parts.append(block)
            right = Side(((dates(entry), date),), 9.5) if dates(entry) else None
            pairs = [p for p in entry.pairs if p.label or p.value]
            if section.kind in ROW_KINDS:
                add(Block([(_row_text(entry), BASE)], indent=11, dot=dot, right=right), 0, 2.5 if index else 0)
                for text in [entry.meta] + [pair_text(p) for p in pairs]:
                    if text:
                        add(Block([(text, BASE)], indent=11), 1)
                for number, text in enumerate(t for t in entry.bullets if t):
                    add(Block([(text, BASE)], indent=22, dot=Dot(13.5, 7.15, 2.6, INK)), 1.5 if number else 2)
            else:
                runs = _head_runs(entry, Style(BOLD, 10, INK), role, 9)
                if runs or right:
                    add(Block(runs, right=right), 0)
                lines = [entry.meta] if entry.meta else []
                if section.kind != 'skills':
                    lines += [pair_text(p) for p in pairs]
                for number, text in enumerate(lines):
                    add(Block([(text, BASE)]), 1 if number else 0)
                if section.kind == 'skills':
                    for number, p in enumerate(pairs):
                        add(Block([(p.value, BASE)], indent=column,
                                  left=Side(((p.label, Style(BOLD, 10, INK)),), 10, width=column, gap=6)),
                            2.5 if number else (1 if lines else 0))
                for number, text in enumerate(t for t in entry.bullets if t):
                    add(Block([(text, BASE)], indent=11, dot=dot), 1.5 if number else 2)
            for part in parts[:-1]:
                part.keepWithNext = True
            story += parts
    return story


def _modern(content: ResumeContent, width):
    when = 30 * mm
    date, grey = Style(REGULAR, 9, '#555555'), Style(REGULAR, 10, '#444444')
    dot = Dot(when + 1.5, 7.15, 2.4, '#777777')
    b = content.basics
    left = [Block([(b.name, Style(BOLD, 28, INK, space=1.68))], size=28, leading=34)] if b.name else []
    left += [Block([(line, Style(REGULAR, 10.5, '#444444'))], size=10.5, leading=15, space_before=0 if index else 3)
             for index, line in enumerate(v for v in b.extra_lines if v)]
    contact = Style(REGULAR, 9.5, '#222222')
    items = contact_items(b)
    right_width = min(max([line_width(atoms([(item, contact)])) + 1 for item in items], default=0), width / 2)
    right = [Block([(item, contact)], size=9.5, leading=15, align='right') for item in items]
    columns = [(0, width - right_width - 20 if right else width, left)] + ([(width - right_width, right_width, right)] if right else [])
    story = [Stack(columns, padding_bottom=12, rule=(1, INK))] if (left or right) else []
    for section in content.sections:
        story.append(SectionTitle(section_title(section), Style(BOLD, 10.5, '#1b6a4f', space=0.84), leading=15,
                                  rule='after', rule_width=0.5, rule_color='#bdbdbd', gap=10, space_before=15,
                                  space_after=6))
        entries = [e for e in section.entries if not is_empty(e)]
        rows = section.kind in ROW_KINDS or section.kind == 'skills'
        for index, entry in enumerate(entries):
            parts = []

            def add(block, after, first=(3 if rows else 8) if index else 0):
                block.spaceBefore = after if parts else first
                parts.append(block)
            side = Side(((dates(entry), date),), 9, width=when, gap=6) if dates(entry) else None
            pairs = [p for p in entry.pairs if p.label or p.value]
            if section.kind in ROW_KINDS:
                add(Block([(_row_text(entry), BASE)], indent=when, left=side), 0)
                for text in [entry.meta] + [pair_text(p) for p in pairs]:
                    if text:
                        add(Block([(text, BASE)], indent=when), 0)
            else:
                runs = _head_runs(entry, Style(BOLD, 10.5, INK), grey, 8)
                if runs or side:
                    add(Block(runs, indent=when, left=side), 0)
                if entry.meta:
                    add(Block(_meta_runs(entry.meta), indent=when), 0)
                if section.kind == 'skills':
                    label = Style(REGULAR, 9.5, '#444444')
                    for number, p in enumerate(pairs):
                        add(Block([(p.value, BASE)], indent=when, left=Side(((p.label, label),), 9.5, width=when, gap=6)),
                            3 if number else 0)
                else:
                    for p in pairs:
                        add(Block([(pair_text(p), BASE)], indent=when), 0)
            for text in entry.bullets:
                if text:
                    add(Block([(text, BASE)], indent=when + 10, dot=dot), 1.5)
            for part in parts[:-1]:
                part.keepWithNext = True
            story += parts
    return story


def strings(content: ResumeContent):
    b = content.basics
    yield from (b.name, b.phone, b.email, b.intent, *b.extra_lines)
    for section in content.sections:
        yield section.title
        for e in section.entries:
            yield from (e.title, e.subtitle, e.meta, e.start, e.end, *e.bullets)
            for p in e.pairs:
                yield from (p.label, p.value)


def missing_glyphs(content: ResumeContent):
    charset = ensure_fonts()
    return sorted({c for text in strings(content) for c in text if not c.isspace() and ord(c) not in charset})


def _replace(value, missing):
    if isinstance(value, str):
        return ''.join(REPLACEMENT if c in missing else c for c in value)
    if isinstance(value, list):
        return [_replace(v, missing) for v in value]
    if isinstance(value, dict):
        return {k: _replace(v, missing) for k, v in value.items()}
    return value


def render_pdf(content: ResumeContent, template: str, *, title='', strict=False):
    """Returns (pdf bytes, page count, missing glyphs). Content longer than a page flows on; never shrinks.

    strict (exports): characters outside the bundled font raise PDF_GLYPH_UNSUPPORTED.
    Otherwise (live preview) they are drawn as □ and listed, so typing never breaks the preview.
    """
    missing = missing_glyphs(content)
    if missing:
        if strict:
            raise ValueError('PDF_GLYPH_UNSUPPORTED')
        content = ResumeContent.model_validate(_replace(content.model_dump(), set(missing)))
    top, side, bottom = (17 * mm, 19 * mm, 15 * mm) if template == 'classic' else (17 * mm, 17 * mm, 15 * mm)
    width = A4[0] - 2 * side
    story = (_classic if template == 'classic' else _modern)(content, width)
    output = BytesIO()
    with RENDER_LOCK:
        document = BaseDocTemplate(output, pagesize=A4, leftMargin=side, rightMargin=side, topMargin=top,
                                   bottomMargin=bottom, title=title or content.basics.name or '简历', author='研路 AI',
                                   invariant=1)
        document.addPageTemplates([PageTemplate('page', [Frame(side, bottom, width, A4[1] - top - bottom, id='body',
                                                               leftPadding=0, rightPadding=0, topPadding=0,
                                                               bottomPadding=0)])])
        document.build(story)
        pages = document.page
    if pages > MAX_PAGES:
        raise ValueError('RESUME_TOO_MANY_PAGES')
    return output.getvalue(), pages, missing


def page_image(pdf: bytes, page: int, width: int = 1240):
    """PNG of one page at `width` pixels (the mockup PNGs are 1240 px wide)."""
    import pypdfium2 as pdfium
    from ...reading.images import PDF_LOCK
    with PDF_LOCK:
        document = pdfium.PdfDocument(pdf)
        try:
            current = document[page - 1]
            try:
                bitmap = current.render(scale=width / current.get_width())
                try:
                    image = bitmap.to_pil().convert('RGB')
                finally:
                    bitmap.close()
            finally:
                current.close()
        finally:
            document.close()
    output = BytesIO()
    image.save(output, format='PNG', compress_level=6)
    return output.getvalue(), image.width, image.height
