"""PPT behavior with real SQLite/cookies; all model responses are local stubs."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import sqlite3
from uuid import uuid4

import pytest
from pydantic import ValidationError
from pypdf import PdfReader
from pptx import Presentation

from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.materials.ppt import service, store as ppt_store
from baoyan.modules.materials.ppt.model import GeneratedSlides, PptContent, Slide, SlideText
from baoyan.modules.materials.ppt.render import render_pdf, render_pptx, sample, scene, template_preview
from baoyan.modules.materials.schemas import DocumentRead, DocumentWrite
from baoyan.modules.materials.store import GenerationState, MaterialStore

BASE = '/web-api/materials'


def create(client, **fields):
    response = client.post(BASE + '/ppt', headers=HEADERS, json={
        'request_id': str(uuid4()), 'title': '【示例】PPT', 'template': 'ppt-classic',
        'content': sample().model_dump(mode='json'), **fields})
    assert response.status_code == 201, response.text
    return response.json()


def save_body(record, **fields):
    return dict(expected_revision=record['revision'], title=record['title'], template=record['template'],
                content=record['ppt_content'], **fields)


def test_validation_and_overflow(web):
    client, *_ = web
    normalized = Slide(title='研究\n实践', bullets=['文献\t梳理\n与讨论'], notes='第一段\n第二段')
    assert normalized.title == '研究 实践' and normalized.bullets == ['文献 梳理 与讨论']
    assert normalized.notes == '第一段\n第二段'
    assert service.sanitize('2023-2027；+1 (212) 555-0199；123456789012345678；me@example.com') == '2023-2027；[已隐去]；[已隐去]；[已隐去]'
    content = sample().model_dump()
    for bad in ({'slides': []}, {'slides': content['slides'] * 2},
                {'slides': [{**content['slides'][0], 'title': '字' * 101}]},
                {'slides': [{**content['slides'][0], 'layout': 'image'}]}):
        with pytest.raises(ValidationError):
            PptContent.model_validate(bad)
        assert client.post(BASE + '/ppt/render', headers=HEADERS, json={'content': bad}).status_code == 422
    crowded = {'slides': [{'id': 'dense', 'layout': 'cover', 'title': '长内容', 'bullets': ['字' * 240] * 8}]}
    response = client.post(BASE + '/ppt', headers=HEADERS, json={'request_id': str(uuid4()), 'content': crowded})
    assert response.status_code == 422 and response.json()['detail']['code'] == 'PPT_LAYOUT_OVERFLOW'
    assert client.get(BASE + '/documents', headers=HEADERS).json() == []


def test_old_database_migration_and_revision_templates(tmp_path):
    root = tmp_path / 'old'
    root.mkdir()
    store = MaterialStore(root)
    old = dict(id=str(uuid4()), kind='presentation', title='旧提纲', body='原始文字', revision=1,
               created_at='2026-01-01', updated_at='2026-01-01', reviewed=False)
    with sqlite3.connect(store.path) as db:
        db.executescript('CREATE TABLE documents(id TEXT PRIMARY KEY, owner TEXT, revision INTEGER, body TEXT);'
                         'CREATE TABLE versions(id TEXT, owner TEXT, revision INTEGER, body TEXT, PRIMARY KEY(id,revision));')
        db.execute('INSERT INTO documents VALUES(?,?,?,?)', (old['id'], 'alice', 1, json.dumps(old)))
        db.execute('INSERT INTO versions VALUES(?,?,?,?)', (old['id'], 'alice', 1, json.dumps(old)))
    store.init()
    store.init()
    assert store.read('alice', old['id']).body == '原始文字'
    assert store.list('alice')[0].template is None
    record = store.create('alice', DocumentWrite(kind='presentation', title='结构化'),
                          ppt_content=sample(), template='ppt-modern')
    assert store.read('alice', record.id).ppt_content == sample()
    with store.connection() as db:
        raw = json.loads(db.execute('SELECT body FROM documents WHERE id=?', (str(record.id),)).fetchone()[0])
        assert 'ppt_content' not in raw and 'template' not in raw and 'application_id' not in raw
    assert store.read('bob', record.id) is None
    assert store.read('bob', record.id, 1) is None


@pytest.mark.parametrize('template', ['ppt-classic', 'ppt-modern'])
def test_templates_pdf_png_and_editable_pptx_notes(web, template):
    client, *_ = web
    templates = client.get(BASE + '/ppt/templates', headers=HEADERS).json()
    assert [t['id'] for t in templates] == ['ppt-classic', 'ppt-modern']
    assert all(t['kind'] == 'presentation' for t in templates)
    image = client.get(BASE + f'/ppt/templates/{template}/preview', headers=HEADERS)
    assert image.status_code == 200 and image.content == template_preview(template)
    record = create(client, template=template)
    live = client.post(BASE + '/ppt/render', headers=HEADERS,
                       json={'content': record['ppt_content'], 'template': template, 'page': 24, 'width': 960}).json()
    assert live['page'] == live['page_count'] == 2
    assert live['width'] == 960 and live['height'] == 540 and live['missing_glyphs'] == []
    assert base64.b64decode(live['image'].split(',')[1]).startswith(b'\x89PNG')
    exported = client.get(BASE + f"/documents/{record['id']}/export/pdf?revision=1", headers=HEADERS)
    reader = PdfReader(BytesIO(exported.content))
    assert len(reader.pages) == 2
    assert float(reader.pages[0].mediabox.width) / float(reader.pages[0].mediabox.height) == pytest.approx(16 / 9)
    assert '科研与成长' in reader.pages[0].extract_text()
    pptx = client.get(BASE + f"/documents/{record['id']}/export/pptx?revision=1", headers=HEADERS)
    ppt = Presentation(BytesIO(pptx.content))
    assert len(ppt.slides) == 2 and ppt.slide_width / ppt.slide_height == pytest.approx(16 / 9)
    for item, slide in zip(sample().slides, ppt.slides):
        assert slide.notes_slide.notes_text_frame.text == item.notes
        texts = [s.text for s in slide.shapes if s.has_text_frame]
        assert item.title in texts
        for bullet in item.bullets:
            assert bullet in ''.join(texts)
    # The same position list drives text in both exporters, including page numbering.
    assert scene(sample().slides[0], template, 1, 2)[1][-1].text == '1 / 2'
    assert client.get(BASE + '/ppt/templates/missing/preview', headers=HEADERS).status_code == 404


def test_revisions_replay_text_compatibility_and_owner(web):
    client, _, _, _, account_dir, _ = web
    request = dict(request_id=str(uuid4()), template='ppt-classic', content=sample().model_dump(mode='json'))
    record = client.post(BASE + '/ppt', headers=HEADERS, json=request).json()
    updated = deepcopy(record['ppt_content'])
    updated['slides'][0]['title'] = '修改后的标题'
    body = save_body(record)
    body.update(template='ppt-modern', content=updated)
    response = client.put(BASE + f"/ppt/{record['id']}", headers=HEADERS, json=body)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['revision'] == 2 and saved['template'] == 'ppt-modern'
    assert client.post(BASE + '/ppt', headers=HEADERS, json=request).json() == record
    assert client.put(BASE + f"/ppt/{record['id']}", headers=HEADERS, json=body).status_code == 409
    versions = client.get(BASE + f"/documents/{record['id']}/versions", headers=HEADERS).json()
    assert [v['template'] for v in versions] == ['ppt-modern', 'ppt-classic']
    assert client.get(BASE + f"/documents/{record['id']}/versions/1", headers=HEADERS).json() == record
    assert client.get(BASE + '/documents', headers=HEADERS).json()[0]['template'] == 'ppt-modern'
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'ppt-other@example.com')
    assert client.get(BASE + f"/documents/{record['id']}", headers=HEADERS).status_code == 404
    assert client.put(BASE + f"/ppt/{record['id']}", headers=HEADERS, json=body).status_code == 404
    assert client.get(BASE + f"/documents/{record['id']}/export/pptx?revision=1", headers=HEADERS).status_code == 404
    assert client.delete(BASE + f"/documents/{record['id']}", headers=HEADERS).status_code == 404
    assert client.post(BASE + '/ppt/revise', headers=HEADERS, json=dict(request_id=str(uuid4()), document_id=record['id'],
                       content=record['ppt_content'], slide_id='example-cover', instruction='简练')).status_code == 404
    # Same request id is independent in the second account.
    assert client.post(BASE + '/ppt', headers=HEADERS, json=request).json()['id'] != record['id']


def profile(client):
    response = client.post('/web-api/profile-intake/confirm', headers=HEADERS, json=submission(
        original_profile={'contact': {'name': '林同学', 'phone': '13800000000', 'email': 'private@example.com',
                                      'id_number': '110101200001010011'}, 'student_profile': {}}))
    assert response.status_code == 200, response.text


def model_stub(monkeypatch, bad=None):
    calls = []
    async def completion(config, instructions, payload, schema, **kwargs):
        calls.append(payload)
        value = SlideText(title='本科背景', bullets=['合成测试大学 · 计算机'], notes='本人负责合成数据整理与基线实验。')
        if bad:
            value.notes = bad
        return (GeneratedSlides(slides=[value]) if schema is GeneratedSlides else value), {'model_requests': 1}, 'stub-model'
    monkeypatch.setattr(service, 'json_completion', completion)
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-ppt-key')
    return calls


def test_generation_is_grounded_private_idempotent_and_link_validated(web, monkeypatch):
    client, *_ = web
    profile(client)
    calls = model_stub(monkeypatch)
    payload = dict(request_id=str(uuid4()), template='ppt-modern', purpose='科研汇报', duration=3)
    response = client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=payload)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record['kind'] == 'presentation' and record['ppt_content']['slides'][0]['notes'].startswith('本人负责')
    assert record['profile_revision'] == 1 and record['template'] == 'ppt-modern'
    assert client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=payload).json() == record
    assert len(calls) == 1
    serialized = json.dumps(calls, ensure_ascii=False)
    assert all(secret not in serialized for secret in ('13800000000', 'private@example.com', '110101200001010011'))
    assert calls[0]['duration_minutes'] == 3
    assert client.post(BASE + '/ppt/from-profile', headers=HEADERS, json={**payload, 'duration': 5}).status_code == 409
    invalid_app = {**payload, 'request_id': str(uuid4()), 'application_id': str(uuid4())}
    assert client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=invalid_app).status_code == 404
    client.delete(BASE + f"/documents/{record['id']}", headers=HEADERS)
    assert client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=payload).status_code == 404
    assert len(calls) == 1


@pytest.mark.parametrize('bad', ['获得国家级一等奖', '发表了99篇论文', '在北京大学完成实验', '熟练掌握编程与算法', '邮箱是leak@example.com'])
def test_generation_rejects_unsupported_facts_and_cannot_repeat_failure(web, monkeypatch, bad):
    client, *_ = web
    profile(client)
    calls = model_stub(monkeypatch, bad)
    payload = dict(request_id=str(uuid4()), purpose='面试自我介绍', duration=5)
    result = client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=payload)
    assert result.status_code == 422 and result.json()['detail']['code'] == 'PPT_UNSUPPORTED_FACT', result.text
    assert client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=payload).status_code == 409
    assert len(calls) == 1 and client.get(BASE + '/documents', headers=HEADERS).json() == []


def test_revise_keeps_id_and_never_saves_until_accepted(web, monkeypatch):
    client, *_ = web
    profile(client)
    calls = model_stub(monkeypatch)
    record = create(client)
    payload = dict(request_id=str(uuid4()), document_id=record['id'], content=record['ppt_content'],
                   slide_id='example-cover', instruction='精简表达；电话13800000000；邮件private@example.com')
    result = client.post(BASE + '/ppt/revise', headers=HEADERS, json=payload)
    assert result.status_code == 200, result.text
    assert result.json()['slide']['id'] == 'example-cover'
    assert client.post(BASE + '/ppt/revise', headers=HEADERS, json=payload).json() == result.json()
    assert '13800000000' not in json.dumps(calls) and 'private@example.com' not in json.dumps(calls)
    assert len(calls) == 1
    assert client.get(BASE + f"/documents/{record['id']}", headers=HEADERS).json() == record
    assert client.post(BASE + '/ppt/revise', headers=HEADERS, json={**payload, 'request_id': str(uuid4()), 'slide_id': 'missing'}).status_code == 422


def test_rate_limits_are_durable_and_owner_scoped(tmp_path, monkeypatch):
    store = MaterialStore(tmp_path / 'materials')
    store.init()
    first = uuid4()
    assert ppt_store.reserve(store, 'alice', first, 'generate', 'a') is None
    with pytest.raises(GenerationState) as error:
        ppt_store.reserve(store, 'alice', uuid4(), 'generate', 'b')
    assert error.value.code == 'PPT_AI_IN_PROGRESS'
    assert ppt_store.reserve(store, 'bob', uuid4(), 'generate', 'b') is None
    ppt_store.finish(store, 'alice', first, error='MODEL_UNAVAILABLE')
    monkeypatch.setattr(ppt_store, 'OWNER_DAILY', 1)
    with pytest.raises(GenerationState) as error:
        ppt_store.reserve(store, 'alice', uuid4(), 'generate', 'c')
    assert error.value.code == 'PPT_AI_LIMIT_REACHED'
    monkeypatch.setattr(ppt_store, 'GLOBAL_PENDING', 1)
    with pytest.raises(GenerationState) as error:
        ppt_store.reserve(store, 'charlie', uuid4(), 'generate', 'c')
    assert error.value.code == 'PPT_AI_BUSY'


def test_optional_application_is_saved_and_owned(web, monkeypatch):
    client, _, _, _, account_dir, _ = web
    response = client.post('/web-api/applications/projects', headers=HEADERS, json=dict(request_id=str(uuid4()),
                           data=dict(school='合成目标大学', department='', program='面试', checklist=[])))
    assert response.status_code == 201, response.text
    application = response.json()['id']
    record = create(client, application_id=application)
    assert record['application_id'] == application
    assert client.get(BASE + '/documents', headers=HEADERS).json()[0]['application_id'] == application
    saved = client.put(BASE + f"/ppt/{record['id']}", headers=HEADERS, json=save_body(record)).json()
    assert saved['application_id'] == application
    profile(client)
    model_stub(monkeypatch)
    generated = client.post(BASE + '/ppt/from-profile', headers=HEADERS, json=dict(request_id=str(uuid4()),
                            application_id=application, purpose='其他', duration=5))
    assert generated.status_code == 201 and generated.json()['application_id'] == application, generated.text
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'ppt-application-other@example.com')
    for route in ('/ppt', '/ppt/from-profile'):
        response = client.post(BASE + route, headers=HEADERS, json=dict(request_id=str(uuid4()), application_id=application))
        assert response.status_code == 404, response.text
