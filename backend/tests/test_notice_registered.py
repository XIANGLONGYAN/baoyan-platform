"""Exercise the fresh name-only path without a web search, credentials or real accounts."""
from datetime import timedelta

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following, reader, service, title_alerts
from test_notice_quota import DATE, FLAG, SECTION, STOP, TAIL, TITLE, host


def configure(host, monkeypatch):
    target = host.target
    monkeypatch.setitem(official_direct._ADMISSIONS, (target.school, target.department), SECTION)
    host.target = target.model_copy(update={'source_url': ''})
    host.save()


def test_target_only_first_run_then_quota_title_then_recovery(host, monkeypatch):
    configure(host, monkeypatch)
    check = host.tick()
    assert not check['error'] and check['usage']['search_requests'] == 0
    assert host.reads == [SECTION] and not host.calls and not host.daily()
    assert following.read(host.store, 'one')['targets'][0]['last_success_at']
    host.rows.extend([(TAIL, TITLE+'旧', '2026-08-28'), (STOP, TITLE+'新', DATE)])
    host.limit = STOP
    assert host.tick()['error'] == 'MODEL_QUOTA'
    assert host.reads == [SECTION, SECTION, STOP]
    assert [item.url for item in host.daily()] == [STOP] and not host.daily('two')
    assert not host.store.notice('one', None, url=STOP)
    assert not host.tick() and not following.read(host.store, 'one')['enabled']
    host.limit = None
    host.clock += timedelta(days=32)
    host.save()
    assert not host.tick()['error'] and not host.daily()
    record = host.store.notice('one', None, url=STOP)
    assert record['unread'] and following.feed(host.store, 'one').total == 1
    host.store.read_notice('one', record['id'])
    assert not host.tick()['error'] and not host.daily() and TAIL not in host.reads
    assert not following.feed(host.store, 'one').unread


@pytest.mark.parametrize('mode', ['disabled', 'unknown', 'manual', 'explicit', 'expired', 'mismatch', 'offsite'])
def test_entry_scope_and_fresh_checks(host, monkeypatch, mode):
    configure(host, monkeypatch)
    if mode == 'disabled':
        monkeypatch.delenv(FLAG)
    elif mode == 'unknown':
        monkeypatch.delitem(official_direct._ADMISSIONS, (host.target.school, host.target.department))
    elif mode == 'explicit':
        host.target = host.target.model_copy(update={'source_url': SECTION})
        host.save()
    elif mode in ('expired', 'mismatch', 'offsite'):
        original = host.read

        async def invalid(url):
            page = await original(url)
            meta = page['_discovery']
            if mode == 'expired':
                meta['first_page'] = SECTION
            elif mode == 'mismatch':
                meta['identity_text'] = '其他大学计算机学院'
            else:
                meta['links'][0]['url'] = 'https://other.edu.cn/info/1000/100.htm'
            return page

        host.read = invalid

    async def search(query):
        raise service.WebError('MODEL_INSUFFICIENT_BALANCE')

    host.search = search
    job = host.tick(manual=mode == 'manual')
    if mode in ('expired', 'mismatch', 'offsite'):
        assert 'SECTION_IDENTITY_UNVERIFIED' in job['warnings']
        assert not following.read(host.store, 'one')['targets'][0]['last_success_at']
        assert host.reads == [SECTION] and not host.calls
    elif mode == 'explicit':
        assert not job['error'] and host.calls and not job['_follow']['listings'][SECTION].get('registered')
    else:
        assert job['error'] == 'MODEL_QUOTA' and not host.reads


@pytest.mark.parametrize('case', ['exact', 'date', 'issuer', 'outside_header', 'title'])
def test_issuer_suffix_and_bound_publication_stamp(case):
    from datetime import date
    issuer = '合成大学合成院系'
    title = TITLE + ' | ' + (issuer if case != 'issuer' else '合成大学其他院系')
    stamp = DATE if case != 'date' else '2026-08-30'
    outer = 'article-header' if case != 'outside_header' else 'other'
    raw = (f'<title>{title}</title><div class="{outer}"><div class="article-submit">'
           f'<span class="article-date">发布日期：{stamp}</span></div></div>'
           + '<p>申请人应按学院招生简章要求提交申请材料和申请表。</p>' * 3)
    source = reader.direct_read(STOP, service.DOMAINS, downloaded=(STOP, 'text/html', raw.encode()))
    assert not title_alerts._confirmed_detail(source, STOP, TITLE, date.fromisoformat(DATE))
    assert title_alerts._confirmed_detail(source, STOP, TITLE + ('新' if case == 'title' else ''),
                                          date.fromisoformat(DATE), issuer) == (case == 'exact')
