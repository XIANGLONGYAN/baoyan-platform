"""Structural discovery and the production queue/extraction loop, offline."""
import hashlib
from uuid import uuid4
import pytest

from baoyan.model_api import ModelError
from baoyan.modules.official_notices import service
from baoyan.modules.official_notices.discovery import inspect_html, inspect_text, ranked_links
from baoyan.modules.official_notices.schemas import Criteria, Start, PageExtraction
from test_official_notices import setup, source, model, TEXT

ROOT='https://synthetic.edu.cn/'
SECTION=ROOT+'notices/list.htm'
DETAIL=ROOT+'2026/notice/page.htm'


def test_vsb_sections_require_two_distinct_dated_articles_in_one_column():
    listing = ROOT + 'xwzx/tzgg.htm'
    header = '<title>\ufeff通知公告-合成大学学院</title>'
    first = '<li><a href="../info/1014/123.htm">2026-11-23 博士招生计划</a></li>'
    second = '<li><a href="../info/1014/456.htm">2026-11-18 博士招生计划</a></li>'
    result = inspect_html(listing, header + first + second + first.replace('11-23','11-22'))
    assert result['kind'] == 'section'
    assert [link['url'] for link in result['links']] == [ROOT+'info/1014/123.htm',ROOT+'info/1014/456.htm']
    for other in (first, first.replace('.htm', '.htm?x=1'), second.replace('1014','2000'),
                  second.replace('2026-11-18','')):
        assert inspect_html(listing, header + first + other)['kind'] == 'unknown'
    assert inspect_html(ROOT+'info/1014/333.htm',header+first+second)['kind'] == 'unknown'


@pytest.mark.parametrize('name', ['硕士生', '博士生'])
def test_vsb_degree_lists_need_an_admissions_heading_and_dated_articles(name):
    url = ROOT+'sss.htm'
    header = f'<title>{name}-合成大学招生网</title>'
    first = '<div><div><a href="info/1055/17.htm">研究生招生简章</a></div>2026-11-18</div>'
    second = '<div><div><a href="info/1055/23.htm">博士招生考试提醒</a></div>2026-11-23</div>'
    menu = '<nav><a href="sss/zsjz.htm">招生简章</a><a href="sss/zsjz/tms.htm">推免生</a></nav>'
    result = inspect_html(url, header+menu+first+second)
    assert result['kind']=='section'
    assert [v['url'] for v in result['links']]==[ROOT+'info/1055/17.htm',ROOT+'info/1055/23.htm']
    for html in (header+first,header+first+second.replace('1055','1061'),
                 header+menu,header+menu+first,header.replace('招生网','人员介绍')+first+second):
        assert inspect_html(url,html)['kind']=='unknown'


@pytest.mark.parametrize(('path','title'), [('recruit/graduate','研究生招生'),
    ('admission/graduate-admission','研究生招生'), ('announcement','通知公告'), ('news/announcement','通知公告')])
def test_extensionless_college_lists_require_real_article_rows(path, title):
    url = ROOT+path
    header = f'<title>{title} | 合成大学材料学院</title><img alt><img alt="学院标志">'
    menu = '<nav><a href="/recruit/other">本科生招生</a></nav>'
    first = '<li class><a href="/article/325"><time>2026-11-21</time>博士招生简章</a></li>'
    other = '<li><a href="/article/123"><time>2026-11-13</time>实验室安全员公示</a></li>'
    listing = header+menu+first+other
    result = inspect_html(url, listing)
    assert result['kind']=='section' and '学院标志' in result['identity_text']
    assert [r['url'] for r in result['links'] if r['role']=='detail']==[ROOT+'article/325']
    for negative in (header+first, header+first+first.replace('325','325?extra=1'),
                     listing.replace('2026-11-13',''),listing.replace(title,'学院动态'),
                     listing.replace('/article/123','https://unrelated.edu.cn/article/123'),
                     listing.replace('博士招生简章','教室安排')):
        assert inspect_html(url,negative)['kind']=='unknown'
    assert inspect_html(ROOT+'article/444',listing)['kind']=='unknown'


def test_bare_html_attributes_do_not_abort_notice_discovery():
    raw = ('<img alt><img alt="合成大学"><div class id aria-label>'
           '<a href="/notice/list.htm" rel>通知公告</a></div>')
    result = inspect_html(ROOT, raw)
    assert '合成大学' in result['identity_text']
    assert result['links'][0]['role']=='section'


def page(url,html):
    meta=inspect_html(url,html)
    return source(html)|{'url':url,'title':meta['title'],'_discovery':meta,
                         'sha256':hashlib.sha256(html.encode()).hexdigest()}


def listing(extra=''):
    return page(SECTION,'<title>通知公告</title><footer>合成大学 合成院系</footer>'
                f'<a href="{DETAIL}">2027年接收推荐免试研究生通知</a>'+extra)


def test_section_reads_dated_notices_before_admissions_navigation():
    html = f'''<title>通知公告</title>
        <nav><a href="/main.htm">研究生招生网</a>
        <a href="/office.htm">联系招生处</a></nav>
        <ul><li><span>2026-12-11</span>
        <a href="{DETAIL}">研究生招生简章</a></li></ul>
        <a href="list2.htm">下一页</a>'''
    links = ranked_links(inspect_html(SECTION, html))
    assert [(link['role'], link['url']) for link in links] == [
        ('detail', DETAIL), ('detail', ROOT+'main.htm'), ('detail', ROOT+'office.htm'),
        ('pagination', ROOT+'notices/list2.htm'),
    ]


class Web:
    def __init__(self,pages,start=ROOT,empty_first=False):
        self.pages=pages;self.start=start;self.reads=[];self.searches=[];self.empty_first=empty_first

    async def search(self,query):
        self.searches.append(query)
        if self.empty_first and len(self.searches)==1:return []
        return [{'url':self.start,'title':'合成大学官网'}]

    async def read(self,url):self.reads.append(url);return self.pages[url]


def execute(store,criteria,web,extract=model):
    job,_=store.create('one',Start(request_id=uuid4(),criteria=criteria))
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=web,model=extract))
    result=store.get(job['id'])
    assert result['error'] is None,result
    return result


def test_follow_reads_sibling_notices_before_links_inside_announcement(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store, _, _ = setup(tmp_path)
    sibling = ROOT+'2026/sibling/page.htm'
    inner_section = ROOT+'another/list.htm'
    pages = {
        SECTION: listing(f'<a href="{sibling}">2027年博士招生简章</a>'),
        DETAIL: page(DETAIL, f'<title>推免通知</title><a href="{inner_section}">通知公告</a>'),
        sibling: source() | {'url': sibling},
        inner_section: page(inner_section, '<title>通知公告</title><footer>合成大学 合成院系</footer>'),
    }
    criteria = Criteria(schools=['合成大学'], entry_year=2027, max_pages=4, source_urls=[SECTION])
    job, _ = store.create('one', Start(request_id=uuid4(), criteria=criteria))
    job['_follow'] = {'school': '合成大学', 'department': '合成院系'}
    store.save(job)
    web = Web(pages)
    async def extract(config, criteria, page, refs, facts):
        if page['url'] == DETAIL:
            raise ModelError('MODEL_INVALID_RESULT')
        return PageExtraction(notice=None, follow_refs=[]), {}, 'synthetic'
    service.execute(job['id'], store, engine=lambda j, s: service.run(j, s, web=web, model=extract))
    assert web.reads == [SECTION, DETAIL, sibling, inner_section]
    result = store.get(job['id'])
    assert result['status'] == 'partial'
    assert any(step['step'] == 'extraction_failed' and step['url'] == DETAIL for step in result['trace'])


def test_follow_does_not_leave_verified_section_for_model_selected_navigation(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store, _, _ = setup(tmp_path)
    criteria = Criteria(schools=['合成大学'], entry_year=2027, max_pages=4, source_urls=[SECTION])
    job, _ = store.create('one', Start(request_id=uuid4(), criteria=criteria))
    job['_follow'] = {'school': '合成大学', 'department': '合成院系'}
    store.save(job)
    text = TEXT + '\n合成院系\n[本科生招生](/recruit/undergraduate)\n[学院首页](/)'
    web = Web({SECTION: listing(), DETAIL: source(text) | {'url': DETAIL}})

    async def extract(config, criteria, page, refs, facts):
        assert len(refs) == 2
        result, usage, name = await model(config, criteria, page, refs, facts)
        result.follow_refs = [item['ref'] for item in refs]
        return result, usage, name

    service.execute(job['id'], store, engine=lambda j, s: service.run(j, s, web=web, model=extract))
    assert web.reads == [SECTION, DETAIL]
    assert store.get(job['id'])['status'] == 'succeeded'


def test_scheduled_detail_ignores_site_navigation_without_losing_pagination(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    monkeypatch.setattr('baoyan.accounts.can_run_background_job', lambda owner: owner == 'one')
    store, _, _ = setup(tmp_path)
    next_url = ROOT + 'notices/list2.htm'
    sibling = ROOT + '2026/second/page.htm'
    menu = ROOT + 'undergraduate/list.htm'
    detail = page(DETAIL, f'<title>推免通知</title><a href="{menu}">通知公告</a>')
    assert any(x['url'] == menu for x in detail['_discovery']['links'])
    detail['text'] = TEXT + '\n合成院系\n' + '\n'.join(
        f'[本科招生](/other/{number})' for number in range(100))
    pages = {
        SECTION: listing(f'<a href="{next_url}">下一页</a>'),
        next_url: page(next_url, f'<title>通知公告</title><footer>合成大学 合成院系</footer>'
                                f'<a href="{sibling}">2027年博士招生简章</a>'),
        DETAIL: detail,
        sibling: source(TEXT + '\n合成院系') | {'url': sibling},
    }
    web = Web(pages)
    criteria = Criteria(schools=['合成大学'], entry_year=2027, max_pages=8, source_urls=[SECTION])
    job, _ = store.create('one', Start(request_id=uuid4(), criteria=criteria))
    job['_follow'] = {'school': '合成大学', 'department': '合成院系', 'background': True}
    store.save(job)
    service.execute(job['id'], store, engine=lambda j, s: service.run(j, s, web=web, model=model))
    result = store.get(job['id'])
    assert web.reads == [SECTION, DETAIL, next_url, sibling]
    assert len(result['_state']['refs']) == 4
    assert len(result['notice_ids']) == 2 and result['status'] == 'succeeded'


def test_cross_linked_sibling_keeps_its_verified_section_priority(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store, _, _ = setup(tmp_path)
    second = ROOT+'2026/second/page.htm'
    third = ROOT+'2026/third/page.htm'
    unrelated = ROOT+'other/list.htm'
    pages = {
        SECTION: listing(f'<a href="{second}">2027年博士招生简章</a>'
                         f'<a href="{third}">2027年硕士招生简章</a>'),
        DETAIL: page(DETAIL, f'<title>推免通知</title><a href="{second}">2027年博士招生简章</a>'),
        second: page(second, f'<title>招生简章</title><a href="{unrelated}">通知公告</a>'),
        third: source() | {'url': third},
        unrelated: page(unrelated, '<title>其他通知</title>'),
    }
    criteria = Criteria(schools=['合成大学'], entry_year=2027, max_pages=4, source_urls=[SECTION])
    job, _ = store.create('one', Start(request_id=uuid4(), criteria=criteria))
    job['_follow'] = {'school': '合成大学', 'department': '合成院系'}
    store.save(job)
    web = Web(pages)

    async def extract(*_):
        return PageExtraction(notice=None, follow_refs=[]), {}, 'synthetic'

    service.execute(job['id'], store, engine=lambda j, db: service.run(j, db, web=web, model=extract))
    assert web.reads == [SECTION, DETAIL, second, third]


def test_home_section_detail_cache_reuse_and_owner_isolation(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    criteria=Criteria(schools=['合成大学'],entry_year=2027,max_searches=4,max_pages=8)
    pages={ROOT:page(ROOT,'<title>合成大学</title><a href="/notices/list.htm">通知公告</a>'),
           SECTION:listing(),DETAIL:source()|{'url':DETAIL}}
    web=Web(pages);result=execute(store,criteria,web)
    assert web.reads==[ROOT,SECTION,DETAIL]
    assert result['usage']['model_requests']==1 and len(result['notice_ids'])==1
    sections=store.sections('one',criteria.model_dump())
    assert len(sections)==1 and sections[0]['from_url']==ROOT
    assert store.sections('two',criteria.model_dump())==[]
    assert store.sections('one',criteria.model_copy(update={'topic':'另一学院'}).model_dump())==[]
    assert store.sections('one',criteria.model_copy(update={'entry_year':2028}).model_dump())==sections
    web=Web(pages);second=execute(store,criteria,web)
    assert web.searches==[] and web.reads==[SECTION,DETAIL]
    assert second['usage']['model_requests']==0


def test_historical_notice_recovers_breadcrumb_section(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    old=ROOT+'zsxx/202509/t20250910_123.html'
    html='<title>2025夏令营</title><div class="breadcrumb"><a href="/">首页</a>&gt;<a href="/notices/list.htm">招生信息</a></div>'
    pages={old:page(old,html),SECTION:listing(),DETAIL:source()|{'url':DETAIL}}
    async def extract(config,criteria,p,refs,facts):
        if p['url']==old:return PageExtraction(notice=None,follow_refs=[]),{},'synthetic'
        return await model(config,criteria,p,refs,facts)
    web=Web(pages,start=old)
    result=execute(store,Criteria(schools=['合成大学'],entry_year=2027,max_pages=8),web,extract)
    assert web.reads==[old,SECTION,DETAIL] and len(result['notice_ids'])==1
    assert any(x['role']=='breadcrumb' for trace in result['trace'] if trace['step']=='discover' for x in trace['links'])


def test_empty_query_falls_back_without_combining_years(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    web=Web({DETAIL:source()|{'url':DETAIL}},start=DETAIL,empty_first=True)
    result=execute(store,Criteria(entry_year=2027,max_searches=4,max_pages=2),web)
    assert len(web.searches)==2 and '预推免' in web.searches[0] and '夏令营' in web.searches[1]
    assert len(result['notice_ids'])==1


def test_pagination_is_observed_and_partial_coverage_reported(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    next_url=ROOT+'notices/list2.htm'
    pages={SECTION:listing('<a href="list2.htm">下一页</a>'),DETAIL:source()|{'url':DETAIL}}
    web=Web(pages,start=SECTION)
    result=execute(store,Criteria(entry_year=2027,max_pages=2,source_urls=[SECTION]),web)
    assert 'PAGE_BUDGET_LIMITED_COVERAGE' in result['warnings']
    assert next_url in [result['_state']['refs'][r]['url'] for r in result['_state']['pending']]
    assert web.searches==[]


def test_more_buttons_keep_their_column_and_ignore_foreign_links():
    html='''<title>学院</title><div><section><h2>新闻动态</h2><a href="/news/list.htm">查看更多+</a></section>
    <section><h2>通知公告</h2><a href="/notices/list.htm">查看更多+</a></section></div>
    <a href="https://other.edu.cn/notices/list.htm">通知公告</a>
    <a href="javascript:void(0)">通知公告</a>'''
    links=inspect_html(ROOT,html)['links']
    assert [r['url'] for r in links]==[SECTION]


def test_decorated_section_rejects_unrelated_route_families_and_article_titles():
    url = ROOT + 'YanJS/mainnotice.html'
    links = ('<a href="/YanJS/mainnotice/1.html">2027年推免招生通知</a>'
             '<a href="/YanJS/mainnotice/2.html">2027年研究生招生办法</a>')
    menu = '<a href="/YanJS/enrollment.html">招生政策菜单</a>'
    listing = '<title>通知公告-考生与访客-研究生教学网</title>' + menu + links
    for inspect in (
        lambda: inspect_html(url, listing),
        lambda: inspect_text(url, '通知公告-考生与访客-研究生教学网',
                            '[推免招生通知](/YanJS/mainnotice/1.html) [研究生招生办法](/YanJS/mainnotice/2.html)'),
    ):
        result = inspect()
        assert result['kind'] == 'section'
        assert all(row['role'] == 'detail' for row in result['links'])
        assert [row['url'] for row in result['links'][:2]] == [
            ROOT + 'YanJS/mainnotice/1.html', ROOT + 'YanJS/mainnotice/2.html',
        ]
    assert inspect_html(url, listing.replace('/YanJS/mainnotice/', '/YanJS/other/'))['kind'] == 'unknown'
    assert inspect_html(url, '<title>推免招生办法-某校</title>' + links)['kind'] == 'unknown'


def test_fallback_markdown_retains_named_sections_without_guessing_more():
    meta=inspect_text(ROOT,'合成大学','[通知公告](/notices/list.htm) [查看更多](/news/list.htm)')
    assert [r['url'] for r in meta['links']]==[SECTION]


def test_publication_metadata_survives_article_only_body(monkeypatch):
    from baoyan.modules.official_notices import reader
    html=('<title>合成大学通知</title><div class="view-info"><span>时间：2026-09-24</span><span>浏览次数：10</span></div>'
          '<article>'+TEXT.replace('发布时间：2026年9月1日','')+'</article>').encode()
    monkeypatch.setattr(reader,'download',lambda u,d:(u,'text/html',html))
    result=reader.direct_read(DETAIL,service.DOMAINS)
    assert '时间：2026-09-24' in result['text']
    assert '浏览次数' not in result['text']


def test_failed_pdf_target_cannot_escape_allowlist_or_read_private_network(monkeypatch):
    import asyncio
    from baoyan.modules.official_notices import reader
    from baoyan.web_sources import NativeSettings, WebError
    web=reader.NoticeWeb(NativeSettings('synthetic','synthetic'))
    called=[]
    async def fallback(*a):called.append(True)
    monkeypatch.setattr(reader.NativeWeb,'read',fallback)
    with pytest.raises(WebError) as exc:
        asyncio.run(web.read(ROOT+'web/viewer.html?file=http%3A%2F%2F127.0.0.1%2Fsecret.pdf'))
    assert exc.value.code=='OFFICIAL_REDIRECT_BLOCKED' and not called


def test_unknown_institution_section_not_cached(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    web=Web({SECTION:listing()},start=SECTION)
    execute(store,Criteria(schools=['另一大学'],entry_year=2027,max_pages=1,source_urls=[SECTION]),web)
    assert store.sections('one',Criteria(schools=['另一大学'],entry_year=2027).model_dump())==[]


def test_directory_section_uses_observed_index_pagination():
    meta=inspect_html(ROOT+'zsxx/','<title>招生信息</title><a href="index_1.html">下一页</a><a href="/other/index_1.html">2</a>')
    assert [x['url'] for x in meta['links'] if x['role']=='pagination']==[ROOT+'zsxx/index_1.html']


def test_stale_cached_source_recovers_via_search(tmp_path,monkeypatch):
    from baoyan.web_sources import WebError
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only');store,_,_=setup(tmp_path)
    criteria=Criteria(schools=['合成大学'],entry_year=2027,max_searches=2,max_pages=4)
    store.save_section('one',criteria.model_dump(),{'url':SECTION})
    class Stale(Web):
        async def read(self,url):
            if url==SECTION:self.reads.append(url);raise WebError('OFFICIAL_HTTP_ERROR')
            return await super().read(url)
    web=Stale({DETAIL:source()|{'url':DETAIL}},start=DETAIL)
    result=execute(store,criteria,web)
    assert web.reads==[SECTION,DETAIL] and len(web.searches)==1 and result['notice_ids']
    assert 'OFFICIAL_HTTP_ERROR' in result['warnings']


def test_split_calendar_badge_requires_distinct_real_dated_rows():
    from baoyan.modules.official_notices.discovery import inspect_html
    def row(i, day):
        return (f'<a href="/info/123/{i}.htm"><div class="date flex"><span>{day}</span>2026-11</div>'
                f'<div>第{i}批博士招生通知</div></a>')
    header = '<title>研究生招生-合成大学学院</title>'
    site = 'https://unit.synthetic.edu.cn/index/admissions.htm'
    actual = inspect_html(site, header + row(1, '02') + row(2, '07'))
    assert actual['kind'] == 'section' and len(actual['links']) == 2
    assert inspect_html(site, header + row(1, '02') + row(1, '02'))['kind'] != 'section'
    assert inspect_html(site, header + row(1, '02') + row(2, '31'))['kind'] != 'section'


def test_mobile_list_uses_consistent_full_title_without_substituting_unrelated_labels():
    from baoyan.modules.official_notices.discovery import inspect_html
    listing = 'https://unit.synthetic.edu.cn/_t1/100/listm.htm'
    body = ('<title>通知公告</title><a href="/1021/pagem.htm" title="第一批博士招生方案">第一批博士...</a>'
            '<a href="/1022/pagem.htm" title="其他招生信息">学院简介...</a>'
            '<a href="/1101/listm.htm">本科生招生</a><a href="/_t1/100/listm2.htm">下一页</a>')
    found = inspect_html(listing, body)
    assert found['kind'] == 'section'
    assert [v['label'] for v in found['links'] if v['role'] == 'detail'] == ['第一批博士招生方案']
    assert any(v['role'] == 'pagination' for v in found['links'])


def test_counter_date_needs_vsb_article_header_not_content():
    from baoyan.modules.official_notices.discovery import inspect_html
    url = 'https://unit.synthetic.edu.cn/info/2026/123.htm'
    content = '<div class="v_news_content"><div>2025-10-06 点击：</div></div>'
    counter = '<script>_showDynClicks("wbnews", 1, 2)</script>'
    for header, expected in [
        ('<div>2026-12-11 点击：' + counter + '</div>', '2026-12-11'),
        ('<div><span> 发布日期：2026-11-02</span><span>浏览量：' + counter + '</span></div>', '发布日期：2026-11-02'),
        ('<div>2026-10-01 截止日期' + counter + '</div>', ''),
        ('<div>2026-10-01 点击：</div>', ''),
    ]:
        assert inspect_html(url, header + content)['publication_text'] == expected


def test_exact_counter_date_repairs_missing_model_field_only_with_body_evidence():
    from baoyan.modules.official_notices import service
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import data, source, TEXT
    notice = data()
    notice.published_on = notice.published_quote = None
    sample = PageExtraction(notice=notice, follow_refs=[])
    for stamp, expected in [('2026-08-23', '2026-08-23'), ('2026-08-22', None), ('2026-02-31', None), ('', None)]:
        page = source(TEXT + '\n2026-08-23\n2026-02-31')
        page['_discovery'] = {'publication_text': stamp}
        item, _ = service.validate(sample, page, [])
        assert (item.published_on.isoformat() if item.published_on else None) == expected
        assert item.published_quote == expected
    page['_discovery'] = {'publication_text': '2026-08-23'}
    existing, _ = service.validate(PageExtraction(notice=data(), follow_refs=[]), page, [])
    assert existing.published_on.isoformat() == '2026-09-01'
