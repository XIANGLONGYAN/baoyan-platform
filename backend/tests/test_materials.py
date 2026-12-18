"""Real session/SQLite/file-format checks. Model fixtures never call paid APIs."""
from io import BytesIO
import json
from uuid import uuid4
import zipfile

import pytest
from docx import Document
from pptx import Presentation
from pypdf import PdfReader

from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.materials import service
from baoyan.modules.materials.documents import MAX_UPLOAD
from baoyan.modules.materials.schemas import Generated
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials'


def create(client, **fields):
    body = dict(kind='resume', title='合成申请简历', body='## 教育经历\n合成测试大学\n\n## 科研\n本人完成基线实验。')
    body.update(fields)
    response = client.post(BASE + '/documents', json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_file_upload_original_download_private_storage_and_delete(web):
    client, *_ = web
    content = '合成原始材料：本人负责实验。'.encode()
    response = client.post(BASE + '/files', files={'file': ('../简历.txt', content, 'text/plain')}, headers=HEADERS)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record['filename'] == '简历.txt' and record['text'] == content.decode()
    path = client.app.state.materials.root / 'files' / record['id']
    assert path.read_bytes() == content and path.stat().st_mode & 0o777 == 0o600
    read = client.get(f"{BASE}/files/{record['id']}/download", headers=HEADERS)
    assert read.content == content and read.headers['cache-control'] == 'no-store'
    reopened = MaterialStore(client.app.state.materials.root)
    reopened.init()
    assert reopened.files(client.get('/web-api/auth/me', headers=HEADERS).json()['id'])[0].sha256 == record['sha256']
    assert client.delete(f"{BASE}/files/{record['id']}", headers=HEADERS).status_code == 204
    assert not path.exists() and client.get(BASE + '/files', headers=HEADERS).json() == []
    assert client.get(f"{BASE}/files/{record['id']}/download", headers=HEADERS).status_code == 404


def test_file_format_size_and_archive_limits(web):
    client, *_ = web
    for name, content in [('bad.pdf', b'private-invalid-file'), ('bad.exe', b'program')]:
        response = client.post(BASE + '/files', files={'file': (name, content)}, headers=HEADERS)
        assert response.status_code == 422 and 'private-invalid-file' not in response.text
    response = client.post(BASE + '/files', files={'file': ('large.txt', b'x' * (MAX_UPLOAD + 1))}, headers=HEADERS)
    assert response.status_code == 413
    archive = BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('word/document.xml', b'x' * (41 * 1024 * 1024))
    assert client.post(BASE + '/files', files={'file': ('oversized.docx', archive.getvalue())}, headers=HEADERS).status_code == 422
    assert client.get(BASE + '/files', headers=HEADERS).json() == []


def test_file_storage_limit_is_owner_scoped_and_idempotent(web, monkeypatch):
    client, *_ = web
    monkeypatch.setattr('baoyan.modules.materials.store.MAX_OWNER_FILE_BYTES', 8)
    request_id = str(uuid4())
    first = client.post(BASE + '/files', files={'file': ('one.txt', b'1234'), 'request_id': (None, request_id)}, headers=HEADERS)
    assert first.status_code == 201
    replay = client.post(BASE + '/files', files={'file': ('one.txt', b'1234'), 'request_id': (None, request_id)}, headers=HEADERS)
    assert replay.status_code == 201
    assert replay.json()['id'] == first.json()['id']
    assert client.post(BASE + '/files', files={'file': ('two.txt', b'56789')}, headers=HEADERS).status_code == 413
    assert len(client.get(BASE + '/files', headers=HEADERS).json()) == 1


def test_docx_pptx_and_scanned_pdf_reading_states(web):
    client, *_ = web
    word = Document()
    word.add_paragraph('合成中文科研经历')
    table = word.add_table(rows=1, cols=1)
    table.cell(0, 0).text = '合成表格文字'
    output = BytesIO(); word.save(output)
    response = client.post(BASE + '/files', files={'file': ('cv.docx', output.getvalue())}, headers=HEADERS)
    assert response.status_code == 201 and '合成表格文字' in response.json()['text']
    presentation = Presentation()
    presentation.slides.add_slide(presentation.slide_layouts[1]).shapes.title.text = '合成研究提纲'
    output = BytesIO(); presentation.save(output)
    response = client.post(BASE + '/files', files={'file': ('talk.pptx', output.getvalue())}, headers=HEADERS)
    assert response.status_code == 201 and '合成研究提纲' in response.json()['text']
    from reportlab.pdfgen.canvas import Canvas
    output = BytesIO(); canvas = Canvas(output); canvas.showPage(); canvas.save()
    response = client.post(BASE + '/files', files={'file': ('scan.pdf', output.getvalue())}, headers=HEADERS)
    assert response.status_code == 201 and response.json()['text'] == ''
    assert 'OCR' in response.json()['parse_warning']


def test_edits_preserve_history_conflict_and_exports_have_real_contents(web):
    client, *_ = web
    first = create(client)
    identifier = first['id']
    payload = {'expected_revision': 1, 'title': first['title'], 'body': first['body'] + '\n新增本人核对的说明。', 'reviewed': True}
    updated = client.patch(f'{BASE}/documents/{identifier}', json=payload, headers=HEADERS).json()
    assert updated['revision'] == 2 and updated['reviewed']
    assert client.patch(f'{BASE}/documents/{identifier}', json=payload, headers=HEADERS).status_code == 409
    assert client.get(f'{BASE}/documents/{identifier}/versions/1', headers=HEADERS).json() == first
    assert [v['revision'] for v in client.get(f'{BASE}/documents/{identifier}/versions', headers=HEADERS).json()] == [2, 1]
    for extension in ['md', 'txt', 'docx', 'pdf', 'pptx']:
        response = client.get(f'{BASE}/documents/{identifier}/export/{extension}', headers=HEADERS)
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
        assert 'attachment;' in response.headers['content-disposition']
        if extension in ('md', 'txt'):
            assert '新增本人核对' in response.content.decode()
        elif extension == 'docx':
            assert '本人完成基线实验' in '\n'.join(p.text for p in Document(BytesIO(response.content)).paragraphs)
        elif extension == 'pdf':
            assert b'/FontFile2' in response.content, 'Chinese font must be embedded, not depend on viewer language packs'
            assert '本人完成基线实验' in '\n'.join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
        else:
            deck = Presentation(BytesIO(response.content))
            assert '本人完成基线实验' in '\n'.join(s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame)
    older = client.get(f'{BASE}/documents/{identifier}/export/txt?revision=1', headers=HEADERS)
    assert older.status_code == 200 and '本人完成基线实验' in older.content.decode()
    assert '新增本人核对' not in older.content.decode()
    assert client.delete(f'{BASE}/documents/{identifier}', headers=HEADERS).status_code == 204
    assert client.get(f'{BASE}/documents/{identifier}/versions/1', headers=HEADERS).status_code == 404


def test_materials_and_uploads_are_isolated_even_when_other_owner_is_claimed(web):
    client, _, _, _, account_dir, first_user = web
    record = create(client)
    file = client.post(BASE + '/files', files={'file': ('cv.txt', b'synthetic private text')}, headers=HEADERS).json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'material-second@example.com')
    headers = {**HEADERS, 'X-User-Id': first_user['id']}
    for path in [f"documents/{record['id']}", f"documents/{record['id']}/versions", f"documents/{record['id']}/export/pdf", f"files/{file['id']}/download"]:
        assert client.get(BASE + '/' + path, headers=headers).status_code == 404
    assert client.get(BASE + '/documents', headers=headers).json() == []
    assert client.get(BASE + '/files', headers=headers).json() == []
    assert client.delete(f"{BASE}/files/{file['id']}", headers=headers).status_code == 404
    assert client.delete(f"{BASE}/documents/{record['id']}", headers=headers).status_code == 404
    client.cookies.clear()
    assert client.get(BASE + '/files', headers=HEADERS).status_code == 401


def test_generation_uses_pinned_profile_and_replays_without_another_model_call(web, monkeypatch):
    client, *_ = web
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-model-key')
    monkeypatch.setenv('MODEL_API_BASE', 'https://api.deepseek.com/v1')
    calls = []

    async def model(config, payload, evidence):
        year = next(item for item in evidence if item.field_path == 'student_profile.background.entry_year')
        assert year.role == 'target_time' and '研究生' in year.source and '不是本科' in year.source
        method = next(item for item in evidence if item.field_path == 'student_profile.methods.accepted_methods[0]')
        assert method.role == 'preference' and '可接受' in method.source
        qualification = next(item for item in evidence if item.field_path == 'student_profile.background.qualification')
        assert qualification.role == 'eligibility_status' and '推免' in qualification.source
        calls.append((payload.profile_revision, evidence))
        return Generated(title='合成生成草稿', body='合成测试大学，本人参与基线实验。', evidence_ids=['P1'], missing_information=['待补姓名']), {'model_requests': 1}, 'synthetic-model'
    monkeypatch.setattr(service, 'call_model', model)
    assert client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS).status_code == 200
    payload = {'kind': 'resume', 'profile_revision': 1, 'request_id': str(uuid4())}
    first = client.post(BASE + '/generate', json=payload, headers=HEADERS)
    assert first.status_code == 200, first.text
    record = first.json()
    assert record['profile_revision'] == 1 and record['model'] == 'synthetic-model' and not record['reviewed']
    assert record['generation_version'] == 'materials.v1.1'
    changed = submission(revision=1); changed['student_profile']['background']['school'] = '合成新院校'
    assert client.post('/web-api/profile-intake/confirm', json=changed, headers=HEADERS).status_code == 200
    assert client.post(BASE + '/generate', json=payload, headers=HEADERS).json()['id'] == record['id']
    assert len(calls) == 1 and any(e.text == '合成测试大学' for e in calls[0][1])
    assert not any(e['text'] == '合成新院校' for e in record['evidence'])
    assert client.post(BASE + '/generate', json={**payload, 'profile_revision': 2}, headers=HEADERS).status_code == 409
    assert len(calls) == 1


def test_generation_failure_and_invalid_evidence_do_not_publish_or_auto_retry(web, monkeypatch):
    client, *_ = web
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic')
    monkeypatch.setenv('MODEL_API_BASE', 'https://api.deepseek.com/v1')
    client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS)
    calls = []
    async def unavailable(*args):
        calls.append(1)
        raise service.MaterialError('MODEL_UNAVAILABLE')
    monkeypatch.setattr(service, 'call_model', unavailable)
    payload = {'kind': 'outreach', 'profile_revision': 1, 'request_id': str(uuid4())}
    assert client.post(BASE + '/generate', json=payload, headers=HEADERS).status_code == 503
    assert client.post(BASE + '/generate', json=payload, headers=HEADERS).status_code == 409
    assert len(calls) == 1 and client.get(BASE + '/documents', headers=HEADERS).json() == []
    async def invalid(*args):
        return Generated(title='无效测试', body='无效事实出处', evidence_ids=['UNREAD_SOURCE'], missing_information=[]), {}, 'synthetic'
    monkeypatch.setattr(service, 'call_model', invalid)
    response = client.post(BASE + '/generate', json={**payload, 'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_INVALID_RESULT'
    assert client.get(BASE + '/documents', headers=HEADERS).json() == []


def test_material_page_and_browser_boundary(web):
    client, *_ = web
    assert client.get('/materials').status_code == 200
    assert client.get(BASE + '/capabilities', headers=HEADERS).json()['generation_ready'] is False
    assert client.post(BASE + '/documents', json={'kind': 'resume', 'title': 'bad', 'owner': 'other'}, headers=HEADERS).status_code == 422
    assert client.post(BASE + '/files', files={'file': ('cv.txt', b'hello')}, headers={}).status_code == 403
    assert client.post(BASE + '/generate', json={'kind': 'resume', 'profile_revision': 1, 'request_id': str(uuid4())}, headers=HEADERS).status_code == 404


def test_unread_attachment_is_not_silently_treated_as_read(web, monkeypatch):
    client, *_ = web
    client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS)
    from reportlab.pdfgen.canvas import Canvas
    output = BytesIO(); canvas = Canvas(output); canvas.showPage(); canvas.save()
    file = client.post(BASE + '/files', files={'file': ('scan.pdf', output.getvalue())}, headers=HEADERS).json()
    calls = []
    async def model(*args):
        calls.append(1)
        raise AssertionError('Unread files must be rejected before any paid call')
    monkeypatch.setattr(service, 'call_model', model)
    response = client.post(BASE + '/generate', json={'kind': 'resume', 'profile_revision': 1,
                           'request_id': str(uuid4()), 'attachment_ids': [file['id']]}, headers=HEADERS)
    assert response.status_code == 422 and response.json()['detail']['code'] == 'FILE_TEXT_UNAVAILABLE'
    assert calls == []
