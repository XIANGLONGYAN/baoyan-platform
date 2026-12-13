"""Announcement dates belong to a publication header, not an application deadline."""
from datetime import date

import pytest

from baoyan.modules.official_notices import discovery, title_alerts


STAMP = '2026-10-15'
PUBLISHED = date.fromisoformat(STAMP)
TITLE = '示例大学2027年硕士研究生招生通知'
UNIT = '示例大学招生网'
URL = 'https://example.edu.cn/info/1609/1150.htm'
WEBPLUS = (
    '<div class="article" portletmode="simpleArticleAttri">'
    '<p class="arti-metas"><span class="arti-update">2026-10-15</span></p>'
    '<div class="entry">申请材料于2026-11-09截止，后续安排另行公布。</div></div>'
)
CHAPTER = (
    '<div class="chapter"><form><div class="chapter-title">' + TITLE + '</div>'
    '<div class="chapter-info">发布时间：2026年10月15日 点击量：'
    '<script>_showDynClicks("wbnews", 123, 1150)</script></div>'
    '<div class="content">申请材料于2026年11月9日截止。招生材料、要求可以在学院查看。</div>'
    '</form></div>'
)


def article(body=CHAPTER, *, title=TITLE + '-' + UNIT, url=URL):
    meta = discovery.inspect_html(url, f'<title>{title}</title>' + body)
    return dict(title=title, url=url, text=TITLE + '。申请材料于11月9日截止，提交方式请见招生系统公布的详细步骤。',
                text_truncated=False, _discovery=meta)


@pytest.mark.parametrize('body', [
    WEBPLUS,
    WEBPLUS.replace('2026-10-15', '时间：2026-10-15'),
    WEBPLUS.replace('arti-update', 'arti_update').replace('arti-metas', 'arti_metas')
           .replace('2026-10-15', '发布时间：2026-10-15'),
    WEBPLUS.replace('arti-update', 'special_time').replace('p class="arti-metas"', 'div class="special"')
           .replace('</p>', '</div>').replace('2026-10-15', '发布时间：2026-10-15 21:35:02'),
    '<div portletmode="simpleArticleAttri"><table class="border2"><tr><td align="center">'
    '发布时间：2026-10-15&nbsp;访问次数:<span class="WP_VisitCount">19</span> 作者:</td></tr></table></div>',
    CHAPTER,
])
def test_publication_header_not_application_deadline(body):
    assert article(body)['_discovery']['publication_text'] == STAMP


def test_chapter_needs_publisher_and_bound_heading():
    assert title_alerts._confirmed_detail(article(), URL, TITLE, PUBLISHED, UNIT)
    assert not title_alerts._confirmed_detail(article(), URL, TITLE, PUBLISHED, '其他大学招生网')
    assert not title_alerts._confirmed_detail(article(), URL, TITLE, date(2026, 11, 9), UNIT)
    assert not title_alerts._confirmed_detail(article(), URL, TITLE, PUBLISHED)


@pytest.mark.parametrize('body', [
    CHAPTER.replace('示例大学', '其他大学'), CHAPTER.replace('点击量', '报名日期'),
    CHAPTER.replace('_showDynClicks', 'noop'), CHAPTER.replace('<form>', '<form aria-hidden="true">'),
    CHAPTER.replace('10月15日', '2月30日'), CHAPTER.replace('<form>', '<form><div>另一个标题</div>'),
    CHAPTER + CHAPTER, CHAPTER + '<title>不同标题</title>',
    CHAPTER + '<div class="publish">发布时间：2026-10-14</div>',
    '<div class="v_news_content">' + CHAPTER + '</div>',
])
def test_reject_chapter_when_header_conflicts_or_is_hidden(body):
    assert not title_alerts._confirmed_detail(article(body), URL, TITLE, PUBLISHED, UNIT)


@pytest.mark.parametrize('body', [
    WEBPLUS + WEBPLUS, WEBPLUS.replace('10-15', '02-30'),
    WEBPLUS.replace('<p ', '<p hidden '), WEBPLUS.replace('<span ', '<span style="display: none" '),
    WEBPLUS + '<div class="publish">发布时间：2026-10-14</div>',
])
def test_invalid_header_is_not_an_undated_webplus_page(body):
    link = 'https://example.edu.cn/2026/1015/item/page.htm'
    page = article(body, title=TITLE, url=link)
    assert page['_discovery']['publication_conflict']
    assert not title_alerts._confirmed_detail(page, link, TITLE, PUBLISHED, UNIT)


def test_lookalike_dates_do_not_infer_publication():
    for payload in (WEBPLUS.replace('simpleArticleAttri', 'linkList'), CHAPTER.replace('chapter-info', 'info')):
        assert not article(payload)['_discovery']['publication_text']
