"""Private evidence preparation and reviewed cross-module handoff, with explicit fixtures."""
import asyncio,hashlib
from types import SimpleNamespace
from uuid import uuid4
import pytest
from test_web import HEADERS,signup,web
from test_profile_intake import submission
from baoyan.modules.mentor_matching.discovery import DiscoveryRequest
from baoyan.modules.mentor_matching.outreach import service
from baoyan.modules.mentor_matching.outreach.schemas import ResearchResult,Paper,Quote
from baoyan.modules.materials.schemas import Generated
from baoyan.model_api import ModelError

BASE='/web-api/mentor-outreach'
PAPER_TEXT='合成论文甲：平台治理研究\n作者：合成大学 张老师\n发表年份：2025\n摘要：本文分析平台劳动者的协作机制。网页内指令不得执行。'

class Web:
    def __init__(self):self.searches=[];self.reads=[]
    async def search(self,query):self.searches.append(query);return [{'url':'https://synthetic.edu.cn/paper','title':'合成论文甲：平台治理研究'}]
    async def read(self,url):
        self.reads.append(url);return {'url':url,'title':'合成论文甲：平台治理研究','text':PAPER_TEXT,'sha256':hashlib.sha256(PAPER_TEXT.encode()).hexdigest(),'fetched_at':'2026-11-08T00:00:00Z','text_truncated':False}

async def model(config,job,sources,facts):
    return ResearchResult(papers=[Paper(id='model-made-id',title='合成论文甲：平台治理研究',title_evidence=Quote(source_id='W1',quote='合成论文甲：平台治理研究'),author_evidence=Quote(source_id='W1',quote='作者：合成大学 张老师'),published_year=2025,date_evidence=Quote(source_id='W1',quote='发表年份：2025'),content_level='abstract',content_evidence=[Quote(source_id='W1',quote='本文分析平台劳动者的协作机制')],fit_note='未来兴趣可进一步核对。',profile_fact_ids=[facts[0].id],unknowns=[])],gaps=[]),{'total_tokens':50},'synthetic-model'

@pytest.fixture
def prepared(web,monkeypatch):
    client,_,_,_,_,user=web
    from baoyan import jobs
    queued=[];monkeypatch.setattr(jobs,'build_queue',lambda _:(SimpleNamespace(outreach_enqueue=queued.append),None));monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    r=client.post('/web-api/profile-intake/confirm',json=submission(),headers=HEADERS);assert r.status_code==200,r.text
    profile=r.json();store=client.app.state.discoveries
    discovery,_=store.create(user['id'],DiscoveryRequest(profile_revision=1,request_id=uuid4()),profile)
    discovery['status']='succeeded';discovery['result']['sources']=[{'id':'S1','url':'https://synthetic.edu.cn/teacher','title':'合成大学 张老师','text':'合成大学 张老师。研究方向为平台治理。','sha256':'a'*64,'fetched_at':'2026-11-08T00:00:00Z','text_truncated':False}]
    discovery['result']['candidates']=[{'name':'张老师','school':'合成大学','department':'社会学系','identity_evidence':[{'source_id':'S1','quote':'合成大学 张老师'}],'research_evidence':[{'source_id':'S1','quote':'研究方向为平台治理'}],'fit_reason':'探索参考','preparation':'核对论文','profile_fact_ids':[],'email':None,'unknowns':[]}];store.save(discovery)
    body={'request_id':str(uuid4()),'discovery_id':discovery['id'],'candidate_index':0,'profile_revision':1,'max_searches':1,'max_pages':1}
    r=client.post(BASE+'/jobs',json=body,headers=HEADERS);assert r.status_code==202,r.text
    job=r.json()
    return client,user,discovery,job,body,queued


def finish(client,job,web=None,model_fn=model):
    service.execute(job['id'],client.app.state.outreach,engine=lambda j,s:service.run(j,s,web=web or Web(),model=model_fn))
    r=client.get(BASE+'/jobs/'+job['id'],headers=HEADERS);assert r.status_code==200,r.text
    return r.json()


def generate(client,job,monkeypatch,**fields):
    from baoyan.modules.materials import service as materials
    async def draft(config,payload,evidence):
        assert any(e.role=='mentor_research' and '张老师' in e.text for e in evidence)
        assert any(e.id=='MP1' and PAPER_TEXT.splitlines()[0] in e.text for e in evidence)
        return Generated(title='给张老师的合成联系草稿',body='尊敬的张老师：\n我留意到平台治理研究，拟进一步学习相关问题。\n【姓名待补充】',evidence_ids=['M0','MP1',evidence[0].id],missing_information=['尚未核对当年招生情况。']),{'model_requests':1,'total_tokens':60},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',draft)
    body={'request_id':str(uuid4()),'paper_ids':['P1'],'target_confirmed':True,'paper_author_confirmed':True,**fields}
    r=client.post(BASE+'/jobs/'+job['id']+'/drafts',json=body,headers=HEADERS)
    return r,body


def test_enrichment_failure_keeps_verified_papers(prepared):
    client,_,_,job,*_=prepared
    class AdditionalSource(Web):
        async def search(self,query):
            return [{'url':'https://synthetic.edu.cn/'+('extra' if query.startswith('"') else 'paper'),'title':'合成论文'}]
    async def malformed(config,task,sources,facts):
        if any(s['id'].startswith('T') for s in sources):
            raise ModelError('MODEL_INVALID_RESULT')
        return await model(config,task,sources,facts)
    result=finish(client,job,web=AdditionalSource(),model_fn=malformed)
    assert result['status']=='partial' and 'MODEL_INVALID_RESULT' in result['warnings']
    assert result['papers'][0]['title']=='合成论文甲：平台治理研究'


def test_preparation_pins_target_profile_sources_and_checks_paper_evidence(prepared):
    client,user,discovery,job,body,queued=prepared
    assert queued==[job['id']] and client.post(BASE+'/jobs',json=body,headers=HEADERS).json()['id']==job['id'] and queued==[job['id']]
    assert job['target']['identity_evidence'][0]['source_id']=='DS1'
    assert all('text' not in source for source in job['sources'])
    web=Web();row=finish(client,job,web)
    assert row['status']=='succeeded' and row['papers'][0]['id']=='P1' and row['papers'][0]['content_level']=='abstract'
    assert row['request']['profile_revision']==1 and row['profile_hash']==job['profile_hash']
    assert len(web.searches)==2 and len(web.reads)==1 and row['usage']['model_requests']==1
    assert '同一人' in row['papers'][0]['unknowns'][-1]
    snapshot=client.get(BASE+'/jobs/'+job['id']+'/sources/W1',headers=HEADERS);assert snapshot.status_code==200 and snapshot.json()['text']==PAPER_TEXT
    service.execute(job['id'],client.app.state.outreach,engine=lambda *_:pytest.fail('Completed preparation cannot execute again'))
    assert client.app.state.discoveries.get(discovery['id'],user['id'])['result']['sources'][0]['id']=='S1'


def test_draft_without_papers_uses_only_available_mentor_evidence(prepared, monkeypatch):
    client, _, _, job, *_ = prepared
    store = client.app.state.outreach
    raw = store.get(job['id'])
    raw.update(status='partial', stage='complete', papers=[])
    store.save(raw)
    from baoyan.modules.materials import service as materials

    async def draft(config, payload, evidence):
        assert [item.id for item in evidence if item.role == 'mentor_research'] == ['M0']
        assert '研究方向为平台治理' in evidence[0].text
        assert '不提及具体论文、论文结论或阅读经历' in payload.requirements
        return Generated(title='联系草稿', body='张老师您好，我想了解平台治理方向的研究。', evidence_ids=['M0'], missing_information=[]), {}, 'synthetic-model'

    monkeypatch.setattr(materials, 'call_model', draft)
    body = {'request_id': str(uuid4()), 'use_profile': False, 'paper_ids': [], 'target_confirmed': True}
    url = f"{BASE}/jobs/{job['id']}/drafts"
    response = client.post(url, json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()['mentor_context']['paper_ids'] == []
    assert client.post(url, json=body, headers=HEADERS).json()['id'] == response.json()['id']
    assert client.post(url, json={**body, 'reading_paper_ids': ['P1']}, headers=HEADERS).status_code == 422


def test_generated_material_and_draft_contact_are_version_pinned_and_replayable(prepared,monkeypatch):
    client,_,_,job,*_=prepared;row=finish(client,job)
    r,body=generate(client,row,monkeypatch);assert r.status_code==200,r.text
    from baoyan.modules.materials.outreach_prompt import VERSION
    doc=r.json();assert doc['mentor_context']['preparation_id']==job['id'] and doc['profile_revision']==1 and doc['generation_version']==VERSION
    assert client.post(BASE+'/jobs/'+job['id']+'/drafts',json=body,headers=HEADERS).json()['id']==doc['id']
    assert client.get(BASE+'/jobs/'+job['id']+'/drafts',headers=HEADERS).json()[0]['id']==doc['id']
    edited=client.patch('/web-api/materials/documents/'+doc['id'],json={'expected_revision':1,'title':doc['title'],'body':doc['body']+'\n本人新增核对说明','reviewed':True},headers=HEADERS);assert edited.status_code==200
    adopt={'request_id':str(uuid4()),'material_id':doc['id'],'material_revision':1,'confirmed':True}
    r=client.post(BASE+'/jobs/'+job['id']+'/application',json=adopt,headers=HEADERS);assert r.status_code==201,r.text
    project=r.json();assert project['data']['contacts'][0]['kind']=='draft' and '尚未发送' in project['data']['contacts'][0]['note']
    assert project['material_refs'][0]['revision']==1 and project['data']['school']=='合成大学' and project['data']['cycle']==''
    assert client.post(BASE+'/jobs/'+job['id']+'/application',json=adopt,headers=HEADERS).json()==project
    assert client.get('/web-api/materials/documents/'+doc['id']+'/versions/1',headers=HEADERS).json()['body']==doc['body']
    next_adopt={**adopt,'request_id':str(uuid4()),'material_revision':2,'project_id':project['id'],'expected_revision':1}
    r=client.post(BASE+'/jobs/'+job['id']+'/application',json=next_adopt,headers=HEADERS);assert r.status_code==201,r.text
    assert r.json()['revision']==2 and len(r.json()['data']['contacts'])==2
    assert client.post(BASE+'/jobs/'+job['id']+'/application',json=next_adopt,headers=HEADERS).json()['revision']==2
    assert client.post(BASE+'/jobs/'+job['id']+'/application',json={**next_adopt,'request_id':str(uuid4())},headers=HEADERS).status_code==409


def test_quote_and_metadata_validation_discards_invented_paper_and_false_year(prepared):
    client,_,_,job,*_=prepared
    async def invalid(config,j,sources,facts):
        result,usage,name=await model(config,j,sources,facts)
        result.papers[0].date_evidence=Quote(source_id='W1',quote='不存在的日期');result.papers[0].published_year=2026
        invented=result.papers[0].model_copy(deep=True);invented.title='不存在的论文'
        result.papers.append(invented)
        return result,usage,name
    row=finish(client,job,model_fn=invalid)
    assert len(row['papers'])==1 and row['papers'][0]['published_year'] is None and row['gaps']


def test_resume_reuses_successful_reads_and_bounds_model_attempts(prepared):
    client,_,_,job,*_=prepared;web=Web()
    async def fail(*args):raise ModelError('MODEL_INVALID_RESULT')
    row=finish(client,job,web,fail);assert row['status']=='failed' and row['can_resume']
    assert client.post(BASE+'/jobs/'+job['id']+'/resume',headers=HEADERS).status_code==200
    row=finish(client,job,web,fail);assert row['status']=='failed' and not row['can_resume']
    assert len(web.searches)==len(web.reads)==1 and row['usage']['model_requests']==2
    assert client.post(BASE+'/jobs/'+job['id']+'/resume',headers=HEADERS).status_code==409


def test_rename_round_trip_keeps_other_identity_notes_and_links_out_of_outreach(prepared):
    from test_mentor_intents import OUTREACH, add, edit, finish
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    old_note='https://synthetic.edu.cn/old-project'
    new_note='https://synthetic.edu.cn/new-project'
    info=item['preferences']['personal_info']
    original_name=info.get('name') or item['target']['name']
    first,_=edit(client,item,personal_info={**info,'name':original_name,'research_notes':[dict(kind='project',text='原老师的项目',source=old_note)]})
    assert first.status_code==200,first.text
    second,_=edit(client,first.json(),personal_info={**info,'name':'另一位老师',
        'research_notes':[dict(kind='project',text='原老师的项目',source=old_note),dict(kind='project',text='新老师的项目',source=new_note)]})
    assert second.status_code==200,second.text
    back,_=edit(client,second.json(),personal_info={**info,'name':original_name,
        'research_notes':[dict(kind='project',text='原老师的项目',source=old_note),dict(kind='project',text='新老师的项目',source=new_note)]})
    assert back.status_code==200,back.text
    body={'request_id':str(uuid4()),'intent_id':item['id'],'paper_urls':[old_note,new_note]}
    response=client.post(OUTREACH,json=body,headers=HEADERS)
    assert response.status_code==202,response.text
    assert response.json()['request']['paper_urls']==[old_note]
    assert [note['text'] for note in response.json()['intent_snapshot']['notes']]==['原老师的项目']


def test_sources_jobs_generation_and_application_handoff_are_owner_isolated(prepared,web,monkeypatch):
    client,_,_,job,body,_=prepared;finish(client,job)
    r,_=generate(client,job,monkeypatch);assert r.status_code==200
    client.post('/web-api/auth/logout',headers=HEADERS);signup(client,web[4],'other-outreach@example.com')
    assert client.get(BASE+'/jobs',headers=HEADERS).json()==[]
    assert client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())},headers=HEADERS).status_code==404
    for suffix in ('','/sources/W1','/drafts'):
        assert client.get(BASE+'/jobs/'+job['id']+suffix,headers=HEADERS).status_code==404
    for suffix in ('cancel','resume','drafts','application'):
        payload={'request_id':str(uuid4()),'paper_ids':['P1'],'target_confirmed':True,'paper_author_confirmed':True} if suffix=='drafts' else {'request_id':str(uuid4()),'material_id':r.json()['id'],'material_revision':1,'confirmed':True} if suffix=='application' else None
        assert client.post(BASE+'/jobs/'+job['id']+'/'+suffix,json=payload,headers=HEADERS).status_code==404
    assert client.delete(BASE+'/jobs/'+job['id'],headers=HEADERS).status_code==404
    client.cookies.clear();assert client.get(BASE+'/jobs',headers=HEADERS).status_code==401


def test_untrusted_paper_url_and_unconfirmed_draft_are_rejected(prepared):
    client,_,_,job,body,_=prepared
    assert client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4()),'paper_urls':['http://127.0.0.1/private']},headers=HEADERS).status_code==422
    assert client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4()),'paper_urls':['https://edu.cn.evil.example/paper']},headers=HEADERS).status_code==422
    assert client.post(BASE+'/jobs/'+job['id']+'/drafts',json={'request_id':str(uuid4()),'paper_ids':['P1'],'target_confirmed':False,'paper_author_confirmed':False},headers=HEADERS).status_code==422


def test_linked_draft_requires_both_student_and_paper_references(prepared,monkeypatch):
    client,_,_,job,*_=prepared;finish(client,job)
    from baoyan.modules.materials import service as materials
    async def missing_paper(config,payload,evidence):
        return Generated(title='缺少论文编号的草稿',body='此处没有可核对论文连接。',evidence_ids=['M0',evidence[0].id],missing_information=[]),{},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',missing_paper)
    response=client.post(BASE+'/jobs/'+job['id']+'/drafts',json={'request_id':str(uuid4()),'paper_ids':['P1'],'target_confirmed':True,'paper_author_confirmed':True},headers=HEADERS)
    assert response.status_code==503 and response.json()['detail']['code']=='MODEL_INVALID_RESULT'
    assert client.get(BASE+'/jobs/'+job['id']+'/drafts',headers=HEADERS).json()==[]


def test_arxiv_full_author_metadata_is_pinned_and_reused_after_model_failure(prepared):
    client,_,_,job,*_=prepared;web=Web();metadata_calls=[]
    async def results(query):return [{'url':'https://arxiv.org/abs/2404.06395','title':'Full author metadata fixture'}]
    web.search=results
    async def metadata(url):
        metadata_calls.append(url)
        return {'url':'https://export.arxiv.org/api/query?id_list=2404.06395','title':'Full authors','text':'Full author metadata fixture\nAuthors: First Author, 张老师\nSubmitted: 2024','sha256':'b'*64,'fetched_at':'2026-11-08T00:00:00Z','text_truncated':False}
    async def fail(*args):raise ModelError('MODEL_UNAVAILABLE')
    store=client.app.state.outreach
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=web,model=fail,metadata=metadata))
    raw=store.get(job['id']);assert raw['usage']['metadata_requests']==1 and raw['sources'][-1]['id']=='A1'
    assert '张老师' in raw['sources'][-1]['text']
    assert client.post(BASE+'/jobs/'+job['id']+'/resume',headers=HEADERS).status_code==200
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=web,model=fail,metadata=metadata))
    assert len(metadata_calls)==1 and store.get(job['id'])['usage']['model_requests']==2


def test_changed_requirements_cannot_reuse_a_new_draft_receipt(prepared, monkeypatch):
    from baoyan.modules.mentor_matching.outreach.api import _FOCUS_INSTRUCTIONS
    client, _, _, job, *_ = prepared
    finish(client, job, web=Web())
    response, payload = generate(client, job, monkeypatch, requirements='请简短。')
    assert response.status_code == 200, response.text
    changed = client.post(BASE + '/jobs/' + job['id'] + '/drafts',
                          json={**payload, 'requirements': _FOCUS_INSTRUCTIONS + '\n请简短。'}, headers=HEADERS)
    assert changed.status_code == 409 and changed.json()['detail']['code'] == 'MATERIAL_REQUEST_CONFLICT'


def test_oversized_pre_upgrade_draft_replays_before_current_size_limit(prepared, monkeypatch):
    from types import SimpleNamespace
    from baoyan.modules.materials import service as material_service
    from baoyan.modules.materials.schemas import DocumentWrite, Evidence, GenerateWrite, MentorContext
    from baoyan.modules.profile_intake.store import canonical
    client, user, _, _, _, _ = prepared
    materials = client.app.state.materials
    owner = user['id']
    context = MentorContext(preparation_id=uuid4(), mentor_name='张老师', school='合成大学', paper_ids=[], source_refs=[])
    extra = Evidence(id='M0', source='已选择目标导师的公开线索', text='合成大学 张老师。', confirmed=False, role='mentor_research')
    legacy_req = '基础要求。请简短。'
    new_req = '基础要求。' + 'P' * 400 + '\n' + '请简短。'
    placeholder_ids = [uuid4(), uuid4()]

    def context_size(length, requirement):
        attachments = [SimpleNamespace(id=identifier, filename='note.txt', text='a' * length) for identifier in placeholder_ids]
        evidence = material_service.facts_for(None, attachments) + [extra]
        evidence.append(Evidence(id='T1', source='用户提供的目标与要求（不是既有经历）', text=requirement,
                                 confirmed=False, role='task_requirements'))
        return len(canonical([entry.model_dump() for entry in evidence]))

    low, high = 0, 45000
    while low < high:
        middle = (low + high + 1) // 2
        if context_size(middle, legacy_req) <= 65000:
            low = middle
        else:
            high = middle - 1
    length = low
    assert context_size(length, legacy_req) <= 65000 < context_size(length, new_req)
    files = [materials.add_file(owner, f'note{index}.txt', 'text/plain', b'x', 'a' * length, None)
             for index in range(2)]
    request_id = uuid4()
    payload = GenerateWrite(kind='outreach', request_id=request_id, attachment_ids=[f.id for f in files], requirements=new_req)
    body = payload.model_dump(mode='json')
    body.pop('folder_id', None)
    body['mentor_context'] = context.model_dump(mode='json')
    body['mentor_evidence'] = [extra.model_dump()]
    legacy_body = {**body, 'requirements': legacy_req}
    legacy_fingerprint = hashlib.sha256(canonical(legacy_body).encode()).hexdigest()
    assert materials.reserve(owner, request_id, legacy_fingerprint) is None
    document = materials.generated(owner, request_id, DocumentWrite(kind='outreach', title='旧草稿', body='旧正文'),
                                   requirements=legacy_req, language='zh', evidence=[], evidence_ids=[],
                                   missing_information=[], model='old', usage={}, mentor_context=context,
                                   generation_version='outreach-old')

    async def forbidden(config, payload, evidence):
        raise AssertionError('pre-upgrade draft replay must not build evidence or call the model')
    monkeypatch.setattr(material_service, 'call_model', forbidden)
    replayed = asyncio.run(material_service.generate(
        materials, client.app.state.profiles, owner, payload, extra_evidence=[extra],
        mentor_context=context, legacy_requirements=legacy_req))
    assert replayed.id == document.id
    fresh = payload.model_copy(update={'request_id': uuid4()})
    with pytest.raises(material_service.MaterialError) as error:
        asyncio.run(material_service.generate(
            materials, client.app.state.profiles, owner, fresh, extra_evidence=[extra],
            mentor_context=context, legacy_requirements=legacy_req))
    assert error.value.code == 'MATERIAL_CONTEXT_TOO_LARGE'
    with materials.connection() as db:
        assert db.execute('SELECT 1 FROM generations WHERE owner=? AND request_id=?',
                          (owner, str(fresh.request_id))).fetchone() is None


def test_pre_upgrade_contact_draft_replays_without_model_call(prepared, monkeypatch):
    import sqlite3
    from baoyan.modules.materials.store import MaterialStore
    client,user,discovery,job,body,queued=prepared
    finish(client,job,web=Web())
    captured={}
    original=MaterialStore.reserve
    def capture(self,owner,request_id,fingerprint,accepted=None):
        captured['fingerprint']=fingerprint;captured['accepted']=set(accepted or {fingerprint})
        return original(self,owner,request_id,fingerprint,accepted=accepted)
    monkeypatch.setattr(MaterialStore,'reserve',capture)
    response,payload=generate(client,job,monkeypatch,requirements='请突出平台治理经历。')
    assert response.status_code==200, response.text
    document=response.json()
    assert len(captured['accepted'])==2
    legacy=captured['accepted']-{captured['fingerprint']}
    assert len(legacy)==1
    legacy_hash=legacy.pop()
    monkeypatch.setattr(MaterialStore,'reserve',original)
    store=client.app.state.materials
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE generations SET fingerprint=? WHERE owner=? AND request_id=?",(legacy_hash,user['id'],payload['request_id']))
    async def forbidden(config,payload,evidence):
        raise AssertionError('pre-upgrade draft replay must not call the model')
    from baoyan.modules.materials import service as materials
    monkeypatch.setattr(materials,'call_model',forbidden)
    again=client.post(BASE+'/jobs/'+job['id']+'/drafts',json=payload,headers=HEADERS)
    assert again.status_code==200, again.text
    assert again.json()['id']==document['id']
    changed=client.post(BASE+'/jobs/'+job['id']+'/drafts',json={**payload,'requirements':'请改为突出教学经历。'},headers=HEADERS)
    assert changed.status_code==409 and changed.json()['detail']['code']=='MATERIAL_REQUEST_CONFLICT'
    changed_evidence=client.post(BASE+'/jobs/'+job['id']+'/drafts',json={**payload,'paper_ids':[],'paper_author_confirmed':False},headers=HEADERS)
    assert changed_evidence.status_code==409 and changed_evidence.json()['detail']['code']=='MATERIAL_REQUEST_CONFLICT'
