"""Contract fixtures exercise file filling, native downloads and real office conversion."""
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pypdf import PdfReader
from pydantic import ValidationError

from test_web import HEADERS, signup, web
from template_fixtures import make_templates
from baoyan.modules.materials.templates.registry import scan, registry, get
from baoyan.modules.materials.templates.engine import word, ppt, LAYOUTS
from baoyan.modules.materials.resume.model import ResumeContent, sample
from baoyan.modules.materials.ppt.model import PptContent, Slide
from baoyan.modules.materials import office

BASE='/web-api/materials'

@pytest.fixture
def library(tmp_path,monkeypatch):
    root=make_templates(tmp_path/'templates')
    monkeypatch.setenv('BAOYAN_TEMPLATE_ROOT',str(root))
    return root


def test_registry_contract_and_fail_open(library,caplog):
    assert len(scan(library))==4
    def alter(identifier,**changes):
        path=library/identifier/'meta.json';data=json.loads(path.read_text());data.update(changes);path.write_text(json.dumps(data))
    alter('resume-fixture-en',tags=['非法'])
    (library/'resume-fixture-cn'/'sample.docx').unlink()
    alter('ppt-fixture-blue',id='ppt-modern')
    assert list(scan(library))==['latex-fixture-cv']
    assert 'Skipping invalid template' in caplog.text
    alter('latex-fixture-cv',id='resume-fixture-cn')
    assert not scan(library)


def test_word_language_empty_long_special_and_photo(library):
    content=sample();content.basics.name='张 & < > 同学'
    image=BytesIO();Image.new('RGB',(50,70),'gray').save(image,format='PNG')
    for identifier in ('resume-fixture-cn','resume-fixture-en'):
        entry=get(identifier)
        for value in (ResumeContent(),content):
            for photo in (None,image.getvalue()):
                result=Document(BytesIO(word(value,entry,photo)))
                assert len(result.inline_shapes)==int(entry.meta.photo and bool(photo))
                for shape in result.inline_shapes:
                    assert all(shape._inline.get(edge)=='0' for edge in ('distT','distB','distL','distR'))
                if value.basics.name:assert result.paragraphs[0].text==value.basics.name
        long=content.model_copy(deep=True)
        long.sections[1].entries[0].bullets=['中文内容 '+('very long text '*25)]*10
        assert 'very long text' in '\n'.join(p.text for p in Document(BytesIO(word(long,entry))).paragraphs)
    for section in content.sections: section.title=''
    english=Document(BytesIO(word(content,get('resume-fixture-en'))))
    assert 'Education' in '\n'.join(p.text for p in english.paragraphs)


def test_ppt_all_layouts_pictures_notes_and_overflow(library):
    content=PptContent(slides=[Slide(layout=layout,title=layout,bullets=['第一项','第二项'],notes='讲稿 '+layout) for layout in LAYOUTS])
    output=ppt(content,get('ppt-fixture-blue'))
    presentation=Presentation(BytesIO(output));assert len(presentation.slides)==7
    for index,slide in enumerate(presentation.slides):
        assert slide.notes_slide.notes_text_frame.text=='讲稿 '+LAYOUTS[index]
        assert any(s.shape_type==13 for s in slide.shapes)
        assert next(s for s in slide.shapes if s.name=='title').text==LAYOUTS[index]
        assert all(s.text_frame.auto_size==MSO_AUTO_SIZE.NONE for s in slide.shapes if s.has_text_frame)
    assert next(s for s in presentation.slides[2].shapes if s.name=='number').text=='01'
    # Chapter numbers count section slides only, wherever they fall in the deck.
    sections=PptContent(slides=[Slide(layout=layout,title=layout) for layout in ('cover','section','bullets','bullets','section')])
    numbered=Presentation(BytesIO(ppt(sections,get('ppt-fixture-blue'))))
    assert [next(s for s in numbered.slides[i].shapes if s.name=='number').text for i in (1,4)]==['01','02']
    content=PptContent(slides=[Slide(title='密集',bullets=['字'*240]*8)])
    with pytest.raises(ValueError,match='PPT_LAYOUT_OVERFLOW'):ppt(content,get('ppt-fixture-blue'))


def test_office_busy_missing_cache_and_eviction(tmp_path,monkeypatch):
    class Busy:
        def acquire(self,timeout):assert timeout==90;return False
    with patch.object(office,'SLOTS',Busy()):
        with pytest.raises(office.OfficeError,match='OFFICE_BUSY'):office.pdf_cache(b'raw','docx',b'busy',tmp_path)
    monkeypatch.setenv('BAOYAN_SOFFICE','/missing/soffice')
    with pytest.raises(office.OfficeError,match='OFFICE_UNAVAILABLE'):office.pdf_cache(b'raw','docx',b'missing',tmp_path)
    monkeypatch.setenv('BAOYAN_SOFFICE','true')
    monkeypatch.setenv('XDG_CACHE_HOME',str(tmp_path/'shared-cache'))
    def conversion(command,environment):
        config=Path(environment['FONTCONFIG_FILE']);assert config.is_file()
        assert 'Noto Serif CJK SC' in config.read_text()
        assert str(tmp_path/'shared-cache'/'fontconfig') in config.read_text()
        Path(command[-1]).with_suffix('.pdf').write_bytes(b'%PDF-fixture')
    with patch.object(office,'convert',side_effect=conversion) as run:
        assert office.pdf_cache(b'raw','docx',b'same',tmp_path)==b'%PDF-fixture'
        assert office.pdf_cache(b'new zip timestamps','docx',b'same',tmp_path)==b'%PDF-fixture'
        assert run.call_count==1
        monkeypatch.setattr(office,'CACHE_BYTES',15)
        office.pdf_cache(b'raw','pptx',b'next',tmp_path)
        assert len(list((tmp_path/'office-cache').glob('*.pdf')))==1


def test_authenticated_catalog_download_and_native_journeys(web,library,monkeypatch):
    client,_,_,_,account_dir,_=web
    # Runtime test root is selected before the requests; production scans at application assembly.
    data=client.get(BASE+'/template-library',headers=HEADERS).json();assert len(data)==4
    assert [t['id'] for t in client.get(BASE+'/templates',headers=HEADERS).json()]==['classic','modern']
    assert [t['id'] for t in client.get(BASE+'/ppt/templates',headers=HEADERS).json()]==['ppt-classic','ppt-modern']
    for meta in data:
        response=client.get(BASE+f"/template-library/{meta['id']}/download",headers=HEADERS)
        assert response.status_code==200 and "filename*=UTF-8''" in response.headers['content-disposition']
        assert response.content.startswith(b'PK')
        assert client.get(BASE+f"/template-library/{meta['id']}/images/preview-1.png",headers=HEADERS).content.startswith(b'\x89PNG')
    for suffix in ('missing/download','resume-fixture-cn/images/meta.json','resume-fixture-cn/images/preview-7.png'):
        assert client.get(BASE+'/template-library/'+suffix,headers=HEADERS).status_code==404
    from baoyan.modules.materials.resume.schemas import ResumeCreate
    from baoyan.modules.materials.ppt.model import PptCreate
    with pytest.raises(ValidationError):ResumeCreate(request_id=uuid4(),template='ppt-fixture-blue')
    with pytest.raises(ValidationError):PptCreate(request_id=uuid4(),template='resume-fixture-cn')
    # Real LibreOffice smoke, no model call, and owner isolation on every stored record.
    for path,identifier,content,extension in [('resume','resume-fixture-cn',sample().model_dump(mode='json'),'docx'),
        ('ppt','ppt-fixture-blue',PptContent(slides=[Slide(layout=l,title='【示例】研究',bullets=['整理文献'],notes='讲稿') for l in LAYOUTS]).model_dump(mode='json'),'pptx')]:
        response=client.post(BASE+'/'+path,headers=HEADERS,json=dict(request_id=str(uuid4()),template=identifier,content=content))
        assert response.status_code==201,response.text
        record=response.json()
        render=client.post(BASE+'/'+path+'/render',headers=HEADERS,json=dict(template=identifier,content=content))
        assert render.status_code==200,render.text
        assert render.json()['image'].startswith('data:image/png;base64,')
        native=client.get(BASE+f"/documents/{record['id']}/export/{extension}",headers=HEADERS)
        assert native.status_code==200 and native.content.startswith(b'PK')
        pdf=client.get(BASE+f"/documents/{record['id']}/export/pdf",headers=HEADERS)
        assert pdf.status_code==200,pdf.text[:200]
        assert len(PdfReader(BytesIO(pdf.content)).pages)>=1
        assert client.get(BASE+f"/documents/{record['id']}/preview?revision=1",headers=HEADERS).status_code==200
    client.post('/web-api/auth/logout',headers=HEADERS)
    for suffix in ('','/resume-fixture-cn/download','/resume-fixture-cn/images/thumbnail.png'):
        assert client.get(BASE+'/template-library'+suffix,headers=HEADERS).status_code==401
    signup(client,account_dir,'other-template@example.org')
    assert client.get(BASE+f"/documents/{record['id']}/export/pdf",headers=HEADERS).status_code==404


def test_wheel_rules_include_native_template_files():
    import tomllib
    root=Path(__file__).resolve().parents[2]
    config=tomllib.loads((root/'backend/pyproject.toml').read_text())
    assert 'src/baoyan' in config['tool']['hatch']['build']['targets']['wheel']['packages']
    # No exclude or only-include override can silently omit our binary assets.
    assert not config['tool']['hatch']['build'].get('exclude')
    from subprocess import run
    paths=['backend/src/baoyan/modules/materials/templates/resume-pack/sample.'+ext for ext in ('docx','pptx','zip','png','json')]
    result=run(['git','check-ignore','--no-index',*paths],cwd=root,capture_output=True)
    assert result.returncode==1,result.stdout


def test_office_timeout_reaps_process_group(monkeypatch):
    from unittest.mock import Mock
    import subprocess
    process=Mock(pid=424242)
    process.communicate.side_effect=[subprocess.TimeoutExpired('soffice',60),(b'',b'')]
    with patch.object(office.subprocess,'Popen',return_value=process) as popen, patch.object(office.os,'killpg') as kill:
        with pytest.raises(subprocess.TimeoutExpired):office.convert(['soffice'],{})
        assert popen.call_args.kwargs['start_new_session'] is True
        assert process.communicate.call_count==2
        kill.assert_called_once_with(process.pid,office.signal.SIGKILL)


def test_photo_is_selected_only_from_current_owner(library,tmp_path):
    from baoyan.modules.materials.store import MaterialStore
    from baoyan.modules.materials.templates.engine import owner_photo
    store=MaterialStore(tmp_path/'photo-store');store.init()
    image=BytesIO();Image.new('RGB',(50,70),'gray').save(image,format='PNG')
    photo=store.add_file('alice','证件照片.png','image/png',image.getvalue(),'',None,category='other')
    assert owner_photo(store,'alice')==image.getvalue()
    assert owner_photo(store,'bob') is None
    assert len(Document(BytesIO(word(sample(),get('resume-fixture-cn'),owner_photo(store,'alice')))).inline_shapes)==1
    store.delete_file('alice',photo.id)
    assert owner_photo(store,'alice') is None


def test_legacy_templates_support_all_new_layouts():
    from baoyan.modules.materials.ppt.render import render_pdf,render_pptx
    content=PptContent(slides=[Slide(layout=layout,title='研究经历',bullets=['整理文献'],notes='讲稿') for layout in LAYOUTS])
    for template in ('ppt-classic','ppt-modern'):
        assert len(PdfReader(BytesIO(render_pdf(content,template)[0])).pages)==7
        assert len(Presentation(BytesIO(render_pptx(content,template))).slides)==7


def test_word_long_content_flows_to_more_pages(library,tmp_path):
    from baoyan.modules.materials.templates.engine import render_pdf
    content=sample()
    content.sections[1].entries[0].bullets=['超长中文研究经历 '+('内容说明 '*75)]*10
    pdf,count,_=render_pdf(content,'resume-fixture-cn',tmp_path)
    assert count>1
    assert '超长中文研究经历' in ''.join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)


def test_file_template_generation_with_stub_and_revision_conflicts(web,library,monkeypatch):
    from test_ppt import profile,model_stub
    from baoyan.modules.materials.resume import service as resume_service
    client,*_=web
    profile(client)
    calls=model_stub(monkeypatch)
    ppt_body=dict(request_id=str(uuid4()),template='ppt-fixture-blue',duration=3)
    made=client.post(BASE+'/ppt/from-profile',headers=HEADERS,json=ppt_body)
    assert made.status_code==201,made.text
    record=made.json()
    assert len(calls)==1 and record['template']=='ppt-fixture-blue'
    assert client.post(BASE+'/ppt/from-profile',headers=HEADERS,json=ppt_body).json()==record
    saved=dict(expected_revision=1,title=record['title'],template=record['template'],content=record['ppt_content'])
    saved['content']['slides'][0]['title']='本人整理资料'
    response=client.put(BASE+'/ppt/'+record['id'],headers=HEADERS,json=saved)
    assert response.status_code==200,response.text
    assert client.put(BASE+'/ppt/'+record['id'],headers=HEADERS,json=saved).status_code==409
    async def from_profile(profile,template):
        assert template=='resume-fixture-cn'
        return sample(),[], 'fixture-model',{}
    monkeypatch.setattr(resume_service,'from_profile',from_profile)
    made=client.post(BASE+'/resume/from-profile',headers=HEADERS,json=dict(request_id=str(uuid4()),template='resume-fixture-cn'))
    assert made.status_code==201,made.text
    resume=made.json();saved=dict(expected_revision=1,title='手动修改',template=resume['template'],content=resume['content'])
    assert client.put(BASE+'/resume/'+resume['id'],headers=HEADERS,json=saved).status_code==200
    assert client.put(BASE+'/resume/'+resume['id'],headers=HEADERS,json=saved).status_code==409
    # Archiving uses the owner-aware native engine as well.
    archive=client.post(BASE+'/packages',headers=HEADERS,json=dict(request_id=str(uuid4()),title='文件模板包',confirmed=True,
        items=[dict(source='document',id=resume['id'],revision=2,format='docx'),dict(source='document',id=record['id'],revision=2,format='pptx')]))
    assert archive.status_code==201,archive.text
    downloaded=client.get(BASE+'/packages/'+archive.json()['id']+'/download',headers=HEADERS)
    with ZipFile(BytesIO(downloaded.content)) as zipped:
        assert any(name.endswith('.docx') for name in zipped.namelist())
        assert any(name.endswith('.pptx') for name in zipped.namelist())


def test_file_render_uses_office_queue_instead_of_legacy_render_slots(library,tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from unittest.mock import Mock
    from baoyan.modules.materials.api import create_router
    from baoyan.modules.materials.store import MaterialStore
    from baoyan.modules.materials.resume import api as resume_api
    from baoyan.modules.materials.ppt import api as ppt_api
    store=MaterialStore(tmp_path/'queue-store');store.init()
    full=Mock();full.acquire.return_value=False
    with patch.object(resume_api,'BoundedSemaphore',return_value=full),patch.object(ppt_api,'BoundedSemaphore',return_value=full):
        app=FastAPI();app.include_router(create_router(store,Mock(),lambda:'owner'))
    with TestClient(app) as client,patch('baoyan.modules.materials.templates.engine.render_pdf',side_effect=office.OfficeError('OFFICE_BUSY')):
        for path,template,content in [('resume','resume-fixture-cn',sample().model_dump(mode='json')),
            ('ppt','ppt-fixture-blue',PptContent(slides=[Slide(title='研究')]).model_dump(mode='json'))]:
            result=client.post(BASE+'/'+path+'/render',json=dict(template=template,content=content))
            assert result.status_code==503 and result.json()['detail']['code']=='OFFICE_BUSY'
    full.acquire.assert_not_called();full.release.assert_not_called()
