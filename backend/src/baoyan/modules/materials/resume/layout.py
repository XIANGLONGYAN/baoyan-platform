"""CJK-aware line layout on the ReportLab canvas with CSS line-box baselines.

The templates were designed in CSS. ReportLab's Paragraph collapses U+3000, lets ， ； ： start a
line and puts the first baseline at the font size, so text is laid out here instead: atoms (one wide
character, one Latin word, a space or a fixed gap) are packed greedily, then punctuation rules move
characters to the next line the way a browser does. Platypus still does the page flow.

Glyph advances snap to whole CSS pixels (0.75 pt), as in the Chromium that drew the approved mockups;
the text is then set slightly tighter or looser than the raw font metrics, and line breaks match.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
import math
from pathlib import Path
import unicodedata

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus.flowables import Flowable

from ..documents import FONT_LOCK

REGULAR, BOLD = 'YanluMaterialSans', 'YanluMaterialSans-Bold'
FONT_DIR = Path(__file__).resolve().parent.parent / 'fonts'
ASCENT, DESCENT = 1.16, 0.288  # hhea metrics of both bundled weights, in em
NO_START = set('，。、；：？！）》」』】〕〉］｝〗〙”’…‥・·％‰℃°—～ー々,.;:?!)]}%')
NO_END = set('（《「『【〔〈［｛〖〘“‘([{')
# Adjacent fullwidth punctuation shares one blank half (CSS text-spacing-trim, measured in the mockup
# Chromium): a closing mark before a closing/middle mark loses its right half, an opening mark after any
# punctuation loses its left half.
OPEN = set('（《「『【〔〈［｛〖〘“‘')
CLOSE = set('）》」』】〕〉］｝〗〙”’、。，．：；！？')
MIDDLE = set('·・')
PULL_BACK = set('【')  # a line-start 【 sheds its built-in left space (mockup `.ex { margin-left: -.5em }`)
FUZZ = 0.01
PX = 0.75  # one CSS pixel in pt


def snap(value):
    return math.floor(value / PX + 0.5) * PX


def ensure_fonts():
    """Register both weights once per process; returns the covered code points."""
    with FONT_LOCK:
        names = pdfmetrics.getRegisteredFontNames()
        for name, file in ((REGULAR, 'YanluMaterialSans-Regular.ttf'), (BOLD, 'YanluMaterialSans-Bold.ttf')):
            if name not in names:
                pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    return pdfmetrics.getFont(REGULAR).face.charWidths


@dataclass(frozen=True)
class Style:
    font: str = REGULAR
    size: float = 10
    color: str = '#111111'
    space: float = 0  # letter spacing, CSS letter-spacing / PDF Tc


@dataclass(frozen=True)
class Atom:
    text: str
    style: Style
    width: float
    kind: str  # char | word | space | gap
    trim: str = ''  # '' | 'left' | 'right': half of a fullwidth mark removed


def line_box(leading, sizes):
    """(height, baseline from top) of a CSS line box holding inline text of these font sizes.

    Chromium model, measured on the mockups: ascent and descent round to whole CSS pixels, the
    half-leading is floored to a whole pixel, and a larger inline font grows the line box.
    """
    total = leading / PX
    above = below = 0
    for size in sizes:
        pixels = size / PX
        ascent, descent = math.floor(ASCENT * pixels + 0.5), math.floor(DESCENT * pixels + 0.5)
        top = ascent + math.floor((total - ascent - descent) / 2)
        above, below = max(above, top), max(below, total - top)
    return (above + below) * PX, above * PX


def baseline(leading, size):
    return line_box(leading, (size,))[1]


@lru_cache(maxsize=65536)
def natural(ch, font, size):
    return pdfmetrics.stringWidth(ch, font, size)


def advance(ch, style):
    return snap(natural(ch, style.font, style.size)) + style.space


def measure(text, style):
    return sum(advance(ch, style) for ch in text)


def _wide(ch, style):
    return unicodedata.east_asian_width(ch) in 'WF' or pdfmetrics.stringWidth(ch, style.font, 1000) >= 900


def atoms(runs):
    """runs: (text, Style) pairs, or ('', width) for a fixed breakable gap."""
    result = []
    for text, style in runs:
        if not isinstance(style, Style):
            result.append(Atom('', Style(), float(style), 'gap'))
            continue
        word = ''
        for ch in text + '\0':
            if ch != '\0' and ch != ' ' and not _wide(ch, style):
                word += ch
                continue
            if word:
                result.append(Atom(word, style, measure(word, style), 'word'))
                word = ''
            if ch == ' ':
                if result and result[-1].kind == 'space' and result[-1].style == style:
                    continue
                result.append(Atom(' ', style, measure(' ', style), 'space'))
            elif ch != '\0':
                result.append(Atom(ch, style, measure(ch, style), 'char'))
    for index in range(len(result) - 1):
        first, second = result[index], result[index + 1]
        if first.kind != 'char' or second.kind != 'char':
            continue
        if first.text in CLOSE and second.text in CLOSE | MIDDLE and not first.trim:
            result[index] = replace(first, width=first.width - snap(first.style.size / 2), trim='right')
        elif second.text in OPEN and first.text in OPEN | CLOSE | MIDDLE:
            result[index + 1] = replace(second, width=second.width - snap(second.style.size / 2), trim='left')
    return result


def _blank(atom):
    return atom.kind in ('space', 'gap')


def _trim(line):
    while line and _blank(line[-1]):
        line = line[:-1]
    return line


def break_lines(runs, width):
    """Greedy fill; a closing mark never starts a line and an opening mark never ends one."""
    queue, lines, line, used = atoms(runs), [], [], 0.0
    index = 0
    while index < len(queue):
        atom = queue[index]
        if _blank(atom) and not line:
            index += 1
            continue
        if atom.kind == 'word' and atom.width > width + FUZZ and len(atom.text) > 1:
            queue[index:index + 1] = [Atom(c, atom.style, measure(c, atom.style), 'word') for c in atom.text]
            continue
        if not line or used + atom.width <= width + FUZZ:
            line.append(atom)
            used += atom.width
            index += 1
            continue
        if _blank(atom):
            lines.append(_trim(line))
            line, used, index = [], 0.0, index + 1
            continue
        carry = []
        while len([a for a in line if not _blank(a)]) > 1 and (carry or [atom])[0].text[0] in NO_START:
            moved = line.pop()
            if not _blank(moved):
                carry.insert(0, moved)
        while len([a for a in line if not _blank(a)]) > 1 and _trim(line)[-1].text[-1] in NO_END:
            line = _trim(line)
            carry.insert(0, line.pop())
        lines.append(_trim(line))
        line, used = carry, sum(a.width for a in carry)
    if _trim(line):
        lines.append(_trim(line))
    return lines


def line_width(line):
    return sum(a.width for a in line)


def draw_line(canvas, line, x, y):
    """Draw atoms at their snapped positions; runs with one uniform step become one text show."""
    if line and line[0].text[:1] in PULL_BACK:
        x -= snap(line[0].style.size / 2)
    glyphs = []  # (x, character, style)
    for atom in line:
        if atom.kind != 'gap':
            position = x - (snap(atom.style.size / 2) if atom.trim == 'left' else 0)
            for ch in atom.text:
                glyphs.append((position, ch, atom.style))
                position += advance(ch, atom.style)
        x += atom.width
    runs = []  # [start x, text, style, extra step per glyph or None]
    for position, ch, style in glyphs:
        if runs and runs[-1][2] == style:
            run = runs[-1]
            previous = run[0] + sum(natural(c, style.font, style.size) + style.space for c in run[1])
            step = position - previous - (run[3] or 0) * (len(run[1]) - 1)
            if run[3] is None and len(run[1]) == 1:
                run[3], run[1] = step, run[1] + ch
                continue
            if run[3] is not None and abs(step - run[3]) < 1e-6:
                run[1] += ch
                continue
        runs.append([position, ch, style, None])
    for start, text, style, step in runs:
        canvas.setFont(style.font, style.size)
        canvas.setFillColor(HexColor(style.color))
        canvas.drawString(start, y, text, charSpace=style.space + (step or 0))


@dataclass(frozen=True)
class Dot:
    left: float
    top: float
    size: float
    color: str


@dataclass(frozen=True)
class Side:
    """Text beside the main column: a left column (`width` > 0) or flush right on the first baseline."""
    runs: tuple
    size: float
    width: float = 0
    gap: float = 14


class Block(Flowable):
    """Lines of runs with one line-height; splits between lines across pages."""

    def __init__(self, runs, *, size=10, leading=16.5, indent=0, align='left', dot=None, left=None, right=None,
                 space_before=0, keep_with_next=False, lines=None):
        super().__init__()
        self.runs, self.size, self.leading, self.indent, self.align = list(runs), size, leading, indent, align
        self.dot, self.left, self.right = dot, left, right
        self.spaceBefore, self.keepWithNext = space_before, keep_with_next
        self._fixed = lines
        self.lines, self.side_lines, self.boxes, self.width, self.height = [], [], [], 0, 0

    def _text_width(self, available):
        width = available - self.indent
        if self.right:
            width -= line_width(atoms(self.right.runs)) + self.right.gap
        return max(width, 20)

    def wrap(self, available_width, available_height):
        self.width = available_width
        self.text_width = self._text_width(available_width)
        self.lines = self._fixed if self._fixed is not None else break_lines(self.runs, self.text_width)
        self.side_lines = break_lines(self.left.runs, self.left.width - self.left.gap) if self.left else []
        self.boxes = [line_box(self.leading, {self.size} | {a.style.size for a in line if a.kind != 'gap'})
                      for line in self.lines]
        if not self.boxes and (self.left or self.right):
            self.boxes = [line_box(self.leading, (self.size,))]
        side = len(self.side_lines) * line_box(self.leading, (self.left.size,))[0] if self.left else 0
        self.height = max(sum(height for height, _ in self.boxes), side)
        return self.width, self.height

    def split(self, available_width, available_height):
        self.wrap(available_width, available_height)
        count, used = 0, 0.0
        while count < len(self.boxes) and used + self.boxes[count][0] <= available_height + 1e-6:
            used += self.boxes[count][0]
            count += 1
        if count <= 0 or count >= len(self.lines) or len(self.side_lines) > 1:
            return []
        common = dict(size=self.size, leading=self.leading, indent=self.indent, align=self.align)
        head = Block([], **common, dot=self.dot, left=self.left, right=self.right, space_before=self.spaceBefore,
                     lines=self.lines[:count])
        tail = Block([], **common, keep_with_next=self.keepWithNext, lines=self.lines[count:])
        return [head, tail]

    def draw(self):
        canvas, top = self.canv, self.height
        first = self.boxes[0][1] if self.boxes else 0
        for line, (height, offset) in zip(self.lines, self.boxes):
            x = self.indent
            visible = line_width(line) - (line[-1].style.space if line else 0)
            if self.align == 'center':
                x += (self.text_width - visible) / 2
            elif self.align == 'right':
                x += self.text_width - visible
            draw_line(canvas, line, x, top - offset)
            top -= height
        if self.right:
            line = atoms(self.right.runs)
            draw_line(canvas, line, self.width - line_width(line), self.height - first)
        if self.left:
            height, offset = line_box(self.leading, (self.left.size,))
            for number, line in enumerate(self.side_lines):
                draw_line(canvas, line, 0, self.height - number * height - offset)
        if self.dot:
            radius = self.dot.size / 2
            canvas.setFillColor(HexColor(self.dot.color))
            canvas.circle(self.dot.left + radius, self.height - self.dot.top - radius, radius, stroke=0, fill=1)


class Stack(Flowable):
    """Blocks stacked in fixed boxes, for headers: [(x, width, [Block...], bottom_aligned)]."""

    def __init__(self, columns, *, padding_bottom=0, rule=None, space_before=0):
        super().__init__()
        self.columns, self.padding_bottom, self.rule, self.spaceBefore = columns, padding_bottom, rule, space_before

    def _column_height(self, blocks, width):
        total = 0
        for number, block in enumerate(blocks):
            total += block.wrap(width, 10 ** 6)[1] + (block.spaceBefore if number else 0)
        return total

    def wrap(self, available_width, available_height):
        self.width = available_width
        self.content = max((self._column_height(blocks, width) for _, width, blocks in self.columns), default=0)
        self.height = self.content + self.padding_bottom + (self.rule[0] if self.rule else 0)
        return self.width, self.height

    def draw(self):
        bottom = self.padding_bottom + (self.rule[0] if self.rule else 0)
        for x, width, blocks in self.columns:
            y = bottom + self._column_height(blocks, width)
            for number, block in enumerate(blocks):
                y -= block.height + (block.spaceBefore if number else 0)
                block.drawOn(self.canv, x, y)
        if self.rule:
            thickness, color = self.rule
            self.canv.setStrokeColor(HexColor(color))
            self.canv.setLineWidth(thickness)
            self.canv.line(0, thickness / 2, self.width, thickness / 2)


class SectionTitle(Flowable):
    """Letter-spaced section title; `rule='below'` (classic) or `'after'` (modern hairline to the right edge)."""

    def __init__(self, text, style, *, leading, rule, rule_width, rule_color, padding=0, gap=10,
                 space_before=0, space_after=0):
        super().__init__()
        self.text, self.style, self.leading, self.rule = text, style, leading, rule
        self.rule_width, self.rule_color, self.padding, self.gap = rule_width, rule_color, padding, gap
        self.spaceBefore, self.spaceAfter, self.keepWithNext = space_before, space_after, True

    def wrap(self, available_width, available_height):
        self.width = available_width
        self.lines = break_lines([(self.text, self.style)], available_width)
        self.height = len(self.lines) * self.leading + (self.padding + self.rule_width if self.rule == 'below' else 0)
        return self.width, self.height

    def draw(self):
        canvas, offset = self.canv, baseline(self.leading, self.style.size)
        for number, line in enumerate(self.lines):
            draw_line(canvas, line, 0, self.height - number * self.leading - offset)
        canvas.setStrokeColor(HexColor(self.rule_color))
        canvas.setLineWidth(self.rule_width)
        if self.rule == 'below':
            canvas.line(0, self.rule_width / 2, self.width, self.rule_width / 2)
        else:
            start = line_width(self.lines[-1]) + self.gap if self.lines else 0
            y = self.height - (len(self.lines) - 1) * self.leading - self.leading / 2
            if start < self.width:
                canvas.line(start, y, self.width, y)


def styled(style, **changes):
    return replace(style, **changes)
