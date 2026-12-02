"""Bounded native document reading and editable exports; no source scripts run."""
from io import BytesIO
from pathlib import Path
from pathlib import PurePosixPath
import re
from threading import Lock
import zipfile
from xml.sax.saxutils import escape

MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 45000
FONT_LOCK = Lock()
MIME = {'pdf': 'application/pdf', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation', 'txt': 'text/plain', 'md': 'text/markdown', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp', 'gif': 'image/gif'}


def filename(value):
    return re.sub(r'[\x00-\x1f\x7f]', '', str(value or '').replace('\\', '/').rsplit('/', 1)[-1])[:160] or '材料'


def read_document(name, content):
    extension = PurePosixPath(name).suffix.lower().lstrip('.')
    if extension not in MIME or not content or len(content) > MAX_UPLOAD:
        raise ValueError('FILE_FORMAT_OR_SIZE')
    if extension in ('docx', 'pptx'):
        with zipfile.ZipFile(BytesIO(content)) as archive:
            infos = archive.infolist()
            if len(infos) > 2000 or sum(v.file_size for v in infos) > 40 * 1024 * 1024:
                raise ValueError('FILE_TOO_COMPLEX')
            expected = 'word/document.xml' if extension == 'docx' else 'ppt/presentation.xml'
            if expected not in archive.namelist() or any(v.flag_bits & 1 for v in infos):
                raise ValueError('INVALID_DOCUMENT')
    if extension in ('png','jpg','jpeg','webp','gif'):
        from ..reading.images import image_info, IMAGE_MIME
        detected,_,_=image_info(content)
        return IMAGE_MIME[detected], '', '原图已保存，图片文字尚未识别；可选择图文读取。'
    if extension == 'pdf':
        from pypdf import PdfReader
        if not content.startswith(b'%PDF-'):
            raise ValueError('INVALID_DOCUMENT')
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or len(reader.pages) > 80:
            raise ValueError('ENCRYPTED_OR_LONG_PDF')
        text = '\n'.join((page.extract_text() or '') for page in reader.pages)
    elif extension == 'docx':
        from docx import Document
        document = Document(BytesIO(content))
        text = '\n'.join([p.text for p in document.paragraphs] +
                         [' | '.join(cell.text for cell in row.cells) for table in document.tables for row in table.rows])
    elif extension == 'pptx':
        from pptx import Presentation
        presentation = Presentation(BytesIO(content))
        if len(presentation.slides) > 100:
            raise ValueError('FILE_TOO_COMPLEX')
        text = '\n'.join(shape.text for slide in presentation.slides for shape in slide.shapes if shape.has_text_frame)
    else:
        text = content.decode('utf-8-sig')
    warning = None
    if not text.strip():
        warning = '未读取到文字，可能为扫描件或图片；原文件已保存，尚未执行OCR。'
    elif len(text) > MAX_TEXT:
        warning = '提取文字超过45000字，当前仅保留前45000字；原文件完整保存。'
    return MIME[extension], text[:MAX_TEXT], warning


def plain(line):
    return re.sub(r'^[#>]+\s*', '', line).replace('**', '').replace('`', '')


def export_document(record, kind, *, store=None, owner=None):
    if getattr(record, "template", None) not in (None, "classic", "modern", "ppt-classic", "ppt-modern") and kind in ("pdf", "docx", "pptx"):
        from .templates.engine import export_record
        if store is None or owner is None:
            raise ValueError("TEMPLATE_EXPORT_REQUIRES_OWNER")
        return export_record(store, owner, record, kind)
    if record.kind == 'application_form':
        # A form must export its original filled binary through forms.service.export, never be re-typeset.
        raise ValueError('FORM_EXPORT_REQUIRES_FILE')
    if getattr(record, 'ppt_content', None) is not None and kind in ('pdf', 'pptx'):
        from .ppt.render import render_pdf, render_pptx
        data = (render_pdf(record.ppt_content, record.template, title=record.title, strict=True)[0]
                if kind == 'pdf' else render_pptx(record.ppt_content, record.template, title=record.title))
        return data, MIME[kind]
    if getattr(record, 'content', None) is not None and kind in ('pdf', 'docx'):
        # Structured resumes export in their template; text formats keep using the derived body.
        if kind == 'docx':
            from .resume.docx import resume_docx
            return resume_docx(record.content, record.template or 'classic', title=record.title, reviewed=record.reviewed), MIME['docx']
        from .resume.templates import render_pdf
        return render_pdf(record.content, record.template or 'classic', title=record.title, strict=True)[0], MIME['pdf']
    title, body = record.title, record.body
    if kind in ('md', 'txt'):
        value = f'# {title}\n\n{body}\n' if kind == 'md' else title + '\n\n' + '\n'.join(plain(v) for v in body.splitlines())
        return value.encode('utf-8'), MIME[kind]
    output = BytesIO()
    if kind == 'docx':
        from docx import Document
        from docx.shared import Pt, Cm
        from docx.oxml.ns import qn
        document = Document()
        section = document.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.top_margin = section.bottom_margin = Cm(1.8)
        style = document.styles['Normal']
        style.font.name, style.font.size = 'Calibri', Pt(11)
        style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
        document.add_heading(title, 0)
        for line in body.splitlines():
            if line.startswith('#'):
                document.add_heading(plain(line), min(len(line) - len(line.lstrip('#')), 3))
            elif line.startswith(('- ', '* ')):
                document.add_paragraph(plain(line[2:]), style='List Bullet')
            else:
                document.add_paragraph(plain(line))
        document.core_properties.title = title
        document.core_properties.comments = '本人已核对' if record.reviewed else 'AI辅助或手工草稿，尚待本人核对'
        document.save(output)
    elif kind == 'pdf':
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.pagesizes import A4
        with FONT_LOCK:
            if 'YanluMaterialSans' not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont('YanluMaterialSans', str(Path(__file__).with_name('fonts') / 'YanluMaterialSans-Regular.ttf')))
        font = pdfmetrics.getFont('YanluMaterialSans')
        if any(not character.isspace() and ord(character) not in font.face.charWidths for character in title + body):
            raise ValueError('PDF_GLYPH_UNSUPPORTED')
        style = ParagraphStyle('Material', fontName='YanluMaterialSans', fontSize=10.5, leading=16, wordWrap='CJK', spaceAfter=5)
        heading = ParagraphStyle('MaterialTitle', parent=style, fontSize=18, leading=26, spaceAfter=14)
        story = [Paragraph(escape(title), heading)]
        for line in body.splitlines():
            story.append(Paragraph(escape(plain(line)), style) if line else Spacer(1, 7))
        SimpleDocTemplate(output, pagesize=A4, title=title, author='研路 AI',
                          leftMargin=48, rightMargin=48, topMargin=44, bottomMargin=44).build(story)
        return output.getvalue(), MIME['pdf']
    elif kind == 'pptx':
        from pptx import Presentation
        from pptx.util import Inches, Pt
        presentation = Presentation()
        presentation.slide_width, presentation.slide_height = Inches(13.333), Inches(7.5)
        slide = presentation.slides.add_slide(presentation.slide_layouts[0])
        slide.shapes.title.text = title
        slide.placeholders[1].text = '申请材料 · 请按目标项目要求核对内容'
        text = '\n'.join(plain(line) for line in body.splitlines())
        for index, start in enumerate(range(0, len(text), 380), 1):
            slide = presentation.slides.add_slide(presentation.slide_layouts[1])
            slide.shapes.title.text = f'{title}（{index}）'
            frame = slide.placeholders[1].text_frame
            frame.clear()
            frame.word_wrap = True
            for number, line in enumerate(text[start:start + 380].splitlines()):
                paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
                paragraph.text = line
                paragraph.font.size = Pt(18)
        presentation.save(output)
    else:
        raise ValueError('UNKNOWN_EXPORT_FORMAT')
    return output.getvalue(), MIME[kind]
