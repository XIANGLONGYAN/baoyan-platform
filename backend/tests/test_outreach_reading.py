import asyncio
from uuid import uuid4
from test_web import HEADERS, signup, web
from test_mentor_outreach import prepared, finish, generate
from baoyan.modules.mentor_matching.outreach import service
from baoyan.modules.mentor_matching.outreach.schemas import Paper, Quote, ResearchResult, PaperSummary


def test_explicit_title_kept_when_metadata_is_incomplete():
    seeds=service.explicit_title_seeds([{'id':'W1','url':'https://example.edu.cn/faculty','text':'代表性论文：《How to Fine-tune BERT for Text Classification》。教材《神经网络与深度学习》。'}])
    assert len(seeds)==1 and seeds[0]['title']=='How to Fine-tune BERT for Text Classification'
    assert seeds[0]['author_evidence'] is None and seeds[0]['content_level']=='metadata'


def test_article_enrichment_does_not_discard_original_named_papers():
    original=[{'title':'Sample Paper Title','author_evidence':None},{'title':'Another Original Title','author_evidence':None}]
    enriched=[{'title':'Sample Paper Title?','author_evidence':{'quote':'Author'}},{'title':'Different related work','author_evidence':None}]
    papers=service.merge_paper_results(original,enriched)
    assert [p['title'] for p in papers]==['Sample Paper Title?','Another Original Title','Different related work']
    assert papers[0]['author_evidence'] and [p['id'] for p in papers]==['P1','P2','P3']


def test_reading_notes_files_isolation_revision_and_draft_selection(prepared, monkeypatch, web):
    client,user,_,job,*_=prepared
    job=finish(client,job)
    url=f"/web-api/mentor-outreach/jobs/{job['id']}/papers/P1/reading"
    assert client.get(url,headers=HEADERS).json()['revision']==0
    saved=client.put(url,json={'expected_revision':0,'reflection':'我想进一步了解论文中的实验设计。'},headers=HEADERS)
    assert saved.status_code==200,saved.text
    assert client.put(url,json={'expected_revision':0,'reflection':'旧窗口'},headers=HEADERS).status_code==409
    file=client.post('/web-api/materials/files',files={'file':('paper.txt',b'Synthetic paper: methods and experiments.','text/plain')},headers=HEADERS).json()
    from baoyan.modules.materials import service as materials
    calls=[]
    async def summary(config,instructions,payload,schema,**kwargs):
        calls.append(payload)
        if len(calls)==1:raise materials.MaterialError('MODEL_INVALID_RESULT',502)
        return PaperSummary(summary='模型阅读参考：本文比较了实验方案；请结合原文核对。'),{},'synthetic'
    monkeypatch.setattr(materials,'json_completion',summary)
    body={'request_id':str(uuid4()),'expected_revision':1,'file_id':file['id'],'paper_confirmed':True}
    result=client.post(url+'/summary',json=body,headers=HEADERS)
    assert result.status_code==200,result.text
    assert result.json()['reflection']==saved.json()['reflection'] and result.json()['model_summary']
    assert client.post(url+'/summary',json=body,headers=HEADERS).json()==result.json()
    assert len(calls)==2 and 'Synthetic paper' in calls[0]['text']
    assert client.get(url,headers=HEADERS).json()==result.json()
    # Draft generation receives only reading notes explicitly selected by the user.
    async def draft(store,profiles,owner,payload,**kwargs):
        notes=[e for e in kwargs['extra_evidence'] if e.id=='RP1']
        if include_notes:
            assert notes and '模型基于上传文件' in notes[0].text and saved.json()['reflection'] in notes[0].text
        else:assert not notes
        raise materials.MaterialError('SYNTHETIC_STOP',503)
    monkeypatch.setattr(materials,'generate',draft)
    for include_notes in (True,False):
        response=client.post(f"/web-api/mentor-outreach/jobs/{job['id']}/drafts",json={'request_id':str(uuid4()),'use_profile':False,'paper_ids':['P1'],'reading_paper_ids':['P1'] if include_notes else [],'target_confirmed':True,'paper_author_confirmed':True},headers=HEADERS)
        assert response.status_code==503,response.text
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,web[4],'other-paper-reader@example.com')
    assert client.get(url,headers=HEADERS).status_code==404
    assert client.post(url+'/summary',json=body,headers=HEADERS).status_code==404


def test_title_search_enriches_faculty_metadata_and_checks_public_pdf(prepared,monkeypatch):
    client,_,_,job,*_=prepared
    calls=[]
    class Web:
        async def search(self,query):
            calls.append(query)
            return [{'url':'https://arxiv.org/abs/2401.12345' if query.startswith('"') else 'https://synthetic.edu.cn/faculty','title':'Sample paper title'}]
        async def read(self,url):
            return {'url':url,'title':'Sample paper title','text':'Sample paper title. Authors: Teacher Example. Methods and findings.','fetched_at':'2026-11-29T00:00:00Z','sha256':'a'*64,'text_truncated':False}
    async def model(config,job,sources,facts):
        ref=sources[-1]['id']
        return ResearchResult(papers=[Paper(id='x',title='Sample paper title',title_evidence=Quote(source_id=ref,quote='Sample paper title'),author_evidence=Quote(source_id=ref,quote='Authors: Teacher Example') if ref.startswith('T') else None,published_year=None,date_evidence=None,content_level='metadata',content_evidence=[],fit_note='',profile_fact_ids=[],unknowns=[])],gaps=[]),{},'synthetic'
    async def available(url):return url=='https://arxiv.org/pdf/2401.12345'
    monkeypatch.setattr(service,'pdf_available',available)
    result=finish(client,job,web=Web(),model_fn=model)
    assert any(q=='"Sample paper title"' for q in calls)
    assert result['papers'][0]['author_evidence']
    assert result['papers'][0]['download_url']=='https://arxiv.org/pdf/2401.12345'
    assert result['papers'][0]['article_url']=='https://arxiv.org/abs/2401.12345'
    async def blocked(url):return False
    monkeypatch.setattr(service,'pdf_available',blocked)
    papers=result['papers'];papers[0]['download_url']=''
    raw=client.app.state.outreach.get(job['id'])
    asyncio.run(service.paper_links(papers,raw['sources']))
    assert papers[0]['download_url']=='' and papers[0]['article_url']
