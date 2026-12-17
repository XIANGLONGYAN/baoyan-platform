"""No network: CMS PDF discovery, safe origins, direct-job diagnosis and targets."""
import asyncio
import hashlib
import io
from types import SimpleNamespace
from uuid import uuid4
import pytest
from baoyan.web_sources import WebError, NativeSettings
from baoyan.modules.official_notices import reader, service
from baoyan.modules.official_notices.schemas import Criteria, Start
from test_official_notices import setup, Web, model, source


@pytest.mark.parametrize('markup', [
    '<br />', '<img src="seal.png" />', '<hr />',
    '<br /><img src="seal.png" /><input type="hidden" />',
    '<span />', '<br></br><img src="seal.png"></img>',
])
def test_self_closing_tags_preserve_later_notice_paragraphs(monkeypatch, markup):
    opening = '合成大学2027年推荐免试研究生招生通知。申请条件与报名材料请认真阅读，所有申请人须核对学院正式要求。请在报名系统填写完整信息并按要求准备所有证明材料。'
    deadline = '报名截止时间：2026年9月13日17时，请在截止前完成材料提交。'
    html = ('<html><head><title>合成招生通知</title></head><body>'
            '<nav>不属于正文的导航</nav><div class="wp_articlecontent">'
            f'<p>{opening}{markup}申请材料如下。</p>'
            '<p>请提交成绩单及研究计划。</p>'
            f'<p>{deadline}</p></div><footer>不属于正文的页脚</footer></body></html>')
    monkeypatch.setattr(reader, 'download', lambda url, domains: (url, 'text/html', html.encode('utf-8')))

    page = reader.direct_read('https://synthetic.edu.cn/notice', service.DOMAINS)

    assert opening in page['text']
    assert '请提交成绩单及研究计划。' in page['text']
    assert deadline in page['text']
    assert '不属于正文的导航' not in page['text']
    assert '不属于正文的页脚' not in page['text']
    assert page['text_truncated'] is False


def test_embedded_pdf_is_read_instead_of_cms_menus(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas
    buffer=io.BytesIO();pdf=Canvas(buffer)
    pdf.drawString(40,780,'Synthetic University 2027 admission notice. Interview: September 18. Apply before September 13.');pdf.save()
    html=b'''<html><title>School 2027 notice</title><body><nav>WRONG MENU</nav><p>Publish date: 2026-09-07</p><div class="wp_articlecontent"><p><div pdfsrc="/attachment.pdf"></div></p></div><footer>WRONG FOOTER</footer></body></html>'''
    calls=[]
    def download(url,domains):
        calls.append(url)
        return url,('application/pdf' if url.endswith('.pdf') else 'text/html'),(buffer.getvalue() if url.endswith('.pdf') else html)
    monkeypatch.setattr(reader,'download',download)
    page=reader.direct_read('https://college.example.edu.cn/notice',service.DOMAINS)
    assert 'Synthetic University 2027 admission notice' in page['text']
    assert 'WRONG MENU' not in page['text'] and 'WRONG FOOTER' not in page['text']
    assert 'https://college.example.edu.cn/attachment.pdf' in page['text']
    assert len(calls)==2 and page['url'].endswith('/notice')


def test_vsb_article_reads_same_site_pdf_and_ignores_signature_rotation(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas
    buffer = io.BytesIO()
    pdf = Canvas(buffer)
    pdf.drawString(40, 780, 'Synthetic doctoral admission plan. Graduate school applications close on September 13.')
    pdf.save()
    calls = []
    url = 'https://college.example.edu.cn/info/1014/123.htm'

    def download(child, domains):
        calls.append(child)
        return child, 'application/pdf', buffer.getvalue()

    def read(link):
        html = f'''<title>博士招生</title><nav>WRONG MENU</nav>
            <div class="tit"><h3>博士招生</h3><span>日期： 2026-11-23</span></div>
            <div class="v_news_content"><p><script>try{{showVsbpdfIframe("{link}","100%","600");}}catch(e){{}}</script></p></div>'''
        return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html.encode()))

    monkeypatch.setattr(reader, 'download', download)
    a, b = [read(f'/virtual_attach_file.vsb?afc={key}&nid=123&e=.pdf') for key in ('first', 'second')]
    assert len(calls) == 2 and all(child.startswith('https://college.example.edu.cn/') for child in calls)
    assert 'September 13' in a['text'] and '2026-11-23' in a['text']
    assert 'afc=' not in a['text'] and 'WRONG MENU' not in a['text']
    assert a['sha256'] == b['sha256'] and a['url'] == url
    assert a['_content_fingerprint'] == b['_content_fingerprint']
    for unsafe in ('//external.org/virtual_attach_file.vsb?e=.pdf', '/other?e=.pdf', '/virtual_attach_file.vsb?e=.exe',
                   '/__local/../secret.pdf', '/__local/a/b.pdf?other', '//external.org/__local/a/b.pdf'):
        with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
            read(unsafe)
    assert len(calls) == 2
    local = '/__local/2/C8/CA/A421568FF51CA51C86E75733A69_D48B73B4_34170.pdf'
    assert 'September 13' in read(local)['text']
    assert calls[2:] == ['https://college.example.edu.cn' + local]
    monkeypatch.setattr(reader, 'download', lambda child, domains: (child, 'text/html', b'challenge ' * 50))
    with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
        read(local)
    with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
        read('/virtual_attach_file.vsb?afc=aa&e=.pdf')


def test_campus_only_interstitial_is_not_a_notice(monkeypatch):
    url = 'https://mse.zju.edu.cn/2025/0523/c50959a3054380/page.htm'
    message = '提示：您当前 ip 并非校内地址，请使用校园网。' + '学校网络服务中心。' * 6
    html = f'<title>提示信息</title><div class id>{message}</div>'.encode()
    monkeypatch.setattr(reader, 'download', lambda *_: (url, 'text/html', html))
    monkeypatch.setattr(reader.NativeWeb, 'read', lambda *_: pytest.fail('restricted page must not fall through'))
    with pytest.raises(WebError, match='OFFICIAL_ACCESS_RESTRICTED'):
        asyncio.run(reader.NoticeWeb(NativeSettings('synthetic', 'synthetic')).read(url))
    help_page = f'<title>校园网使用说明</title><article>出现以下提示时如何处理？{message}</article>'.encode()
    assert message in reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', help_page))['text']


def test_sjtu_notice_hashes_full_body_and_date_without_portal_chrome():
    url = 'https://me.sjtu.edu.cn/YanJS/mainnotice/7717.html'
    title = '机械与动力工程学院研究生招生通知'

    def read(chrome, deadline='材料提交截止：2026年12月14日。'):
        html = (f'<html><title>{title}</title><body><header>上海交通大学 {chrome}</header>'
                f'<div class="ssj">发布时间：2026-11-18</div><div class="snr">'
                f'<p>{"申请人根据本通知提交招生材料。" * 2000}</p><p>{deadline}</p></div>'
                f'<footer>{chrome}</footer></body></html>').encode('utf-8')
        return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))

    first = read('菜单甲')
    second = read('菜单乙')
    assert first['sha256'] == second['sha256']
    assert first['text'] == second['text'] and '菜单甲' not in first['text']
    assert '发布时间：2026-11-18' in first['text'] and title in first['text']
    changed = read('菜单乙', deadline='材料提交截止：2026年12月15日。')
    assert changed['text'] == first['text'] and changed['text_truncated']
    assert changed['sha256'] != first['sha256']
    assert first['_content_fingerprint'] == second['_content_fingerprint']
    assert changed['_content_fingerprint'] != first['_content_fingerprint']


def test_source_fingerprint_distinguishes_file_replacement_from_parser_upgrade(monkeypatch):
    url = 'https://college.example.edu.cn/article/3768'
    file = b'%PDF-1.7\nsample document version 1\n%%EOF\n'
    extraction = 'Initial extraction. ' * 100
    page = SimpleNamespace(extract_text=lambda: extraction)
    monkeypatch.setattr('pypdf.PdfReader', lambda stream: SimpleNamespace(pages=[page]))
    monkeypatch.setattr(reader, 'download', lambda child, domains: (child, 'application/pdf', file))

    def read(*, count=15, path='/list.pdf', date='2026-12-11', deadline='12月20日'):
        html = (f'<title>推免复试通知</title><div>发布时间：{date}</div><article>'
                f'<p>浏览次数：{count} 次</p><p>提交截止：{deadline}</p>'
                f'<a href="{path}">名单</a></article>').encode()
        return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))

    original = read()
    fingerprint = original['_content_fingerprint']
    pdf = reader.direct_read(url + '/list.pdf', service.DOMAINS)
    assert pdf['_content_fingerprint'] == hashlib.sha256(file).hexdigest()
    extraction += 'Additional page text. ' * 1000
    more = read()
    assert more['text_truncated'] and more['sha256'] != original['sha256']
    assert more['_content_fingerprint'] == fingerprint
    assert read(count=998)['_content_fingerprint'] == fingerprint
    assert read(date='2026-12-12')['_content_fingerprint'] != fingerprint
    assert read(deadline='12月21日')['_content_fingerprint'] != fingerprint
    assert read(path='/corrected.pdf')['_content_fingerprint'] != fingerprint
    file = file.replace(b'version 1', b'version 2')
    replaced = read()
    assert replaced['sha256'] == more['sha256']
    assert replaced['_content_fingerprint'] != fingerprint
    file = file.split(b'%%EOF')[0]
    assert '_content_fingerprint' not in read()


@pytest.mark.parametrize('links', [
    ['/failed.pdf'], ['https://untrusted.example/list.pdf'], ['/interstitial.pdf'],
    ['/a.pdf', '/b.pdf', '/c.pdf'],
])
def test_notice_fingerprint_requires_all_attachments(monkeypatch, links):
    def download(url, domains):
        if url.endswith('failed.pdf'):
            raise WebError('OFFICIAL_CONNECTION_FAILED')
        if url.endswith('interstitial.pdf'):
            return url, 'text/html', b'<article>' + b'Login required. ' * 10 + b'</article>'
        return url, 'application/pdf', b'%PDF-1.7\nsample\n%%EOF'

    page = SimpleNamespace(extract_text=lambda: 'Interview list. ' * 10)
    monkeypatch.setattr('pypdf.PdfReader', lambda stream: SimpleNamespace(pages=[page]))
    monkeypatch.setattr(reader, 'download', download)
    url = 'https://college.example.edu.cn/notice'
    markup = ''.join(f'<a href="{link}">附件</a>' for link in links)
    html = ('<article>' + '研究生招生通知。' * 10 + markup + '</article>').encode()
    result = reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))
    assert '_content_fingerprint' not in result


@pytest.mark.parametrize('headers', [
    {'Content-Length': '1000'}, {'Content-Range': 'bytes 0-5/1000'},
])
def test_notice_download_rejects_short_http_bodies(monkeypatch, headers):
    response = SimpleNamespace(status=200, getheader=headers.get, read=lambda limit: b'prefix')
    connection = SimpleNamespace(request=lambda *a, **kw: None, getresponse=lambda: response, close=lambda: None)
    monkeypatch.setattr(reader, 'public_addresses', lambda *a: [])
    monkeypatch.setattr(reader, 'connect_public_origin', lambda *a: None)
    monkeypatch.setattr(reader.http.client, 'HTTPConnection', lambda *a, **kw: connection)
    with pytest.raises(WebError, match='OFFICIAL_CONNECTION_FAILED'):
        reader.download('https://college.example.edu.cn/list.pdf', service.DOMAINS)


def test_chinese_attachment_target_keeps_escaped_parameters_and_public_url(monkeypatch):
    targets = []
    response = SimpleNamespace(status=200, getheader={'Content-Type': 'application/pdf'}.get, read=lambda _: b'pdf')
    connection = SimpleNamespace(request=lambda method, target, **kw: targets.append(target.encode('ascii')),
                                 getresponse=lambda: response, close=lambda: None)
    monkeypatch.setattr(reader, 'public_addresses', lambda *a: [])
    monkeypatch.setattr(reader, 'connect_public_origin', lambda *a: None)
    monkeypatch.setattr(reader.http.client, 'HTTPConnection', lambda *a, **kw: connection)
    url = 'https://college.example.edu.cn/表 1%20a.pdf?key=a%2Fb+c&name=表'
    assert reader.download(url, service.DOMAINS) == (url, 'application/pdf', b'pdf')
    assert targets == [b'/%E8%A1%A8%201%20a.pdf?key=a%2Fb+c&name=%E8%A1%A8']
    with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
        reader.download('https://college.example.edu.cn/\ud800', service.DOMAINS)
    assert len(targets) == 1


def test_sparse_notice_attachment_keeps_final_page_and_revision(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas

    url = 'https://college.example.edu.cn/article/3768'
    html = b'<article>Interview notice<a href="/list.pdf">Interview list</a></article>'

    def read(tail):
        buffer = io.BytesIO()
        pdf = Canvas(buffer)
        for number in range(1, 17):
            for line in range(10):
                pdf.drawString(40, 780 - line * 20, f'Page {number} row {line} ' + 'data ' * 11)
            if number == 16:
                pdf.drawString(40, 540, tail)
            pdf.showPage()
        pdf.save()
        monkeypatch.setattr(reader, 'download', lambda link, domains: (link, 'application/pdf', buffer.getvalue()))
        return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))

    result = read('Final deadline 2026-12-15')
    assert 'Final deadline 2026-12-15' in result['text']
    assert result['text_truncated'] is False
    with monkeypatch.context() as old_reader:
        old_reader.setattr(reader, 'MAX_TEXT_CHARS', 8000)
        shorter = reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))
    assert shorter['text_truncated'] and shorter['sha256'] != result['sha256']
    assert shorter['_content_fingerprint'] == result['_content_fingerprint']
    revision = read('Final deadline 2026-12-16')
    assert result['sha256'] != revision['sha256']
    assert result['_content_fingerprint'] != revision['_content_fingerprint']


@pytest.mark.parametrize(('lengths', 'truncated', 'reads'), [
    ([18000], False, 1),
    ([17998, 1], False, 2),  # including the page separator
    ([17999, 1], True, 2),
    ([18000, 500], True, 1),
    ([1000] * 30, True, 18),
])
def test_notice_pdf_budget_and_nested_truncation(monkeypatch, lengths, truncated, reads):
    calls = []

    def extract(size):
        calls.append(size)
        return 'x' * size

    pages = [SimpleNamespace(extract_text=lambda n=n: extract(n)) for n in lengths]
    monkeypatch.setattr('pypdf.PdfReader', lambda stream: SimpleNamespace(pages=pages))
    monkeypatch.setattr(reader, 'download', lambda link, domains: (link, 'application/pdf', b'%PDF'))
    url = 'https://college.example.edu.cn/'
    result = reader.direct_read(url + 'list.pdf', service.DOMAINS)
    assert result['text_truncated'] is truncated
    assert calls == lengths[:reads]
    assert len(result['text'].partition('\n')[2]) == 18000
    html = b'<article>Interview notice<a href="/list.pdf">Interview list</a></article>'
    parent = reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html))
    assert parent['text_truncated'] is True


def test_notice_pdf_rejects_over_page_limit_before_extraction(monkeypatch):
    monkeypatch.setattr('pypdf.PdfReader', lambda stream: SimpleNamespace(pages=[None] * 81))
    url = 'https://college.example.edu.cn/list.pdf'
    with pytest.raises(WebError) as exc:
        reader.direct_read(url, service.DOMAINS, downloaded=(url, 'application/pdf', b'%PDF'))
    assert exc.value.code == 'OFFICIAL_PAGE_TOO_LARGE'
    monkeypatch.setattr(reader, 'download', lambda link, domains: (link, 'application/pdf', b'%PDF'))
    article = 'https://college.example.edu.cn/notice'
    html = b'<article>Interview schedule and instructions for admission to the graduate program. <a href="/list.pdf">Interview list</a></article>'
    result = reader.direct_read(article, service.DOMAINS, downloaded=(article, 'text/html', html))
    assert result['text_truncated'] is True
    assert 'OFFICIAL_PAGE_TOO_LARGE' in result['_discovery']['warnings']


def test_pdfjs_viewer_unwraps_file_parameter(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas
    buffer=io.BytesIO();pdf=Canvas(buffer)
    pdf.drawString(40,780,'Synthetic University 2027 recommendation admission notice with enough text.');pdf.save()
    calls=[]
    def download(url,domains):
        calls.append(url)
        if url.endswith('.pdf'): return url,'application/pdf',buffer.getvalue()
        return url,'text/html',b'<html><title>PDF.js viewer</title><body>viewer</body></html>'
    monkeypatch.setattr(reader,'download',download)
    page=reader.direct_read('https://college.example.edu.cn/_js/web/viewer.html?file=%2Ffiles%2Fnotice.pdf',service.DOMAINS)
    assert calls==['https://college.example.edu.cn/files/notice.pdf']
    assert 'recommendation admission notice' in page['text']


def test_discovery_follows_home_section_and_historical_breadcrumb():
    from baoyan.modules.official_notices.discovery import inspect_html, ranked_links
    home=inspect_html('https://ipe.edu.cn/', '<title>过程所</title><a href="/zsxx/">招生信息</a><a href="/zsxx/2025/t2025_1.html">2025预推免招生通知</a>')
    assert home['kind']=='home'
    assert any(x['url']=='https://ipe.edu.cn/zsxx/' and x['role']=='section' for x in ranked_links(home))
    detail=inspect_html('https://ipe.edu.cn/zsxx/2025/t2025_1.html', '<title>招生通知</title><div>您现在的位置：<a href="/">首页</a>&gt;<a href="/zsxx/">招生信息</a></div>')
    assert detail['kind']=='detail'
    assert any(x['url']=='https://ipe.edu.cn/zsxx/' and x['role']=='breadcrumb' for x in detail['links'])


def test_official_hosts_and_redirects_cannot_read_private_addresses(monkeypatch):
    monkeypatch.setattr(reader.socket,'getaddrinfo',lambda *a,**kw:[(2,1,6,'',('127.0.0.1',443))])
    with pytest.raises(WebError) as exc:reader.download('https://x.edu.cn/test',service.DOMAINS)
    assert exc.value.code=='OFFICIAL_ADDRESS_BLOCKED'
    for url in ('http://127.0.0.1/','https://school.edu.cn.evil.com/','https://user:secret@x.edu.cn/','file:///etc/passwd'):
        with pytest.raises(ValueError):Criteria(entry_year=2027,source_urls=[url])
    assert Criteria(entry_year=2027,source_urls=['https://x.edu.cn/a#x']).source_urls==['https://x.edu.cn/a']


def test_scanned_pdf_and_legacy_chinese_encoding_have_clear_behavior(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas
    buffer=io.BytesIO();canvas=Canvas(buffer);canvas.showPage();canvas.save()
    monkeypatch.setattr(reader,'download',lambda url,domains:(url,'application/pdf',buffer.getvalue()))
    with pytest.raises(WebError) as exc:reader.direct_read('https://x.edu.cn/a.pdf',service.DOMAINS)
    assert exc.value.code=='OFFICIAL_SCANNED_PDF'
    text='合成大学研究生推免通知，申请时间与资格请阅读原文。'*5
    body=('<html><meta charset="gb2312"><title>招生通知</title><article>'+text+'</article></html>').encode('gb2312')
    monkeypatch.setattr(reader,'download',lambda url,domains:(url,'text/html',body))
    page=reader.direct_read('https://x.edu.cn/a',service.DOMAINS)
    assert text in page['text'] and page['title']=='招生通知'


def test_redirect_cannot_escape_official_origin_allowlist(monkeypatch):
    connections=[]
    class Connection:
        def __init__(self,*args,**kwargs): connections.append(args)
        def request(self,*args,**kwargs):pass
        def getresponse(self):
            return SimpleNamespace(status=302,getheader=lambda name:'http://127.0.0.1/private')
        def close(self):pass
    monkeypatch.setattr(reader,'public_addresses',lambda *a:['93.184.216.34'])
    monkeypatch.setattr(reader.socket,'create_connection',lambda *a,**kw:object())
    monkeypatch.setattr(reader.http.client,'HTTPConnection',Connection)
    with pytest.raises(WebError) as exc:reader.download('http://synthetic.edu.cn/test',service.DOMAINS)
    assert exc.value.code=='OFFICIAL_REDIRECT_BLOCKED' and len(connections)==1


def test_native_fallback_only_after_safe_direct_read_failure(monkeypatch):
    calls=[]
    def unavailable(*a,**kw):raise WebError('OFFICIAL_CONNECTION_FAILED')
    async def fallback(self,url):calls.append(url);return source()
    monkeypatch.setattr(reader,'direct_read',unavailable)
    monkeypatch.setattr(reader.NativeWeb,'read',fallback)
    web=reader.NoticeWeb(NativeSettings('synthetic','synthetic'))
    assert asyncio.run(web.read('https://x.edu.cn/a'))['text']==source()['text']
    def blocked(*a,**kw):raise WebError('OFFICIAL_ADDRESS_BLOCKED')
    monkeypatch.setattr(reader,'direct_read',blocked)
    with pytest.raises(WebError):asyncio.run(web.read('https://x.edu.cn/a'))
    assert len(calls)==1


def test_direct_url_skips_search_and_failures_keep_url_diagnosis(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    store,job,payload=setup(tmp_path)
    criteria=Criteria(entry_year=2027,source_urls=['https://synthetic.edu.cn/notice'],max_searches=1,max_pages=2)
    job,_=store.create('two',Start(request_id=uuid4(),criteria=criteria))
    web=Web()
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=web,model=model))
    assert store.get(job['id'])['status']=='succeeded' and web.calls==['read']
    failed,_=store.create('three',Start(request_id=uuid4(),criteria=criteria))
    class Failed(Web):
        async def read(self,url):raise WebError('OFFICIAL_ACCESS_RESTRICTED')
    service.execute(failed['id'],store,engine=lambda j,s:service.run(j,s,web=Failed(),model=model))
    result=store.get(failed['id'])
    assert result['status']=='partial' and result['trace'][0]['step']=='read_failed'
    assert result['trace'][0]['url']==criteria.source_urls[0]
    assert 'OFFICIAL_ACCESS_RESTRICTED' in result['warnings']


def test_target_school_mismatch_is_not_saved_and_all_domains_are_searchable(tmp_path,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    criteria=Criteria(entry_year=2027,schools=['另一大学'],max_searches=1,max_pages=1)
    store,_,_=setup(tmp_path)
    job,_=store.create('two',Start(request_id=uuid4(),criteria=criteria))
    service.execute(job['id'],store,engine=lambda j,s:service.run(j,s,web=Web(),model=model))
    result=store.get(job['id'])
    assert not result['notice_ids'] and 'TARGET_SCHOOL_MISMATCH' in result['warnings']
    assert all('site:edu.cn' not in query for query in service.queries(criteria.model_dump()))

@pytest.mark.parametrize('invalid_certificate', [False, True])
def test_pinned_tls_failure_and_alternate_family(monkeypatch, invalid_certificate):
    from unittest.mock import Mock, call

    addresses = ['93.184.216.34', '93.184.216.35', '2606:4700:4700::1111']
    first, second, secure = Mock(), Mock(), Mock()
    connect = Mock(side_effect=[first, second])
    monkeypatch.setattr(reader.socket, 'create_connection', connect)
    context = Mock()
    error = reader.ssl.SSLCertVerificationError() if invalid_certificate else TimeoutError()
    context.wrap_socket.side_effect = [error, secure]
    monkeypatch.setattr(reader.ssl, 'create_default_context', lambda: context)
    if invalid_certificate:
        with pytest.raises(reader.ssl.SSLCertVerificationError):
            reader.connect_public_origin(addresses, 443, 'synthetic.edu.cn', True)
        assert connect.call_count == 1
    else:
        result = reader.connect_public_origin(addresses, 443, 'synthetic.edu.cn', True)
        assert result is secure
        assert [c.args[0] for c in connect.call_args_list] == [
            (addresses[0], 443), (addresses[2], 443)]
        assert context.wrap_socket.call_args_list == [
            call(first, server_hostname='synthetic.edu.cn'), call(second, server_hostname='synthetic.edu.cn')]
    first.close.assert_called_once()
