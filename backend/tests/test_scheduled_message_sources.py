from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.message_sources.scheduled import Rule, create_router, dispatch, save, state
from baoyan.modules.message_sources.scheduled_sources import collect
from baoyan.modules.official_notices.following import FollowWrite, save as save_scopes
from baoyan.modules.official_notices.store import NoticeStore


@pytest.fixture
def stores(tmp_path):
    notices = NoticeStore(tmp_path/'notices')
    notices.init()
    from baoyan.modules.official_notices.following import empty, save_db
    with notices.db() as db:
        save_db(db, 'u', {**empty(), 'entry_year': 2020, 'targets':[{'school':'天津大学','department':'化学系','source_url':''}]})
    save_scopes(notices, 'u', FollowWrite(expected_revision=0,entry_year=2027,targets=[{'school':'天津大学','department':'化学系'}]))
    return tmp_path/'messages', notices


@pytest.mark.parametrize(('value','unit','seconds'), [(12,'hour',43200),(1,'day',86400),(1,'week',604800),(3,'minute',180)])
def test_durable_interval_delivery_and_owner(stores,value,unit,seconds):
    path,notices = stores
    rule = Rule(enabled=True,keywords=['夏令营'],interval_value=value,interval_unit=unit)
    save(path,'u','zhihu',rule,1000)
    calls = []
    async def scan(owner, channel, scope, word):
        calls.append((owner,channel,scope.school,word))
        old = [('stable','旧夏令营','https://example.org/news','通知')]
        return old if len(calls)==1 else old+[('new','新夏令营','https://example.org/new','新通知')]
    for stamp in [1000,1001,1000+seconds-1,1000+seconds]:
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert calls == [('u','zhihu','天津大学','夏令营')]*2
    result=state(path,notices,'u')
    assert next(c.due for c in result.channels if c.channel=='zhihu') == 1000 + 2*seconds
    assert len(result.items)==1
    assert not state(path,notices,'other').items


@pytest.mark.parametrize('platform,first,second', [
    ('zhihu', 'https://zhihu.com/question/123/answer/456?share=1', 'https://www.zhihu.com/question/123/answer/456'),
    ('xiaohongshu', 'https://www.xiaohongshu.com/explore/' + 'a'*24, 'https://www.xiaohongshu.com/discovery/item/' + 'a'*24),
])
@pytest.mark.parametrize('web_first', [True, False])
def test_cross_channel_delivery_once(stores, platform, first, second, web_first):
    path, notices = stores
    channels = ['web', platform] if web_first else [platform, 'web']
    rule = Rule(enabled=True, keywords=['夏令营'], interval_value=1, interval_unit='hour')
    for channel in channels:
        save(path, 'u', channel, rule, 1000)

    async def scan(owner, channel, scope, word):
        url = first if channel == 'web' else second
        return [] if stamp == 1000 else [(channel, '夏令营', url, '通知')]

    for stamp in (1000, 4600, 8200):
        for channel in channels:
            dispatch(path, notices, scan, clock=lambda: stamp, owner_active=lambda _: True, lane=channel)
    items = state(path, notices, 'u').items
    assert len(items) == 1
    assert items[0].url == (first if web_first else second)


def test_legacy_duplicates_do_not_hide_older_deliveries(stores):
    from baoyan.modules.message_sources.scheduled import connect
    from baoyan.modules.message_sources.latest import latest

    path, notices = stores
    with connect(path) as db:
        db.executemany('INSERT INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)', [
            ('u', 'web', str(i), '同名通知', f'https://example.edu.cn/news?id={i}', '', i)
            for i in range(105)])
        db.executemany('INSERT INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)', [
            ('u', 'web', str(i), '同名通知', f'https://zhihu.com/question/123/answer/456?share={i}', '', i)
            for i in range(105, 220)])
    history = state(path, notices, 'u').items
    digest = latest(None, path.parent / 'unused.db', 'u', 'wechat', message_path=path).items
    assert len(history) == 100 and len(digest) == 50
    assert [item.url for item in history[:50]] == [item.url for item in digest]
    assert history[0].url.endswith('share=219')
    assert history[1].url.endswith('id=104')
    assert history[-1].url.endswith('id=6')
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM keyword_deliveries').fetchone()[0] == 220


def test_cross_channel_history_is_owner_scoped(stores):
    from baoyan.modules.message_sources.scheduled import connect, _first_delivery

    path, _ = stores
    link = 'https://www.zhihu.com/question/123/answer/456'
    with connect(path) as db:
        db.execute('INSERT INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)',
                   ('a', 'web', 'old', 'title', link + '?share=1', '', 100))
    with connect(path) as db:
        assert not _first_delivery(db, 'a', 'zhihu', link)
        assert _first_delivery(db, 'b', 'zhihu', link)
    with connect(path) as db:
        assert not _first_delivery(db, 'b', 'web', link + '?share=2')
        assert _first_delivery(db, 'a', 'zhihu', link + '7')


def test_zhihu_late_index_uses_original_publication_and_first_check(stores, monkeypatch):
    from functools import partial
    from unittest.mock import AsyncMock
    from baoyan.modules.message_sources import scheduled_sources as src

    path, notices = stores
    first = 1797232304
    rule = Rule(enabled=True, keywords=['夏令营'], interval_value=1, interval_unit='hour')
    save(path, 'u', 'zhihu', rule, first)
    client = SimpleNamespace(search=AsyncMock(return_value=[]))
    monkeypatch.setattr(src.ZhihuSearch, 'from_environment', lambda **kwargs: client)
    scan = partial(collect, SimpleNamespace(data_dir=path.parent))

    def tick(hour):
        dispatch(path, notices, scan, clock=lambda: first + hour*3600, owner_active=lambda _: True)
        return {item.url for item in state(path, notices, 'u').items}

    def hit(number, created):
        return SimpleNamespace(title='天津大学化学系夏令营', excerpt='通知', created_at=created,
                               edited_at=first+300, url=f'https://www.zhihu.com/question/{number}')

    assert not tick(0)
    old, delayed, undated = hit(101, 1796534163), hit(102, first+60), hit(103, None)
    future = hit(104, first+4*3600)
    client.search.return_value = [old, future]
    assert not tick(1)
    client.search.return_value = [old, delayed, undated, future]
    assert tick(2) == tick(3) == {delayed.url, undated.url}
    assert tick(4) == {delayed.url, undated.url, future.url}
    assert not state(path, notices, 'other').items


def test_zhihu_existing_group_and_reactivation(stores):
    from baoyan.modules.message_sources.scheduled import connect
    path, notices = stores
    rule = Rule(enabled=True, keywords=['夏令营'], interval_value=1, interval_unit='hour')
    save(path, 'u', 'zhihu', rule, 100)
    records = []

    async def scan(*_):
        return records

    def tick(stamp):
        dispatch(path, notices, scan, clock=lambda: stamp, owner_active=lambda _: True)
        return {item.url for item in state(path, notices, 'u').items}

    assert not tick(100)
    with connect(path) as db:
        db.execute('DELETE FROM keyword_zhihu_starts')
    old = 'https://www.zhihu.com/question/100'
    new = 'https://www.zhihu.com/question/101'
    records.extend([('old','旧',old,'',50), ('new','新',new,'',200)])
    assert tick(3700) == {new}
    save(path, 'u', 'zhihu', Rule(), 3800)
    save(path, 'u', 'zhihu', rule, 4000)
    assert tick(4000) == {new}
    records.append(('before','重开前','https://www.zhihu.com/question/102','',3900))
    assert tick(7600) == {new}


def test_cancel_during_collection(stores):
    path,notices = stores
    save(path,'u','zhihu',Rule(enabled=True,keywords=['推免']),1)
    async def cancel(*_):
        save(path,'u','zhihu',Rule(),2)
        return [('key','旧结果','https://www.zhihu.com/question/3','')]
    dispatch(path,notices,cancel,clock=lambda:2,owner_active=lambda _:True)
    assert not state(path,notices,'u').items
    assert state(path,notices,'u').channels[0].due is None


def test_routes_and_legacy_defaults(stores, monkeypatch):
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    path,notices=stores
    app=FastAPI()
    app.include_router(create_router(notices,path,lambda:'u'))
    client=TestClient(app)
    route='/web-api/information-messages/scheduled'
    old=client.get(route).json()
    assert len(old['channels'])==4 and not any(c['enabled'] for c in old['channels'])
    assert old['scopes']==[{'school':'天津大学','department':'化学系'}]
    for channel in ['zhihu','xiaohongshu','diandian']:
        assert client.put(route+'/'+channel,json={'enabled':True,'keywords':['推免']}).status_code==200
    assert client.put(route+'/zhihu',json={'interval_value':53,'interval_unit':'week'}).status_code==422


@pytest.mark.parametrize('enabled', [True, False])
def test_explicit_xhs_save_pauses_only_owners_hidden_rule_even_if_unchanged(stores, enabled, monkeypatch):
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    from baoyan.modules.message_sources.scheduled import connect

    path, notices = stores
    current = Rule(enabled=True, keywords=['夏令营'], time_of_day='12:00')
    legacy = Rule(enabled=True, keywords=['推免'], time_of_day='16:00', interval_unit='week')
    # Seed a database made before both providers were shown as one source.
    with connect(path) as db:
        for owner in ('u', 'other'):
            for channel, rule in [('diandian', current), ('xiaohongshu', legacy)]:
                db.execute('INSERT INTO keyword_watches(owner, channel, rule, due) VALUES(?,?,?,?)',
                           (owner, channel, rule.model_dump_json(), 1000))
                db.execute('INSERT INTO keyword_preparations VALUES(?,?)', (owner, channel))
        db.execute("INSERT INTO keyword_deliveries VALUES('u','xiaohongshu','past','历史推送','https://example.org/n','',1)")

    app = FastAPI()
    app.include_router(create_router(notices, path, lambda: 'u'))
    client = TestClient(app)
    route = '/web-api/information-messages/scheduled'
    assert sum(c['enabled'] for c in client.get(route).json()['channels']) == 2
    # Neither an unrelated save nor a rejected edit should change the legacy rules.
    assert client.put(route + '/web', json={'enabled': False}).status_code == 200
    assert client.put(route + '/diandian', json={'enabled': True}).status_code == 422
    assert sum(c.enabled for c in state(path, notices, 'u').channels) == 2
    body = current.model_dump() | {'enabled': enabled}
    result = client.put(route + '/diandian', json=body)
    assert result.status_code == 200
    assert client.put(route + '/diandian', json=body).json() == result.json()
    rules = {r.channel: r for r in state(path, notices, 'u').channels}
    assert rules['diandian'].enabled == enabled
    assert rules['diandian'].due == (1000 if enabled else None)
    hidden = rules['xiaohongshu']
    assert not hidden.enabled and hidden.due is None
    assert (hidden.keywords, hidden.time_of_day, hidden.interval_unit) == (['推免'], '16:00', 'week')
    assert [item.title for item in state(path, notices, 'u').items] == ['历史推送']
    assert sum(c.enabled for c in state(path, notices, 'other').channels) == 2
    with connect(path) as db:
        rows = db.execute('SELECT owner FROM keyword_preparations WHERE channel=?', ('xiaohongshu',))
        assert [row['owner'] for row in rows] == ['other']


def test_xhs_rule_change_revokes_inflight_peer_and_rejects_stale_instruction(stores, monkeypatch):
    from baoyan.modules.message_sources import scheduled_instruction
    path, notices = stores
    current = Rule(enabled=True, keywords=['夏令营'])
    legacy = Rule(enabled=True, keywords=['推免'])
    save(path, 'u', 'diandian', current, 100)

    async def collect(*_):
        save(path, 'u', 'xiaohongshu', legacy, 101)
        return [('old', '旧结果', 'https://example.org/o', '')]

    dispatch(path, notices, collect, clock=lambda: 100, owner_active=lambda _: True)
    primary = next(c for c in state(path, notices, 'u').channels if c.channel == 'diandian')
    assert not primary.enabled and primary.due is None and primary.last_checked is None

    async def stale_plan(*_):
        save(path, 'u', 'xiaohongshu', Rule(enabled=True, keywords=['新的关键词']), 102)
        return {'diandian': current}

    monkeypatch.setattr(scheduled_instruction, 'plan', stale_plan)
    app = FastAPI()
    app.include_router(create_router(notices, path, lambda: 'u'))
    result = TestClient(app).post('/web-api/information-messages/scheduled/instruction',
                                  json={'instruction': '启用小红书推送'})
    assert result.status_code == 409 and result.json()['detail']['code'] == 'WATCH_RULE_CHANGED'
    rules = [c for c in state(path, notices, 'u').channels if c.enabled]
    assert [(c.channel, c.keywords) for c in rules] == [('xiaohongshu', ['新的关键词'])]


def test_all_scopes_and_keywords_baseline_after_changes(stores):
    path, notices = stores
    save_scopes(notices,'u',FollowWrite(expected_revision=1,entry_year=2027,targets=[
        {'school':'天津大学','department':'化学系'},{'school':'复旦大学','department':'化学系'}]))
    rule=Rule(enabled=True,keywords=['推免','夏令营'],interval_unit='minute')
    save(path,'u','zhihu',rule,100)
    seen=[]
    async def scan(owner,channel,scope,word):
        key=scope.school+scope.department+word
        seen.append(key)
        return [(key,key,'https://example.org/'+key,'')]
    for stamp in range(100,104):
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert seen == ['天津大学化学系推免','天津大学化学系夏令营','复旦大学化学系推免','复旦大学化学系夏令营']
    assert not state(path,notices,'u').items
    save(path,'u','zhihu',rule.model_copy(update={'keywords':['导师']}),105)
    for stamp in (163,164):
        dispatch(path,notices,scan,clock=lambda:stamp,owner_active=lambda _:True)
    assert seen[-2:]==['天津大学化学系导师','复旦大学化学系导师']
    assert not state(path,notices,'u').items


@pytest.mark.parametrize('channel',['zhihu','xiaohongshu'])
def test_adapter_filters_scope_and_delivers_verified_link(stores,channel,monkeypatch):
    from unittest.mock import AsyncMock
    import asyncio
    from baoyan.modules.message_sources import scheduled_sources as src
    from baoyan.modules.message_sources.scheduled import Scope
    path,_=stores
    title='天津大学化学系夏令营'
    scope=Scope(school='天津大学',department='化学系')
    urls={'zhihu':'https://www.zhihu.com/question/123','xiaohongshu':'https://www.xiaohongshu.com/explore/123'}
    url=urls[channel]
    settings=SimpleNamespace(data_dir=path.parent,collection_enabled=True,database=path)
    if channel=='zhihu':
        client=SimpleNamespace(search=AsyncMock(return_value=[SimpleNamespace(title=title,url=url,excerpt='')]))
        monkeypatch.setattr(src.ZhihuSearch,'from_environment',lambda **kwargs:client)
    else:
        from baoyan.modules.information_search import diandian
        monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
        monkeypatch.setattr(diandian, 'search', AsyncMock(return_value={'reference_count': 1}))
        hit = SimpleNamespace(title=title, url=url, excerpt='', read_text='')
        monkeypatch.setattr(diandian, 'collect_sources', AsyncMock(return_value=[hit]))
    found=asyncio.run(collect(settings,'u',channel,scope,'夏令营'))
    assert len(found)==1 and found[0][1:3]==(title,url)

@pytest.mark.parametrize('channel', ['web', 'zhihu', 'xiaohongshu', 'diandian'])
@pytest.mark.parametrize(('title', 'body', 'match'), [
    ('天津大学化学系夏', '令营安排', False),
    ('天津大学化学系夏令营', '活动报名', True),
    ('天津大学', '化学系夏\n令营', True),
    ('天津大', '学化学系夏令营', False),
])
def test_scope_terms_must_be_intact_within_a_field(stores, monkeypatch, channel, title, body, match):
    import asyncio
    from unittest.mock import AsyncMock
    from baoyan.modules.message_sources import scheduled_sources as src
    from baoyan.modules.message_sources.scheduled import Scope
    from baoyan.modules.information_search import diandian

    path, _ = stores
    settings = SimpleNamespace(data_dir=path.parent, collection_enabled=True, database=path)
    if channel == 'zhihu':
        hit = SimpleNamespace(title=title, excerpt=body, url='https://www.zhihu.com/question/123')
        client = SimpleNamespace(search=AsyncMock(return_value=[hit]))
        monkeypatch.setattr(src.ZhihuSearch, 'from_environment', lambda **kwargs: client)
    elif channel == 'web':
        row = dict(title=title, snippet=body, url='https://example.org/news')
        monkeypatch.setattr(src.NativeSettings, 'from_env', lambda: src.NativeSettings('test', 'test'))
        monkeypatch.setattr(src.NativeWeb, 'post', AsyncMock(return_value={'results': [row]}))
    else:
        monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
        hit = SimpleNamespace(title=title, read_text=body, excerpt=body, url='https://www.xiaohongshu.com/explore/123')
        monkeypatch.setattr(diandian, 'search', AsyncMock(return_value={'reference_count': 1}))
        monkeypatch.setattr(diandian, 'collect_sources', AsyncMock(return_value=[hit]))
    scope = Scope(school='天津大学', department='化学系')
    assert bool(asyncio.run(collect(settings, 'u', channel, scope, '夏令营'))) is match


def test_registered_keyword_task_runs_each_minute(tmp_path):
    from datetime import datetime
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.settings import Settings

    huey, _ = build_queue(Settings(tmp_path, 'x' * 32))
    for minute in (0, 1, 17, 59):
        names = {task.name for task in huey.read_periodic(datetime(2026,12,3,9,minute))}
        assert 'baoyan.message_sources.scheduled_keywords' in names

def test_diandian_is_a_separate_daily_provider_and_delivers_into_message_feed(stores, monkeypatch):
    from functools import partial
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from baoyan.modules.information_search import diandian
    from baoyan.modules.message_sources import scheduled_sources
    from baoyan.modules.message_sources.latest import latest
    from baoyan.web_sources import WebError
    path, notices = stores
    school = '天津大学'
    url = 'https://www.xiaohongshu.com/explore/' + '2'*24
    old = {'title':'旧文','url':'https://www.xiaohongshu.com/explore/'+'1'*24,'read_text':school+'化学系夏令营'}
    added = {'title':'夏令营亲历','url':url+'?xsec_token=sample','read_text':school+'化学系夏令营面经'}
    replies = [WebError('DIANDIAN_LOGIN_REQUIRED'), {'references':[old],'reference_count':1},
               {'references':[old,added],'reference_count':2},
               {'references':[dict(added,url=url+'?xsec_token=another')],'reference_count':1}]
    search = AsyncMock(side_effect=replies)
    monkeypatch.setattr(diandian, 'search', search)
    ordinary = AsyncMock(side_effect=AssertionError('普通小红书不应处理点点订阅'))
    from baoyan.modules.information_search import xhs_queue
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    monkeypatch.setattr(xhs_queue, 'search_xhs_in_worker', ordinary)
    collect = partial(scheduled_sources.collect, SimpleNamespace(data_dir=path.parent, collection_enabled=True))
    save(path,'u','diandian',Rule(enabled=True,keywords=['夏令营']),100)
    tick = lambda stamp: dispatch(path,notices,collect,clock=lambda:stamp,owner_active=lambda _:True)
    tick(100)
    assert state(path,notices,'u').channels[-1].error=='DIANDIAN_LOGIN_REQUIRED'
    tick(86499)
    assert search.await_count==1
    tick(86500)
    assert not state(path,notices,'u').items
    tick(172900)
    tick(259300)
    events = state(path,notices,'u').items
    assert len(events)==1 and events[0].url==added['url'] and events[0].channel=='diandian'
    items=latest(notices,path.parent/'absent','u','wechat',message_path=path).items
    assert len(items)==1 and items[0].source=='小红书' and items[0].platform=='diandian'
    assert not latest(notices,path.parent/'absent','other','wechat',message_path=path).items
    assert search.await_count==4 and search.call_args.args[1]=='u'
    assert school in search.call_args.args[2] and '夏令营' in search.call_args.args[2]
    ordinary.assert_not_awaited()


def test_diandian_disabled_and_unlinked_accounts_do_not_launch_browser(tmp_path, monkeypatch):
    import asyncio
    from baoyan.modules.information_search import diandian
    from baoyan.web_sources import WebError
    monkeypatch.delenv('XHS_DIANDIAN_ENABLED',raising=False)
    monkeypatch.delenv('XHS_SESSION_ROOT',raising=False)
    for enabled,code in [(False,'DIANDIAN_NOT_CONFIGURED'),(True,'DIANDIAN_LOGIN_REQUIRED')]:
        if enabled: monkeypatch.setenv('XHS_DIANDIAN_ENABLED','1')
        with pytest.raises(WebError) as failure:
            asyncio.run(diandian.search(tmp_path,'unlinked','school'))
        assert failure.value.code==code

def test_fixed_clock_rule_uses_personal_scope_and_does_not_drift(stores):
    from datetime import datetime, timezone, timedelta
    from baoyan.modules.message_sources.scheduled import Scope
    path, notices = stores
    zone = timezone(timedelta(hours=8))
    start = int(datetime(2026, 12, 4, 11, 59, tzinfo=zone).timestamp())
    noon = start + 60
    rule = Rule(enabled=True, keywords=['推免'], time_of_day='12:00', scopes=[Scope(school='复旦大学')])
    save(path, 'u', 'zhihu', rule, start)
    calls = []
    async def scan(owner, channel, scope, word):
        calls.append((owner, channel, scope.school, word))
        return [('old','旧文','https://example.org/old','')] if len(calls)==1 else [('fresh','新文','https://example.org/new','')]
    def due():
        return next(c.due for c in state(path, notices, 'u').channels if c.channel=='zhihu')
    assert due() == noon
    dispatch(path, notices, scan, clock=lambda: noon-1, owner_active=lambda _: True)
    assert len(calls) == 1 and not state(path, notices, 'u').items
    assert due() == noon
    dispatch(path, notices, scan, clock=lambda: noon+105, owner_active=lambda _: True)
    assert calls == [('u', 'zhihu', '复旦大学', '推免')]*2
    assert [i.title for i in state(path, notices, 'u').items] == ['新文']
    assert due() == noon+86400
    save(path,'u','zhihu',rule,noon+200)
    assert due() == noon+86400
    save(path,'u','zhihu',rule.model_copy(update={'time_of_day':'16:00','interval_value':2}),noon+200)
    assert due() == noon+4*3600
    dispatch(path, notices, scan, clock=lambda: noon+4*3600+12, owner_active=lambda _: True)
    assert due() == noon+4*3600+2*86400


@pytest.mark.parametrize(('channel', 'reason'), [
    ('web', 'WEB_UNAVAILABLE'), ('diandian', 'DIANDIAN_BUSY'), ('zhihu', 'ZHIHU_QUOTA_BUSY'),
    ('xiaohongshu', 'DIANDIAN_AUTH_WINDOW_OPEN'), ('diandian', 'DIANDIAN_AUTH_WINDOW_OPEN'),
])
def test_transient_preparation_and_delivery_retry_once_without_clock_drift(stores, channel, reason):
    from baoyan.web_sources import WebError
    from baoyan.modules.message_sources.scheduled import RETRY_SECONDS
    path, notices = stores
    rule = Rule(enabled=True, keywords=['推免'], time_of_day='12:00')
    save(path, 'u', channel, rule, 1000)
    def status():
        return next(c for c in state(path, notices, 'u').channels if c.channel == channel)
    noon = status().due
    calls = []
    async def scan(uid, source, scope, keyword):
        calls.append((uid, source, keyword))
        if len(calls) in (1, 3, 5, 6):
            raise WebError(reason)
        records = [('old', '旧消息', 'https://example.org/old', '')]
        if len(calls) == 4:
            records.append(('new', '新消息', 'https://example.org/new', ''))
        return records
    def run(stamp):
        dispatch(path, notices, scan, clock=lambda: stamp, owner_active=lambda uid: uid == 'u')

    run(1000)
    run(1000 + RETRY_SECONDS - 1)
    assert len(calls) == 1
    run(1000 + RETRY_SECONDS)
    assert len(calls) == 2 and status().due == noon and not state(path, notices, 'u').items
    run(noon)
    run(noon + RETRY_SECONDS - 1)
    assert len(calls) == 3
    run(noon + RETRY_SECONDS)
    assert [item.title for item in state(path, notices, 'u').items] == ['新消息']
    assert status().due == noon + 86400 and status().error is None
    for offset in (0, RETRY_SECONDS, 2 * RETRY_SECONDS):
        run(noon + 86400 + offset)
    assert calls == [('u', channel, '推免')] * 6
    assert status().due == noon + 2 * 86400 and status().error == reason


def test_keyword_retry_respects_pause_and_does_not_retry_login_required(stores):
    from baoyan.web_sources import WebError
    path, notices = stores
    calls = []
    async def scan(uid, channel, scope, word):
        calls.append(channel)
        raise WebError('DIANDIAN_LOGIN_REQUIRED' if channel == 'diandian' else 'WEB_UNAVAILABLE')
    for channel in ('web', 'diandian'):
        save(path, 'u', channel, Rule(enabled=True, keywords=['推免']), 1000)
    for stamp in (1000, 1001):
        dispatch(path, notices, scan, clock=lambda: stamp, owner_active=lambda _: True)
    save(path, 'u', 'web', Rule(), 1002)
    dispatch(path, notices, scan, clock=lambda: 2000, owner_active=lambda _: True)
    assert calls == ['web', 'diandian']
    statuses = {c.channel: c for c in state(path, notices, 'u').channels}
    assert statuses['web'].due is None
    assert statuses['diandian'].error == 'DIANDIAN_LOGIN_REQUIRED'


def test_default_digest_lists_all_watched_sources_and_coalesces_one_note(stores):
    from baoyan.modules.message_sources.latest import create_router as latest_router
    from baoyan.modules.message_sources.scheduled import connect
    path, notices = stores
    shared_note = 'https://www.xiaohongshu.com/explore/' + '1' * 24
    zhihu = 'https://www.zhihu.com/question/1234'
    note = 'https://www.xiaohongshu.com/explore/' + '2' * 24
    with connect(path) as db:
        entries = [('u','diandian','p','重复来源',shared_note+'?xsec_token=a','',1),
                   ('u','xiaohongshu','same','共享笔记',shared_note+'?xsec_token=b','',2),
                   ('u','diandian','new','点点新笔记',note,'',3),
                   ('u','zhihu','q','知乎新文章',zhihu,'',4),
                   ('else','zhihu','q','其他用户',zhihu,'',5)]
        db.executemany('INSERT INTO keyword_deliveries VALUES(?,?,?,?,?,?,?)', entries)
    app = FastAPI()
    app.include_router(latest_router(notices,path.parent/'absent',path,lambda:'u'))
    response = TestClient(app).get('/web-api/information-messages/latest',params={'channel':'wechat'})
    assert response.status_code == 200
    assert [(item['platform'],item['url']) for item in response.json()['items']] == [
        ('zhihu',zhihu), ('diandian',note), ('xiaohongshu',shared_note+'?xsec_token=b')]


@pytest.mark.parametrize(('selected', 'primary', 'legacy', 'expected'), [
    ('web', None, None, 'diandian'),
    ('web', 'active', 'active', 'diandian'),
    ('web', 'active', 'paused', 'diandian'),
    ('zhihu', 'paused', 'active', 'xiaohongshu'),
    ('web', 'paused', 'paused', 'diandian'),
    ('web', 'empty', 'empty', 'diandian'),
    ('web', 'paused', 'empty', 'diandian'),
    ('web', 'empty', 'paused', 'xiaohongshu'),
    ('diandian', None, 'paused', 'xiaohongshu'),
    ('xiaohongshu', 'paused', None, 'diandian'),
    ('diandian', 'paused', 'active', 'diandian'),
    ('xiaohongshu', 'active', 'paused', 'xiaohongshu'),
])
def test_xhs_instruction_uses_selected_or_visible_rule(monkeypatch, selected, primary, legacy, expected):
    import asyncio
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock
    from baoyan.modules.message_sources import scheduled_instruction as instruction

    @asynccontextmanager
    async def client(*args, **kwargs):
        yield object()

    monkeypatch.setattr(instruction, 'create_model_client', client)
    monkeypatch.setattr(instruction.ModelSettings, 'for_choice',
                        lambda *_: SimpleNamespace(model='test', thinking_mode=None, uses_responses=False))
    reply = SimpleNamespace(status='completed', answer='{"channels":["diandian","xiaohongshu"],"time_of_day":"17:00","keywords":["招生"]}')
    monkeypatch.setattr(instruction, 'run_model', AsyncMock(return_value=reply))
    previous = {key: Rule(enabled=kind == 'active', keywords=[] if kind == 'empty' else ['推免'])
                for key, kind in [('diandian', primary), ('xiaohongshu', legacy)] if kind}
    body = instruction.Instruction(selected_channel=selected, instruction='将小红书调整为下午五点，关键词招生')
    planned = asyncio.run(instruction.plan(body, previous, [instruction.Scope(school='合成大学')]))
    assert list(planned) == [expected]
    assert planned[expected].enabled == (previous[expected].enabled if expected in previous else True)


def test_natural_language_update_keeps_scope_keyword_and_is_atomic(stores,monkeypatch):
    from baoyan.modules.message_sources import scheduled_instruction as instruction
    from types import SimpleNamespace
    from contextlib import asynccontextmanager
    import json
    path,notices=stores
    async def model(*args, **kwargs):
        return SimpleNamespace(status='completed', answer=json.dumps(output))
    @asynccontextmanager
    async def client(*args, **kwargs):
        yield object()
    monkeypatch.setattr(instruction, 'create_model_client', client)
    monkeypatch.setattr(instruction, 'run_model', model)
    monkeypatch.setattr(instruction.ModelSettings,'for_choice',lambda *_:SimpleNamespace(model='test',thinking_mode=None,uses_responses=False))
    api=FastAPI(); api.include_router(create_router(notices,path,lambda:'u'))
    endpoint='/web-api/information-messages/scheduled'
    with TestClient(api) as browser:
        output={'channels':['web'],'scopes':[{'school':'北京大学'}],'keywords':['推免'],'time_of_day':'15:30'}
        assert browser.post(endpoint+'/instruction',json={'instruction':'创建北大推免任务'}).status_code==200
        output={'channels':['web'],'time_of_day':'16:10','interval_value':12,'interval_unit':'hour'}
        assert browser.post(endpoint+'/instruction',json={'instruction':'改成16:10，每半天一次'}).status_code==200
        output={'channels':['web','zhihu'],'time_of_day':'18:30'}
        assert browser.post(endpoint+'/instruction',json={'instruction':'两类来源均修改为18:30'}).status_code==422
    with TestClient(api) as reopened:
        rule=next(c for c in reopened.get(endpoint).json()['channels'] if c['channel']=='web')
        assert (rule['time_of_day'],rule['interval_unit'],rule['interval_value']) == ('16:10','hour',12)
        assert rule['keywords']==['推免'] and rule['scopes'][0]['school']=='北京大学'
    calls=[]
    async def collector(owner,channel,scope,word):
        calls.append((owner,channel,scope.school,word))
        return [('old','旧文','https://news.example.org/old','')] if len(calls)==1 else [('new','新文','https://news.example.org/new','')]
    dispatch(path,notices,collector,clock=lambda:rule['due']-1,owner_active=lambda _:True)
    dispatch(path,notices,collector,clock=lambda:rule['due'],owner_active=lambda _:True)
    assert calls==[('u','web','北京大学','推免')]*2
    assert [i.url for i in state(path,notices,'u').items]==['https://news.example.org/new']
    with TestClient(api) as browser:
        paused = {key:rule[key] for key in ('keywords','scopes','time_of_day','interval_unit','interval_value')}
        assert browser.put(endpoint+'/web',json={**paused,'enabled':False}).status_code==200
        output={'channels':['web'],'time_of_day':'19:00'}
        result=browser.post(endpoint+'/instruction',json={'instruction':'把网页推送改成晚上七点'})
        item=next(c for c in result.json()['channels'] if c['channel']=='web')
        assert not item['enabled'] and item['due'] is None and item['time_of_day']=='19:00'


def test_public_web_filters_out_education_platforms_and_numeric_official_mirrors():
    from baoyan.modules.message_sources.scheduled_sources import public_web
    assert public_web('https://news.example.org/article')
    for link in ('https://cs.pku.edu.cn/notice','https://www.ac.cn/news','https://mp.weixin.qq.com/s/a',
                 'https://www.zhihu.com/question/123','https://www.xiaohongshu.com/explore/a',
                 'http://115.27.245.35/info/1022/5820.htm','http://127.0.0.1/hidden','file:///tmp/a'):
        assert not public_web(link)


@pytest.mark.parametrize('channel', ['xiaohongshu', 'diandian'])
@pytest.mark.parametrize('enabled,code', [(False, 'XHS_COLLECTION_DISABLED'), (True, 'DIANDIAN_NOT_CONFIGURED')])
def test_xhs_unavailable_save_is_atomic_and_still_allows_pause(stores, monkeypatch, channel, enabled, code):
    from baoyan.modules.message_sources import scheduled_instruction

    path, notices = stores
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '0' if enabled else '1')
    original = Rule(enabled=True, keywords=['原主题'])
    save(path, 'u', channel, original, 100)

    async def plan(*_):
        return {'web': Rule(enabled=True, keywords=['公开网页']), channel: Rule(enabled=True, keywords=['新主题'])}

    monkeypatch.setattr(scheduled_instruction, 'plan', plan)
    app = FastAPI()
    app.include_router(create_router(notices, path, lambda: 'u', collection_enabled=enabled))
    endpoint = '/web-api/information-messages/scheduled'
    with TestClient(app) as browser:
        prior = browser.get(endpoint).json()
        update = browser.put(endpoint + '/' + channel, json={'enabled': True, 'keywords': ['新主题']})
        instruction = browser.post(endpoint + '/instruction', json={'instruction': '修改两项'})
        for result in (update, instruction):
            assert result.status_code == 503 and result.json()['detail']['code'] == code
        assert browser.get(endpoint).json() == prior
        assert browser.put(endpoint + '/zhihu', json=original.model_dump()).status_code == 200
        paused = browser.put(endpoint + '/' + channel, json=original.model_dump() | {'enabled': False})
        assert paused.status_code == 200
        row = next(item for item in paused.json()['channels'] if item['channel'] == channel)
        assert row['keywords'] == ['原主题'] and not row['enabled'] and row['due'] is None
        # Enabling the peer while offline must not even create the rule.
        peer = 'diandian' if channel == 'xiaohongshu' else 'xiaohongshu'
        assert browser.put(endpoint + '/' + peer, json=original.model_dump()).status_code == 503
        assert browser.get(endpoint).json() == paused.json()


@pytest.mark.parametrize('channel', ['xiaohongshu', 'diandian'])
def test_xhs_recovery_preserves_baseline_and_never_uses_ordinary_search(stores, monkeypatch, channel):
    from functools import partial
    from unittest.mock import AsyncMock
    from baoyan.modules.information_search import diandian, xhs_queue

    path, notices = stores
    settings = SimpleNamespace(data_dir=path.parent, collection_enabled=True)
    search = AsyncMock(return_value={'reference_count': 1})
    ordinary = AsyncMock(side_effect=AssertionError('wrong provider'))
    monkeypatch.setattr(xhs_queue, 'search_xhs_in_worker', ordinary)
    monkeypatch.setattr(diandian, 'search', search)

    def result(n):
        url = 'https://www.xiaohongshu.com/explore/' + str(n) * 24
        return SimpleNamespace(title='天津大学化学系夏令营', url=url, read_text='', excerpt='')

    old, new = result(1), result(2)
    monkeypatch.setattr(diandian, 'collect_sources', AsyncMock(side_effect=[[old], [new, old], [new, old]]))
    save(path, 'u', channel, Rule(enabled=True, keywords=['夏令营']), 100)

    def tick(day):
        dispatch(path, notices, partial(collect, settings), clock=lambda: 100 + day * 86400, owner_active=lambda _: True)
        current = state(path, notices, 'u')
        row = next(r for r in current.channels if r.channel == channel)
        assert row.enabled and row.keywords == ['夏令营']
        return row.error, [item.url for item in current.items]

    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    assert tick(0) == (None, [])
    monkeypatch.delenv('XHS_DIANDIAN_ENABLED')
    assert tick(1) == ('DIANDIAN_NOT_CONFIGURED', [])
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    settings.collection_enabled = False
    assert tick(2) == ('XHS_COLLECTION_DISABLED', [])
    assert search.await_count == 1
    settings.collection_enabled = True
    assert tick(3) == tick(4) == (None, [new.url])
    assert search.await_count == 3
    ordinary.assert_not_awaited()


@pytest.mark.parametrize('channel', ['xiaohongshu', 'diandian'])
def test_stored_xhs_channel_names_share_the_three_worker_limit(stores, channel):
    from baoyan.modules.message_sources.scheduled import Scope, connect

    path, notices = stores
    rule = Rule(enabled=True, keywords=['推免'], scopes=[Scope(school='示例大学')])
    for i, name in enumerate(['xiaohongshu', 'diandian', 'diandian']):
        save(path, f'busy{i}', name, rule, 100)
    with connect(path) as db:
        db.execute("UPDATE keyword_watches SET lease='held', expires=300")
    save(path, 'u', channel, rule, 100)
    save(path, 'other', 'zhihu', rule, 100)
    seen = []

    async def scan(owner, name, *_):
        seen.append((owner, name))
        return []

    dispatch(path, notices, scan, clock=lambda: 100, owner_active=lambda _: True)
    assert seen == [('other', 'zhihu')]
    with connect(path) as db:
        db.execute("UPDATE keyword_watches SET lease=NULL, expires=NULL, due=400 WHERE owner='busy0'")
    dispatch(path, notices, scan, clock=lambda: 101, owner_active=lambda _: True)
    assert seen == [('other', 'zhihu'), ('u', channel)]
