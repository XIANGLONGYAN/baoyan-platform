"""An isolated date cell belongs to one notice only. Never borrow adjacent dates."""
import pytest
from baoyan.modules.official_notices import reader, service, title_alerts

HOST = 'https://synthetic.edu.cn'
LIST = HOST + '/notice/list.htm'
TARGET = HOST + '/26/6a/c41a568/page.htm'
NAME = '示例大学'
UNIT = '信息学院'
TITLE = NAME + UNIT + '2027年预推免报名通知'
LINK = f'<a href="{TARGET}">{TITLE}</a>'
BOX = '<span class="news_meta">2026-09-02</span>'


def inspect(body):
    html = (f'<html><head><title>研究生通知</title></head><body><h1>{NAME}{UNIT}</h1>'
            f'{body}</body></html>')
    return reader.direct_read(LIST, service.DOMAINS, downloaded=(LIST, 'text/html', html.encode()),
                              attachments=False)


def stamped(value=BOX, link=LINK, wrapper='li'):
    return f'<{wrapper}><span class="news_title">{link}</span>\n{value}</{wrapper}>'


def evidence(page):
    return title_alerts.listing_row(page, TARGET, dict(school=NAME, department=UNIT))


@pytest.mark.parametrize('body', [
    stamped(),
    stamped(BOX.replace('2026-09-02', '2026.09.02')),
    f'<table><tr><td><img src="bullet.png"/></td><td>{LINK}</td>\n<td>2026-09-02</td></tr></table>',
    f'<div class="news-item"><div>{LINK}</div>\n<div class="news-item-date">2026-09-02</div></div>',
    f'<article><div class="item-date"><i>2026</i><span>09-02</span></div>{LINK}<span>查看详情</span></article>',
])
def test_single_date_cell_is_bound_to_one_article(body):
    page = inspect(body)
    title, day = evidence(page)
    assert title == TITLE and day.isoformat() == '2026-09-02'
    assert title_alerts.registered_mark(page, TARGET, dict(school=NAME, department=UNIT))[0] == '2026-09-02'
    assert not title_alerts.listing_row(page, TARGET, dict(school=NAME, department='教育学院'))
    # The visible link and its label must still agree after projection.
    page['text'] = page['text'].replace(TITLE, '另一则招生通知')
    assert evidence(page) is None


@pytest.mark.parametrize('body', [
    stamped(BOX.replace('2026-09-02', '2026-02-30')),
    stamped(BOX.replace('2026-09-02', '2026-09.02')),
    stamped(BOX.replace('2026-09-02', '2026-09-02 2025-09-02')),
    stamped(BOX.replace('news_meta', 'deadline')),
    stamped(BOX.replace('<span', '<span hidden')),
    stamped(BOX.replace('<span', '<span style="display: none"')),
    stamped(BOX.replace('<span', '<span aria-hidden="true"')),
    stamped(BOX + BOX),
    stamped(link=LINK + '<a href="/application">修改报名</a>'),
    stamped(link=LINK.replace(TITLE, TITLE+'…')),
    stamped(link=LINK.replace(TITLE, '示例大学新闻学院招生通知')),
    stamped(link=LINK.replace(TITLE, '2026-10-02'+TITLE)),
    f'<li><span>{LINK}</span></li>\n<li>{BOX}</li>',
    f'<article><div class="notice-date"><i>2026</i><span>09-02</span></div>{LINK}<span>报名截止</span></article>',
    f'<table><tr><td>{LINK}</td><td>报名截止 2026-09-02</td></tr></table>',
    f'<table><tr><td>{LINK}</td><td>其他信息</td><td>2026-09-02</td></tr></table>',
])
def test_do_not_guess_missing_conflicting_or_out_of_scope_date(body):
    assert evidence(inspect(body)) is None


def test_conflicting_visible_date_and_stored_row_date_never_qualify():
    page = inspect(stamped())
    page['text'] = f'[{TITLE}]({TARGET})2026-09-03'
    assert evidence(page) is None
