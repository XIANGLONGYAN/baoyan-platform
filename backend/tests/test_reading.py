"""Image/PDF recognition uses real files and private API; models are explicit fixtures."""
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from test_web import HEADERS,signup,web
from baoyan.model_api import ModelError
from baoyan.modules.reading import service,images
from baoyan.modules.reading.schemas import Recognition,Summary,Citation
from baoyan.modules.xiaohongshu.schemas import ResearchRequest,ResearchResult,SourceRecord

BASE='/web-api/reading'
TEXT='合成识别：报名截止2027年7月2日17:30；研究生入学2028；尚未开展访谈。'


def png(size=(900,300)):
    image=Image.new('RGB',size,'white');output=BytesIO();image.save(output,format='PNG');image.close();return output.getvalue()


def pdf():
    output=BytesIO();canvas=Canvas(output)
    canvas.drawImage(ImageReader(BytesIO(png())),30,400,width=540,height=180);canvas.showPage();canvas.save();return output.getvalue()


def upload(client,name='合成截图.png',raw=None):
    response=client.post('/web-api/materials/files',files={'file':(name,raw or png())},headers=HEADERS)
    assert response.status_code==201,response.text
    return response.json()


def start(client,file,indices=None):
    body={'request_id':str(uuid4()),'source_kind':'file','file_id':file['id'],'indices':indices or [1]}
    response=client.post(BASE+'/jobs',json=body,headers=HEADERS)
    assert response.status_code==202,response.text
    return response.json(),body


async def model(config,pieces,label,resized):
    assert pieces and all(piece.startswith(b'\xff\xd8') for piece in pieces)
    return Recognition(transcribed_text=TEXT,uncertainties=['合成模型，请对照原图核对。'],layout_description='合成文字页'),{'total_tokens':40},'synthetic-model'


async def summary(config,job,units):
    from baoyan.modules.reading.schemas import Summary,Citation
    text=units[0]['corrected_text'] if units[0]['corrected_text'] is not None else units[0]['text']
    return Summary(body='整理：'+text,citations=[Citation(unit_id=units[0]['id'],quote=text)],caveats=['只覆盖所选页图。']),{'total_tokens':20},'synthetic-model'


def engine(job,store,materials):return service.run(job,store,materials,model=model,summary_model=summary)


def test_image_upload_inspection_recognition_preview_review_and_export(web,monkeypatch):
    client,_,_,_,_,user=web
    from baoyan import jobs
    queued=[];monkeypatch.setattr(jobs,'build_queue',lambda _:(SimpleNamespace(reading_enqueue=queued.append),None));monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    file=upload(client);assert file['text']=='' and '图' in file['parse_warning']
    inspected=client.get(f"{BASE}/files/{file['id']}/info",headers=HEADERS)
    assert inspected.status_code==200 and inspected.json()['total_units']==1
    row,body=start(client,file);identifier=row['id']
    assert client.post(BASE+'/jobs',json=body,headers=HEADERS).json()['id']==identifier and queued==[identifier]
    service.execute(identifier,client.app.state.reading,client.app.state.materials,engine=engine)
    row=client.get(f'{BASE}/jobs/{identifier}',headers=HEADERS).json();unit=row['units'][0]
    assert row['status']=='succeeded' and row['usage']=={'model_requests':1,'total_tokens':40}
    assert unit['text']==TEXT and not unit['reviewed'] and unit['image_ready'] and unit['tiles']>=1
    preview=client.get(f"{BASE}/units/{unit['id']}/image",headers=HEADERS)
    assert preview.status_code==200 and preview.headers['cache-control']=='no-store'
    assert Image.open(BytesIO(preview.content)).format=='JPEG'
    corrected=TEXT+' 本人核对测试。'
    review={'expected_revision':unit['revision'],'corrected_text':corrected,'reviewed':True}
    response=client.patch(f"{BASE}/units/{unit['id']}",json=review,headers=HEADERS)
    assert response.status_code==200 and response.json()['text']==TEXT and response.json()['corrected_text']==corrected
    assert client.patch(f"{BASE}/units/{unit['id']}",json=review,headers=HEADERS).status_code==409
    row=client.get(f'{BASE}/jobs/{identifier}',headers=HEADERS).json()
    request={'request_id':str(uuid4()),'expected_revision':row['revision']}
    exported=client.post(f'{BASE}/jobs/{identifier}/text-file',json=request,headers=HEADERS)
    assert exported.status_code==201,exported.text
    result=exported.json();assert '本人已核对' in result['text'] and corrected in result['text'] and '识别' in result['parse_warning']
    assert client.post(f'{BASE}/jobs/{identifier}/text-file',json=request,headers=HEADERS).json()['id']==result['id']
    assert client.app.state.materials.file(user['id'],file['id']).sha256==file['sha256']
    assert client.get('/reading').status_code==200


def test_pdf_renderer_and_reading_do_not_depend_on_extractable_text(web,monkeypatch):
    client,*_=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    file=upload(client,'合成扫描.pdf',pdf());assert file['text']==''
    image=images.pdf_page(pdf(),1)
    try:assert 0<max(image.size)<=1800
    finally:image.close()
    row,_=start(client,file)
    service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=engine)
    result=client.app.state.reading.public(client.app.state.reading.get(row['id']))
    assert result.status=='succeeded' and result.units[0].label=='第1页'
    assert result.units[0].text==TEXT


def test_failure_resume_retains_completed_units_and_no_duplicate_paid_calls(web,monkeypatch):
    client,*_=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    file=upload(client);row,_=start(client,file)
    calls=[]
    async def unavailable(*args):calls.append(1);raise ModelError('MODEL_UNAVAILABLE')
    service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=lambda j,s,m:service.run(j,s,m,model=unavailable))
    failed=client.app.state.reading.get(row['id']);unit=client.app.state.reading.units(row['id'],failed['_owner'])[0]
    assert failed['status']=='failed' and unit['image_ready'] and unit['attempts']==1
    response=client.post(f"{BASE}/jobs/{row['id']}/retry-units",headers=HEADERS);assert response.status_code==200
    service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=engine)
    assert client.app.state.reading.get(row['id'])['status']=='succeeded'
    assert client.app.state.reading.get(row['id'])['usage']['model_requests']==2
    service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=lambda *_:pytest.fail('terminal cannot rerun'))


def test_summary_uses_recognition_and_manual_corrections_without_overwriting_raw(web,monkeypatch):
    client,*_=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    file=upload(client);row,_=start(client,file);service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=engine)
    row=client.get(f"{BASE}/jobs/{row['id']}",headers=HEADERS).json()
    payload={'request_id':str(uuid4()),'expected_revision':row['revision'],'question':'整理日期，保留否定。'}
    response=client.post(f"{BASE}/jobs/{row['id']}/summary",json=payload,headers=HEADERS);assert response.status_code==202
    assert client.post(f"{BASE}/jobs/{row['id']}/summary",json=payload,headers=HEADERS).status_code==202
    service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=engine)
    row=client.get(f"{BASE}/jobs/{row['id']}",headers=HEADERS).json();assert row['summary']['citations'][0]['quote']==TEXT
    unit=row['units'][0]
    client.patch(f"{BASE}/units/{unit['id']}",json={'expected_revision':unit['revision'],'corrected_text':'本人修改后的识别稿。','reviewed':True},headers=HEADERS)
    changed=client.get(f"{BASE}/jobs/{row['id']}",headers=HEADERS).json()
    assert changed['summary'] is None and changed['units'][0]['text']==TEXT


def test_xhs_source_is_pinned_from_owned_task_and_images_have_individual_provenance(web,monkeypatch):
    client,tasks,_,_,_,user=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    task,_=tasks.create(ResearchRequest(mode='collect',keywords=['合成']),user['id'])
    tasks.finish(task.id,'succeeded',ResearchResult(sources=[SourceRecord(note_id='synthetic-note',title='合成图文',source_url='https://www.xiaohongshu.com/explore/synthetic-note',fetched_at='2026-11-08',detail_read=True,text='已采集正文。',image_urls=['https://sns-webpic-qc.xhscdn.com/a.jpg','https://sns-webpic-qc.xhscdn.com/b.jpg'])]))
    inspected=client.get(f'{BASE}/xhs/{task.id}/synthetic-note',headers=HEADERS);assert inspected.status_code==200 and inspected.json()['total_units']==2
    body={'request_id':str(uuid4()),'source_kind':'xhs','task_id':task.id,'note_id':'synthetic-note','indices':[2]}
    started=client.post(BASE+'/jobs',json=body,headers=HEADERS);assert started.status_code==202
    downloads=[]
    async def fetch(url):downloads.append(url);return png()
    service.execute(started.json()['id'],client.app.state.reading,client.app.state.materials,engine=lambda j,s,m:service.run(j,s,m,model=model,download=fetch))
    row=client.get(BASE+'/jobs/'+started.json()['id'],headers=HEADERS).json()
    assert row['total_units']==2 and row['units'][0]['index']==2 and row['source_url'].endswith('synthetic-note')
    assert downloads==['https://sns-webpic-qc.xhscdn.com/b.jpg']
    assert not tasks.get(task.id,user['id']).result.sources[0].images_read,'old task snapshot must not be rewritten'


def test_all_reader_paths_are_owner_isolated_and_sources_cannot_be_borrowed(web,monkeypatch):
    client,_,_,_,accounts,user=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    file=upload(client);row,body=start(client,file);service.execute(row['id'],client.app.state.reading,client.app.state.materials,engine=engine)
    row=client.get(BASE+'/jobs/'+row['id'],headers=HEADERS).json();unit=row['units'][0]
    client.post('/web-api/auth/logout',headers=HEADERS);signup(client,accounts,'other-reading@example.com')
    assert client.get(BASE+'/jobs',headers=HEADERS).json()==[]
    for path in [f"/jobs/{row['id']}",f"/units/{unit['id']}/image",f"/files/{file['id']}/info"]:
        assert client.get(BASE+path,headers={**HEADERS,'X-User-Id':user['id']}).status_code==404
    assert client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())},headers=HEADERS).status_code==404
    for action in ('cancel','resume','retry-units','summary','text-file'):
        response=client.post(f"{BASE}/jobs/{row['id']}/{action}",json={'request_id':str(uuid4()),'expected_revision':row['revision']} if action in ('summary','text-file') else None,headers=HEADERS)
        assert response.status_code==404
    assert client.patch(f"{BASE}/units/{unit['id']}",json={'expected_revision':unit['revision'],'corrected_text':'越权','reviewed':True},headers=HEADERS).status_code==404
    assert client.delete(BASE+'/jobs/'+row['id'],headers=HEADERS).status_code==404
    client.cookies.clear();assert client.get(BASE+'/jobs',headers=HEADERS).status_code==401


def test_unsupported_images_pixel_budget_and_domains_are_not_silently_read(web):
    client,*_=web
    bad=client.post('/web-api/materials/files',files={'file':('fake.png',b'not-a-real-image')},headers=HEADERS);assert bad.status_code==422
    assert images.xhs_url('http://127.0.0.1/private') is None
    assert images.xhs_url('https://xhscdn.com.evil.example/a.png') is None
    assert images.xhs_url('https://user:secret@a.xhscdn.com/a.png') is None
    assert images.xhs_url('http://a.xhscdn.com/a.png').startswith('https:')
    image=Image.new('RGB',(1000,12000),'white')
    try:
        pieces,preview,size,resized=images.tiles(image)
        assert 1<len(pieces)<=12 and size==(1000,12000) and preview.startswith(b'\xff\xd8')
    finally:image.close()


def test_cancel_then_resume_preserves_successful_pages_and_paid_attempt_limits(web,monkeypatch):
    client,*_=web;monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    output=BytesIO();canvas=Canvas(output)
    for _ in range(2):canvas.drawImage(ImageReader(BytesIO(png())),30,400,width=540,height=180);canvas.showPage()
    canvas.save();file=upload(client,'两页合成扫描.pdf',output.getvalue());row,_=start(client,file,[1,2])
    store=client.app.state.reading;owner=store.get(row['id'])['_owner'];units=store.units(row['id'],owner)
    store.update_unit(owner,units[0]['id'],status='succeeded',text=TEXT,attempts=1)
    cancelled=client.post(BASE+'/jobs/'+row['id']+'/cancel',headers=HEADERS).json();assert cancelled['status']=='cancelled' and cancelled['can_resume']
    assert client.post(BASE+'/jobs/'+row['id']+'/resume',headers=HEADERS).status_code==200
    calls=[]
    async def track(config,pieces,label,resized):calls.append(label);return await model(config,pieces,label,resized)
    service.execute(row['id'],store,client.app.state.materials,engine=lambda j,s,m:service.run(j,s,m,model=track))
    assert calls==['第2页'] and store.units(row['id'],owner)[0]['attempts']==1
    other,_=start(client,file,[2])
    async def fail(*args):raise ModelError('MODEL_UNAVAILABLE')
    for _ in range(2):
        service.execute(other['id'],store,client.app.state.materials,engine=lambda j,s,m:service.run(j,s,m,model=fail))
        result=store.public(store.get(other['id']))
        if result.can_resume:assert client.post(BASE+'/jobs/'+other['id']+'/resume',headers=HEADERS).status_code==200
    assert not store.public(store.get(other['id'])).can_resume
    assert client.post(BASE+'/jobs/'+other['id']+'/retry-units',headers=HEADERS).status_code==409
    assert store.get(other['id'])['usage']['model_requests']==2


@pytest.mark.parametrize('quote',['已经发表论文','   '])
def test_summary_adapter_rejects_quote_absent_from_input(monkeypatch,quote):
    async def response(*args,**kwargs):return Summary(body='无据的整理',citations=[Citation(unit_id='unit-1',quote=quote)],caveats=[]),{'total_tokens':10},'synthetic-model'
    monkeypatch.setattr(service,'json_completion',response)
    import asyncio
    with pytest.raises(service.ReadError) as error:
        asyncio.run(service.summarize(None,{'_source':{},'_summary_request':{'question':'整理'},'total_units':1},[{'id':'unit-1','label':'第1页','text':'尚未发表论文','corrected_text':None,'reviewed':False}]))
    assert error.value.code=='READING_CITATION_INVALID'


def test_image_redirect_to_untrusted_host_is_rejected_before_second_request(monkeypatch):
    import asyncio,httpx2
    real=httpx2.AsyncClient;requests=[]
    def handler(request):
        requests.append(str(request.url));return httpx2.Response(302,headers={'location':'http://127.0.0.1/private'})
    monkeypatch.setattr(images.httpx2,'AsyncClient',lambda **kwargs:real(**kwargs,transport=httpx2.MockTransport(handler)))
    with pytest.raises(ValueError,match='IMAGE_DOMAIN_UNSUPPORTED'):
        asyncio.run(images.download('https://sns-webpic-qc.xhscdn.com/synthetic.jpg'))
    assert len(requests)==1
