"""Structured resumes: model limits, storage migration, templates, live render, creation and isolation.

Real cookie sessions and SQLite; model calls are replaced by synthetic functions and never reach a paid API.
"""
import base64
from io import BytesIO
import json
import sqlite3
from uuid import uuid4

import pytest
from pydantic import ValidationError
from docx.shared import RGBColor
from pypdf import PdfReader

from test_web import HEADERS, signup, web
from test_profile_intake import sample as profile_sample, submission
from baoyan.modules.materials.resume import service as resume_service
from baoyan.modules.materials.resume.api import Limiter
from baoyan.modules.materials.resume.model import ResumeContent, sample, skeleton, to_markdown
from baoyan.modules.materials.resume.schemas import BulletItem, BulletResult, Extracted
from baoyan.modules.materials.resume.templates import render_pdf
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials'
PNG = b'\x89PNG\r\n\x1a\n'


def long_content():
    """The sample plus enough research entries to need a second page."""
    data = sample('classic').model_dump()
    research = next(s for s in data['sections'] if s['kind'] == 'research')
    for number in range(7):
        extra = dict(research['entries'][0], id=f'extra-{number}', title=f'合成延伸课题{number}')
        research['entries'].append(extra)
    return ResumeContent.model_validate(data)


def create(client, **fields):
    body = {'request_id': str(uuid4()), 'title': '合成结构化简历', 'template': 'classic',
            'content': sample('classic').model_dump(mode='json'), **fields}
    response = client.post(BASE + '/resume', json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def pdf_text(content):
    reader = PdfReader(BytesIO(content))
    return len(reader.pages), '\n'.join(page.extract_text() for page in reader.pages)


def test_content_model_limits_and_derived_body():
    content = sample()
    assert len(content.sections) == 6 and content.sections[0].entries[0].start == '2023.09'
    body = to_markdown(content)
    assert body.startswith('# 林知远\n') and '## 科研经历' in body and '- 负责访谈提纲设计' in body
    assert '研究方法：NVivo' in body and '2025.03 · ' not in body and '国家级大学生创新训练项目　核心成员 · 2025.03 – 至今' in body
    data = content.model_dump()
    data['sections'][1]['id'] = data['sections'][0]['id']
    with pytest.raises(ValidationError):
        ResumeContent.model_validate(data)
    with pytest.raises(ValidationError):
        ResumeContent.model_validate({'basics': {'name': '甲'}, 'sections': [], 'owner': 'x'})
    with pytest.raises(ValidationError):
        ResumeContent.model_validate({'sections': [{'id': 'a', 'kind': 'education', 'entries': [{'id': 'b', 'bullets': ['x'] * 11}]}]})
    with pytest.raises(ValidationError):
        ResumeContent.model_validate({'sections': [{'id': 'bad id', 'kind': 'education'}]})
    with pytest.raises(ValidationError):  # 20000 characters in total
        ResumeContent.model_validate({'sections': [{'id': f's{i}', 'kind': 'custom', 'entries': [
            {'id': f'e{i}-{j}', 'bullets': ['字' * 500] * 10} for j in range(3)]} for i in range(2)]})
    cleaned = ResumeContent.model_validate({'basics': {'name': ' 林\n知​远 '}})
    assert cleaned.basics.name == '林 知远'
    assert [s.kind for s in skeleton().sections] == ['education', 'research', 'projects', 'awards', 'skills']


def test_render_page_counts_never_shrink_and_glyph_fallback():
    for template in ('classic', 'modern'):
        _, pages, missing = render_pdf(sample(template), template)
        assert pages == 1 and missing == []
        pdf, pages, _ = render_pdf(long_content(), template)
        assert pages == 2
        count, text = pdf_text(pdf)
        assert count == 2 and text.count('合成延伸课题') == 7
    odd = sample().model_dump()
    odd['basics']['name'] = '林知远\U0001F600'
    pdf, pages, missing = render_pdf(ResumeContent.model_validate(odd), 'classic')
    assert pages == 1 and missing == ['\U0001F600']
    with pytest.raises(ValueError, match='PDF_GLYPH_UNSUPPORTED'):
        render_pdf(ResumeContent.model_validate(odd), 'classic', strict=True)


def test_line_breaks_keep_closing_punctuation_off_line_starts():
    from baoyan.modules.materials.resume.layout import Style, break_lines, ensure_fonts, NO_START, NO_END
    ensure_fonts()
    text = '负责访谈提纲设计，完成二十份深度访谈的转录与编码，提炼出三类议题扩散路径；并在“课题组例会”上汇报（两次）。' * 3
    for width in range(120, 400, 7):
        lines = break_lines([(text, Style())], width)
        assert ''.join(a.text for line in lines for a in line) == text.replace(' ', '')
        for line in lines[1:]:
            assert line[0].text[0] not in NO_START
        for line in lines[:-1]:
            assert line[-1].text[-1] not in NO_END


def test_templates_list_and_previews(web):
    client, *_ = web
    response = client.get(BASE + '/templates', headers=HEADERS)
    assert response.json() == [{'id': 'classic', 'name': '经典学术', 'kind': 'resume'},
                               {'id': 'modern', 'name': '现代简约', 'kind': 'resume'}]
    for template in ('classic', 'modern'):
        image = client.get(f'{BASE}/templates/{template}/preview', headers=HEADERS)
        assert image.status_code == 200 and image.headers['content-type'] == 'image/png'
        assert PdfReader is not None and image.content[16:24] == (1240).to_bytes(4, 'big') + (1754).to_bytes(4, 'big')
        assert image.content.startswith(PNG)
    assert client.get(BASE + '/templates/fancy/preview', headers=HEADERS).status_code == 404
    client.cookies.clear()
    assert client.get(BASE + '/templates', headers=HEADERS).status_code == 401


def test_live_render_of_unsaved_content(web):
    client, *_ = web
    body = {'content': sample('modern').model_dump(mode='json'), 'template': 'modern'}
    response = client.post(BASE + '/resume/render', json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['page'] == 1 and result['page_count'] == 1 and result['missing_glyphs'] == []
    assert result['width'] == 1240 and result['height'] == 1754
    assert base64.b64decode(result['image'].removeprefix('data:image/png;base64,')).startswith(PNG)
    long = {'content': long_content().model_dump(mode='json'), 'template': 'classic', 'page': 2, 'width': 600}
    result = client.post(BASE + '/resume/render', json=long, headers=HEADERS).json()
    assert result['page'] == 2 and result['page_count'] == 2 and result['width'] == 600
    # A page past the end (content just got shorter) returns the last page instead of an error.
    result = client.post(BASE + '/resume/render', json={**body, 'page': 3}, headers=HEADERS).json()
    assert result['page'] == 1 and result['page_count'] == 1
    assert client.post(BASE + '/resume/render', json={**body, 'template': 'fancy'}, headers=HEADERS).status_code == 422
    assert client.post(BASE + '/resume/render', json={**body, 'width': 5000}, headers=HEADERS).status_code == 422
    assert client.get(BASE + '/documents', headers=HEADERS).json() == []
    client.cookies.clear()
    assert client.post(BASE + '/resume/render', json=body, headers=HEADERS).status_code == 401


EMPTY_CASES = [{}, {'sections': []}, {'basics': {'name': '　 ', 'extra_lines': [' ']}, 'sections': []}]


@pytest.mark.parametrize('template', ['classic', 'modern'])
def test_empty_content_previews_saves_and_exports_one_blank_page(web, template):
    """Clearing everything in the editor is a normal state: one blank page everywhere, never 0 pages or a 500."""
    import pypdfium2 as pdfium
    from docx import Document
    client, *_ = web
    for data in EMPTY_CASES:
        response = client.post(BASE + '/resume/render', json={'content': data, 'template': template, 'page': 2}, headers=HEADERS)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['page'] == 1 and result['page_count'] == 1 and result['missing_glyphs'] == []
        assert base64.b64decode(result['image'].removeprefix('data:image/png;base64,')).startswith(PNG)
    for data in EMPTY_CASES[:2]:
        created = client.post(BASE + '/resume', json={'request_id': str(uuid4()), 'title': '空白简历', 'template': template,
                              'content': data}, headers=HEADERS)
        assert created.status_code == 201, created.text
        record = created.json()
        empty = {'basics': {'name': '', 'phone': '', 'email': '', 'intent': '', 'extra_lines': []}, 'sections': []}
        assert record['content'] == empty and record['template'] == template and record['body'] == ''
        read = client.get(f"{BASE}/documents/{record['id']}", headers=HEADERS).json()
        assert read['content'] == empty and read['template'] == template and read == record
        exported = client.get(f"{BASE}/documents/{record['id']}/export/pdf", headers=HEADERS)
        assert exported.status_code == 200 and exported.content.startswith(b'%PDF-')
        document = pdfium.PdfDocument(exported.content)
        try:
            assert len(document) == 1
            bitmap = document[0].render(scale=0.5)
            assert bitmap.to_pil().size[0] > 0
            bitmap.close()
        finally:
            document.close()
        assert len(PdfReader(BytesIO(exported.content)).pages) == 1
        preview = client.get(f"{BASE}/documents/{record['id']}/preview?revision=1", headers=HEADERS)
        assert preview.status_code == 200 and preview.json()['page_count'] == 1
        word = client.get(f"{BASE}/documents/{record['id']}/export/docx", headers=HEADERS)
        assert word.status_code == 200 and len(Document(BytesIO(word.content)).paragraphs) >= 1
        assert not Document(BytesIO(word.content)).tables  # no header table or rule without header content
        # Saving empty content over a filled resume and reading it back keeps it empty.
        filled = create(client, template=template)
        saved = client.put(f"{BASE}/resume/{filled['id']}", json={'expected_revision': 1, 'title': '清空', 'template': template,
                           'content': data}, headers=HEADERS)
        assert saved.status_code == 200 and saved.json()['content'] == empty
        exported = client.get(f"{BASE}/documents/{filled['id']}/export/pdf?revision=2", headers=HEADERS)
        assert exported.status_code == 200 and len(PdfReader(BytesIO(exported.content)).pages) == 1


def test_render_limiter_window():
    limiter = Limiter(2, window=60)
    assert limiter.allow('a') and limiter.allow('a') and not limiter.allow('a') and limiter.allow('b')


def test_create_save_versions_and_templated_exports(web):
    client, *_ = web
    first = create(client)
    assert first['revision'] == 1 and first['template'] == 'classic' and first['kind'] == 'resume'
    assert first['content']['basics']['name'] == '林知远' and first['body'] == to_markdown(sample('classic'))
    replay = {'request_id': str(uuid4()), 'title': '空白简历'}
    empty = client.post(BASE + '/resume', json=replay, headers=HEADERS).json()
    assert client.post(BASE + '/resume', json=replay, headers=HEADERS).json() == empty
    assert [s['entries'] for s in empty['content']['sections']] == [[]] * 5
    conflict = client.post(BASE + '/resume', json={**replay, 'title': '另一个'}, headers=HEADERS)
    assert conflict.status_code == 409 and conflict.json()['detail']['code'] == 'MATERIAL_REQUEST_CONFLICT'

    identifier = first['id']
    changed = sample('modern').model_dump(mode='json')
    changed['basics']['name'] = '林知远（改）'
    save = {'expected_revision': 1, 'title': '合成结构化简历', 'template': 'modern', 'content': changed}
    second = client.put(f'{BASE}/resume/{identifier}', json=save, headers=HEADERS)
    assert second.status_code == 200, second.text
    assert second.json()['revision'] == 2 and second.json()['template'] == 'modern' and second.json()['body'].startswith('# 林知远（改）')
    stale = client.put(f'{BASE}/resume/{identifier}', json=save, headers=HEADERS)
    assert stale.status_code == 409 and stale.json()['detail']['code'] == 'DOCUMENT_REVISION_CONFLICT'
    assert client.get(f'{BASE}/documents/{identifier}/versions/1', headers=HEADERS).json() == first
    summaries = client.get(f'{BASE}/documents/{identifier}/versions', headers=HEADERS).json()
    assert [(v['revision'], v['template']) for v in summaries] == [(2, 'modern'), (1, 'classic')]
    assert {d['id']: d['template'] for d in client.get(BASE + '/documents', headers=HEADERS).json()}[identifier] == 'modern'

    for revision, name in ((1, '林知远'), (2, '林知远（改）')):
        response = client.get(f'{BASE}/documents/{identifier}/export/pdf?revision={revision}', headers=HEADERS)
        assert response.status_code == 200 and b'/FontFile2' in response.content
        pages, text = pdf_text(response.content)
        assert pages == 1 and name in text and '#' not in text
    for extension in ('md', 'txt'):
        response = client.get(f'{BASE}/documents/{identifier}/export/{extension}', headers=HEADERS)
        assert '林知远（改）' in response.content.decode() and '负责访谈提纲设计' in response.content.decode()
    preview = client.get(f'{BASE}/documents/{identifier}/preview?revision=2', headers=HEADERS).json()
    assert preview['page_count'] == 1 and preview['image'].startswith('data:image/jpeg;base64,')

    # Text edits keep the structure only while the text is unchanged.
    kept = client.patch(f'{BASE}/documents/{identifier}', json={'expected_revision': 2, 'title': '改名', 'body': second.json()['body'],
                        'reviewed': True}, headers=HEADERS).json()
    assert kept['revision'] == 3 and kept['content'] == second.json()['content'] and kept['template'] == 'modern'
    text_only = client.patch(f'{BASE}/documents/{identifier}', json={'expected_revision': 3, 'title': '改名', 'body': '手写文字简历',
                             'reviewed': False}, headers=HEADERS).json()
    assert text_only['content'] is None and text_only['template'] is None
    assert pdf_text(client.get(f'{BASE}/documents/{identifier}/export/pdf', headers=HEADERS).content)[1].count('手写文字简历') == 1
    # A text resume becomes structured again with an explicit structured save.
    again = client.put(f'{BASE}/resume/{identifier}', json={**save, 'expected_revision': 4}, headers=HEADERS)
    assert again.status_code == 200 and again.json()['content']['basics']['name'] == '林知远（改）'

    copy = client.post(f'{BASE}/documents/{identifier}/copies', json={'request_id': str(uuid4()), 'source_revision': 2,
                       'title': '副本'}, headers=HEADERS).json()
    assert copy['content'] == second.json()['content'] and copy['template'] == 'modern'
    other = client.post(BASE + '/documents', json={'kind': 'statement', 'title': '陈述', 'body': '正文'}, headers=HEADERS).json()
    wrong = client.put(f"{BASE}/resume/{other['id']}", json={**save, 'expected_revision': 1}, headers=HEADERS)
    assert wrong.status_code == 422 and wrong.json()['detail']['code'] == 'RESUME_KIND_REQUIRED'
    assert client.delete(f'{BASE}/documents/{identifier}', headers=HEADERS).status_code == 204
    with client.app.state.materials.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM resume_contents WHERE document_id=?', (identifier,)).fetchone()[0] == 0


def test_docx_export_follows_each_template(web):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    client, *_ = web
    record = create(client)
    texts = {}
    for revision, template in ((1, 'classic'), (2, 'modern')):
        if revision == 2:
            save = {'expected_revision': 1, 'title': '合成结构化简历', 'template': 'modern', 'content': sample('modern').model_dump(mode='json')}
            assert client.put(f"{BASE}/resume/{record['id']}", json=save, headers=HEADERS).status_code == 200
        response = client.get(f"{BASE}/documents/{record['id']}/export/docx?revision={revision}", headers=HEADERS)
        assert response.status_code == 200
        document = Document(BytesIO(response.content))
        section = document.sections[0]
        assert (round(section.page_width.mm), round(section.page_height.mm)) == (210, 297)
        cells = [p.text for t in document.tables for c in t.rows[0].cells for p in c.paragraphs]
        texts[template] = '\n'.join(cells + [p.text for p in document.paragraphs])
        for expected in ('林知远', '教育背景', '科研经历', '负责访谈提纲设计', '研究方法\tNVivo 质性编码', '2025.03 – 至今'):
            assert expected in texts[template], (template, expected)
        if template == 'classic':
            assert not document.tables and document.paragraphs[0].text == '林知远'
            assert document.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
            assert '138-0000-0000  |  lin.zhiyuan@example.com' in document.paragraphs[1].text
        else:
            assert len(document.tables) == 1 and cells[0] == '林知远' and '新闻传播学　本科　2023 级' in cells
            assert document.paragraphs[0].runs[0].font.color.rgb == RGBColor.from_string('1B6A4F')
    # Text documents keep the plain single-column DOCX.
    text = client.post(BASE + '/documents', json={'kind': 'resume', 'title': '文字简历', 'body': '## 教育\n合成大学'}, headers=HEADERS).json()
    plain = Document(BytesIO(client.get(f"{BASE}/documents/{text['id']}/export/docx", headers=HEADERS).content))
    assert plain.paragraphs[0].text == '文字简历'


def test_structured_resumes_are_isolated_between_owners(web):
    client, _, _, _, account_dir, first_user = web
    record = create(client)
    file = client.post(BASE + '/files', files={'file': ('cv.txt', '合成简历原文'.encode())}, headers=HEADERS).json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'resume-second@example.com')
    headers = {**HEADERS, 'X-User-Id': first_user['id']}
    save = {'expected_revision': 1, 'title': '偷改', 'template': 'classic', 'content': sample().model_dump(mode='json')}
    assert client.put(f"{BASE}/resume/{record['id']}", json=save, headers=headers).status_code == 404
    for path in (f"documents/{record['id']}", f"documents/{record['id']}/versions/1", f"documents/{record['id']}/export/pdf"):
        assert client.get(f'{BASE}/{path}', headers=headers).status_code == 404
    response = client.post(BASE + '/resume', json={'request_id': str(uuid4()), 'source_file_id': file['id'],
                           'content': sample().model_dump(mode='json')}, headers=headers)
    assert response.status_code == 404 and response.json()['detail']['code'] == 'FILE_NOT_FOUND'
    response = client.post(BASE + '/resume/extract', json={'request_id': str(uuid4()), 'file_id': file['id']}, headers=headers)
    assert response.status_code == 404
    assert client.get(BASE + '/documents', headers=headers).json() == []
    with client.app.state.materials.connection() as db:
        assert db.execute('SELECT revision FROM resume_contents WHERE document_id=?', (record['id'],)).fetchall()[0][0] == 1


OLD_SCHEMA = '''
  CREATE TABLE material_commits(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,document_id TEXT,revision INTEGER NOT NULL,PRIMARY KEY(owner,request_id));
  CREATE TABLE files(id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL);
  CREATE TABLE documents(id TEXT PRIMARY KEY, owner TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL);
  CREATE TABLE versions(id TEXT NOT NULL, owner TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(id,revision));
  CREATE TABLE generations(owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, document_id TEXT, error TEXT, PRIMARY KEY(owner,request_id));
  CREATE INDEX materials_owner ON documents(owner);
  CREATE INDEX material_files_owner ON files(owner);
  CREATE TABLE material_packages(id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
      body TEXT NOT NULL, archive BLOB, UNIQUE(owner,request_id));
'''
# Document JSON exactly as written before structured resumes existed.
OLD_FIELDS = {'id', 'kind', 'title', 'body', 'revision', 'created_at', 'updated_at', 'reviewed', 'profile_revision', 'profile_hash',
              'requirements', 'language', 'evidence', 'evidence_ids', 'missing_information', 'model', 'mentor_context',
              'file_origin', 'revision_context', 'copy_context', 'generation_version', 'usage'}


def test_old_database_migrates_idempotently_with_document_folder_metadata(tmp_path):
    root = tmp_path / 'materials'
    root.mkdir(mode=0o700)
    identifier, owner = str(uuid4()), 'synthetic-owner'
    old = {'id': identifier, 'kind': 'resume', 'title': '旧文字简历', 'body': '## 教育\n合成大学', 'revision': 1,
           'created_at': '2026-11-01T00:00:00+00:00', 'updated_at': '2026-11-01T00:00:00+00:00', 'reviewed': True,
           'profile_revision': None, 'profile_hash': None, 'requirements': '', 'language': 'zh', 'evidence': [],
           'evidence_ids': [], 'missing_information': [], 'model': None, 'mentor_context': None, 'file_origin': None,
           'revision_context': None, 'copy_context': None, 'generation_version': 'materials.v1', 'usage': {}}
    with sqlite3.connect(root / 'materials.sqlite3') as db:
        db.executescript(OLD_SCHEMA)
        db.execute('INSERT INTO documents VALUES(?,?,?,?)', (identifier, owner, 1, json.dumps(old, ensure_ascii=False)))
        db.execute('INSERT INTO versions VALUES(?,?,?,?)', (identifier, owner, 1, json.dumps(old, ensure_ascii=False)))
    store = MaterialStore(root)
    store.init()
    store.init()  # idempotent
    record = store.read(owner, identifier)
    assert record.body == old['body'] and record.content is None and record.template is None
    assert [s.template for s in store.list(owner)] == [None]
    saved = store.save_resume(owner, identifier, expected_revision=1, title='结构化', template='modern', content=sample(),
                              body=to_markdown(sample()), reviewed=False)
    assert saved.revision == 2 and store.read(owner, identifier, 1).content is None
    assert store.read(owner, identifier).content == sample()
    store.init()
    assert store.read(owner, identifier).template == 'modern'
    with sqlite3.connect(root / 'materials.sqlite3') as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = [json.loads(r[0]) for r in db.execute('SELECT body FROM documents UNION ALL SELECT body FROM versions')]
    assert {'resume_contents', 'resume_extractions'} <= tables
    # The unified-folder contract deliberately adds exactly folder_id to document JSON.
    # Resume structure still stays out of the legacy body, and old content remains readable.
    assert all(set(row) <= OLD_FIELDS | {'folder_id'} for row in rows)
    assert {row['folder_id'] for row in rows} == {str(record.folder_id)}
    assert rows[0]['body'].startswith('# 林知远')


def experience_profile():
    profile = profile_sample()
    profile['background'].update(major='新闻传播学', rank=3, cohort=86, rank_basis='专业成绩排名', grade_value=89.6,
                                 grade_scale='100分制')
    profile['experience'] = {'status': '有相关经历或成果', 'manual_story': '', 'projects': [
        {'types': ['科研与学术研究'], 'name': '合成议题传播研究', 'organization': '合成大创项目', 'role': '主要参与者',
         'period': '2025.03-至今', 'topic': '短视频平台中的公共议题传播', 'tasks': ['访谈、观察与调查'],
         'contribution': '完成20份深度访谈的转录与编码', 'outcome_status': '有，补充成果',
         'outcomes': [{'type': '论文', 'name': '合成评论区讨论质量评估', 'status': '在投', 'authorship': '其他作者'}]},
        {'types': ['专业实践与实习'], 'name': '合成融媒体中心', 'role': '其他', 'period': '2024.07-2024.09',
         'topic': '公众号选题与编辑', 'tasks': [], 'contribution': '独立撰写推文18篇', 'outcome_status': '暂无正式成果', 'outcomes': []}],
        'independent_outcomes': [{'type': '竞赛获奖', 'name': '合成广告大赛', 'level': '省市级', 'award': '二等奖'}]}
    profile['skills'] = {'additional_skills': ['统计分析', '暂无其他补充'], 'details': 'NVivo、SPSS'}
    profile['english'] = {'languages': ['英语'], 'exams': {'雅思': {'status': '已出成绩', 'score': 7}, '六级': {'status': '成绩待出'}}}
    return profile


def test_resume_from_latest_profile_uses_only_profile_facts(web, monkeypatch):
    client, *_ = web
    response = client.post(BASE + '/resume/from-profile', json={'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 404 and response.json()['detail']['code'] == 'PROFILE_NOT_FOUND'
    body = submission(profile=experience_profile(), original_profile={'contact': {'name': '合成学生', 'email': 'synthetic@example.com'}})
    assert client.post('/web-api/profile-intake/confirm', json=body, headers=HEADERS).status_code == 200
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-model-key')
    monkeypatch.setenv('MODEL_API_BASE', 'https://api.deepseek.com/v1')
    calls = []

    async def bullets(config, items, evidence):
        calls.append(items)
        assert [i['index'] for i in items] == [0, 1] and items[0]['answers']['本人贡献'] == '完成20份深度访谈的转录与编码'
        paths = [e.field_path for e in evidence]
        assert paths and all('.experience.' in p or '.skills.' in p or '.methods.' in p for p in paths)
        assert any(e.role == 'preference' and '.methods.' in e.field_path for e in evidence)
        return BulletResult(items=[
            BulletItem(index=0, bullets=['负责短视频平台公共议题传播研究的访谈调查', '完成20份深度访谈的转录与编码']),
            # A number the answers do not contain: replaced by the plain answers.
            BulletItem(index=1, bullets=['独立撰写推文18篇，单篇阅读6万'])], missing_information=['研究周期细节']), \
            {'model_requests': 1, 'total_tokens': 10}, 'synthetic-model'

    monkeypatch.setattr(resume_service, 'model_bullets', bullets)
    payload = {'request_id': str(uuid4()), 'template': 'modern'}
    response = client.post(BASE + '/resume/from-profile', json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    record = response.json()
    assert client.post(BASE + '/resume/from-profile', json=payload, headers=HEADERS).json()['id'] == record['id']
    assert len(calls) == 1 and record['model'] == 'synthetic-model' and not record['reviewed']
    assert record['profile_revision'] == 1 and record['template'] == 'modern' and record['title'] == '合成学生简历'
    content = record['content']
    assert content['basics'] == {'name': '合成学生', 'phone': '', 'email': 'synthetic@example.com', 'intent': '学术硕士',
                                 'extra_lines': ['新闻传播学　本科']}
    sections = {s['kind']: s['entries'] for s in content['sections']}
    education = sections['education'][0]
    assert education['title'] == '合成测试大学' and education['subtitle'] == '新闻传播学（本科）'
    assert education['meta'] == '成绩 89.6 / 100　专业成绩排名 3 / 86（前 4%）'
    assert education['start'] == education['end'] == ''  # entry_year is the graduate target, never the undergraduate period
    research = sections['research'][0]
    assert (research['title'], research['subtitle'], research['start'], research['end']) == ('合成议题传播研究', '合成大创项目　主要参与者', '2025.03', '至今')
    assert research['bullets'] == ['负责短视频平台公共议题传播研究的访谈调查', '完成20份深度访谈的转录与编码']
    assert sections['projects'][0]['bullets'] == ['公众号选题与编辑', '独立撰写推文18篇'] and sections['projects'][0]['subtitle'] == ''
    assert sections['publications'][0]['title'] == '《合成评论区讨论质量评估》（其他作者，在投）'
    assert (sections['awards'][0]['title'], sections['awards'][0]['subtitle']) == ('合成广告大赛', '省市级二等奖')
    assert sections['skills'][0]['pairs'] == [{'label': '专业技能', 'value': '统计分析'}, {'label': '工具与方法', 'value': 'NVivo、SPSS'},
                                              {'label': '外语', 'value': 'IELTS 7'}]
    assert sections['custom'][0]['pairs'][0]['value'] == '开放环境中的机器学习'
    assert '研究周期细节' in record['missing_information'] and '6万' not in record['body']
    assert '2027' not in json.dumps(content, ensure_ascii=False)

    # Without a configured model the plain answers become bullets and nothing is called.
    monkeypatch.delenv('MODEL_API_KEY')
    no_model = client.post(BASE + '/resume/from-profile', json={'request_id': str(uuid4())}, headers=HEADERS).json()
    assert len(calls) == 1 and no_model['model'] is None and no_model['template'] == 'classic'
    assert no_model['content']['basics']['extra_lines'] == []
    assert next(s for s in no_model['content']['sections'] if s['kind'] == 'research')['entries'][0]['bullets'] == [
        '短视频平台中的公共议题传播', '承担访谈、观察与调查', '完成20份深度访谈的转录与编码']


def test_resume_from_profile_model_failure_is_not_retried(web, monkeypatch):
    client, *_ = web
    client.post('/web-api/profile-intake/confirm', json=submission(profile=experience_profile()), headers=HEADERS)
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic')
    calls = []

    async def unavailable(*args):
        calls.append(1)
        raise resume_service.ModelError('MODEL_UNAVAILABLE')

    monkeypatch.setattr(resume_service, 'model_bullets', unavailable)
    payload = {'request_id': str(uuid4())}
    assert client.post(BASE + '/resume/from-profile', json=payload, headers=HEADERS).status_code == 503
    replay = client.post(BASE + '/resume/from-profile', json=payload, headers=HEADERS)
    assert replay.status_code == 409 and replay.json()['detail']['code'] == 'MODEL_UNAVAILABLE'
    assert len(calls) == 1 and client.get(BASE + '/documents', headers=HEADERS).json() == []


def extracted():
    return Extracted.model_validate({
        'basics': {'name': '合成候选人', 'email': 'cv@example.com'},
        'sections': [{'kind': 'education', 'entries': [{'title': '合成大学', 'subtitle': '传播学（本科）', 'start': '2023.09',
                                                         'end': '2027.06', 'meta': '均分 88 / 100'}]},
                     {'kind': 'research', 'title': '科研', 'entries': [{'title': '合成课题', 'bullets': ['完成12份访谈']}]}],
        'missing_information': ['电话']})


def test_extract_from_uploaded_file_returns_unsaved_content(web, monkeypatch):
    client, *_ = web
    source = '合成候选人 cv@example.com\n合成大学 传播学 2023年9月-2027年6月 均分88/100\n合成课题：完成12份访谈'
    file = client.post(BASE + '/files', files={'file': ('cv.txt', source.encode())}, headers=HEADERS).json()
    payload = {'request_id': str(uuid4()), 'file_id': file['id']}
    response = client.post(BASE + '/resume/extract', json=payload, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_NOT_CONFIGURED'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic')
    calls = []

    async def model(config, text):
        calls.append(text)
        return extracted(), {'model_requests': 1}, 'synthetic-model'

    monkeypatch.setattr(resume_service, 'model_extract', model)
    response = client.post(BASE + '/resume/extract', json=payload, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert calls == [source] and result['file_id'] == file['id'] and result['sha256'] == file['sha256']
    assert result['content']['basics']['name'] == '合成候选人' and result['missing_information'] == ['电话']
    assert [s['title'] for s in result['content']['sections']] == ['教育背景', '科研']
    assert client.post(BASE + '/resume/extract', json=payload, headers=HEADERS).json() == result and len(calls) == 1
    assert client.get(BASE + '/documents', headers=HEADERS).json() == []  # nothing saved until the user confirms

    invented = extracted()
    invented.sections[1].entries[0].bullets = ['完成15份访谈']
    monkeypatch.setattr(resume_service, 'model_extract', lambda config, text: _result(invented))
    response = client.post(BASE + '/resume/extract', json={**payload, 'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_INVALID_RESULT'

    confirmed = client.post(BASE + '/resume', json={'request_id': str(uuid4()), 'title': '导入简历', 'content': result['content'],
                            'source_file_id': file['id']}, headers=HEADERS)
    assert confirmed.status_code == 201 and confirmed.json()['file_origin']['sha256'] == file['sha256']
    scanned = client.post(BASE + '/files', files={'file': ('empty.txt', b' ')}, headers=HEADERS)
    if scanned.status_code == 201:
        response = client.post(BASE + '/resume/extract', json={'request_id': str(uuid4()), 'file_id': scanned.json()['id']}, headers=HEADERS)
        assert response.status_code == 422 and response.json()['detail']['code'] == 'FILE_TEXT_UNAVAILABLE'


async def _result(value):
    return value, {'model_requests': 1}, 'synthetic-model'


def test_number_check_keeps_decimals_whole_and_dates_in_any_format():
    numbers, checked = resume_service.numbers, resume_service.checked
    assert not numbers('雅思 6.6') <= numbers('雅思 6.5') and not numbers('雅思 6') <= numbers('雅思 6.5')
    assert numbers('IELTS 6.50') <= numbers('雅思 6.5')
    for written in ('2023.09', '2023-09', '2023/9', '2023年9月', '2023'):
        assert numbers(written) <= numbers('2023年9月入学'), written
    assert not numbers('2023.10') <= numbers('2023年9月') and not numbers('完成2份') <= numbers('完成20份')
    assert numbers('1200 次') <= numbers('阅读 1,200 次') and numbers('GPA 3.85 / 4') <= numbers('GPA 3.85/4.0')
    facts = {'本人贡献': '雅思 6.5，完成20份访谈'}
    assert checked(['雅思 6.5，完成20份访谈'], facts, []) == ['雅思 6.5，完成20份访谈']
    assert checked(['雅思 6.6，完成20份访谈'], facts, []) is None


def test_extract_rejects_a_changed_decimal_score(web, monkeypatch):
    client, *_ = web
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic')
    source = '合成候选人\n合成大学 2023年9月入学\n外语：雅思 6.5'
    file = client.post(BASE + '/files', files={'file': ('cv.txt', source.encode())}, headers=HEADERS).json()

    def result(score):
        return Extracted.model_validate({'basics': {'name': '合成候选人'}, 'sections': [
            {'kind': 'education', 'entries': [{'title': '合成大学', 'start': '2023.09'}]},
            {'kind': 'skills', 'entries': [{'pairs': [{'label': '外语', 'value': f'IELTS {score}'}]}]}]})
    for score, status in (('6.6', 503), ('6', 503), ('6.5', 200)):
        monkeypatch.setattr(resume_service, 'model_extract', lambda config, text, score=score: _result(result(score)))
        response = client.post(BASE + '/resume/extract', json={'request_id': str(uuid4()), 'file_id': file['id']}, headers=HEADERS)
        assert response.status_code == status, (score, response.text)
        if status == 503:
            assert response.json()['detail']['code'] == 'MODEL_INVALID_RESULT'


@pytest.mark.parametrize('written, expected', [
    ('2024-07 至 2024-09', {'start': '2024-07', 'end': '2024-09'}),  # ISO months around 至: never split inside a date
    ('2024-07-2024-09', {'start': '2024-07', 'end': '2024-09'}),
    ('2024.07 - 2024.09', {'start': '2024.07', 'end': '2024.09'}),
    ('2024/7/1–2024/9/30', {'start': '2024/7/1', 'end': '2024/9/30'}),
    ('2024-07', {'start': '2024-07', 'end': ''}),  # a single date stays one date
    ('2024-07-09', {'start': '2024-07-09', 'end': ''}),
    ('2024', {'start': '2024', 'end': ''}),
    ('2023-2024', {'start': '2023', 'end': '2024'}),
    ('2023年9月至2024年1月', {'start': '2023年9月', 'end': '2024年1月'}),
    ('2023年9月-至今', {'start': '2023年9月', 'end': '至今'}),
    ('2025.03-至今', {'start': '2025.03', 'end': '至今'}),
    ('2023.09至今', {'start': '2023.09', 'end': '至今'}),
    ('2023.09 至今', {'start': '2023.09', 'end': '至今'}),
    ('2023.09—现在', {'start': '2023.09', 'end': '现在'}),
    ('2024      年  7    月 至 2024 年 9 月', {'start': '2024 年 7 月', 'end': '2024 年 9 月'}),
    # Unsure: the student's text stays whole in one field, never guessed apart.
    ('2024.07-09', {'start': '2024.07-09', 'end': ''}),
    ('2024年7月至9月', {'start': '2024年7月至9月'}),
    ('2023.09起', {'start': '2023.09起'}),
    ('2023.13-2024.01', {'start': '2023.13-2024.01'}),
    ('大三上学期', {'start': '大三上学期'}),
    ('大一下学期至大二上学期的寒暑假期间（约半年）', {'meta': '大一下学期至大二上学期的寒暑假期间（约半年）'}),
])
def test_period_splits_only_whole_dates_at_range_separators(written, expected):
    assert resume_service.period(written) == expected


def test_resume_from_profile_keeps_profile_periods_intact(web):
    client, *_ = web
    profile = experience_profile()
    projects = profile['experience']['projects']
    projects[0]['period'], projects[1]['period'] = '2024-07 至 2024-09', '2024-07'
    projects.append(dict(projects[1], name='合成长时段实践', period='大一下学期至大二上学期的寒暑假期间（约半年）'))
    assert client.post('/web-api/profile-intake/confirm', json=submission(profile=profile), headers=HEADERS).status_code == 200
    record = client.post(BASE + '/resume/from-profile', json={'request_id': str(uuid4())}, headers=HEADERS).json()
    entries = {e['title']: e for s in record['content']['sections'] for e in s['entries']}
    assert (entries['合成议题传播研究']['start'], entries['合成议题传播研究']['end']) == ('2024-07', '2024-09')
    assert (entries['合成融媒体中心']['start'], entries['合成融媒体中心']['end']) == ('2024-07', '')
    long = entries['合成长时段实践']
    assert (long['start'], long['end'], long['meta']) == ('', '', '大一下学期至大二上学期的寒暑假期间（约半年）')


def test_cross_origin_resume_save_preflight_allows_put_only_on_this_route(web):
    """The dev origin's browser sends OPTIONS before PUT; only the resume save route accepts PUT."""
    client, *_ = web
    record = create(client)
    dev, path = 'http://127.0.0.1:5173', f"{BASE}/resume/{record['id']}"
    preflight = {'Origin': dev, 'Access-Control-Request-Method': 'PUT',
                 'Access-Control-Request-Headers': 'content-type, x-workspace-client'}
    accepted = client.options(path, headers=preflight)
    assert accepted.status_code == 204 and '*' not in str(accepted.headers)
    assert accepted.headers['access-control-allow-origin'] == dev and accepted.headers['access-control-allow-credentials'] == 'true'
    assert accepted.headers['access-control-allow-methods'] == 'GET, POST, PATCH, PUT'
    save = {'expected_revision': 1, 'title': '跨源保存', 'template': 'modern', 'content': sample('modern').model_dump(mode='json')}
    saved = client.put(path, json=save, headers={**HEADERS, 'Origin': dev})
    assert saved.status_code == 200 and saved.json()['revision'] == 2 and saved.json()['template'] == 'modern'
    assert saved.headers['access-control-allow-origin'] == dev
    # A foreign origin is refused for both the preflight and the request itself; nothing is saved.
    attacker = 'https://attacker.example'
    assert client.options(path, headers={**preflight, 'Origin': attacker}).status_code == 403
    assert client.put(path, json={**save, 'expected_revision': 2}, headers={**HEADERS, 'Origin': attacker}).status_code == 403
    assert client.get(f"{BASE}/documents/{record['id']}", headers=HEADERS).json()['revision'] == 2
    # Nothing else is loosened: other headers, other methods, and PUT on any other path stay refused.
    assert client.options(path, headers={**preflight, 'Access-Control-Request-Headers': 'authorization'}).status_code == 403
    assert client.options(path, headers={**preflight, 'Access-Control-Request-Method': 'DELETE'}).status_code == 403
    for other in (f"{BASE}/documents/{record['id']}", f'{BASE}/resume/render', f'{BASE}/resume/not-a-uuid',
                  f"{BASE}/resume/{record['id']}/extra", f'/web-api/applications/projects/{uuid4()}/preferences'):
        assert client.options(other, headers=preflight).status_code == 403, other
    patch = client.options(f"{BASE}/documents/{record['id']}", headers={**preflight, 'Access-Control-Request-Method': 'PATCH'})
    assert patch.status_code == 204 and patch.headers['access-control-allow-methods'] == 'GET, POST, PATCH'


def test_resume_from_profile_keeps_contact_after_a_section_save(web, monkeypatch):
    client, *_ = web
    body = submission(profile=experience_profile(), original_profile={'contact': {'name': '合成学生', 'phone': '', 'email': 'synthetic@example.com'}})
    assert client.post('/web-api/profile-intake/confirm', json=body, headers=HEADERS).status_code == 200
    page = dict(body, request_id=str(uuid4()), expected_revision=1, original_profile=None, allow_incomplete=True,
                contact={'name': '合成学生', 'phone': '+86 138 0000', 'email': 'synthetic@example.com'})
    assert client.post('/web-api/profile-intake/confirm', json=page, headers=HEADERS).status_code == 200
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-model-key')
    monkeypatch.setenv('MODEL_API_BASE', 'https://api.deepseek.com/v1')

    async def bullets(config, items, evidence):
        assert not any('138' in e.text or '@' in e.text for e in evidence)
        return BulletResult(items=[BulletItem(index=i, bullets=['完成20份深度访谈的转录与编码']) for i in range(len(items))], missing_information=[]), \
            {'model_requests': 1, 'total_tokens': 10}, 'synthetic-model'

    monkeypatch.setattr(resume_service, 'model_bullets', bullets)
    response = client.post(BASE + '/resume/from-profile', json={'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 201, response.text
    basics = response.json()['content']['basics']
    assert (basics['name'], basics['phone'], basics['email']) == ('合成学生', '+86 138 0000', 'synthetic@example.com')
