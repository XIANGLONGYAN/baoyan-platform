"""File templates preserve their native structure; PDF is a LibreOffice derivative."""
from copy import deepcopy
from io import BytesIO
import hashlib
import json

from .registry import get

LAYOUTS = ('cover', 'agenda', 'section', 'bullets', 'two_column', 'timeline', 'closing')
REQUIRED = (('title', 'subtitle'), ('title', 'body'), ('title',), ('title', 'body'),
            ('title', 'left', 'right'), ('title', 'body'), ('title', 'subtitle'))


def owner_photo(store, owner):
    from ..forms.service import photo_candidates
    candidates = photo_candidates(store, owner)
    if not candidates:
        return None
    record = store.file(owner, candidates[0].id)
    path = store.root / 'files' / str(candidates[0].id)
    if record is None or not path.is_file() or path.is_symlink():
        return None
    return path.read_bytes()


def word(content, entry, photo=None):
    from docxtpl import DocxTemplate, InlineImage
    from docx.shared import Mm
    from .context import resume_context
    document = DocxTemplate(str(entry.file('template.docx')))
    context = resume_context(content, entry.meta.language)
    if entry.meta.photo and photo:
        context.update(photo=InlineImage(document, BytesIO(photo), width=Mm(25)), has_photo=True)
    document.render(context, autoescape=True)
    # docxtpl leaves inline-picture spacing unset; LibreOffice reads that as 9pt and pushes the photo out of its frame.
    inline = '{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}inline'
    for node in document.docx.element.body.iter(inline):
        for edge in ('distT', 'distB', 'distL', 'distR'):
            node.set(edge, '0')
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def fill_text(shape, values, title=False):
    """Retain the sample's first paragraph and run properties for every new paragraph."""
    from pptx.util import Pt
    from pptx.enum.text import MSO_AUTO_SIZE
    from ..resume.layout import BOLD, REGULAR, Style, break_lines, ensure_fonts
    frame = shape.text_frame
    first = frame.paragraphs[0]
    paragraph_properties = deepcopy(first._p.pPr)
    run_properties = deepcopy(first.runs[0]._r.rPr) if first.runs else None
    default = (first.runs[0].font.size if first.runs else None) or first.font.size
    start = max(20 if title else 14, default.pt if default else 32 if title else 24)
    width = (shape.width - frame.margin_left - frame.margin_right) / 12700
    height = (shape.height - frame.margin_top - frame.margin_bottom) / 12700
    ensure_fonts()
    font = BOLD if (first.runs and first.runs[0].font.bold) or first.font.bold else REGULAR
    values = values or ['']
    for size in range(int(start), (20 if title else 14) - 1, -1):
        needed = 0
        spacing = first.line_spacing
        leading = spacing.pt if hasattr(spacing, 'pt') else size * (spacing if spacing else 1.2)
        # Explicit spacing in the sample remains authoritative; never underestimate the font height.
        leading = max(leading, size * 1.2)
        before = first.space_before.pt if first.space_before else 0
        after = first.space_after.pt if first.space_after else 0
        indent = paragraph_properties.get('marL', '0') if paragraph_properties is not None else '0'
        usable = width - max(0, int(indent) / 12700)
        for value in values:
            lines = break_lines([(value, Style(font, size))], max(1, usable))
            needed += max(1, len(lines)) * leading + before + after
        if width > 0 and needed <= height:
            break
    else:
        raise ValueError('PPT_LAYOUT_OVERFLOW')
    frame.clear()
    frame.word_wrap = True
    # PowerPoint/LibreOffice must not silently shrink below our computed minimum
    # or grow a template box after the complete text has passed the fit check.
    frame.auto_size = MSO_AUTO_SIZE.NONE
    for number, value in enumerate(values):
        paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
        if paragraph_properties is not None:
            existing = paragraph._p.pPr
            if existing is not None:
                paragraph._p.remove(existing)
            paragraph._p.insert(0, deepcopy(paragraph_properties))
        run = paragraph.add_run()
        run.text = value
        if run_properties is not None:
            run._r.insert(0, deepcopy(run_properties))
        run.font.size = Pt(size)


def ppt(content, entry):
    from pptx import Presentation
    presentation = Presentation(str(entry.file('template.pptx')))
    samples = list(presentation.slides)
    if len(samples) != 7:
        raise ValueError('PPT_TEMPLATE_INVALID')
    for sample, names in zip(samples, REQUIRED):
        if not set(names).issubset({s.name for s in sample.shapes if s.has_text_frame}):
            raise ValueError('PPT_TEMPLATE_INVALID')
    sections = 0
    for item in content.slides:
        # The big chapter number counts section slides only: the first section is 01 wherever it falls.
        sections += item.layout == 'section'
        source = samples[LAYOUTS.index(item.layout)]
        slide = presentation.slides.add_slide(source.slide_layout)
        for shape in list(slide.shapes):
            slide.shapes._spTree.remove(shape.element)
        mapping = {}
        for relation in source.part.rels.values():
            if relation.reltype.endswith(('/notesSlide', '/slideLayout')):
                continue
            mapping[relation.rId] = slide.part.relate_to(relation.target_ref if relation.is_external else relation.target_part,
                                                       relation.reltype, relation.is_external)
        if source._element.cSld.bg is not None:
            slide._element.cSld.insert(0, deepcopy(source._element.cSld.bg))
        for shape in source.shapes:
            element = deepcopy(shape.element)
            for node in element.iter():
                for attribute, value in list(node.attrib.items()):
                    if attribute.startswith('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}') and value in mapping:
                        node.set(attribute, mapping[value])
            slide.shapes._spTree.insert_element_before(element, 'p:extLst')
        split = (len(item.bullets) + 1) // 2
        values = {'title': [item.title], 'subtitle': item.bullets, 'body': item.bullets,
                  'left': item.bullets[:split], 'right': item.bullets[split:], 'number': [f'{max(sections, 1):02d}']}
        for shape in slide.shapes:
            if shape.has_text_frame and shape.name in values:
                fill_text(shape, values[shape.name], title=shape.name == 'title')
        slide.notes_slide.notes_text_frame.text = item.notes
    for identifier in list(presentation.slides._sldIdLst)[:7]:
        presentation.part.drop_rel(identifier.rId)
        presentation.slides._sldIdLst.remove(identifier)
    output = BytesIO()
    presentation.save(output)
    return output.getvalue()


def native(content, template, photo=None):
    entry = get(template)
    return word(content, entry, photo) if entry.meta.kind == 'resume_docx' else ppt(content, entry)


def render_pdf(content, template, data_root, photo=None):
    from ..office import pdf_cache
    from pypdf import PdfReader
    entry = get(template)
    extension = 'docx' if entry.meta.kind == 'resume_docx' else 'pptx'
    key = json.dumps([template, content.model_dump(mode='json')], ensure_ascii=False, sort_keys=True).encode()
    key += hashlib.sha256(entry.file('template.' + extension).read_bytes()).digest()
    key += hashlib.sha256(photo or b'').digest()
    # Filling is cheap and deterministic; conversion and cache lookup are serialized together.
    result = pdf_cache(native(content, template, photo), extension, key, data_root)
    return result, len(PdfReader(BytesIO(result)).pages), []


def export_record(store, owner, record, format):
    from ..documents import MIME, export_document
    entry = get(record.template) if record.template not in (None, 'classic', 'modern', 'ppt-classic', 'ppt-modern') else None
    if entry is None or format not in ('pdf', 'docx', 'pptx'):
        return export_document(record, format)
    extension = 'docx' if entry.meta.kind == 'resume_docx' else 'pptx'
    if format not in ('pdf', extension):
        raise ValueError('TEMPLATE_EXPORT_FORMAT')
    content = record.content if extension == 'docx' else record.ppt_content
    photo = owner_photo(store, owner) if entry.meta.photo else None
    result = render_pdf(content, record.template, store.root, photo)[0] if format == 'pdf' else native(content, record.template, photo)
    return result, MIME[format]
