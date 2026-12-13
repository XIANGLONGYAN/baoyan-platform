"""New model-led workflow: unknown sites, opaque URLs, link pagination and recovery."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from test_mentor_discovery import response, call
from baoyan.modules.mentor_matching.discovery import DiscoveryStore, DiscoveryRequest, public_job
from baoyan.modules.mentor_matching import discovery_engine as engine

ROOT='https://unseen.edu.cn'


def start(tmp_path):
    store=DiscoveryStore(tmp_path/'research.sqlite3');store.init()
    job,_=store.create('owner',DiscoveryRequest(request_id=uuid4(),question='未知大学材料学院半导体方向教师',max_pages=4,max_searches=3),None)
    assert job['_state']['research_version']==2
    return store,job


def snapshot(url,title,text):
    return dict(url=url,title=title,text=text,sha256='a'*64,fetched_at='2026-12-13T00:00:00Z',text_truncated=False)


def finding():
    return dict(name='Alexandria Longlastname',school='未知大学',department='材料学院',
                identity_evidence=[dict(source_id='S2',quote='现任未知大学材料学院教授')],
                research_evidence=[dict(source_id='S3',quote='研究高纯半导体材料制备')],
                homepage_ref='r97',fit_reason='官网研究方向契合',preparation='阅读近期论文',
                profile_fact_ids=[],email=None,unknowns=[])


@pytest.mark.parametrize('approve',[True,False])
def test_unknown_url_and_name_and_cross_source_evidence_reach_model_audit(tmp_path,monkeypatch,approve):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);calls=[];reads=[]
    landing='\n'.join('[导航%d](/menu/%d)'%(i,i) for i in range(95))+'\n[Alexandria Longlastname](/?opaque=xyz)'
    async def search(query):
        return [dict(url=ROOT+'/entry',title='站点入口')]
    async def read(url):
        reads.append(url)
        if url==ROOT+'/entry':return snapshot(url,'站点入口',landing)
        if url==ROOT+'/?opaque=xyz':return snapshot(url,'资料', '现任未知大学材料学院教授。姓名 Alexandria Longlastname。 [研究](/odd~path?item=42)')
        return snapshot(url,'项目资料','Alexandria Longlastname研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            n=len(calls);calls.append(messages)
            actions=[('search_web',dict(query='未知大学 材料学院 半导体')),
                     ('read_page',dict(ref='r1')),('list_links',dict(source_id='S1',offset=80)),
                     ('read_page',dict(ref='r97')),('read_page',dict(ref='r98')),
                     ('finish_research',dict(task='topic',complete=True,reason='已核实相关个人页与研究资料。另有未审核的假候选不应公开。'))]
            name,args=actions[n] if n<len(actions) else ('finish_research',dict(task='topic',complete=False,reason='剩余来源仍无法核实。'))
            if n==3:
                payload=json.loads(messages[-2]['content'])
                assert payload['links'][-1]['label']=='Alexandria Longlastname' and payload['next_offset'] is None
            return response(tools=[call(name,args,identifier='tool'+str(n))])
        if '独立终审' in messages[0]['content']:
            payload=json.loads(messages[1]['content'])
            assert payload['items'][0]['research_evidence'][0]['url']==ROOT+'/odd~path?item=42'
            return response(json.dumps({'approved':['C0'] if approve else []}))
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[finding()])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['error'] is None
    assert len(final['result']['candidates'])==int(approve)
    assert '假候选' not in final['result']['summary']
    if approve:
        c=public_job(final).result.candidates[0]
        assert c.official_profile==ROOT+'/?opaque=xyz' and c.department=='材料学院'
    assert reads==[ROOT+'/entry',ROOT+'/?opaque=xyz',ROOT+'/odd~path?item=42']
    assert store.get(job['id'],'another-owner') is None


def test_tool_failure_resume_preserves_completed_search_and_evidence(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    from baoyan.web_sources import WebError
    store,job=start(tmp_path);count={'search':0,'model':0,'read':0}
    async def search(query):count['search']+=1;return [dict(url=ROOT+'/random',title='个人')]
    async def read(url):
        count['read']+=1
        if count['read']==1:raise WebError('WEB_UNAVAILABLE')
        return snapshot(url,'个人','现任未知大学材料学院教授，研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            count['model']+=1
            actions=[('search_web',dict(query='未知大学 材料学院')),
                     ('read_page',dict(ref='r1')),
                     ('finish_research',dict(task='topic',complete=True,reason='完成本轮核查'))]
            name,args=actions[count['model']-1];return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r1'
        for key in ('identity_evidence','research_evidence'):
            row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    run=lambda:engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    run();assert store.get(job['id'])['error']=='WEB_UNAVAILABLE'
    store.action('owner',job['id'],resume=True);run()
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert count['search']==1 and final['result']['usage']['fetch_requests']==1 and count['read']==2


def test_unseen_reference_and_forged_quote_cannot_publish(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);step=[];reads=[]
    async def search(query):return [dict(url=ROOT+'/page',title='个人页')]
    async def read(url):reads.append(url);return snapshot(url,'个人页','现任未知大学材料学院教授。')
    async def model(settings,messages,*,tools=None):
        if tools:
            actions=[('read_page',dict(ref='invented')),('search_web',dict(query='未知大学')),
                     ('read_page',dict(ref='r1')),('finish_research',dict(task='topic',complete=True,reason='本轮结束'))]
            name,args=actions[len(step)] if len(step)<len(actions) else ('finish_research',dict(task='topic',complete=False,reason='未找到可靠证据'))
            step.append(name);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:pytest.fail('Fabricated citations must be removed before audit')
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[finding()])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='partial' and not final['result']['candidates']
    assert reads==[ROOT+'/page'] and 'UNKNOWN_PAGE_REFERENCE' in final['result']['warnings']


def test_roster_uses_audited_directory_links_without_personal_path_rules(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);job['request']['question']='未知大学材料学院师资名单';store.save(job)
    actions=iter([('plan_research',dict(task='roster',reason='遍历师资目录并核查教师条目')),
                  ('search_web',dict(query='未知大学 材料学院 师资')),
                  ('read_page',dict(ref='r1')),
                  ('finish_research',dict(task='roster',complete=True,reason='目录及分类核对完成'))])
    async def search(query):return [dict(url=ROOT+'/entry',title='师资')]
    async def read(url):return snapshot(url,'师资','未知大学材料学院现任教授 Alexandria Longlastname [个人](/faculty/index.htm)')
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row.update(homepage_ref='r2',research_evidence=[])
        row['identity_evidence']=[dict(source_id='S1',quote='未知大学材料学院现任教授 Alexandria Longlastname')]
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    public=public_job(final)
    assert public.result.college.faculty[0].url==ROOT+'/faculty/index.htm'
    assert not public.result.candidates


def test_model_verified_homepage_is_not_vetoed_by_list_or_index_path():
    from baoyan.modules.mentor_matching.provenance import personal_homepage
    assert personal_homepage({'name':'长名字教师','official_profile':ROOT+'/faculty/index.htm'},[])==ROOT+'/faculty/index.htm'


def test_partial_task_can_expand_budget_without_college_regex(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    job['request']['question']='请帮我找从事膜分离的研究人员'
    job['status']='partial';job['_state']['research']={'stop':{'complete':False},'finished':True}
    store.save(job)
    resumed=store.action('owner',job['id'],resume=True,max_pages=8)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==8


def test_embedded_link_requires_a_literal_url_not_a_word_in_prose(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);reads=[];payloads=[]
    actions=iter([('search_web',dict(query='未知大学')),
                  ('read_page',dict(ref='r1')),
                  ('register_link',dict(source_id='S1',target='invented')),
                  ('register_link',dict(source_id='S1',target='/opaque?id=99')),
                  ('read_page',dict(ref='r2')),
                  ('finish_research',dict(task='topic',complete=True,reason='已核实'))])
    async def search(query):return [dict(url=ROOT+'/entry',title='师资')]
    async def read(url):
        reads.append(url)
        return snapshot(url,'资料', 'invented是正文中的普通单词。数据：{"url":"/opaque?id=99"}' if url.endswith('/entry') else '现任未知大学材料学院教授，研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            payloads.extend(json.loads(m['content']) for m in messages if m['role']=='tool')
            name,args=next(actions);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r2'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S2'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert reads==[ROOT+'/entry',ROOT+'/opaque?id=99']
    assert any(p.get('error')=='UNKNOWN_PAGE_REFERENCE' for p in payloads)


def test_long_roster_is_recorded_in_batches_and_never_published_before_audit(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);job['request']['question']='未知大学材料学院师资名单';store.save(job)
    text='\n'.join('未知大学材料学院现任教授 Teacher%d [主页](/strange/%d)'%(i,i) for i in range(9))
    rows=[]
    for i in range(9):
        row=finding();row.update(name='Teacher%d'%i,homepage_ref='r'+str(i+2),research_evidence=[])
        row['identity_evidence']=[dict(source_id='S1',quote='未知大学材料学院现任教授 Teacher%d'%i)];rows.append(row)
    actions=iter([('search_web',dict(query='未知大学材料学院师资')),
                  ('read_page',dict(ref='r1')),
                  ('record_findings',dict(summary='',clarifications=[],candidates=rows[:6])),
                  ('record_findings',dict(summary='',clarifications=[],candidates=rows[6:])),
                  ('finish_research',dict(task='roster',complete=True,reason='全部9条师资记录已核查'))])
    async def search(query):return [dict(url=ROOT+'/entry',title='名单')]
    async def read(url):return snapshot(url,'名单',text)
    async def model(settings,messages,*,tools=None):
        assert not store.get(job['id'])['result']['candidates']
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items]}))
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert len(public_job(final).result.college.faculty)==9
    assert final['result']['usage']['audit_requests']==2


def test_legacy_resume_upgrades_engine_without_losing_source_snapshots(tmp_path):
    store,job=start(tmp_path)
    job['_state']={'audit_version':1,'phase':'research','old_progress':'preserve'}
    job['status']='interrupted'
    original=snapshot(ROOT+'/old','旧资料','未知大学教师原文记录')
    job['result']['sources']=[dict(id='S1',**original)]
    store.save(job)
    assert store.action('another-owner',job['id'],resume=True) is None
    resumed=store.action('owner',job['id'],resume=True)
    assert resumed['_state']['research_version']==2
    assert resumed['_state']['legacy_checkpoint']['old_progress']=='preserve'
    assert resumed['result']['sources'][0]['text']==original['text']
    assert resumed['_state']['legacy_result']['sources'][0]['text']==original['text']


def test_same_name_same_school_with_distinct_homepages_is_not_silently_merged(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    actions=iter([('search_web',dict(query='未知大学 材料学院')),
                  ('read_page',dict(ref='r1')),
                  ('read_page',dict(ref='r2')),
                  ('finish_research',dict(task='topic',complete=True,reason='分别核实两位同名教师'))])
    async def search(query):return [dict(url=ROOT+'/one',title='个人资料'),dict(url=ROOT+'/two',title='个人资料')]
    async def read(url):return snapshot(url,'资料','现任未知大学材料学院教授，研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0","C1"]}')
        rows=[]
        for i in range(2):
            row=finding();row['homepage_ref']='r'+str(i+1)
            for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S'+str(i+1)
            rows.append(row)
        return response(json.dumps(dict(summary='',clarifications=[],candidates=rows)))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert len(final['result']['candidates'])==2


def test_read_redirect_registers_the_actual_personal_page_reference(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    actions=iter([('search_web',dict(query='未知大学')),
                  ('read_page',dict(ref='r1')),
                  ('finish_research',dict(task='topic',complete=True,reason='核对跳转后的个人页'))])
    async def search(query):return [dict(url=ROOT+'/alias',title='个人页')]
    async def read(url):return snapshot(ROOT+'/canonical?who=1','资料','现任未知大学材料学院教授，研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r2'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert public_job(final).result.candidates[0].official_profile==ROOT+'/canonical?who=1'
