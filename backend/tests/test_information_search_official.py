import sys
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import official
from baoyan.web_sources import WebError

ROOT = 'https://cs.tju.edu.cn'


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


@pytest.mark.asyncio
async def test_first_generic_professor_does_not_suppress_specific_directory(monkeypatch):
    school, department, field = '天津大学', '化工学院', '生物催化'
    generic = {'url': 'https://tju.edu.cn/old', 'title': '教授主页', 'excerpt': '阻燃功能材料'}
    directory = {'url': 'https://tju.edu.cn/new', 'title': '导师及方向一览', 'excerpt': '化工学院 生物催化'}
    queries = []
    async def search(self, query):
        queries.append(query)
        return [directory] if '导师名单' in query else [generic]
    async def read(rows, *args):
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
