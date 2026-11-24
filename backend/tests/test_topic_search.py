from datetime import datetime, timezone

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api


def test_topic_cache_authorization_progress_and_refresh(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(api.create_router(tmp_path/'messages.db',None,lambda user=Header(...):user))
    calls = []
    async def official(owner, query):
        calls.append(owner)
        return [dict(title='示例夏令营',url='https://a.example.edu.cn/info/1.htm',
                     excerpt=f'{datetime.now(timezone.utc).year}夏令营已经开放报名，请查看要求。', platform='official',read_status='readable')]
    monkeypatch.setattr(api,'official_sources',official)
    with TestClient(app) as client:
        def post(path,who='a',**fields):
            response=client.post('/web-api/information-search/'+path,headers={'user':who},
                                 json={'query':'夏令营','sources':['official'],**fields})
            assert response.status_code==200,response.text
            return response.json()
        assert post('topic-plan')['online']==['official']
        assert post('topic-source')['blocks'][0]['sources'][0]['title']=='示例夏令营'
        plan=post('topic-plan')
        assert plan['online']==[] and plan['cached'][0]['fetched_at']>0
        assert plan['estimates']['official']>=1
        assert post('topic-plan',who='b')['cached']==[]
        fresh=post('topic-plan',query='最新夏令营')
        assert fresh['online']==['official'] and fresh['cached']
        assert post('topic-plan',sources=['official','wechat'])['online']==['wechat']
        assert post('topic-plan',discovery_id='687d3684-0e1d-4af7-90cc-8610efb4d453',candidate_indices=[0])['cached']==[]
        assert calls==['a']


def test_topic_plan_routes_explicit_four_and_never_adds_sources_to_a_single_selection(tmp_path):
    app = FastAPI()
    app.include_router(api.create_router(tmp_path/'messages.db', None, lambda: 'a'))
    with TestClient(app) as client:
        def plan(**fields):
            response = client.post('/web-api/information-search/topic-plan', json=fields)
            assert response.status_code == 200
            return response.json()['online']

        public = list(api.PUBLIC_PLATFORMS)
        assert plan(query='夏令营面经') == public
        assert plan(query='不要查知乎 夏令营面经') == [p for p in public if p != 'zhihu']
        assert plan(query='只看微信公众号的夏令营面经') == ['wechat']
        assert plan(query='只看微信公众号的夏令营面经', sources=public) == public
        for channel in (*public, 'qq'):
            assert plan(query='只看微信公众号的夏令营面经', sources=[channel]) == [channel]

def test_saved_article_suffices_without_private_notes_or_other_owners(tmp_path):
    import json
    from datetime import datetime, timezone
    from baoyan.modules.information_search.topic import plan
    from baoyan.modules.xiaohongshu.library.store import LibraryStore

    library=LibraryStore(tmp_path/'library.db')
    library.init()
    fetched=datetime.now(timezone.utc).isoformat()
    snapshot={'title':'夏令营报名','text':f'{datetime.now(timezone.utc).year}夏令营报名时间为六月一日',
              'url':'https://example.edu.cn/info/demo','fetched_at':fetched}
    with library.db() as db:
        db.execute('INSERT INTO information_items VALUES(?,?,?,?,?,1,1,?,?,?,?,?)',
                   ('1','alice','link:1','official',json.dumps(snapshot),'[]','私密标签','私密标签',fetched,fetched))
    def prepared(owner,query,fresh=False):
        return plan(tmp_path/'cache.db',owner,query,['official'],fresh,False,(None,None,library))
    assert prepared('alice','夏令营').covered==['official']
    assert prepared('alice','夏令营',True).online==['official']
    assert not prepared('bob','夏令营').cached and not prepared('alice','私密标签').cached
    snapshot['warnings']=['用户补充的正文']
    with library.db() as db:
        db.execute('UPDATE information_items SET snapshot=?',(json.dumps(snapshot),))
    manual=prepared('alice','夏令营')
    assert manual.online==['official'] and manual.cached[0].user_supplied_text
    assert manual.cached[0].source.read_status=='excerpt_only'

def test_cache_requires_unknown_query_constraints_as_well_as_known_facets():
    from baoyan.modules.information_search.topic import covers_question
    source=api.Source(platform='official',title='2026夏令营开放报名',url='https://xmu.edu.cn/info/1.htm',
                      excerpt='报名时间为七月一日。',read_status='readable')
    assert not covers_question('2026夏令营 奖学金评定办法',[source])

def test_shared_wechat_article_cache_keeps_original_url_and_distinct_idx(tmp_path):
    from baoyan.modules.information_search import topic
    import time
    stem='https://mp.weixin.qq.com/s?__biz=ab123def&mid=123&idx='
    urls=[stem+'1&scene=2',stem+'1&scene=3',stem+'2&scene=2']
    with topic.database(tmp_path/'cache') as db:
        for i,url in enumerate(urls):
            hit=api.Source(platform='wechat',url=url,title='夏令营',excerpt='2026夏令营',read_status='readable')
            db.execute('INSERT INTO pages VALUES (?,?,?,?,?,?)',('a','wechat','夏令营',url,hit.model_dump_json(),int(time.time())+i))
    plan=topic.plan(tmp_path/'cache','a','夏令营',['wechat'],False,False,None)
    assert {s.source.url for s in plan.cached}=={urls[1],urls[2]}


def test_simultaneous_topic_requests_share_one_call_per_owner_and_retry_errors(tmp_path, monkeypatch):
    import asyncio
    from httpx import AsyncClient, ASGITransport
    app=FastAPI()
    app.include_router(api.create_router(tmp_path/'messages.db',None,lambda user=Header(...):user))
    async def exercise():
        gate=asyncio.Event()
        started=asyncio.Event()
        calls=[]
        async def official(owner,query):
            calls.append(owner)
            started.set()
            await gate.wait()
            if calls.count(owner)==1:
                from baoyan.web_sources import WebError
                raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
            return []
        monkeypatch.setattr(api,'official_sources',official)
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
            def send(owner):
                return client.post('/web-api/information-search/topic-source',headers={'user':owner},
                                   json={'query':'奖学金','sources':['official']})
            first=asyncio.create_task(send('a'))
            await started.wait()
            duplicate=asyncio.create_task(send('a'))
            other=asyncio.create_task(send('b'))
            while 'b' not in calls:
                await asyncio.sleep(0)
            gate.set()
            replies=await asyncio.gather(first,duplicate,other)
            assert all(r.json()['blocks'][0]['blocked_sources']==['official'] for r in replies)
            assert sorted(calls)==['a','b']
            assert (await send('a')).json()['blocks'][0]['blocked_sources']==[]
            assert calls.count('a')==2
    asyncio.run(exercise())


def test_topic_recovery_owns_task_and_context_without_new_provider_request(tmp_path):
    from baoyan.modules.information_search.xhs import XhsSearchUnavailable
    from baoyan.modules.xiaohongshu.schemas import Issue, ResearchRequest, ResearchResult, SourceRecord
    from baoyan.modules.xiaohongshu.store import TaskStore

    store = TaskStore(tmp_path / 'research.db')
    calls = []

    async def blocked(owner, term):
        calls.append((owner, term))
        task, _ = store.create(ResearchRequest(mode='collect', keywords=[term]), owner,
                               evidence_only=True)
        store.finish(task.id, 'failed', ResearchResult(), Issue(code='LOGIN_REQUIRED', message='扫码'))
        assert store.expose_login_recovery(task.id, owner)
        raise XhsSearchUnavailable('LOGIN_REQUIRED', [], recovery_task_id=task.id)

    app = FastAPI()
    app.include_router(api.create_router(tmp_path/'messages.db', None, lambda user=Header(...):user,
                                        recoverable_xhs_search=blocked, source_stores=(store, None, None)))
    request = {'query':'小红书夏令营面经', 'sources':['xiaohongshu']}
    with TestClient(app) as client:
        def post(endpoint, body, owner='alice'):
            return client.post('/web-api/information-search/'+endpoint, json=body, headers={'user':owner})

        response = post('topic-source', request)
        assert response.status_code == 200, response.text
        block = response.json()['blocks'][0]
        identifier = block['xhs_recovery_task_id']
        assert block['unavailable_reasons'] == {'xiaohongshu':'login_required'}
        assert store.get(identifier, 'alice').status == 'failed'
        assert store.get(identifier, 'bob') is None
        recovery = dict(request, recovery_task_id=identifier)
        assert post('topic-recover', recovery, 'bob').status_code == 404
        assert post('topic-recover', dict(recovery, query='另一个问题')).status_code == 404
        assert post('topic-recover', dict(recovery, sources=['official'])).status_code == 404
        assert post('topic-recover', recovery).status_code == 409
        source = SourceRecord(note_id='verified', title='夏令营面经',
                              source_url='https://www.xiaohongshu.com/explore/verified',
                              text='这是一次夏令营的面试经验。', detail_read=True,
                              fetched_at=datetime.now(timezone.utc).isoformat())
        # Model the retry transition performed by the task recovery API.
        with store._connection(write=True) as db:
            db.execute("UPDATE research_tasks SET status='queued', error_json=NULL WHERE id=?", (identifier,))
        assert store.claim(identifier)
        store.finish(identifier, 'succeeded', ResearchResult(sources=[source]))
        result = post('topic-recover', recovery)
        assert result.status_code == 200, result.text
        assert result.json()['blocks'][0]['sources'][0]['url'] == source.source_url
        assert calls == [('alice','夏令营面经')]


def test_default_refresh_requires_same_recent_body_to_cover_full_question(tmp_path):
    from baoyan.modules.information_search import topic
    from time import time
    current_year = datetime.now(timezone.utc).year
    query = f'我想了解厦门大学{current_year}年的夏令营通知'
    channels = api.PUBLIC_PLATFORMS
    now = int(time())
    def save(channel, url, text, **fields):
        source = api.Source(platform=channel, url=url, title=query, excerpt=text,
                            read_status='readable', **fields)
        with topic.database(tmp_path/'cache.db') as db:
            db.execute('INSERT OR REPLACE INTO pages VALUES(?,?,?,?,?,?)',
                       ('alice', channel, query, url, source.model_dump_json(), now))
    def prepare(owner='alice', fresh=False):
        return topic.plan(tmp_path/'cache.db', owner, query, channels, fresh, False, None)

    official = 'https://xmu.edu.cn/info/123.htm'
    save('official', official, '本公告没有确认项目。')
    save('wechat', 'https://mp.weixin.qq.com/s/demo',
         f'厦门大学{current_year}年夏令营已发布', bucket='unverified')
    assert prepare().online == list(channels)
    save('official', official, f'厦门大学{current_year}年夏令营已经开放报名。')
    assert prepare().online == [] and prepare().covered == ['official']
    assert prepare(fresh=True).online == list(channels)
    assert not prepare('bob').cached
