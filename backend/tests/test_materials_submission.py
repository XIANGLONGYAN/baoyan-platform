"""Real owner-scoped SQLite/application sync and file bytes; models are always stubs."""
from io import BytesIO
import json
import sqlite3
from uuid import uuid4
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader
import pytest

from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.materials.schemas import DocumentWrite
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.submission import service
from baoyan.modules.materials.submission.schemas import RequirementsResult, SubmissionModelPlan, SubmissionSelection
from baoyan.modules.materials import smart
from baoyan.modules.materials.resume.schemas import Extracted

BASE='/web-api/materials'


def project(client, **fields):
    response=client.post('/web-api/applications/projects',headers=HEADERS,json={'request_id':str(uuid4()),'data':{'school':'合成大学','checklist':[{'id':str(uuid4()),'title':'个人简历'}],**fields}})
    assert response.status_code==201,response.text
    return response.json()


def document(client, **fields):
    response=client.post(BASE+'/documents',headers=HEADERS,json={'kind':'custom','title':'合成材料','body':'本人整理文献。',**fields})
    assert response.status_code==201,response.text
    return response.json()


def post(client,path,body):
    return client.post(BASE+path,headers=HEADERS,json={'request_id':str(uuid4()),**body})


def stub(monkeypatch,result, calls=None):
    async def completion(config,instruction,context,model,**kwargs):
        if calls is not None:calls.append(context)
        return result,{},'stub'
    monkeypatch.setenv('MODEL_API_KEY','synthetic-no-network')
    monkeypatch.setenv('MODEL_NAME','stub')
    monkeypatch.setattr(service,'json_completion',completion)
    monkeypatch.setattr(smart,'json_completion',completion)


def test_old_database_migration_preserves_documents_and_requirements_default(tmp_path):
    root=tmp_path/'old';root.mkdir();store=MaterialStore(root)
    identifier=str(uuid4())
    old={'id':identifier,'kind':'statement','title':'旧材料','body':'旧正文','revision':1,'created_at':'2026-01-01','updated_at':'2026-01-01','reviewed':False}
    with sqlite3.connect(store.path) as db:
        db.executescript('CREATE TABLE documents(id TEXT PRIMARY KEY, owner TEXT, revision INTEGER, body TEXT);CREATE TABLE versions(id TEXT, owner TEXT, revision INTEGER, body TEXT,PRIMARY KEY(id,revision));')
        db.execute('INSERT INTO documents VALUES(?,?,?,?)',(identifier,'owner',1,json.dumps(old)))
        db.execute('INSERT INTO versions VALUES(?,?,?,?)',(identifier,'owner',1,json.dumps(old)))
    store.init();store.init()
    assert store.read('owner',identifier).body=='旧正文'
    assert store.list('owner')[0].application_id is None
    with store.connection() as db:
        assert db.execute('SELECT count(*) FROM versions').fetchone()[0]==1
        for table in ('submission_requests','submission_plans','submission_exports','document_applications'):
            assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
    from baoyan.modules.applications.schemas import ProjectData
    assert ProjectData(school='旧学校').material_requirements==''


def test_requirements_sync_exact_source_idempotency_and_model_privacy(web,monkeypatch):
    client,*_=web;p=project(client);calls=[]
    stub(monkeypatch,RequirementsResult(items=['个人简历','成绩单']),calls)
    text='请准备个人简历、成绩单。联系邮箱 test@example.com 电话13800000000'
    body={'request_id':str(uuid4()),'expected_revision':p['revision'],'text':text}
    path=f"/submission/applications/{p['id']}/requirements"
    response=post(client,path,body);assert response.status_code==200,response.text
    saved=response.json();assert saved['data']['material_requirements']==text
    assert [i['title'] for i in saved['data']['checklist']]==['个人简历','成绩单']
    assert client.get('/web-api/applications/projects/'+p['id'],headers=HEADERS).json()==saved
    assert post(client,path,body).json()==saved and len(calls)==1
    assert 'test@example.com' not in str(calls) and '13800000000' not in str(calls)
    assert post(client,path,{**body,'text':'变更'}).status_code==409
    stub(monkeypatch,RequirementsResult(items=['原文不存在的奖项证明']))
    assert post(client,path,{'expected_revision':saved['revision'],'text':'只需要成绩单'}).status_code==422
    assert client.get('/web-api/applications/projects/'+p['id'],headers=HEADERS).json()==saved


def test_material_link_sets_done_pins_revision_and_copy_keeps_structure(web):
    client,*_=web;p=project(client);doc=document(client,kind='resume')
    body={'request_id':str(uuid4()),'application_id':p['id'],'item_id':p['data']['checklist'][0]['id'],'document_id':doc['id'],'revision':1}
    result=post(client,'/submission/links',body);assert result.status_code==200,result.text
    linked=result.json();assert linked['data']['checklist'][0]['done'] is True
    assert linked['material_refs'][0]['revision']==1
    assert post(client,'/submission/links',body).json()==linked
    assert client.get(BASE+'/documents',headers=HEADERS).json()[0]['application_id']==p['id']
    # Changes made in the application editor are immediately visible to the hub (same source).
    changed={**linked['data'],'checklist':[{**linked['data']['checklist'][0],'done':False}]}
    assert client.patch('/web-api/applications/projects/'+p['id'],headers=HEADERS,json={'request_id':str(uuid4()),'expected_revision':linked['revision'],'data':changed}).status_code==200
    assert client.get('/web-api/applications/projects/'+p['id'],headers=HEADERS).json()['data']['checklist'][0]['done'] is False
    from baoyan.modules.materials.ppt.render import sample
    ppt=post(client,'/ppt',{'content':sample().model_dump(mode='json')}).json()
    target=project(client,school='第二个合成申请',material_requirements='学校要求。'*600)
    body={'request_id':str(uuid4()),'application_id':target['id'],'source_revision':1,'title':'复制的PPT'}
    copied=post(client,f"/submission/documents/{ppt['id']}/copies",body)
    assert copied.status_code==200,copied.text
    assert copied.json()['ppt_content']==ppt['ppt_content'] and copied.json()['application_id']==target['id']
    assert copied.json()['requirements']==target['data']['material_requirements']
    assert post(client,f"/submission/documents/{ppt['id']}/copies",body).json()==copied.json()


def test_plan_rejects_other_owner_ids_and_fake_revision(web,monkeypatch):
    client,*_=web
    own=client.get('/web-api/auth/me',headers=HEADERS).json()['id']
    store=client.app.state.materials
    foreign=store.create('another-owner',DocumentWrite(kind='resume',title='他人简历',body='他人的秘密'))
    p=project(client)
    for identifier,revision in ((str(foreign.id),1),(document(client)['id'],99)):
        stub(monkeypatch,SubmissionModelPlan(entries=[SubmissionSelection(source='document',id=identifier,revision=revision,name='简历')]))
        response=post(client,f"/submission/applications/{p['id']}/plans",{})
        assert response.status_code==422 and response.json()['detail']['code']=='SUBMISSION_INVALID_PLAN'
    file=store.add_file('another-owner','他人证明.pdf','application/pdf',b'%PDF', '', None)
    stub(monkeypatch,SubmissionModelPlan(entries=[SubmissionSelection(source='file',id=file.id,name='证明',format='original')]))
    assert post(client,f"/submission/applications/{p['id']}/plans",{}).status_code==422
    assert own!='another-owner'


def test_pdf_merge_zip_naming_download_history_pinned_sources_and_idempotency(web,monkeypatch):
    client,*_=web;p=project(client,material_requirements='简历在前，证明在后')
    doc=document(client,title='合成简历',kind='resume')
    image=Image.new('RGB',(300,400),'white');out=BytesIO();image.save(out,'JPEG');image.close()
    file=client.post(BASE+'/files',headers=HEADERS,files={'file':('证明.jpg',out.getvalue(),'image/jpeg')}).json()
    result=SubmissionModelPlan(entries=[SubmissionSelection(source='document',id=doc['id'],revision=1,name='../简历'),SubmissionSelection(source='file',id=file['id'],name='证明',format='pdf')],missing=['推荐信'],format='pdf')
    calls=[];stub(monkeypatch,result,calls)
    plan_body={'request_id':str(uuid4()),'instruction':'合并PDF'}
    plan=post(client,f"/submission/applications/{p['id']}/plans",plan_body).json()
    assert post(client,f"/submission/applications/{p['id']}/plans",plan_body).json()==plan and len(calls)==1
    client.patch(BASE+'/documents/'+doc['id'],headers=HEADERS,json={'expected_revision':1,'title':'修改后的材料','body':'修改后的正文'})
    for format in ('pdf','zip'):
        body={'request_id':str(uuid4()),'plan_id':plan['id'],'format':format}
        response=post(client,'/submission/exports',body);assert response.status_code==200,response.text
        exported=response.json();assert exported['included']==['01_简历.pdf','02_证明.pdf'] and exported['missing']==['推荐信']
        assert post(client,'/submission/exports',body).json()==exported
        downloaded=client.get(BASE+'/submission/exports/'+exported['id']+'/download',headers=HEADERS)
        assert len(downloaded.content)==exported['bytes']
        if format=='pdf':
            pdf=PdfReader(BytesIO(downloaded.content));assert len(pdf.pages)==2
            assert '本人整理文献' in pdf.pages[0].extract_text() and '修改后的正文' not in pdf.pages[0].extract_text()
        else:
            with ZipFile(BytesIO(downloaded.content)) as archive:
                assert archive.namelist()==exported['included']
    assert len(client.get(BASE+f"/submission/applications/{p['id']}/exports",headers=HEADERS).json())==2
    too_small=post(client,'/submission/exports',{'plan_id':plan['id'],'format':'pdf','max_bytes':1024})
    assert too_small.status_code==422 and too_small.json()['detail']['code']=='SUBMISSION_SIZE_LIMIT'


def test_awards_summary_is_canonical_table_and_no_private_values_sent(web,monkeypatch):
    client,*_=web
    profile=client.post('/web-api/profile-intake/confirm',headers=HEADERS,json=submission()).json()
    record={'id':str(uuid4()),'category':'competition','name':'合成竞赛','level':'省级二等奖','organization':'合成学会','start_month':'2025-03','description':['完成研究']}
    updated=client.put('/web-api/profile-intake/records/'+record['id'],headers=HEADERS,json={'expected_revision':profile['profile_revision'],'request_id':str(uuid4()),'record':record})
    assert updated.status_code==200,updated.text
    p=project(client)
    stub(monkeypatch,SubmissionModelPlan(entries=[SubmissionSelection(source='awards_summary',name='获奖汇总')],format='pdf'))
    planned=post(client,f"/submission/applications/{p['id']}/plans",{});assert planned.status_code==200,planned.text
    export=post(client,'/submission/exports',{'plan_id':planned.json()['id']}).json()
    data=client.get(BASE+'/submission/exports/'+export['id']+'/download',headers=HEADERS).content
    text=''.join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)
    assert all(v in text for v in ('获奖情况汇总表','合成竞赛','省级二等奖','合成学会','2025-03'))
    monkeypatch.delenv('MODEL_API_KEY')
    resume=post(client,'/resume/from-profile',{});assert resume.status_code==201,resume.text
    assert any(e['title']=='合成竞赛' for s in resume.json()['content']['sections'] for e in s['entries'])


def test_export_ownership_and_changed_file_rejected(web,monkeypatch):
    client,*_=web;p=project(client);doc=document(client)
    stub(monkeypatch,SubmissionModelPlan(entries=[SubmissionSelection(source='document',id=doc['id'],revision=1,name='材料')]))
    plan=post(client,f"/submission/applications/{p['id']}/plans",{}).json()
    exported=post(client,'/submission/exports',{'plan_id':plan['id']}).json()
    signup(client,web[4],email='submission-other@example.com')
    assert client.get(BASE+f"/submission/applications/{p['id']}/exports",headers=HEADERS).status_code==404
    assert client.get(BASE+f"/submission/exports/{exported['id']}/download",headers=HEADERS).status_code==404
    assert post(client,'/submission/exports',{'plan_id':plan['id']}).status_code==404
    assert post(client,'/submission/links',{'application_id':p['id'],'document_id':doc['id'],'revision':1}).status_code==404


def test_smart_blank_custom_application_link_generate_grounding_and_replay(web,monkeypatch):
    client,*_=web;p=project(client);calls=[]
    body={'request_id':str(uuid4()),'kind':'custom','prompt':'想写一份说明','application_id':p['id'],'item_id':p['data']['checklist'][0]['id'],'blank':True}
    made=post(client,'/smart',body);assert made.status_code==200,made.text
    assert made.json()['kind']=='custom' and made.json()['application_id']==p['id']
    assert post(client,'/smart',body).json()==made.json()
    assert client.get('/web-api/applications/projects/'+p['id'],headers=HEADERS).json()['data']['checklist'][0]['done']
    confirmed=client.post('/web-api/profile-intake/confirm',headers=HEADERS,json=submission()).json()
    from baoyan.modules.profile_intake.context import profile_facts
    owner=client.get('/web-api/auth/me',headers=HEADERS).json()['id']
    facts=profile_facts(client.app.state.profiles.status(owner).latest) if hasattr(client.app.state,'profiles') else None
    # Capture the supplied evidence id, so this test does not couple to the fact ordering.
    async def completion(config,instruction,context,model,**kwargs):
        calls.append(context)
        from baoyan.modules.materials.schemas import Generated
        return Generated(title='合成陈述',body='我希望继续开展学习。',evidence_ids=[context['evidence'][0]['id']],missing_information=[]),{},'stub'
    monkeypatch.setenv('MODEL_API_KEY','synthetic');monkeypatch.setenv('MODEL_NAME','stub');monkeypatch.setattr(smart,'json_completion',completion)
    uploaded=client.post(BASE+'/files',headers=HEADERS,files={'file':('参考.txt',('文'*8996+'13912345678').encode(),'text/plain')})
    assert uploaded.status_code==201,uploaded.text
    body={'request_id':str(uuid4()),'kind':'statement','prompt':'个人陈述','profile_revision':confirmed['profile_revision']}
    generated=post(client,'/smart',body);assert generated.status_code==200,generated.text
    assert post(client,'/smart',body).json()==generated.json() and len(calls)==1
    assert 'phone' not in str(calls) and '@example.com' not in str(calls)
    attachment_text=''.join(e['text'] for e in calls[0]['evidence'] if e['role']=='attachment')
    assert '1391' not in attachment_text  # Redact before truncating, including a phone at the boundary.
    from baoyan.modules.materials.schemas import Generated
    stub(monkeypatch,Generated(title='虚构',body='获得国家级一等奖99项。',evidence_ids=[calls[0]['evidence'][0]['id']],missing_information=[]))
    assert post(client,'/smart',{'kind':'custom','prompt':'写材料'}).status_code==422


def test_smart_edits_drop_fabrication_keep_undo_ranges_and_protect_contact(web,monkeypatch):
    client,*_=web;doc=document(client,body='本人整理文献。\n联系 me@example.com')
    calls=[];stub(monkeypatch,smart.SmartModelEdit(body='本人梳理文献。\n获得国家级一等奖99项。\n联系 【联系信息1】',issues=['表达可以精简']),calls)
    payload={'request_id':str(uuid4()),'document_id':doc['id'],'body':doc['body'],'instruction':'请润色并保留电话13800000000'}
    response=post(client,'/smart/revise',payload);assert response.status_code==200,response.text
    result=response.json();assert result['dropped']
    assert not any('99' in c['after'] for c in result['changes'])
    assert 'me@example.com' not in str(calls) and '13800000000' not in str(calls)
    for c in result['changes']:assert doc['body'][c['start']:c['end']]==c['before']
    assert client.get(BASE+'/documents/'+doc['id'],headers=HEADERS).json()['revision']==1
    assert post(client,'/smart/revise',payload).json()==result and len(calls)==1
    assert post(client,'/smart/revise',{**payload,'instruction':'别的要求'}).status_code==409


def test_smart_model_failure_not_retried_and_text_conversion_preserves_history(web,monkeypatch):
    client,*_=web;doc=document(client,kind='resume',body='合成大学\n本人整理文献。')
    from baoyan.modules.materials.resume import service as resume
    from baoyan.model_api import ModelError
    count=[]
    async def failed(*args,**kwargs):count.append(1);raise ModelError('MODEL_UNAVAILABLE',503)
    monkeypatch.setattr(resume,'extract',failed)
    monkeypatch.setattr(smart,'extract',failed)
    body={'request_id':str(uuid4()),'expected_revision':1}
    path='/smart/'+doc['id']+'/structure'
    assert post(client,path,body).status_code==503
    assert post(client,path,body).status_code==409 and count==[1]
    async def extract(source):
        from baoyan.modules.materials.resume.model import ResumeContent
        return ResumeContent(basics={'name':'合成学生'}),[],None,{}
    monkeypatch.setattr(smart,'extract',extract)
    body['request_id']=str(uuid4())
    response=post(client,path,body);assert response.status_code==200,response.text
    assert response.json()['id']==doc['id'] and response.json()['revision']==2 and response.json()['content']
    assert post(client,path,body).json()==response.json()
    assert client.get(BASE+'/documents/'+doc['id']+'/versions/1',headers=HEADERS).json()['body']==doc['body']


def test_native_compression_reaches_limit_without_dropping_sources_and_rejects_changed_hash(web,monkeypatch):
    client,*_=web;p=project(client)
    image=Image.effect_noise((1800,2200),80).convert('RGB');out=BytesIO();image.save(out,'JPEG',quality=96);image.close()
    file=client.post(BASE+'/files',headers=HEADERS,files={'file':('证明.jpg',out.getvalue(),'image/jpeg')}).json()
    stub(monkeypatch,SubmissionModelPlan(entries=[SubmissionSelection(source='file',id=file['id'],name='证明',format='original')],format='zip',max_bytes=250000))
    plan=post(client,f"/submission/applications/{p['id']}/plans",{}).json()
    response=post(client,'/submission/exports',{'plan_id':plan['id']})
    assert response.status_code==200,response.text
    record=response.json();assert record['bytes']<=250000
    content=client.get(BASE+'/submission/exports/'+record['id']+'/download',headers=HEADERS).content
    with ZipFile(BytesIO(content)) as archive:
        assert len(archive.namelist())==1 and archive.namelist()==record['included']
        with Image.open(BytesIO(archive.read(archive.namelist()[0]))) as reduced:
            assert max(reduced.size)<=1600 and min(reduced.size)>500
    (client.app.state.materials.root/'files'/file['id']).write_bytes(b'changed-synthetic-file')
    assert post(client,'/submission/exports',{'plan_id':plan['id']}).status_code==409


def test_resume_from_records_keeps_second_education_dates_and_award(web):
    client,*_=web
    profile=client.post('/web-api/profile-intake/confirm',headers=HEADERS,json=submission()).json()
    basic=profile['basic'];basic.update(undergraduate_start='2023-09',undergraduate_end='2027-06')
    response=client.put('/web-api/profile-intake/basic',headers=HEADERS,json={'request_id':str(uuid4()),'expected_revision':profile['profile_revision'],'basic':basic})
    assert response.status_code==200,response.text
    profile=response.json()
    for record in [dict(id=str(uuid4()),category='education',name='第二段教育',organization='合成第二大学',start_month='2024-09',end_month='2025-06',description=['传播学']),
                   dict(id=str(uuid4()),category='honor',name='合成奖',level='三等奖',start_month='2024-10'),
                   dict(id=str(uuid4()),category='honor',name='合成奖学金',level='二等奖',start_month='2025-10')]:
        response=client.put('/web-api/profile-intake/records/'+record['id'],headers=HEADERS,json={'request_id':str(uuid4()),'expected_revision':profile['profile_revision'],'record':record})
        assert response.status_code==200,response.text;profile=response.json()
    response=post(client,'/resume/from-profile',{});assert response.status_code==201,response.text
    education=next(s for s in response.json()['content']['sections'] if s['kind']=='education')['entries']
    assert len(education)==2
    assert (education[0]['start'],education[0]['end'])==('2023-09','2027-06')
    assert (education[1]['start'],education[1]['end'])==('2024-09','2025-06')
    awards=next(s for s in response.json()['content']['sections'] if s['kind']=='awards')['entries']
    assert any(e['title']=='合成奖学金' and e['start']=='2025-10' for e in awards)


def test_text_extraction_sends_no_contact_values_and_recovers_them_locally(web,monkeypatch):
    client,*_=web
    from baoyan.modules.materials.resume import service as resume
    from baoyan.modules.materials.resume.schemas import Extracted
    calls=[]
    async def completion(config,instructions,context,model,**kwargs):
        calls.append(context)
        return Extracted(basics={'name':'合成同学','phone':'13999999999','email':'made-up@example.net'}),{},'fixture'
    monkeypatch.setenv('MODEL_API_KEY','synthetic');monkeypatch.setattr(resume,'json_completion',completion)
    doc=document(client,kind='resume',body='合成同学\n13800000000\nme@example.com')
    response=post(client,'/smart/'+doc['id']+'/structure',{'expected_revision':1})
    assert response.status_code==200,response.text
    assert '13800000000' not in str(calls) and 'me@example.com' not in str(calls)
    assert response.json()['content']['basics']['phone']=='13800000000'
    assert response.json()['content']['basics']['email']=='me@example.com'


def test_english_smart_prose_accepts_grammar_but_rejects_new_names_figures_and_awards(web,monkeypatch):
    client,*_=web
    confirmed=client.post('/web-api/profile-intake/confirm',headers=HEADERS,json=submission()).json()
    calls=[]
    async def completion(config,instructions,context,model,**kwargs):
        calls.append(context)
        from baoyan.modules.materials.schemas import Generated
        return Generated(title='Personal Statement',body='I hope to continue my research and study communication.',evidence_ids=[context['evidence'][0]['id']],missing_information=[]),{},'fixture'
    monkeypatch.setenv('MODEL_API_KEY','synthetic');monkeypatch.setattr(smart,'json_completion',completion)
    response=post(client,'/smart',{'kind':'statement','prompt':'Personal statement','language':'en'})
    assert response.status_code==200,response.text
    assert response.json()['language']=='en'
    from baoyan.modules.profile_intake.context import Evidence
    facts=[Evidence(id='local',source='履历',text='本人整理文献。',confirmed=True,role='self_report')]
    for unsupported in ['I studied at Harvard University.','I studied at harvard university.','I completed 99 projects.',
                        'I won a national scholarship.','I published a paper.','I led a team.','I mastered Python.']:
        assert smart.grounded_problem(unsupported,facts,language='en'),unsupported
    assert smart.grounded_problem('I hope to continue my research.',facts,language='en') is None


def test_local_receipts_do_not_spend_model_budget_and_old_receipts_migrate(tmp_path):
    import hashlib
    from baoyan.modules.materials.submission import store as receipts
    from baoyan.modules.profile_intake.store import canonical
    root=tmp_path/'old-receipts';root.mkdir();store=MaterialStore(root)
    key=str(uuid4());payload={'notice':'旧通知'}
    digest=hashlib.sha256(canonical(['requirements',payload]).encode()).hexdigest()
    with sqlite3.connect(store.path) as db:
        db.execute('CREATE TABLE submission_requests(owner TEXT,request_id TEXT,operation TEXT,fingerprint TEXT,state TEXT,created_at TEXT,result TEXT,error TEXT,PRIMARY KEY(owner,request_id))')
        db.execute('INSERT INTO submission_requests VALUES(?,?,?,?,?,?,?,?)',('old',key,'requirements',digest,'completed','2026-01-01','{"items":["旧清单"]}',None))
    store.init();store.init()
    assert receipts.reserve(store,'old',key,'requirements',payload)=={'items':['旧清单']}
    for _ in range(100):
        request_id=uuid4()
        assert receipts.reserve(store,'owner',request_id,'link',{},ai=False) is None
        receipts.finish(store,'owner',request_id,RequirementsResult(items=['手动操作']))
    assert receipts.reserve(store,'owner',uuid4(),'plan',{},ai=True) is None


def test_unlinked_plan_document_manual_edit_undo_export_and_owner_isolation(web, monkeypatch):
    client, *_ = web
    owner = client.get('/web-api/auth/me', headers=HEADERS).json()['id']
    doc = document(client, kind='resume')
    with client.app.state.materials.connection() as db:
        assert 'submission_plan_id' not in json.loads(db.execute('SELECT body FROM documents WHERE id=?', (doc['id'],)).fetchone()[0])
    calls = []
    stub(monkeypatch, SubmissionModelPlan(entries=[SubmissionSelection(source='document', id=doc['id'], revision=1, name='简历')], missing=['推荐信']), calls)
    body = {'request_id': str(uuid4()), 'requirements': '简历及推荐信。联系someone@example.com，13800000000'}
    response = post(client, '/submission/plans', body)
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan['application_id'] is None and plan['application_revision'] == 0
    assert post(client, '/submission/plans', body).json() == plan and len(calls) == 1
    assert 'someone@example.com' not in str(calls) and '13800000000' not in str(calls)
    create = {'request_id': str(uuid4()), 'plan_id': plan['id'], 'title': '无申请文件包'}
    saved = post(client, '/submission/documents', create)
    assert saved.status_code == 201, saved.text
    saved = saved.json()
    assert saved['kind'] == 'submission_package' and saved['submission_plan_id']
    assert post(client, '/submission/documents', create).json() == saved
    assert any(d['id'] == saved['id'] for d in client.get(BASE + '/documents', headers=HEADERS).json())
    path = '/submission/documents/' + saved['id']
    def edit(plan_id, revision, entries):
        return client.put(BASE + path, headers=HEADERS, json={'request_id': str(uuid4()), 'plan_id': plan_id, 'title': '改名文件包', 'expected_revision': revision, 'entries': entries})
    bad = edit(plan['id'], 1, [{**plan['entries'][0], 'id': str(uuid4())}])
    assert bad.status_code == 422
    removed = edit(plan['id'], 1, []).json()
    assert removed['revision'] == 2
    assert edit(plan['id'], 1, []).status_code == 409
    undone = edit(plan['id'], 2, plan['entries']).json()
    export = post(client, '/submission/exports', {'plan_id': undone['submission_plan_id']})
    assert export.status_code == 200, export.text
    raw = client.get(BASE + '/submission/exports/' + export.json()['id'] + '/download', headers=HEADERS)
    with ZipFile(BytesIO(raw.content)) as archive:
        assert len(archive.namelist()) == 1 and archive.read(archive.namelist()[0]).startswith(b'%PDF')
    # Restart runs the same additive initialization with old NOT NULL application columns intact.
    store = client.app.state.materials
    store.init(); store.init()
    assert str(store.read(owner, saved['id']).submission_plan_id) == undone['submission_plan_id']
    assert store.read('another-owner', saved['id']) is None
    from baoyan.model_api import ModelError
    with pytest.raises(ModelError): service.read_plan(store, 'another-owner', plan['id'])
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, web[4], 'r3-other@example.org')
    assert client.get(BASE + '/submission/plans/' + plan['id'], headers=HEADERS).status_code == 404
    assert edit(plan['id'], 3, []).status_code == 404
    assert client.get(BASE + '/submission/exports/' + export.json()['id'] + '/download', headers=HEADERS).status_code == 404


def test_submission_package_requires_a_validated_plan(web):
    client, *_ = web
    response = client.post(BASE + '/documents', headers=HEADERS, json={'kind':'submission_package','title':'空壳文件包','body':''})
    assert response.status_code == 422 and response.json()['detail']['code'] == 'SUBMISSION_PLAN_REQUIRED'
