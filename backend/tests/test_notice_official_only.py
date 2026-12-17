"""Exercise the explicit official-title option using only in-memory transports."""
from datetime import timedelta
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.message_sources import latest
from baoyan.modules.official_notices import following as f, reader, service
from test_notice_quota import BASE, DATE, FIRST, FLAG, SECTION, STOP, TAIL, TITLE, host


def test_campus_title_alerts_require_matching_office_and_feature(monkeypatch):
    target = dict(school='中国传媒大学', department='招生处', background=True)
    monkeypatch.delenv('OFFICIAL_NOTICE_TITLE_ALERTS', raising=False)
    assert not service.registered_watch(target, ())
    monkeypatch.setenv('OFFICIAL_NOTICE_TITLE_ALERTS', '1')
    assert service.registered_watch(target, ()) == (
        'https://yz.cuc.edu.cn/8549/list.htm',
        'https://yz.cuc.edu.cn/tm/list.htm',
        'https://yz.cuc.edu.cn/8544/list.htm',
    )
    for other in [dict(department='研究生院'), dict(school='其他大学'), dict(background=False)]:
        assert not service.registered_watch(dict(target, **other), ())


@pytest.fixture
def panel(host, monkeypatch, tmp_path):
    monkeypatch.setitem(official_direct._ADMISSIONS, (host.target.school, host.target.department), SECTION)
    host.target = host.target.model_copy(update={'source_url': ''})
    host.queue = []
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    monkeypatch.delenv('MODEL_API_KEY', raising=False)

    class Clock(f.datetime):
        @classmethod
        def now(cls, tz=None):
            return host.clock.astimezone(tz)

    monkeypatch.setattr(f, 'datetime', Clock)
    monkeypatch.setattr(latest, 'datetime', Clock)
    app = FastAPI()
    app.include_router(f.create_router(host.store, lambda: 'one', host.queue.append))
    app.include_router(latest.create_router(host.store, tmp_path/'x', tmp_path/'m', lambda: 'one'))
    host.client = TestClient(app)

    def save(code=200, **changes):
        payload = dict(expected_revision=f.read(host.store, 'one')['revision'], targets=[host.target.model_dump()],
                       entry_year=2027, enabled=True, periodic=True, schedule=dict(interval_minutes=10))
        response = host.client.put('/following', json=payload | changes)
        assert response.status_code == code
        return response.json()
    return save


def test_options_match_allowed_directories_without_fetching(panel, host, monkeypatch):
    endpoint = '/following/official-options'
    assert host.target.model_dump() in host.client.get(endpoint).json()
    monkeypatch.setitem(official_direct._ADMISSIONS, (host.target.school, host.target.department),
                        'https://example.org/redirect')
    assert host.target.model_dump() not in host.client.get(endpoint).json()
    monkeypatch.delenv(FLAG)
    assert host.client.get(endpoint).json() == []
    assert not host.queue and not host.reads


def complete(host, direct=False):
    identifier = host.queue.pop()
    if direct:
        service.execute(identifier, host.store)
    else:
        service.execute(identifier, host.store, engine=lambda j, db: service.run(j, db, web=host, model=host.model))
    job = host.store.get(identifier)
    assert f.finish(host.store, job) is None
    assert not job['usage']['model_requests'] and not job['usage']['search_requests']
    return job


def test_no_key_baseline_manual_automatic_and_no_digest(panel, host, monkeypatch):
    def disallowed(*args):
        pytest.fail('paid service accessed')

    monkeypatch.setattr(service.NativeSettings, 'from_env', disallowed)
    monkeypatch.setattr('baoyan.modules.message_sources.digest_model.summarize', disallowed)
    assert not host.client.get('/following').json()['official_only']
    assert panel(official_only=True)['running']
    assert complete(host)['status'] == 'succeeded'
    assert not host.daily() and host.reads == [SECTION]
    assert panel()['official_only'] and not host.queue
    host.rows.extend([(FIRST, TITLE + '旧', '2026-08-01'), (STOP, TITLE + '三', DATE)])
    host.clock += timedelta(minutes=11)
    assert host.client.post('/following/check').json()['running']
    assert complete(host)['status'] == 'succeeded'
    assert host.reads == [SECTION, SECTION, STOP]
    assert not host.store.notice('one', None, url=STOP)
    assert not f.feed(host.store, 'one').total and not host.daily('two')
    assert [item.url for item in host.daily() if '官网标题' in item.source] == [STOP]
    path = '/web-api/information-messages/latest'
    version = host.client.get(path, params={'channel': 'official'}).json()['version']
    assert host.client.post(path + '/summary', params={'version': version, 'channel': 'official'}).json() == {'text': ''}
    host.rows.append((TAIL, TITLE + '四', DATE))
    assert host.tick()['status'] == 'succeeded'
    assert host.tick()['status'] == 'succeeded'
    assert {i.url for i in host.daily()} == {STOP, TAIL} and not host.calls
    assert host.reads.count(STOP) == host.reads.count(TAIL) == 1


@pytest.mark.parametrize('mode', ['custom', 'mixed', 'off', 'inactive', 'broken'])
def test_reject_unapproved_without_partial_save(panel, host, monkeypatch, mode):
    state = f.read(host.store, 'one')
    targets = [host.target.model_dump()]
    error = 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE'
    if mode == 'custom':
        targets[0]['source_url'] = SECTION
    if mode == 'mixed':
        targets.append(dict(school='合成大学', department='其他学院'))
    if mode == 'off':
        monkeypatch.delenv(FLAG)
    if mode == 'inactive':
        host.active = False
        error = 'FOLLOW_OWNER_INACTIVE'
    if mode == 'broken':
        def unavailable(owner):
            raise sqlite3.OperationalError
        monkeypatch.setattr('baoyan.accounts.can_run_background_job', unavailable)
        error = 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    assert panel(409, official_only=True, targets=targets)['detail']['code'] == error
    assert not host.queue and f.read(host.store, 'one') == state


def test_opted_schedule_and_pause_remain_private(panel, host, monkeypatch):
    panel(official_only=True)
    assert not complete(host)['error']
    prior = f.read(host.store, 'one')
    other = f.FollowTarget(school='合成大学', department='其他学院')
    panel(409, targets=[host.target.model_dump(), other.model_dump()])
    with pytest.raises(f.Conflict):
        f.add_verified(host.store, 'one', other)
    assert f.read(host.store, 'one') == prior
    host.rows.append((STOP, TITLE+'三', DATE))
    monkeypatch.delenv(FLAG)
    assert not host.tick() and host.client.post('/following/check').status_code == 409
    assert panel(periodic=False)['official_only']
    monkeypatch.setenv(FLAG, '1')
    assert not host.tick()
    assert panel(enabled=False)['official_only'] and not host.tick(manual=True)
    assert not host.daily() and not host.calls
    panel()
    assert host.tick()['status'] == 'succeeded' and [i.url for i in host.daily()] == [STOP]


def test_restore_full_after_month_without_realert_or_new_unread_on_old_article(panel, host, monkeypatch):
    panel(official_only=True)
    complete(host)
    host.rows.append((STOP, TITLE+'三', DATE))
    assert host.tick()['status'] == 'succeeded' and [i.url for i in host.daily()] == [STOP]
    host.clock += timedelta(days=32)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    assert panel()['official_only'] and not host.tick()['error'] and not host.calls
    assert not panel(official_only=False)['official_only']
    assert not host.tick()['error'] and host.calls == [STOP]
    assert not host.daily()
    record = host.store.notice('one', None, url=STOP)
    assert f.feed(host.store, 'one').total == 1
    host.store.read_notice('one', record['id'])
    panel(official_only=True)
    assert not host.tick()['error'] and not host.daily()
    panel(official_only=False)
    assert not host.tick()['error'] and not host.daily()
    assert not f.feed(host.store, 'one').unread and host.calls == [STOP]


@pytest.mark.parametrize('fault', ['redirect', 'connection', 'mismatch', 'access', 'wrong_date'])
def test_strict_direct_reader_recovers_without_paid_fallback(panel, host, monkeypatch, fault):
    from test_official_notices import TEXT
    problem = fault

    def fetch(url, domains, *, check_redirect):
        host.reads.append(url)
        assert domains == ('synthetic.edu.cn',)
        if url == SECTION:
            markup = ''.join(f'<li><a href="{url}">{name}</a>{date}</li>' for url, name, date in host.rows)
            html = '<title>研究生招生</title><h1>合成大学合成院系</h1><ul>' + markup + '</ul>'
        else:
            assert url == STOP
            if problem == 'redirect':
                check_redirect('https://other.synthetic.edu.cn/other')
            if problem == 'connection':
                raise service.WebError('OFFICIAL_CONNECTION_FAILED')
            name = TITLE+('错' if problem == 'mismatch' else '三')
            body = '访问受限，请完成安全验证' if problem == 'access' else TEXT
            if problem == 'wrong_date':
                body = body.replace('2026年9月1日', '2026年9月5日')
            html = f'<title>{name}</title><h1>{name}</h1><article class="publish">{body}</article>'
        return url, 'text/html;charset=utf-8', html.encode()
    monkeypatch.setattr(reader, 'download', fetch)
    panel(official_only=True)
    assert complete(host, direct=True)['status'] == 'succeeded'
    host.rows.append((STOP, TITLE + '三', DATE))
    host.clock += timedelta(minutes=11)
    host.client.post('/following/check')
    failed = complete(host, direct=True)
    assert failed['status'] == 'partial' and not host.daily()
    assert host.reads == [SECTION, SECTION, STOP]
    problem = None
    restored = host.tick(engine=service.run)
    assert restored['status'] == 'succeeded' and [i.url for i in host.daily()] == [STOP]
    assert not restored['usage']['model_requests'] and not restored['usage']['search_requests']


@pytest.mark.parametrize('when', ['queued', 'fetched', 'finish'])
def test_revoked_access_prevents_delivery_and_recovers(panel, host, monkeypatch, when):
    panel(official_only=True)
    complete(host)
    host.rows.append((STOP, TITLE+'三', DATE))
    host.clock += timedelta(minutes=11)
    host.client.post('/following/check')
    identifier = host.queue.pop()
    read = host.read

    async def intercept(url):
        page = await read(url)
        if url == STOP and when == 'fetched':
            host.active = False
        return page

    host.read = intercept
    if when == 'queued':
        host.active = False
    service.execute(identifier, host.store, engine=lambda j, db: service.run(j, db, web=host, model=host.model))
    host.active = False
    assert not f.finish(host.store, host.store.get(identifier))
    assert not host.daily() and not host.calls
    if when == 'queued':
        assert host.reads == [SECTION]
    assert not host.tick()
    host.active = True
    host.read = read
    assert not host.tick()['error'] and [i.url for i in host.daily()] == [STOP]


def test_no_key_mixed_paid_account_not_reenabled_or_retried(panel, host, monkeypatch):
    monkeypatch.setattr('baoyan.accounts.can_run_background_job', lambda owner: owner in ('one', 'two'))
    f.add_verified(host.store, 'two', host.target)
    prior = f.read(host.store, 'two')
    panel(official_only=True)
    complete(host)
    host.rows.append((STOP, TITLE+'三', DATE))
    assert host.tick()['_owner'] == 'one'
    assert [i.url for i in host.daily()] == [STOP] and not host.daily('two')
    assert f.read(host.store, 'two') == prior
    assert not host.calls


def test_do_not_consume_a_future_official_title_before_publication(panel, host):
    panel(official_only=True)
    complete(host)
    host.rows.append((STOP, TITLE+'三', '2026-09-02'))
    read = host.read

    async def tomorrow(url):
        page = await read(url)
        if url == STOP:
            page['_discovery']['publication_text'] = '发布日期：2026-09-02'
            page['text'] = page['text'].replace('2026年9月1日', '2026年9月2日')
        return page

    host.read = tomorrow
    assert not host.tick()['error'] and STOP not in host.reads and not host.daily()
    host.clock += timedelta(days=1)
    assert not host.tick()['error'] and [i.url for i in host.daily()] == [STOP]
    assert not host.tick()['error'] and [i.url for i in host.daily()] == [STOP]


def test_rejected_listings_do_not_accumulate_and_displace_new_titles(panel, host):
    panel(official_only=True)
    complete(host)
    for day in range(3):
        host.rows = [(BASE,TITLE+'一','2026-08-31')] + [
            (f'{SECTION.rsplit("/",1)[0]}/{day+1}{j:02}.html', TITLE+'名单', DATE) for j in range(5)]
        job = host.tick()
        assert job['status'] == 'succeeded' and not host.daily()
        assert not job['_follow']['listings'][SECTION]['waiting']
        assert set(host.reads) == {SECTION}
    host.rows.append((STOP, TITLE+'三', DATE))
    assert not host.tick()['error'] and [i.url for i in host.daily()] == [STOP]


@pytest.mark.parametrize('resume_first', [True, False])
def test_previous_full_job_cannot_restart_in_title_only_mode(panel, host, monkeypatch, resume_first):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    panel(official_only=False)
    assert complete(host)['status'] == 'succeeded'
    host.rows.append((STOP, TITLE+'三', DATE))

    async def interrupted(job, store):
        raise service.WebError('OFFICIAL_CONNECTION_FAILED')
    task = host.tick(engine=interrupted)
    assert task['status'] == 'failed'
    if resume_first:
        prior = host.store.action('one', task['id'], resume=True)
        assert panel(409, official_only=True)['detail']['code'] == 'FOLLOW_CHECK_ACTIVE'
        service.execute(prior['id'], host.store, engine=interrupted)
    assert panel(official_only=True)['official_only']
    with pytest.raises(f.Conflict, match='NOTICE_NOT_RESUMABLE'):
        host.store.action('one', task['id'], resume=True)
    assert not host.tick()['error'] and [i.url for i in host.daily()] == [STOP]
    assert not host.calls


def test_stopped_full_follow_can_explicitly_switch_modes_without_losing_pending_rows(panel, host, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    panel(official_only=False)
    complete(host)
    host.rows.extend([(STOP, TITLE+'三', DATE), (TAIL, TITLE+'四', DATE)])
    host.limit = STOP
    assert host.tick()['error'] == 'MODEL_QUOTA'
    assert [i.url for i in host.daily()] == [STOP]
    assert not host.tick()
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    assert panel(official_only=True)['official_only']
    assert not host.tick()['error'] and {i.url for i in host.daily()} == {STOP, TAIL}
    assert len(host.daily()) == 2 and host.calls == [STOP]
    assert not f.feed(host.store, 'one').total


@pytest.mark.parametrize('mode', ['ordinary', 'duplicate', 'unavailable', 'pending'])
def test_registry_adds_column_without_erasing_prior_delivery(panel, host, monkeypatch, mode):
    from test_notice_title_alerts import listing

    panel(official_only=True)
    complete(host)
    original = host.read
    extra = SECTION.replace('list.htm', 'other.htm')
    first = True
    host.rows.append((STOP, TITLE+'三', DATE))

    async def new_page(url):
        if mode == 'pending' and first and url == STOP:
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        if url != extra:
            return await original(url)
        host.reads.append(url)
        if mode == 'unavailable' and first:
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        rows = [(TAIL, TITLE+'四', DATE)]
        if mode == 'duplicate':
            rows.append((STOP, TITLE+'三', DATE))
        return listing(rows) | {'url': extra}
    host.read = new_page
    if mode == 'pending':
        assert host.tick()['status'] == 'partial'
        first = False
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), extra)
    job = host.tick()
    assert [i.url for i in host.daily()] == [STOP] and TAIL not in host.reads
    first = False
    assert not host.tick()['error']
    assert [i.url for i in host.daily()] == [STOP] and TAIL not in host.reads
    assert job['_follow']['since'] and not host.calls
