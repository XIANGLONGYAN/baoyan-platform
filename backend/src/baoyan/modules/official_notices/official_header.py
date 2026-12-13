"""Strict title-only evidence for two VSB templates. Never read the embedded file."""
from datetime import date
import hashlib
import re
from urllib.parse import urlsplit

from baoyan.web_sources import WebError, now
from .discovery import Node, Tree, clean
from .reader import VSB_PDF

# Template restrictions only. The follow registry still controls access.
TEMPLATES = {
    'energy.xmu.edu.cn': ('厦门大学', '能源学院'),
    'mse.csu.edu.cn': ('中南大学', '材料科学与工程学院'),
}
ARTICLE_UNITS = {
    'mse.csu.edu.cn': TEMPLATES['mse.csu.edu.cn'],
    'cse.csu.edu.cn': ('中南大学', '计算机学院'),
    'me.sjtu.edu.cn': ('上海交通大学', '机械与动力工程学院'),
}


def _children(parent):
    return [n for n in parent.children if isinstance(n, Node)]


def _require(value):
    if not value:
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')


def _visible(node):
    while node:
        attrs = node.attrs
        _require(not {'hidden', 'inert'} & attrs.keys() and attrs.get('aria-hidden') != 'true'
                 and node.tag not in ('template', 'noscript', 'style', 'svg')
                 and not re.search(r'display:none|visibility:hidden', clean(attrs.get('style')), re.I))
        node = node.parent


def read(url, content):
    uri = urlsplit(url)
    unit = TEMPLATES.get(uri.netloc)
    if not unit or not uri.path.startswith('/info/') or not (
            b'showVsbpdfIframe' in content or b'vsb_pdf_image_data' in content):
        return None
    path = re.fullmatch(r'/info/(\d{1,10})/(\d{1,10})\.htm', uri.path)
    _require(uri.scheme == 'https' and path and not uri.query and not uri.fragment)
    try:
        raw = content.decode('utf-8')
    except UnicodeError:
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
    tree = Tree()
    tree.feed(raw)
    tree.close()
    if (re.search(r'验证码|安全验证|访问受限|人机验证|登录|校内访问|不在校内|权限不足|不属于校内|校内网络|'
                  r'captcha|verifyyouarehuman|accessdenied|justamoment|challenge-platform',
                  clean(raw) + clean(tree.root.text()), re.I)
            or any(n.tag in ('iframe', 'embed', 'object') or n.attrs.get('type', '').lower() == 'password'
                   or n.attrs.get('http-equiv', '').lower() == 'refresh' for n in tree.nodes)):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')
    bodies = [n for n in tree.nodes if n.attrs.get('class') == 'v_news_content']
    _require(len(bodies) == 1 and not clean(bodies[0].text()) and raw.count('showVsbpdfIframe') == 1)
    body = bodies[0]
    scripts = [n for p in _children(body) if p.tag == 'p' for n in _children(p) if n.tag == 'script']
    _require(len(scripts) == 1)
    _visible(scripts[0])
    code = ''.join(x for x in scripts[0].children if isinstance(x, str))
    pdf = VSB_PDF.search(code)
    _require(pdf and len(code) <= 8192)
    before = re.fullmatch(r'var vsb_pdf_image_data\s*=\s*\[([^\]\r\n]*)\];(try\{)?', code[:pdf.start()])
    after = re.fullmatch(r'"\d{1,3}%","\d{1,4}","(\d{1,2})","[^"\r\n]{1,100}",vsb_pdf_image_data\);(\}catch\(e\)\{\})?',
                         code[pdf.end():])
    _require(before and after and bool(before[2]) == bool(after[2]))
    images = before[1].split(',') if before[1] else []
    _require(len(images) == int(after[1]) and all(re.fullmatch(
        r'"/__local/[A-F0-9]/[A-F0-9]{2}/[A-F0-9]{2}/[A-F0-9]{27}_[A-F0-9]{8}_[A-F0-9]{4,6}\.jpg"', x)
        for x in images))
    titles = [clean(n.text()) for n in tree.nodes if n.tag == 'title']
    issuer = ''.join(unit)
    box = body.parent.parent
    _require(box and box.tag and len([node for node in tree.nodes if node.tag == 'body']) == 1)
    nodes = _children(box)
    if uri.netloc == 'energy.xmu.edu.cn':
        _require(re.fullmatch(r'/virtual_attach_file\.vsb\?afc=[\w-]{1,512}&oid=\d{1,15}&tid='
                              + path[1] + '&nid=' + path[2] + r'&e=\.pdf', pdf[2]))
        headers = [n for n in nodes if n.tag == 'div' and n.attrs.get('class') == 'tit']
        _require(not images and len(headers) == 1 and body.parent.attrs.get('class') == 'txt'
                 and nodes.index(body.parent) == nodes.index(headers[0])+1)
        parts = _children(headers[0])
        _require([n.tag for n in parts] == ['h3', 'span'])
        heading, stamp = parts
        label = clean(heading.text())
        _require(label.startswith(issuer) and titles == [label+'-'+issuer])
        day = re.fullmatch(r'日期：(20\d\d-\d\d-\d\d)', clean(stamp.text()))
    else:
        _require(re.fullmatch(r'/__local/[A-F0-9]/[A-F0-9]{2}/[A-F0-9]{2}/[A-F0-9]{27}_[A-F0-9]{8}_[A-F0-9]{5}\.pdf', pdf[2]))
        _require(images and box.tag == 'article' and box.attrs.get('class') == 'news-article'
                 and body.parent.attrs.get('class') == 'article-body' and len(nodes) >= 3)
        heading, stamp = nodes[:2]
        _require(heading.tag == 'h2' and stamp.tag == 'p' and stamp.attrs.get('class') == 'article-meta'
                 and sum(n.tag == 'h2' or n.attrs.get('class') == 'article-meta' for n in nodes) == 2)
        counter = _children(stamp)
        _require(len(counter) == 1 and counter[0].tag == 'script'
                 and re.fullmatch(r'_showDynClicks\("wbnews",\s*\d+,\s*' + path[2] + r'\)',
                                  ''.join(x for x in counter[0].children if isinstance(x, str))))
        label = clean(heading.text())
        desc = [clean(n.attrs.get('content')) for n in tree.nodes
                if n.tag == 'meta' and n.attrs.get('name') == 'description']
        _require(desc == [issuer+'新闻详情', label] and titles == [label+'-'+unit[1]+'门户网站'])
        day = re.fullmatch(r'发布时间：(20\d\d-\d\d-\d\d)浏览次数：\d*', clean(stamp.text()))
    _visible(heading)
    _visible(stamp)
    from .service import _without_contacts
    _require(day and not _children(heading) and 8 <= len(label) <= 200 and _without_contacts(label) == label)
    try:
        date.fromisoformat(day[1])
    except ValueError:
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
    return proof(url, label, day[1], 'attachment_header')


def proof(url, label, stamp, kind):
    # No file URL, script, or synthetic body in the stored checkpoint.
    digest = hashlib.sha256((label + '\n' + stamp).encode()).hexdigest()
    return dict(url=url, title=label, text='', text_truncated=True, fetched_at=now(), sha256=digest,
                _discovery=dict(kind=kind, publication_text=stamp))


def matches(context, source, url, row):
    kind = source['_discovery']['kind']
    units = ARTICLE_UNITS if kind == 'article_header' else TEMPLATES
    return (kind in ('attachment_header', 'article_header') and context.get('official_only') and row and source.get('url') == url
            and (context['school'], context['department']) == units.get(urlsplit(url).netloc)
            and not source.get('text') and source.get('text_truncated') is True
            and source['title'] == clean(row[0])
            and source['_discovery'] == dict(kind=kind, publication_text=row[1].isoformat()))
