"""An interrupted official-only check cannot acknowledge missed publication windows."""
from datetime import timedelta

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following as f, service
from test_notice_official_only import panel
from test_notice_quota import DATE, FIRST, SECTION, STOP, TAIL, TITLE, host
from test_notice_title_alerts import listing

OTHER = SECTION.replace('list.htm', 'secondary.htm')


@pytest.mark.parametrize('offline', [SECTION, OTHER])
@pytest.mark.parametrize('error', ['OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_HTTP_ERROR'])
def test_one_verified_column_keeps_its_window_when_the_other_baseline_fails(
        host, panel, monkeypatch, offline, error):
    unit = host.target.school, host.target.department
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, unit, OTHER)
    failed = True
    original = host.read
    previous = [(TAIL, TITLE+'四', DATE)]

    async def fetch(url):
        if url in (SECTION, OTHER):
            host.reads.append(url)
            if url == offline and failed:
                raise service.WebError(error)
            return listing(previous if url == offline else host.rows) | {'url': url}
        result = await original(url)
        if url == FIRST:
            result['title'] = TITLE+'二'
            result['text'] = result['text'].replace(TITLE+'三', TITLE+'二')
        return result

    host.read = fetch
    panel(official_only=True)
    identifier = host.queue.pop()
    service.execute(identifier, host.store, engine=lambda j, db: service.run(j, db, web=host, model=host.model))
    job = host.store.get(identifier)
    assert not f.finish(host.store, job)
    assert job['status'] == 'partial' and not host.daily()
    target = host.client.get('/following').json()['targets'][0]
    assert target['last_error'] == error and not target['last_success_at']
    assert panel()['official_only']
    host.rows.append((STOP, TITLE+'三', DATE))
    partial = host.tick()
    assert partial['warnings'] == [error]
    assert [item.url for item in host.daily()] == [STOP]
    assert f.read(host.store, 'one')['last_error'] == 'FOLLOW_SOME_FAILED'
    assert not f.read(host.store, 'one')['targets'][0]['last_success_at']
    failed = False
    assert host.tick()['status'] == 'succeeded'
    assert [item.url for item in host.daily()] == [STOP] and TAIL not in host.reads
    assert not f.read(host.store, 'one')['last_error']
    previous.append((FIRST, TITLE+'二', DATE))
    assert host.tick()['status'] == 'succeeded'
    assert {item.url for item in host.daily()} == {FIRST, STOP}
    assert not host.calls and not host.daily('other')
    assert not f.read(host.store, 'one').get('_title_baselines')


@pytest.mark.parametrize('error', ['OFFICIAL_ACCESS_RESTRICTED', 'SECTION_IDENTITY_UNVERIFIED',
                                   'OFFICIAL_TLS_INVALID', 'OFFICIAL_REDIRECT_BLOCKED'])
def test_refusal_or_identity_uncertainty_never_authorizes_a_partial_baseline(host, panel, monkeypatch, error):
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), OTHER)
    original = host.read

    async def denied(url):
        if url == OTHER:
            raise service.WebError(error)
        return await original(url)

    host.read = denied
    panel(official_only=True)
    identifier = host.queue.pop()
    service.execute(identifier, host.store, engine=lambda j, db: service.run(j, db, web=host, model=host.model))
    job = host.store.get(identifier)
    assert not f.finish(host.store, job)
    assert job['status'] == 'partial' and not host.daily()
    state = f.read(host.store, 'one')
    assert not state.get('_title_baselines') and not state['targets'][0]['last_success_at']
    assert not host.calls


def test_backoff_cannot_report_complete_until_visible_detail_recovers(host, panel):
    from test_notice_official_only import complete

    panel(official_only=True)
    assert complete(host)['status'] == 'succeeded'
    before = f.read(host.store, 'one')['targets'][0]['last_success_at']
    host.rows.append((STOP, TITLE+'三', DATE))
    original = host.read

    async def delayed(url):
        if url == STOP:
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        return await original(url)

    host.read = delayed
    assert host.tick()['status'] == host.tick()['status'] == 'partial'
    host.read = original
    assert host.tick()['status'] == 'partial' and STOP not in host.reads
    current = host.client.get('/following').json()
    assert current['last_error'] == 'FOLLOW_SOME_FAILED'
    assert current['targets'][0]['last_success_at'] == before
    assert current['targets'][0]['last_error'] == 'FOLLOW_CHECK_INCOMPLETE'
    host.clock += timedelta(hours=1)
    assert host.tick()['status'] == 'succeeded'
    assert not f.read(host.store, 'one')['last_error']
    assert [item.url for item in host.daily()] == [STOP] and not host.calls
