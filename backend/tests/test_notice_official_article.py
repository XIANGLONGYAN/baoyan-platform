"""Synthetic headers only, independent of the current admission year and real notices."""
from datetime import date
import json
from urllib.parse import urlsplit

import pytest

from baoyan.modules.official_notices import following, official_article, official_header, official_only, reader, service, title_alerts
from test_notice_quota import host


SITES = ('materials', 'word', 'computer', 'mechanical')
DAY = date(2026, 9, 1)
TEXT = '测试用公开报名材料及递交时间。' * 10


def sample(kind):
    counter = '<script>_showDynClicks("wbnews", 987, 123)</script>'
    label = '2027年博士研究生招生简章及报名材料通知'
    if kind == 'mechanical':
        url = 'https://me.sjtu.edu.cn/YanJS/mainnotice/123.html'
        title = '【博士招生】机械与动力工程学院' + label
        head = '<meta name="description" content="机械与动力工程学院研究生教学网">'
        suffix = '-通知公告-考生与访客-研究生教学网'
        html = (f'<div class="d2"><div class="ab_bt"></div><div class="sbt">{title}</div>'
                f'<div class="ssj">发布时间：{DAY}</div><div class="snr"><p>{TEXT}</p></div></div>')
    elif kind == 'computer':
        url = 'https://cse.csu.edu.cn/info/88/123.htm'
        title = '中南大学计算机学院' + label
        head, suffix = '', '-中南大学计算机学院'
        html = (f'<div class="details details-style"><form><h1>{title}</h1><div class="details-time">'
                f'<span>来源：</span><span>点击：{counter}</span><span>时间：2026年09月01日08:21</span></div>'
                f'<div id="vsb_content"><div class="v_news_content"><p>{TEXT}</p></div></div></form></div>')
    else:
        url = 'https://mse.csu.edu.cn/info/88/123.htm'
        title = '材料科学与工程学院' + label
        head = '<meta name="description" content="中南大学材料科学与工程学院新闻详情">'
        suffix = '-材料科学与工程学院门户网站'
        file = ('<div class="article-attachments"><ul><li><a href="/system/_content/download.jsp?'
                f'urltype=news.DownloadAttachUrl&owner=21&wbfileid=123">{title}.doc</a></li></ul></div>')
        html = (f'<article class="news-article"><h2>{title}</h2><p class="article-meta">发布时间：{DAY}'
                f' 浏览次数：{counter}</p><div class="article-body"><div class="v_news_content">'
                f'<p>{title if kind == "word" else TEXT}</p></div></div>{file if kind == "word" else ""}</article>')
    return url, title, f'<html><head>{head}<title>{title}{suffix}</title></head><body>{html}</body></html>'


@pytest.mark.parametrize('kind', SITES)
@pytest.mark.parametrize('failure', ['wrong_title', 'wrong_suffix', 'hidden', 'empty', 'bad_date', 'challenge', 'redirect', 'blocked_frame'])
def test_untrusted_article_never_proves_a_header(kind, failure):
    url, title, raw = sample(kind)
    change = {
        'wrong_title': ('>'+title+'<', '>其他<'),
        'wrong_suffix': ('</title>', '其它栏目</title>'),
        'hidden': ('<body>', '<body hidden>'),
        'empty': (TEXT, '') if kind != 'word' else ('.doc<', '.docx<'),
        'bad_date': ('2026年09月01日', '2026年02月31日') if kind == 'computer' else (str(DAY), '2026-02-31'),
        'challenge': ('</body>', '请登录后继续</body>'),
        'redirect': ('</head>', '<meta http-equiv="refresh" content="0;url=/"></head>'),
        'blocked_frame': ('</body>', '<iframe src="/blocked"></iframe></body>'),
    }[failure]
    bad = raw.replace(*change)
    assert bad != raw
    with pytest.raises(service.WebError):
        source = reader.direct_read(url, ('edu.cn',), attachments=False, downloaded=(url, 'text/html', bad.encode()))
        official_article.read(source, bad.encode())


@pytest.mark.parametrize('kind,change', [
    ('computer', ('<p>', '<p hidden>')),
    ('materials', ('<p>', '<p style="display:none">')),
    ('mechanical', ('<p>', '<p aria-hidden="true">')),
    ('computer', ('<p>', '<iframe id="intextframe2" src="about:blank"></iframe><p>')),
    ('word', ('/system/_content/', 'https://other.edu.cn/system/_content/')),
    ('word', ('</a>', '其他.doc</a>')),
    ('materials', ('中南大学材料科学与工程学院新闻详情', '中南大学其他学院新闻详情')),
    ('materials', ('987, 123)', '987, 124)')),
    ('computer', ('987, 123)', '987, 124)')),
    ('computer', ('08:21', '26:61')),
    ('mechanical', ('学院研究生教学网', '学院网站')),
])
def test_source_metadata_must_match(kind, change):
    url, _, raw = sample(kind)
    bad = raw.replace(*change)
    assert bad != raw
    with pytest.raises(service.WebError):
        source = reader.direct_read(url, ('edu.cn',), attachments=False, downloaded=(url, 'text/html', bad.encode()))
        official_article.read(source, bad.encode())


@pytest.mark.parametrize('kind', SITES)
def test_registered_header_only_after_recovery(kind, host, monkeypatch):
    detail, label, original = sample(kind)
    school, unit = official_header.ARTICLE_UNITS[urlsplit(detail).netloc]
    target = following.FollowTarget(school=school, department=unit)
    columns = official_only.available(target.model_dump())
    items = [(detail.replace('123.', '124.'), label+'往期', '2026-08-30'),
             (detail.replace('123.', '125.'), label+'之前', '2026-08-31')]
    page = original.replace('2026-09-01', '2026-08-30').replace('2026年09月01日', '2026年08月30日')

    def fetch(url, domains, *, check_redirect):
        host.reads.append(url)
        if url == detail:
            return url, 'text/html', page.encode()
        assert url in columns
        rows = items if url == columns[0] else items[:2]
        entries = ''.join(f'<li><a href="{href}">{title}</a>{day}</li>' for href, title, day in rows)
        return url, 'text/html', f'<title>招生通知</title><h1>{school}{unit}</h1><ul>{entries}</ul>'.encode()

    monkeypatch.setattr(reader, 'download', fetch)
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.delenv('MODEL_API_KEY', raising=False)
    state = following.read(host.store, 'one')
    following.save(host.store, 'one', following.FollowWrite(
        expected_revision=state['revision'], targets=[target], entry_year=2027, periodic=True,
        official_only=True, schedule=following.NoticeSchedule(interval_minutes=10)))
    assert host.tick(engine=service.run)['status'] == 'succeeded' and not host.daily()
    items.append((detail, label, DAY))
    assert host.tick(engine=service.run)['status'] == 'partial' and not host.daily()
    page = original
    job = host.tick(engine=service.run)
    assert job['status'] == 'succeeded' and not job['notice_ids']
    assert not job['usage']['model_requests'] and not job['usage']['search_requests']
    source = job['_state']['sources'][detail]
    assert not source['text'] and source['text_truncated']
    assert TEXT not in json.dumps(job, ensure_ascii=False) and 'download.jsp' not in json.dumps(job)
    assert not title_alerts._confirmed_detail(source, detail, label, DAY, school+unit)
    assert not official_header.matches(job['_follow'] | {'department': '其他学院'}, source, detail, (label, DAY))
    assert not official_header.matches(job['_follow'] | {'official_only': False}, source, detail, (label, DAY))
    assert not host.store.notice('one', None, url=detail) and not following.feed(host.store, 'one').total
    assert host.tick(engine=service.run)['status'] == 'succeeded'
    assert [i.url for i in host.daily() if '官网标题' in i.source] == [detail]
    assert not host.daily('two') and host.reads.count(detail) == 2 and set(host.reads) == set(columns) | {detail}
