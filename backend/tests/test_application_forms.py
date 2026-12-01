"""Fictional school forms only: native layout, private correspondence and account isolation."""
from copy import deepcopy
from contextlib import contextmanager
from io import BytesIO
import json
import sqlite3
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL
from zipfile import ZipFile

from docx import Document
from docx.shared import Pt, Inches
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, BooleanObject, DictionaryObject, FloatObject,
                          NameObject, NumberObject, TextStringObject)
import pytest

from test_web import web, HEADERS, signup
from baoyan.model_api import ModelError
from baoyan.modules.materials.forms import service
from baoyan.modules.materials.forms.native import parse, fill
from baoyan.modules.materials.forms.schemas import Mappings, Mapping, Drafts, Draft
from baoyan.modules.materials.store import MaterialStore, Conflict
from baoyan.modules.profile_intake.schemas import BasicWrite, Basic

BASE = '/web-api/materials'


def sample_docx(layout='left'):
    doc = Document()
    doc.add_paragraph('【虚构样例】某校报名表')
    if layout == 'top':
        table = doc.add_table(rows=2, cols=3)
        for c, label in enumerate(('姓名', '性别', '身份证号')):
            table.cell(0, c).text = label
    elif layout == 'merged':
        table = doc.add_table(rows=4, cols=4)
        table.cell(0, 0).text = '姓名'; table.cell(0, 2).text = '性别'
        table.cell(1, 0).merge(table.cell(1, 2)).text = '科研经历（100字以内）'
        table.cell(2, 0).merge(table.cell(2, 2))
        table.cell(1, 3).merge(table.cell(2, 3)).text = '照片'
        table.cell(3, 0).text = '签名'; table.cell(3, 2).merge(table.cell(3, 3)).text = '盖章'
    else:
        table = doc.add_table(rows=6, cols=2)
        for r, label in enumerate(('姓名', '身份证号', '电子邮箱', '民族', '籍贯', '科研经历（100字以内）')):
            table.cell(r, 0).text = label
        doc.add_paragraph('联系电话：____')
    table.style = 'Table Grid'
    for row in table.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.name = 'Fictional Font'; run.font.size = Pt(11)
    table.cell(0, 1).paragraphs[0].add_run('').bold = True
    out = BytesIO(); doc.save(out)
    return out.getvalue()


def sample_pdf(empty=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=600)
    if not empty:
        font = writer._add_object(DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')}))
        resources = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/Helv'): font})})
        widgets = []
        for i, (name, label) in enumerate((('name', '姓名'), ('id', '身份证号'), ('statement', '科研经历（100字以内）'), ('photo', '照片'), ('sign', '签名'))):
            widget = DictionaryObject({NameObject('/Type'): NameObject('/Annot'), NameObject('/Subtype'): NameObject('/Widget'),
                NameObject('/FT'): NameObject('/Tx'), NameObject('/T'): TextStringObject(name),
                NameObject('/TU'): TextStringObject(label), NameObject('/Rect'): ArrayObject([FloatObject(v) for v in (50, 500-i*70, 350, 550-i*70)]),
                NameObject('/DA'): TextStringObject('/Helv 11 Tf 0 g'), NameObject('/Ff'): NumberObject(4096 if name == 'statement' else 0),
                NameObject('/P'): page.indirect_reference, NameObject('/V'): TextStringObject('')})
            widgets.append(writer._add_object(widget))
        page[NameObject('/Annots')] = ArrayObject(widgets)
        writer._root_object[NameObject('/AcroForm')] = writer._add_object(DictionaryObject({
            NameObject('/Fields'): ArrayObject(widgets), NameObject('/DR'): resources,
            NameObject('/DA'): TextStringObject('/Helv 11 Tf 0 g'), NameObject('/NeedAppearances'): BooleanObject(False)}))
    out = BytesIO(); writer.write(out); return out.getvalue()


def structure(raw):
    from lxml import etree
    with ZipFile(BytesIO(raw)) as z:
        root = etree.fromstring(z.read('word/document.xml'))
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    return [[etree.tostring(x) for x in root.xpath(path, namespaces=ns)] for path in (
        '//w:tbl/w:tblPr', '//w:tbl/w:tblGrid', '//w:tc/w:tcPr', '//w:rPr')]


@pytest.mark.parametrize('layout,count', [('left', 7), ('top', 3), ('merged', 6)])
def test_parse_all_docx_destinations_and_preserve_structure(layout, count):
    raw = sample_docx(layout)
    content = parse('报名表.docx', raw, uuid4())
    assert len(content.fields) == count
    assert len({f.id for f in content.fields}) == count
    assert all(f.label and f.position for f in content.fields)
    for f in content.fields: f.value = '【示例】填入内容'
    output = fill(raw, content)
    before, after = Document(BytesIO(raw)), Document(BytesIO(output))
    assert len(before.tables) == len(after.tables)
    assert [len(t.rows) for t in before.tables] == [len(t.rows) for t in after.tables]
    # Original cell properties, merges, grid widths, table style and existing run properties are unchanged.
    first, second = structure(raw), structure(output)
    assert first[:3] == second[:3]
    for original in first[3]: assert original in second[3]
    if layout == 'merged':
        assert any(c.colspan == 3 for c in content.tables[0].cells)
        assert any(c.rowspan == 2 for c in content.tables[0].cells)
        assert any(f.kind == 'photo' for f in content.fields)
        assert sum(f.manual for f in content.fields) == 2
    if layout == 'top':
        assert [f.label for f in content.fields] == ['姓名', '性别', '身份证号']


def test_pdf_acroform_layout_values_and_photo():
    raw = sample_pdf()
    # Real school widgets may have an opaque empty appearance; the photograph must remain visible.
    from pypdf.generic import DecodedStreamObject
    writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
    opaque = DecodedStreamObject(); opaque.set_data(b'1 1 1 rg 0 0 300 50 re f')
    opaque.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Form'),
        NameObject('/BBox'):ArrayObject([NumberObject(x) for x in (0,0,300,50)])})
    writer.pages[0]['/Annots'][3].get_object()[NameObject('/AP')] = DictionaryObject({NameObject('/N'):writer._add_object(opaque)})
    stored = BytesIO(); writer.write(stored); raw = stored.getvalue()
    content = parse('【示例】报名表.pdf', raw, uuid4())
    assert len(content.fields) == 5
    for f in content.fields: f.value = 'fictional sample'
    out = BytesIO()
    with Image.new('RGB', (100, 150), (20,100,200)) as im: im.save(out, format='JPEG')
    output = fill(raw, content, out.getvalue())
    result = PdfReader(BytesIO(output))
    original = PdfReader(BytesIO(raw))
    assert len(result.pages) == len(original.pages)
    assert result.get_fields()['name']['/V'] == 'fictional sample'
    assert result.get_fields()['sign']['/V'] == ''
    assert list(result.pages[0].mediabox) == list(original.pages[0].mediabox)
    assert len(result.pages[0]['/Annots']) == len(original.pages[0]['/Annots'])
    assert '/XObject' in result.pages[0]['/Resources']
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(output) as rendered:
        rendered.init_forms(); page = rendered.get_page(0); bitmap = page.render(scale=1,may_draw_forms=True)
        r,g,b = bitmap.to_pil().convert('RGB').getpixel((200,285))
        assert b > r + 80 and b > g + 40
        bitmap.close(); page.close()


@pytest.mark.parametrize('name,raw,code', [('报名.doc', b'old word', 'FORM_DOC_UNSUPPORTED'),
    ('扫描.pdf', sample_pdf(True), 'FORM_PDF_NO_FIELDS'), ('报名.txt', b'text', 'FORM_FORMAT_UNSUPPORTED')])
def test_reject_unsupported(name, raw, code):
    with pytest.raises(ModelError) as error: parse(name, raw, uuid4())
    assert error.value.code == code


def model_stub(monkeypatch, *, fabricate=False):
    calls = []
    async def completion(config, instructions, payload, schema, **kwargs):
        calls.append(deepcopy(payload))
        if schema == Mappings:
            aliases = {'姓名': 'name', '身份证号': 'id_number', '电子邮箱': 'email', '民族': 'ethnicity', '联系电话': 'phone', '性别': 'gender'}
            return Mappings(items=[Mapping(id=f['id'], profile_field=next((v for k,v in aliases.items() if k in f['label']), None),
                long_text='科研经历' in f['label']) for f in payload['labels']]), {}, 'stub'
        return Drafts(items=[Draft(id=f['id'], text='获得国家级一等奖99项' if fabricate else '参与课程项目',
            evidence_ids=[payload['evidence'][0]['id']]) for f in payload['fields']]), {}, 'stub'
    monkeypatch.setattr(service, 'json_completion', completion)
    monkeypatch.setattr(service.ModelConfig, 'from_env', lambda: object())
    return calls


def seed(client):
    response = client.put('/web-api/profile-intake/basic', headers=HEADERS, json=dict(expected_revision=0, request_id=str(uuid4()),
        basic={'name':'【示例】林同学', 'id_number':'123456200401020019', 'phone':'13800000000', 'email':'lin@example.org'}))
    assert response.status_code == 200, response.text
    record_id = str(uuid4())
    response = client.put('/web-api/profile-intake/records/'+record_id, headers=HEADERS,
        json=dict(expected_revision=1, request_id=str(uuid4()), record=dict(id=record_id, category='project', name='课程项目', description=['参与课程项目'])))
    assert response.status_code == 200, response.text


def upload(client, raw=None, name='【示例】报名.docx'):
    response = client.post(BASE+'/forms/upload', headers=HEADERS,
        data={'request_id':str(uuid4())}, files={'file':(name, raw or sample_docx())})
    assert response.status_code == 201, response.text
    return response.json()


def analyze(client, file, **kwargs):
    payload = dict(file_id=file['id'], request_id=str(uuid4()), **kwargs)
    response = client.post(BASE+'/forms/analyze', headers=HEADERS, json=payload)
    assert response.status_code == 201, response.text
    return response.json(), payload


def save_payload(client, document, **edits):
    latest = client.get('/web-api/profile-intake', headers=HEADERS).json()['latest']
    return dict(request_id=str(uuid4()), expected_revision=document['revision'], expected_profile_revision=latest['profile_revision'] if latest else 0,
        title=document['title'], photo_file_id=document['form']['photo_file_id'],
        values=[dict(id=f['id'], value=edits.get(f['label'], f['value'])) for f in document['form']['fields']])


def test_full_form_flow_private_mapping_writeback_idempotence_and_package(web, monkeypatch):
    client, *_ = web
    calls = model_stub(monkeypatch)
    seed(client)
    file = upload(client)
    doc, payload = analyze(client, file)
    assert client.post(BASE+'/forms/analyze', headers=HEADERS, json=payload).json() == doc
    assert len(calls) == 2
    fields = {f['label']:f for f in doc['form']['fields']}
    assert fields['姓名']['value'] == '【示例】林同学' and fields['姓名']['source'] == 'profile'
    assert fields['身份证号']['value'] == '123456200401020019'
    assert fields['民族']['source'] == fields['籍贯']['source'] == 'missing'
    assert fields['科研经历（100字以内）']['source'] == 'ai'
    model_text = json.dumps(calls, ensure_ascii=False)
    assert all(v not in model_text for v in ('123456200401020019', '13800000000', 'lin@example.org'))
    assert '【示例】林同学' not in json.dumps(calls[0], ensure_ascii=False)
    save = save_payload(client, doc, 民族='汉族', 籍贯='【示例】某地')
    response = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=save)
    assert response.status_code == 200, response.text
    saved = response.json()
    before_replay = client.get('/web-api/profile-intake', headers=HEADERS).json()
    assert client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=save).json() == saved
    assert client.get('/web-api/profile-intake', headers=HEADERS).json() == before_replay
    latest = client.get('/web-api/profile-intake', headers=HEADERS).json()['latest']
    assert latest['basic']['ethnicity'] == '汉族' and latest['basic']['form_fields']['籍贯'] == '【示例】某地'
    assert latest['basic']['phone'] == '13800000000'
    assert latest['profile_revision'] == saved['profile_revision'] == 3
    output_id = saved['form']['output_file_id']
    output = client.get(BASE+'/files/'+output_id+'/download', headers=HEADERS).content
    assert b'PK' == output[:2]
    assert structure(sample_docx())[:3] == structure(output)[:3]
    assert '123456200401020019' in '\n'.join(c.text for row in Document(BytesIO(output)).tables[0].rows for c in row.cells)
    assert client.get(BASE+'/documents/'+doc['id']+'/export/docx', headers=HEADERS).content == output
    assert client.get(BASE+'/documents/'+doc['id']+'/export/pdf', headers=HEADERS).status_code == 422
    assert client.delete(BASE+'/files/'+file['id'], headers=HEADERS).status_code == 409
    assert client.delete(BASE+'/files/'+output_id, headers=HEADERS).status_code == 409
    package = client.post(BASE+'/packages', headers=HEADERS, json=dict(request_id=str(uuid4()),title='【示例】提交文件',confirmed=True,
        items=[dict(source='document',id=doc['id'],revision=saved['revision'],format='docx')]))
    assert package.status_code == 201, package.text
    archive = client.get(BASE+'/packages/'+package.json()['id']+'/download',headers=HEADERS).content
    with ZipFile(BytesIO(archive)) as z:
        assert any(z.read(n)==output for n in z.namelist() if n.endswith('.docx'))
    second, _ = analyze(client, file)
    assert next(f for f in second['form']['fields'] if f['label']=='籍贯')['source'] == 'profile'
    assert next(f for f in second['form']['fields'] if f['label']=='民族')['value'] == '汉族'


def test_fabrication_rejected_and_model_request_failure_durable(web, monkeypatch):
    client, *_ = web
    calls = model_stub(monkeypatch, fabricate=True)
    seed(client)
    doc, _ = analyze(client, upload(client))
    assert next(f for f in doc['form']['fields'] if f['kind']=='long')['source'] == 'missing'
    async def failure(*args, **kwargs): raise ModelError('MODEL_QUOTA', 503)
    monkeypatch.setattr(service, 'json_completion', failure)
    payload = dict(file_id=doc['form']['template_file_id'],request_id=str(uuid4()))
    first = client.post(BASE+'/forms/analyze', headers=HEADERS,json=payload)
    assert first.status_code == 503 and first.json()['detail']['code']=='MODEL_QUOTA'
    monkeypatch.setattr(service, 'json_completion', lambda *args: pytest.fail('failed requests must not charge again'))
    assert client.post(BASE+'/forms/analyze',headers=HEADERS,json=payload).json() == first.json()


def test_form_account_isolation_and_stale_tab(web, monkeypatch):
    client, _, _, _, account_dir, first = web
    model_stub(monkeypatch)
    doc, payload = analyze(client, upload(client))
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'second-forms@example.org')
    assert client.get(BASE+'/documents/'+doc['id'],headers=HEADERS).status_code == 404
    assert client.post(BASE+'/forms/analyze',headers=HEADERS,json={**payload,'request_id':str(uuid4())}).status_code == 404
    assert client.put(BASE+'/forms/'+doc['id'], headers=HEADERS,json=save_payload(client,doc)).status_code == 404
    assert client.post(BASE+'/forms/analyze',headers={**HEADERS,'X-Workspace-User':first['id']},json=payload).status_code == 409
    assert client.get(BASE+'/forms/templates', headers=HEADERS).json() == []


def test_application_link_and_template_selection(web, monkeypatch):
    client, *_ = web
    model_stub(monkeypatch)
    item_id = str(uuid4())
    project = client.post('/web-api/applications/projects',headers=HEADERS,json=dict(request_id=str(uuid4()),data=dict(
        school='【示例】某校',checklist=[dict(id=item_id,title='报名申请表')]))).json()
    doc, _ = analyze(client, upload(client), application_id=project['id'],item_id=item_id)
    result = client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=save_payload(client,doc,姓名='【示例】同学'))
    assert result.status_code == 200, result.text
    project = client.get('/web-api/applications/projects/'+project['id'],headers=HEADERS).json()
    item = project['data']['checklist'][0]
    assert item['done'] and item['material_id'] == doc['id'] and item['material_revision'] == 2
    templates = client.get(BASE+'/forms/templates?application_id='+project['id'],headers=HEADERS).json()
    assert templates[0]['id'] == doc['form']['template_file_id']


def test_old_material_database_and_basic_json_are_backward_compatible(tmp_path):
    store = MaterialStore(tmp_path/'materials'); store.init()
    doc = store.create('owner', service.DocumentWrite(kind='statement',title='【示例】旧材料',body='旧内容'))
    with store.connection() as db:
        raw = json.loads(db.execute('SELECT body FROM documents').fetchone()[0]); assert 'form' not in raw
        old = json.dumps(raw,ensure_ascii=False)
        db.execute('UPDATE documents SET body=?',(old,)); db.execute('UPDATE versions SET body=?',(old,))
    store.init(); store.init()
    assert store.read('owner', doc.id).form is None
    assert store.read('owner', doc.id).body == '旧内容'
    with store.connection() as db: assert db.execute('SELECT body FROM documents').fetchone()[0] == old
    assert Basic.model_validate({'name':'旧姓名'}).form_fields == {}


def test_pdf_chinese_normal_appearance_is_embedded_and_value_stays_editable():
    raw = sample_pdf()
    content = parse('报名.pdf',raw,uuid4())
    field = next(f for f in content.fields if f.position.pdf_field == 'name')
    field.value = '【示例】林同学'
    output = fill(raw,content)
    reader = PdfReader(BytesIO(output))
    assert reader.get_fields()['name']['/V'] == field.value
    widget = reader.pages[0]['/Annots'][0].get_object()
    assert widget['/DA'] == '/Helv 11 Tf 0 g'
    assert any('Yanlu' in str(font.get_object().get('/BaseFont','')) for font in widget['/AP']['/N']['/Resources']['/Font'].values())
    # Render the real annotation appearance; it must visibly differ from the blank template.
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(output) as pdf, pdfium.PdfDocument(raw) as blank:
        pdf.init_forms(); blank.init_forms()
        page = pdf.get_page(0); old_page = blank.get_page(0)
        bitmap = page.render(scale=1,may_draw_forms=True); old = old_page.render(scale=1,may_draw_forms=True)
        assert bitmap.to_pil().tobytes() != old.to_pil().tobytes()
        bitmap.close(); old.close(); page.close(); old_page.close()


def test_limits_parsed_and_server_validates_before_profile_changes(web,monkeypatch):
    from baoyan.modules.materials.forms.native import field
    from baoyan.modules.materials.forms.schemas import Position
    maximum = field('a','个人陈述（100-300字）',Position(paragraph=0))
    assert maximum.min_length == 100 and maximum.max_length == 300
    minimum = field('b','个人陈述（不少于200字）',Position(paragraph=0))
    assert minimum.min_length == 200 and minimum.max_length == 6000
    english = field('c','personal statement (10 words)',Position(paragraph=0))
    assert english.limit_unit == 'words' and service.valid_length(english,'a long sentence with five words')
    client,*_ = web; model_stub(monkeypatch); seed(client)
    doc,_ = analyze(client,upload(client))
    payload = save_payload(client,doc,民族='汉族',**{'科研经历（100字以内）':'字'*101})
    response = client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=payload)
    assert response.status_code == 422
    assert client.get('/web-api/profile-intake',headers=HEADERS).json()['latest']['basic']['ethnicity'] == ''


@pytest.mark.parametrize('failure', ['stale', 'race', 'commit', 'transaction_commit', 'profile', 'request_id'])
def test_failed_form_save_preserves_exact_profile_and_cleans_output(web, monkeypatch, failure):
    client, *_, user = web
    model_stub(monkeypatch); seed(client)
    doc, _ = analyze(client, upload(client))
    payload = save_payload(client, doc, 民族='汉族')
    materials, profiles = client.app.state.materials, client.app.state.profiles
    staged = []
    original_write = service.write_basic
    def staged_basic(*args, **kwargs):
        result = original_write(*args, **kwargs)
        staged.append(result.profile_revision)
        assert kwargs['db'].execute('SELECT MAX(revision) FROM profiles WHERE owner=?', (user['id'],)).fetchone()[0] == 3
        assert profiles.status(user['id']).latest.profile_revision == 2
        return result
    monkeypatch.setattr(service, 'write_basic', staged_basic)
    if failure == 'stale':
        payload['expected_revision'] = doc['revision'] + 1
    elif failure == 'profile':
        payload['expected_profile_revision'] = 1
    elif failure == 'request_id':
        occupied = materials.commit(user['id'], payload['request_id'], 'another-operation',
                                    service.DocumentWrite(kind='statement', title='【示例】其他操作', body='内容'))
        assert occupied
    elif failure == 'race':
        original_add = materials.add_file
        def concurrent_edit(*args, **kwargs):
            output = original_add(*args, **kwargs)
            # Another tab wins after the early revision check but before the locked preflight.
            materials.commit(user['id'], uuid4(), 'concurrent-edit',
                service.DocumentWrite(kind='application_form', title='【示例】另一标签页', body=doc['body']),
                identifier=doc['id'], expected_revision=doc['revision'])
            return output
        monkeypatch.setattr(materials, 'add_file', concurrent_edit)
    elif failure == 'commit':
        def fail_after_profile(*args, **kwargs):
            # The profile is staged in this transaction, invisible to concurrent readers.
            assert kwargs['db'].in_transaction
            raise Conflict()
        monkeypatch.setattr(materials, 'commit', fail_after_profile)
    else:
        connection = materials.connection
        @contextmanager
        def failed_sqlite_commit():
            with connection() as db:
                yield db
                if db.execute('SELECT 1 FROM material_commits WHERE owner=? AND request_id=?',
                              (user['id'], payload['request_id'])).fetchone():
                    # All SQL, including profile write, succeeded; the material COMMIT still fails.
                    raise Conflict()
        monkeypatch.setattr(materials, 'connection', failed_sqlite_commit)
    before = client.get('/web-api/profile-intake', headers=HEADERS).json()
    before_files = {str(f.id) for f in materials.files(user['id'])}
    before_bytes = {p.name for p in (materials.root/'files').iterdir()}
    with profiles.connection() as db:
        before_rows = [tuple(row) for row in db.execute('SELECT * FROM profiles ORDER BY owner,revision')]
    response = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=payload)
    assert response.status_code == 409, response.text
    assert staged == ([3] if failure in ('commit', 'transaction_commit') else [])
    assert client.get('/web-api/profile-intake', headers=HEADERS).json() == before
    with profiles.connection() as db:
        assert [tuple(row) for row in db.execute('SELECT * FROM profiles ORDER BY owner,revision')] == before_rows
    assert {str(f.id) for f in materials.files(user['id'])} == before_files
    assert {p.name for p in (materials.root/'files').iterdir()} == before_bytes


def test_concurrent_form_replay_skips_profile_write_and_discards_own_output(web, monkeypatch):
    client, *_, user = web
    model_stub(monkeypatch); seed(client)
    doc, _ = analyze(client, upload(client))
    payload = save_payload(client, doc, 民族='汉族')
    materials = client.app.state.materials
    original_add = materials.add_file
    winner = []
    def winning_request(*args, **kwargs):
        output = original_add(*args, **kwargs)
        monkeypatch.setattr(materials, 'add_file', original_add)
        result = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=payload)
        assert result.status_code == 200, result.text
        winner.append(result.json())
        return output
    monkeypatch.setattr(materials, 'add_file', winning_request)
    result = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=payload)
    assert result.status_code == 200 and result.json() == winner[0]
    assert client.get('/web-api/profile-intake', headers=HEADERS).json()['latest']['profile_revision'] == 3
    assert {str(f.id) for f in materials.files(user['id'])} == {doc['form']['template_file_id'], winner[0]['form']['output_file_id']}


def test_profile_commit_failure_keeps_committed_material_output_and_old_profile(web, monkeypatch):
    client, *_, user = web
    model_stub(monkeypatch); seed(client)
    doc, _ = analyze(client, upload(client))
    payload = save_payload(client, doc, 民族='汉族')
    materials, profiles = client.app.state.materials, client.app.state.profiles
    before = client.get('/web-api/profile-intake', headers=HEADERS).json()
    request_id = str(uuid5(NAMESPACE_URL, 'forms.basic:' + user['id'] + ':' + payload['request_id']))
    connection = profiles.connection
    @contextmanager
    def fail_profile_commit():
        with connection() as db:
            yield db
            if db.in_transaction and db.execute('SELECT 1 FROM profiles WHERE owner=? AND request_id=?',
                                               (user['id'], request_id)).fetchone():
                raise Conflict()
    monkeypatch.setattr(profiles, 'connection', fail_profile_commit)
    response = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=payload)
    assert response.status_code == 409, response.text
    assert client.get('/web-api/profile-intake', headers=HEADERS).json() == before
    saved = materials.read(user['id'], doc['id'])
    assert saved.revision == 2 and saved.form.output_file_id
    output, data = service.file_bytes(materials, user['id'], saved.form.output_file_id)
    assert data.startswith(b'PK') and output.id == saved.form.output_file_id
    # Replay never repeats the profile mutation, even at this documented two-database boundary.
    response = client.put(BASE+'/forms/'+doc['id'], headers=HEADERS, json=payload)
    assert response.status_code == 200 and response.json()['revision'] == 2
    assert client.get('/web-api/profile-intake', headers=HEADERS).json() == before


def test_request_conflicts_quota_and_wrong_photo_owner(web,monkeypatch):
    client,_,_,_,account_dir,owner = web
    model_stub(monkeypatch)
    doc,payload = analyze(client,upload(client))
    different = upload(client,sample_docx('top'))
    assert client.post(BASE+'/forms/analyze',headers=HEADERS,json={**payload,'file_id':different['id']}).status_code == 409
    denied = save_payload(client,doc); denied['photo_file_id'] = str(uuid4())
    assert client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=denied).status_code == 404
    profiles = client.app.state.profiles
    with profiles.connection() as db:
        day = service.datetime.now(service.timezone.utc).date().isoformat()
        for _ in range(200): db.execute('INSERT INTO assist_calls VALUES(?,?,?,?,?,?)',(owner['id'],str(uuid4()),'test-budget',day,'failed','{}'))
    monkeypatch.setattr(service,'json_completion',lambda *a,**kw: pytest.fail('no call when daily budget exhausted'))
    limited = client.post(BASE+'/forms/analyze',headers=HEADERS,json={**payload,'request_id':str(uuid4())})
    assert limited.status_code == 429 and limited.json()['detail']['code']=='MODEL_DAILY_LIMIT'


def test_format_errors_surface_through_real_upload_boundary(web):
    client,*_ = web
    for name,raw,code in [('旧文件.doc',b'old doc','FORM_DOC_UNSUPPORTED'),('扫描.pdf',sample_pdf(True),'FORM_PDF_NO_FIELDS')]:
        response = client.post(BASE+'/forms/upload',headers=HEADERS,files={'file':(name,raw)},data={'request_id':str(uuid4())})
        assert response.status_code == 422 and response.json()['detail']['code']==code


def test_unchanged_old_form_does_not_roll_back_newer_basic_fields(web,monkeypatch):
    client,*_ = web; model_stub(monkeypatch); seed(client)
    doc,_ = analyze(client,upload(client))
    profile = client.get('/web-api/profile-intake',headers=HEADERS).json()['latest']
    basic = profile['basic']; basic['name'] = '【示例】较新姓名'
    response = client.put('/web-api/profile-intake/basic',headers=HEADERS,json=dict(
        expected_revision=profile['profile_revision'],request_id=str(uuid4()),basic=basic))
    assert response.status_code == 200,response.text
    payload = save_payload(client,doc,民族='汉族')
    saved = client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=payload)
    assert saved.status_code == 200,saved.text
    basic = client.get('/web-api/profile-intake',headers=HEADERS).json()['latest']['basic']
    assert basic['name'] == '【示例】较新姓名' and basic['ethnicity'] == '汉族'


def test_pdf_checkbox_states_are_editable_without_running_actions():
    from pypdf.generic import DecodedStreamObject
    writer = PdfWriter(clone_from=PdfReader(BytesIO(sample_pdf())))
    widget = writer.pages[0]['/Annots'][0].get_object()
    widget[NameObject('/FT')] = NameObject('/Btn')
    widget[NameObject('/TU')] = TextStringObject('同意声明')
    widget[NameObject('/V')] = NameObject('/Off')
    appearances = DictionaryObject()
    for state,draw in [('/Yes',b'0 0 20 20 re f'),('/Off',b'')]:
        stream=DecodedStreamObject(); stream.set_data(draw)
        stream.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Form'),
            NameObject('/BBox'):ArrayObject([NumberObject(x) for x in (0,0,20,20)])})
        appearances[NameObject(state)] = writer._add_object(stream)
    widget[NameObject('/AP')] = DictionaryObject({NameObject('/N'):appearances})
    raw=BytesIO(); writer.write(raw)
    content = parse('声明.pdf',raw.getvalue(),uuid4())
    field = next(f for f in content.fields if f.label=='同意声明')
    assert not field.manual and field.options == ['选中','不选']
    field.value = '选中'
    result=PdfReader(BytesIO(fill(raw.getvalue(),content)))
    assert result.get_fields()['name']['/V'] == '/Yes'
    assert result.pages[0]['/Annots'][0].get_object()['/AS'] == '/Yes'


def test_legacy_profile_database_accepts_versioned_custom_basic_without_rewriting_old_rows(tmp_path):
    from baoyan.modules.profile_intake.store import ProfileStore
    profiles = ProfileStore(tmp_path/'legacy-profile.sqlite3'); profiles.init()
    first = profiles.edit_portfolio('owner',BasicWrite(expected_revision=0,request_id=uuid4(),basic=Basic(name='【示例】旧姓名')),'basic')
    legacy = first.model_dump(mode='json'); legacy['basic'].pop('form_fields')
    legacy_json = json.dumps(legacy,ensure_ascii=False)
    with profiles.connection() as db: db.execute('UPDATE profiles SET body=?',(legacy_json,))
    profiles.init(); profiles.init()
    latest = profiles.status('owner').latest
    assert latest.profile_revision == 1 and latest.basic.form_fields == {}
    basic = latest.basic.model_copy(deep=True); basic.form_fields['籍贯'] = '【示例】某地'
    write = BasicWrite(expected_revision=1,request_id=uuid4(),basic=basic)
    saved = profiles.edit_portfolio('owner',write,'basic')
    assert saved.profile_revision == 2 and saved.basic.form_fields == {'籍贯':'【示例】某地'}
    assert profiles.edit_portfolio('owner',write,'basic') == saved
    with profiles.connection() as db:
        assert db.execute('SELECT body FROM profiles WHERE revision=1').fetchone()[0] == legacy_json


def test_user_completed_missing_long_text_is_remembered_but_ai_draft_is_not(web,monkeypatch):
    client,*_ = web; model_stub(monkeypatch)
    file = upload(client)
    doc,_ = analyze(client,file)
    field = next(f for f in doc['form']['fields'] if f['kind']=='long')
    assert field['source'] == 'missing'
    saved = client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=save_payload(client,doc,**{field['label']:'【示例】本人补写的课程经历'}))
    assert saved.status_code == 200,saved.text
    profile = client.get('/web-api/profile-intake',headers=HEADERS).json()['latest']
    assert profile['basic']['form_fields'][service.label_key(field['label'])] == '【示例】本人补写的课程经历'
    from baoyan.modules.profile_intake.context import profile_facts
    actual = client.app.state.profiles.status(client.get('/web-api/auth/me',headers=HEADERS).json()['id']).latest
    assert '本人补写' not in json.dumps([f.model_dump() for f in profile_facts(actual)],ensure_ascii=False)
    again,_ = analyze(client,file)
    reused = next(f for f in again['form']['fields'] if f['kind']=='long')
    assert reused['source'] == 'profile' and reused['value'] == '【示例】本人补写的课程经历'


def test_copied_form_keeps_native_output_without_relinking_original_application(web,monkeypatch):
    client,*_ = web; model_stub(monkeypatch)
    item_id=str(uuid4())
    application=client.post('/web-api/applications/projects',headers=HEADERS,json=dict(request_id=str(uuid4()),data=dict(
        school='【示例】某校',checklist=[dict(id=item_id,title='申请表')]))).json()
    doc,_=analyze(client,upload(client),application_id=application['id'],item_id=item_id)
    saved=client.put(BASE+'/forms/'+doc['id'],headers=HEADERS,json=save_payload(client,doc)).json()
    copied=client.post(BASE+'/documents/'+doc['id']+'/copies',headers=HEADERS,json=dict(
        request_id=str(uuid4()),source_revision=saved['revision'],title='【示例】通用副本')).json()
    assert copied['form']['application_id'] is None and copied['form']['item_id'] is None
    exported=client.get(BASE+'/documents/'+copied['id']+'/export/docx',headers=HEADERS)
    assert exported.status_code==200 and exported.content.startswith(b'PK')
    changed=client.put(BASE+'/forms/'+copied['id'],headers=HEADERS,json=save_payload(client,copied,姓名='【示例】新副本姓名'))
    assert changed.status_code==200,changed.text
    original=client.get('/web-api/applications/projects/'+application['id'],headers=HEADERS).json()
    assert original['data']['checklist'][0]['material_id']==doc['id']


def test_long_field_revise_privacy_grounding_replay_and_no_profile_promotion(web, monkeypatch):
    client, *_ = web
    seed(client); initial_calls = model_stub(monkeypatch)
    file = upload(client)
    doc, _ = analyze(client, file, requirements='写得简洁。联系13800000000 hello@example.com')
    assert initial_calls[-1]['requirements'].startswith('写得简洁。')
    assert '13800000000' not in str(initial_calls) and 'hello@example.com' not in str(initial_calls)
    field = next(f for f in doc['form']['fields'] if f['kind'] == 'long')
    calls = []
    async def revised(config, instructions, context, schema, **kwargs):
        calls.append(context)
        return Drafts(items=[Draft(id=field['id'], text='本人参与课程项目。', evidence_ids=[context['evidence'][0]['id']])]), {}, 'stub'
    monkeypatch.setattr(service, 'json_completion', revised)
    body = {'request_id': str(uuid4()), 'document_id': doc['id'], 'field_id': field['id'], 'value': '13800000000 hello@example.com', 'instruction': '精简，联系13800000000 hello@example.com'}
    response = client.post(BASE + '/forms/revise', headers=HEADERS, json=body)
    assert response.status_code == 200, response.text
    assert response.json()['value'] == '本人参与课程项目。' and not response.json()['dropped']
    assert client.post(BASE + '/forms/revise', headers=HEADERS, json=body).json() == response.json()
    assert len(calls) == 1 and '13800000000' not in str(calls) and 'hello@example.com' not in str(calls)
    payload = save_payload(client, doc, **{field['label']: response.json()['value']})
    payload['ai_field_ids'] = [field['id']]
    saved = client.put(BASE + '/forms/' + doc['id'], headers=HEADERS, json=payload)
    assert saved.status_code == 200, saved.text
    latest = client.get('/web-api/profile-intake', headers=HEADERS).json()['latest']
    assert service.label_key(field['label']) not in latest['basic']['form_fields']
    async def fabricated(config, instructions, context, schema, **kwargs):
        return Drafts(items=[Draft(id=field['id'], text='获得国家奖学金999次。', evidence_ids=[context['evidence'][0]['id']])]), {}, 'stub'
    monkeypatch.setattr(service, 'json_completion', fabricated)
    rejected = client.post(BASE + '/forms/revise', headers=HEADERS, json={**body, 'request_id': str(uuid4())})
    assert rejected.status_code == 200 and rejected.json()['value'] == body['value'] and rejected.json()['dropped']
    short = next(f for f in doc['form']['fields'] if f['kind'] == 'short')
    assert client.post(BASE + '/forms/revise', headers=HEADERS, json={**body, 'request_id': str(uuid4()), 'field_id': short['id']}).status_code == 422
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, web[4], 'form-revise-other@example.org')
    assert client.post(BASE + '/forms/revise', headers=HEADERS, json={**body, 'request_id': str(uuid4())}).status_code == 404
