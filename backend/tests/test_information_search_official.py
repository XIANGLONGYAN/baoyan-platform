import sys
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import official
from baoyan.web_sources import WebError

ROOT = 'https://cs.tju.edu.cn'


@pytest.mark.asyncio
@pytest.mark.parametrize('school,department,host,seconds', [
    ('合成大学', '', 'yz.example.edu.cn', 12),
    ('合成大学', '材料学院', 'yz.example.edu.cn', 7),
    ('北京科技大学', '', 'yzxc.ustb.edu.cn', 7),
    ('合成大学', '', 'yzxc.ustb.edu.cn', 7),
])
async def test_only_unmapped_school_policy_can_use_extra_issuer_time(monkeypatch, school, department, host, seconds):
    observed = []
    url = f'https://{host}/info/123.htm'

    async def record_timeout(task, timeout):
        observed.append(timeout)
        return await task

    def read(target, owner, unit):
        assert (target, owner, unit) == (url, school, department)
        return dict(url=target, title='接收推免生通知', text='申请条件与报名材料')

    monkeypatch.setattr(official.asyncio, 'wait_for', record_timeout)
    monkeypatch.setattr(official, 'static_admission_page', read)
    token = official.ADMISSION_HTML.set((school, department))
    try:
        page, method = await official.read_candidate(url)
    finally:
        official.ADMISSION_HTML.reset(token)
    assert page['url'] == url and method == 'official_reader'
    assert observed == [seconds]


@pytest.mark.parametrize('prefix', ['', 'site:yz.example.edu.cn '])
def test_equivalent_policy_expansion_changes_search_but_retains_site_and_year(prefix):
    school = '合成大学'
    prior = prefix + school + ' 2027年 推免生 申请条件'
    query = prefix + school + ' 2027年 接收推免生 申请条件 通知'
    alternate = official.distinct_policy_query(query, [prior], school, '')
    assert alternate == prefix + school + ' 2027 接收推免生 工作办法 申请条件'
    assert official.university_policy_details(alternate, school, '')
    assert not official.university_policy_terms(alternate, school, '')
    for other in [prior.replace('2027', '2026'), prior.replace('合成', '另一'), prior + ' 外语',
                  'site:abc.edu.cn ' + prior, '']:
        assert official.distinct_policy_query(query, [other], school, '') == query
    assert official.distinct_policy_query(query, [prior], school, '数学学院') == query


@pytest.mark.parametrize('path', ['/ssjg.jsp?wbtreeid=123', '/en/ssjgy.jsp?currentnum=5'])
def test_campus_search_results_are_not_policy_evidence(path):
    assert official.portal('https://yz.example.edu.cn' + path, '示例大学研究生招生网')
    assert not official.portal('https://yz.example.edu.cn/info/1021/2312.htm', '示例大学推免章程')


@pytest.mark.parametrize('school,host', [
    ('上海理工大学', 'saist.usst.edu.cn'), ('暨南大学', 'yz.jnu.edu.cn'),
    ('中国农业大学', 'cem.cau.edu.cn'), ('吉林大学', 'ee.jlu.edu.cn'), ('北京科技大学', 'yzxc.ustb.edu.cn'),
])
def test_verified_school_domains_still_require_matching_identity(school, host):
    page = dict(url=f'https://{host}/news/1001.htm', title='2027年接收推免研究生通知', text=school+'研究生院')
    assert official.school_owns_page(page, school)
    assert not official.school_owns_page(dict(page, text='相同的通知标题'), school)
    assert not official.school_owns_page(dict(page, url='https://not-the-school.edu.cn/1.htm'), school)


@pytest.mark.asyncio
@pytest.mark.parametrize('original', [True, False])
@pytest.mark.parametrize('topic', ['办法 研究生招生网', '报名材料', '报名截止时间'])
async def test_school_policy_reader_scope_is_local_to_fallback(monkeypatch, original, topic):
    async def search(owner, query, **kwargs):
        assert official.ADMISSION_HTML.get() == (before if original else ('合成大学', ''))
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')

    before = official.ADMISSION_HTML.get()
    monkeypatch.setattr(official, 'search_official', search)
    with pytest.raises(WebError):
        await official.search_official_fallback('user', '合成大学 2026 接收推免生 ' + topic,
                                                original_query=original)
    assert official.ADMISSION_HTML.get() == before


@pytest.mark.parametrize('query', [
    '合成大学 2026年 接收推荐免试研究生 报名材料', '合成大学2027推免申请截止时间',
    'site:yz.example.edu.cn 合成大学 2026 推免生 申请材料 官网',
    '合成大学推免申请材料', '合成大学 推免生 报名截止时间', '合成大学 推免 报名 截止时间',
    '合成大学 推免 报名 提交材料', '合成大学 2027年 推免生 接收 申请条件',
    '合成大学 2027年 接收 推免生 报名材料 提交截止日期 site:yz.example.edu.cn',
    '合成大学 2027年 推免生 申请条件 site:yz.example.edu.cn',
    '合成大学 推免 材料提交 截止时间 site:yz.example.edu.cn 官网',
])
def test_school_policy_detail_scope(query):
    assert official.university_policy_details(query, '合成大学', '')
    assert not official.university_policy_terms(query, '合成大学', '')
    assert not official.university_policy_details(query, '合成大学', '材料学院')
    for extra in [' 博士', ' 2025', ' 不要统考', ' 材料学院', ' 夏令营']:
        assert not official.university_policy_details(query + extra, '合成大学', '')


@pytest.mark.asyncio
@pytest.mark.parametrize('original', [True, False])
@pytest.mark.parametrize('school,domain,prefix,suffix', [
    ('武汉大学', 'whu.edu.cn', '', ''),
    ('河南大学', 'henu.edu.cn', '', ''),
    ('河北大学', 'hbu.edu.cn', 'site:yjsy.hbu.edu.cn ', ''),
    ('河南大学', 'henu.edu.cn', '', ' site:yz.henu.edu.cn'),
])
async def test_first_school_policy_detail_keeps_focus(monkeypatch, original, school, domain, prefix, suffix):
    query = f'{prefix}{school} 2026年 接收推荐免试研究生 申请材料{suffix}'
    observed = []

    async def search(self, terms, **kwargs):
        observed.append(terms)
        return [dict(url=f'https://gs.{domain}/info/1.htm', title=query)]

    async def read(*args, **kwargs):
        observed.append(official.ADMISSION_HTML.get())
        return []

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, '_read_hits', read)
    context = official.WORKFLOW_READ_ALL.set(True)
    try:
        await official.search_official_fallback('user', query, original_query=original)
    finally:
        official.WORKFLOW_READ_ALL.reset(context)
    terms = f'site:{domain} {query}' if school == '河南大学' and not (original or suffix) else query
    assert observed == [terms, None if original else (school, '')]
    assert official.ADMISSION_HTML.get() is None


@pytest.mark.parametrize('suffix', ['-合成大学招生网', '_合成大学研究生招生信息网', ' | 合成大学研究生招生网', '-合成大学研究生院'])
def test_school_admissions_site_signature(suffix):
    title = '2026年接收推免办法' + suffix
    heading, labels = official.split_site_labels(title, None)
    assert heading == '2026年接收推免办法'
    page = dict(url='https://yz.example.edu.cn/1.htm', title=title, text='其他大学', site_labels=labels)
    assert official.school_owns_page(page, '合成大学')
    assert not official.school_owns_page(page, '其他大学')
    assert not official.school_owns_page(dict(page, site_labels=[]), '合成大学')


@pytest.mark.parametrize('query, expected', [
    ('合成大学 2026年接收推荐免试研究生 申请条件 官网', '合成大学 2026 接收推荐免试研究生 章程 研究生院'),
    ('合成大学推免申请条件', '合成大学 接收推荐免试研究生 章程 研究生院'),
    ('合成大学 2027年 接收推免生 申请条件 通知', '合成大学 2027 接收推荐免试研究生 章程 研究生院'),
    ('合成大学 2027年 推免 接收 条件', '合成大学 2027 接收推荐免试研究生 章程 研究生院'),
    ('合成大学 接收 推免生 条件', '合成大学 接收推荐免试研究生 章程 研究生院'),
    ('合成大学 推免 接收 条件 计算机学院', ''),
    ('合成大学 2027年 推免 推荐 条件', ''),
    ('合成大学 2027年 推免 条件', ''),
    ('合成大学 推免 申请条件 通知 公示名单', ''),
    ('site:example.edu.cn 合成大学 推免 申请条件 官网', 'site:example.edu.cn 合成大学 接收推荐免试研究生 章程 研究生院'),
    ('合成大学 预推免 申请条件', ''),
    ('合成大学 推免申请条件 2024和2025对比', ''),
    ('合成大学 推免申请条件 英语六级', ''),
    ('site:example.edu.cn 合成大学 2026 推免生 报名条件', 'site:example.edu.cn 合成大学 2026 接收推荐免试研究生 章程 研究生院'),
    ('合成大学材料学院2026年推免申请条件', ''),
    ('合成大学2026年推免申请条件 英语六级', ''),
    ('合成大学2026年推免申请条件和复试安排', ''),
])
def test_university_policy_terms(query, expected):
    assert official.university_policy_terms(query, '合成大学', '') == expected
    assert not official.university_policy_terms(query, '合成大学', '材料学院')


@pytest.mark.parametrize('proof', [
    '<a href="https://www.synthetic.edu.cn/">合成大学</a>',
    '<div>版权所有 © 合成大学 地址</div>',
    '<meta name="author" content="合成大学研究生院">',
])
def test_admissions_home_requires_same_school_and_origin(monkeypatch, proof):
    url = 'https://yz.synthetic.edu.cn/news/99.html'
    page = dict(url=url, title='合成大学接收推免生办法', text='申请条件')
    root = 'https://yz.synthetic.edu.cn/'
    html = ('<title>研究生招生网</title>' + proof).encode()
    def read(target, domains, check_redirect):
        assert target == root
        check_redirect(root)
        return root, 'text/html', html
    monkeypatch.setattr(official, 'download', read)
    assert official.verify_admissions_home(page, '合成大学')
    assert not official.admissions_home_matches(html, 'synthetic.edu.cn', '其他大学')
    assert not official.verify_admissions_home(dict(page, title='转载：合成大学推免'), '合成大学')
    monkeypatch.setattr(official, 'download', lambda *a, **kw: ('https://other.edu.cn/', 'text/html', html))
    with pytest.raises(official.WebError):
        official.verify_admissions_home(page, '合成大学')


@pytest.mark.parametrize('body', [True, False])
def test_generic_graduate_portal_requires_a_campus_header_link_and_named_office(body):
    def check(link, imprint, title='研究生院'):
        content = f'<div class="header">{link}</div><footer>{imprint}</footer>'
        if body:
            content = f'<body>{content}</body>'
        raw = f'<html><head><title>{title}</title></head>{content}</html>'.encode()
        return official.admissions_home_matches(raw, 'synthetic.edu.cn', '合成大学')

    link = '<a href="http://www.synthetic.edu.cn/">学校主页</a>'
    imprint = '<span>版权所有：合成大学研究生院</span>'
    assert check(link, imprint)
    assert not check(link, imprint, '其他大学研究生院')
    for bad in ['', link.replace('学校主页', '友情链接'), link.replace('.cn/', '.cn.invalid/'),
                link.replace('.cn/', '.cn/other'), f'<article>{link}</article>',
                f'<div aria-hidden="true">{link}</div>']:
        assert not check(bad, imprint)
    for bad in ['', imprint.replace('合成', '其他'), imprint.replace('研究生院', '研究生院校友会'),
                f'<blockquote>{imprint}</blockquote>', f'<div style="display:none">{imprint}</div>']:
        assert not check(link, bad)


def test_admission_office_copyright_and_nested_portal_title(monkeypatch):
    url = 'https://yz.synthetic.edu.cn/admission/page.htm'
    root = 'https://yz.synthetic.edu.cn/'
    portal = '<title>合成大学研究生招生信息网/title>\r\n<title>'
    title = '合成大学2027年接收推荐免试研究生章程'
    html = (portal + title + '</title><body><p>发布时间：2026-09-16</p>'
            '<p>我校推免生申请条件。申请人须取得所在院校的推荐免试资格，按期提交材料。</p></body>').encode()
    homepage = (portal + '研究生招生信息网</title><body><div><h1>'
                '版权所有：合成大学研究生院　|　备案编号</h1></div></body>').encode()

    def read(target, domains, **kwargs):
        assert target in (root, url)
        return target, 'text/html', html if target == url else homepage

    monkeypatch.setattr(official, 'download', read)
    page = official.static_admission_page(url, '合成大学', '')
    assert page['_admissions_issuer'] == ('合成大学', url)
    assert page['article_heading'] == page['title'] == title
    assert page['text'].startswith(title) and '/title>' not in page['text']
    assert not official.static_admission_page(url, '其他大学', '')


@pytest.mark.parametrize('proof', [
    '<article><p>版权所有：合成大学研究生院</p></article>',
    '<blockquote><div>版权所有：合成大学研究生院</div></blockquote>',
    '<div hidden><p>版权所有：合成大学研究生院</p></div>',
    '<footer><!--版权所有：合成大学研究生院--></footer>',
    '<div role="main"><span>版权所有：合成大学研究生院</span></div>',
    '<p>版权所有：合成大学研究生院校友会</p>',
    '<p>版权所有：合成大学附属学院</p>',
    '<p>版权所有：合成大学研究生院</p>' + '<p>正文</p>' * 25,
])
def test_office_copyright_cannot_be_an_article_or_longer_name(proof):
    html = ('<title>合成大学研究生招生网</title><body>' + proof + '</body>').encode()
    assert not official.admissions_home_matches(html, 'synthetic.edu.cn', '合成大学')


@pytest.mark.parametrize('name', ['合成大学', '合成大学 - Synthetic University', '合成大学 SyntheticUniversity'])
def test_reverse_link_requires_dated_policy_and_exact_issuer_on_both_sites(monkeypatch, name):
    campus = 'https://www.synthetic.edu.cn/'
    office = 'https://gs.synthetic.edu.cn/'
    page = dict(url=office + '2026/page.htm', title='合成大学2027年接收推荐免试硕士研究生预报名通知',
                text='申请条件仅供本校招生。')
    pages = {
        office: '<title>合成大学研究生院</title>',
        campus: f'<title>{name}</title><nav><a href="http://gs.synthetic.edu.cn/">研究生教育</a></nav>',
    }
    reads = []

    def read(url, domains, check_redirect):
        reads.append(url)
        check_redirect(url)
        return url, 'text/html', pages[url].encode()

    monkeypatch.setattr(official, 'download', read)
    assert official.verify_admissions_home(page, '合成大学')
    assert reads == [office, campus]
    reads.clear()
    for title in ['合成大学推免通知', '合成大学2027年接收推免生拟录取名单',
                  '合成大学物理学院2027年接收推免生通知', '合成大学2027年接收推免生工作汇总']:
        assert not official.verify_admissions_home(dict(page, title=title), '合成大学')
    pages[office] = '<title>其他大学研究生院</title>'
    assert not official.verify_admissions_home(page, '合成大学')
    assert campus not in reads


@pytest.mark.parametrize('proof', [
    '<a href="https://other.synthetic.edu.cn/">研究生院</a>',
    '<a href="https://gs.synthetic.edu.cn.invalid/">研究生教育</a>',
    '<a href="https://gs.synthetic.edu.cn/news.html">研究生教育</a>',
    '<a href="https://gs.synthetic.edu.cn/?target=foo">研究生教育</a>',
    '<a href="https://gs.synthetic.edu.cn/">合作学校</a>',
    '<a hidden href="https://gs.synthetic.edu.cn/">研究生招生</a>',
    '<article><a href="https://gs.synthetic.edu.cn/">研究生教育</a></article>',
    '<a href="https://gs.synthetic.edu.cn@else.edu.cn/">研究生招生</a>',
])
def test_external_references_and_public_mentions_do_not_establish_graduate_identity(proof):
    raw = ('<title>合成大学</title>' + proof).encode()
    assert not official.campus_links_office(raw, '合成大学', 'gs.synthetic.edu.cn')


def test_redirect_of_campus_home_cannot_certify_graduate_office(monkeypatch):
    page = dict(url='https://gs.synthetic.edu.cn/policy.htm',
                title='合成大学2027年接收推荐免试研究生通知', text='申请条件')

    def read(url, domains, check_redirect):
        if url.startswith('https://www.'):
            check_redirect('https://other.synthetic.edu.cn/')
        return url, 'text/html', '<title>合成大学研究生院</title>'.encode()

    monkeypatch.setattr(official, 'download', read)
    with pytest.raises(official.WebError, match='OFFICIAL_REDIRECT_BLOCKED'):
        official.verify_admissions_home(page, '合成大学')


def test_http_notice_needs_explicit_title_and_exact_https_campus_identity(monkeypatch):
    page = dict(url='http://yz.synthetic.edu.cn/news/25.htm', title='\u200b合成大学2026年接收推免生通知',
                text='合成大学2026年推免生申请条件')
    def read(target, domains, check_redirect):
        assert target == 'https://www.synthetic.edu.cn/'
        check_redirect(target)
        return target, 'text/html', '<title>合成大学</title>'.encode()
    monkeypatch.setattr(official, 'download', read)
    assert official.verify_admissions_home(page, '合成大学')
    for title in ('转载合成大学2026年推免办法', '合成大学医学院2026年推免办法', '研究生招生网', '合成大学2026年招生'):
        assert not official.verify_admissions_home(dict(page, title=title), '合成大学')
    for url, name in [('https://www.synthetic.edu.cn/', '合成大学医学院'),
                      ('https://www.synthetic.edu.cn/', '其他大学')]:
        monkeypatch.setattr(official, 'download', lambda *a, **kw: (url, 'text/html', f'<title>{name}</title>'.encode()))
        assert not official.verify_admissions_home(page, '合成大学')
    monkeypatch.setattr(official, 'download', lambda *a, **kw: ('http://www.synthetic.edu.cn/', 'text/html', b''))
    with pytest.raises(official.WebError):
        official.verify_admissions_home(page, '合成大学')


def test_long_navigation_only_trims_a_dated_campus_policy_with_verified_issuer(monkeypatch):
    url = 'https://yz.synthetic.edu.cn/news/25.htm'
    title = '合成大学2026年接收推荐免试研究生（含直博生）工作章程'
    text = '校外链接\n' * 300 + title + '\n发布时间：2025-09-15\n我校接收推免生的申请条件如下。'
    page = dict(url=url, title='合成大学研究生招生网', text=text)
    def download(target, *args, **kwargs):
        raw = '<title>合成大学研究生招生网</title>'
        if target != url:
            raw += '<a href="https://www.synthetic.edu.cn/">合成大学</a>'
        return target, 'text/html', raw.encode()
    monkeypatch.setattr(official, 'download', download)
    def read(*args, **kw):
        assert kw['attachments'] is False
        return page.copy()
    monkeypatch.setattr(official, 'direct_read', read)
    result = official.static_admission_page(url, '合成大学', '')
    assert result['article_heading'] == title and result['text'].startswith(title)
    monkeypatch.setattr(official, 'admissions_home_matches', lambda *args: False)
    assert not official.static_admission_page(url, '合成大学', '')
    for invalid in [dict(title='招生目录'), dict(article_heading='学院公告'),
                    dict(text=text.replace('发布时间', '报名时间')), dict(text=text.replace('我校', '其他大学')),
                    dict(text=text.replace('合成大学', '其他大学')), dict(text=text+'\n'+title+'\n'),
                    dict(text='导航'*1800+text), dict(url=url.replace('https:', 'http:'))]:
        assert not official.admission_body_heading(dict(page, **invalid), '合成大学')


@pytest.mark.asyncio
@pytest.mark.parametrize('markup, retained', [
    ('<h1><span>{heading}</span></h1>', True),
    ('<h2>{heading}</h2>', True),
    ('<h1>示例大学2026年接收推免生通知</h1>', False),
    ('<h1>{heading}</h1><h2>{heading}</h2>', False),
    ('<h1><a href="/old">{heading}</a></h1>', False),
    ('<aside><h1>{heading}</h1></aside>', False),
    ('<h1><span hidden>{heading}</span></h1>', False),
    ('<div style="display: none"><h1>{heading}</h1></div>', False),
    ('', False),
])
async def test_intake_year_retained_only_for_a_matching_article_heading(monkeypatch, markup, retained):
    import re
    import time

    url = 'https://gs.synthetic.edu.cn/info/1245/7139.htm'
    title = '合成大学2027年接收推荐免试研究生预报名通知'
    body = '申请条件包括取得推免资格。申请者须遵纪守法，诚实守信，身心健康。' * 3
    raw = ('<html><head><title>' + title + '</title></head><body>' + markup.format(heading=title)
           + '<article>' + body + '</article><footer>版权所有：合成大学</footer></body></html>').encode()
    monkeypatch.setattr(official, 'download', lambda target, domains: (url, 'text/html', raw))
    page = official.static_admission_page(url, '合成大学', '')

    async def read(target):
        assert target == url
        return page, 'official_reader'

    monkeypatch.setattr(official, 'read_candidate', read)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official._read_hits([dict(url=url, title=title)], '合成大学', '', re.compile('申请条件'),
                                         {'2027'}, [], False, [], False, time.monotonic() + 5)
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert rows[0]['read_text'].startswith(title + '\n') is retained
    assert rows[0]['read_text'].count(title) == int(retained)
    assert title not in rows[0]['match_text']


def test_admissions_home_excludes_search_and_mentions(monkeypatch):
    html = '<title>研招网</title><article>合成大学推免经验</article>'.encode()
    assert not official.admissions_home_matches(html, 'synthetic.edu.cn', '合成大学')
    page = dict(url='https://yz.synthetic.edu.cn/search/index.jsp', site_name='合成大学', title='推免', text='申请条件')
    assert not official.school_owns_page(page, '合成大学')


@pytest.mark.parametrize('school,host', [
    ('东南大学','yzb.seu.edu.cn'), ('南开大学','yzb.nankai.edu.cn'),
    ('南京航空航天大学','www.graduate.nuaa.edu.cn'), ('北京航空航天大学','yzb.buaa.edu.cn'),
    ('大连理工大学','info.dlut.edu.cn'), ('兰州大学','yz.lzu.edu.cn'),
    ('中国传媒大学','yz.cuc.edu.cn'), ('苏州大学','dzxx.suda.edu.cn'),
])
def test_admission_document_cannot_change_campus_by_title_or_subdomain(school, host):
    title = school + ' 2026 年推荐免试研究生招生工作办法'
    page = dict(title=title, text='我校推免生报名材料', url=f'https://{host}/2025/example.pdf')
    assert official.school_owns_page(page, school)
    assert not official.school_owns_page(dict(page, url=f'https://{host}.other.edu.cn/example.pdf'), school)
    assert not official.school_owns_page(dict(page, title='其他大学2026年报名材料'), school)
    assert not official.school_owns_page(dict(page, url=f'https://{host}/search?q=2026'), school)


def test_school_notice_without_footer_requires_known_domain(monkeypatch):
    html = ('<title>南京大学2026年接收推荐免试研究生工作办法</title>'
            '<article>申请条件和报名材料。申请人应当获得所在学校推荐免试资格，并在规定时间内向申请院系提交成绩单及其他材料。</article>')
    monkeypatch.setattr(official, 'download', lambda url, *_: (url, 'text/html', html.encode()))
    monkeypatch.setattr(official, 'direct_read', lambda url, *args, **kw: dict(
        url=url, title='南京大学2026年接收推荐免试研究生工作办法', text='申请条件和报名材料'))
    assert official.static_admission_page('https://yzb.nju.edu.cn/a.htm', '南京大学', '')
    assert not official.static_admission_page('https://other.edu.cn/a.htm', '南京大学', '')


def test_cv_heading_preserves_faculty_identity_for_composition():
    from baoyan.modules.information_search.mentor_answer import check_profile_names
    title = '林海秋-合成大学能源学院'
    name = official.profile_heading(title, '个人履历')
    assert name == '林海秋'
    assert not official.profile_heading('教师队伍-合成大学能源学院', '个人履历')
    assert not official.profile_heading(title, '关于推免的通知')
    assert not official.profile_heading('林海秋', '个人简介')
    sources = [dict(platform='official', title=name, body=title + '\n2025年至今，教授')]
    check_profile_names('推荐林海秋：研究电化学。', sources)
    with pytest.raises(ValueError, match='林海秋'):
        check_profile_names('推荐程晓山：研究电化学。', sources)


@pytest.mark.parametrize('notice', ['版权所有©2018 合成大学 材料学院', 'Copyright © 2017-2026 合成大学材料学院'])
def test_copyright_issuer_is_separate_from_quoted_article_text(notice):
    page = dict(url='https://school.synthetic.edu.cn/notices/12.htm', title='推免复试安排',
                text=notice, publisher_text='')
    assert not official.school_owns_page(page, '合成大学')
    assert not official.department_owns_page(page, '材料学院', '合成大学')
    page['publisher_text'] = notice
    assert official.school_owns_page(page, '合成大学')
    assert official.department_owns_page(page, '材料学院', '合成大学')
    assert not official.school_owns_page(page, '其他大学')
    assert not official.department_owns_page(page, '其他学院', '合成大学')


def test_compound_admissions_retry_preserves_year_stage_and_topic():
    prefix = '合成大学 材料学院 '
    retry = lambda tail: official.empty_admission_query(prefix+tail, '合成大学', '材料学院')
    assert retry('2027年 推免 复试 英语 科研项目') == prefix+'2027年 推荐免试 复试 英语 科研项目 实施方案'
    for extra in ('但排除第一轮', '夏令营', '2027年到2028年', '博士', '其他学院', '近两年'):
        assert not retry('推免 复试 '+extra)


@pytest.mark.parametrize('container', ['article', 'main', 'blockquote', 'aside', 'div class="wp_articlecontent"'])
def test_static_publisher_rejects_in_article_copyright(monkeypatch, container):
    url='https://school.synthetic.edu.cn/2026/09/notice/page.htm'
    header = '<title>材料学院推免复试工作通知</title>'
    article = '<article>现就本年度推荐免试研究生复试录取工作通知如下。请考生关注线上抽签和面试时间，现场核查后进行英语考核和科研汇报。相关要求及具体安排详见下文。</article>'
    copyright = '<div class="copyright">版权所有©2018 合成大学 材料学院</div>'
    html = header + article + f'<{container}>'+copyright+f'</{container.split()[0]}>'
    monkeypatch.setattr(official,'download',lambda *_:(url,'text/html',html.encode()))
    assert not official.static_admission_page(url,'合成大学','材料学院')
    html = header + article + copyright
    result=official.static_admission_page(url,'合成大学','材料学院')
    assert '英语考核' in result['text']
    assert '版权所有' not in result['text']
    assert not official.static_admission_page(url,'其他大学','材料学院')


@pytest.mark.asyncio
@pytest.mark.parametrize('school,expected', [('合成大学', 1), ('其他大学', 0)])
@pytest.mark.parametrize('suffix,section_title,notice_title', [
    ('/graduate/list.htm', '通知公告', '材料学院2027年接收推荐免试研究生复试实施方案'),
    ('/recruit/graduate', '研究生招生 | 合成大学材料学院', '材料学院推荐免试入围面试通知'),
])
async def test_workflow_drills_into_verified_college_index_only(
    monkeypatch, school, expected, suffix, section_title, notice_title,
):
    base = 'https://school.synthetic.edu.cn'
    index = base + suffix
    unrelated = base+'/other.htm'
    target = base+'/notice.htm'
    visited = []
    async def discover(_self, query):
        return [dict(title=section_title,url=index),dict(title='材料学院博士研究生招生复试实施方案',url=unrelated)]
    async def read(url):
        visited.append(url)
        data = dict(url=url, publisher_text='版权所有©2018 合成大学 材料学院')
        if url == index:
            return dict(data,title=section_title,text='招生公告列表',links=[
                dict(url=unrelated,label='材料学院博士研究生招生复试实施方案'),
                dict(url=target,label=notice_title),
                dict(url='https://other.synthetic.edu.cn/1.htm',label='推免复试通知')]),'browser'
        if url==unrelated:
            return dict(data,title='材料学院博士研究生招生复试实施方案',
                        text='本轮普通博士研究生招生复试考核时间为四月初，推免生不在本次报名范围。'),'browser'
        return dict(data,title='材料学院接收推荐免试研究生复试实施方案',
                    text='本次复试包含英语考核和综合面试，考生须提前准备申请材料。'),'browser'
    monkeypatch.setattr(official.NativeSettings,'from_env',lambda: object())
    monkeypatch.setattr(official.NativeWeb,'search',discover)
    monkeypatch.setattr(official,'read_candidate',read)
    token=official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('one',f'{school} 材料学院 推免 复试 面试')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert [row['url'] for row in rows] == [target]*expected
    assert visited == [unrelated] + ([index] if expected or '合成大学' not in section_title else []) + [target]*expected


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['interview', 'results', 'timeout', 'wrong_school'])
async def test_interview_results_do_not_hide_verified_plan(monkeypatch, case):
    origin = 'https://school.synthetic.edu.cn'
    index, results, plan = [origin + suffix for suffix in ('/graduate/list.htm','/score.htm','/plan.htm')]
    visited = []
    result_title = '材料学院2027年接收推免研究生复试成绩及双向选择的通知'
    plan_title = '材料学院2027年接收推免研究生复试实施方案'
    async def discover(_self, query):
        return [dict(title=result_title,url=results), dict(title='通知公告',url=index)]
    async def read(url):
        visited.append(url)
        data = dict(url=url,publisher_text='版权所有©2018 合成大学 材料学院')
        if url==index:
            if case=='wrong_school':
                data['publisher_text']='版权所有©2018 其他大学 材料学院'
            return dict(data,title='通知公告',text='招生公告列表',links=[
                dict(url=results,label=result_title),dict(url=plan,label=plan_title)]),'browser'
        if url==plan:
            if case=='timeout':
                raise TimeoutError
            return dict(data,title=plan_title,text='本次复试包含英语考核和综合面试，考生须提前准备申请材料。'),'browser'
        return dict(data,title=result_title,text='我院已发布2027年接收推免研究生复试成绩，考生可登录系统查看。'),'browser'
    monkeypatch.setattr(official.NativeSettings,'from_env',lambda:object())
    monkeypatch.setattr(official.NativeWeb,'search',discover)
    monkeypatch.setattr(official,'read_candidate',read)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        question = '合成大学 材料学院 推免 复试 ' + ('成绩' if case=='results' else '面试')
        rows = await official.search_official('one',question)
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert [row['url'] for row in rows] == ([plan,results] if case=='interview' else [results])
    assert visited.count(results) == 1
    assert (index in visited) == (case!='results')
    assert (plan in visited) == (case in ('interview','timeout'))


def setup_search(monkeypatch, hits, browser):
    async def search(_self, query):
        assert query
        return hits

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setitem(
        sys.modules, 'baoyan.modules.information_search.browser',
        SimpleNamespace(read_in_browser=browser, is_unavailable_page=lambda title, _text: title == '404 Not Found'),
    )


@pytest.mark.asyncio
async def test_official_search_filters_portals_departments_and_other_universities(monkeypatch):
    visits = []
    school_title = '天津大学计算机学院2027年夏令营通知'
    hits = [
        {'title': '计算机学院官网', 'url': ROOT},
        {'title': '通知公告', 'url': ROOT + '/notice/list1.html'},
        {'title': '北京大学计算机学院夏令营通知', 'url': 'https://cs.pku.edu.cn/notice/1.html'},
        {'title': '天津大学、北京大学夏令营汇总', 'url': ROOT + '/notice/overview.htm'},
        {'title': school_title, 'url': ROOT + '/1.html'},
        {'title': school_title, 'url': ROOT + '/1.html#same'},
        {'title': '天津大学其他学院夏令营通知', 'url': ROOT + '/2.html'},
        {'title': '天津大学夏令营通知', 'url': ROOT + '/3.html'},
        {'title': '天津大学夏令营通知', 'url': ROOT + '/4.html'},
    ]

    async def browser(url):
        visits.append(url)
        if url.endswith('/1.html'):
            return {
                'url': url, 'title': school_title,
                'text': '天津大学计算机学院2027年夏令营。报名时间为2026年6月1日至6月10日，请在截止前提交申请。',
                'article_heading': '计算机学院',
            }
        if url.endswith('/2.html'):
            return {
                'url': url, 'title': '天津大学经管学院夏令营通知',
                'text': '天津大学经管学院公布夏令营申请流程，材料接收截止日期为6月10日。',
            }
        return {
            'url': url, 'title': '北京大学计算机学院2027年夏令营通知',
            'text': '北京大学计算机学院发布夏令营通知。天津大学计算机学院旧闻见底部链接。',
        }

    setup_search(monkeypatch, hits, browser)
    found = await official.search_official('owner', '查天津大学计算机学院2027年夏令营通知')
    assert visits == [ROOT + '/1.html', ROOT + '/2.html', ROOT + '/3.html']
    assert len(found) == 1
    assert found[0]['retrieval_method'] == 'browser'
    assert found[0]['url'] == ROOT + '/1.html'
    assert found[0]['title'] == school_title
    assert '报名时间' in found[0]['excerpt']


@pytest.mark.asyncio
async def test_official_browser_unavailable_uses_bounded_reader_but_block_is_final(monkeypatch):
    hits = [
        {'title': '天津大学计算机学院夏令营通知', 'url': ROOT + '/one.html'},
        {'title': '天津大学计算机学院夏令营通知', 'url': ROOT + '/two.html'},
        {'title': '天津大学计算机学院夏令营通知', 'url': ROOT + '/details.pdf'},
    ]
    seen = []

    async def browser(url):
        if url.endswith('/two.html'):
            raise WebError('OFFICIAL_ADDRESS_BLOCKED')
        raise WebError('OFFICIAL_BROWSER_UNAVAILABLE')

    def fallback(url, domains):
        seen.append(url)
        assert 'edu.cn' in domains
        return {
            'url': url, 'title': '天津大学计算机学院夏令营通知',
            'text': '天津大学计算机学院夏令营。提交报名材料时请核对通知中的申请条件。',
        }

    setup_search(monkeypatch, hits, browser)
    monkeypatch.setattr(official, 'direct_read', fallback)
    found = await official.search_official('owner', '天津大学 计算机学院 夏令营')
    assert set(seen) == {ROOT + '/one.html', ROOT + '/details.pdf'}
    assert [item['retrieval_method'] for item in found] == ['official_reader', 'official_reader']

    setup_search(monkeypatch, hits[1:2] + hits[:1], browser)
    monkeypatch.setattr(official, 'direct_read', lambda url, domains: {
        'url': url, 'title': '天津大学计算机学院夏令营通知',
        'text': '天津大学经管学院春季运动会。与目标无关的校内声明。',
    })
    with pytest.raises(WebError) as error:
        await official.search_official('owner', '天津大学 计算机学院 夏令营')
    assert error.value.code == 'OFFICIAL_CONTENT_UNAVAILABLE'


@pytest.mark.asyncio
async def test_direct_official_url_needs_no_search_key_and_honors_question(monkeypatch):
    detail = ROOT + '/info/1030/188345665775456809121213145167458463454848655554322231948494.html'
    title = '天津大学计算机学院夏令营通知'

    async def browser(url):
        assert url == detail
        return {
            'url': url, 'title': title,
            'text': title + '\n请在指定截止日期前提交申请，报名材料以学院网页公布清单为准。',
        }

    def no_search_key():
        raise AssertionError('Direct URL must not request a search key')

    setup_search(monkeypatch, [], browser)
    monkeypatch.setattr(official.NativeSettings, 'from_env', no_search_key)
    result = await official.search_official('owner', detail)
    assert result[0]['url'] == detail
    assert title not in result[0]['match_text']
    assert await official.search_official('owner', f'{detail} 查天津大学计算机学院夏令营通知') == result
    assert await official.search_official('owner', f'{detail} 查天津大学软件学院夏令营通知') == []
    with pytest.raises(WebError) as error:
        await official.search_official('owner', 'https://www.gov.cn/notice.html')
    assert error.value.code == 'OFFICIAL_URL_REQUIRED'


@pytest.mark.asyncio
async def test_issuer_school_can_be_evidenced_after_article_intro(monkeypatch):
    root = 'https://me.sjtu.edu.cn/YanJS/'
    good = root + 'mainnotice/7569.html'
    name = '机械与动力工程学院2026年接收推荐免试研究生预推免办法'
    hits = [
        {'title': name, 'url': root + 'search/keyword/p2.html'},
        {'title': name, 'url': root + 'mainnotice/p2.html'},
        {'title': '某乙大学转载：上海交通大学' + name, 'url': root + '7896.html'},
        {'title': '上海交通大学' + name, 'url': 'https://www.other.edu.cn/7569.html'},
        {'title': name, 'url': good},
    ]
    visits = []

    async def browser(url):
        visits.append(url)
        return {
            'url': url, 'title': name,
            'text': '项目简介。' * 300 + '\n报名请查阅上海交通大学推免网报系统（https://ga.sjtu.edu.cn/apply）。'
                    '\n机械与动力工程学院研究生教务办',
        }

    setup_search(monkeypatch, hits, browser)
    records = await official.search_official('owner', '2026年上海交通大学的机械与动力工程学院预推免')
    assert visits == [good]
    assert [record['url'] for record in records] == [good]
    assert '推免网报系统' in records[0]['excerpt']


@pytest.mark.asyncio
async def test_unknown_school_uses_issuer_metadata_and_error_text_is_unavailable(monkeypatch):
    name = '某甲大学计算机学院2027年夏令营办法'
    good = 'https://dept.a.edu.cn/7569.html'
    unproven = 'https://dept.b.edu.cn/7569.html'
    error = 'https://dept.c.edu.cn/7569.html'
    copyright = 'https://dept.d.edu.cn/7569.html'
    hits = [{'title': name, 'url': url} for url in (good, unproven, copyright)]

    async def browser(url):
        return {
            'url': url,
            'title': '404 Not Found' if url == error else name,
            'text': '本院发布夏令营消息，报名时应按照通知中给出的要求提交材料。'
                    '某甲大学招生官网（https://dept.b.edu.cn/apply）。',
            'publisher_text': '主办单位：某甲大学' if url == copyright else '友情链接：某甲大学计算机学院',
            'site_name': '某甲大学计算机学院' if url == good else '',
        }

    setup_search(monkeypatch, hits, browser)
    monkeypatch.setattr(official, 'direct_read', lambda _url, _domains: {
        'title': '404 Not Found', 'text': '测试错误内容', 'url': error,
    })
    records = await official.search_official('owner', '某甲大学计算机学院夏令营')
    assert [record['url'] for record in records] == [good, copyright]
    setup_search(monkeypatch, [{'title': name, 'url': error}], browser)
    with pytest.raises(WebError) as blocked:
        await official.search_official('owner', '某甲大学计算机学院夏令营')
    assert blocked.value.code == 'OFFICIAL_CONTENT_UNAVAILABLE'


@pytest.mark.asyncio
async def test_contact_table_mention_cannot_attribute_notice_to_target_department(monkeypatch):
    organizer = 'https://cs.tju.edu.cn/notice/department.htm'
    wrong = 'https://yzb.tju.edu.cn/notice/other.htm'
    hits = [
        {'title': '天津大学2026夏令营通知', 'url': wrong},
        {'title': '天津大学2026夏令营通知', 'url': organizer},
    ]

    async def browser(url):
        if url == wrong:
            return {
                'url': url, 'title': '天津大学研究生招生网',
                'text': '为做好2026级招生工作，特协助北京中关村学院举办2026级夏令营。'
                        '\n各学院招生管理工作人员联系方式\n智能与计算学部\n022-00000000',
            }
        return {
            'url': url, 'title': '天津大学研究生招生网',
            'text': '本次夏令营须通过学校系统填写报名申请及提交所需的各项材料。',
            'article_heading': '天津大学智能与计算学部2026年夏令营通知',
        }

    setup_search(monkeypatch, hits, browser)
    records = await official.search_official('owner', '天津大学 智能与计算学部 2026 夏令营')
    assert [record['url'] for record in records] == [organizer]
    assert '智能与计算学部' in records[0]['title']


@pytest.mark.asyncio
async def test_department_notice_uses_cms_issuer_and_actual_admission_year(monkeypatch):
    url = 'https://cs.example.edu.cn/info/1046/2007.htm'
    heading = '2021年我系优秀大学生夏令营招生简章'

    async def browser(target):
        return {
            'url': target, 'title': heading + '-示例大学计算机科学与技术系',
            'article_heading': heading,
            'text': '示例大学信息学院拟于7月9日-11日举办本年度暑期夏令营，报名流程见下文。'
                    '2026年的活动另行通知。',
        }

    setup_search(monkeypatch, [], browser)
    results = await official.search_official('owner', f'示例大学信息学院 2021 夏令营 {url}')
    assert [item['url'] for item in results] == [url]
    assert await official.search_official('owner', f'示例大学信息学院 2026 夏令营 {url}') == []
    assert await official.search_official('owner', f'另一大学信息学院 2021 夏令营 {url}') == []


@pytest.mark.asyncio
async def test_notice_keyword_reaches_official_search_and_excludes_other_genres(monkeypatch):
    titles = ['研究生奖学金公示', '研究生夏令营报名通知', '教师主页']
    hits = [{'url': f'{ROOT}/{i}.html', 'title': title} for i, title in enumerate(titles)]

    async def browser(url):
        index = int(url.rsplit('/', 1)[1].split('.')[0])
        text = ['奖学金评选结果如下，本次评选已经完成，请相关同学查看获奖名单。',
                '本次夏令营面向全国高校学生开放申请，请有意申请的同学按时提交资料。',
                '教师研究方向包括社会经济和管理，负责研究生奖学金评审工作。'][index]
        return {'url': url, 'title': titles[index], 'text': text}

    setup_search(monkeypatch, hits, browser)
    result = await official.search_official('owner', '奖学金', notices_only=True)
    assert [row['title'] for row in result] == titles[:1]
    assert '评选结果' in result[0]['excerpt']
    assert not await official.search_official('owner', '交流资助', notices_only=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('heading', ['学术交流大会召开', ''])
async def test_notice_search_does_not_classify_site_suffix_as_article_heading(monkeypatch, heading):
    title = '学术交流大会召开 - 学院通知公告'
    async def browser(url):
        return {'url': url, 'title': title, 'article_heading': heading,
                'text': '今年学术交流大会顺利召开，来自全国的学者共同参与了交流。'}
    setup_search(monkeypatch, [{'url': ROOT + '/article.html', 'title': title}], browser)
    assert not await official.search_official('owner', '学术交流', notices_only=True)

@pytest.mark.asyncio
async def test_verified_cms_department_suffix_survives_notice_title_cleanup(monkeypatch):
    hits = [{'url': ROOT + f'/{unit}.html', 'title': '2026年夏令营通知'} for unit in ('software', 'other')]
    async def browser(url):
        unit = '软件学院' if '/software.' in url else '化学学院'
        return {'url':url, 'title':'2026年夏令营通知-天津大学' + unit + ' - 通知公告',
                'text':'本院将举办暑期夏令营，欢迎同学报名参加，本次活动的材料要求如下。'}
    setup_search(monkeypatch, hits, browser)
    rows = await official.search_official('owner', '天津大学软件学院夏令营', notices_only=True)
    assert [(r['url'],r['title']) for r in rows] == [(hits[0]['url'], '2026年夏令营通知')]

def test_notice_api_department_and_leading_verbs_share_results(monkeypatch):
    from test_information_search import URL, workbench
    expected = ROOT + '/software.html'
    wrong = ROOT + '/chem.html'
    async def browser(url):
        unit = '软件学院' if url == expected else '化学学院'
        return {'url': url, 'title': '2026年夏令营通知-天津大学' + unit,
                'text': '本院将举办暑期夏令营，欢迎同学报名参加，本次活动的材料要求如下。'}
    setup_search(monkeypatch, [{'url':url, 'title':'夏令营通知'} for url in (wrong, expected)], browser)
    client = workbench(None)
    for scope in ('软件学院', '天津大学软件学院', '天津大学的软件学院', '天津大学下设的软件学院'):
        for prefix in ('', '查', '请帮我查一下', '查询 '):
            response = client.post(URL, json={'query':prefix + scope + '夏令营',
                                              'sources':['official'], 'official_notices_only':True})
            assert response.status_code == 200
            sources = response.json()['blocks'][0]['sources']
            assert [item['url'] for item in sources] == [expected]

    missing = client.post(URL, json={'query':'天津大学的软件学院夏令营 奖学金',
                                      'sources':['official'], 'official_notices_only':True})
    assert missing.json()['blocks'][0]['sources'] == []

@pytest.mark.asyncio
@pytest.mark.parametrize('heading', ['通知公告', '研究生院'])
async def test_generic_site_heading_keeps_article_title_with_internal_dashes(monkeypatch, heading):
    async def browser(url):
        return {'url':url, 'title':'暑期夏令营—报名安排通知 - 天津大学研究生院 - 通知公告',
                'article_heading':heading, 'text':'申请材料和日期如下，本院欢迎同学报名参加暑期活动，具体报名安排见附件。'}
    setup_search(monkeypatch,[{'url':ROOT+'/x.html','title':'夏令营通知'}],browser)
    rows = await official.search_official('owner', '夏令营', notices_only=True)
    assert [r['title'] for r in rows] == ['暑期夏令营—报名安排通知']

@pytest.mark.parametrize(('term','heading'), [
    ('推荐免试','2027年接收推荐免试研究生工作办法'),
    ('招收','2027年招收优秀研究生工作办法'),
    ('免试','2027年接收免试攻读研究生工作办法'),
])
def test_admission_genre_and_stacked_publisher_labels_at_api(monkeypatch, term, heading):
    from test_information_search import URL, workbench
    rows = {'right':(heading,'天津大学软件学院'), 'dept':(heading,'天津大学化学学院'),
            'wrong-school':(heading,'南开大学软件学院'), 'news':(term+'工作会议顺利召开','天津大学软件学院')}
    async def browser(url):
        article, publisher = rows[url.rsplit('/',1)[1].split('.')[0]]
        return {'url':url,'title':article+' - '+publisher+' - 通知公告',
                'text':'本院申请材料与具体安排详见附件，请按要求填写材料并提交申请。'}
    setup_search(monkeypatch, [{'url':ROOT+'/'+key+'.html','title':title+' - '+publisher}
                              for key,(title,publisher) in rows.items() if key != 'news'],browser)
    client = workbench(None)
    def results():
        r = client.post(URL,json={'query':'天津大学的软件学院'+term,'sources':['official'],'official_notices_only':True})
        assert r.status_code == 200
        return [(s['title'],s['url']) for s in r.json()['blocks'][0]['sources']]
    assert results() == [(heading, ROOT+'/right.html')]
    setup_search(monkeypatch,[{'url':ROOT+'/news.html','title':rows['news'][0]}],browser)
    assert results() == []

def test_admissions_meeting_notice_and_meeting_coverage_have_distinct_results(monkeypatch):
    from test_information_search import URL, workbench
    titles = ['学院召开2027年研究生招生工作会议','学院举行研究生招生宣传活动','关于召开研究生招生工作会议的通知']
    pages = {ROOT+f'/meeting{i}.html':title for i,title in enumerate(titles)}
    async def browser(url):
        return {'url':url,'title':pages[url],'text':'我院研究生招生工作涉及各相关部门，请参阅本院公开发布的详细安排。'}
    setup_search(monkeypatch,[{'title':title,'url':url} for url,title in pages.items()],browser)
    r = workbench(None).post(URL,json={'query':'招生','sources':['official'],'official_notices_only':True})
    assert [(s['url'],s['title']) for s in r.json()['blocks'][0]['sources']] == [(ROOT+'/meeting2.html',titles[2])]

@pytest.mark.parametrize('closing', ['即将结束','将于6月20日结束'])
def test_pending_registration_deadline_is_not_a_past_event_report(monkeypatch, closing):
    from test_information_search import URL, workbench
    titles = ['2026年暑期夏令营报名'+closing,'2026年暑期夏令营圆满落幕']
    async def browser(url):
        return {'url':url,'title':titles[int(url[-6])],
                'text':'夏令营申请材料请在2026年9月1日17时前提交，具体时间以报名系统为准。'}
    setup_search(monkeypatch,[{'title':t,'url':ROOT+f'/{i}.html'} for i,t in enumerate(titles)],browser)
    r = workbench(None).post(URL,json={'query':'夏令营','sources':['official'],'official_notices_only':True})
    assert [s['url'] for s in r.json()['blocks'][0]['sources']] == [ROOT+'/0.html']

def test_notice_search_matches_tuimian_abbreviation_without_dropping_constraints(monkeypatch):
    from test_information_search import URL, workbench
    title = '2026年接收推荐免试研究生报名通知'
    url = ROOT + '/recommended.html'
    async def browser(target):
        return {'url':target, 'title':title, 'text':'本院面向全国接收推荐免试研究生，申请人请准备申请材料并在规定时间完成报名。'}
    setup_search(monkeypatch,[{'title':title,'url':url}],browser)
    client = workbench(None)
    for query, wanted in [('推荐免试',True),('推免',True),('预推免',False),('推免 奖学金',False)]:
        r = client.post(URL,json={'query':query,'sources':['official'],'official_notices_only':True})
        assert [s['url'] for s in r.json()['blocks'][0]['sources']] == ([url] if wanted else []), query

@pytest.mark.parametrize('prefix, wrapped', [([],False), (['附件1'],False), (['天津大学'],False), (['附件1','天津大学'],True)])
def test_real_pdf_title_controls_notice_api_instead_of_filename_or_search_hit(monkeypatch,prefix,wrapped):
    from io import BytesIO
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen.canvas import Canvas
    from baoyan.modules.official_notices import reader
    from test_information_search import URL, workbench

    documents = {}
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    for name, heading in [('details.pdf','天津大学夏令营报名通知'), ('35abcd.pdf','天津大学工作交流纪要')]:
        raw = BytesIO()
        page = Canvas(raw)
        page.setFont('STSong-Light', 18)
        lines = ['天津大学夏令营', '报名通知'] if wrapped and name == 'details.pdf' else [heading]
        for index, line in enumerate(prefix + lines):
            page.drawString(50, 790 - 28 * index, line)
        page.setFont('STSong-Light', 11)
        page.drawString(50, 610, '正文引用天津大学夏令营报名通知，请留意相关材料要求。' * 3)
        page.save()
        documents[ROOT + '/' + name] = raw.getvalue()
    async def search(self, query):
        return [{'url':url, 'title':'天津大学夏令营报名通知'} for url in documents]
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(reader, 'download', lambda url, domains:(url,'application/pdf',documents[url]))
    r = workbench(None).post(URL,json={'query':'天津大学夏令营','sources':['official'],'official_notices_only':True})
    assert [(s['url'],s['title']) for s in r.json()['blocks'][0]['sources']] == [
        (ROOT+'/details.pdf','天津大学夏令营报名通知')]

@pytest.mark.asyncio
@pytest.mark.parametrize('site_label',['通知公告','通知公示','公告','新闻通告','面向学生的通知'])
async def test_section_is_only_a_hint_and_discovered_details_share_the_page_budget(monkeypatch,site_label):
    section = ROOT + '/tzgg/18.htm'
    wrong = ROOT + '/news/other.html'
    matching = ROOT + '/news/current.html'
    seen = []
    async def browser(url):
        seen.append(url)
        if url == section:
            return {'url':url,'title':site_label+'-天津大学软件学院（新）','article_heading':site_label,
                    'text':'研究生招生有关公告，请查看下列文章。' * 5,
                    'links':[{'url':'https://elsewhere.edu.cn/x.html','label':'夏令营报名通知'},
                             {'url':wrong,'label':'夏令营报名通知'}, {'url':matching,'label':'夏令营报名通知'}]}
        unit = '化学学院' if url == wrong else '软件学院'
        return {'url':url,'title':'夏令营报名通知-天津大学'+unit,
                'text':'本院夏令营报名相关材料要求与日程安排如下，请报名学生核对。'}
    setup_search(monkeypatch,[{'url':section,'title':'通知公告-天津大学软件学院（新）'}],browser)
    rows = await official.search_official('local','天津大学软件学院',notices_only=True)
    assert seen == [section,wrong,matching]
    assert [row['url'] for row in rows] == [matching]

@pytest.mark.parametrize('fast_first', [True,False])
def test_notice_api_returns_completed_pages_when_remaining_time_runs_out(monkeypatch, fast_first):
    import asyncio
    from test_information_search import URL, workbench
    hits = [{'title':'夏令营报名通知','url':ROOT+f'/{i}.html'} for i in range(3)]
    attempts = []
    async def read(url):
        attempts.append(url)
        if fast_first and url == hits[0]['url']:
            return {'url':url,'title':'夏令营报名通知','text':'夏令营报名时间及申请材料要求如下。' * 4}, 'browser'
        await asyncio.sleep(1)
        raise AssertionError('test candidate should have been cancelled')
    # Compress the actual upstream source timeout and the adapter's budgets together.
    wait = asyncio.wait_for
    async def compressed(coroutine, timeout):
        return await wait(coroutine, 0.25 if timeout == 48 else timeout)
    setup_search(monkeypatch, hits, None)
    monkeypatch.setattr(asyncio, 'wait_for', compressed)
    monkeypatch.setattr(official, 'NOTICE_TOTAL_SECONDS', 0.12, raising=False)
    monkeypatch.setattr(official, 'NOTICE_PAGE_SECONDS', 0.08, raising=False)
    monkeypatch.setattr(official, 'read_candidate', read)
    r = workbench(None).post(URL,json={'query':'夏令营','sources':['official'],'official_notices_only':True})
    block = r.json()['blocks'][0]
    assert block['status'] == ('evidence' if fast_first else 'source_blocked')
    assert [s['url'] for s in block['sources']] == ([hits[0]['url']] if fast_first else [])
    assert len(attempts) == (3 if fast_first else 2)


@pytest.mark.asyncio
async def test_workflow_reads_fourth_official_candidate_with_legacy_default_unchanged(monkeypatch):
    visits=[]
    title='天津大学计算机学院夏令营通知'
    hits=[dict(title=title,url=ROOT+f'/{i}.html') for i in range(4)]
    async def browser(url):
        visits.append(url)
        if url.endswith('/3.html'):
            return dict(url=url,title=title,text='天津大学计算机学院夏令营招生申请材料要求，报名须提交成绩单、个人陈述和相关证明，请于截止日前完成。',article_heading='计算机学院')
        return dict(url=url,title='北京大学计算机学院通知',text='北京大学计算机学院招生，报名须提交成绩单、个人陈述和相关证明，请于截止日前完成。')
    setup_search(monkeypatch,hits,browser)
    assert not await official.search_official('owner','天津大学计算机学院夏令营')
    assert len(visits)==3
    visits.clear();token=official.WORKFLOW_READ_ALL.set(True)
    try:
        found=await official.search_official('owner','天津大学计算机学院夏令营')
    finally:official.WORKFLOW_READ_ALL.reset(token)
    assert len(visits)==4 and [row['url'] for row in found]==[ROOT+'/3.html']

@pytest.mark.asyncio
async def test_faculty_template_uses_labelled_unit_and_skips_old_candidates(monkeypatch):
    scope = '示例大学 材料学院 教师个人主页 AI 研究方向'
    root = 'https://faculty.example.edu.cn/'
    unavailable, wrong, valid = (root+part for part in ('absent','other','profile'))
    hits=[{'title':'教师个人主页','url':unavailable}]
    searched=[];read=[]
    async def search(_self,query):
        searched.append(query)
        return hits if len(searched)==1 else [*hits,{'title':'甲的个人主页','url':wrong},{'title':'乙的个人主页','url':valid}]
    async def page(url):
        read.append(url)
        if url==unavailable:raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        name='示例乙' if url==valid else '示例甲'
        unit='材料学院' if url==valid else '化学学院'
        text=f'{name}\n教授\n友情链接：示例大学材料学院\n单位\n[{unit}](#)\n研究方向\n· 先进材料制备'
        return dict(url=url,title=f'{name}的个人主页-示例大学个人主页',text=text),'browser'
    monkeypatch.setattr(official.NativeSettings,'from_env',lambda:object())
    monkeypatch.setattr(official.NativeWeb,'search',search)
    monkeypatch.setattr(official,'read_candidate',page)
    result=await official.search_official('owner',scope)
    assert [r['url'] for r in result]==[valid]
    assert '先进材料制备' in result[0]['excerpt']
    assert read.count(unavailable)==1 and len(searched)==3
    assert 'AI' in searched[-1]
    assert not official.faculty_excerpt('示例乙的个人主页-别校大学个人主页', '单位\n材料学院\n研究方向\n· 先进材料制备', '示例大学','材料学院')

def test_faculty_bio_requires_current_full_affiliation_and_profile_heading():
    bio='王小明教授、博士生导师、示例大学材料学院教授。目前主要研究磁性材料。'
    assert official.faculty_bio('个人简介',bio,'示例大学','材料学院')==('王小明',bio)
    assert official.faculty_bio('会议新闻',bio,'示例大学','材料学院') is None
    assert official.faculty_bio('个人简介',bio,'示例大学','化学学院') is None


def test_directory_requires_institution_and_field_on_same_row():
    from baoyan.modules.information_search.official import directory_excerpt, faculty_direction

    title = '高端材料项目校内导师名单'
    dept = '材料学院'
    text = '甲 计算机学院 人工智能\n乙 材料学院 聚合物\n丙 材料学院 机器学习辅助材料设计'
    assert directory_excerpt(title, text, dept, 'AI for Science').startswith('丙')
    assert not directory_excerpt(title, text, '化工学院', 'AI for Science')
    assert not directory_excerpt(title, text, dept, '纤维素')
    assert not directory_excerpt('学校新闻汇总', text, dept, 'AI for Science')
    assert faculty_direction({'focus': {'value': '某老师评价；AI for Science 相关导师补充'}}) == 'AI for Science'
    assert faculty_direction({'direction': {'value': '催化'}, 'focus': {'value': '历史评价'}}) == '催化'


def test_joint_direction_needs_both_terms_on_one_teacher_row():
    from baoyan.modules.information_search.official import directory_excerpt, joint_direction
    text = '甲 材料学院 人工智能与光伏\n乙 材料学院 电化学 Email training\n丙 材料学院 使用机器学习研究电化学'
    assert joint_direction('有没有 AI + 电化学相关的导师？') == ('AI', '电化学')
    assert joint_direction('机器学习＋新材料方向') == ('机器学习', '新材料')
    assert directory_excerpt('校内导师名单', text, '材料学院', 'AI + 电化学').startswith('丙')
    assert not directory_excerpt('校内导师名单', text, '材料学院', 'AI + 新材料')


@pytest.mark.asyncio
async def test_cross_field_roster_reads_next_group_and_prioritizes_joint_evidence(monkeypatch):
    school, dept = '示例大学', '化学学院'
    monkeypatch.setitem(official.FACULTY_DIRECTORIES, (school, dept), ('https://example.edu.cn/faculty',))
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    async def search(self, query):
        return []
    def directory(url, terms):
        return [(1, {'url': f'https://example.edu.cn/{i}', 'title': str(i)}) for i in range(10)]
    async def read(rows, *args, **kwargs):
        assert len(rows) <= 2 * official.MAX_PAGES
        values = ['AI 研究光伏', '电化学', 'Email', '机器学习辅助电化学', '光伏', '电化学']
        return [dict(**row, match_text=values[i]) for i, row in enumerate(rows)]
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, 'faculty_directory_hits', directory)
    monkeypatch.setattr(official, '_read_hits', read)
    context = official.FACULTY_SCOPE.set((school, dept, 'AI + 电化学', set()))
    all_pages = official.WORKFLOW_READ_ALL.set(True)
    try:
        hits = await official.search_official('qa', '示例大学 化学学院 导师研究方向')
        assert hits[0]['title'] == '3'
        assert all(h['match_text'] != 'Email' for h in hits)
    finally:
        official.FACULTY_SCOPE.reset(context)
        official.WORKFLOW_READ_ALL.reset(all_pages)


@pytest.mark.asyncio
async def test_first_generic_professor_does_not_suppress_specific_directory(monkeypatch):
    school, department, field = '天津大学', '化工学院', '生物催化'
    generic = {'url': 'https://tju.edu.cn/old', 'title': '教授主页', 'excerpt': '阻燃功能材料'}
    directory = {'url': 'https://tju.edu.cn/new', 'title': '导师及方向一览', 'excerpt': '化工学院 生物催化'}
    queries = []
    async def search(self, query):
        queries.append(query)
        return [directory] if '导师名单' in query else [generic]
    async def read(rows, *args, **kwargs):
        return rows
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, '_read_hits', read)
    context = official.FACULTY_SCOPE.set((school, department, field, {'tju.edu.cn'}))
    try:
        results = await official.search_official('qa', '天津大学 化工学院 教授研究方向')
        assert [r['url'] for r in results] == [directory['url'], generic['url']]
        assert len(queries) == 2 and field in queries[1]
        generic['excerpt'] = '主要研究生物催化'
        queries.clear()
        assert await official.search_official('qa', '天津大学 化工学院 教授研究方向') == [generic]
        assert len(queries) == 1
    finally:
        official.FACULTY_SCOPE.reset(context)


@pytest.mark.asyncio
async def test_search_coalesces_identical_full_pages_on_the_same_official_host(monkeypatch):
    from baoyan.modules.information_search import official
    import re
    from asyncio import get_running_loop

    first = 'https://energy.xmu.edu.cn/info/1509/17399.htm'
    duplicate = 'https://energy.xmu.edu.cn/info/1589/17439.htm'
    different_host = 'https://chem.xmu.edu.cn/info/1509/17399.htm'
    urls = (first, duplicate, different_host)

    async def read(url):
        return {'url': url, 'title': '个人履历', 'text': '完整教师履历正文',
                '_discovery': {'kind': 'article'}}, 'direct'

    monkeypatch.setattr(official, 'read_candidate', read)
    monkeypatch.setattr(official, 'excerpt_from', lambda *args, **kwargs: '机器学习')
    hits = [{'url': url, 'title': '个人履历'} for url in urls]
    clock = get_running_loop().time() + 30
    args = (hits, '', '', re.compile('履历'), set(), [], False)

    auto = await official._read_hits(*args, [], False, clock)
    direct = await official._read_hits(*args, urls, False, clock)
    assert [row['url'] for row in auto] == [first, different_host]
    assert [row['url'] for row in direct] == list(urls)


@pytest.mark.asyncio
async def test_official_index_material_requires_discovered_url_body_and_transient_failure(monkeypatch):
    title = '天津大学计算机学院2027年夏令营通知'
    query = '天津大学 计算机学院 2027 夏令营'
    body = (
        '天津大学计算机学院2027年夏令营采用网上申请。申请材料包括本人简历、本科成绩单及专业排名证明。'
        '报名时间为6月1日至6月10日。学院会在报名截止后审核申请，并以邮件告知审核结果。'
        '接到通知的申请人需要参加线上综合面试。面试期间需要展示本科期间完成的项目。'
        '具体安排将由学院通过研究生招生网站发布。'
    )
    direct = ROOT + '/direct.html'
    recovered = ROOT + '/recovered.html'
    blocked = ROOT + '/blocked.html'
    snippet = ROOT + '/snippet.html'
    changed = ROOT + '/changed.html'
    old_browser_warning = ROOT + '/old-browser.html'
    attachment = ROOT + '/system/_content/download.jsp?urltype=news.DownloadAttachUrl&wbfileid=example'

    async def browser(url):
        if url == direct:
            return {'url': direct, 'title': title, 'text': body}
        return_error = 'OFFICIAL_TLS_INVALID' if url == blocked else 'OFFICIAL_CONNECTION_FAILED'
        raise WebError(return_error)

    calls = []
    async def index(_self, endpoint, payload):
        calls.append((endpoint, payload))
        return {'results': [
            {'url': direct, 'title': title, 'content': '应优先保留原站正文。' + body},
            {'url': recovered + '#index', 'title': title, 'content': '持恒测试。' + body},
            {'url': blocked, 'title': title, 'content': body},
            {'url': snippet, 'title': title, 'content': body, 'snippet': body},
            {'url': changed + '?source=another-document', 'title': title, 'content': body},
            {'url': old_browser_warning, 'title': title+' · 检测到您的浏览器版本过于老旧', 'content': body},
            {'url': attachment, 'title': title, 'content': body},
            {'url': 'https://example.com/recovered.html', 'title': title, 'content': body},
        ]}

    def offline(_url, _domains):
        raise WebError('OFFICIAL_CONNECTION_FAILED')

    setup_search(monkeypatch, [{'url': url, 'title': title} for url in (direct, recovered, blocked, snippet, changed, old_browser_warning, attachment)], browser)
    monkeypatch.setattr(official.NativeWeb, 'post', index)
    monkeypatch.setattr(official, 'direct_read', offline)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        records = await official.search_official('owner', query)
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert calls == [('search', {'query': query, 'count': 6, 'need_content': True})]
    assert [(record['url'], record['retrieval_method']) for record in records] == [
        (direct, 'browser'), (recovered, 'official_index'),
    ]
    assert records[1]['read_text'].startswith('持恒测试。')

    calls.clear()
    with pytest.raises(WebError) as error:
        await official.search_official('owner', recovered + '?user_supplied=private')
    assert error.value.code == 'OFFICIAL_CONNECTION_FAILED'
    assert calls == []


@pytest.mark.asyncio
async def test_official_browser_validation_error_is_preserved_when_reader_cannot_connect(monkeypatch):
    async def browser(_url):
        raise WebError('OFFICIAL_PAGE_UNREADABLE')

    def offline(_url, _domains):
        raise WebError('OFFICIAL_CONNECTION_FAILED')

    setup_search(monkeypatch, [], browser)
    monkeypatch.setattr(official, 'direct_read', offline)
    with pytest.raises(WebError) as error:
        await official.read_candidate(ROOT + '/article.html')
    assert error.value.code == 'OFFICIAL_PAGE_UNREADABLE'


@pytest.mark.asyncio
@pytest.mark.parametrize('notices_only', [True, False])
async def test_admissions_navigation_is_not_an_article(monkeypatch, notices_only):
    section = 'https://yzb.sjtu.edu.cn/xxgs/xlygs'
    article = 'https://yzb.sjtu.edu.cn/xxgs/announcement'
    title = '夏令营公示 - 上海交通大学研究生招生网'

    async def browser(url):
        if url == section:
            return {
                'url': section, 'title': title, 'article_heading': '夏令营公示',
                'text': '网上报名\n招生管理办法公示\n入营名单公示\n结果公示\n快速链接\n博士招生：1234\n'
                        + '[招生材料](/some-navigation-path-with-many-characters)\n' * 25,
                'links': [{'url':article,'label':'夏令营报名通知'}],
            }
        return {'url':article,'title':title,'article_heading':'夏令营公示',
                'text':'此次夏令营自6月3日上午开始报名，请上传成绩单和登记表。申请人可按具体流程提交材料。'}

    setup_search(monkeypatch, [], browser)
    records = await official.search_official('owner', section, notices_only=notices_only)
    assert [record['url'] for record in records] == ([article] if notices_only else [])
    records = await official.search_official('owner', article, notices_only=notices_only)
    assert [record['url'] for record in records] == [article]


@pytest.mark.asyncio
async def test_explicit_official_url_preserves_origin_connection_diagnostic(monkeypatch):
    async def failed(url):
        raise WebError('OFFICIAL_CONNECTION_FAILED')

    monkeypatch.setattr(official, 'read_candidate', failed)
    with pytest.raises(WebError, match='OFFICIAL_CONNECTION_FAILED'):
        await official.search_official('alice', 'https://cs.tju.edu.cn/notices/18.htm')


@pytest.mark.asyncio
@pytest.mark.parametrize(('failure', 'expected_calls'), [(None, 2), ('discovery', 1), ('read', 1)])
async def test_zero_official_discovery_retries_only_same_scope(failure, expected_calls, monkeypatch):
    query = '天津大学 智能与计算学部 2027届 夏令营 面试 项目经历'
    retry_query = '天津大学 智能与计算学部 2027届 夏令营 通知'
    calls = []
    target = ROOT + '/camp/2027.html'
    old = ROOT + '/camp/2026.html'

    async def discover(_self, keyword):
        calls.append(keyword)
        if failure == 'discovery':
            raise WebError('WEB_UNAVAILABLE')
        if keyword == retry_query or failure == 'read':
            return [{'url': target, 'title': '天津大学智能与计算学部2027届夏令营活动通知'},
                    {'url': old, 'title': '天津大学智能与计算学部2026届夏令营活动通知'}]
        return []

    async def read(url):
        if failure == 'read':
            raise WebError('OFFICIAL_CONNECTION_FAILED')
        year = '2027' if url == target else '2026'
        title = f'天津大学智能与计算学部{year}届夏令营活动通知'
        return ({'url': url, 'title': title, 'text': f'{title}。欢迎申请。报名时间与参加条件详见学院说明。',
                 'site_name': '天津大学智能与计算学部'}, 'official_reader')

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', discover)
    monkeypatch.setattr(official, 'read_candidate', read)
    if failure == 'read':
        async def empty_index(*_args):
            return {}
        monkeypatch.setattr(official, 'read_indexed_candidates', empty_index)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        if failure:
            with pytest.raises(WebError):
                await official.search_official('owner', query)
        else:
            rows = await official.search_official('owner', query)
            assert [row['url'] for row in rows] == [target]
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert calls == [query, retry_query][:expected_calls]


@pytest.mark.parametrize('query', [
    '天津大学 智能与计算学部 2026年11月 夏令营 面试',
    '天津大学 智能与计算学部 2026至2027年 夏令营 面试',
    '天津大学 智能与计算学部 夏令营 面试 只看2027届',
    '天津大学 智能与计算学部 排除某项目 夏令营 面试',
    '天津大学 智能与计算学部 夏令营 预推免 面试',
    '天津大学 智能与计算学部 夏令营 通知',
])
def test_empty_admission_query_keeps_complex_constraints_on_original_path(query):
    assert official.empty_admission_query(query, '天津大学', '智能与计算学部') is None


@pytest.mark.asyncio
async def test_workflow_route_returns_cited_official_notice_after_empty_discovery(tmp_path, monkeypatch):
    import httpx
    from baoyan.modules.information_search.api import SearchResponse, build_block
    from test_search_workflow import Fixture, body, setup

    query = '天津大学 智能与计算学部 2027届 夏令营 面试 项目经历'
    refined = '天津大学 智能与计算学部 2027届 夏令营 通知'
    url = ROOT + '/admissions/camp-2027.html'
    title = '天津大学智能与计算学部2027届夏令营活动通知'
    visits = []
    fixture = Fixture()
    fixture.cache_sufficient = True
    normal_model = fixture.model

    async def execute(payload, owner, **_kwargs):
        assert payload.sources == ['official']
        block = await build_block(owner, None, payload.query, None, platforms=payload.sources)
        return SearchResponse(blocks=[block])

    async def model(stage, data, choice, schema):
        if stage == 'queries':
            return {'queries': [{'goal_id': 'g1', 'platform': 'official', 'query': query}]}
        return await normal_model(stage, data, choice, schema)

    async def discover(_web, keyword):
        visits.append(keyword)
        return [{'title': title, 'url': url}] if keyword == refined else []

    async def read(candidate):
        return ({'url': candidate, 'title': title, 'text': f'{title}。面试报名时间与材料提交方式如下。',
                 'site_name': '天津大学智能与计算学部'}, 'official_reader')

    fixture.execute = execute
    fixture.model = model
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', discover)
    monkeypatch.setattr(official, 'read_candidate', read)
    _, app, _ = setup(tmp_path, fixture)
    req = body(question='只看官网，查天津大学智能与计算学部2027届夏令营面试信息')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        response = await client.post('/w/workflow/turns', json=req)
    out = response.json()
    assert response.status_code == 200 and out['state'] == 'completed'
    assert visits == [query, refined]
    assert [item['url'] for item in out['cards']] == [url]
    assert any(cite['url'] == url for block in out['answer_blocks'] for cite in block['citations'])

@pytest.mark.asyncio
@pytest.mark.parametrize('provider_failure', ['WEB_UNAVAILABLE', None])
async def test_faculty_search_uses_verified_department_directory(provider_failure, monkeypatch):
    host = 'materials.sysu.edu.cn'
    teacher = f'https://{host}/teacher/519'
    sibling = 'https://mse.sysu.edu.cn/teacher/529'
    downloaded = []
    read = []

    async def search(self, query):
        if provider_failure:
            raise WebError(provider_failure)
        return [{'url': sibling, 'title': '中山大学材料科学与工程学院教师研究方向'}]

    def download(url, domains, **kwargs):
        assert domains == (host,)
        downloaded.append(url)
        return url, 'text/html', f"""
        <div><h4>陈楷炫</h4><p>研究方向：机器学习与计算材料</p><a href="/teacher/519">详情</a></div>
        <div><h4>不相关</h4><p>研究方向：陶瓷加工</p><a href="/teacher/22">详情</a></div>
        <div><h4>其他学院</h4><p>研究方向：人工智能</p><a href="{sibling}">详情</a></div>
        """.encode()

    async def read_candidate(url):
        read.append(url)
        return {'url': url, 'title': '陈楷炫 | 中山大学材料学院',
                'text': '陈楷炫，副教授。研究方向：机器学习和第一性原理计算，用于材料方向研究。',
                'site_name': '中山大学材料学院'}, 'official_reader'

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, 'download', download)
    monkeypatch.setattr(official, 'read_candidate', read_candidate)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('test-owner', '中山大学 材料学院AI for Science相关导师推荐')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)

    assert set(downloaded) == set(official.FACULTY_DIRECTORIES['中山大学', '材料学院'])
    assert read == [teacher]
    assert [row['url'] for row in rows] == [teacher]
    assert '机器学习' in rows[0]['read_text']

@pytest.mark.asyncio
async def test_verified_name_only_roster_requires_live_membership_and_relevant_profile(monkeypatch):
    host = 'energy.xmu.edu.cn'
    profile = f'https://{host}/info/1509/17399.htm'
    unlisted = f'https://{host}/info/1529/15559.htm'
    sibling = 'https://iai.xmu.edu.cn/info/1529/15559.htm'
    read = []

    async def search(self, query):
        return [{'url': sibling, 'title': '厦门大学人工智能研究院教师研究方向'}]

    def download(url, domains, **kwargs):
        assert url == f'https://{host}/szll/jsdw.htm'
        assert domains == (host,)
        return url, 'text/html', f"""
        <ul><li><a href="../info/1509/17399.htm">徐文彬</a></li>
        <li><a href="{sibling}">其他学院</a></li>
        <li><a href="/info/1400/54742.htm">未核验研究方向</a></li></ul>
        """.encode()

    async def read_candidate(url):
        read.append(url)
        return {'url': url, 'title': '徐文彬-厦门大学能源学院',
                'text': '徐文彬，厦门大学能源学院教授。研究方向：AI for Science与能源存储。',
                'site_name': '厦门大学能源学院'}, 'official_reader'

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, 'download', download)
    monkeypatch.setattr(official, 'read_candidate', read_candidate)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('test-owner', '厦门大学能源学院 AI for Science导师推荐')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)

    assert read == [profile]
    assert [row['url'] for row in rows] == [profile]
    assert unlisted not in read
    assert 'AI for Science' in rows[0]['read_text']
