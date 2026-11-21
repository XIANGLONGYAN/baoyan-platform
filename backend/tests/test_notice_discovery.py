"""Structural discovery and the production queue/extraction loop, offline."""
import hashlib
from uuid import uuid4
import pytest

from baoyan.modules.official_notices import service
from baoyan.modules.official_notices.discovery import inspect_html, inspect_text
from baoyan.modules.official_notices.schemas import Criteria, Start, PageExtraction
from test_official_notices import setup, source, model, TEXT

ROOT='https://synthetic.edu.cn/'
SECTION=ROOT+'notices/list.htm'
DETAIL=ROOT+'2026/notice/page.htm'


def page(url,html):
    meta=inspect_html(url,html)
    return source(html)|{'url':url,'title':meta['title'],'_discovery':meta,
                         'sha256':hashlib.sha256(html.encode()).hexdigest()}


def listing(extra=''):
    return page(SECTION,'<title>通知公告</title><footer>合成大学 合成院系</footer>'
                f'<a href="{DETAIL}">2027年接收推荐免试研究生通知</a>'+extra)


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
