"""Scheduled full-text mode preserves the observed column across initial transient failure."""
from datetime import timedelta

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following as f, service
from test_notice_quota import DATE, FIRST, SECTION, STOP, TAIL, TITLE, host
from test_notice_registered import configure
from test_notice_title_alerts import listing

OTHER = SECTION.replace('list.htm', 'secondary.htm')


@pytest.mark.parametrize('offline', [SECTION, OTHER])
@pytest.mark.parametrize('error', ['OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_HTTP_ERROR'])
def test_full_article_live_column_and_recovered_column_keep_separate_baselines(host, monkeypatch, offline, error):
    unit = host.target.school, host.target.department
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, unit, OTHER)
    host.clock -= timedelta(days=1)
    configure(host, monkeypatch)
    initial = [(TAIL, TITLE+'四', DATE)]
    failed = True
    original = host.read

    async def fetch(url):
        if url in (SECTION, OTHER):
            host.reads.append(url)
            if url == offline and failed:
                raise service.WebError(error)
            return listing(initial if url == offline else host.rows) | {'url': url}
        return await original(url)

    host.read = fetch
    baseline = host.tick()
    assert baseline['status'] == 'partial' and baseline['warnings'] == [error]
    assert not host.calls and not host.daily()
    assert not f.read(host.store, 'one')['targets'][0]['last_success_at']
    host.save()
    host.clock += timedelta(days=1)
    host.rows.append((STOP, TITLE+'三', DATE))
    partial = host.tick()
    assert partial['warnings'] == [error]
    assert [item.url for item in host.daily()] == [STOP]
    assert host.calls == [STOP] and not f.read(host.store, 'one')['targets'][0]['last_success_at']
    failed = False
    assert host.tick()['status'] == 'succeeded'
    assert TAIL not in host.reads and [item.url for item in host.daily()] == [STOP]
    assert not f.read(host.store, 'one')['last_error']
    initial.append((FIRST, TITLE+'二', DATE))
    assert host.tick()['status'] == 'succeeded'
    assert host.tick()['status'] == 'succeeded'
    assert {item.url for item in host.daily()} == {FIRST, STOP}
    assert f.feed(host.store, 'one').total == 2 and not host.daily('other')



@pytest.mark.parametrize('error', ['OFFICIAL_REDIRECT_BLOCKED', 'OFFICIAL_ACCESS_RESTRICTED',
                                   'SECTION_IDENTITY_UNVERIFIED'])
def test_failed_validation_does_not_establish_an_early_delivery_window(host, monkeypatch, error):
    configure(host, monkeypatch)
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), OTHER)
    original = host.read
    offline = True

    async def fetch(url):
        if url == OTHER:
            if offline:
                raise service.WebError(error)
            return listing([(TAIL, TITLE+'四', DATE)]) | {'url': url}
        return await original(url)

    host.read = fetch
    assert host.tick()['status'] == 'partial'
    assert not f.read(host.store, 'one').get('_title_baselines')
    offline = False
    host.rows.append((STOP, TITLE+'三', DATE))
    assert host.tick()['status'] == 'succeeded'
    assert not host.calls and not host.daily()


def test_restored_primary_mirror_does_not_swallow_verified_secondary_news(host, monkeypatch):
    configure(host, monkeypatch)
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), OTHER)
    original = host.read
    offline = True

    async def fetch(url):
        if url == SECTION and offline:
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        if url == OTHER:
            return listing(host.rows) | {'url': url}
        return await original(url)

    host.read = fetch
    assert host.tick()['status'] == 'partial'
    offline = False
    host.rows.append((STOP, TITLE+'三', DATE))
    assert host.tick()['status'] == 'succeeded'
    assert host.tick()['status'] == 'succeeded'
    assert host.calls == [STOP] and [item.url for item in host.daily()] == [STOP]
    assert not f.read(host.store, 'one').get('_title_baselines')
