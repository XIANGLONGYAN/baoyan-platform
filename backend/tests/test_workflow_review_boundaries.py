import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4
import httpx
import pytest
from test_search_workflow import Fixture, setup, body
from baoyan.modules.information_search.api import Source, SearchBlock, SearchResponse
from baoyan.modules.information_search import workflow_model


@pytest.mark.asyncio
@pytest.mark.parametrize('platform,other_goal,filters,change', [
    ('official', False, [], True), ('zhihu', False, [], False),
    ('official', True, [], False), ('official', False, ['限定条件'], False),
])
async def test_policy_retry_only_diversifies_the_same_unfiltered_official_goal(
    monkeypatch, platform, other_goal, filters, change
):
    from baoyan.modules.information_search.workflow_runtime import Query, QueryPlan, Workflow

    question = '合成大学 2027年 接收推免生 申请条件'
    query = Query(platform=platform, goal_id='g1', query=question, post_filters=filters)
    previous = dict(query.model_dump(), goal_id='g2' if other_goal else 'g1', query=question + ' 通知')

    async def plan(*args, validator, **kwargs):
        proposal = QueryPlan(queries=[query])
        validator(proposal)
        return proposal

    monkeypatch.setattr(workflow_model, 'call', plan)
    runtime = SimpleNamespace(store=SimpleNamespace(recent=lambda *args: []), runner=None, feedback_reader=None)
    request = SimpleNamespace(task_id='task', question=question, model_choice='deepseek-flash')
    goal = dict(goal_id='g1', school=dict(value='合成大学'), department=dict(value=''))
    result = await Workflow._plan(runtime, request, [goal], [platform], dict(owner_for_links='test'),
                                  [previous], {}, 1, None)
    assert len(result) == 1
    assert result[0].query == ('合成大学 2027 接收推免生 工作办法 申请条件' if change else question)
    assert result[0].post_filters == filters


@pytest.mark.asyncio
@pytest.mark.parametrize('code',['SEARCH_CONTEXT_BUDGET','SEARCH_ACTIVE_BUDGET'])
async def test_second_document_expansion_budget_keeps_first_card(tmp_path,monkeypatch,code):
    from fastapi import HTTPException
    f=Fixture();original=f.model
    async def runner(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':result['scope_patch']['goals.g1.platforms']=dict(value=['official'],status='explicit',source=data['source_turn_ref'])
        if stage=='assess':
            if len(data['documents_with_paragraph_ids'])==1:raise HTTPException(422,detail={'code':code})
            result['items'][0].update(satisfies_goal=True)
            result['items'][1].update(read_priority='high',coverage='partial',satisfies_goal=False,next_read_segments=['p11'])
        return result
    f.model=runner;owner,app,runtime=setup(tmp_path,f)
    async def execute(*args,**kwargs):
        sources=[Source(platform='official',title=str(i),url=f'https://example.edu.cn/{i}',read_status='readable',read_text='\n'.join(['A'*800]*11)) for i in range(2)]
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=sources,points=[],blocked_sources=[])])
    runtime.execute=execute
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        result=(await c.post('/w/workflow/turns',json=body())).json()
        assert result['state']=='completed' and len(result['cards'])==2


@pytest.mark.asyncio
@pytest.mark.parametrize('mode',['exhausted','cancel_before','cancel_during','timeout','provider_timeout'])
async def test_recovery_read_obeys_budget_and_persistent_cancel(tmp_path,mode):
    f=Fixture();owner,app,runtime=setup(tmp_path,f)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();await c.post('/w/workflow/turns',json=request)
        identifier=uuid4().hex;task,turn=request['task_id'],request['turn_id'];route=f'/w/workflow/tasks/{task}/turns/{turn}'
        row=runtime.store.turn('alice',task,turn);data=json.loads(row['data'])
        data.update(recovery_tasks=[identifier],recovery_contexts={identifier:{'goal_id':'g1','query':'same'}})
        if mode=='exhausted':data['budget']['active_used']=91
        if mode=='timeout':data['budget']['active_used']=89.9
        with runtime.store.db() as db:db.execute('UPDATE search_turns SET data=? WHERE id=?',(json.dumps(data),turn))
        runtime.tasks=SimpleNamespace(get=lambda identifier,owner:SimpleNamespace(status='succeeded',error=None,request=SimpleNamespace(keywords=['same'])))
        reads=[];cancelled=asyncio.Event();started=asyncio.Event()
        async def slow(*args,**kwargs):
            reads.append(1);started.set()
            try:
                if mode=='provider_timeout':raise TimeoutError('Provider timed out')
                await asyncio.sleep(10)
            finally:cancelled.set()
        runtime.execute=slow
        if mode=='cancel_before':
            claim=runtime.store.claim_recovery
            def cancel_on_claim(*args):
                value=claim(*args);runtime.store.cancel(*args);return value
            runtime.store.claim_recovery=cancel_on_claim
        pending=asyncio.create_task(c.post(route+'/recover',json={'task_id':identifier}))
        if mode=='cancel_during':
            await asyncio.wait_for(started.wait(),1)
            assert (await c.delete(route)).status_code==204
        done,_=await asyncio.wait({pending},timeout=.5)
        if pending not in done:
            pending.cancel()
            await asyncio.gather(pending,return_exceptions=True)
            pytest.fail('Recovery still waiting after budget/cancellation; caller did not cancel it')
        response=pending.result()
        assert response.status_code==(502 if mode=='provider_timeout' else 409 if mode.startswith('cancel') else 422)
        if mode=='provider_timeout':assert response.json()['detail']['code']=='SEARCH_SOURCE_TIMEOUT'
        if mode in ('exhausted','cancel_before'):assert reads==[]
        else:assert reads==[1] and cancelled.is_set()
        after=runtime.store.turn('alice',task,turn)
        assert json.loads(after['data'])['recovery_tasks']==[identifier]
        assert after['state']==('cancelled' if mode.startswith('cancel') else 'completed')


@pytest.mark.asyncio
@pytest.mark.parametrize('incorrect_complete',[False,True])
async def test_truncated_source_never_becomes_complete_when_snapshot_is_consumed(tmp_path,incorrect_complete):
    f=Fixture();original=f.model;seen=[]
    async def execute(*args,**kwargs):
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[Source(platform='official',title='public',url='https://example.edu.cn/a',read_status='readable',read_text='verified positive body',text_truncated=True)],points=[],blocked_sources=[])])
    async def runner(stage,data,choice,schema):
        result=await original(stage,data,choice,schema)
        if stage=='interpret':result['scope_patch']['goals.g1.platforms']=dict(value=['official'],status='explicit',source=data['source_turn_ref'])
        if stage=='assess':
            view=data['documents_with_paragraph_ids'][0];seen.append(data)
            assert view['text_truncated'] is True and not view['has_unread']
            assert data['body_read_status'][view['doc_id']]=='truncated'
            result['items'][0].update(coverage='complete' if incorrect_complete and len(seen)==1 else 'truncated',satisfies_goal=True)
        return result
    f.execute=execute;f.model=runner;owner,app,runtime=setup(tmp_path,f)
    from baoyan.modules.xiaohongshu.library.store import LibraryStore
    from baoyan.modules.information_search.topic import saved_pages
    runtime.library=LibraryStore(tmp_path/'library.sqlite');runtime.library.init()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        request=body();result=(await c.post('/w/workflow/turns',json=request)).json()
        assert result['state']=='completed' and len(result['cards'])==1
        assert result['cards'][0]['text_truncated'] is True
        data=json.loads(runtime.store.turn('alice',request['task_id'],request['turn_id'])['data'])
        assert data['documents'][0]['text_truncated'] is True and len(seen)==(2 if incorrect_complete else 1)
        route=f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}/cards/{result['cards'][0]['doc_id']}"
        # Browser-submitted metadata is not authoritative; use the server document.
        saved=(await c.post(route,json={'text_truncated':False})).json()
        reopened=LibraryStore(runtime.library.path)
        assert reopened.get('alice',saved['id']).snapshot.text_truncated is True
        cached,=list(saved_pages(reopened,'alice','',['official']))
        assert cached.source.text_truncated is True
        assert list(saved_pages(reopened,'bob','',['official']))==[]


@pytest.mark.asyncio
@pytest.mark.parametrize('upstream_cut',[False,True])
async def test_truncation_survives_official_xhs_queue_and_source_boundaries(monkeypatch,upstream_cut):
    from test_information_search_official import setup_search
    from test_information_search_xhs import Connector,card,detail
    from baoyan.modules.information_search import official,xhs,xhs_queue
    from baoyan.modules.information_search.api import build_block
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest
    url='https://cs.tju.edu.cn/notice/2026.htm'
    title='天津大学计算机学院2026年夏令营通知'
    async def browser(address):
        return dict(url=address,title=title,text='天津大学计算机学院2026年夏令营报名材料研究计划。'+('背景正文。'*4000),text_truncated=upstream_cut)
    setup_search(monkeypatch,[dict(url=url,title=title)],browser)
    records=await official.search_official('alice',title)
    assert records and records[0]['text_truncated'] is True
    token=official.WORKFLOW_READ_ALL.set(True)
    try:
        full=await official.search_official('alice',title)
        assert full[0]['text_truncated']==upstream_cut and len(full[0]['read_text'])>18000
    finally:official.WORKFLOW_READ_ALL.reset(token)
    note='a'*24;value=detail(note,'面试经验正文。'*2500)
    value['data']['text_truncated']=upstream_cut
    records=await xhs.search_xhs('alice','面试',connector_factory=lambda:Connector([card(note,'面试')],{'opaque-'+note:value}))
    assert records[0]['text_truncated'] is True
    token=official.WORKFLOW_READ_ALL.set(True)
    try:
        full=await xhs.search_xhs('alice','面试',connector_factory=lambda:Connector([card(note,'面试')],{'opaque-'+note:value}))
        assert full[0]['text_truncated']==upstream_cut and len(full[0]['read_text'])>12000
    finally:official.WORKFLOW_READ_ALL.reset(token)
    async def acquired(*args):return records
    monkeypatch.setattr(xhs_queue,'search_xhs',acquired)
    async def progress(*args):pass
    outcome=await xhs_queue.run_evidence_task(ResearchRequest(mode='collect',keywords=['面试']),on_progress=progress,owner='alice')
    assert outcome.result.sources[0].text_truncated is True
    record=SimpleNamespace(result=outcome.result,error=None,status='succeeded',request=SimpleNamespace(keywords=['面试']))
    roundtrip=xhs_queue.evidence_records(record)
    assert roundtrip[0]['text_truncated'] is True
    async def replay(*args):return roundtrip
    token=official.WORKFLOW_READ_ALL.set(True)
    try:
        block=await build_block('alice',replay,'面试',None,platforms=['xiaohongshu'])
        assert block.sources[0].text_truncated is True
    finally:official.WORKFLOW_READ_ALL.reset(token)


@pytest.mark.parametrize('upstream_cut,text_size',[(False,12001),(True,100),(False,100)])
def test_old_library_snapshot_clipping_remains_visible(tmp_path,upstream_cut,text_size):
    from datetime import datetime,timezone
    from baoyan.modules.xiaohongshu.library.store import LibraryStore
    from baoyan.modules.information_search.topic import saved_pages
    library=LibraryStore(tmp_path/'saved.sqlite');library.init()
    fetched=datetime.now(timezone.utc).isoformat()
    snapshot=dict(title='interview',text='A'*text_size,text_truncated=upstream_cut,url='https://example.edu.cn/article',fetched_at=fetched)
    with library.db() as db:
        db.execute('INSERT INTO information_items VALUES(?,?,?,?,?,1,1,?,?,?,?,?)',('id','alice','link:id','official',json.dumps(snapshot),'[]','','',fetched,fetched))
    source,=list(saved_pages(library,'alice','',['official']))
    assert source.source.text_truncated==(upstream_cut or text_size>12000)
    assert len(source.source.read_text)==min(12000,text_size)
    assert list(saved_pages(library,'bob','',['official']))==[]


@pytest.mark.asyncio
@pytest.mark.parametrize('provider_timeout',[False,True])
async def test_coarse_clock_outer_timeout_is_distinct_from_provider_timeout(provider_timeout):
    from fastapi import HTTPException
    from baoyan.modules.information_search.workflow_models import QueryPlan
    class CoarseClock(workflow_model.Budget):
        def remaining(self):return max(0,.04-self.active_used)
    budget=CoarseClock(active_seconds=.04);calls=[]
    async def runner(*args):
        calls.append(1)
        if provider_timeout:raise TimeoutError('Provider timer') from asyncio.CancelledError()
        await asyncio.sleep(.2)
        return dict(queries=[])
    with pytest.raises(HTTPException) as caught:
        await workflow_model.call('queries',{},'configured',QueryPlan,budget,runner)
    assert caught.value.detail['code']==('SEARCH_MODEL_RESPONSE_INVALID' if provider_timeout else 'SEARCH_ACTIVE_BUDGET')
    assert (budget.remaining()>0)==provider_timeout
    assert len(calls)==(2 if provider_timeout else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize('count',[1,2])
@pytest.mark.parametrize('stop',['active','context','invalid'])
async def test_optional_expansion_keeps_last_valid_window_and_other_assessed_docs(tmp_path,monkeypatch,count,stop):
    from fastapi import HTTPException
    import time
    f=Fixture();original=f.model;assessments=[];wait=workflow_model.Budget.wait
    async def model(stage,data,choice,schema):
        if stage=='assess':
            assessments.append(data)
            if len(assessments)==2:
                if stop=='active':await asyncio.sleep(.2)
                raise HTTPException(422 if stop=='context' else 502,detail={'code':'SEARCH_CONTEXT_BUDGET' if stop=='context' else 'SEARCH_MODEL_RESPONSE_INVALID'})
        result=await original(stage,data,choice,schema)
        if stage=='interpret':result['scope_patch']['goals.g1.platforms']=dict(value=['official'],status='explicit',source=data['source_turn_ref'])
        if stage=='assess':
            view=data['documents_with_paragraph_ids'][0]
            result['items'][0].update(read_priority='high',coverage='partial',satisfies_goal=False,next_read_segments=[view['unread_segments'][-1]['paragraph_id']])
        return result
    async def deadline(budget,awaitable,timeout=25):
        if stop=='active' and len(assessments)==1:
            budget.active_seconds=time.monotonic()-budget.started+.05
        return await wait(budget,awaitable,timeout)
    monkeypatch.setattr(workflow_model.Budget,'wait',deadline)
    f.model=model;owner,app,runtime=setup(tmp_path,f)
    async def execute(*args,**kwargs):
        sources=[Source(platform='official',title=str(i),url=f'https://example.edu.cn/{i}',read_status='readable',read_text='\n'.join(['verified interview facts '+('A'*775)]*11)) for i in range(count)]
        return SearchResponse(blocks=[SearchBlock(status='evidence',sources=sources,points=[],blocked_sources=[])])
    runtime.execute=execute
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body())).json()
        assert len(assessments)==2
        if stop=='invalid':assert result['state']=='failed' and result['cards']==[]
        else:
            assert result['state']=='completed' and len(result['cards'])==count
            assert all(card['summary']=='Evidence-based material' for card in result['cards'])


@pytest.mark.asyncio
async def test_original_wechat_adapter_preserves_tail_for_workflow_and_marks_legacy_clipping(monkeypatch):
    from unittest.mock import AsyncMock
    from baoyan.modules.information_search.api import build_block
    from baoyan.modules.information_search.official import WORKFLOW_READ_ALL
    from baoyan.modules.message_sources import wechat_search,wechat
    url='https://mp.weixin.qq.com/s/synthetic-article'
    tail='FINAL_RECOMMENDATION'
    text='admissions: '+('x'*13500)+tail
    monkeypatch.setattr(wechat_search.NativeSettings,'from_env',lambda:object())
    monkeypatch.setattr(wechat_search.NativeWeb,'search',AsyncMock(return_value=[dict(title='Synthetic admissions',url=url)]))
    reads=[]
    def read_article(address,**kwargs):
        reads.append(address)
        return dict(title='Synthetic admissions',publisher='Publisher',publisher_id='',publisher_alias='',text=text)
    monkeypatch.setattr(wechat,'read_article',read_article)
    before=await build_block('alice',None,'admissions',None,platforms=['wechat'])
    assert len(before.sources[0].read_text)==12000 and before.sources[0].text_truncated is True
    token=WORKFLOW_READ_ALL.set(True)
    try:
        full=await build_block('alice',None,'admissions',None,platforms=['wechat'])
        assert full.sources[0].read_text.endswith(tail) and not full.sources[0].text_truncated
        assert reads==[url,url]  # One normal article read per request, no special tail request.
    finally:WORKFLOW_READ_ALL.reset(token)


def test_complementary_plans_keep_one_query_without_losing_second_intent():
    from baoyan.modules.information_search.workflow_models import Query
    from baoyan.modules.information_search.workflow_runtime import combine_keyword_queries

    def query(text, platform='official', **kwargs):
        return Query(goal_id='g1', platform=platform, query=text, **kwargs)

    first = query('浙江大学 化工学院 徐文彬')
    second = query('浙江大学 化工学院 AI for Science 导师')
    url = 'https://example.edu.cn/faculty'
    direct = query('主页', source_url=url)
    zhihu = query('徐文彬 评价', 'zhihu')
    result = combine_keyword_queries([first, second, direct, zhihu], {url}, False)
    assert [item.query for item in result] == ['浙江大学 化工学院 徐文彬 AI for Science 导师', '主页', '徐文彬 评价']
    assert result[1].source_url == url
    assert [item.platform for item in result] == ['official', 'official', 'zhihu']
    import pytest
    with pytest.raises(ValueError):
        combine_keyword_queries([first, query('导师', post_filters=['2027'])], set(), False)
    with pytest.raises(ValueError):
        combine_keyword_queries([query('甲' * 60), query('乙' * 60)], set(), False)
