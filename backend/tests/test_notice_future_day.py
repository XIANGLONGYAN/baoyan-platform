from datetime import date, timedelta
import hashlib
import pytest

from baoyan.modules.official_notices import following
from test_notice_quota import STOP, TITLE, host
from test_notice_registered import configure


@pytest.mark.parametrize('stamp, kind', [('2026-09-02', 'new'), ('2026-09-03', 'discovered')])
def test_unreached_publication_day(host, monkeypatch, stamp, kind):
    # 00:10 in Shanghai still falls on the previous UTC date.
    host.clock = host.clock.replace(hour=15, minute=50)
    configure(host, monkeypatch)
    assert host.tick()['status'] == 'succeeded'
    read, extract = host.read, host.model

    async def page(url):
        result = await read(url)
        if url == STOP:
            result['text'] = result['text'].replace('2026年9月1日', stamp)
            result['sha256'] = hashlib.sha256(result['text'].encode()).hexdigest()
        return result

    async def model(*args):
        result, usage, name = await extract(*args)
        result.notice.published_on = date.fromisoformat(stamp)
        result.notice.published_quote = '发布时间：' + stamp
        return result, usage, name

    host.read, host.model = page, model
    host.rows.append((STOP, TITLE + '三', stamp))
    assert host.tick()['status'] == 'succeeded'
    feed = following.feed(host.store, 'one')
    assert feed.total == feed.unread == 1
    assert feed.items[0].notice.data.published_on == date.fromisoformat(stamp)
    assert feed.items[0].kind == kind
    host.store.read_notice('one', str(feed.items[0].notice.id))
    host.clock += timedelta(days=1)
    assert host.tick()['status'] == 'succeeded'
    feed = following.feed(host.store, 'one')
    assert feed.total == 1 and not feed.unread
