"""New model-led workflow: unknown sites, opaque URLs, link pagination and recovery."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from test_mentor_discovery import response, call
from test_web import HEADERS, web
from baoyan.modules.mentor_matching.discovery import DiscoveryStore, DiscoveryRequest, public_job
from baoyan.modules.mentor_matching import discovery_engine as engine

ROOT='https://unseen.edu.cn'


@pytest.mark.parametrize('outcome',['timeout','reject','empty_second'])
def test_checkpoint_before_supplement_is_readable_even_on_failure(tmp_path,monkeypatch,outcome):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    job['request'].update(max_searches=15,max_pages=30)
    store.save(job)
    queries=[]
    async def search(query):
        queries.append(query)
        if len(queries)==2:
            saved=public_job(store.get(job['id'])).result
            if outcome=='reject':
                assert not saved.candidates and saved.notes[0].quote=='研究高纯半导体材料制备'
            else:
                assert saved.summary=='已复核材料制备方向' and len(saved.candidates)==1
            if outcome!='empty_second':
                raise TimeoutError()
        return [dict(url=ROOT+f'/page{i}',title=f'教师资料{i}') for i in range(3)]
    async def read(url):
        return snapshot(url,'教师资料','现任未知大学材料学院教授。研究高纯半导体材料制备。')
    finish=('finish_research',dict(task='topic',complete=True,reason='有研究证据'))
    actions=iter([('plan_research',dict(task='topic',reason='研究方向')),
                  ('search_web',dict(query='半导体')),('read_page',dict(ref='r1')),
                  ('read_page',dict(ref='r2')),('read_page',dict(ref='r3')),finish,
                  ('search_web',dict(query='设备')),finish,finish])
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions)
            return response(tools=[call(name,args)])
        system=messages[0]['content']
        if '阶段报告审核员' in system:
            return response('{"notes":[{"source_id":"S1","quote":"研究高纯半导体材料制备"},{"source_id":"S2","quote":"伪造引文"}]}')
        if '独立查漏' in system:return response('{"gaps":["器件"]}')
        if '最终比较说明编写者' in system:return response('{"summary":"已复核材料制备方向","clarifications":[]}')
        if '独立终审' in system or '最终结果复核者' in system:
            return response('{"approved":[]}' if outcome=='reject' or len(queries)>1 else '{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r1'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    saved=public_job(store.get(job['id']))
    assert len(queries)==2 and not any(n.quote=='伪造引文' for n in saved.result.notes)
    if outcome=='reject':
        assert saved.status=='interrupted' and saved.result.notes and not saved.result.candidates
    else:
        assert saved.status=='partial' and len(saved.result.candidates)==1
        assert saved.result.summary=='已复核材料制备方向'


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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row.update(homepage_ref='r2',research_evidence=[])
        row['identity_evidence']=[dict(source_id='S1',quote='未知大学材料学院现任教授 Alexandria Longlastname')]
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    public=public_job(final)
    assert public.result.college.faculty[0].url==ROOT+'/faculty/index.htm'
    assert not public.result.candidates
    # The audited personal page is unread, so it still counts even though its path ends in index.
    assert public.result.college.remaining_pages==1
    assert final['result']['college']['minimum_page_limit']==final['result']['usage']['fetch_requests']+1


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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
        if '独立终审' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items]}))
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert len(public_job(final).result.college.faculty)==9
    assert final['result']['usage']['audit_requests']==3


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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[],'recommended_order':[1,0]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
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
    assert public_job(final).result.recommended_order==[1,0]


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
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已根据已读官网整理候选，需确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items],'summary':'已根据已读官网整理候选。','clarifications':[]}))
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r2'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    assert public_job(final).result.candidates[0].official_profile==ROOT+'/canonical?who=1'


def test_verbatim_skill_snapshots_and_reference_boundary():
    import hashlib
    from baoyan.modules.mentor_matching import skill_context
    bundle=skill_context.snapshot()
    assert set(bundle)=={'deeptutor','baoyan-program-research'}
    for name,value in bundle.items():
        assert value['sha256']==hashlib.sha256((skill_context.ROOT/name/'SKILL.md').read_bytes()).hexdigest()
        assert value['text'] in skill_context.prompt(bundle)
    assert 'Source Priority' in skill_context.reference(bundle,'baoyan-program-research','references/search_strategy.md')
    with pytest.raises(ValueError):skill_context.reference(bundle,'deeptutor','../../../../discovery.py')
    with pytest.raises(ValueError):skill_context.reference(bundle,'deeptutor','scripts/generate_report.py')


@pytest.mark.parametrize('outcome',['approved','rejected','invalid_fact'])
@pytest.mark.parametrize('with_profile',[False,True])
def test_skills_loaded_and_final_model_checks_profile_connection(tmp_path,monkeypatch,with_profile,outcome):
    approved=outcome!='rejected'
    from test_mentor_discovery import setup_job
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=setup_job(tmp_path) if with_profile else start(tmp_path)
    # setup_job is outside the v1 compatibility fixture in this module.
    job['request']['question']='未知大学材料学院研究半导体的老师'
    if with_profile:
        job['_profile']['student_profile']['interests']['accepted_topics']=['半导体材料']
    store.save(job);stage=[];queries=[];fact_id=[]
    async def search(query):queries.append(query);return [dict(url=ROOT+'/teacher',title='教师')]
    async def read(url):return snapshot(url,'教师','现任未知大学材料学院教授，研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        system=messages[0]['content']
        all_context=' '.join(m.get('content') or '' for m in messages)
        assert '# Baoyan Program Research' in all_context and '# DeepTutor' in all_context
        if tools or '最终比较说明编写者' in system or '最终结果复核者' in system:
            assert '删除防御性语言' in system and '保留关键限制和不确定性' in system
        if tools:
            data=json.loads(messages[1]['content']);facts=data.get('profile_facts',[])
            assert bool(facts)==with_profile
            if with_profile:
                assert all(f['field_path'].startswith(('student_profile.interests.','student_profile.methods.','student_profile.location.','student_profile.constraints.')) for f in facts)
                fact_id[:]=[next(f['id'] for f in facts if f['text']=='半导体材料')]
            draft=finding();draft['homepage_ref']='r1';draft['fit_reason']='临时公开兴趣，尚未结合完整画像';draft['profile_fact_ids']=fact_id[:]
            for key in ('identity_evidence','research_evidence'):draft[key][0]['source_id']='S1'
            actions=[('search_web',dict(query='未知大学 材料学院 半导体')),
                     ('read_page',dict(ref='r1')),
                     ('record_findings',dict(summary='',clarifications=[],candidates=[draft])),
                     ('finish_research',dict(task='topic',complete=True,reason='本轮核查完成'))]
            name,args=actions[len(stage)];stage.append(name);return response(tools=[call(name,args)])
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in system:
            data=json.loads(messages[1]['content'])
            assert len(data['approved_candidates'])==1
            assert data['approved_candidates'][0]['fit_reason'].startswith('终审修订：')
            return response(json.dumps({'summary':'材料制备方向可与所选兴趣连接，需进一步确认具体课题。','clarifications':[]}))
        if '最终结果复核者' in system:
            data=json.loads(messages[1]['content'])
            assert bool(data['profile_facts'])==with_profile
            assert data['candidate_explanations'][0]['profile_fact_ids']==fact_id
            return response(json.dumps({'approved':['C0'] if approved else [],'explanations':[{'id':'C0','fit_reason':'终审修订：具体材料制备方向可对接研究目标。','preparation':'核实课题所需方法。','profile_fact_ids':['P999'] if outcome=='invalid_fact' else fact_id}] if approved else [],'summary':'材料制备方向可与所选兴趣连接，需进一步确认具体课题。','clarifications':['确认今年分配的具体研究课题。']}))
        if '独立终审' in system:
            data=json.loads(messages[1]['content']);assert bool(data['goal']['profile_facts'])==with_profile
            return response('{"approved":["C0"]}')
        extracted_input=json.loads(messages[1]['content'])
        assert extracted_input['draft_candidates'][0]['fit_reason']=='临时公开兴趣，尚未结合完整画像'
        assert bool(extracted_input['profile_facts'])==with_profile
        row=finding();row['homepage_ref']='r1';row['profile_fact_ids']=fact_id[:]
        row['fit_reason']='官网研究高纯半导体材料制备，对应本人半导体材料兴趣；当前方法经验需进一步确认。' if with_profile else '官网研究高纯半导体材料制备，属于所问半导体材料路线。'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id'])
    if outcome=='invalid_fact':
        assert final['status']=='failed' and final['error']=='DISCOVERY_AUDIT_INVALID'
        assert final['result']['candidates']==[]
        return
    assert final['status']==('succeeded' if approved else 'partial'),(final['error'],stage)
    if not approved:
        assert final['result']['candidates']==[]
        assert '材料制备方向可与所选兴趣连接' not in final['result']['summary']
        return
    assert final['result']['candidates'][0]['profile_fact_ids']==fact_id
    assert final['result']['candidates'][0]['fit_reason'].startswith('终审修订：')
    assert len(final['result']['profile_facts'])>0 if with_profile else final['result']['profile_facts']==[]
    assert '具体课题' in final['result']['summary']


@pytest.mark.parametrize('failure',['long_quote','short_quote','missing_quote','invalid_json','truncated','repeated_invalid','dropped_candidates','final_report_shape','cancelled'])
def test_report_format_repairs_use_saved_evidence_without_fetching_again(tmp_path,monkeypatch,failure):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);actions=iter([
        ('search_web',{'query':'未知大学材料学院'}),('read_page',{'ref':'r1'}),
        ('finish_research',{'task':'topic','complete':True,'reason':'已核实研究原文'})])
    searches=[];reads=[];extractions=[];reports=[]
    long_quote='研究高纯半导体材料制备。'+'半导体研究材料。'*35
    async def search(query):searches.append(query);return [{'url':ROOT+'/teacher','title':'教师'}]
    async def read(url):
        reads.append(url);return snapshot(url,'教师','现任未知大学材料学院教授。'+long_quote)
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        system=messages[0]['content']
        if '独立查漏' in messages[0]['content']:return response('{"gaps":[]}')
        if '最终比较说明编写者' in system:
            reports.append(messages)
            if failure=='final_report_shape' and len(reports)==1:
                return response(json.dumps({'summary':'字'*2501,'clarifications':[],'candidates':[finding()]}))
            return response('{"summary":"已核对材料制备方向。","clarifications":[]}')
        if '最终结果复核者' in system:return response('{"approved":["C0"],"explanations":[]}')
        if '独立终审' in system:return response('{"approved":["C0"]}')
        extractions.append(messages)
        row=finding();row['homepage_ref']='r1'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        invalid=failure!='final_report_shape' and (len(extractions)==1 or failure=='repeated_invalid')
        if not invalid and failure!='final_report_shape':
            correction=json.loads(messages[-1]['content'])
            assert correction['issues']
            assert '不能改写或拼接' in correction['instruction']
        if not invalid and failure=='dropped_candidates':return response('{"summary":"","clarifications":[],"candidates":[]}')
        if invalid and failure=='invalid_json':return response('{"candidates":')
        if invalid and failure=='truncated':
            r=response('{"candidates":');r.choices[0].finish_reason='length';return r
        if invalid:row['research_evidence'][0]['quote']={'long_quote':long_quote,'short_quote':'半导体'}.get(failure)
        if invalid and failure=='cancelled':store.action('owner',job['id'])
        return response(json.dumps({'summary':'','clarifications':[],'candidates':[row]}))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);state=final['_state']['research']
    assert len(searches)==len(reads)==1
    assert final['result']['usage']['search_requests']==final['result']['usage']['fetch_requests']==1
    if failure in ('long_quote','short_quote'):
        assert final['status']=='succeeded' and len(extractions)==1
        assert not state.get('format_failures') and not state.get('format_repairs')
        assert public_job(final).result.candidates[0].research_evidence[0].quote==(long_quote if failure=='long_quote' else '半导体')
        return
    assert state['format_failures'][0]['step']==('final_report' if failure=='final_report_shape' else 'extract:0')
    assert len(final['result']['sources'])==1
    assert '_state' not in public_job(final).model_dump()
    if failure=='cancelled':
        assert final['status']=='cancelled' and len(extractions)==1
    elif failure in ('repeated_invalid','dropped_candidates'):
        assert final['status']=='failed' and final['error']=='MODEL_SCHEMA_INVALID'
        assert final['result']['candidates']==[] and len(extractions)==2
        assert state['format_failures'][0]['issues'][0]['path']==['candidates',0,'research_evidence',0,'quote']
    else:
        assert final['status']=='succeeded',final['error']
        assert len(extractions)==(1 if failure=='final_report_shape' else 2) and len(final['result']['candidates'])==1
        assert final['result']['candidates'][0]['research_evidence'][0]['quote']=='研究高纯半导体材料制备'
        assert state['format_repairs']==1


@pytest.mark.parametrize('has_budget',[True,False])
def test_positive_shortlist_triggers_one_independent_gap_check(tmp_path,monkeypatch,has_budget):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    if not has_budget:
        job['request'].update(max_searches=1,max_pages=1)
        store.save(job)
    rows=[]
    for i,(name,topic) in enumerate([('材料教师','研究高纯半导体材料制备'),('工艺教师','原子层薄膜沉积与刻蚀')],1):
        row=finding()
        row.update(name=name,homepage_ref=f'r{i}',identity_evidence=[dict(source_id=f'S{i}',quote='现任未知大学材料学院教授')],
                   research_evidence=[dict(source_id=f'S{i}',quote=topic)])
        rows.append(row)
    finish=('finish_research',dict(task='topic',complete=True,reason='已找到相关研究原文'))
    actions=iter([('search_web',{'query':'半导体材料'}),('read_page',{'ref':'r1'}),
                  ('record_findings',dict(summary='',clarifications=[],candidates=[rows[0]])),finish,
                  ('search_web',{'query':'原子层薄膜沉积'}),('read_page',{'ref':'r2'}),finish])
    searches=[];reviews=[];reports=[]
    async def search(query):
        searches.append(query)
        return [dict(url=ROOT+'/person/'+str(len(searches)),title=query)]
    async def read(url):
        row=rows[int(url[-1])-1]
        return snapshot(url,row['name'],row['name']+'现任未知大学材料学院教授。'+row['research_evidence'][0]['quote'])
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions)
            if name=='search_web' and searches:
                assert '原子层薄膜沉积' in messages[-2]['content']
            return response(tools=[call(name,args)])
        system=messages[0]['content'];data=json.loads(messages[1]['content'])
        if '独立查漏' in system:
            reviews.append(data)
            assert data['findings'][0]['name']=='材料教师'
            return response('{"gaps":["制造工艺"],"next_searches":["原子层薄膜沉积"]}')
        if '最终比较说明编写者' in system:
            reports.append(data)
            order=([0,0] if len(reports)==1 else [1,0]) if has_budget else [0]
            return response(json.dumps(dict(summary='已核对原文',clarifications=[],recommended_order=order)))
        if '独立终审' in system or '最终结果复核者' in system:
            return response(json.dumps(dict(approved=[item['id'] for item in data['items']])))
        group=rows[:1] if '只重新核对' in system else rows[1:len(searches)]
        return response(json.dumps(dict(summary='',clarifications=[],candidates=group)))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id'])
    assert final['status']==('succeeded' if has_budget else 'partial'), final['error']
    assert len(reviews)==1 and len(searches)==(2 if has_budget else 1)
    assert len(reports)==(2 if has_budget else 1)
    assert [c.name for c in public_job(final).result.candidates]==[r['name'] for r in rows[:len(searches)]]
    assert public_job(final).result.recommended_order==([1,0] if has_budget else [0])


def test_reserve_survives_a_batch_of_search_tools_and_releases_after_review(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    job['request'].update(max_searches=6,max_pages=12)
    store.save(job)
    searches=[];reviews=[]
    async def search(query):
        searches.append(query)
        return [dict(url=ROOT+'/page'+str(len(searches)),title=query)]
    async def read(url):
        return snapshot(url,'教师','现任未知大学材料学院教授。研究高纯半导体材料制备。')
    actions=iter([[call('plan_research',dict(task='topic',reason='查技术路线'))],
                  [call('search_web',dict(query=f'方向{i}'),identifier=f's{i}') for i in range(6)],
                  [call('read_page',dict(ref='r1'))],
                  [call('search_web',dict(query='补查设备')),call('search_web',dict(query='补查工艺'),identifier='sx')],
                  [call('finish_research',dict(task='topic',complete=True,reason='已核对'))]])
    async def model(settings,messages,*,tools=None):
        if tools:
            if reviews and len(searches)==4:
                assert json.loads(messages[-1]['content'])=={'remaining_searches':2,'remaining_pages':11}
            return response(tools=next(actions))
        system=messages[0]['content']
        if '独立查漏' in system:
            reviews.append(list(searches))
            return response('{"gaps":["设备与工艺"]}')
        if '阶段报告审核员' in system:
            assert '删除防御性语言' in system and '不改动官网引文' in system
            return response('{"notes":[{"source_id":"S1","quote":"研究高纯半导体材料制备","relevance":"材料制备方向"}]}')
        if '最终比较说明编写者' in system:return response('{"summary":"已核实","clarifications":[]}')
        if '独立终审' in system or '最终结果复核者' in system:return response('{"approved":["C0"]}')
        row=finding();row['homepage_ref']='r1'
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row] if '只重新核对' in system or not json.loads(messages[1]['content'])['draft_candidates'] else [])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id'])
    assert final['status']=='succeeded',final['error']
    assert len(reviews)==1 and len(reviews[0])==4 and searches[-2:]==['补查设备','补查工艺']
    assert len(searches)==6 and final['result']['usage']['search_requests']==6
    assert final['result']['notes'][0]['quote']=='研究高纯半导体材料制备'


@pytest.mark.parametrize('failure',[None,'bad_row','bad_summary','timeout'])
def test_only_known_urls_can_replace_refs_and_identical_person_pages_merge(tmp_path,monkeypatch,failure):
    from baoyan.modules.mentor_matching.research_engine import grounded_query
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path)
    url=ROOT+'/opaque'
    assert grounded_query('site:invented.edu.cn 薄膜',[{'url':url}])=='薄膜'
    assert grounded_query('site:unseen.edu.cn 薄膜',[{'url':url}])=='site:unseen.edu.cn 薄膜'
    actions=iter([('search_web',{'query':'材料'}),('read_page',{'ref':ROOT+'/unknown'}),
                  ('read_page',{'ref':url}),('finish_research',{'task':'topic','complete':True,'reason':'足够'})])
    reads=[]
    async def search(query):return [dict(url=url,title='教师')]
    async def read(page):
        reads.append(page)
        return snapshot(page,finding()['name'],'现任未知大学材料学院教授。研究高纯半导体材料制备。')
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions)
            return response(tools=[call(name,args)])
        system=messages[0]['content']
        if '独立查漏' in system:return response('{"gaps":[]}')
        if '最终比较说明编写者' in system:
            if failure=='timeout':
                assert len(store.get(job['id'])['result']['candidates'])==1
                raise TimeoutError()
            return response('{' if failure=='bad_summary' else '{"summary":"已核实","clarifications":[]}')
        if '独立终审' in system or '最终结果复核者' in system:
            assert len(json.loads(messages[1]['content'])['items'])==1
            return response('{"approved":["C0"]}')
        row=finding()
        for key in ('identity_evidence','research_evidence'):row[key][0]['source_id']='S1'
        rows=[dict(row,homepage_ref=ref) for ref in (None,url,'r1')]
        if failure=='bad_row':
            rows.append(dict(row,name='无效条目',identity_evidence=None))
        return response(json.dumps(dict(summary='',clarifications=[],candidates=rows)))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id'])
    assert final['status']==('partial' if failure else 'succeeded') and reads==[url]
    if failure=='timeout':
        assert 'DISCOVERY_TIME_LIMIT' in final['result']['warnings']
    elif failure:
        assert ('REPORT_ROWS_SKIPPED' if failure=='bad_row' else 'REPORT_SUMMARY_INCOMPLETE') in final['result']['warnings']
    assert [c.official_profile for c in public_job(final).result.candidates]==[url]


def test_legacy_report_without_audit_version_stays_readable_until_resume(tmp_path):
    from baoyan.modules.mentor_matching.discovery import public_job
    from baoyan.modules.mentor_matching.candidate_identity import saved_candidate
    store,job=start(tmp_path)
    job['_state'].pop('audit_version',None)
    job['status']='succeeded';job['stage']='complete'
    job['result']['sources']=[dict(id='S1',**snapshot(ROOT+'/old','旧资料','未知大学 张老师'))]
    job['result']['candidates']=[dict(name='张老师',school='未知大学',department='材料学院',
        identity_evidence=[dict(source_id='S1',quote='未知大学 张老师')],research_evidence=[],fit_reason='旧报告理由',
        preparation='旧准备',profile_fact_ids=[],unknowns=[])]
    job['result']['summary']='旧版本总结'
    store.save(job)
    loaded=store.get(job['id'],'owner')
    assert loaded['status']=='succeeded' and loaded['result']['candidates'] and loaded['result']['summary']=='旧版本总结'
    public=public_job(loaded)
    assert public.status=='succeeded' and len(public.result.candidates)==1
    assert public.result.summary=='旧版本总结'
    assert 'LEGACY_REPORT_UNREVIEWED' in public.result.warnings
    assert saved_candidate(loaded['result'],0)['name']=='张老师'
    # An explicit resume still migrates the old report into the audited workflow.
    resumed=store.action('owner',job['id'],resume=True)
    assert resumed['status']=='queued'
    assert not resumed['result']['candidates'] and resumed['_state']['pending_candidates']
    assert resumed['_state']['legacy_result']['summary']=='旧版本总结'


def test_direction_partial_at_page_limit_requires_increase_and_audit_only_resume_is_allowed(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict, PAGE_LIMIT, model_budget, public_job
    store,job=start(tmp_path)
    job['request']['question']='未知大学材料学院半导体方向教师'
    job['status']='partial';job['stage']='complete'
    job['result']['usage'].update(fetch_requests=4,research_model_requests=1,audit_requests=1)
    job['_state']['research']={'stop':{'task':'topic','complete':False,'reason':'预算'},'finished':True}
    store.save(job)
    public=public_job(store.get(job['id']))
    assert public.can_resume and public.resume_requires_increase
    with pytest.raises(DiscoveryConflict,match='DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED'):
        store.action('owner',job['id'],resume=True)
    resumed=store.action('owner',job['id'],resume=True,max_pages=6)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==6
    # At the hard page cap the job cannot be resumed further.
    job=store.get(job['id']);job['status']='partial';job['request']['max_pages']=PAGE_LIMIT
    job['result']['usage'].update(fetch_requests=PAGE_LIMIT,research_model_requests=1,audit_requests=1)
    store.save(job)
    assert not public_job(store.get(job['id'])).can_resume
    with pytest.raises(DiscoveryConflict,match='DISCOVERY_NOT_RESUMABLE'):
        store.action('owner',job['id'],resume=True,max_pages=PAGE_LIMIT)
    # Research stopped with audit/finalisation pending: resume never requires more pages,
    # even when the page cap was reached or the research budget is already spent.
    job=store.get(job['id']);job['status']='partial';job['request']['max_pages']=4
    job['_state']['research'].pop('finished',None)
    job['result']['usage'].update(fetch_requests=4,research_model_requests=1,audit_requests=1)
    store.save(job)
    public=public_job(store.get(job['id']))
    assert public.can_resume and not public.resume_requires_increase
    resumed=store.action('owner',job['id'],resume=True)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==4
    job=store.get(job['id']);job['status']='partial'
    job['result']['usage'].update(fetch_requests=4,research_model_requests=model_budget(job),audit_requests=1)
    store.save(job)
    public=public_job(store.get(job['id']))
    assert public.can_resume and not public.resume_requires_increase
    resumed=store.action('owner',job['id'],resume=True)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==4


def test_partial_at_page_limit_becomes_resumable_only_after_raising_limit(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict, PAGE_LIMIT, can_resume_job, model_budget, public_job
    store,job=start(tmp_path)
    budget=model_budget(job)
    job['status']='partial';job['stage']='complete'
    job['result']['usage'].update(fetch_requests=4,research_model_requests=budget-2,audit_requests=1)
    job['_state']['research']={'stop':{'task':'topic','complete':False,'reason':'预算'},'finished':True}
    store.save(job)
    current=store.get(job['id'])
    # At the old page limit the research budget is exhausted, so a same-limit resume is refused.
    assert not can_resume_job(current, max_pages=4)
    assert can_resume_job(current, max_pages=5)
    assert can_resume_job(current, max_pages=12)
    # Without an explicit limit the public state checks the largest allowed limit.
    assert can_resume_job(current) and public_job(current).can_resume
    with pytest.raises(DiscoveryConflict,match='DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED'):
        store.action('owner',job['id'],resume=True)
    resumed=store.action('owner',job['id'],resume=True,max_pages=12)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==12
    # Raising to a limit that still cannot cover the spent research budget is not resumable.
    current=store.get(job['id']);current['status']='partial';current['request']['max_pages']=12
    current['result']['usage']['research_model_requests']=model_budget(current)-2
    store.save(current)
    assert not can_resume_job(current, max_pages=12)
    assert not can_resume_job(current, max_pages=PAGE_LIMIT) if model_budget({**current,'request':{**current['request'],'max_pages':PAGE_LIMIT}}) <= model_budget(current) else True
    # At the hard page cap even the largest limit cannot add pages or budget.
    current=store.get(job['id']);current['request']['max_pages']=PAGE_LIMIT
    current['result']['usage'].update(fetch_requests=PAGE_LIMIT,research_model_requests=model_budget(current)-2)
    store.save(current)
    assert not can_resume_job(current) and not public_job(store.get(job['id'])).can_resume
    with pytest.raises(DiscoveryConflict,match='DISCOVERY_NOT_RESUMABLE'):
        store.action('owner',job['id'],resume=True,max_pages=PAGE_LIMIT)


def test_replay_uses_creation_fingerprint_after_page_limit_increase(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict
    store=DiscoveryStore(tmp_path/'replay.sqlite3');store.init()
    request=DiscoveryRequest(request_id=uuid4(),question='未知大学材料学院半导体方向教师',max_pages=6,max_searches=3)
    job,_=store.create('owner',request,None)
    job['status']='failed';job['result']['usage']['research_model_requests']=1
    store.save(job)
    resumed=store.action('owner',job['id'],resume=True,max_pages=8)
    assert resumed['request']['max_pages']==8
    replayed=store.replay('owner',request)
    assert replayed['id']==job['id'] and replayed['request']['max_pages']==8
    raised=request.model_copy(update={'max_pages':8})
    with pytest.raises(DiscoveryConflict,match='REQUEST_CONFLICT'):
        store.replay('owner',raised)


def test_roster_keeps_faculty_without_homepage_and_counts_unread_links(tmp_path,monkeypatch):
    from baoyan.modules.mentor_matching.discovery import public_job
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);job['request']['question']='未知大学材料学院师资名单';store.save(job)
    directory='未知大学材料学院现任教授 Alexandria Longlastname [个人](/faculty/a.htm) [另一位](/faculty/b.htm)'
    actions=iter([('plan_research',dict(task='roster',reason='遍历师资目录并核查教师条目')),
                  ('search_web',dict(query='未知大学 材料学院 师资')),
                  ('read_page',dict(ref='r1')),
                  ('finish_research',dict(task='roster',complete=True,reason='目录及分类核对完成'))])
    async def search(query):return [dict(url=ROOT+'/entry',title='师资')]
    async def read(url):return snapshot(url,'师资',directory)
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已整理名单。','clarifications':[]}))
        if '独立终审' in messages[0]['content']:return response('{"approved":["C0"]}')
        row=finding();row.update(homepage_ref=None,research_evidence=[])
        row['identity_evidence']=[dict(source_id='S1',quote='未知大学材料学院现任教授 Alexandria Longlastname')]
        return response(json.dumps(dict(summary='',clarifications=[],candidates=[row])))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    public=public_job(final)
    assert [person.name for person in public.result.college.faculty]==['Alexandria Longlastname']
    assert public.result.college.faculty[0].url==''
    assert public.result.college.remaining_pages==2


def test_legacy_succeeded_report_resumes_through_api(web):
    from baoyan.modules.mentor_matching.discovery import can_resume_job, needs_page_increase
    client, _, _, _, _, user = web
    store=client.app.state.discoveries
    job,_=store.create(user['id'],DiscoveryRequest(request_id=uuid4(),question='未知大学材料学院半导体方向教师',max_pages=4,max_searches=3),None)
    job['_state'].pop('audit_version',None)
    job['status']='succeeded';job['stage']='complete'
    job['result']['usage'].update(fetch_requests=4)
    job['result']['sources']=[dict(id='S1',**snapshot(ROOT+'/old','旧资料','未知大学 张老师'))]
    job['result']['candidates']=[dict(name='张老师',school='未知大学',department='材料学院',
        identity_evidence=[dict(source_id='S1',quote='未知大学 张老师')],research_evidence=[],fit_reason='旧报告理由',
        preparation='旧准备',profile_fact_ids=[],unknowns=[])]
    store.save(job)
    saved=store.get(job['id'])
    assert can_resume_job(saved) and not needs_page_increase(saved)
    listed=client.get(f'/web-api/mentor-discovery/jobs/{job["id"]}',headers=HEADERS).json()
    assert listed['can_resume'] and not listed['resume_requires_increase']
    resumed=client.post(f'/web-api/mentor-discovery/jobs/{job["id"]}/resume',headers=HEADERS)
    assert resumed.status_code==200,resumed.text
    assert resumed.json()['status'] in ('queued','interrupted')
    assert store.get(job['id'])['_state']['legacy_result']['candidates'][0]['name']=='张老师'


def test_audit_only_resume_after_final_summary_timeout_keeps_page_limit(tmp_path):
    from baoyan.modules.mentor_matching.discovery import can_resume_job, needs_page_increase
    store,job=start(tmp_path)
    job['status']='partial';job['stage']='complete'
    # Research budget is still available; the stop decision awaits the final summary.
    job['result']['usage'].update(fetch_requests=4,research_model_requests=1,audit_requests=1)
    job['_state']['research']={'stop':{'task':'topic','complete':True,'reason':'已核实'}}
    store.save(job)
    saved=store.get(job['id'])
    assert can_resume_job(saved) and not needs_page_increase(saved)
    resumed=store.action('owner',job['id'],resume=True)
    assert resumed['status']=='queued' and resumed['request']['max_pages']==4


def roster_run(tmp_path,monkeypatch,directory,rows,truncated=False):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job=start(tmp_path);job['request']['question']='未知大学材料学院师资名单';store.save(job)
    actions=iter([('plan_research',dict(task='roster',reason='遍历师资目录并核查教师条目')),
                  ('search_web',dict(query='未知大学 材料学院 师资')),
                  ('read_page',dict(ref='r1')),
                  ('finish_research',dict(task='roster',complete=True,reason='目录及分类核对完成'))])
    async def search(query):return [dict(url=ROOT+'/entry',title='师资')]
    async def read(url):return dict(snapshot(url,'师资',directory),text_truncated=truncated)
    async def model(settings,messages,*,tools=None):
        if tools:
            name,args=next(actions);return response(tools=[call(name,args)])
        if '最终比较说明编写者' in messages[0]['content']:
            return response(json.dumps({'summary':'已整理名单。','clarifications':[]}))
        if '独立终审' in messages[0]['content'] or '最终结果复核者' in messages[0]['content']:
            items=json.loads(messages[1]['content'])['items']
            return response(json.dumps({'approved':[i['id'] for i in items]}))
        return response(json.dumps(dict(summary='',clarifications=[],candidates=rows)))
    engine.execute_discovery(job['id'],store,engine=lambda j,s:engine.discover(j,s,web=SimpleNamespace(search=search,read=read),model=model))
    final=store.get(job['id']);assert final['status']=='succeeded',final['error']
    return final


def roster_row(name,quote,ref=None):
    row=finding();row.update(name=name,homepage_ref=ref,research_evidence=[])
    row['identity_evidence']=[dict(source_id='S1',quote=quote)]
    return row


def test_roster_keeps_people_sharing_a_link_and_counts_same_school_subdomains(tmp_path,monkeypatch):
    directory=('未知大学材料学院现任教授 Alexandria Longlastname；现任教授 Bartholomew Secondperson '
               '[课题组](/group/shared.htm) [Cecilia Thirdperson](https://mse.unseen.edu.cn/people/c.htm) '
               '[首页](/index.htm) [师资队伍](/szdw/list.htm) [行政人员](/xingzheng/a.htm) [外部](https://other.org/x.htm)')
    rows=[roster_row('Alexandria Longlastname','现任教授 Alexandria Longlastname',ROOT+'/group/shared.htm'),
          roster_row('Bartholomew Secondperson','现任教授 Bartholomew Secondperson',ROOT+'/group/shared.htm')]
    final=roster_run(tmp_path,monkeypatch,directory,rows)
    public=public_job(final)
    assert [p.name for p in public.result.college.faculty]==['Alexandria Longlastname','Bartholomew Secondperson']
    assert {p.url for p in public.result.college.faculty}=={ROOT+'/group/shared.htm'}
    # The unread shared page and Cecilia on a sibling subdomain count;
    # index, directory, admin and external links do not.
    assert public.result.college.remaining_pages==2
    college=final['result']['college']
    assert college['minimum_page_limit']==final['result']['usage']['fetch_requests']+2


def test_truncated_roster_directory_reports_unknown_remaining_pages(tmp_path,monkeypatch):
    directory='未知大学材料学院现任教授 Alexandria Longlastname [另一位](/faculty/b.htm)'
    rows=[roster_row('Alexandria Longlastname','现任教授 Alexandria Longlastname')]
    final=roster_run(tmp_path,monkeypatch,directory,rows,truncated=True)
    college=final['result']['college']
    assert college['remaining_pages'] is None
    assert college['minimum_page_limit']==final['result']['usage']['fetch_requests']


def test_roster_count_skips_non_faculty_sections_and_counts_directory_pages(tmp_path,monkeypatch):
    directory=('未知大学材料学院现任教授 Alexandria Longlastname [Alexandria Longlastname](/faculty/a.htm)\n'
               '# 行政人员\n[张三](/staff/3.htm)\n'
               '# 专任教师\n[李四](/faculty/4.htm) [2](/szdw/page/2.htm) [下一页](/szdw/page/2.htm)')
    rows=[roster_row('Alexandria Longlastname','现任教授 Alexandria Longlastname',ROOT+'/faculty/a.htm')]
    final=roster_run(tmp_path,monkeypatch,directory,rows)
    college=final['result']['college']
    # Approved a.htm, faculty 4.htm and one unread directory page; the admin section is not counted.
    assert college['remaining_pages']==3
    assert college['minimum_page_limit']==final['result']['usage']['fetch_requests']+3


def test_directory_paging_under_non_faculty_section_is_not_counted(tmp_path,monkeypatch):
    directory=('未知大学材料学院现任教授 Alexandria Longlastname [Alexandria Longlastname](/faculty/a.htm)\n'
               '# 行政人员\n[张三](/staff/3.htm) [2](/admin/page/2.htm)\n'
               '# 专任教师\n[李四](/faculty/4.htm)')
    rows=[roster_row('Alexandria Longlastname','现任教授 Alexandria Longlastname',ROOT+'/faculty/a.htm')]
    final=roster_run(tmp_path,monkeypatch,directory,rows)
    # Only the approved page and faculty 4.htm remain; admin pagination is not counted.
    assert final['result']['college']['remaining_pages']==2


def test_legacy_upgrade_reserves_published_slots_for_saved_favourites(tmp_path):
    from baoyan.modules.mentor_matching.candidate_identity import assign_slots
    store,job=start(tmp_path)
    job['_state']={'phase':'complete'}
    job['status']='succeeded';job['stage']='complete'
    job['result']['sources']=[dict(id='S1',**snapshot(ROOT+'/old','旧资料','未知大学 甲老师 未知大学 乙老师'))]
    def old(name):
        return dict(name=name,school='未知大学',department='材料学院',
            identity_evidence=[dict(source_id='S1',quote='未知大学 '+name)],research_evidence=[],fit_reason='旧理由',
            preparation='旧准备',profile_fact_ids=[],email=None,unknowns=[])
    job['result']['candidates']=[old('甲老师'),old('乙老师')]
    store.save(job)
    resumed=store.action('owner',job['id'],resume=True)
    pool=resumed['_state']['legacy_slot_pool']
    assert [(e['slot'],e['name']) for e in pool]==[(0,'甲老师'),(1,'乙老师')]
    # Only 乙 survives the new audit: it keeps slot 1, so a favourite of slot 0 never points to 乙.
    survivor=assign_slots([old('乙老师')],[],pool)
    assert survivor[0]['slot']==1
    newcomer=assign_slots([old('丙老师')],[],pool)
    assert newcomer[0]['slot']==2


def test_audit_pending_with_spent_audit_budget_is_not_resumable(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict, MAX_AUDIT_CALLS, can_resume_job
    store,job=start(tmp_path)
    job['_state']['research']={'stop':{'task':'topic','complete':True,'reason':'已核实'}}
    job['result']['usage'].update(fetch_requests=1,research_model_requests=1,audit_requests=MAX_AUDIT_CALLS)
    for status in ('partial','failed','interrupted'):
        current=store.get(job['id']);current['status']=status;current['stage']='complete'
        current['_state']['research']=job['_state']['research'];current['result']['usage']=job['result']['usage']
        store.save(current)
        assert not can_resume_job(store.get(job['id']))
        assert not public_job(store.get(job['id'])).can_resume
        with pytest.raises(DiscoveryConflict,match='DISCOVERY_NOT_RESUMABLE'):
            store.action('owner',job['id'],resume=True)


def test_resume_respects_engine_reserved_model_requests(tmp_path):
    from baoyan.modules.mentor_matching.discovery import can_resume_job, model_budget
    store,job=start(tmp_path)
    budget=model_budget(job)
    current=store.get(job['id']);current['status']='partial';current['stage']='complete'
    current['_state'].pop('research',None)
    current['result']['usage'].update(fetch_requests=1,audit_requests=0,research_model_requests=budget-3)
    store.save(current)
    assert can_resume_job(store.get(job['id']))
    current=store.get(job['id']);current['result']['usage']['research_model_requests']=budget-2
    store.save(current)
    assert not can_resume_job(store.get(job['id']))


def test_roster_extraction_pending_requires_research_budget(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict, can_resume_job, model_budget, public_job
    store,job=start(tmp_path)
    budget=model_budget(job)
    job['status']='failed';job['stage']='researching'
    job['_state']['research']={'stop':{'task':'roster','complete':False,'reason':'预算'}}
    job['result']['usage'].update(fetch_requests=1,research_model_requests=budget,audit_requests=1)
    store.save(job)
    current=store.get(job['id'])
    assert not can_resume_job(current)
    assert not public_job(current).can_resume
    with pytest.raises(DiscoveryConflict,match='DISCOVERY_NOT_RESUMABLE'):
        store.action('owner',job['id'],resume=True)
    # One research call left is enough for the pending extraction even though the research loop keeps a margin.
    job=store.get(job['id']);job['result']['usage']['research_model_requests']=budget-1
    store.save(job)
    current=store.get(job['id'])
    assert can_resume_job(current) and public_job(current).can_resume
    assert store.action('owner',job['id'],resume=True)['status']=='queued'
    # Once extraction is recorded, remaining steps only spend audit budget.
    job=store.get(job['id']);job['status']='partial';job['stage']='auditing'
    job['_state']['research']={'stop':{'task':'roster','complete':False,'reason':'预算'},'proposed':[],'extract_offset':1}
    job['result']['usage'].update(research_model_requests=budget,audit_requests=1)
    store.save(job)
    current=store.get(job['id'])
    assert can_resume_job(current) and public_job(current).can_resume


def test_pre_upgrade_discovery_request_replays_and_changed_params_conflict(tmp_path):
    import hashlib, sqlite3
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict
    store=DiscoveryStore(tmp_path/'research.sqlite3');store.init()
    request_id=uuid4()
    first=DiscoveryRequest(request_id=request_id,question='未知大学材料学院教师')
    job,replay=store.create('owner',first,None)
    assert not replay and first.model_fields_set=={'request_id','question'}
    legacy={**first.model_dump(mode='json'),'max_searches':4,'max_pages':6}
    legacy_hash=hashlib.sha256(json.dumps(legacy,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    legacy_body={**job,'_state':{}}
    with sqlite3.connect(store.path) as db:
        db.execute('UPDATE discovery_jobs SET fingerprint=?,body=? WHERE request_id=?',(legacy_hash,json.dumps(legacy_body,ensure_ascii=False),str(request_id)))
    replayed,replay=store.create('owner',DiscoveryRequest(request_id=request_id,question='未知大学材料学院教师'),None)
    assert replay and replayed['id']==job['id']
    for changed in ({'question':'未知大学化学学院教师'},{'question':'未知大学材料学院教师','max_searches':5},
                    {'question':'未知大学材料学院教师','max_pages':12}):
        with pytest.raises(DiscoveryConflict,match='REQUEST_CONFLICT'):
            store.create('owner',DiscoveryRequest(request_id=request_id,**changed),None)


def test_new_discovery_request_with_explicit_limits_cannot_replay_with_omitted_defaults(tmp_path):
    from baoyan.modules.mentor_matching.discovery import DiscoveryConflict
    store=DiscoveryStore(tmp_path/'research.sqlite3');store.init()
    request_id=uuid4()
    job,replay=store.create('owner',DiscoveryRequest(request_id=request_id,question='未知大学材料学院教师',max_searches=4,max_pages=6),None)
    assert not replay and job['request']['max_searches']==4 and job['request']['max_pages']==6
    for changed in ({},{'max_searches':4},{'max_pages':6}):
        with pytest.raises(DiscoveryConflict,match='REQUEST_CONFLICT'):
            store.create('owner',DiscoveryRequest(request_id=request_id,question='未知大学材料学院教师',**changed),None)
    same,replay=store.create('owner',DiscoveryRequest(request_id=request_id,question='未知大学材料学院教师',max_searches=4,max_pages=6),None)
    assert replay and same['id']==job['id']
