"""Progressive consumption of an already fetched body; no extra platform access."""
import httpx
import pytest
from test_search_workflow import Fixture, setup, body
from baoyan.modules.information_search.api import SearchResponse, SearchBlock, Source

FACT = 'Applicants must submit a research proposal.'


@pytest.mark.asyncio
async def test_dense_directory_cells_preserve_late_requirements_without_context_failure(tmp_path):
    import json
    from baoyan.modules.information_search.workflow_runtime import paragraphs, reading_view

    statement = '申请材料须附加盖教务处公章的成绩单。'
    content = '\n'.join(['推免申请条件'] + [f'专业代码{i}' for i in range(950)] + [statement])
    doc = dict(doc_id='doc', platform='official', body=content, paragraphs=paragraphs(content))
    view = reading_view(doc)
    assert view['has_unread'] and view['unread_segments']
    assert len(json.dumps(view['paragraphs'],ensure_ascii=False)) < 22000
    assert view['paragraphs'][-1]['text']==statement
    target=view['unread_segments'][-1]['paragraph_id']
    expanded=reading_view(doc,view['paragraphs'],[target])
    ids=[p['paragraph_id'] for p in expanded['paragraphs']]
    assert target in ids and len(ids)==len(set(ids))
    assert [p['text'] for p in expanded['paragraphs']]==[p['text'] for p in doc['paragraphs'] if p['paragraph_id'] in ids]
    assert len(doc['paragraphs'])==952

    fixture=ReadingFixture('sufficient')
    async def fetch(payload,owner,**kwargs):
        return SearchResponse(blocks=[SearchBlock(status='evidence',blocked_sources=[],points=[],sources=[
            Source(platform='official',title='学校推免通知',url='https://yz.example.edu.cn/info/1.htm',
                   read_status='readable',excerpt='推免申请条件',read_text=content)])])
    fixture.execute=fetch
    _,app,runtime=setup(tmp_path,fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        req=body()
        response=(await client.post('/w/workflow/turns',json=req)).json()
        assert response['state']=='completed' and response['answer_blocks']
        assert 'p952' in fixture.windows[0]
        saved=json.loads(runtime.store.turn('alice',req['task_id'],req['turn_id'])['data'])
        assert saved['documents'][0]['body']==content

class ReadingFixture(Fixture):
    def __init__(self, mode):
        super().__init__()
        self.mode=mode
        self.windows=[]
    async def model(self, stage, data, choice, schema):
        result=await super().model(stage,data,choice,schema)
        if stage=='interpret':
            result['scope_patch']['goals.g1.platforms']={'value':['official'],'status':'explicit','source':data['source_turn_ref']}
        if stage=='assess':
            doc=data['documents_with_paragraph_ids'][0]
            self.windows.append([p['paragraph_id'] for p in doc['paragraphs']])
            found=next((p for p in doc['paragraphs'] if FACT in p['text']),None)
            item=result['items'][0]
            item['evidence'][0]['quote']=''
            item.update(read_priority='high',coverage='complete' if found else 'partial',satisfies_goal=bool(found) or self.mode=='sufficient',next_read_segments=[] if found else ['p40'])
            if found:
                item['evidence'][0].update(paragraph_id=found['paragraph_id'],quote=FACT)
                item['contributions'][0]['text']='Applicants must submit a research proposal.'
        return result
    async def execute(self,payload,owner,**kwargs):
        self.searches.append((owner,payload.query,payload.sources))
        if self.mode=='restricted':
            return SearchResponse(blocks=[SearchBlock(status='source_blocked',sources=[],blocked_sources=['official'],points=[])])
        text='Short verified interview material.' if self.mode=='sufficient' else '\n'.join([f'Section {i} '+('Background information. '*55) for i in range(1,40)]+[FACT])
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='Interview instructions',url='https://example.edu.cn/notice',read_status='readable',read_text=text)],blocked_sources=[],points=[])])

@pytest.mark.asyncio
@pytest.mark.parametrize('mode',['valuable_tail','sufficient','restricted'])
async def test_progressive_body_window_respects_value_and_access(tmp_path,mode):
    f=ReadingFixture(mode);owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        request=body();response=await client.post('/w/workflow/turns',json=request)
        assert response.status_code==200,response.text
        result=response.json()
        assert result['state']=='completed',runtime.store.turn('alice',request['task_id'],request['turn_id'])
        assert len(f.searches)==1  # Extra body assessment never re-searches a restricted platform.
        if mode=='valuable_tail':
            assert len(f.windows)==2 and 'p40' not in f.windows[0] and 'p40' in f.windows[1]
            assert FACT in result['cards'][0]['summary']
        elif mode=='sufficient':assert len(f.windows)==1
        else:assert f.windows==[] and result['cards']==[]


@pytest.mark.asyncio
async def test_progressive_window_stops_at_existing_active_budget(tmp_path,monkeypatch):
    from baoyan.modules.information_search import workflow_model
    f=ReadingFixture('valuable_tail');owner,app,runtime=setup(tmp_path,f)
    original=workflow_model.Budget.remaining
    monkeypatch.setattr(workflow_model.Budget,'remaining',lambda budget:4 if f.windows else original(budget))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='completed'
        assert len(f.windows)==1 and len(f.searches)==1
        assert all(FACT not in card['summary'] for card in response.json()['cards'])


@pytest.mark.asyncio
async def test_unread_segment_heading_cannot_be_used_as_body_evidence(tmp_path):
    f=ReadingFixture('valuable_tail');original=f.model
    async def fabricate(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='assess':
            result['items'][0]['evidence'][0].update(paragraph_id='p40',quote=FACT)
        return result
    f.model=fabricate
    owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='failed' and response.json()['cards']==[]
        assert len(f.searches)==1 and all('p40' not in window for window in f.windows)


@pytest.mark.asyncio
async def test_legacy_single_long_paragraph_keeps_persisted_evidence_ids(tmp_path):
    import json
    from baoyan.modules.information_search.workflow_runtime import reading_view
    f=ReadingFixture('sufficient');owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        first=body();initial=(await client.post('/w/workflow/turns',json=first)).json()
        row=runtime.store.turn('alice',first['task_id'],first['turn_id']);data=json.loads(row['data'])
        doc=data['documents'][0];doc['body']='Background material. '*2000+'\n'+FACT
        doc['paragraphs']=[{'paragraph_id':'legacy-p7','text':doc['body']}]
        before=json.loads(json.dumps(doc['paragraphs']))
        window=reading_view(doc)
        assert window['paragraphs'] and len(window['paragraphs'][0]['text'])<=800
        with runtime.store.db() as db:
            db.execute('UPDATE search_turns SET data=? WHERE owner=? AND task=? AND id=?',(json.dumps(data),'alice',first['task_id'],first['turn_id']))
        original=f.model
        async def evidence(stage,payload,choice,schema):
            answer=await original(stage,payload,choice,schema)
            if stage=='assess':
                view=payload['documents_with_paragraph_ids'][0]
                item=answer['items'][0]
                fact=next((part for part in view['paragraphs'] if FACT in part['text']),None)
                item.update(read_priority='high',satisfies_goal=bool(fact),coverage='complete' if fact else 'partial',next_read_segments=[] if fact else [view['unread_segments'][-1]['paragraph_id']])
                item['evidence'][0].update(paragraph_id=fact['paragraph_id'] if fact else view['paragraphs'][0]['paragraph_id'],quote=FACT if fact else '')
            return answer
        f.model=evidence;runtime.runner=evidence
        follow=body(first['task_id'],1,'第一篇的要求是什么')
        follow.update(displayed_turn_id=first['turn_id'],displayed_doc_ids=[initial['cards'][0]['doc_id']])
        response=await client.post('/w/workflow/turns',json=follow)
        assert response.json()['state']=='completed'
        saved=json.loads(runtime.store.turn('alice',first['task_id'],follow['turn_id'])['data'])
        assert saved['documents'][0]['paragraphs']==before
        assert saved['assessments'][0]['evidence'][0]['paragraph_id']=='legacy-p7'
        assert saved['assessments'][0]['evidence'][0]['quote']==FACT


@pytest.mark.asyncio
async def test_full_acquired_snapshot_is_scoped_to_workflow_context():
    from baoyan.modules.information_search.api import build_block
    from baoyan.modules.information_search.official import WORKFLOW_READ_ALL
    text='interview '+('verified content. '*1500)+FACT
    async def acquired(owner,query):
        return [{'platform':'xiaohongshu','title':'Interview instructions','url':'https://www.xiaohongshu.com/explore/'+'a'*24,'excerpt':'interview instructions','match_text':text,'read_status':'readable'}]
    before=await build_block('alice',acquired,'interview',None,platforms=['xiaohongshu'])
    assert len(before.sources[0].read_text)==12000
    token=WORKFLOW_READ_ALL.set(True)
    try:
        full=await build_block('alice',acquired,'interview',None,platforms=['xiaohongshu'])
        assert full.sources[0].read_text==text
    finally:WORKFLOW_READ_ALL.reset(token)
    again=await build_block('alice',acquired,'interview',None,platforms=['xiaohongshu'])
    assert again.sources[0].read_text==before.sources[0].read_text



def test_reviewed_design_and_runtime_stage_instructions_match():
    import json
    from pathlib import Path
    from baoyan.modules.information_search.workflow_prompts import PROMPTS
    design=json.loads((Path(__file__).resolve().parents[2]/'docs/search-prompts/retrieval.json').read_text(encoding='utf-8'))
    assert set(PROMPTS)=={'interpret','queries','assess','compose'}
    for stage,instruction in PROMPTS.items():
        assert design['prompts'][stage]['instruction']==instruction
        assert design['prompts'][stage]['instruction_characters']==len(instruction)
    assert '及真实渠道限制' not in PROMPTS['compose']


@pytest.mark.asyncio
async def test_three_windows_fit_complete_model_payload_on_real_route(tmp_path):
    import json
    class Many(ReadingFixture):
        async def execute(self,payload,owner,**kwargs):
            self.searches.append((owner,payload.query,payload.sources))
            text='\n'.join([(f'interview evidence {i} '+('x'*800))[:800] for i in range(400)])
            return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='Large interview source',url='https://example.edu.cn/large',read_status='readable',read_text=text)],blocked_sources=[],points=[])])
        async def model(self,stage,data,choice,schema):
            answer=await super().model(stage,data,choice,schema)
            if stage=='assess':
                view=data['documents_with_paragraph_ids'][0]
                answer['items'][0].update(next_read_segments=[view['unread_segments'][-1]['paragraph_id']] if view['unread_segments'] else [],satisfies_goal=False)
            return answer
    f=Many('valuable_tail');owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='completed'
        assert response.json()['cards'] and len(f.windows)>=3
        calls=[data for stage,data in f.calls if stage=='assess']
        assert all(len(json.dumps(data,ensure_ascii=False))<=32000 for data in calls)
        assert all(data['body_read_status'][data['documents_with_paragraph_ids'][0]['doc_id']]=='partial' for data in calls)
        assert len(f.searches)==1


@pytest.mark.asyncio
async def test_context_budget_exhaustion_keeps_previously_assessed_material(tmp_path,monkeypatch):
    from baoyan.modules.information_search import workflow_model
    f=ReadingFixture('valuable_tail');owner,app,runtime=setup(tmp_path,f)
    budgets=[];initialize=workflow_model.Budget.__init__
    def track(budget,*args,**kwargs):
        initialize(budget,*args,**kwargs);budgets.append(budget)
    monkeypatch.setattr(workflow_model.Budget,'__init__',track)
    original=f.model
    async def consume(stage,data,choice,schema):
        answer=await original(stage,data,choice,schema)
        if stage=='assess':budgets[0].used_chars=159999
        return answer
    runtime.runner=consume
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert response.json()['state']=='completed' and response.json()['cards']
        assert len(f.windows)==1 and len(f.searches)==1


@pytest.mark.asyncio
async def test_retry_rechecks_actual_payload_after_correction_is_added():
    from fastapi import HTTPException
    from baoyan.modules.information_search import workflow_model
    from baoyan.modules.information_search.workflow_models import QueryPlan
    calls=[]
    async def invalid(*args):
        calls.append(True)
        raise ValueError('x'*700)
    budget=workflow_model.Budget()
    with pytest.raises(HTTPException) as caught:
        await workflow_model.call('queries',{'padding':'x'*9900},'configured',QueryPlan,budget,invalid)
    assert caught.value.detail['code']=='SEARCH_MODEL_RESPONSE_INVALID'
    assert len(calls)==1 and budget.calls==1


@pytest.mark.asyncio
@pytest.mark.parametrize('mode,quota',[(mode,quota) for mode in ('next_chunk','next_goal','compose') for quota in ('context','active')]+[('invalid_composition','none')])
async def test_budget_stops_preserve_cards_across_chunks_goals_and_composition(tmp_path,monkeypatch,mode,quota):
    from baoyan.modules.information_search import workflow_model
    class Stopping(Fixture):
        def __init__(self):
            super().__init__();self.two=mode!='next_chunk';self.assessments=0
        async def execute(self,payload,owner,**kwargs):
            self.searches.append((owner,payload.query,payload.sources))
            text='\n'.join([('interview '+str(i)+' '+'x'*800)[:800] for i in range(400)]) if mode=='next_chunk' else 'Verified interview material.'
            sources=[Source(platform='official',title='Interview material',url=f'https://example.edu.cn/item/{i}',read_status='readable',read_text=text) for i in range(2 if mode=='next_chunk' else 1)]
            return SearchResponse(blocks=[SearchBlock(status='evidence',sources=sources,blocked_sources=[],points=[])])
        async def model(self,stage,data,choice,schema):
            answer=await super().model(stage,data,choice,schema)
            if stage=='interpret':
                for gid in (['g1','g2'] if self.two else ['g1']):
                    answer['scope_patch'][f'goals.{gid}.platforms']={'value':['official'],'status':'explicit','source':data['source_turn_ref']}
            if stage=='assess':
                self.assessments+=1
                for item in answer['items']:
                    item['evidence'][0]['quote']=''
                    item.update(satisfies_goal=True,read_priority='low')
                if (mode in ('next_chunk','next_goal') and self.assessments==1) or (mode=='compose' and self.assessments==2):
                    if quota=='context':budgets[0].used_chars=159999
                    else:budgets[0].active_used=95
            if stage=='compose' and mode=='invalid_composition':answer['answer_blocks'][0]['citations'][0]['doc_id']='not-provided'
            return answer
    budgets=[];initialize=workflow_model.Budget.__init__
    def track(budget,*args,**kwargs):
        initialize(budget,*args,**kwargs);budgets.append(budget)
    monkeypatch.setattr(workflow_model.Budget,'__init__',track)
    f=Stopping();owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        result=response.json()
        if mode=='invalid_composition':
            assert result['state']=='completed' and len(result['cards'])==2
            assert result['answer_blocks']
            assert all(cite['doc_id']!='not-provided'
                       for block in result['answer_blocks'] for cite in block['citations'])
        else:
            assert result['state']=='completed' and len(result['cards'])==(2 if mode=='compose' else 1)
            assert result['answer_blocks']
            assert {cite['url'] for block in result['answer_blocks'] for cite in block['citations']} <= {
                card['url'] for card in result['cards']
            }
            assert not any(stage=='compose' for stage,_ in f.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize('first_error',[None,'timeout','invalid'])
async def test_active_deadline_during_call_is_distinct_from_invalid_response(first_error):
    import asyncio
    from fastapi import HTTPException
    from baoyan.modules.information_search import workflow_model
    from baoyan.modules.information_search.workflow_models import QueryPlan
    budget=workflow_model.Budget(active_seconds=.04);calls=[]
    async def slow(*args):
        calls.append(True)
        if len(calls)==1 and first_error:
            if first_error=='timeout':raise TimeoutError('Provider timeout with activity still available')
            raise ValueError('Malformed model response')
        await asyncio.sleep(.2)
        return {'queries':[]}
    with pytest.raises(HTTPException) as caught:
        await workflow_model.call('queries',{},'configured',QueryPlan,budget,slow)
    assert budget.remaining()==0
    assert caught.value.detail['code']==('SEARCH_MODEL_RESPONSE_INVALID' if first_error=='invalid' else 'SEARCH_ACTIVE_BUDGET')


@pytest.mark.asyncio
async def test_provider_timeout_with_active_budget_is_not_a_normal_budget_stop():
    from fastapi import HTTPException
    from baoyan.modules.information_search import workflow_model
    from baoyan.modules.information_search.workflow_models import QueryPlan
    budget=workflow_model.Budget();calls=[]
    async def provider(*args):
        calls.append(True);raise TimeoutError('Provider deadline')
    with pytest.raises(HTTPException) as caught:
        await workflow_model.call('queries',{},'configured',QueryPlan,budget,provider)
    assert budget.remaining()>5 and len(calls)==2
    assert caught.value.detail['code']=='SEARCH_MODEL_RESPONSE_INVALID'


@pytest.mark.asyncio
async def test_active_deadline_during_second_document_keeps_first_card(tmp_path,monkeypatch):
    import asyncio,time
    from baoyan.modules.information_search import workflow_model
    entered=[];call=workflow_model.call
    async def deadline_on_second_call(stage,data,choice,schema,budget,*args,**kwargs):
        if stage=='assess' and len(entered)==1:
            # Arm the deadline after snapshot persistence and serialization work,
            # so slow storage cannot exhaust it before the second model starts.
            budget.active_seconds=time.monotonic()-budget.started+.2
        return await call(stage,data,choice,schema,budget,*args,**kwargs)
    monkeypatch.setattr(workflow_model,'call',deadline_on_second_call)
    class Deadline(Fixture):
        async def execute(self,*args,**kwargs):
            text='\n'.join(['x'*800]*400)
            return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='Interview material',url=f'https://example.edu.cn/{i}',read_status='readable',read_text=text) for i in range(2)],blocked_sources=[],points=[])])
        async def model(self,stage,data,choice,schema):
            answer=await super().model(stage,data,choice,schema)
            if stage=='interpret':answer['scope_patch']['goals.g1.platforms']={'value':['official'],'status':'explicit','source':data['source_turn_ref']}
            if stage=='assess':
                entered.append(True)
                for item in answer['items']:
                    item['evidence'][0]['quote']='';item.update(satisfies_goal=True,read_priority='low')
                if len(entered)>1:await asyncio.sleep(.5)
            return answer
    f=Deadline();owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        response=await client.post('/w/workflow/turns',json=body())
        assert len(entered)==2
        assert response.json()['state']=='completed' and len(response.json()['cards'])==1


@pytest.mark.asyncio
@pytest.mark.parametrize('mode',['repair','always_missing','unknown','conflict','no_scope'])
async def test_missing_required_hard_match_is_corrected_not_silently_dropped(tmp_path,mode):
    import json
    f=ReadingFixture('sufficient');original=f.model;assessments=[]
    async def judgments(stage,data,choice,schema):
        answer=await original(stage,data,choice,schema)
        if stage=='interpret' and mode=='no_scope':answer['scope_patch'].pop('goals.g1.content',None)
        if stage=='assess':
            assessments.append(True);item=answer['items'][0]
            if mode=='always_missing' or (mode=='repair' and len(assessments)==1):item['hard_match'].pop('content',None)
            elif mode in ('unknown','conflict'):item['hard_match']['content']=mode
            elif mode=='no_scope':item['hard_match']={}
        return answer
    f.model=judgments;owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        request=body();response=await client.post('/w/workflow/turns',json=request);result=response.json()
        if mode=='always_missing':
            assert result['state']=='failed' and result['cards']==[] and len(assessments)==2
            data=json.loads(runtime.store.turn('alice',request['task_id'],request['turn_id'])['data'])
            assert data['error_code']=='SEARCH_MODEL_RESPONSE_INVALID'
        else:
            assert result['state']=='completed'
            assert len(result['cards'])==(0 if mode in ('unknown','conflict') else 1)
            assert len(assessments)==(2 if mode=='repair' else 1)


@pytest.mark.asyncio
async def test_owner_wechat_feedback_and_progressive_body_work_in_same_turn(tmp_path):
    class Partner(ReadingFixture):
        async def model(self,stage,data,choice,schema):
            result=await super().model(stage,data,choice,schema)
            if stage=='interpret':
                for key,value in dict(platforms=['wechat'],school='Tianjin University',exclusions=['career talk']).items():
                    result['scope_patch']['goals.g1.'+key]=dict(value=value,status='explicit',source=data['source_turn_ref'])
            if stage=='queries':
                self.feedback_seen=data['personal_wechat_feedback']
                term=' mock enrichment' if self.feedback_seen.get('prefer') else ''
                result=dict(queries=[dict(goal_id='g1',platform='wechat',query='Tianjin University 2026 interview'+term)])
            return result
        async def execute(self,*args,**kwargs):
            result=await super().execute(*args,**kwargs)
            source=result.blocks[0].sources[0]
            source.platform='wechat';source.url='https://mp.weixin.qq.com/s/combined-probe'
            return result
    fixture=Partner('valuable_tail');owner,app,runtime=setup(tmp_path,fixture)
    runtime.feedback_reader=lambda key:{'prefer':['mock enrichment'],'reduce':[]} if key=='alice' else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        alice=body(question='WeChat Tianjin University 2026 interview')
        result=(await client.post('/w/workflow/turns',json=alice)).json()
        assert result['state']=='completed' and FACT in result['cards'][0]['summary']
        assert fixture.feedback_seen['prefer']==['mock enrichment']
        assert fixture.searches==[('alice','Tianjin University 2026 interview mock enrichment',['wechat'])]
        assert len(fixture.windows)==2 and 'p40' not in fixture.windows[0] and 'p40' in fixture.windows[1]
        owner[0]='bob'
        path=f"/w/workflow/tasks/{alice['task_id']}/turns/{alice['turn_id']}"
        assert (await client.get(path)).status_code==404
        baseline=(await client.post('/w/workflow/turns',json=body(question='WeChat Tianjin University 2026 interview'))).json()
        assert baseline['state']=='completed' and FACT in baseline['cards'][0]['summary']
        assert not fixture.feedback_seen.get('prefer')
        assert fixture.searches[-1]==('bob','Tianjin University 2026 interview',['wechat'])
