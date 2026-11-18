"""No network: CMS PDF discovery, safe origins, direct-job diagnosis and targets."""
import asyncio
import io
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
            from types import SimpleNamespace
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
