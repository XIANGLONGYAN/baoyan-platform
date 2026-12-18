import asyncio
import httpx
import pytest
from test_search_workflow import Fixture, body, setup
from baoyan.modules.information_search import diandian_turn


def successful_merge(fixture):
    original = fixture.model
    merged = []

    async def run(stage, data, choice, schema):
        if stage != 'compose' or 'existing_cited_answers' not in data:
            return await original(stage, data, choice, schema)
        sources = data['approved_materials']
        merged.append({m['platform'] for m in sources})
        refs = [dict(doc_id=m['doc_id'], evidence_id=m.get('references', m.get('evidence'))[0]['evidence_id'])
                for m in sources]
        return dict(answer_blocks=[dict(goal_id='g1', text='本轮材料已合并。', citations=refs)])

    fixture.model = run
    return merged


@pytest.mark.asyncio
async def test_mode_is_pinned_notes_never_called_and_retry_keeps_other_sources(tmp_path,monkeypatch):
    fixture=Fixture()
    fixture.ask=True
    merged=successful_merge(fixture)
    owner,app,runtime=setup(tmp_path,fixture)
    calls=[]
    async def query(owner,task,turn,question,*,store,retry=False):
        calls.append((owner,question,retry))
        if not retry:
            return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')
        return dict(status='ready', answer='该校学生建议先了解各实验室项目。',
                    references=[{'title':'已列参考笔记','url':'https://www.xiaohongshu.com/explore/example','read_status':'source_link'}])
    monkeypatch.setattr(diandian_turn,'query_for_workflow',query)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    req=body(question='original')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        v=(await c.post('/w/workflow/turns',json=req)).json()
        assert v['xhs_search_mode']=='diandian'
        monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','notes')
        url=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
        v=(await c.post(url+'/confirm',json={'confirmations':[{'field':q['field'],'value':'','skipped':True} for q in v['questions']]})).json()
        assert v['state']=='completed' and len(calls)==1
        assert 'original' in calls[0][1] and 'public interview' in calls[0][1]
        assert all('xiaohongshu' not in sources for _,_,sources in fixture.searches)
        assert v['platform_reasons']['xiaohongshu']=='DIANDIAN_LOGIN_REQUIRED'
        original_cards=v['cards']
        assert not merged
        owner[0]='other'
        assert (await c.post(url+'/diandian/retry')).status_code==404
        owner[0]='alice'
        v=(await c.post(url+'/diandian/retry')).json()
        assert v['cards']==original_cards and v['platform_status']['xiaohongshu']=='completed'
        assert len(calls)==2 and calls[-1][2]
        assert len(merged) == 1 and 'xiaohongshu' in merged[0]
        assert v['answer_blocks'][0]['text'] == '本轮材料已合并。'
        assert any(c['url'].endswith('/example') for b in v['answer_blocks'] for c in b['citations'])
        assert v['diandian_reports'][0]['references'][0]['read_status']=='source_link'
        assert (await c.get(url)).json()['diandian_reports']==v['diandian_reports']
        await c.post(url+'/diandian/retry')
        assert len(calls)==2


@pytest.mark.asyncio
async def test_cancel_running_diandian_query(tmp_path,monkeypatch):
    fixture=Fixture()
    owner,app,runtime=setup(tmp_path,fixture)
    started,stopped=asyncio.Event(),asyncio.Event()
    async def query(*args,**kwargs):
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            stopped.set()
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    monkeypatch.setattr(diandian_turn,'query_for_workflow',query)
    req=body()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        running=asyncio.create_task(c.post('/w/workflow/turns',json=req))
        await asyncio.wait_for(started.wait(),5)
        url=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
        assert (await c.delete(url)).status_code==204
        assert (await asyncio.wait_for(running,5)).json()['state']=='cancelled'
        assert stopped.is_set()
        assert (await c.get(url)).json()['diandian_reports']==[]

@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['complete', 'omitted', 'invalid', 'wrong_goal', 'missing_new'])
async def test_ready_report_is_composed_with_the_other_sources(tmp_path,monkeypatch,mode):
    fixture=Fixture()
    _,app,runtime=setup(tmp_path,fixture)
    called=[]
    async def query(owner,task,turn,question,*,store,retry=False):
        called.append(question)
        return dict(status='ready',answer='点点答复',references=[{'url':'https://www.xiaohongshu.com/explore/verified','title':'平台列出的笔记'}])
    prior = []
    async def model(stage,data,choice,schema):
        if stage == 'queries' and mode != 'complete':
            return dict(queries=[dict(goal_id='g1', platform=p, query='public interview')
                                 for p in ('official', 'xiaohongshu')])
        if stage=='compose' and 'existing_cited_answers' in data:
            instructions = data['coverage_summary']['instructions']
            assert '先写有校方原文支持的要点' in instructions and '不能写成官网要求' in instructions
            prior.append(data['existing_cited_answers'][0])
            official=data['existing_cited_answers'][0]['citations']
            assert all(set(ref) == {'doc_id', 'evidence_id'} for ref in official)
            reference=data['approved_materials'][0]['references'][0]
            if mode != 'complete':
                refs = official if mode == 'missing_new' else [dict(reference)]
                if mode == 'invalid':
                    refs.append(dict(reference, evidence_id='fabricated'))
                return dict(answer_blocks=[dict(goal_id='g2' if mode=='wrong_goal' else 'g1',
                    text='有同学建议先看历年材料。', citations=refs)])
            return {'answer_blocks':[{'goal_id':'g1','text':'官网与小红书的综合结果。','citations':[ *official,reference]}]}
        return await fixture.model(stage,data,choice,schema)
    runtime.runner=model
    monkeypatch.setattr(diandian_turn,'query_for_workflow',query)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        req = body() if mode == 'complete' else body(question='只查官网和小红书，找面试经历。')
        v=(await c.post('/w/workflow/turns',json=req)).json()
        assert v['state']=='completed' and len(called)==1
        if mode != 'complete':
            assert prior
            restored = next(b for b in v['answer_blocks'] if b['text']==prior[0]['text'])
            assert all(not c['url'].endswith('/verified') for c in restored['citations'])
            new = [b for b in v['answer_blocks'] if b['text']=='有同学建议先看历年材料。']
            assert len(new) == int(mode=='omitted')
            if new:
                assert v['answer_blocks'].index(restored) < v['answer_blocks'].index(new[0])
                assert len(prior)==1 and [c['url'] for c in new[0]['citations']] == [
                    'https://www.xiaohongshu.com/explore/verified']
                path=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
                assert (await c.get(path)).json()['answer_blocks']==v['answer_blocks']
            return
        assert len(v['answer_blocks'])==1
        b=v['answer_blocks'][0]
        assert b['text']=='官网与小红书的综合结果。'
        assert any(c['url'].endswith('/verified') for c in b['citations'])
        assert all('xiaohongshu' not in sources for _,_,sources in fixture.searches)

@pytest.mark.asyncio
async def test_authorization_receipt_is_visible_while_other_source_is_still_searching(tmp_path,monkeypatch):
    fixture = Fixture()
    release=asyncio.Event()
    entered=asyncio.Event()
    ordinary=fixture.execute
    async def slow_source(payload,owner,**kwargs):
        entered.set()
        await release.wait()
        return await ordinary(payload,owner,**kwargs)
    fixture.execute=slow_source
    _,app,_=setup(tmp_path,fixture)
    async def login(*args,**kwargs):
        return dict(status='unavailable',reason='DIANDIAN_LOGIN_REQUIRED',authorization_url='/auth/diandian')
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE','diandian')
    monkeypatch.setattr(diandian_turn,'query_for_workflow',login)
    req=body(question='请结合官网和小红书检索')
    path=f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        pending=asyncio.create_task(c.post('/w/workflow/turns',json=req))
        try:
            await asyncio.wait_for(entered.wait(),3)
            async with asyncio.timeout(3):
                while True:
                    v=(await c.get(path)).json()
                    if v['diandian_reports']:break
                    await asyncio.sleep(.02)
            assert not pending.done() and v['state']=='searching'
            assert v['diandian_reports'][0]['authorization_url']=='/auth/diandian'
            assert v['platform_reasons']['xiaohongshu']=='DIANDIAN_LOGIN_REQUIRED'
        finally:
            release.set()
            await pending


@pytest.mark.asyncio
async def test_checked_links_appear_before_slow_source_and_survive_timeout(tmp_path, monkeypatch):
    from baoyan.modules.information_search import workflow_model

    fixture = Fixture()
    fixture.cache_sufficient = True
    merged = successful_merge(fixture)
    _, app, _ = setup(tmp_path, fixture)
    original_budget = workflow_model.Budget
    stopped = asyncio.Event()

    class ShortBudget(original_budget):
        def __init__(self, data=None, active_seconds=90, *, before_call=None):
            super().__init__(data, active_seconds=1.25 if active_seconds == 90 else active_seconds,
                             before_call=before_call)

    async def slow_query(*args, retry=False, **kwargs):
        if retry:
            return {'status': 'ready', 'answer': '本轮找到了原文。',
                    'references': [{'url': 'https://www.xiaohongshu.com/explore/verified', 'title': '小红书原文'}]}
        try:
            await asyncio.sleep(15)
        finally:
            stopped.set()

    monkeypatch.setattr(workflow_model, 'Budget', ShortBudget)
    monkeypatch.setattr(diandian_turn, 'query_for_workflow', slow_query)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    req = body(question='请结合官网和小红书检索')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        pending = asyncio.create_task(client.post('/w/workflow/turns', json=req))
        async with asyncio.timeout(4):
            while True:
                response = await client.get(path)
                live = response.json()
                if live.get('checked_source_links'):
                    break
                assert not pending.done()
                await asyncio.sleep(.02)
        assert live['state'] == 'composing' and not pending.done()
        assert not live['cards'] and not live['answer_blocks']
        assert all(link['url'].startswith('https://cs.tju.edu.cn/') for link in live['checked_source_links'])
        final = (await asyncio.wait_for(pending, 4)).json()
        assert final['state'] == 'completed' and stopped.is_set()
        assert final['platform_status']['xiaohongshu'] == 'unavailable'
        assert final['platform_reasons']['xiaohongshu'] == 'DIANDIAN_TIMEOUT'
        assert final['cards'] and final['answer_blocks'] and not final['checked_source_links']
        assert (await client.get(path)).json() == final
        searches = list(fixture.searches)
        restored = (await client.post(path + '/diandian/retry')).json()
        assert restored['platform_status']['xiaohongshu'] == 'completed'
        assert len(merged) == 1 and 'xiaohongshu' in merged[0]
        assert restored['answer_blocks'][0]['text'] == '本轮材料已合并。'
        assert restored['cards'] == final['cards'] and fixture.searches == searches


@pytest.mark.asyncio
@pytest.mark.parametrize('retry', [False, True])
async def test_reference_index_survives_submit_retry_and_readback(tmp_path, monkeypatch, retry):
    fixture = Fixture()
    fixture.ask = True
    merged = successful_merge(fixture)
    owner, app, runtime = setup(tmp_path, fixture)
    calls = []
    ready = dict(status='ready', answer='该校学生建议先了解各实验室项目。',
                 references=[{'title': '第二条参考笔记', 'url': 'https://www.xiaohongshu.com/explore/second',
                              'read_status': 'source_link', 'index': 2}])

    initial_ready = not retry

    async def query(owner, task, turn, question, *, store, retry=False):
        calls.append(retry)
        if not retry and not initial_ready:
            return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')
        return ready

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', query)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    req = body(question='original')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
        v = (await c.post('/w/workflow/turns', json=req)).json()
        url = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
        v = (await c.post(url + '/confirm', json={'confirmations': [
            {'field': q['field'], 'value': '', 'skipped': True} for q in v['questions']]})).json()
        if retry:
            assert v['state'] == 'completed' and v['platform_reasons']['xiaohongshu'] == 'DIANDIAN_LOGIN_REQUIRED'
            assert not merged
            v = (await c.post(url + '/diandian/retry')).json()
            assert len(merged) == 1
        assert v['state'] == 'completed' and len(merged) == 1
        report = v['diandian_reports'][0]
        assert report['status'] == 'ready' and report['references'][0]['index'] == 2
        citation = next(c for b in v['answer_blocks'] for c in b['citations'] if c['url'].endswith('/second'))
        assert citation['evidence_id'] == 'r2'
        readback = (await c.get(url)).json()
        assert readback['diandian_reports'][0]['references'][0]['index'] == 2
        assert any(c['evidence_id'] == 'r2' for b in readback['answer_blocks'] for c in b['citations'])
