"""Offline pressure tests for publisher-selected reviewed columns, without widening read limits."""
import json
from urllib.parse import urlsplit

import pytest

from test_wechat_column_backlog import PAGE, PUBLISHER, START, active, ws


def simulate(tmp_path, monkeypatch, *, listing, total, rounds, historical=0, invalid=0, fixed=False):
    store, now, tick, inbox, urls, reads, index, _ = active(
        tmp_path, monkeypatch, column=not fixed, public_only=True, count=total)
    host = 'https://' + urlsplit(PAGE).hostname
    pages = [dict(url=f'{host}/page{column}', body_selector='.body', public_only=True)
             for column in range(len(listing(0)))]
    if not fixed:
        for page in pages:
            page['detail_selector'] = '.list a'
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({PUBLISHER: pages}))
    requests, dates = [], []
    read = ws.wechat.read_article

    def download(url, *args, **kwargs):
        requests.append(url)
        if url.startswith(host + '/page'):
            positions = listing(cycle)[int(url.split('/page')[1])]
            if not fixed:
                links = ''.join(f'<a href="/d{i}">详情</a>' for i in positions)
                return url, 'text/html', '<div class="list">' + links + '</div>'
        else:
            positions = [int(url.split('/d')[1])]
        if positions[0] < 0:
            return url, 'text/html', '<div class="body">校内活动预告，正文中没有微信链接。</div>'
        links = ''.join(f'<a href="{urls[i-1]}">原文</a>' for i in positions)
        return url, 'text/html', '<div class="body">' + links + '</div>'

    def dated(url, **options):
        item = read(url, **options)
        i = urls.index(url)+1
        if i <= historical:
            item['published_at'] = START - i
        if i <= invalid:
            item['published_at'] = None
        return item

    monkeypatch.setattr(ws, 'download', download)
    monkeypatch.setattr(ws.wechat, 'read_article', dated)
    for cycle in range(rounds):
        requests.clear()
        reads.clear()
        assert tick() and not index
        status, = store.list('alice')
        dates.append(status['error'])
        assert len([r for r in requests if '/page' in r]) <= len(pages)
        assert len([r for r in requests if '/d' in r]) <= 4
        assert len(reads) <= (6 if fixed else 4)
        assert len(set(inbox())) == len(inbox())
        assert not tick()
        now[0] = status['due']
    result = set(inbox())
    missing = set(urls[max(historical,invalid):]) - result
    assert not missing
    assert result == set(urls[max(historical,invalid):])
    return reads, dates, (store, now, tick, inbox, read, urls)


def test_old_history_in_fixed_page_cannot_starve_the_tail(tmp_path, monkeypatch):
    reads, _, _ = simulate(tmp_path, monkeypatch, listing=lambda _: [range(1, 64)], total=63,
                        historical=60, rounds=14, fixed=True)
    assert not reads


@pytest.mark.parametrize('fixed,invalid', [(True,6),(False,1)])
def test_invalid_date_not_delivered_or_blocking_forever(tmp_path, monkeypatch, fixed, invalid):
    _, errors, resume = simulate(tmp_path, monkeypatch, listing=lambda _: [range(1, 12)], total=11, rounds=8,
                         fixed=fixed, invalid=invalid)
    assert 'FOLLOW_PUBLICATION_TIME_UNAVAILABLE' in errors

    store, now, tick, inbox, read, urls = resume
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    for _ in range(4):
        assert tick()
        now[0] = store.list('alice')[0]['due']
    assert set(inbox()) == set(urls)
    assert len(inbox()) == len(urls)
    assert not store.list('alice')[0]['error']


def test_two_reviewed_columns(tmp_path, monkeypatch):
    simulate(tmp_path, monkeypatch, listing=lambda _: [range(1, 8), range(8, 15)], total=14, rounds=7)


def test_rotating_headers(tmp_path, monkeypatch):
    simulate(tmp_path, monkeypatch, listing=lambda n: [[*range(min(n+9,18), 0, -1)]], total=18, rounds=10)


def test_large_detail_list(tmp_path, monkeypatch):
    simulate(tmp_path, monkeypatch, listing=lambda _: [range(1, 53)], total=52, rounds=20)


@pytest.mark.parametrize('empty', [1, 4])
def test_readable_announcements_without_a_wechat_link_do_not_stall(tmp_path, monkeypatch, empty):
    simulate(tmp_path, monkeypatch, listing=lambda _: [list(range(-empty, 0)) + list(range(1, 9))],
             total=8, rounds=5)


def test_failed_detail_still_prevents_advance(tmp_path, monkeypatch):
    store, now, tick, inbox, _, _, _, details = active(
        tmp_path, monkeypatch, column=True, public_only=True, count=7, separate=True)
    download = ws.download

    def failed(url, *args, **kwargs):
        answer = download(url, *args, **kwargs)
        if url.endswith('/d2.htm'):
            return url, 'text/html', '<div class="unknown">未能解析正文</div>'
        return answer

    monkeypatch.setattr(ws, 'download', failed)
    assert tick() and len(inbox()) == 3
    first = list(details)
    details.clear()
    monkeypatch.setattr(ws, 'download', download)
    now[0] = store.list('alice')[0]['due']
    assert tick() and details == first and len(inbox()) == 4
