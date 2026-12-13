"""An official-only retry requires the exact article previously seen on page one."""
from datetime import timedelta

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import reader, service
from test_notice_follow_next import BASE, DATES, LOST, NEW, NEXT, OLD, TOP
from test_notice_official_only import complete, panel
from test_notice_quota import SECTION, TITLE, host


def setup(host, monkeypatch, panel, mode):
    arrivals = [OLD, BASE]
    previous = [LOST, OLD, BASE]
    dates = dict(DATES)
    seen = []
    recovering = False

    def page(url, rows, nav):
        html = '<title>研究生招生-合成大学合成院系</title>'
        for key in rows:
            stamp = dates[key]
            title = TITLE + key[-5]
            if url == NEXT and key == LOST:
                if mode == 'wrong_day':
                    stamp = '2026-09-03'
                if mode == 'wrong_title':
                    title += '修订版'
            html += f'<li><a href="{key}">{stamp}<p>{title}</p></a></li>'
        return (html + nav).encode()

    def download(url, domains, *, check_redirect, max_bytes=None):
        nonlocal recovering
        seen.append(url)
        if url == SECTION:
            nav = f'<a href="{NEXT}">2</a><a href="{NEXT}">下页</a>'
            if recovering and mode == 'other_column':
                nav = nav.replace('/zs/', '/foreign/')
            if recovering and mode == 'foreign':
                nav = nav.replace('synthetic.edu.cn', 'foreign.edu.cn')
            if recovering and mode == 'conflicting':
                nav = nav.replace('/8.htm', '/7.htm', 1)
            return url, 'text/html', page(url, arrivals, nav)
        if url == NEXT:
            assert max_bytes <= 524288 and domains == ('synthetic.edu.cn',)
            if mode == 'redirect':
                check_redirect('https://example.edu.cn/else.htm')
            if mode == 'revoke':
                host.active = False
            parent = '/other.htm' if mode == 'wrong_parent' else SECTION
            return url, 'text/html', page(url, previous, f'<a href="{parent}">首页</a><a href="7.htm">下页</a>')
        assert url in dates and url not in (BASE, OLD)
        if url == LOST and not recovering:
            raise service.WebError('OFFICIAL_CONNECTION_FAILED')
        title = TITLE + url[-5]
        stamp = dates[url]
        if url == LOST and mode == 'wrong_article':
            stamp = '2026-09-03'
        label = '' if url == LOST and mode == 'undated' else f'<div class="publish">发布时间：{stamp}</div>'
        return url, 'text/html', (f'<title>{title}</title><h1>{title}</h1>{label}<article>{"招生考核资格说明。" * 10}</article>').encode()

    monkeypatch.setattr(reader, 'download', download)
    panel(official_only=True)
    assert complete(host, direct=True)['status'] == 'succeeded' and seen == [SECTION]
    if mode == 'same_day':
        dates[LOST] = '2026-09-01'
    if mode != 'never_seen':
        arrivals.append(LOST)
        host.clock += timedelta(days=1)
        assert host.tick(engine=service.run)['status'] == 'partial'
        arrivals.remove(LOST)
    recovering = True
    host.clock += timedelta(days=1)
    assert NEXT not in seen and not host.daily()
    seen.clear()
    return seen, arrivals, dates


@pytest.mark.parametrize('mode', ['foreign', 'conflicting', 'other_column', 'wrong_day', 'wrong_title',
                                   'wrong_parent', 'redirect', 'revoke', 'never_seen', 'same_day',
                                   'undated', 'wrong_article'])
def test_no_delivery_from_unverified_second_page(host, panel, monkeypatch, mode):
    seen, _, _ = setup(host, monkeypatch, panel, mode)
    job = host.tick(engine=service.run)
    assert not job['notice_ids'] and not host.daily()
    if mode in ('foreign', 'conflicting', 'other_column', 'never_seen', 'same_day'):
        assert seen == [SECTION]
    elif mode in ('wrong_article', 'undated'):
        assert seen == [SECTION, NEXT, LOST]
    else:
        assert seen == [SECTION, NEXT]


def test_recovery_after_first_page_and_only_once(host, panel, monkeypatch):
    seen, arrivals, _ = setup(host, monkeypatch, panel, 'priority')
    arrivals.extend([TOP, NEW])
    job = host.tick(engine=service.run)
    assert seen[0] == SECTION and set(seen[1:3]) == {NEW, TOP} and seen[3:] == [NEXT, LOST]
    assert job['usage']['fetch_requests'] == len(seen) and not job['notice_ids']
    assert not job['usage']['model_requests'] and not job['usage']['search_requests']
    assert {item.url for item in host.daily()} == {LOST, NEW, TOP} and not host.daily('two')
    seen.clear()
    assert host.tick(engine=service.run)['status'] == 'succeeded'
    assert seen == [SECTION] and len(host.daily()) == 3


def test_no_extra_page_when_fresh_notices_fill_the_budget(host, panel, monkeypatch):
    seen, arrivals, dates = setup(host, monkeypatch, panel, 'budget')
    for i in range(7):
        key = NEW.replace('/4.htm', f'/{i+11}.htm')
        arrivals.append(key)
        dates[key] = '2026-09-03'
    job = host.tick(engine=service.run)
    assert NEXT not in seen and len(seen) == job['usage']['fetch_requests'] == 8
    assert len(host.daily()) == 7
    seen.clear()
    host.tick(engine=service.run)
    assert seen == [SECTION, NEXT, LOST] and len(host.daily()) == 8


def test_no_background_recovery_after_pause_or_removal(host, panel, monkeypatch):
    seen, _, _ = setup(host, monkeypatch, panel, 'paused')
    panel(periodic=False)
    assert not host.tick() and not seen
    assert host.tick(manual=True, engine=service.run)
    assert seen == [SECTION]
    panel(enabled=False)
    assert not host.tick(manual=True) and not host.tick() and seen == [SECTION]
    other = host.target.model_copy(update={'department': '新院系'})
    monkeypatch.setitem(official_direct._ADMISSIONS, (other.school, other.department), SECTION)
    panel(targets=[other.model_dump()], enabled=False)
    assert not host.tick() and seen == [SECTION]
    panel()
    complete(host, direct=True)
    assert seen == [SECTION, SECTION] and not host.daily()


def test_cooldown_and_upper_bound_on_missing_retries(host, panel, monkeypatch):
    seen, _, _ = setup(host, monkeypatch, panel, 'wrong_title')
    host.tick(engine=service.run)
    assert seen == [SECTION, NEXT]
    host.tick(engine=service.run)
    assert seen == [SECTION, NEXT, SECTION]
    for _ in range(3):
        host.clock += timedelta(hours=7)
        host.tick(engine=service.run)
    assert seen.count(NEXT) == 3 and LOST not in seen and not host.daily()
