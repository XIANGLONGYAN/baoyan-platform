"""Contract checks for the six shipped original Word templates (no A engine).

All content is synthetic. LibreOffice integration runs when BAOYAN_SOFFICE or a
system soffice is available, using a separate profile and mounted test directory.
"""
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from xml.sax.saxutils import escape
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Mm
from docxtpl import DocxTemplate, InlineImage
from lxml import etree
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
import pytest
from pypdf import PdfReader

from baoyan.modules.materials.resume.model import ResumeContent
from baoyan.modules.materials.templates.context import resume_context


TEMPLATES = Path(__file__).resolve().parents[1] / 'src/baoyan/modules/materials/templates'
EXPECTED = {
    'resume-cn-classic': ('中文单栏·经典', ['单栏'], 10),
    'resume-cn-photo': ('中文单栏·带照片', ['单栏', '带照片'], 20),
    'resume-cn-sidebar': ('中文双栏', ['双栏'], 30),
    'resume-cn-academic': ('中文学术型', ['单栏', '学术'], 40),
    'resume-cn-accent': ('中文简约彩条', ['单栏', '彩色', '简约'], 50),
    'resume-en-cv': ('英文 CV', ['单栏', '英文'], 60),
}
IDS = list(EXPECTED)
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


class License(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Literal['原创']
    source: Literal['']
    file: Literal['']


class Meta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^resume-[a-z0-9]+(?:-[a-z0-9]+){0,4}$')
    kind: Literal['resume_docx']
    name: str = Field(min_length=1, max_length=12)
    language: Literal['zh', 'en']
    tags: list[Literal['单栏', '双栏', '带照片', '学术', '英文', '简约', '彩色', '深色']]
    photo: bool
    order: int
    pages: int = Field(ge=1, le=7)
    license: License


def sample(language):
    return ResumeContent.model_validate_json((TEMPLATES / '_samples' / f'resume-{language}.json').read_text())


def language_for(template):
    return 'en' if template == 'resume-en-cv' else 'zh'


def render(template, content, *, photo=False):
    doc = DocxTemplate(TEMPLATES / template / 'template.docx')
    context = resume_context(content, language_for(template))
    if photo:
        context.update(has_photo=True, photo=InlineImage(doc, str(TEMPLATES / '_samples/photo.png'),
                                                       width=Mm(25), height=Mm(35)))
    doc.render(context, autoescape=True)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def xml_parts(data):
    with ZipFile(BytesIO(data)) as package:
        return {name: etree.fromstring(package.read(name))
                for name in package.namelist() if name.endswith('.xml')}


def text(data):
    return '\n'.join(xml_parts(data)['word/document.xml'].xpath('//w:t/text()', namespaces=NS))


def assert_rendered(data):
    parts = xml_parts(data)  # Also detects unescaped < or & and broken OOXML.
    for root in parts.values():
        value = etree.tostring(root, encoding='unicode')
        assert not any(marker in value for marker in ('{{', '{%', '}}', '%}'))
    # A w:tc must always contain a paragraph, even if an entire column is empty.
    for cell in parts['word/document.xml'].xpath('//w:tc', namespaces=NS):
        assert cell.find(qn('w:p')) is not None


def long_content(language):
    """Every kind is long; exercise a flowing sidebar and every entry field."""
    kinds = ('education', 'research', 'projects', 'publications', 'awards', 'skills', 'custom')
    sections = []
    for kind in kinds:
        entries = []
        for i in range(3):
            chinese = language == 'zh'
            entries.append(dict(
                id=f'{kind}{i}', title=f'合成跨页{kind}条目{i}' if chinese else f'Long {kind} entry {i}',
                subtitle='Synthetic research experience and reproducible evaluation',
                meta='Synthetic data and fictional university; no personal information.',
                start='Sep 2023', end='Jun 2027',
                pairs=[dict(label='Methods', value='Analysis and reproducible experiments. ' * 3),
                       dict(label='Tools', value='Python, SQL, Git and data visualization.')],
                bullets=[('合成跨页验证文字，用于检查段落能够自然延伸并保留全部内容。' * 4 if chinese else
                          'Test content with sufficient length to wrap across several lines. ' * 2)
                         + f'TAIL_{kind}_{i}_{n}' for n in range(3)]))
        sections.append(dict(id=f's_{kind}', kind=kind, entries=entries))
    return ResumeContent.model_validate(dict(basics=dict(name='Long Synthetic Resume'), sections=sections))


@pytest.mark.parametrize('template', IDS)
def test_word_metadata_assets_and_page_geometry(template):
    directory = TEMPLATES / template
    meta = Meta.model_validate_json((directory / 'meta.json').read_text())
    name, tags, order = EXPECTED[template]
    assert (meta.id, meta.name, meta.tags, meta.order) == (template, name, tags, order)
    assert meta.language == language_for(template)
    assert meta.photo == (template == 'resume-cn-photo')
    assert (directory / 'template.docx').is_file() and (directory / 'sample.docx').is_file()
    assert {p.name for p in directory.glob('preview-*.png')} == {
        f'preview-{i}.png' for i in range(1, meta.pages + 1)}
    with Image.open(directory / 'thumbnail.png') as image:
        assert image.width == 480 and abs(image.height / image.width - 297 / 210) < .01
    for i in range(1, meta.pages + 1):
        with Image.open(directory / f'preview-{i}.png') as image:
            assert image.width == 1240 and abs(image.height / image.width - 297 / 210) < .01
    doc = Document(directory / 'template.docx')
    for section in doc.sections:
        assert abs(section.page_width.mm - 210) < .1
        assert abs(section.page_height.mm - 297) < .1
        assert all(15 <= margin.mm <= 20 for margin in (section.left_margin, section.right_margin,
                                                       section.top_margin, section.bottom_margin))
    assert_rendered((directory / 'sample.docx').read_bytes())


@pytest.mark.parametrize('template', IDS)
@pytest.mark.parametrize('case', ['sample', 'chinese', 'empty', 'long', 'escaped', 'sparse'])
def test_word_fill_all_content_shapes(template, case):
    content = sample('zh' if case == 'chinese' else language_for(template))
    if case == 'empty':
        content = ResumeContent()
    elif case == 'long':
        content = long_content(language_for(template))
    elif case == 'escaped':
        data = content.model_dump()
        special = 'A & B <C> "quoted"'
        for key in ('name', 'phone', 'email', 'intent'):
            data['basics'][key] = special
        data['basics']['extra_lines'] = [special]
        for section in data['sections']:
            section['title'] = special
            for entry in section['entries']:
                for key in ('title', 'subtitle', 'meta', 'start', 'end'):
                    entry[key] = special
                entry['pairs'] = [dict(label=special, value=special)]
                entry['bullets'] = [special]
        content = ResumeContent.model_validate(data)
    elif case == 'sparse':
        content = ResumeContent.model_validate(dict(sections=[
            dict(id='s', kind='custom', entries=[dict(id='e', pairs=[dict(value='Only value')])]),
            dict(id='empty', kind='skills', entries=[dict(id='empty-entry')])]))
    output = render(template, content)
    assert_rendered(output)
    visible = text(output)
    if case == 'empty':
        assert not visible.strip()
    elif case == 'sparse':
        assert 'Only value' in visible
        assert '：' not in visible and ': ' not in visible and '•' not in visible
        assert len([p for p in xml_parts(output)['word/document.xml'].xpath('//w:p', namespaces=NS)
                    if p.xpath('.//w:t/text()', namespaces=NS)]) == 2
    else:
        assert content.basics.name in visible
        for section in content.sections:
            for entry in section.entries:
                for field in (entry.title, entry.subtitle, entry.meta, *entry.bullets):
                    if field:
                        assert field in visible
                for pair in entry.pairs:
                    assert pair.label in visible and pair.value in visible
        if case == 'escaped':
            raw = xml_parts(output)['word/document.xml']
            assert special in ''.join(raw.xpath('//w:t/text()', namespaces=NS))
            assert b'&amp;' in etree.tostring(raw) and b'&lt;' in etree.tostring(raw)
        if case == 'sample' and template == 'resume-en-cv':
            assert not re.search(r'[\u3001-\u303f\u3400-\u9fff\uff00-\uffef]', visible)


def test_word_photo_is_optional_and_synthetic():
    with Image.open(TEMPLATES / '_samples/photo.png') as image:
        assert image.size == (300, 400)
        assert all(r == g == b for r, g, b in image.convert('RGB').get_flattened_data())
    for has_photo in (False, True):
        data = render('resume-cn-photo', sample('zh'), photo=has_photo)
        assert_rendered(data)
        with ZipFile(BytesIO(data)) as package:
            media = [p for p in package.namelist() if p.startswith('word/media/')]
        assert bool(media) == has_photo
        root = xml_parts(data)['word/document.xml']
        assert bool(root.xpath('//w:drawing', namespaces=NS)) == has_photo
        frame = root.xpath('//w:tc[w:tcPr/w:tcBorders]', namespaces=NS)
        assert len(frame) == 1
        assert abs(int(frame[0].find('w:tcPr/w:tcW', NS).get(qn('w:w'))) * 25.4 / 1440 - 25) < .1
        if not has_photo:
            assert not ''.join(frame[0].xpath('.//w:t/text()', namespaces=NS)).strip()
    root = xml_parts((TEMPLATES / 'resume-cn-photo/sample.docx').read_bytes())['word/document.xml']
    inline = root.find('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}inline')
    assert inline is not None
    assert all(inline.get(edge) == '0' for edge in ('distT', 'distB', 'distL', 'distR'))


def test_word_sidebar_filters_and_keeps_row_splittable():
    data = render('resume-cn-sidebar', sample('zh'))
    root = xml_parts(data)['word/document.xml']
    left, right = root.xpath('//w:tbl/w:tr/w:tc', namespaces=NS)
    left_text = ''.join(left.xpath('.//w:t/text()', namespaces=NS))
    right_text = ''.join(right.xpath('.//w:t/text()', namespaces=NS))
    assert '张同学' in left_text and '获奖' in left_text and '技能' in left_text
    assert '科研经历' not in left_text and '教育背景' not in left_text
    assert '科研经历' in right_text and '教育背景' in right_text
    assert '获奖' not in right_text and '技能' not in right_text
    assert not root.xpath('//w:cantSplit', namespaces=NS)
    for cell in root.xpath('//w:tc', namespaces=NS):
        assert len(cell.findall('w:tcPr/w:tcMar', NS)) <= 1


@pytest.mark.parametrize('template', IDS)
def test_word_fonts_only_approved_families(template):
    for name in ('template.docx', 'sample.docx'):
        parts = xml_parts((TEMPLATES / template / name).read_bytes())
        families = set()
        for root in parts.values():
            for node in root.iter(qn('w:rFonts')):
                assert not any('Theme' in key for key in node.attrib)
                families.update(value for key, value in node.attrib.items() if key != qn('w:hint'))
            families.update(node.get('typeface') for node in root.iter() if node.get('typeface'))
            families.update(node.get(qn('w:name')) for node in root.iter(qn('w:font')))
            families.update(node.get(qn('w:font')) for node in root.iter(qn('w:sym')))
            families.update(next(iter(node.attrib.values())) for node in root.iter()
                            if etree.QName(node).localname == 'mathFont')
        assert families == {'微软雅黑', 'Arial'}


@pytest.fixture(scope='module')
def office(tmp_path_factory):
    executable = os.environ.get('BAOYAN_SOFFICE') or shutil.which('soffice')
    if not executable:
        pytest.skip('LibreOffice is not installed')
    work = tmp_path_factory.mktemp('word-office')
    config = None
    fonts = Path(os.environ.get('BAOYAN_TEMPLATE_FONT_DIR',
                               '/volume/pt-dev/users/yxiang03/tools/browser-cache/fonts'))
    if fonts.is_dir():
        config = work / 'fonts.conf'
        config.write_text('<?xml version="1.0"?><fontconfig><dir>' + escape(str(fonts)) +
                          '</dir><cachedir>' + escape(str(work / 'font-cache')) + '</cachedir>' +
                          ''.join('<alias binding="strong"><family>' + family + '</family><prefer>'
                                  '<family>Noto Sans CJK SC</family></prefer></alias>'
                                  for family in ('微软雅黑', 'Arial')) + '</fontconfig>', encoding='utf-8')
    def convert(data, name):
        directory = work / name
        directory.mkdir()
        source = directory / 'resume.docx'
        source.write_bytes(data)
        env = dict(os.environ)
        if config:
            env['FONTCONFIG_FILE'] = str(config)
        process = subprocess.Popen([executable, '-env:UserInstallation=' + (directory / 'profile').as_uri(),
                                    '--headless', '--convert-to', 'pdf', '--outdir', str(directory), str(source)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   env=env, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=300)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise
        assert process.returncode == 0, stdout + stderr
        assert (directory / 'resume.pdf').is_file(), stdout + stderr
        reader = PdfReader(directory / 'resume.pdf')
        return len(reader.pages), '\n'.join(page.extract_text() or '' for page in reader.pages)
    return convert


@pytest.mark.parametrize('template', IDS)
def test_word_samples_convert_and_long_content_flows(office, template):
    count, visible = office((TEMPLATES / template / 'sample.docx').read_bytes(), template + '-sample')
    meta = json.loads((TEMPLATES / template / 'meta.json').read_text())
    assert count == meta['pages']
    assert sample(language_for(template)).basics.name.replace(' ', '') in re.sub(r'\s', '', visible)
    if template != 'resume-cn-sidebar':
        assert count == 1, 'Single-column sample should fit at its original readable font size'
    content = long_content(language_for(template))
    count, visible = office(render(template, content), template + '-long')
    assert count > 1
    compact = re.sub(r'\s', '', visible)
    for section in content.sections:
        for i in range(3):
            assert f'TAIL_{section.kind}_{i}_2' in compact
