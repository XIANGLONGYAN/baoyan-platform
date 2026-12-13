"""Only issue-source notice links count. The graduate sidebar is not a source."""
from datetime import datetime, timedelta, timezone

import pytest

from baoyan.modules.information_search import admission_preselection as notices, official

SCHOOL = '示例大学'
UNIT = '管理学院'
DOMAIN = 'sample.edu.cn'
ROOT = 'https://business.sample.edu.cn'
LIST = ROOT + '/graduate/list.psp'
DETAIL = ROOT + '/2024/0904/page.htm'
NAME = SCHOOL + UNIT + ' 2025年推免生招生预选拔工作通知'
QUERY = SCHOOL + ' ' + UNIT + ' 招生 预选拔 预审 面试 申请 通知'
INTRO = SCHOOL + UNIT + '将于2024年9月初开放2025年推免生预选拔工作，报名仅面向硕博连读项目。'


def index(url=DETAIL, title=NAME, extra=''):
    return ('<title>硕博</title><main>招生信息' + '栏目导航' * 30 + extra +
            f'<a href="{url}">{title}<span>2024-09-04</span></a></main>')


def article(name=NAME, body=INTRO):
    return (f'<title>{name}</title><main><h1>{name}</h1><article>2024-09-04'
            '<p>一、2025年推免生招生预选拔活动简介</p>'
            f'<p>{body}</p><p>二、报名时间</p><p>2024年9月5日10:00至9月6日16:00</p></article></main>')


@pytest.fixture
def wire(monkeypatch):
    monkeypatch.setitem(official.SCHOOL_DOMAINS, SCHOOL, DOMAIN)
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    pages = {LIST: index(), DETAIL: article()}
    hits = [{'url': LIST, 'title': '硕博'}]
    calls = []

    def get(url, domains, check_redirect):
        assert url in pages
        calls.append(url)
        return url, 'text/html;charset=utf-8', pages[url].encode()

    async def search(*args, **kwargs):
        return hits

    monkeypatch.setattr(notices, 'download', get)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, 'read_candidate', pytest.fail)
    monkeypatch.setattr(official, 'read_indexed_candidates', pytest.fail)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        yield pages, hits, calls
    finally:
        official.WORKFLOW_READ_ALL.reset(token)


@pytest.mark.parametrize('path', ['list.psp', 'list1.psp', 'listm2.psp', 'LIST.PSP'])
def test_directory_is_not_a_notice(path):
    assert official.portal(ROOT + '/' + path, '硕博')
    assert not official.portal(ROOT + '/2024/page.psp', '预选拔')


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix', ['', ' 2025级', ' 2024年报名 2025级', ' 2024年发布', ' 2024年报名'])
async def test_uses_actual_link_and_keeps_cohort_separate_from_application_year(wire, suffix):
    _, _, calls = wire
    rows = await official.search_official('test', QUERY + suffix)
    assert calls == [LIST, DETAIL] and len(rows) == 1
    row, = rows
    assert row['url'] == DETAIL and NAME in row['title'] and row['retrieval_method'] == 'official_reader'
    assert row['excerpt'] == INTRO and INTRO in row['read_text']
    current = datetime.now(timezone(timedelta(hours=8))).year
    assert ('历史通知' in row['title']) == (current > 2025)


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix', [' 2027级', ' 2023年报名', ' 2024级', ' 2026年发布 2025级'])
async def test_mismatched_year_cannot_be_reopened_as_an_unverified_hit(wire, suffix):
    _, hits, _ = wire
    hits.append(dict(url=DETAIL, title=NAME))
    assert not await official.search_official('test', QUERY + suffix)


@pytest.mark.asyncio
async def test_current_request_never_substitutes_archived_notice(wire, monkeypatch):
    _, hits, calls = wire
    hits.append(dict(url=DETAIL, title=NAME))

    class Clock:
        @staticmethod
        def now(zone):
            return datetime(2026, 1, 1, tzinfo=zone)

    monkeypatch.setattr(notices, 'datetime', Clock)
    assert not await official.search_official('test', QUERY + ' 今年')
    assert calls == [LIST]


@pytest.mark.asyncio
async def test_reviewed_directory_works_without_search_hits(wire, monkeypatch):
    _, hits, calls = wire
    hits.clear()
    monkeypatch.setitem(notices.SECTIONS, (SCHOOL, UNIT), LIST)
    assert (await official.search_official('test', QUERY))[0]['url'] == DETAIL
    assert calls == [LIST, DETAIL]


@pytest.mark.asyncio
@pytest.mark.parametrize('label,url', [
    (NAME + '复试名单', DETAIL),
    (NAME.replace(UNIT, '工商管理学院'), DETAIL),
    (NAME.replace(SCHOOL, '其他大学'), DETAIL),
    (NAME.replace('招生预选拔', '资格预审'), DETAIL),
    (NAME, ROOT + '/other/list.psp'),
    (NAME, ROOT + '/viewer.html?file=test.pdf'),
    (NAME, 'https://other.sample.edu.cn/page.htm'),
    (NAME, 'https://business.sample.edu.cn.other.org/page.htm'),
])
async def test_rejects_sibling_departments_recommendation_lists_and_untrusted_links(wire, label, url):
    pages, _, calls = wire
    pages[LIST] = index(url, label)
    assert not await official.search_official('test', QUERY)
    assert calls == [LIST]


@pytest.mark.asyncio
@pytest.mark.parametrize('value', [article(NAME + '（复试名单）'), article(NAME, '考生编号 姓名 李小甲'),
                                  article(NAME.replace('2025', '2026')), index()])
async def test_label_does_not_replace_article_identity(wire, value):
    pages, _, calls = wire
    pages[DETAIL] = value
    assert not await official.search_official('test', QUERY)
    assert calls == [LIST, DETAIL]


@pytest.mark.parametrize('text', ['校内推免资格预审', '本科生推荐预审面试', '硕士招生简章',
                                  '夏令营推免预审', '推免预审名单公示'])
def test_nomination_and_other_tasks_do_not_use_this_route(text):
    assert not notices.eligible(text)
