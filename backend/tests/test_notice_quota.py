"""No network, model key or production store. Exercise the actual dispatcher and delivery transaction."""
import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest

import baoyan.accounts as accounts
from baoyan.modules.message_sources.latest import latest
from baoyan.modules.official_notices import following as f, reader, service, store as storage, title_alerts
from baoyan.modules.official_notices.schemas import PageExtraction
from test_notice_title_alerts import FLAG, ORIGIN, SECTION, listing
from test_official_notices import TEXT, data, source

BASE, FIRST, STOP, TAIL = [ORIGIN + f'/zs/{n}.html' for n in range(100, 104)]
TITLE = '合成大学合成院系2027年接收推荐免试研究生通知'
DATE = '2026-09-01'


@pytest.fixture
def host(tmp_path, monkeypatch):
    class Host:
        clock = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)
        store = storage.NoticeStore(tmp_path / 'synthetic.sqlite3')
        target = f.FollowTarget(school='合成大学', department='合成院系', source_url=SECTION)
        active = True
        rows = [(BASE, TITLE + '一', '2026-08-31')]
        calls = []
        reads = []
        limit = None

        def save(self):
            state = f.read(self.store, 'one')
            f.save(self.store, 'one', f.FollowWrite(expected_revision=state['revision'], targets=[self.target],
                   entry_year=2027, enabled=True, periodic=True, schedule=f.NoticeSchedule(interval_minutes=10)))

        async def read(self, url):
            self.reads.append(url)
            if url == SECTION:
                return listing(self.rows)
            label = dict((r[0], r[1]) for r in self.rows).get(url, TITLE + '三')
            page = source(label + '\n' + TEXT + '\n合成院系') | {'url': url, 'title': label,
                                                              '_discovery': {'kind': 'detail'}}
            return page

        async def model(self, config, criteria, page, refs, facts):
            self.calls.append(page['url'])
            if self.limit == page['url']:
                raise service.ModelError('MODEL_QUOTA')
            return PageExtraction(notice=data(), follow_refs=[]), {}, 'synthetic'

        def tick(self, manual=False, engine=None):
            self.clock += timedelta(minutes=10)
            if manual:
                _, identifier = f.start(self.store, 'one', instant=self.clock)
            else:
                identifier = f.dispatch_due(self.store, lambda _: None, instant=self.clock)
            if not identifier:
                return None
            service.execute(identifier, self.store, engine=engine or (
                lambda j, db: service.run(j, db, web=self, model=self.model)))
            job = self.store.get(identifier)
            assert f.finish(self.store, job) is None
            assert f.finish(self.store, job) is None
            return job

        def daily(self, owner='one'):
            return latest(self.store, tmp_path / 'none.db', owner, 'official', self.clock).items

        def prepare(self):
            assert not self.tick()['error']
            self.watermark = f.read(self.store, 'one')['targets'][0]['last_success_at']
            assert self.watermark and not self.daily()
            self.rows.extend([(FIRST, TITLE + '二', DATE), (STOP, TITLE + '三', DATE), (TAIL, TITLE + '四', DATE)])
            self.limit = STOP
            self.calls.clear()
            self.reads.clear()

    h = Host()
    monkeypatch.setenv(FLAG, '1')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    monkeypatch.setattr(storage, 'now', lambda: h.clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: h.clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: h.active and owner == 'one')
    h.store.init()
    f.add_verified(h.store, 'one', h.target)
    h.save()
    return h


def test_partial_preserved_then_resume_once_after_item_leaves_listing(host, monkeypatch):
    monkeypatch.delenv(FLAG)
    host.prepare()
    job = host.tick()
    assert job['error'] == 'MODEL_QUOTA'
    assert host.calls == [FIRST, STOP] and TAIL not in host.reads
    state = f.read(host.store, 'one')
    assert not state['enabled'] and state['last_error'] == 'MODEL_QUOTA'
    assert state['targets'][0]['last_success_at'] == host.watermark
    assert [i.url for i in host.daily()] == [FIRST]
    assert not host.tick() and not host.tick(manual=True)
    assert host.calls == [FIRST, STOP]
    host.rows = host.rows[:2]
    host.limit = None
    host.save()
    host.active = False
    assert not host.tick()
    host.active = True
    assert not host.tick()['error']
    assert host.calls == [FIRST, STOP, STOP, TAIL]
    assert not host.tick()['error']
    assert len(host.daily()) == 3 and {i.url for i in host.daily()} == {FIRST, STOP, TAIL}
    assert not host.daily('two')


def test_search_balance_stops_next_scheduled_and_manual_dispatch(host):
    async def fail(job, db):
        raise service.WebError('MODEL_INSUFFICIENT_BALANCE')
    job = host.tick(engine=fail)
    assert job['error'] == 'MODEL_QUOTA'
    assert not f.read(host.store, 'one')['enabled']
    assert not host.tick() and not host.tick(manual=True)


def test_only_failed_verified_article_can_alert_and_merge_on_recovery(host):
    host.prepare()
    assert host.tick()['error'] == 'MODEL_QUOTA'
    assert [i.url for i in host.daily() if '官网标题' in i.source] == [STOP]
    assert [i.url for i in host.daily() if '官网标题' not in i.source] == [FIRST]
    assert not host.store.notice('one', None, url=STOP)
    assert not host.daily('other')
    assert not host.tick() and not host.tick(manual=True)
    assert host.calls == [FIRST, STOP]
    initial = next(i.received for i in host.daily() if i.url == STOP)
    host.limit = None
    host.save()
    assert not host.tick()['error']
    assert len(host.daily()) == 3 and not any('官网标题' in i.source for i in host.daily())
    assert next(i.received for i in host.daily() if i.url == STOP) == initial


@pytest.mark.parametrize('mode', ['manual', 'baseline', 'disabled', 'no_date', 'permission'])
def test_no_alert_without_verified_periodic_new_detail(host, monkeypatch, mode):
    if mode == 'baseline':
        host.rows.append((STOP, TITLE + '三', DATE))
        host.limit = STOP
    else:
        host.prepare()
    if mode == 'disabled':
        monkeypatch.delenv(FLAG)
    elif mode == 'no_date':
        host.rows[2] = (STOP, TITLE + '三', '')
    elif mode == 'permission':
        host.active = False
        assert host.tick() is None and host.calls == []
        return
    job = host.tick(manual=mode == 'manual')
    assert job['error'] == 'MODEL_QUOTA'
    assert not any('官网标题' in i.source for i in host.daily())
    assert not host.store.notice('one', None, url=STOP)
    if mode == 'baseline':
        assert not host.daily()


def test_real_reader_numeric_path_requires_matching_article_stamp():
    html = (f'<title>{TITLE}</title><h1>{TITLE}</h1><div class="publish">发布时间：{DATE}</div>'
            f'<article>{TEXT}</article>').encode()
    page = reader.direct_read(STOP, service.DOMAINS, downloaded=(STOP, 'text/html', html))
    day = date.fromisoformat(DATE)
    assert page['_discovery']['kind'] == 'unknown'
    assert title_alerts._confirmed_detail(page, STOP, TITLE, day)
    assert not title_alerts._confirmed_detail(page, STOP, TITLE, day + timedelta(days=1))
    for changes in [
        {'title': '其他院系招生考试说明'}, {'url': ORIGIN + '/other/102.html'}, {'text_truncated': True},
        {'_discovery': {}}, {'_discovery': {'kind': 'unknown'}}, {'_discovery': {'kind': 'section'}},
        {'text': '请确认您的身份，完成安全验证' + ('网页' * 380)},
        {'text': '校内服务提示：Please verify you are human.'}, {'text': TITLE + '\n发布时间：' + DATE},
    ]:
        assert not title_alerts._confirmed_detail(page | changes, STOP, TITLE, day)


def test_reader_fallback_surfaces_low_balance_without_retrying(monkeypatch):
    calls = []

    def inaccessible(*args):
        raise service.WebError('OFFICIAL_CONNECTION_FAILED')

    async def empty(*args):
        calls.append(1)
        raise service.WebError('MODEL_INSUFFICIENT_BALANCE')

    monkeypatch.setattr(reader, 'direct_read', inaccessible)
    monkeypatch.setattr(reader.NativeWeb, 'read', empty)
    web = reader.NoticeWeb(service.NativeSettings('synthetic', 'synthetic'), domains=service.DOMAINS)
    with pytest.raises(service.WebError) as error:
        asyncio.run(web.read(STOP))
    assert error.value.code == 'MODEL_INSUFFICIENT_BALANCE' and calls == [1]
