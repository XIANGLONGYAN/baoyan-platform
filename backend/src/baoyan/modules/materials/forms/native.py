"""Only replace blank destinations: keep table XML, styles, merges and PDF widgets intact."""
from collections import defaultdict
from io import BytesIO
from pathlib import PurePosixPath
import re

from baoyan.model_api import ModelError
from ..documents import MAX_UPLOAD, read_document
from .schemas import FormContent, FormField, Position, PreviewCell, PreviewTable

LONG = re.compile(r'个人陈述|科研经历|研究经历|研究计划|获奖情况|奖励情况|自我介绍|自我评价|个人简介|学习经历|实践经历|主要经历|申请理由|personal\s+statement|research\s+experience', re.I)
PHOTO = re.compile(r'照片|证件照|相片|photo|portrait', re.I)
MANUAL = re.compile(r'签名|签字|签章|盖章|公章|signature|stamp|seal', re.I)
BLANK = re.compile(r'^[\s_＿.．…·—–\-□]*$')
INLINE = re.compile(r'([：:])([ \t]*[_＿]{2,}|[ \t]{2,})')


def field(identifier, label, position, *, placeholder=None, options=(), manual=False):
    limit = re.search(r'(\d{1,4})\s*(?:字|words?|字符)', label, re.I)
    maximum = min(6000, max(1, int(limit[1]))) if limit else 6000
    minimum = 0
    if interval := re.search(r'(\d{1,4})\s*[-—~～至到]\s*(\d{1,4})\s*(?:字|words?)', label, re.I):
        minimum, maximum = min(6000, int(interval[1])), min(6000, max(1, int(interval[2])))
    elif limit and re.search(r'不少于|至少|不低于|at\s+least', label, re.I):
        minimum, maximum = maximum, 6000
    return FormField(id=identifier, label=label.strip()[:500], position=position,
        kind='photo' if PHOTO.search(label) else 'long' if LONG.search(label) or maximum > 100 and limit else 'short',
        manual=manual or bool(MANUAL.search(label)), max_length=maximum, min_length=minimum,
        limit_unit='words' if re.search(r'words?', label, re.I) else 'characters', placeholder=placeholder, options=list(options))


def parse(name, raw, file_id):
    extension = PurePosixPath(name).suffix.lower().lstrip('.')
    if extension == 'doc':
        raise ModelError('FORM_DOC_UNSUPPORTED', 422)
    if extension not in ('docx', 'pdf'):
        raise ModelError('FORM_FORMAT_UNSUPPORTED', 422)
    if len(raw) > MAX_UPLOAD:
        raise ModelError('FILE_TOO_LARGE', 413)
    try:
        read_document(name, raw)  # zip expansion, encryption, page and size bounds
        fields, tables = parse_docx(raw) if extension == 'docx' else parse_pdf(raw)
        if not fields:
            raise ModelError('FORM_NO_FIELDS', 422)
        if len(fields) > 200 or sum(len(t.cells) for t in tables) > 3000:
            raise ModelError('FORM_TOO_COMPLEX', 422)
        return FormContent(template_file_id=file_id, format=extension, fields=fields, tables=tables)
    except ModelError:
        raise
    except Exception:
        raise ModelError('FORM_PARSE_FAILED', 422) from None


def grid(table):
    """Repeated XML cells identify horizontal and vertical merges, including gridSpan/vMerge."""
    rows = [list(row.cells) for row in table.rows]
    positions = defaultdict(list)
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            positions[cell._tc].append((r, c))
    return rows, positions


def parse_docx(raw):
    from docx import Document
    doc = Document(BytesIO(raw))
    if sum(len(t.rows) * len(t.columns) for t in doc.tables) > 3000 or len(doc.paragraphs) > 3000:
        raise ModelError('FORM_TOO_COMPLEX', 422)
    fields, previews = [], []
    for ti, table in enumerate(doc.tables):
        rows, positions = grid(table)
        preview = []
        for tc, coords in positions.items():
            r, c = coords[0]
            cell = rows[r][c]
            text = cell.text.strip()
            dest = None
            placeholder = None
            label = ''
            if BLANK.fullmatch(text):
                # Nearest visible label in this row, then the nearest preceding row in this column.
                left = next((rows[r][k] for k in range(c - 1, -1, -1) if rows[r][k]._tc != tc and not BLANK.fullmatch(rows[r][k].text.strip())), None)
                above = next((rows[k][c] for k in range(r - 1, -1, -1) if c < len(rows[k]) and rows[k][c]._tc != tc and not BLANK.fullmatch(rows[k][c].text.strip())), None)
                # An all-label row over a blank row is the common top/bottom layout.
                all_blank_row = all(BLANK.fullmatch(v.text.strip()) for v in rows[r])
                origin = above if all_blank_row and above is not None else left if left is not None else above
                label = origin.text.strip() if origin is not None else f'空白项目（表格{ti + 1}，行{r + 1}，列{c + 1}）'
            elif INLINE.search(text):
                match = INLINE.search(text)
                label, placeholder = text[:match.start() + 1], match[2]
            elif (PHOTO.fullmatch(text) or MANUAL.fullmatch(text)) and not (
                    c + 1 < len(rows[r]) and BLANK.fullmatch(rows[r][c + 1].text.strip())):
                label, placeholder = text, ''
            if label:
                dest = field(f't{ti}-r{r}-c{c}', label, Position(table=ti, row=r, column=c), placeholder=placeholder)
                fields.append(dest)
            preview.append(PreviewCell(text=text, row=r, column=c,
                rowspan=max(x[0] for x in coords) - r + 1, colspan=max(x[1] for x in coords) - c + 1,
                field_id=dest.id if dest else None))
        previews.append(PreviewTable(cells=preview, rows=len(rows), columns=max((len(row) for row in rows), default=0)))
        if sum(len(c.text) for t in previews for c in t.cells) > 100000:
            raise ModelError('FORM_TOO_COMPLEX', 422)
    for pi, p in enumerate(doc.paragraphs):
        if match := INLINE.search(p.text):
            fields.append(field(f'p{pi}', p.text[:match.start() + 1], Position(paragraph=pi), placeholder=match[2]))
    return fields, previews


def parse_pdf(raw):
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(raw))
    entries = reader.get_fields() or {}
    if not entries:
        raise ModelError('FORM_PDF_NO_FIELDS', 422)
    locations = {}
    for pi, page in enumerate(reader.pages):
        for ref in page.get('/Annots', []):
            obj = ref.get_object()
            name, _ = pdf_name(obj)
            if name:
                locations[name] = pi
    fields = []
    for index, (name, obj) in enumerate(entries.items()):
        # Container nodes are not destinations; their leaf widget fields follow in get_fields().
        kids = [x.get_object() for x in obj.get('/Kids', [])]
        if kids and any(k.get('/T') for k in kids):
            continue
        label = str(obj.get('/TU') or name)
        options = [str(v[0] if isinstance(v, list) else v) for v in obj.get('/Opt', [])]
        f = field(f'f{index}', label, Position(page=locations.get(name, 0), pdf_field=name), options=options,
                  manual=obj.get('/FT') == '/Sig' or bool(int(obj.get('/Ff', 0)) & 1))
        if obj.get('/FT') == '/Btn':
            states = [str(s) for s in obj.get('/_States_', [])]
            if int(obj.get('/Ff', 0)) & 65536 or not states:
                f.manual = True  # Push buttons are actions, never invoke them while filling a file.
            elif len(states) == 2 and '/Off' in states:
                f.pdf_states = {'选中': next(s for s in states if s != '/Off'), '不选': '/Off'}
            else:
                f.pdf_states = {s.lstrip('/') if s != '/Off' else '不选': s for s in states}
            f.options = list(f.pdf_states)
        if obj.get('/MaxLen'):
            f.max_length = min(f.max_length, max(1, int(obj['/MaxLen'])))
        if obj.get('/FT') == '/Tx' and int(obj.get('/Ff', 0)) & 4096 and f.kind != 'photo':
            f.kind = 'long'
        fields.append(f)
    return fields, []


def pdf_name(widget):
    parts, seen, node, target = [], set(), widget, widget
    while node:
        if id(node) in seen or len(seen) > 30:
            raise ModelError('FORM_TOO_COMPLEX', 422)
        seen.add(id(node))
        if node.get('/T'):
            if not parts: target = node
            parts.insert(0, str(node['/T']))
        parent = node.get('/Parent'); node = parent.get_object() if parent else None
    return '.'.join(parts), target


def replace_runs(paragraph, placeholder, value):
    """Replace a placeholder even when Word split it across runs, keeping every run's formatting."""
    text = paragraph.text
    offset = text.find(placeholder)
    if offset < 0:
        return False
    end, cursor, inserted = offset + len(placeholder), 0, False
    for run in paragraph.runs:
        old = run.text
        start, stop = max(0, offset - cursor), min(len(old), end - cursor)
        if start < stop:
            run.text = old[:start] + (value if not inserted else '') + old[stop:]
            inserted = True
        cursor += len(old)
    return inserted


def write_docx(raw, content, photo):
    from docx import Document
    from docx.shared import Inches
    doc = Document(BytesIO(raw))
    for f in content.fields:
        if f.manual:
            continue
        pos = f.position
        cell = doc.tables[pos.table].cell(pos.row, pos.column) if pos.table is not None else None
        paragraphs = cell.paragraphs if cell is not None else [doc.paragraphs[pos.paragraph]]
        if f.kind == 'photo':
            if photo and cell is not None:
                # Preserve the label and fit the image to the existing cell, with conservative height.
                width = min(1.2, cell.width.inches if cell.width else 1.0)
                height = 1.5
                row_height = doc.tables[pos.table].rows[pos.row].height
                if row_height and row_height.inches > .25:
                    height = max(.2, row_height.inches - .1)
                from PIL import Image
                with Image.open(BytesIO(photo)) as im:
                    ratio = im.width / im.height
                width = min(width, height * ratio)
                paragraphs[0].add_run().add_picture(BytesIO(photo), width=Inches(width))
            continue
        if not f.value:
            continue
        if f.placeholder:
            if not any(replace_runs(p, f.placeholder, f.value) for p in paragraphs):
                raise ModelError('FORM_TEMPLATE_CHANGED', 409)
        elif f.placeholder == '':
            paragraphs[0].add_run(' ' + f.value)
        else:
            # Blank cells can contain styled, empty/underscore runs. Reuse their first run.
            first = True
            for p in paragraphs:
                for run in p.runs:
                    run.text = f.value if first else ''
                    first = False
            if first:
                paragraphs[0].add_run(f.value)
    output = BytesIO(); doc.save(output)
    return output.getvalue()


def write_pdf(raw, content, photo):
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, TextStringObject
    writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
    values = {f.position.pdf_field: f.pdf_states.get(f.value, f.value) for f in content.fields if not f.manual and f.kind != 'photo'}
    buttons = {f.position.pdf_field for f in content.fields if f.pdf_states}
    native_values = {key: value for key, value in values.items() if key in buttons or all(ord(c) <= 255 for c in value)}
    for page in writer.pages:
        writer.update_page_form_field_values(page, native_values, auto_regenerate=False)
    # Western-only school PDFs have no glyphs for Chinese names. Supply an embedded normal
    # appearance only for those widgets; their original geometry, DA and editable value remain.
    for page in writer.pages:
        for ref in page.get('/Annots', []):
            obj = ref.get_object()
            name, target = pdf_name(obj)
            value = values.get(name, '')
            if name not in buttons and any(ord(c) > 255 for c in value):
                resources = writer._root_object['/AcroForm'].get('/DR', {})
                if hasattr(resources, 'get_object'): resources = resources.get_object()
                fonts = resources.get('/Font', {})
                if hasattr(fonts, 'get_object'): fonts = fonts.get_object()
                # CID fonts already provide native CJK appearances through pypdf.
                da = str(obj.get('/DA') or target.get('/DA') or writer._root_object['/AcroForm'].get('/DA', ''))
                font_name = re.search(r'(/\S+)\s+[\d.]+\s+Tf', da)
                font = fonts.get(font_name[1]) if font_name else None
                if font and font.get_object().get('/Subtype') == '/Type0':
                    writer.update_page_form_field_values(page, {name: value}, auto_regenerate=False)
                else:
                    target[NameObject('/V')] = TextStringObject(value)
                    unicode_appearance(writer, obj, value, da, int(target.get('/Ff', 0)))
    if photo:
        from PIL import Image
        with Image.open(BytesIO(photo)) as im:
            out = BytesIO(); im.convert('RGB').save(out, format='PDF')
        picture = PdfReader(out).pages[0]
        targets = {f.position.pdf_field for f in content.fields if f.kind == 'photo' and not f.manual}
        for page in writer.pages:
            for ref in page.get('/Annots', []):
                obj = ref.get_object()
                name, target = pdf_name(obj)
                if name not in targets: continue
                x1, y1, x2, y2 = map(float, obj['/Rect'])
                scale = min((x2 - x1) / float(picture.mediabox.width), (y2 - y1) / float(picture.mediabox.height))
                x = x1 + (x2 - x1 - float(picture.mediabox.width) * scale) / 2
                y = y1 + (y2 - y1 - float(picture.mediabox.height) * scale) / 2
                page.merge_transformed_page(picture, Transformation().scale(scale).translate(x, y))
                obj[NameObject('/V')] = TextStringObject('')
                # An old opaque text-field appearance must not cover the newly inserted photograph.
                empty = DecodedStreamObject(); empty.set_data(b'')
                empty.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
                    NameObject('/BBox'): ArrayObject([FloatObject(v) for v in (0, 0, x2 - x1, y2 - y1)])})
                obj[NameObject('/AP')] = DictionaryObject({NameObject('/N'): writer._add_object(empty)})
    output = BytesIO(); writer.write(output)
    return output.getvalue()


def unicode_appearance(writer, widget, text, da='', flags=0):
    from pathlib import Path
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas
    from ..documents import FONT_LOCK
    with FONT_LOCK:
        if 'YanluMaterialSans' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('YanluMaterialSans', str(Path(__file__).parents[1] / 'fonts/YanluMaterialSans-Regular.ttf')))
    font = pdfmetrics.getFont('YanluMaterialSans')
    if any(not c.isspace() and ord(c) not in font.face.charWidths for c in text):
        raise ModelError('PDF_GLYPH_UNSUPPORTED', 422)
    x1, y1, x2, y2 = map(float, widget['/Rect'])
    width, height = x2 - x1, y2 - y1
    if width <= 4 or height <= 4:
        raise ModelError('FORM_FIELD_OVERFLOW', 422)
    multiline = bool(flags & 4096) or '\n' in text
    size_match = re.search(r'([\d.]+)\s+Tf', da)
    preferred = float(size_match[1]) if size_match and float(size_match[1]) > 0 else 11
    lines = []
    for size in (min(preferred, 12), 10, 9, 8, 7, 6):
        lines = ['']
        for char in text:
            if char == '\n' or multiline and pdfmetrics.stringWidth(lines[-1] + char, 'YanluMaterialSans', size) > width - 4:
                lines.append('' if char == '\n' else char)
            else:
                lines[-1] += char
        if all(pdfmetrics.stringWidth(line, 'YanluMaterialSans', size) <= width - 4 for line in lines) and len(lines) * size * 1.2 <= height - 4:
            break
    else:
        raise ModelError('FORM_FIELD_OVERFLOW', 422)
    output = BytesIO(); canvas = Canvas(output, pagesize=(width, height))
    canvas.setFont('YanluMaterialSans', size)
    for index, line in enumerate(lines):
        canvas.drawString(2, height - 2 - size - index * size * 1.2, line)
    canvas.save()
    page = PdfReader(output).pages[0]
    appearance = DecodedStreamObject()
    appearance.set_data(page.get_contents().get_data())
    appearance.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
        NameObject('/FormType'): NumberObject(1), NameObject('/BBox'): ArrayObject([FloatObject(x) for x in (0, 0, width, height)]),
        NameObject('/Resources'): page['/Resources'].clone(writer)})
    widget[NameObject('/AP')] = DictionaryObject({NameObject('/N'): writer._add_object(appearance)})


def fill(raw, content, photo=None):
    try:
        return write_docx(raw, content, photo) if content.format == 'docx' else write_pdf(raw, content, photo)
    except ModelError:
        raise
    except Exception:
        raise ModelError('FORM_OUTPUT_FAILED', 422) from None
