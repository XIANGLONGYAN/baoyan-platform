"""Network identity, counting, persistence and real owner gateway."""
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
import pytest
from test_web import HEADERS,signup,web
from test_mentor_outreach import prepared
from test_mentor_intents import add
from test_mentor_discovery import response
from baoyan.modules.mentor_matching.intents import collaboration as service
from baoyan.modules.mentor_matching.intents.collaboration_store import NetworkStore
from baoyan.web_sources import WebError

BASE='/web-api/mentor-intents'
A='https://openalex.org/A1';B='https://openalex.org/A2';C='https://openalex.org/A3'
TITLE='Synthetic membrane study'
TEXT='合成大学 张老师，英文署名 Laoshi Zhang。代表论文 Synthetic membrane study。'

def work(identifier='W1',doi='10.1234/test',own=True,truncated=False):
    return dict(id='https://openalex.org/'+identifier,display_name=TITLE,doi='https://doi.org/'+doi,
        publication_year=2024,is_authors_truncated=truncated,authorships=[
            dict(author=dict(id=A if own else 'https://openalex.org/A9',display_name='Laoshi Zhang'),institutions=[dict(id='I1',display_name='合成大学')]),
            dict(author=dict(id=B,display_name='Same Name'),institutions=[dict(id='I1',display_name='合成大学')]),
            dict(author=dict(id=C,display_name='Same Name'),institutions=[dict(id='I2',display_name='另一大学')])])

class Web:
    def __init__(self):self.searches=[];self.reads=[]
    async def search(self,query):self.searches.append(query);return [dict(url='https://synthetic.edu.cn/teacher',title='张老师')]
    async def read(self,url):self.reads.append(url);return dict(url=url,title='合成大学 张老师',text=TEXT)

class Index:
    def __init__(self):self.calls=[];self.fail_once=False
    async def __call__(self,path,params):
        self.calls.append((path,params))
        if self.fail_once:self.fail_once=False;raise WebError('NETWORK_METADATA_UNAVAILABLE')
        if path=='institutions':return dict(results=[dict(id='I1',homepage_url='https://synthetic.edu.cn')])
        if path=='authors':return dict(results=[dict(id=A,display_name='Laoshi Zhang',orcid=None,last_known_institutions=[dict(display_name='合成大学')])])
        if 'from_publication_date' in params.get('filter',''):
            return dict(meta={'count':9},results=[work(),work('W2'),work('W3','10.1234/other'),work('W4','10.1234/wrong',own=False)])
        return dict(results=[work()])

class Model:
    def __init__(self,approved=True,forged=False):self.calls=[];self.approved=approved;self.forged=forged
    async def __call__(self,settings,messages,**kwargs):
        self.calls.append(messages);body=messages[1]['content']
        assert 'profile_facts' not in body and '私人备注' not in body
        if '抽取目标导师实际使用' in messages[0]['content']:
            result=dict(aliases=[dict(name='Laoshi Zhang',evidence=dict(source_id='N1',quote='Laoshi Zhang'))])
        elif '独立复核作者绑定' in messages[0]['content']:
            result=dict(approved=self.approved,reason='已核对官网题名、作者与机构')
        else:
            result=dict(author_id=A,evidence=[dict(source_id='N1',quote='合成大学 张老师' if not self.forged else '编造身份依据')],
                        paper_matches=[dict(work_id='https://openalex.org/W1',evidence=dict(source_id='N1',quote=TITLE))],reason='同一人')
        return response(json.dumps(result,ensure_ascii=False))

@pytest.fixture
def network(prepared,monkeypatch):
    client,user,discovery,*_=prepared
    item,_=add(client,discovery)
    queue=[]
    from baoyan import jobs
    monkeypatch.setattr(jobs,'build_queue',lambda _:(SimpleNamespace(collaboration_enqueue=queue.append),None))
    payload=dict(request_id=str(uuid4()),expected_revision=item['revision'],year_start=2022,year_end=2026,max_works=25)
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network',json=payload,headers=HEADERS)
    assert r.status_code==202,r.text
    return client,user,item,payload,r.json(),queue


def run(client,job,web=None,model=None,index=None):
    store=NetworkStore(client.app.state.intents)
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=web or Web(),model=model or Model(),metadata=index or Index()))
    return store.get(job['id'])


def test_counting_uses_ids_and_distinct_papers_not_names():
    papers,nodes=service.graph([work(),work('W2'),work('W3','10.1234/other'),work('W4',own=False)],A,25)
    assert len(papers)==2 and len(nodes)==2
    assert all(n['shared_papers']==2 for n in nodes)
    assert nodes[0]['name']==nodes[1]['name'] and nodes[0]['id']!=nodes[1]['id']
    assert {n['affiliation_relation'] for n in nodes}=={'same_institution','different_institution'}
    assert all('student' not in n for n in nodes)


def test_network_pins_target_is_idempotent_and_preserves_favorites(network):
    client,user,item,payload,job,queue=network
    again=client.post(f'{BASE}/{item["id"]}/collaboration-network',json=payload,headers=HEADERS)
    assert again.status_code==202 and again.json()['id']==job['id'] and len(queue)==1
    result=run(client,job)
    assert result['status']=='partial' and result['result']['has_more']
    assert len(result['result']['papers'])==2 and len(result['result']['collaborators'])==2
    assert result['result']['identity']['author_id']==A
    current=client.get(f'{BASE}/{item["id"]}',headers=HEADERS).json()
    assert current['revision']==item['revision'] and current['preferences']==item['preferences']
    r=client.get(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}',headers=HEADERS)
    assert r.status_code==200 and '"text":' not in r.text and '_state' not in r.text
    source=client.get(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/sources/N1',headers=HEADERS)
    assert source.json()['text']==TEXT
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,client.app.state.accounts.settings.data_dir,'other-network@example.com')
    assert client.get(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}',headers=HEADERS).status_code==404
    assert client.get(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/sources/N1',headers=HEADERS).status_code==404


@pytest.mark.parametrize('approved,forged',[(False,False),(True,True)])
def test_unconfirmed_identity_never_publishes_edges(network,approved,forged):
    client,_,_,_,job,_=network
    model=Model(approved,forged);result=run(client,job,model=model)
    assert result['status']=='partial' and not result['result']['collaborators'] and result['result']['identity'] is None
    if forged:assert len(model.calls)==2


def test_failed_metadata_resumes_without_repeating_successful_search_and_model(network):
    client,_,item,_,job,queue=network
    class FailingIndex(Index):
        def __init__(self):
            super().__init__();self.failed=False
        async def __call__(self,path,params):
            if not self.failed and path=='authors':
                self.failed=True;self.calls.append((path,params))
                raise WebError('NETWORK_METADATA_UNAVAILABLE')
            return await super().__call__(path,params)
    web=Web();model=Model();index=FailingIndex()
    failed=run(client,job,web,model,index)
    assert failed['status']=='failed' and failed['error']=='NETWORK_METADATA_UNAVAILABLE'
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/resume',headers=HEADERS)
    assert r.status_code==200,r.text
    final=run(client,job,web,model,index)
    assert final['status']=='partial' and len(web.searches)==1
    assert sum('抽取目标导师实际使用' in c[0]['content'] for c in model.calls)==1


def test_network_cancel_claim_and_revision_conflicts(network):
    client,_,item,payload,job,_=network
    store=NetworkStore(client.app.state.intents)
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/cancel',headers=HEADERS)
    assert r.json()['status']=='cancelled' and store.claim(job['id']) is None
    bad=payload|{'request_id':str(uuid4()),'expected_revision':999}
    assert client.post(f'{BASE}/{item["id"]}/collaboration-network',json=bad,headers=HEADERS).status_code==409
    assert client.post(f'{BASE}/{item["id"]}/collaboration-network',json=payload|{'year_start':2020},headers=HEADERS).status_code==409


def test_worker_recovery_preserves_checkpoint(network):
    client,_,_,_,job,_=network;store=NetworkStore(client.app.state.intents)
    claimed=store.claim(job['id']);claimed['_state']['checkpoint']='kept';store.save(claimed)
    assert store.recover()==1
    saved=store.get(job['id']);assert saved['status']=='interrupted' and saved['_state']['checkpoint']=='kept'


def test_queue_timeout_resume_and_late_worker(network, monkeypatch):
    client,_,item,_,job,_ = network
    from baoyan.modules.mentor_matching.intents import collaboration_store
    store = NetworkStore(client.app.state.intents)
    url = f'{BASE}/{item["id"]}/collaboration-network'
    with monkeypatch.context() as m:
        m.setattr(collaboration_store, 'now', lambda:'2001-01-01T00:00:00+00:00')
        store.save(store.get(job['id']))
    waiting = client.get(url, headers=HEADERS).json()[0]
    assert waiting['error']=='NETWORK_QUEUE_TIMEOUT' and waiting['can_resume']
    assert store.claim(job['id']) is None
    resume = url+'/'+job['id']+'/resume'
    assert client.post(resume, headers=HEADERS).json()['status']=='queued'
    assert client.get(url, headers=HEADERS).json()[0]['status']=='queued'
    with monkeypatch.context() as m:
        m.setattr(collaboration_store, 'now', lambda:'2001-01-01T00:00:00+00:00')
        stale = store.claim(job['id'])
    assert client.get(url, headers=HEADERS).json()[0]['error']=='NETWORK_TIMEOUT'
    assert client.post(resume, headers=HEADERS).json()['status']=='queued'
    fresh = store.claim(job['id'])
    stale['status']='succeeded'
    store.save(stale)
    assert store.get(job['id'])['_claim']==fresh['_claim']


def test_review_envelope():
    parse = service.parse_reply
    assert parse('{"properties":{"approved":true,"reason":"论文一致"}}',service.Review).approved
    with pytest.raises(ValueError):
        parse('{"properties":{"approved":"yes","reason":"猜测"}}',service.Review)


def test_network_papers_inherited_only_for_matching_target(network):
    client,_,item,_,job,_ = network
    run(client,job,model=Model())
    response = client.post('/web-api/mentor-outreach/jobs',
        json={'intent_id':item['id'],'request_id':str(uuid4())},headers=HEADERS)
    assert response.status_code == 202,response.text
    papers=response.json()['papers']
    assert papers[0]['title']==TITLE and papers[0]['content_level']=='metadata'
    assert papers[0]['author_evidence']['source_id'].startswith('NET')
    assert papers[0]['author_evidence']['quote']=='Laoshi Zhang'
    assert papers[0]['article_url']=='https://doi.org/10.1234/test'
    assert any('OpenAlex 索引元数据' in item for item in papers[0]['unknowns'])
    source=client.get(f"/web-api/mentor-outreach/jobs/{response.json()['id']}/sources/NET1",headers=HEADERS)
    assert 'OpenAlex 索引作者署名：Laoshi Zhang' in source.json()['text']


def test_unidentified_index_authors_do_not_break_the_network():
    item=work();item['authorships'].append({'author':{'id':None,'display_name':'Unresolved'},'institutions':[]})
    papers,nodes=service.graph([item],A,25)
    assert len(papers)==1 and len(nodes)==2


def test_real_huey_wire_dispatches_network_once(network,monkeypatch,tmp_path):
    client,_,_,_,job,_=network
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.settings import Settings
    calls=[]
    monkeypatch.setattr(service,'execute',lambda identifier,store:calls.append((identifier,store.intents.path.name)))
    import importlib
    import baoyan.jobs as jobs_module
    (tmp_path/'queue').mkdir()
    queue,_=importlib.reload(jobs_module).build_queue(Settings(tmp_path/'queue','synthetic'))
    queue.collaboration_enqueue(job['id'])
    task=queue.dequeue();assert task is not None;queue.execute(task)
    assert calls==[(job['id'],'mentor-intents.sqlite3')]


def test_alias_and_title_evidence_require_complete_quoted_mention():
    from baoyan.modules.mentor_matching.intents.collaboration import mentions
    assert mentions('合成大学 张老师，英文署名 Laoshi Zhang。', 'Laoshi Zhang')
    assert mentions('代表论文 Synthetic membrane study。', 'Synthetic membrane study')
    assert not mentions('某大学教授', 'Laoshi Zhang')
    assert not mentions('官网只列《Membrane Design for Hydrogen》', 'Membrane Design')
    assert mentions('官网只列《Membrane Design for Hydrogen》', 'Membrane Design for Hydrogen')
    assert not mentions('Membrane Design', 'Membrane Design for Hydrogen')



def test_alias_without_quoted_name_is_not_searched_and_longer_title_is_not_matched(network):
    client,_,item,_,job,_ = network
    class ForgedModel(Model):
        async def __call__(self,settings,messages,**kwargs):
            self.calls.append(messages)
            if '抽取目标导师实际使用' in messages[0]['content']:
                result=dict(aliases=[dict(name='Invented Alias',evidence=dict(source_id='N1',quote='合成大学 张老师'))],
                            publications=[dict(title='Membrane Design',evidence=dict(source_id='N1',quote='Membrane Design for Hydrogen'))])
            elif '独立复核作者绑定' in messages[0]['content']:
                result=dict(approved=True,reason='已核对')
            else:
                result=dict(author_id=A,evidence=[dict(source_id='N1',quote='合成大学 张老师')],
                            paper_matches=[dict(work_id='https://openalex.org/W1',evidence=dict(source_id='N1',quote='Membrane Design for Hydrogen'))],reason='同一人')
            return response(json.dumps(result,ensure_ascii=False))
    index=Index()
    result=run(client,job,web=Web(),model=ForgedModel(),index=index)
    author_queries=[params.get('search') for path,params in index.calls if path=='authors']
    assert 'Invented Alias' not in author_queries
    assert all('Membrane Design' not in str(params) for path,params in index.calls if path=='works')
    assert result['result']['identity'] is None
    assert any('尚未把官网论文/ORCID' in warning for warning in result['result']['warnings'])


def test_resume_rejects_terminal_errors_without_enqueueing(network):
    client,_,item,_,job,_ = network
    store=NetworkStore(client.app.state.intents)
    for error in ('NETWORK_RETRY_LIMIT','NETWORK_METADATA_BUDGET','NETWORK_REVIEW_INVALID'):
        current=store.get(job['id'])
        current.update(status='failed',stage='stopped',error=error)
        with store.intents.db() as db:
            db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',
                       ('failed',json.dumps(current,ensure_ascii=False),job['id']))
        assert not store.public(store.get(job['id'])).can_resume
        r=client.post(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/resume',headers=HEADERS)
        assert r.status_code==409 and r.json()['detail']['code']=='NETWORK_NOT_RESUMABLE'
        assert store.get(job['id'])['status']=='failed'


def test_active_and_history_limits_are_enforced(network):
    client,_,item,payload,job,_ = network
    store=NetworkStore(client.app.state.intents)
    with store.intents.db() as db:
        owner=db.execute('SELECT owner FROM mentor_collaboration_jobs WHERE id=?',(job['id'],)).fetchone()[0]
        from baoyan.modules.mentor_matching.discovery import now
        def insert(identifier,row_owner,intent_id,status):
            db.execute('INSERT INTO mentor_collaboration_jobs VALUES(?,?,?,?,?,?,?)',
                       (identifier,row_owner,intent_id,'req-'+identifier,'fp',status,
                        json.dumps({'updated_at':now(),'status':status})))
    body=dict(request_id=str(uuid4()),expected_revision=item['revision'],year_start=2022,year_end=2026,max_works=25)
    url=f'{BASE}/{item["id"]}/collaboration-network'
    # Same intent cannot have two active jobs.
    r=client.post(url,json=body,headers=HEADERS)
    assert r.status_code==409 and r.json()['detail']['code']=='NETWORK_ALREADY_RUNNING'
    assert client.post(f'{url}/{job["id"]}/cancel',headers=HEADERS).status_code==200
    # Per-owner active cap of two.
    with store.intents.db() as db:
        for n in range(2): insert(f'active-{n}',owner,f'other-intent-{n}','queued')
    r=client.post(url,json=body,headers=HEADERS)
    assert r.status_code==409 and r.json()['detail']['code']=='NETWORK_LIMIT_REACHED'
    # Global active cap of twenty.
    with store.intents.db() as db:
        db.execute("DELETE FROM mentor_collaboration_jobs WHERE id LIKE 'active-%'")
        for n in range(20): insert(f'global-{n}',f'other-owner-{n}',f'global-intent-{n}','running')
    r=client.post(url,json=body,headers=HEADERS)
    assert r.status_code==409 and r.json()['detail']['code']=='NETWORK_LIMIT_REACHED'
    # Per-owner history cap of 200.
    with store.intents.db() as db:
        db.execute("DELETE FROM mentor_collaboration_jobs WHERE id LIKE 'global-%'")
        for n in range(200): insert(f'history-{n}',owner,f'history-intent-{n}','succeeded')
    r=client.post(url,json=body,headers=HEADERS)
    assert r.status_code==409 and r.json()['detail']['code']=='NETWORK_HISTORY_LIMIT'


def test_complete_rejects_truncated_names_and_titles():
    from baoyan.modules.mentor_matching.intents.collaboration import complete
    assert complete('官网只列《膜分离材料设计与应用》', '膜分离材料设计与应用', title=True)
    assert not complete('官网只列《膜分离材料设计与应用》', '膜分离材料设计', title=True)
    assert not complete('官网只列《膜分离材料设计方法》', '膜分离材料设计', title=True)
    assert complete('官网只列《Membrane Design for Hydrogen》', 'Membrane Design for Hydrogen')
    assert not complete('官网只列《Membrane Design for Hydrogen》', 'Membrane Design')
    assert not complete('英文署名 Li Minghua', 'Li Ming')
    assert not complete('英文署名 Minghua Li', 'Hua Li')
    assert complete('英文署名 Li Ming。', 'Li Ming')
    assert complete('合成大学 张老师', '张老师')
    assert not complete('', 'Li Ming')
    assert not complete('官网只有《Membrane Design: A Review》', 'Membrane Design', title=True)
    assert complete('官网只有《Membrane Design: A Review》', 'Membrane Design: A Review', title=True)
    assert not complete('英文署名 Li Ming-Hua', 'Li Ming')
    assert not complete('英文署名 Li Ming–Hua', 'Li Ming')
    assert complete('英文署名 Li Ming-Hua', 'Li Ming-Hua')
    assert not complete('英文署名 Hua-Li Ming', 'Li Ming')
    assert complete('官网只列"膜分离材料设计与应用"', '膜分离材料设计与应用', title=True)
    assert not complete('官网只列"膜分离材料设计与应用"', '膜分离材料设计', title=True)
    assert not complete('官网只列"膜分离材料设计方法"', '膜分离材料设计', title=True)
    assert complete('官网只列"Membrane Design for Hydrogen"', 'Membrane Design for Hydrogen', title=True)
    assert not complete('官网只列"Membrane Design for Hydrogen"', 'Membrane Design', title=True)
    from baoyan.modules.mentor_matching.intents.collaboration import quote_spans
    text='署名 Laoshi Zhangwei。另一页提到 Laoshi Zhang。'
    # The full name must sit inside the quoted span, not elsewhere on the page.
    assert not complete(text,'Laoshi Zhang',within=quote_spans(text,'署名 Laoshi Zhang'))


def test_truncated_alias_and_title_quotes_are_not_used(network):
    client,_,item,_,job,_ = network
    text='合成大学 张老师，英文署名 Laoshi Zhangwei。代表论文 Synthetic membrane study for hydrogen。'
    class LongWeb(Web):
        async def read(self,url):self.reads.append(url);return dict(url=url,title='合成大学 张老师',text=text)
    class TruncatingModel(Model):
        async def __call__(self,settings,messages,**kwargs):
            self.calls.append(messages)
            if '抽取目标导师实际使用' in messages[0]['content']:
                # The model quotes a prefix of the longer name and title on the page.
                result=dict(aliases=[dict(name='Laoshi Zhang',evidence=dict(source_id='N1',quote='Laoshi Zhang'))],
                            publications=[dict(title=TITLE,evidence=dict(source_id='N1',quote=TITLE))])
                return response(json.dumps(result,ensure_ascii=False))
            return await super().__call__(settings,messages,**kwargs)
    index=Index()
    result=run(client,job,web=LongWeb(),model=TruncatingModel(),index=index)
    assert 'Laoshi Zhang' not in [params.get('search') for path,params in index.calls if path=='authors']
    assert all(params.get('search')!=TITLE for path,params in index.calls if path=='works')
    assert result['result']['identity'] is None


def test_inherited_paper_keeps_short_raw_signature_and_metadata_label(network,monkeypatch):
    client,_,item,_,job,_ = network
    class RawIndex(Index):
        async def __call__(self,path,params):
            data=await super().__call__(path,params)
            for w in data.get('results',[]):
                for a in w.get('authorships',[]):
                    if (a.get('author') or {}).get('id')==A:a['raw_author_name']='Li'
            return data
    run(client,job,index=RawIndex())
    created=client.post('/web-api/mentor-outreach/jobs',json={'intent_id':item['id'],'request_id':str(uuid4())},headers=HEADERS)
    assert created.status_code==202,created.text
    outreach=created.json();paper=outreach['papers'][0]
    assert paper['author_evidence']['quote']=='Li'
    text=client.get(f"/web-api/mentor-outreach/jobs/{outreach['id']}/sources/NET1",headers=HEADERS).json()['text']
    assert 'OpenAlex 索引作者署名：Li' in text and 'OpenAlex 作者档案显示名：Laoshi Zhang' in text
    assert any('Laoshi Zhang' in u for u in paper['unknowns'])
    saved=client.app.state.outreach.get(outreach['id']);saved['status']='succeeded';client.app.state.outreach.save(saved)
    from baoyan.modules.materials import service as materials
    from baoyan.modules.materials.schemas import Generated
    seen=[]
    async def draft(config,payload,evidence):
        seen.extend(evidence)
        return Generated(title='草稿',body='张老师您好。',evidence_ids=['M0','M'+paper['id']],missing_information=[]),{},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',draft)
    body={'request_id':str(uuid4()),'use_profile':False,'paper_ids':[paper['id']],'target_confirmed':True,'paper_author_confirmed':True}
    r=client.post(f"/web-api/mentor-outreach/jobs/{outreach['id']}/drafts",json=body,headers=HEADERS)
    assert r.status_code==200,r.text
    paper_evidence=next(e for e in seen if e.id=='M'+paper['id'])
    assert '索引元数据：Li' in paper_evidence.text and '原文：' not in paper_evidence.text


def test_network_after_identity_edit_drops_previous_homepage_and_sources(network):
    from test_mentor_intents import edit
    client,_,item,payload,job,_ = network
    run(client,job)
    current=client.get(f'{BASE}/{item["id"]}',headers=HEADERS).json()
    # The favourite still carries the previous teacher's homepage and sources.
    assert current['homepage'] and current['sources']
    # The web form pre-fills the previous homepage; only the name is changed.
    edited,_=edit(client,current,personal_info={**current['preferences']['personal_info'],'name':'另一位老师','homepage':current['homepage']})
    assert edited.status_code==200,edited.text
    body=dict(payload,request_id=str(uuid4()),expected_revision=edited.json()['revision'])
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network',json=body,headers=HEADERS)
    assert r.status_code==202,r.text
    stored=NetworkStore(client.app.state.intents).get(r.json()['id'])
    assert stored['target']['name']=='另一位老师' and stored['target']['homepage']==''
    assert stored['sources']==[]


def test_network_after_rename_drops_manual_homepage_saved_for_previous_identity(network):
    from test_mentor_intents import edit
    client,_,item,payload,job,_ = network
    run(client,job)
    current=client.get(f'{BASE}/{item["id"]}',headers=HEADERS).json()
    info=current['preferences']['personal_info']
    manual='https://synthetic.edu.cn/manual-homepage'
    saved,_=edit(client,current,personal_info={**info,'homepage':manual})
    assert saved.status_code==200,saved.text
    renamed,_=edit(client,saved.json(),personal_info={**info,'name':'另一位老师','homepage':manual})
    assert renamed.status_code==200,renamed.text
    body=dict(payload,request_id=str(uuid4()),expected_revision=renamed.json()['revision'])
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network',json=body,headers=HEADERS)
    assert r.status_code==202,r.text
    stored=NetworkStore(client.app.state.intents).get(r.json()['id'])
    assert stored['target']['name']=='另一位老师' and stored['target']['homepage']==''
    assert stored['sources']==[]


@pytest.mark.parametrize('variant', ['https://synthetic.edu.cn/manual-homepage#bio', 'https://synthetic.edu.cn/manual-homepage/'])
def test_network_after_rename_drops_same_page_homepage_saved_for_previous_identity(network, variant):
    from test_mentor_intents import edit
    client,_,item,payload,job,_ = network
    run(client,job)
    current=client.get(f'{BASE}/{item["id"]}',headers=HEADERS).json()
    info=current['preferences']['personal_info']
    manual='https://synthetic.edu.cn/manual-homepage'
    saved,_=edit(client,current,personal_info={**info,'homepage':manual})
    assert saved.status_code==200,saved.text
    renamed,_=edit(client,saved.json(),personal_info={**info,'name':'另一位老师','homepage':variant})
    assert renamed.status_code==200,renamed.text
    body=dict(payload,request_id=str(uuid4()),expected_revision=renamed.json()['revision'])
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network',json=body,headers=HEADERS)
    assert r.status_code==202,r.text
    stored=NetworkStore(client.app.state.intents).get(r.json()['id'])
    assert stored['target']['name']=='另一位老师' and stored['target']['homepage']==''
    assert stored['sources']==[]


def test_enriched_inherited_paper_labels_each_quote_by_its_source(network,monkeypatch):
    client,_,item,_,job,_ = network
    run(client,job)
    created=client.post('/web-api/mentor-outreach/jobs',json={'intent_id':item['id'],'request_id':str(uuid4())},headers=HEADERS)
    assert created.status_code==202,created.text
    outreach=created.json()
    saved=client.app.state.outreach.get(outreach['id'])
    # A later read found the abstract on another page: the merged paper mixes NET and web quotes.
    text='Synthetic membrane study. Abstract: we compare hydrogen separation membranes.'
    saved['sources'].append(dict(id='W9',url='https://synthetic.edu.cn/paper',title=TITLE,text=text,
        fetched_at='2026-12-17T00:00:00Z',sha256='b'*64,text_truncated=False))
    paper=saved['papers'][0]
    paper.update(content_level='abstract',content_evidence=[dict(source_id='W9',quote='we compare hydrogen separation membranes')])
    saved['status']='succeeded';client.app.state.outreach.save(saved)
    from baoyan.modules.materials import service as materials
    from baoyan.modules.materials.schemas import Generated
    seen=[]
    async def draft(config,payload,evidence):
        seen.extend(evidence)
        return Generated(title='草稿',body='张老师您好。',evidence_ids=['M0','M'+paper['id']],missing_information=[]),{},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',draft)
    body={'request_id':str(uuid4()),'use_profile':False,'paper_ids':[paper['id']],'target_confirmed':True,'paper_author_confirmed':True}
    r=client.post(f"/web-api/mentor-outreach/jobs/{outreach['id']}/drafts",json=body,headers=HEADERS)
    assert r.status_code==200,r.text
    evidence=next(e for e in seen if e.id=='M'+paper['id']).text
    assert '索引元数据：Laoshi Zhang' in evidence and '原文：Laoshi Zhang' not in evidence
    assert '原文：we compare hydrogen separation membranes' in evidence


def test_evidence_matching_handles_bibliography_prose_and_punctuation():
    from baoyan.modules.mentor_matching.intents.collaboration import complete, mentions
    quote = 'A. Li, Laoshi Zhang*, B. Xu. Synthetic membrane study. Example Journal, 2024.'
    assert mentions(quote, 'Laoshi Zhang')
    assert mentions(quote, 'Synthetic membrane study', title=True)
    assert complete(quote, 'Laoshi Zhang')
    assert complete(quote, 'Synthetic membrane study', title=True)
    assert complete('Laoshi Zhang is a professor at Synthetic University.', 'Laoshi Zhang')
    assert complete('英文署名：\nLaoshi Zhang，\n代表论文', 'Laoshi Zhang')
    assert not complete('Laoshi Zhangwei', 'Laoshi Zhang')
    assert not complete('Li Ming-Hua', 'Li Ming')
    assert not complete('Synthetic membrane study for hydrogen', 'Synthetic membrane study', title=True)
    assert not complete('A Synthetic membrane study', 'Synthetic membrane study', title=True)
    assert not complete('膜分离材料设计与应用', '膜分离材料设计', title=True)
    assert not complete('膜分离材料设计方法', '膜分离材料设计', title=True)


def test_graph_dedupes_mixed_doi_and_handles_null_institutions():
    first = work('W1', '10.1234/test')
    first['authorships'][0]['institutions'] = None
    duplicate = deepcopy(first)
    duplicate['doi'] = None
    papers, nodes = service.graph([first, duplicate], A, 25)
    assert len(papers) == 1 and len(nodes) == 2


def test_identity_pending_exposes_candidates_without_counts(network):
    client, _, _, _, job, _ = network
    result = run(client, job, model=Model(approved=False))
    assert result['result']['outcome'] == 'identity_conflict'
    assert result['result']['identity_reason'] == 'review_rejected'
    assert result['result']['identity_candidates'][0]['id'] == A
    assert result['result']['sampled_works'] == 0


def test_user_confirmation_continues_with_fresh_review(network):
    client, _, item, _, job, _ = network
    first = run(client, job, model=Model(approved=False))
    assert first['result']['outcome'] == 'identity_conflict'
    r = client.post(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/confirm',
                    json={'decision': 'confirm', 'author_id': A}, headers=HEADERS)
    assert r.status_code == 200, r.text
    assert r.json()['result']['user_decision'] == 'confirmed'
    final = run(client, job, model=Model(approved=True))
    assert final['result']['identity']['author_id'] == A
    assert final['result']['user_decision'] == 'confirmed'


def test_exhausted_metadata_attempts_are_not_resumable(network):
    client, _, _, _, job, _ = network
    store = NetworkStore(client.app.state.intents)
    current = store.get(job['id'])
    current.update(status='failed', stage='stopped', error='NETWORK_METADATA_LIMIT')
    current['_state']['metadata'] = {'works?search=x': {'attempts': 2}}
    with store.intents.db() as db:
        db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',
                   ('failed', json.dumps(current, ensure_ascii=False), job['id']))
    assert not store.public(store.get(job['id'])).can_resume

def test_invalid_auxiliary_evidence_is_ignored_with_a_warning(network):
    client,_,_,_,job,_=network
    class AuxModel(Model):
        async def __call__(self,settings,messages,**kwargs):
            self.calls.append(messages)
            if '抽取目标导师实际使用' in messages[0]['content']:
                result=dict(aliases=[dict(name='Laoshi Zhang',evidence=dict(source_id='N1',quote='Laoshi Zhang'))])
            elif '独立复核作者绑定' in messages[0]['content']:
                result=dict(approved=True,reason='已核对')
            else:
                result=dict(author_id=A,evidence=[dict(source_id='N1',quote='合成大学 张老师'),
                                                  dict(source_id='N1',quote='编造身份依据')],
                            paper_matches=[dict(work_id='https://openalex.org/W1',evidence=dict(source_id='N1',quote=TITLE))],reason='同一人')
            return response(json.dumps(result,ensure_ascii=False))
    result=run(client,job,model=AuxModel())
    assert result['result']['identity']['author_id']==A
    assert any('已忽略' in warning for warning in result['result']['warnings'])


def test_truncated_official_source_is_reported_as_incomplete(network):
    client,_,_,_,job,_=network
    class TruncatedWeb(Web):
        async def read(self,url):self.reads.append(url);return dict(url=url,title='合成大学 张老师',text=TEXT,text_truncated=True)
    class EmptyIndex(Index):
        async def __call__(self,path,params):
            self.calls.append((path,params))
            if path=='institutions':return dict(results=[dict(id='I1',homepage_url='https://synthetic.edu.cn')])
            return dict(results=[])
    result=run(client,job,web=TruncatedWeb(),index=EmptyIndex())
    assert result['result']['outcome']=='source_incomplete'
    assert result['result']['identity'] is None
    assert any('截断' in warning for warning in result['result']['warnings'])


def test_rejecting_candidates_records_the_decision_without_counting(network):
    client,_,item,_,job,_=network
    first=run(client,job,model=Model(approved=False))
    assert first['result']['outcome']=='identity_conflict'
    r=client.post(f'{BASE}/{item["id"]}/collaboration-network/{job["id"]}/confirm',
                  json={'decision':'reject'},headers=HEADERS)
    assert r.status_code==200,r.text
    result=r.json()
    assert result['result']['user_decision']=='rejected'
    assert result['result']['outcome']=='identity_unconfirmed'
    assert result['result']['identity'] is None
