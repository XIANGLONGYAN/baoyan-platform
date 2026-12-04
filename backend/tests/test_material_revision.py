from types import SimpleNamespace
from uuid import uuid4
import pytest
from test_web import HEADERS,signup,web
from test_profile_intake import submission
from baoyan.modules.materials.schemas import DocumentWrite
from baoyan.modules.materials.revision import service
from baoyan.modules.materials.revision.schemas import Analysis,Proposal,Basis
from baoyan.model_api import ModelError

BASE='/web-api/resume-review'
BODY='# 教育\n合成大学，本科，起止年份待补\n\n# 经历\n- 参与基线实验，整理数据并核对结果。\n- 计划了解编程与算法。\n'

@pytest.fixture
def review(web,monkeypatch):
    client,_,_,_,_,user=web
    from baoyan import jobs
    queued=[];monkeypatch.setattr(jobs,'build_queue',lambda _:(SimpleNamespace(revision_enqueue=queued.append),None));monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    r=client.post('/web-api/profile-intake/confirm',json=submission(),headers=HEADERS);assert r.status_code==200
    source=client.app.state.materials.create(user['id'],DocumentWrite(kind='resume',title='合成学术简历',body=BODY),model='synthetic-source')
    body={'request_id':str(uuid4()),'document_id':str(source.id),'document_revision':1,'profile_revision':1,'requirements':'保留本人贡献，适配研究型项目。'}
    r=client.post(BASE+'/jobs',json=body,headers=HEADERS);assert r.status_code==202,r.text
    return client,user,source,r.json(),body,queued

async def model(config,job):
    return Analysis(suggestions=[Proposal(block_id=4,replacement='- 参与基线实验；整理数据并核对结果。',reason='分清本人行动，保留参与边界。',basis=[Basis(evidence_id='B4',quote='参与基线实验，整理数据并核对结果')],questions=[])],questions=['是否有可核对的实验规模或记录？未提供时不添加数字。']),{'total_tokens':40},'synthetic-model'


def test_revision_keeps_editorial_notes_in_questions(review):
    client, _, _, row, *_ = review
    async def annotated(config, job):
        result, usage, name = await model(config, job)
        result.suggestions[0].replacement += '（不代表学历或学位情况）\n讲述提示：核对本人贡献。'
        return result, usage, name
    row = finish(client, row, annotated)
    assert len(row['suggestions']) == 1
    assert '不代表学历' not in row['suggestions'][0]['replacement']
    assert '讲述提示' not in row['suggestions'][0]['replacement']
    assert any('不代表学历' in q for q in row['questions'])
    assert any('讲述提示' in q for q in row['questions'])


def finish(client,job,model_fn=model):
    service.execute(job['id'],client.app.state.revisions,engine=lambda j,s:service.run(j,s,model=model_fn))
    response=client.get(BASE+'/jobs/'+job['id'],headers=HEADERS);assert response.status_code==200,response.text
    return response.json()


def decide(client,row,decision='accepted',manual=None,confirmed=True):
    r=client.patch(BASE+f"/jobs/{row['id']}/suggestions/{row['suggestions'][0]['id']}",json={'expected_revision':row['revision'],'decision':decision,'edited_replacement':manual,'facts_confirmed':confirmed},headers=HEADERS)
    return r


def test_fixed_source_decisions_preview_reject_undo_and_no_implicit_edit(review):
    client,user,source,row,body,queued=review
    assert client.post(BASE+'/jobs',json=body,headers=HEADERS).json()['id']==row['id'] and queued==[row['id']]
    row=finish(client,row);assert row['status']=='succeeded' and row['original_body']==BODY and row['suggestions'][0]['decision']=='pending'
    assert client.get(BASE+f"/jobs/{row['id']}/preview",headers=HEADERS).json()['body']==BODY
    assert decide(client,row,confirmed=False).status_code==409
    accepted=decide(client,row);assert accepted.status_code==200,accepted.text
    after=accepted.json();preview=client.get(BASE+f"/jobs/{row['id']}/preview",headers=HEADERS).json()
    assert '；整理数据' in preview['body'] and preview['accepted_ids']==[row['suggestions'][0]['id']]
    assert {p['kind'] for p in preview['diffs'][row['suggestions'][0]['id']]}>= {'removed','added'}
    assert client.app.state.materials.read(user['id'],source.id).body==BODY
    assert decide(client,row,'rejected').status_code==409
    row=decide(client,after,'pending').json();assert client.get(BASE+f"/jobs/{row['id']}/preview",headers=HEADERS).json()['body']==BODY
    assert row['suggestions'][0]['decision']=='pending'


def test_apply_versions_copy_and_retry_return_original_committed_version(review):
    client,user,source,row,*_=review;row=finish(client,row);row=decide(client,row).json()
    payload={'request_id':str(uuid4()),'expected_revision':row['revision'],'mode':'new_version','title':'针对合成目标的简历','facts_confirmed':True}
    r=client.post(BASE+f"/jobs/{row['id']}/apply",json=payload,headers=HEADERS);assert r.status_code==200,r.text
    saved=r.json();assert saved['revision']==2 and saved['revision_context']['source_revision']==1 and saved['reviewed'] is False
    assert client.app.state.materials.read(user['id'],source.id,1).body==BODY
    assert client.post(BASE+f"/jobs/{row['id']}/apply",json=payload,headers=HEADERS).json()==saved
    later=client.patch('/web-api/materials/documents/'+str(source.id),json={'expected_revision':2,'title':saved['title'],'body':saved['body']+'\n本人后续编辑','reviewed':False},headers=HEADERS);assert later.status_code==200
    assert client.post(BASE+f"/jobs/{row['id']}/apply",json=payload,headers=HEADERS).json()['revision']==2
    copy={**payload,'request_id':str(uuid4()),'mode':'copy'}
    derived=client.post(BASE+f"/jobs/{row['id']}/apply",json=copy,headers=HEADERS);assert derived.status_code==200,derived.text
    assert derived.json()['id']!=str(source.id) and derived.json()['revision']==1 and derived.json()['body']==saved['body']
    assert client.post(BASE+f"/jobs/{row['id']}/apply",json=copy,headers=HEADERS).json()['id']==derived.json()['id']


def test_changed_material_rejects_overwrite_but_manual_copy_preserves_origin(review):
    client,user,source,row,*_=review;row=finish(client,row)
    row=decide(client,row,manual='- 本人手工修订：补充真实项目细节。').json()
    client.patch('/web-api/materials/documents/'+str(source.id),json={'expected_revision':1,'title':source.title,'body':BODY+'\n其他窗口修改','reviewed':False},headers=HEADERS)
    payload={'request_id':str(uuid4()),'expected_revision':row['revision'],'mode':'new_version','title':source.title,'facts_confirmed':True}
    assert client.post(BASE+f"/jobs/{row['id']}/apply",json=payload,headers=HEADERS).status_code==409
    copy=client.post(BASE+f"/jobs/{row['id']}/apply",json={**payload,'request_id':str(uuid4()),'mode':'copy'},headers=HEADERS)
    assert copy.status_code==200 and copy.json()['revision_context']['manual_ids']==[row['suggestions'][0]['id']]
    assert client.app.state.materials.read(user['id'],source.id).revision==2


def test_unfounded_metrics_achievement_and_intake_year_are_withheld(review):
    client,_,_,row,*_=review
    async def unsafe(config,job):
        year=next(e for e in job['evidence'] if e['role']=='target_time')
        job['_source']['model']=None  # Raw user imports must not borrow graduate-intake dates either.
        return Analysis(suggestions=[Proposal(block_id=4,replacement='- 第一作者已发表论文，准确率提高30%。',reason='虚构量化',basis=[Basis(evidence_id='B4',quote='参与基线实验')],questions=[]),Proposal(block_id=2,replacement='目标本科学习年份：'+year['text'],reason='混淆入学年',basis=[Basis(evidence_id=year['id'],quote=year['text'])],questions=[])],questions=[]),{},'synthetic-model'
    row=finish(client,row,unsafe);assert row['status']=='partial' and row['suggestions']==[]
    assert any('数值' in q for q in row['questions']) and any('本科' in q for q in row['questions'])


def test_resume_file_import_is_owned_idempotent_and_preserves_original(web):
    client,_,_,_,accounts,user=web
    file=client.post('/web-api/materials/files',files={'file':('合成简历.txt',BODY.encode(),'text/plain')},headers=HEADERS).json()
    payload={'request_id':str(uuid4()),'file_id':file['id'],'title':'从原文件导入的简历'}
    r=client.post(BASE+'/import',json=payload,headers=HEADERS);assert r.status_code==201,r.text
    doc=r.json();assert doc['body']==BODY and doc['file_origin']['sha256']==file['sha256']
    assert client.get('/web-api/materials/files/'+file['id']+'/download',headers=HEADERS).content==BODY.encode()
    assert client.post(BASE+'/import',json=payload,headers=HEADERS).json()['id']==doc['id']
    client.delete('/web-api/materials/files/'+file['id'],headers=HEADERS)
    assert client.post(BASE+'/import',json=payload,headers=HEADERS).json()['id']==doc['id']
    client.post('/web-api/auth/logout',headers=HEADERS);signup(client,accounts,'other-import@example.com')
    assert client.post(BASE+'/import',json={**payload,'request_id':str(uuid4())},headers=HEADERS).status_code==404


def test_review_privacy_and_explicit_source_references_cannot_be_borrowed(review,web):
    client,user,source,row,body,_=review;row=finish(client,row)
    client.post('/web-api/auth/logout',headers=HEADERS);signup(client,web[4],'other-review@example.com')
    assert client.get(BASE+'/jobs',headers=HEADERS).json()==[]
    assert client.get(BASE+f"/sources/{source.id}?revision=1",headers=HEADERS).status_code==404
    assert client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())},headers=HEADERS).status_code==404
    for suffix in ('','/preview'):assert client.get(BASE+'/jobs/'+row['id']+suffix,headers=HEADERS).status_code==404
    for name in ('cancel','resume'):assert client.post(BASE+'/jobs/'+row['id']+'/'+name,headers=HEADERS).status_code==404
    assert decide(client,row).status_code==404
    assert client.post(BASE+f"/jobs/{row['id']}/apply",json={'request_id':str(uuid4()),'expected_revision':row['revision'],'mode':'copy','title':'越权','facts_confirmed':True},headers=HEADERS).status_code==404
    assert client.delete(BASE+'/jobs/'+row['id'],headers=HEADERS).status_code==404
    client.cookies.clear();assert client.get(BASE+'/jobs',headers=HEADERS).status_code==401


def test_failed_analysis_is_resumed_explicitly_at_most_twice(review):
    client,_,_,row,*_=review
    async def fail(*args):raise ModelError('MODEL_INVALID_RESULT')
    row=finish(client,row,fail);assert row['can_resume']
    assert client.post(BASE+'/jobs/'+row['id']+'/resume',headers=HEADERS).status_code==200
    row=finish(client,row,fail);assert not row['can_resume'] and row['usage']['model_requests']==2
    assert client.post(BASE+'/jobs/'+row['id']+'/resume',headers=HEADERS).status_code==409


def test_negative_or_planned_completion_does_not_support_completed_claim():
    assert not service.asserted('未独立完成该实验。','独立完成')
    assert not service.asserted('计划作为第一作者完成论文。','第一作者')
    assert service.asserted('独立完成数据核对。','独立完成')
    raw={'blocks':[{'id':1,'text':'未独立完成该实验。','section':'经历'}],'request':{'block_ids':[]},'evidence':[{'id':'B1','source':'原文','text':'未独立完成该实验。','confirmed':False,'role':'attachment'}],'_source':{'model':None},'source_reviewed':False}
    result=Analysis(suggestions=[Proposal(block_id=1,replacement='独立完成该实验。',reason='无依据提升',basis=[Basis(evidence_id='B1',quote='未独立完成该实验')],questions=[])],questions=[])
    suggestions,questions=service.validate(result,raw)
    assert not suggestions and questions
