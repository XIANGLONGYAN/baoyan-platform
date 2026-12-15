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
    web=Web();model=Model();index=Index();index.fail_once=True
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
    assert papers[0]['article_url']=='https://doi.org/10.1234/test'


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
