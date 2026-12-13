"""Public-list titles stay distinct from verified notice bodies and revisions."""
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest

import baoyan.accounts as accounts
from baoyan.modules.message_sources.latest import latest
from baoyan.modules.official_notices import following as f, reader, service, store as storage, title_alerts
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import TEXT, data, source

ORIGIN = 'https://synthetic.edu.cn'
SECTION = ORIGIN + '/zs/list.htm'
ARTICLE = ORIGIN + '/zs/123.html'
EXTERNAL = 'https://mp.weixin.qq.com/s/Our_Synthetic_Article'
TITLE = '【硕士招生】合成院系2027年统考招生专业目录速览'
FLAG = 'OFFICIAL_NOTICE_TITLE_ALERTS'


@pytest.fixture
def network(monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    requests = []
    redirects = {ARTICLE: (302, EXTERNAL)}
    monkeypatch.setattr(reader, 'public_addresses', lambda host, port: ['192.0.2.1'])
    monkeypatch.setattr(reader, 'connect_public_origin', lambda *_: None)

    class Connection:
        def __init__(self, host, port, timeout):
            assert host == 'synthetic.edu.cn'

        def request(self, method, path, headers):
            requests.append(ORIGIN + path)

        def getresponse(self):
            status, target = redirects[requests[-1]]
            return SimpleNamespace(status=status, getheader=lambda name: target)

        def close(self):
            pass

    monkeypatch.setattr(reader, 'http', SimpleNamespace(client=SimpleNamespace(HTTPConnection=Connection, HTTPException=reader.http.client.HTTPException)))
    return requests, redirects


@pytest.mark.parametrize('status,target,marker', [
    (302, EXTERNAL, True),
    (302, 'https://mp.weixin.qq.com/s?__biz=12345678&mid=1&idx=2', True),
    (301, EXTERNAL, False), (307, EXTERNAL, False), (308, EXTERNAL, False),
    (302, 'https://mp.weixin.qq.com/s?mid=1&idx=3', False),
    (302, 'https://mp.weixin.qq.com/s?__biz=12345678&mid=1&mid=1&idx=2', False),
    (302, 'https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha', False),
    (302, 'https://mp.weixin.qq.com@other.invalid/s/x', False),
    (302, 'https://mp.weixin.qq.com.evil.invalid/s/x', False),
    (302, 'http://mp.weixin.qq.com/s/x', False),
    (302, 'https://other.edu.cn/notice/123.html', False),
    (302, None, False),
])
def test_only_explicit_first_302_can_mark_and_never_read_destination(network, status, target, marker):
    requests, redirects = network
    redirects[ARTICLE] = (status, target)
    with pytest.raises(service.WebError) as error:
        reader.download(ARTICLE, ('synthetic.edu.cn',))
    assert error.value.code == 'OFFICIAL_REDIRECT_BLOCKED'
    assert isinstance(error.value, title_alerts.ArticleRedirect) == marker
    assert requests == [ARTICLE]


def test_redirect_chain_and_feature_off_stay_blocked(network, monkeypatch):
    requests, redirects = network
    redirects[SECTION] = (302, ARTICLE)
    with pytest.raises(service.WebError) as error:
        reader.download(SECTION, ('synthetic.edu.cn',))
    assert not isinstance(error.value, title_alerts.ArticleRedirect)
    monkeypatch.delenv(FLAG)
    with pytest.raises(service.WebError) as error:
        reader.download(ARTICLE, ('synthetic.edu.cn',))
    assert not isinstance(error.value, title_alerts.ArticleRedirect)
    assert requests == [SECTION, ARTICLE, ARTICLE]


def listing(rows):
    markup = ''.join(f'<li><a href="{url}">{label}</a>{stamp}</li>' for url, label, stamp in rows)
    html = '<title>研究生招生</title><h1>合成大学合成院系</h1><ul>' + markup + '</ul>'
    return reader.direct_read(SECTION, service.DOMAINS,
                              downloaded=(SECTION, 'text/html', html.encode()))


@pytest.mark.parametrize('mode', ['normal', 'same_day', 'baseline', 'old', 'future', 'no_date',
                                  'attachment', 'disabled', 'bad_origin', 'rollback', 'partial'])
def test_title_alert_and_body_upgrade_in_one_owner_transaction(tmp_path, monkeypatch, network, mode):
    requests, redirects = network
    clock = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    monkeypatch.delenv(FLAG)
    store = storage.NoticeStore(tmp_path / 'old.sqlite3')
    store.init()
    with store.db() as db:
        assert not title_alerts.exists(db)
    target = f.FollowTarget(school='合成大学', department='合成院系', source_url=SECTION)
    f.add_verified(store, 'one', target)
    state = f.read(store, 'one')
    f.save(store, 'one', f.FollowWrite(expected_revision=state['revision'], targets=[target],
           entry_year=2027, enabled=True, periodic=True, schedule=f.NoticeSchedule(interval_minutes=10)))
    base = (ORIGIN + '/zs/100.html', '合成大学合成院系硕士招生通知', '2026-08-31')
    stamp = {'old': '2026-08-20', 'future': '2026-09-03', 'no_date': ''}.get(mode, '2026-09-01')
    candidate = (ARTICLE, TITLE, stamp)
    rows = [base, candidate] if mode == 'baseline' else [base]
    ready = False
    body = TEXT + '\n合成院系'
    remote = reader.NoticeWeb(service.NativeSettings('synthetic', 'synthetic'),
                              domains=service.DOMAINS, school_scoped=True)

    class Web:
        async def read(self, url):
            if url == SECTION:
                return listing(rows)
            if url == ARTICLE and not ready:
                if mode == 'attachment':
                    raise title_alerts.ArticleRedirect(ORIGIN + '/attach.pdf')
                if mode == 'bad_origin':
                    raise service.WebError('OFFICIAL_REDIRECT_BLOCKED')
                return await remote.read(url)
            return source(body if url == ARTICLE else TEXT + '\n合成院系') | {'url': url}

    async def model(config, criteria, page, refs, facts):
        assert page['url'] != ARTICLE or ready
        return PageExtraction(notice=data(), follow_refs=[]), {}, 'synthetic'

    def tick(rollback=False):
        identifier = f.dispatch_due(store, lambda _: None, instant=clock)
        assert identifier
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert not job.get('error') and 'mp.weixin.qq.com' not in json.dumps(job)
        if rollback:
            with store.db() as db:
                db.execute('BEGIN IMMEDIATE')
                f.finish(store, job, transaction=db)
                assert title_alerts.exists(db)
                db.rollback()
                assert not title_alerts.exists(db)
                db.execute('BEGIN IMMEDIATE')
                f.recover_pending_finishes(store, db)
        assert f.finish(store, job) is None
        assert f.finish(store, job) is None
        return job

    def daily(owner='one', when=None):
        return latest(store, tmp_path/'none.db', owner, 'official', when or clock)

    tick()
    assert not daily().items
    if mode != 'disabled':
        monkeypatch.setenv(FLAG, '1')
    clock += timedelta(minutes=10)
    first_seen = clock
    rows = [candidate] if mode == 'partial' else [base, candidate]
    job = tick(rollback=mode == 'rollback')
    assert 'OFFICIAL_REDIRECT_BLOCKED' in job['warnings']
    assert not store.notice('one', None, url=ARTICLE)
    assert not f.feed(store, 'one').total and not daily('other').items
    assert not latest(store, tmp_path/'none.db', 'one', 'wechat', clock).items
    if mode in ('baseline', 'old', 'future', 'no_date', 'attachment', 'disabled', 'bad_origin'):
        assert not daily().items
        return
    actual = daily().items
    assert len(actual) == 1 and actual[0].title == TITLE and actual[0].url == ARTICLE
    assert '官网标题' in actual[0].source and stamp in actual[0].source
    assert requests == [ARTICLE]
    with store.db() as db:
        assert db.execute('SELECT COUNT(*) FROM notice_listing_alerts').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM notice_versions').fetchone()[0] == 1
    store.init()
    clock += timedelta(minutes=10)
    if mode == 'same_day':
        ready = True
    else:
        rows = [base, (ARTICLE, TITLE + '（修订）', stamp)]
        tick()
        assert len(daily().items) == 1 and daily().items[0].title.endswith('（修订）')
        assert daily().items[0].received == actual[0].received
        clock += timedelta(days=1)
        ready = True
    tick()
    assert len(daily().items) == int(mode == 'same_day')
    assert len(daily(when=first_seen).items) == 1
    assert '官网标题' not in daily(when=first_seen).items[0].source
    assert f.feed(store, 'one').unread == 1
    assert not daily('other').items
    with store.db() as db:
        assert not db.execute('SELECT * FROM notice_listing_alerts').fetchall()
    clock += timedelta(minutes=10)
    body += '\n新发布补充要求，增加面试环节。'
    tick()
    assert len(daily().items) == 1
    assert f.feed(store, 'one').items[0].kind == 'updated'


@pytest.mark.parametrize('label,stamp,url,valid', [
    (TITLE, '2026-09-01', ARTICLE, True),
    ('2026-09-01' + TITLE, '', ARTICLE, True),
    ('2026-09-01' + TITLE, '2026-09-02', ARTICLE, False),
    (TITLE, '2026-02-31', ARTICLE, False),
    (TITLE, '2026-09-01 2026-08-31', ARTICLE, False),
    (TITLE, '', ARTICLE, False),
    (TITLE, '2026-09-01', ARTICLE + '?next=offsite', False),
    (TITLE, '2026-09-01', ARTICLE.replace('synthetic', 'other'), False),
    (TITLE, '2026-09-01', ARTICLE.replace('https', 'http'), False),
    (TITLE, '2026-09-01', ORIGIN + '/visit/redirect', False),
    ('【置顶】' + TITLE, '2026-09-01', ARTICLE, False),
    ('合成大学其他学院硕士招生复试通知', '2026-09-01', ARTICLE, False),
    ('其他大学合成院系硕士招生复试通知', '2026-09-01', ARTICLE, False),
])
def test_require_one_live_row_with_unambiguous_date_and_official_local_url(label, stamp, url, valid):
    context = {'school': '合成大学', 'department': '合成院系'}
    page = listing([(url, label, stamp)])
    assert bool(title_alerts.listing_row(page, url, context)) == valid
    if valid:
        assert not title_alerts.listing_row(page, url, {'school': '合成大学', 'department': '机械学院'})
        page['text'] += '\n' + page['text']
        assert not title_alerts.listing_row(page, url, context)


def test_summary_distinguishes_title_alerts_from_documents(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager
    from baoyan.modules.message_sources import digest_model

    @asynccontextmanager
    async def client(*_, **__):
        yield None

    seen = []

    async def model(prompt, **kwargs):
        seen.append((json.loads(prompt), kwargs['skill_instructions']))
        return SimpleNamespace(status='completed', answer='合成院系发布统考招生专业目录。')

    settings = SimpleNamespace(model='synthetic', thinking_mode=False, uses_responses=False)
    monkeypatch.setattr(digest_model, 'ModelSettings', SimpleNamespace(for_choice=lambda _: settings))
    monkeypatch.setattr(digest_model, 'create_model_client', client)
    monkeypatch.setattr(digest_model, 'run_model', model)
    normal = {'source': '合成大学 · 合成院系', 'title': '招生通知'}
    alert = {'source': '合成大学 · 合成院系栏目 · 2026-09-01 发布 · 官网标题', 'title': TITLE}
    asyncio.run(digest_model.summarize([normal]))
    asyncio.run(digest_model.summarize([normal, alert]))
    assert seen[1][0] == [normal, alert]
    assert '官网标题' not in seen[0][1] and '不声称已阅读正文' in seen[1][1]


def test_synthetic_owner_separation_for_the_same_listing(tmp_path, monkeypatch):
    monkeypatch.setenv(FLAG, '1')
    store = storage.NoticeStore(tmp_path / 'trial.sqlite3')
    store.init()
    when='2026-09-01T01:00:00+00:00'
    body={'revision':1,'source':{'url': ARTICLE}}
    context={'background':True, 'since':when, 'cutoff':when,
             'school':'合成大学','department':'合成院系', 'listings':{
                 SECTION:{'waiting':[{'url':ARTICLE,'new_listing':True,'since':when}], 'baseline':[]}}}
    state={'sections': {SECTION:{}}, 'article_redirects':{ARTICLE:SECTION},
           'sources':{SECTION:listing([(ARTICLE,TITLE,'2026-09-01')])}}
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        for key in ['one','two','one']:
            job={'_owner':key, '_follow':context, '_state':state, 'status':'partial'}
            title_alerts.record(db,job,when,timezone.utc)
        assert db.execute('SELECT count(*) FROM notice_listing_alerts').fetchone()[0] == 2
        assert title_alerts.promote(db, 'one', context, body, '2026-09-02T00:00:00Z') == when
        assert db.execute('SELECT owner FROM notice_listing_alerts').fetchone()[0] == 'two'
        assert not list(title_alerts.entries(db,'one',(0, 2_000_000_000)))
        assert len(list(title_alerts.entries(db,'two',(0,2_000_000_000)))) == 1


@pytest.mark.parametrize('mode',['fresh_column','baseline','cancelled','manual','permission','untagged','archive'])
def test_synthetic_ineligible_title_never_creates_table(tmp_path, monkeypatch, mode):
    monkeypatch.setenv(FLAG, '1')
    store = storage.NoticeStore(tmp_path/'trial.sqlite3')
    store.init()
    when='2026-09-01T01:00:00+00:00'
    item={'url': ARTICLE,'since':when,'new_listing':mode!='fresh_column'}
    context={'background':mode!='manual', 'since':when, 'cutoff':when,
             'school':'合成大学','department':'合成院系', 'listings':{
                 SECTION:{'waiting':[item], 'baseline':[ARTICLE] if mode=='baseline' else []}}}
    state={'sections': {SECTION:{}}, 'article_redirects':{ARTICLE:SECTION} if mode!='untagged' else {},
           'sources':{SECTION:listing([(ARTICLE,TITLE,'2026-09-01')])}}
    if mode=='archive':state['sources'][SECTION]['_discovery']['first_page']=SECTION
    job={'_owner':'one','_follow':context,'_state':state,'status':'partial','cancel_requested':mode=='cancelled'}
    if mode=='permission': job['error']='FOLLOW_OWNER_INACTIVE'
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        title_alerts.record(db,job,when,timezone.utc)
        assert not title_alerts.exists(db)
