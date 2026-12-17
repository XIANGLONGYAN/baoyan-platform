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
    monkeypatch.setitem(diandian._visible_contexts,directory,diandian._LoginWindow(None, context))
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
async def test_active_window_requires_official_origin_account_and_no_challenge(tmp_path,monkeypatch):
    from unittest.mock import AsyncMock
    profile = SimpleNamespace(is_visible=AsyncMock(return_value=False))
    page = SimpleNamespace(url='https://www.xiaohongshu.com/ai_chat',
                           locator=lambda selector: SimpleNamespace(first=profile), is_closed=lambda:False)
    context=SimpleNamespace(pages=[page])
    monkeypatch.setitem(diandian._visible_contexts,diandian.owner_directory(tmp_path,'alice'),
                        diandian._LoginWindow(None, context))
    check=AsyncMock()
    monkeypatch.setattr(diandian,'check_page',check)
    assert not await diandian.authorization_state(tmp_path,'alice')
    profile.is_visible.return_value=True
    assert await diandian.authorization_state(tmp_path,'alice')
    window = diandian._visible_contexts[diandian.owner_directory(tmp_path, 'alice')]
    check.side_effect = TimeoutError()
    assert not await diandian.authorization_state(tmp_path, 'alice')
    assert window.confirmed
    check.side_effect = None
    assert not await diandian.authorization_state(tmp_path,'bob')
    page.url='https://www.xiaohongshu.com.example.net/'
    assert not await diandian.authorization_state(tmp_path,'alice')
    assert not window.confirmed
    page.url='https://www.xiaohongshu.com/ai_chat'
    assert await diandian.authorization_state(tmp_path, 'alice')
    check.side_effect=diandian.DiandianError('DIANDIAN_VERIFICATION_REQUIRED')
    assert not await diandian.authorization_state(tmp_path,'alice')
    assert not window.confirmed


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', [
    'confirmed_then_close', 'unconfirmed', 'captcha', 'qr_before_confirmation',
    'qr_before_search', 'qr_during_search', 'qr_after_no_seed', 'reopen_same_window',
])
async def test_confirmed_window_only_supersedes_the_snapshot_present_at_open(tmp_path, monkeypatch, scenario):
    """The login and browser are test doubles. No real credentials or sites are involved."""
    from unittest.mock import AsyncMock, Mock

    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    root, collector = tmp_path / 'profiles', tmp_path / 'collector'
    monkeypatch.setenv('XHS_SESSION_ROOT', str(collector))
    path = diandian.owner_directory(collector, 'alice') / 'cookies.json'
    path.parent.mkdir(parents=True)
    sample = {'name': 'fixture', 'value': 'older_fixture', 'domain': '.xiaohongshu.com', 'path': '/'}
    newer = {**sample, 'value': 'later_scan_fixture'}
    if scenario != 'qr_after_no_seed':
        path.write_text(json.dumps([sample]), encoding='utf8')
    _, initial = diandian.session_revision('alice')
    page = SimpleNamespace(
        url='https://www.xiaohongshu.com/ai_chat', goto=AsyncMock(), is_closed=lambda: False,
        locator=lambda _selector: SimpleNamespace(first=SimpleNamespace(
            is_visible=AsyncMock(return_value=scenario != 'unconfirmed'))),
    )
    context = SimpleNamespace(pages=[page], on=Mock(), add_cookies=AsyncMock(), close=AsyncMock(),
                              set_default_timeout=Mock(), set_default_navigation_timeout=Mock())
    stopped = asyncio.Event()
    driver = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=AsyncMock(return_value=context)),
                             stop=AsyncMock(side_effect=stopped.set))

    class Browser:
        start = AsyncMock(return_value=driver)

        async def __aenter__(self):
            return driver

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr('playwright.async_api.async_playwright', Browser)
    monkeypatch.setattr(diandian, 'browser_executable', lambda: None)
    monkeypatch.setattr(diandian, '_visible_contexts', {})
    check = AsyncMock()
    if scenario == 'captcha':
        check.side_effect = diandian.DiandianError('DIANDIAN_VERIFICATION_REQUIRED')
    monkeypatch.setattr(diandian, 'check_page', check)
    directory = diandian.owner_directory(root, 'alice')
    marker = directory / '.workbench-session-revision'
    confirmed = []
    assert await diandian.open_authorization(root, 'alice', on_confirmed_close=confirmed.append) == 'opened'
    assert not marker.exists()
    assert not await diandian.authorization_state(root, 'bob')
    if scenario in ('qr_before_confirmation', 'reopen_same_window'):
        path.write_text(json.dumps([newer]), encoding='utf8')
    if scenario == 'reopen_same_window':
        assert await diandian.open_authorization(root, 'alice') == 'opened'
        driver.chromium.launch_persistent_context.assert_awaited_once()
    assert await diandian.authorization_state(root, 'alice') == (scenario not in ('unconfirmed', 'captcha'))
    if scenario in ('qr_before_search', 'qr_after_no_seed'):
        path.write_text(json.dumps([newer]), encoding='utf8')
    if scenario in ('qr_before_search', 'qr_during_search', 'qr_after_no_seed', 'reopen_same_window'):
        active = diandian.USE_AUTH_WINDOW.set(True)
        try:
            async with diandian.scheduled_context(root, 'alice'):
                if scenario == 'qr_during_search':
                    path.write_text(json.dumps([newer]), encoding='utf8')
        finally:
            diandian.USE_AUTH_WINDOW.reset(active)
    with pytest.raises(WebError, match='DIANDIAN_AUTH_WINDOW_OPEN'):
        async with diandian.scheduled_context(root, 'alice'):
            pytest.fail('An unattended job cannot use the visible login window')
    if diandian.os.name == 'nt':
        # Huey runs in a different process and sees no in-memory login tabs.
        with monkeypatch.context() as worker:
            worker.setattr(diandian, '_visible_contexts', {})
            assert diandian.visible_profile_in_use(directory)
            assert not diandian.visible_profile_in_use(diandian.owner_directory(root, 'bob'))
            with pytest.raises(WebError, match='DIANDIAN_AUTH_WINDOW_OPEN'):
                async with diandian.scheduled_context(root, 'alice'):
                    pytest.fail('The worker must not launch Edge against an occupied profile')
    event, close = context.on.call_args.args
    assert event == 'close'
    assert not confirmed
    close(context)
    await asyncio.wait_for(stopped.wait(), timeout=3)
    if scenario not in ('unconfirmed', 'captcha'):
        for _ in range(100):
            if confirmed:
                break
            await asyncio.sleep(.01)
        assert confirmed == ['alice']
    else:
        assert not confirmed
    assert directory not in diandian._visible_contexts
    assert not await diandian.authorization_state(root, 'alice')
    assert not diandian.visible_profile_in_use(directory)
    if marker.exists():
        assert initial and marker.read_text(encoding='ascii') == initial
    async with diandian.scheduled_context(root, 'alice'):
        if scenario == 'confirmed_then_close':
            context.add_cookies.assert_not_awaited()
            assert marker.read_text(encoding='ascii') == initial
        elif scenario in ('unconfirmed', 'captcha'):
            context.add_cookies.assert_awaited_once_with([sample])
            assert not marker.exists()
        else:
            context.add_cookies.assert_awaited_once_with([newer])


@pytest.mark.asyncio
@pytest.mark.parametrize('wrapped', [False, True])
async def test_scheduled_point_uses_saved_cookies_for_same_owner(tmp_path, monkeypatch, wrapped):
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, Mock

    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    collector = tmp_path / 'collector'
    monkeypatch.setenv('XHS_SESSION_ROOT', str(collector))
    owner = diandian.owner_directory(collector, 'alice')
    owner.mkdir(parents=True)
    cookie = {'name': 'fixture', 'value': 'sample', 'domain': '.xiaohongshu.com', 'path': '/'}
    rows = [cookie, {**cookie, 'domain': 'example.org'}]
    (owner / 'cookies.json').write_text(json.dumps({'cookies': rows} if wrapped else rows), encoding='utf8')
    context = SimpleNamespace(add_cookies=AsyncMock(), close=AsyncMock(),
                              set_default_timeout=Mock(), set_default_navigation_timeout=Mock())

    @asynccontextmanager
    async def browser():
        yield SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=AsyncMock(return_value=context)))

    monkeypatch.setattr('playwright.async_api.async_playwright', browser)
    monkeypatch.setattr(diandian, 'browser_executable', lambda: None)
    async with diandian.scheduled_context(tmp_path / 'profiles', 'alice'):
        context.add_cookies.assert_awaited_once_with([cookie])
    # Interactive login supersedes the older collector snapshot, but a later
    # scan replaces it. No cookie contents are stored in the revision marker.
    root = tmp_path / 'profiles'
    directory = diandian.owner_directory(root, 'alice')
    tab = SimpleNamespace(url='https://www.xiaohongshu.com/ai_chat', is_closed=lambda: False,
                          locator=lambda _selector: SimpleNamespace(first=SimpleNamespace(
                              is_visible=AsyncMock(return_value=True))))
    window = diandian._LoginWindow(None, SimpleNamespace(pages=[tab]), diandian.session_revision('alice')[1])
    monkeypatch.setitem(diandian._visible_contexts, directory, window)
    monkeypatch.setattr(diandian,'check_page',AsyncMock())
    token = diandian.USE_AUTH_WINDOW.set(True)
    try:
        async with diandian.scheduled_context(root, 'alice'):
            pass
    finally:
        diandian.USE_AUTH_WINDOW.reset(token)
        monkeypatch.delitem(diandian._visible_contexts, directory)
    assert 'sample' not in (directory / '.workbench-session-revision').read_text()
    async with diandian.scheduled_context(root, 'alice'):
        assert context.add_cookies.await_count == 1
    updated = {**cookie, 'value':'new sample'}
    (owner / 'cookies.json').write_text(json.dumps([updated]), encoding='utf8')
    async with diandian.scheduled_context(root, 'alice'):
        context.add_cookies.assert_awaited_with([updated])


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


@pytest.mark.skipif(diandian.os.name != 'nt', reason='Windows authorization marker')
@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [OSError, asyncio.CancelledError])
async def test_window_marker_released_if_start_failed(tmp_path, monkeypatch, failure):
    from unittest.mock import AsyncMock
    monkeypatch.setattr(diandian, '_visible_contexts', {})
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    monkeypatch.delenv('XHS_SESSION_ROOT', raising=False)
    directory = diandian.owner_directory(tmp_path, 'alice')

    async def broken(*args, **kwargs):
        assert diandian.visible_profile_in_use(directory)
        raise failure()

    driver = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=broken), stop=AsyncMock())
    monkeypatch.setattr('playwright.async_api.async_playwright',
                        lambda: SimpleNamespace(start=AsyncMock(return_value=driver)))
    expected = asyncio.CancelledError if failure is asyncio.CancelledError else WebError
    with pytest.raises(expected):
        await diandian.open_authorization(tmp_path, 'alice')
    assert not diandian.visible_profile_in_use(directory)
    driver.stop.assert_awaited_once()
