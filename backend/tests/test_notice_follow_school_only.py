"""Message-source follows accept school-only scope without changing global Criteria."""
from datetime import datetime,timezone
import pytest
from fastapi import FastAPI,Header
from fastapi.testclient import TestClient
from baoyan.modules.official_notices import following as f,service
from baoyan.modules.official_notices.store import NoticeStore

@pytest.fixture
def context(tmp_path):
    store=NoticeStore(tmp_path/'notices.db');store.init()
    app=FastAPI();app.include_router(f.create_router(store,lambda user=Header(...):user,lambda _:None))
    return TestClient(app),store

def put(client,targets,revision=0,owner='alice'):
    return client.put('/following',headers={'user':owner},json={
        'expected_revision':revision,'enabled':True,'entry_year':2027,'targets':targets})

@pytest.mark.parametrize('department',[None,'','   ',' 合成学院 '])
def test_single_school_optional_department_and_scoped_queries(context,department):
    client,store=context
    target={'school':' 合成大学 '}
    if department is not None:target['department']=department
    response=put(client,[target]);assert response.status_code==200,response.text
    saved=response.json()['targets'][0]
    expected=(department or '').strip()
    assert saved['school']=='合成大学' and saved['department']==expected
    state,identifier=f.start(store,'alice',instant=datetime(2030,1,1,tzinfo=timezone.utc))
    job=store.get(identifier)
    assert job['request']['criteria']['schools']==['合成大学']
    assert job['request']['criteria']['topic']==('合成学院 ' if expected else '')+'推免 夏令营 招生通知'
    assert job['_follow']['school']=='合成大学' and job['_follow']['department']==expected
    assert all('合成大学' in q and 'None' not in q and 'undefined' not in q for q in service.queries(job['request']['criteria']))
    assert f.read(store,'bob')['targets']==[]

@pytest.mark.parametrize('targets',[
    [],[{'school':''}],[{'school':'   '}],[{'school':'x'*81}],
    [{'school':'合成大学','department':None}],
    [{'school':'合成大学','source_url':'https://example.com/private'}],
    [{'school':'合成大学','source_url':'https://127.0.0.1/'}],
    [{'school':'合成大学'},{'school':' 合成大学 ','department':' '}],
    [{'school':f'学校{i}'} for i in range(8)],
])
def test_required_school_limits_duplicates_and_source_url_remain_enforced(context,targets):
    client,store=context
    assert put(client,targets).status_code==422
    assert f.read(store,'alice')['targets']==[]

@pytest.mark.parametrize('count',[3,7])
def test_existing_multi_targets_save_refresh_identity_owner_and_revision(context,count):
    client,store=context
    targets=[{'school':f'学校{i}','department':f'学院{i}','source_url':f'https://school{i}.edu.cn/notices'} for i in range(count)]
    first=put(client,targets);assert first.status_code==200
    old=first.json()['targets']
    again=put(client,targets,revision=1);assert again.status_code==200
    assert [t['id'] for t in again.json()['targets']]==[t['id'] for t in old]
    assert put(client,targets,revision=1).status_code==409
    assert put(client,[{'school':'另一大学'}],owner='bob').status_code==200
    assert len(f.read(store,'alice')['targets'])==count
    state,identifier=f.start(store,'alice',instant=datetime(2030,1,1,tzinfo=timezone.utc))
    job=store.get(identifier)
    assert job['_owner']=='alice' and job['request']['criteria']['source_urls']==['https://school0.edu.cn/notices']
    assert job['request']['criteria']['schools']==['学校0'] and job['_follow']['department']=='学院0'

@pytest.mark.parametrize('selected,department,cached_owner,expected_calls,attached',[
    ('另一大学','','alice',1,False),
    ('另一大学','合成院系','alice',1,False),
    ('合成大学','','alice',0,True),
    ('合成大学','合成院系','alice',0,True),
    ('合成大学','','bob',1,True),
])
def test_cache_respects_selected_school_same_department_and_owner(context,monkeypatch,selected,department,cached_owner,expected_calls,attached):
    from test_official_notices import source,data,TEXT
    from baoyan.modules.official_notices.schemas import PageExtraction
    client,store=context
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    page=source(TEXT+'\n合成院系')
    cached,_=store.upsert(cached_owner,page,data(),[],None,[])
    response=put(client,[{'school':selected,'department':department,'source_url':page['url']}])
    assert response.status_code==200,response.text
    _,identifier=f.start(store,'alice',instant=datetime(2030,1,1,tzinfo=timezone.utc))
    calls=[]
    class Web:
        async def search(self,query):return []
        async def read(self,url):return page
    async def model(*args):
        calls.append(True)
        return PageExtraction(notice=data(),follow_refs=[]),{'total_tokens':1},'synthetic'
    service.execute(identifier,store,engine=lambda job,db:service.run(job,db,web=Web(),model=model))
    result=store.get(identifier)
    assert len(calls)==expected_calls
    assert bool(result['notice_ids'])==attached
    if not attached:
        assert 'TARGET_SCHOOL_MISMATCH' in result['warnings']
        assert not any(t['step']=='unchanged' for t in result['trace'])
    elif cached_owner=='alice':
        assert result['notice_ids']==[cached['id']]
        assert any(t['step']=='unchanged' for t in result['trace'])
    else:
        assert cached['id'] not in result['notice_ids']
    other_owner = 'bob' if cached_owner=='alice' else 'alice'
    assert store.notice(other_owner,cached['id']) is None

def test_existing_multi_targets_can_shrink_to_one_school(context):
    client,store=context
    first=put(client,[{'school':f'学校{i}','department':f'学院{i}'} for i in range(3)])
    assert first.status_code==200
    reduced=put(client,[{'school':'合成大学'}],revision=1)
    assert reduced.status_code==200 and len(reduced.json()['targets'])==1
    assert reduced.json()['targets'][0]['department']==''
    assert reduced.json()['revision']==2
