"""Cross-posts use the same target's complete baseline and original queue time."""
import hashlib

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following
from test_notice_quota import DATE, SECTION, FIRST, STOP, TITLE, host
from test_notice_registered import configure
from test_notice_title_alerts import listing


OLD = (FIRST, TITLE + '二', DATE)
FRESH = (STOP, TITLE + '三', DATE)
SIBLINGS = [SECTION.replace('list', name) for name in ('other', 'index')]


def prepare(host, monkeypatch, sibling):
    configure(host, monkeypatch)
    monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), sibling)
    initial = host.read
    host.second = [OLD]
    host.edit = ''

    async def read(url):
        if url == sibling:
            host.reads.append(url)
            return dict(listing(host.second), url=sibling)
        page = await initial(url)
        if url == STOP and host.edit:
            page['text'] += host.edit
            page['sha256'] = hashlib.sha256(page['text'].encode()).hexdigest()
        return page

    host.read = read
    assert host.tick()['status'] == 'succeeded' and not host.daily()


@pytest.mark.parametrize('other', SIBLINGS)
def test_same_day_mirror_cannot_republish_a_baseline_or_hide_an_update(host, monkeypatch, other):
    prepare(host, monkeypatch, other)
    host.rows.extend([OLD, FRESH])
    assert host.tick()['status'] == 'succeeded'
    assert [item.url for item in host.daily()] == [STOP]
    record = host.store.notice('one', None, url=STOP)
    host.store.read_notice('one', record['id'])
    host.second.append(FRESH)
    assert host.tick()['status'] == 'succeeded'
    assert not following.feed(host.store, 'one').unread
    host.edit = '\n新增说明：报名材料按要求上传。'
    for _ in range(2):
        assert host.tick()['status'] == 'succeeded'
    feed = following.feed(host.store, 'one')
    assert feed.total == feed.unread == 1
    assert feed.items[0].kind == 'updated' and feed.items[0].notice.revision == 2
    assert not following.feed(host.store, 'two').total


@pytest.mark.parametrize('other', SIBLINGS)
def test_same_title_distinct_links_keep_the_original_queue_watermark(host, monkeypatch, other):
    # China time 23:52 baseline. The original publication day still qualifies
    # when a different column posts its own date after midnight.
    host.clock = host.clock.replace(hour=15, minute=42)
    prepare(host, monkeypatch, other)
    links = [SECTION.replace('list.htm', f'{n}.html') for n in range(300, 319)]
    host.second.extend((url, TITLE + '三', DATE) for url in links)
    for _ in range(2):
        assert 'PAGE_BUDGET_LIMITED_COVERAGE' in host.tick()['warnings']
    assert not host.store.notice('one', None, url=links[-1])
    host.rows.append((links[-1], TITLE + '三', '2026-09-02'))
    for _ in range(3):
        assert host.tick()['usage']['fetch_requests'] <= 8
    feed = following.feed(host.store, 'one')
    assert {event.notice.source.url for event in feed.items} == set(links)
    assert feed.total == feed.unread == len(links)
    assert not following.feed(host.store, 'two').total
