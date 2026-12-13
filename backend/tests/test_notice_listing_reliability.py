"""The same listing can present each dated notice twice, on desktop and mobile."""
from datetime import timedelta

import pytest

from baoyan.modules.official_notices import following, reader, service
from test_notice_quota import DATE, SECTION, STOP, TAIL, TITLE, host
from test_notice_registered import configure


@pytest.mark.parametrize('mirror', ['same', 'different_day', 'different_title'])
def test_resurfaced_old_mirror_does_not_pause_live_watch(host, monkeypatch, mirror):
    configure(host, monkeypatch)
    assert not host.tick()['error']
    original = host.read
    old_day = '2026-08-28'
    old_title = TITLE + '旧'
    mobile_day = DATE if mirror == 'different_day' else old_day
    mobile_title = TITLE + '另一则' if mirror == 'different_title' else old_title
    mobile = f'<li><a href="{TAIL}">{mobile_title}<p>通知</p>{mobile_day}</a></li>'

    async def pinned(url):
        page = await original(url)
        if url == SECTION:
            rows = ''.join(f'<li><a href="{u}">{day}<p>{title}</p></a></li>'
                           for u, title, day in host.rows)
            html = '<title>研究生招生-合成大学合成院系</title>' + rows + mobile
            return reader.direct_read(SECTION, service.DOMAINS, downloaded=(SECTION, 'text/html', html.encode()))
        return page

    host.read = pinned
    host.rows.insert(0, (TAIL, old_title, old_day))
    host.limit = TAIL
    host.clock += timedelta(hours=1)
    result = host.tick()
    if mirror != 'same':
        # Conflicting metadata cannot be used to suppress an unread article.
        assert result['error'] == 'MODEL_QUOTA' and host.calls == [TAIL]
        return
    assert not result['error'] and following.read(host.store, 'one')['enabled']
    assert TAIL not in host.reads and not host.calls and not host.daily()
    host.rows.insert(1, (STOP, TITLE + '新', DATE))
    assert not host.tick()['error'] and host.calls == [STOP]
    assert [item.url for item in host.daily()] == [STOP]
    assert not host.tick()['error'] and [item.url for item in host.daily()] == [STOP]
