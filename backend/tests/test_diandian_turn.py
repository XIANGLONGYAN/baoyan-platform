import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4
import httpx
import pytest
from fastapi import APIRouter, FastAPI, Header

from baoyan.modules.information_search import diandian, diandian_turn
from baoyan.modules.information_search.workflow_store import WorkflowStore
from baoyan.web_sources import WebError


@pytest.mark.asyncio
async def test_real_turn_binding_idempotence_authorization_and_retry(tmp_path, monkeypatch):
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED','1')
    store=WorkflowStore(tmp_path/'workflow.sqlite')
    app=FastAPI()
    router=APIRouter()
    diandian_turn.install(router,store,lambda user=Header():user)
    app.include_router(router)
    task,turn=str(uuid4()),str(uuid4())
    question='厦门大学能源学院 AI for Science导师推荐'
    data={'raw_question':question,'scope':{'goals':[{'school':{'value':'厦门大学','status':'explicit'}}]},
          'platform_status':{'official':'completed','xiaohongshu':'partial'},'cards':[{'summary':'普通笔记不得当点点回答'}]}
    with store.db() as db:
        db.execute('INSERT INTO search_turns VALUES(?,?,?,?,?,?,?,?,?)',('alice',task,turn,'','','completed','',0,json.dumps(data)))
    url=f'/workflow/tasks/{task}/turns/{turn}/diandian'
    started=asyncio.Event()
    finish=asyncio.Event()
    calls=[]
    async def search(root,owner,prompt):
        assert owner=='alice' and question in prompt
        calls.append(prompt)
        if len(calls)==1:
            raise WebError('DIANDIAN_LOGIN_REQUIRED')
        started.set()
        await finish.wait()
        return {'answer':'点点本轮回复','references':[{'title':'原文','url':'https://example.edu.cn/info/1'}]}
    async def collect(record):
        return [SimpleNamespace(**r) for r in record['references']]
    monkeypatch.setattr(diandian,'search',search)
    monkeypatch.setattr(diandian,'collect_sources',collect)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',headers={'user':'alice'}) as client:
        assert (await client.get(url)).json()['status']=='not_started' and not calls
        assert (await client.post(url)).json()['reason']=='DIANDIAN_LOGIN_REQUIRED'
        assert (await client.post(url)).json()['answer']=='' and len(calls)==1
        pending=asyncio.create_task(client.post(url+'?retry=true'))
        await asyncio.wait_for(started.wait(),2)
        assert (await client.post(url)).json()['status']=='running'
        finish.set()
        answer=(await pending).json()
        assert answer['status']=='ready' and answer['answer']=='点点本轮回复'
        assert answer['references'][0]['url'].endswith('/info/1')
        assert (await client.post(url+'?retry=true')).json()==answer and len(calls)==2
        assert (await client.get(url,headers={'user':'bob'})).status_code==404
        with store.db() as db:
            data['platform_status']={'official':'completed'}
            db.execute('UPDATE search_turns SET data=?',(json.dumps(data),))
        assert (await client.post(url)).status_code==409


@pytest.mark.asyncio
async def test_planned_query_idempotence_partial_citations_and_owner_isolation(tmp_path,monkeypatch):
    from fastapi import HTTPException
    from baoyan.modules.information_search.workflow_models import TurnRequest
    store=WorkflowStore(tmp_path/'queries.sqlite')
    task,turn=uuid4(),uuid4()
    store.start('alice',TurnRequest(task_id=task,turn_id=turn,expected_scope_version=0,question='用户原题'))
    prompt='模型确定的本轮检索词'
    entered,finish=asyncio.Event(),asyncio.Event()
    calls=[]
    original='https://www.xiaohongshu.com/explore/'+'a'*24
    verified='https://www.xmu.edu.cn/info/111.htm'
    async def search(root,owner,query):
        calls.append((owner,query))
        entered.set()
        await finish.wait()
        return {'answer':'点点给出的本轮答案','references':[{'title':'原文需登录','url':original},
                {'title':'已读取官网原文','url':verified},{'title':'授权页','url':'https://www.xiaohongshu.com/website-login/error'}]}
    async def collect(record):
        return [SimpleNamespace(url=verified)]
    monkeypatch.setattr(diandian,'search',search)
    monkeypatch.setattr(diandian,'collect_sources',collect)
    async def run(owner,query):
        return await diandian_turn.query_for_workflow(owner,task,turn,query,store=store)
    pending=asyncio.create_task(run('alice',prompt))
    await asyncio.wait_for(entered.wait(),2)
    assert (await run('alice',prompt))['status']=='running'
    finish.set()
    answer=await pending
    assert answer['status']=='ready' and answer['answer']=='点点给出的本轮答案'
    assert [(r['url'],r['read_status']) for r in answer['references']]==[(original,'source_link'),(verified,'readable')]
    assert await run('alice',prompt)==answer and calls==[('alice',prompt)]
    with pytest.raises(HTTPException) as other:
        await run('bob',prompt)
    assert other.value.status_code==404 and len(calls)==1
    assert (await run('alice','同一轮的另一目标'))['status']=='ready' and len(calls)==2


@pytest.mark.asyncio
async def test_unread_clickable_citation_survives_reader_failure(monkeypatch):
    async def unavailable(record):
        raise TimeoutError()
    monkeypatch.setattr(diandian,'collect_sources',unavailable)
    original='https://energy.xmu.edu.cn/info/1509/17399.htm'
    answer,refs=await diandian_turn.cited_answer(dict(answer='点点回答',references=[dict(title='实际引用',url=original)]))
    assert answer=='点点回答' and refs[0].url==original and refs[0].read_status=='source_link'


@pytest.mark.asyncio
async def test_main_login_then_explicit_retry_reuses_ready_answer(tmp_path, monkeypatch):
    from baoyan.modules.information_search.workflow_models import TurnRequest
    store=WorkflowStore(tmp_path/'login.sqlite')
    task,turn=uuid4(),uuid4()
    store.start('reader',TurnRequest(task_id=task,turn_id=turn,expected_scope_version=0,question='第一轮问题'))
    monkeypatch.setenv('BAOYAN_LOCAL_DIANDIAN_OWNER','reader')
    calls=[]
    async def search(root,owner,query):
        calls.append(query)
        if len(calls)==1:
            raise WebError('DIANDIAN_LOGIN_REQUIRED')
        return {'answer':'授权后点点返回的回答','references':[{'title':'点点原文','url':'https://example.org/source/3'}]}
    async def collect(record):
        return []
    monkeypatch.setattr(diandian,'search',search)
    monkeypatch.setattr(diandian,'collect_sources',collect)
    async def query(retry=False):
        return await diandian_turn.query_for_workflow('reader',task,turn,'规划词',store=store,retry=retry)
    first=await query()
    assert first['reason']=='DIANDIAN_LOGIN_REQUIRED' and first['authorization_url'].endswith('/diandian/authorize')
    assert await query()==first and len(calls)==1
    ready=await query(True)
    assert ready['status']=='ready' and ready['references'][0]['read_status']=='source_link'
    assert await query(True)==ready and len(calls)==2


@pytest.mark.asyncio
async def test_login_window_reserved_for_explicit_same_owner_retry(tmp_path,monkeypatch):
    from unittest.mock import AsyncMock
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED','1')
    context=SimpleNamespace(pages=[object()])
    directory=diandian.owner_directory(tmp_path,'alice')
    monkeypatch.setitem(diandian._visible_contexts,directory,(None,context))
    check=AsyncMock()
    monkeypatch.setattr(diandian,'check_page',check)
    with pytest.raises(WebError) as scheduled:
        async with diandian.scheduled_context(tmp_path,'alice'):
            pytest.fail('Background job entered interactive login')
    assert scheduled.value.code=='DIANDIAN_AUTH_WINDOW_OPEN' and not check.called
    marker=diandian.USE_AUTH_WINDOW.set(True)
    try:
        async with diandian.scheduled_context(tmp_path,'alice') as actual:
            assert actual is context
        check.assert_awaited_once_with(context.pages[0])
        with pytest.raises(WebError) as other:
            async with diandian.scheduled_context(tmp_path,'bob'):
                pytest.fail('Other account entered interactive login')
        assert other.value.code=='DIANDIAN_LOGIN_REQUIRED'
    finally:
        diandian.USE_AUTH_WINDOW.reset(marker)


@pytest.mark.asyncio
@pytest.mark.parametrize(('message','code'),[
    ('安全限制 Account exception, please retry later 300011','DIANDIAN_ACCOUNT_RESTRICTED'),
    ('页面很长 ' * 500 + ' 错误码 300011','DIANDIAN_ACCOUNT_RESTRICTED'),
    ('当前网络存在风险','DIANDIAN_NETWORK_RESTRICTED'),
    ('平台授权服务错误','DIANDIAN_AUTHORIZATION_ERROR'),
])
async def test_official_login_error_categorized_by_visible_message(message,code):
    import re
    class Locator:
        def __init__(self,visible):
            self.first=self;self.visible=visible
        async def is_visible(self):
            return self.visible
    class Page:
        url='https://www.xiaohongshu.com/website-login/error'
        def get_by_text(self,pattern,**kwargs):
            return Locator(bool(re.search(pattern,message)))
    with pytest.raises(diandian.DiandianError) as error:
        await diandian.check_page(Page())
    assert str(error.value)==code
