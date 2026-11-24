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
                     excerpt='2026夏令营已经开放报名，请查看要求。', platform='official',read_status='readable')]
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


def test_topic_plan_routes_mixed_question_and_preserves_explicit_selection():
    from baoyan.modules.information_search.topic import route
    assert route('夏令营面经',api.DEFAULT_PLATFORMS,False)==('official','wechat','qq','xiaohongshu')
    assert route('夏令营',('qq',),True)==('qq',)

def test_saved_article_suffices_without_private_notes_or_other_owners(tmp_path):
    import json
    from datetime import datetime, timezone
    from baoyan.modules.information_search.topic import plan
    from baoyan.modules.xiaohongshu.library.store import LibraryStore

    library=LibraryStore(tmp_path/'library.db')
    library.init()
    fetched=datetime.now(timezone.utc).isoformat()
    snapshot={'title':'夏令营报名','text':'夏令营报名时间为六月一日','url':'https://mp.weixin.qq.com/s/demo','fetched_at':fetched}
    with library.db() as db:
        db.execute('INSERT INTO information_items VALUES(?,?,?,?,?,1,1,?,?,?,?,?)',
                   ('1','alice','link:1','wechat',json.dumps(snapshot),'[]','私密标签','私密标签',fetched,fetched))
    def prepared(owner,query,fresh=False):
        return plan(tmp_path/'cache.db',owner,query,['wechat'],fresh,False,(None,None,library))
    assert prepared('alice','夏令营').covered==['wechat']
    assert prepared('alice','夏令营',True).online==['wechat']
    assert not prepared('bob','夏令营').cached and not prepared('alice','私密标签').cached
    snapshot['warnings']=['用户补充的正文']
    with library.db() as db:
        db.execute('UPDATE information_items SET snapshot=?',(json.dumps(snapshot),))
    manual=prepared('alice','夏令营')
    assert manual.online==['wechat'] and manual.cached[0].user_supplied_text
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


def test_unread_xhs_cards_are_returned_without_evidence_or_cache(tmp_path):
    app = FastAPI()
    link = 'https://www.xiaohongshu.com/explore/' + 'a' * 24

    async def xhs_search(_owner, _query):
        return [dict(title='夏令营面试经验', url=link, read_status='excerpt_only')]

    app.include_router(api.create_router(tmp_path/'messages.db', None, lambda user=Header(...):user, xhs_search=xhs_search))
    with TestClient(app) as client:
        body = {'query': '夏令营面试', 'sources': ['xiaohongshu']}
        base = '/web-api/information-search/'
        response = client.post(base+'topic-source', headers={'user': 'owner'}, json=body)
        assert response.status_code == 200, response.text
        block = response.json()['blocks'][0]
        assert block['status'] == 'no_evidence' and block['points'] == []
        assert [(item['title'], item['url'], item['read_status']) for item in block['sources']] == [
            ('夏令营面试经验', link, 'excerpt_only'),
        ]
        plan = client.post(base+'topic-plan', headers={'user': 'owner'}, json=body).json()
        assert plan['cached'] == [] and plan['covered'] == [] and plan['online'] == ['xiaohongshu']
