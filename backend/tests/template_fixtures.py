"""Original disposable contract fixtures; never installed as production templates."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from docx import Document
from docx.shared import Mm
from pptx import Presentation
from pptx.util import Inches, Pt

from baoyan.modules.materials.templates.engine import LAYOUTS, REQUIRED


def make_templates(root, *, render_images=False):
    root = Path(root)
    for identifier, kind, name, tags, language in [
        ('resume-fixture-cn','resume_docx','中文测试简历',['单栏','带照片'],'zh'),
        ('resume-fixture-en','resume_docx','English CV',['单栏','英文'],'en'),
        ('ppt-fixture-blue','ppt','蓝色测试演示',['学术','彩色'],'zh'),
        ('latex-fixture-cv','resume_latex','排版测试简历',['单栏'],'zh')]:
        directory = root / identifier
        directory.mkdir(parents=True, exist_ok=True)
        meta = dict(id=identifier,kind=kind,name=name,language=language,tags=tags,photo='带照片' in tags,order=10,pages=7 if kind=='ppt' else 2,
                    license=dict(name='原创',source='',file='LICENSE' if kind=='resume_latex' else ''))
        (directory/'meta.json').write_text(json.dumps(meta,ensure_ascii=False))
        if kind=='resume_docx':
            document=Document();section=document.sections[0];section.page_width=Mm(210);section.page_height=Mm(297)
            section.left_margin=section.right_margin=Mm(18)
            document.add_paragraph('{{ name }}')
            document.add_paragraph('{% if has_photo %}{{ photo }}{% endif %}')
            document.add_paragraph('{%p for contact in contacts %}');document.add_paragraph('{{ contact }}');document.add_paragraph('{%p endfor %}')
            document.add_paragraph('{%p for section in sections %}');document.add_paragraph('{{ section.title }}')
            document.add_paragraph('{%p for entry in section.entries %}');document.add_paragraph('{{ entry.title }} {{ entry.subtitle }} {{ entry.dates }}')
            document.add_paragraph('{%p for bullet in entry.bullets %}');document.add_paragraph('{{ bullet }}');document.add_paragraph('{%p endfor %}')
            document.add_paragraph('{%p endfor %}');document.add_paragraph('{%p endfor %}')
            document.save(directory/'template.docx');document=Document();document.add_paragraph('【示例】可下载简历');document.save(directory/'sample.docx')
        elif kind=='ppt':
            presentation=Presentation();presentation.slide_width=Inches(13.333);presentation.slide_height=Inches(7.5)
            picture=BytesIO();Image.new('RGB',(20,20),'navy').save(picture,format='PNG');picture.seek(0)
            for layout, names in zip(LAYOUTS,REQUIRED):
                slide=presentation.slides.add_slide(presentation.slide_layouts[6])
                slide.shapes.add_picture(picture, Inches(12.5), Inches(.1), width=Inches(.3));picture.seek(0)
                for name in (*names,*(('number',) if layout=='section' else ())):
                    is_title=name=='title';left=7 if name=='right' else .6
                    top=.35 if is_title else 6.8 if name=='number' else 1.7
                    shape=slide.shapes.add_textbox(Inches(left),Inches(top),Inches(5.6 if name in ('left','right') else 12),Inches(.8 if is_title or name=='number' else 4.8))
                    shape.name=name;paragraph=shape.text_frame.paragraphs[0];paragraph.text='【示例】'+layout
                    paragraph.runs[0].font.size=Pt(28 if is_title else 22)
                    paragraph.runs[0].font.name='Microsoft YaHei'
                slide.notes_slide.notes_text_frame.text='【示例】讲稿'
            presentation.save(directory/'template.pptx')
        else:
            with ZipFile(directory/'latex.zip','w') as archive:
                archive.writestr('LICENSE','Original fixture, freely reusable.');archive.writestr('main.tex',r'\documentclass{article}\begin{document}Example\end{document}')
        for n in range(1,meta['pages']+1):
            Image.new('RGB',(1240,698 if kind=='ppt' else 1754),'white').save(directory/f'preview-{n}.png')
        Image.new('RGB',(480,270 if kind=='ppt' else 679),'white').save(directory/'thumbnail.png')
    if render_images:
        from baoyan.modules.materials.templates.registry import scan
        from baoyan.modules.materials.templates.engine import word,ppt
        from baoyan.modules.materials.resume.model import sample
        from baoyan.modules.materials.ppt.model import PptContent,Slide
        from baoyan.modules.materials.office import pdf_cache
        from baoyan.modules.materials.resume.templates import page_image
        for entry in scan(root).values():
            if entry.meta.kind=='resume_latex':continue
            content=sample() if entry.meta.kind=='resume_docx' else PptContent(slides=[Slide(layout=l,title='【示例】'+l,bullets=['资料整理','研究与实践']) for l in LAYOUTS])
            raw=word(content,entry) if entry.meta.kind=='resume_docx' else ppt(content,entry)
            extension='docx' if entry.meta.kind=='resume_docx' else 'pptx'
            pdf=pdf_cache(raw,extension,entry.meta.id.encode(),root/'conversion-data')
            (entry.directory/('sample.docx' if extension=='docx' else 'filled.pptx')).write_bytes(raw)
            (entry.directory/'sample.pdf').write_bytes(pdf)
            for n in range(1,entry.meta.pages+1):
                # Resume fixture's second preview repeats the first if it only has one page.
                from pypdf import PdfReader
                count=len(PdfReader(BytesIO(pdf)).pages)
                (entry.directory/f'preview-{n}.png').write_bytes(page_image(pdf,min(n,count),1240)[0])
            (entry.directory/'thumbnail.png').write_bytes(page_image(pdf,1,480)[0])
    return root
