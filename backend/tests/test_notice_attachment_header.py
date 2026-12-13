"""Offline, synthetic VSB wrappers; no attachment is requested or retained."""
from datetime import date
import json
from urllib.parse import urlsplit

import pytest

from baoyan.modules.official_notices import following, official_header, official_only, reader, service, title_alerts
from test_notice_quota import host

DAY = '2026-09-01'
XMU = 'energy.xmu.edu.cn'
CSU = 'mse.csu.edu.cn'


def wrapper(site):
    school, department = official_header.TEMPLATES[site]
    issuer = school + department
    suffix = issuer if site == XMU else department + '门户网站'
    title = (issuer if site == XMU else '材料学院') + '2027年研究生招生安排通知'
    path = '/__local/1/AB/CD/' + 'A'*27 + '_12345678_12345'
    images = '' if site == XMU else f'"{path}.jpg"'
    attachment = ('/virtual_attach_file.vsb?afc=synthetic&oid=1&tid=88&nid=123&e=.pdf'
                  if site == XMU else path+'.pdf')
    viewer = (f'<div class="v_news_content"><p><script>var vsb_pdf_image_data = [{images}];'
              f'showVsbpdfIframe("{attachment}","100%","600","{int(bool(images))}","border",vsb_pdf_image_data);'
              '</script></p></div>')
    doc = f'<title>{title}-{suffix}</title>'
    if site == XMU:
        article = (f'<div><div class="tit"><h3>{title}</h3><span>日期：{DAY}</span></div>'
                   f'<div class="txt">{viewer}</div></div>')
    else:
        doc += f'<meta name="description" content="{issuer}新闻详情"><meta name="description" content="{title}">'
        article = (f'<article class="news-article"><h2>{title}</h2><p class="article-meta">'
                   f'发布时间：{DAY} 浏览次数：<script>_showDynClicks("wbnews", 0, 123)</script></p>'
                   f'<div class="article-body">{viewer}</div></article>')
    return title, f'<html><head>{doc}</head><body>{article}</body></html>'


@pytest.mark.parametrize('site', [XMU, CSU])
@pytest.mark.parametrize('fault', ['foreign', 'conflict', 'date', 'suffix', 'hidden', 'challenge',
                                   'missing', 'extra', 'partial', 'comment', 'invalid', 'redirect', 'login'])
def test_attachment_header_closed_templates_only(site, fault):
    title, html = wrapper(site)
    url = f'https://{site}/info/88/123.htm'
    changes = {
        'foreign': ('showVsbpdfIframe("/', 'showVsbpdfIframe("https://other.edu.cn/'),
        'conflict': ('>'+title+'<', '>另一个标题<'),
        'date': (DAY, '2026-02-30'),
        'suffix': ('</title>', '其他网站</title>'),
        'hidden': ('<body>', '<body hidden>'),
        'challenge': ('</body>', '请完成安全验证</body>'),
        'missing': ('showVsbpdfIframe', 'absent'),
        'extra': ('</body>', '<div class="v_news_content"></div></body>'),
        'partial': ('class="v_news_content">', 'class="v_news_content">正文正在更新'),
        'comment': ('showVsbpdfIframe', '//showVsbpdfIframe'),
        'invalid': ('nid=123', 'nid=124') if site == XMU else ('123)</script>', '124)</script>'),
        'redirect': ('</head>', '<meta http-equiv="refresh" content="0;url=/"></head>'),
        'login': ('</body>', '<input type="password"></body>'),
    }
    invalid = html.replace(*changes[fault])
    assert invalid != html
    with pytest.raises(service.WebError):
        official_header.read(url, invalid.encode())


@pytest.mark.parametrize('site', [XMU, CSU])
def test_rejected_header_recovered_and_delivered_exactly_once_without_body(site, host, monkeypatch):
    school, unit = official_header.TEMPLATES[site]
    target = following.FollowTarget(school=school, department=unit)
    root = f'https://{site}/info/88/'
    detail = root+'123.htm'
    title, original = wrapper(site)
    current = original
    columns = official_only.available(target.model_dump())
    assert columns and all(urlsplit(url).hostname == site for url in columns)
    items = [(root+'100.htm', title+'往期', '2026-08-31'), (root+'101.htm', title+'之前', '2026-08-30')]

    def download(url, domains, *, check_redirect):
        host.reads.append(url)
        if url == detail:
            return url, 'text/html', current.encode()
        assert url in columns
        entries = items if url == columns[-1] else items[:2]
        links = ''.join(f'<li><a href="{href}">{label}</a>{day}</li>' for href,label,day in entries)
        html = f'<title>招生通知</title><h1>{school}{unit}</h1><ul>{links}</ul>'
        return url, 'text/html', html.encode()

    monkeypatch.setattr(reader, 'download', download)
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    monkeypatch.delenv('MODEL_API_KEY', raising=False)
    state = following.read(host.store, 'one')
    following.save(host.store, 'one', following.FollowWrite(
        expected_revision=state['revision'], targets=[target], entry_year=2027,
        periodic=True, official_only=True, schedule=following.NoticeSchedule(interval_minutes=10)))
    assert host.tick(engine=service.run)['status'] == 'succeeded' and not host.daily()
    items.append((detail, title, DAY))
    current = original.replace(DAY, '2026-08-31')
    assert host.tick(engine=service.run)['status'] == 'partial' and not host.daily()
    current = original
    job = host.tick(engine=service.run)
    assert job['status'] == 'succeeded' and not job['notice_ids']
    assert not job['usage']['model_requests'] and not job['usage']['search_requests']
    assert all(term not in json.dumps(job) for term in ('/__local/', 'virtual_attach_file', 'vsb_pdf', '.pdf'))
    source = job['_state']['sources'][detail]
    assert not source['text'] and source['text_truncated']
    assert not title_alerts._confirmed_detail(source, detail, title, date.fromisoformat(DAY), school+unit)
    for override in ({'official_only': False}, {'department': '其他学院'}):
        assert not official_header.matches(job['_follow'] | override, source, detail, (title, date.fromisoformat(DAY)))
    assert not host.store.notice('one', None, url=detail) and not following.feed(host.store, 'one').total
    assert host.tick(engine=service.run)['status'] == 'succeeded'
    assert [i.url for i in host.daily() if '官网标题' in i.source] == [detail]
    assert not host.daily('two') and host.reads.count(detail) == 2
    assert set(host.reads) == set(columns) | {detail}



@pytest.mark.parametrize('mime,content', [
    ('text/html', b'%PDF-1.5'),
    ('text/html; name=test.pdf', b'not a PDF'),
    ('application/pdf', b'not a PDF'),
])
def test_title_reader_never_invokes_body_or_pdf_parser_for_mislabeled_attachment(monkeypatch, mime, content):
    import asyncio

    monkeypatch.setattr(reader, 'download', lambda url, *_, **kw: (url, mime, content))
    monkeypatch.setattr(reader, 'direct_read', lambda *_, **kw: pytest.fail('unexpected body reader'))
    with pytest.raises(service.WebError):
        asyncio.run(official_only.Direct().read(f'https://{XMU}/info/88/123.htm'))
