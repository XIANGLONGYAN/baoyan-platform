"""An observed, exact second VSB page can bridge one proven listing gap."""
from datetime import date, timedelta

import pytest

from baoyan.modules.official_notices import reader, service
from baoyan.modules.official_notices.schemas import PageExtraction
from test_notice_quota import SECTION, TITLE, host
from test_notice_registered import configure
from test_official_notices import data, source


NEXT = SECTION[:-4] + '/8.htm'
OLD, BASE, LOST, NEW, TOP = ['https://synthetic.edu.cn/info/701/%d.htm' % i for i in range(1, 6)]
DATES = {OLD: '2026-08-09', BASE: '2026-08-22', LOST: '2026-09-02', NEW: '2026-09-03', TOP: '2026-09-03'}


def prepare(host, monkeypatch, mode):
    configure(host, monkeypatch)
    archives = []
    rows = [BASE, OLD]

    def html(items, nav, second=False):
        title = '研究生招生-合成大学合成院系'
        text = f'<title>{title}</title>'
        for url in items:
            day = DATES[url]
            name = TITLE + url[-5]
            if second and url == LOST:
                if mode == 'old':
                    day = '2026-09-01'
                if mode == 'future':
                    day = '2026-09-04'
                if mode == 'other':
                    url = url.replace('/701/', '/702/')
            if second and url == BASE and mode == 'replaced':
                name += '另行通知'
            text += f'<li><a href="{url}">{day}<p>{name}</p></a></li>'
        return (text + nav).encode()

    def download(url, domains, *, max_bytes, check_redirect):
        assert url == NEXT and domains == ('synthetic.edu.cn',) and max_bytes <= 524288
        archives.append(url)
        if mode == 'redirect':
            check_redirect('https://elsewhere.edu.cn/')
        if mode == 'broken':
            raise ValueError('malformed URL')
        if mode == 'revoked':
            host.active = False
        if mode == 'timeout':
            raise TimeoutError
        target = SECTION if mode != 'wrong_parent' else 'https://synthetic.edu.cn/else.htm'
        links = f'<a href="{target}">首页</a><a href="7.htm">下页</a>'
        return url, 'text/html', html([LOST, BASE, OLD], links, second=True)

    async def read(url):
        host.reads.append(url)
        if url == SECTION:
            nav = f'<a href="{NEXT}">2</a><a href="{NEXT}">下页</a>'
            if mode == 'offsite':
                nav = nav.replace('synthetic.edu.cn', 'foreign.edu.cn')
            if mode == 'wrong_column':
                nav = nav.replace('/zs/', '/cs/')
            if mode == 'conflict':
                nav = nav.replace('/8.htm', '/7.htm', 1)
            if mode == 'markdown':
                nav = f'[2]({NEXT})[下页]({NEXT})'
            return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html(rows, nav)))
        label = TITLE + url[-5]
        day = DATES[url]
        if url == LOST and mode == 'wrong_title':
            label += '不同题'
        if url == LOST and mode == 'wrong_body':
            day = '2025-12-01'
        text = label + '\n发布日期：' + day + '\n申请对象须具备推免资格，报名截止前请提交申请表和相关材料。'
        return source(text) | dict(url=url, title=label, _discovery=dict(kind='unknown', publication_text=day))

    async def extract(config, criteria, page, refs, facts):
        host.calls.append(page['url'])
        if host.limit == page['url']:
            raise service.ModelError('MODEL_QUOTA')
        title, day = page['title'], DATES[page['url']]
        notice = data().model_copy(update=dict(
            title=title, identity_evidence=[title], year_quote=title, deadline_date=None,
            deadline_time=None, deadline_quote=None, published_on=date.fromisoformat(day), published_quote=day))
        if mode == 'model' and page['url'] == LOST:
            notice.title += '错误题名'
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'simulated'

    monkeypatch.setattr(reader, 'download', download)
    host.read, host.model = read, extract
    assert not host.tick()['error'] and not archives and not host.calls
    host.clock += timedelta(days=2)
    rows[:] = [TOP, NEW, BASE] if mode == 'overlap' else [TOP, NEW]
    return archives


@pytest.mark.parametrize('mode', ['new', 'quota'])
def test_only_authenticated_new_gap_article_reaches_inbox(host, monkeypatch, mode):
    archives = prepare(host, monkeypatch, mode)
    host.limit = LOST if mode == 'quota' else None
    job = host.tick()
    assert archives == [NEXT] and host.calls == [TOP, NEW, LOST]
    assert job['usage']['fetch_requests'] == 5
    if mode == 'quota':
        assert job['error'] == 'MODEL_QUOTA' and not host.store.notice('one', None, url=LOST)
        host.limit = None
        host.save()
        assert not host.tick()['error']
    assert {item.url for item in host.daily()} == {TOP, NEW, LOST} and not host.daily('other')
    assert not host.tick()['error'] and len(host.daily()) == 3
    assert host.calls.count(LOST) == (2 if mode == 'quota' else 1)
    assert archives == [NEXT] and OLD not in host.reads and BASE not in host.reads


@pytest.mark.parametrize('mode', ['overlap', 'offsite', 'wrong_column', 'conflict', 'markdown', 'wrong_parent',
                                  'redirect', 'timeout', 'replaced', 'old', 'future', 'other', 'wrong_body', 'wrong_title', 'broken'])
def test_archives_do_not_expand_scope_or_send_stale_records(host, monkeypatch, mode):
    archives = prepare(host, monkeypatch, mode)
    host.tick()
    assert archives == ([] if mode in ('overlap', 'offsite', 'wrong_column', 'conflict', 'markdown') else [NEXT])
    assert host.calls == [TOP, NEW]
    assert {item.url for item in host.daily()} == {TOP, NEW}
    assert (LOST in host.reads) == (mode in ('wrong_body', 'wrong_title'))


def test_revoked_during_page_read_does_not_start_details(host, monkeypatch):
    archives = prepare(host, monkeypatch, 'revoked')
    assert host.tick()['error'] == 'FOLLOW_OWNER_INACTIVE'
    assert archives == [NEXT] and not host.calls and not host.daily()


def test_supplement_cannot_override_verified_original_title(host, monkeypatch):
    prepare(host, monkeypatch, 'model')
    host.tick()
    assert host.calls == [TOP, NEW, LOST]
    assert {item.url for item in host.daily()} == {TOP, NEW}
    assert not host.store.notice('one', None, url=LOST)
