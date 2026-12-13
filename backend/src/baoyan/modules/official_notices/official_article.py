"""Exact department headings used only by opt-in official title checks."""
from datetime import date
import re
from urllib.parse import urlsplit

from baoyan.web_sources import WebError
from .discovery import Tree, clean
from .official_header import ARTICLE_UNITS, _children, _require, _visible, proof


def _one(parent, tag, cls):
    nodes = [n for n in parent if n.tag == tag and n.attrs.get('class') == cls]
    _require(len(nodes) == 1)
    _visible(nodes[0])
    return nodes[0]


def _counter(node, number):
    scripts = _children(node)
    _require(len(scripts) == 1 and scripts[0].tag == 'script'
             and re.fullmatch(r'_showDynClicks\("wbnews",\s*\d+,\s*' + number + r'\)',
                              ''.join(s for s in scripts[0].children if isinstance(s, str))))


def _visible_body(body):
    # Do not count hidden filler or a download navigation block as article text.
    children = _children(body)
    _require(any(n.tag == 'p' for n in children))
    while children:
        node = children.pop()
        if node.tag not in ('script', 'style'):
            _visible(node)
            children.extend(_children(node))
    return clean(body.text())


def _blank_search_target(node):
    return (node.parent.tag == 'form' and node.parent.attrs.get('class') == 'navbar-form navbar-right zn-none'
            and node.attrs.get('src') == 'about:blank' and 'srcdoc' not in node.attrs
            and re.fullmatch(r'intextframe\w+', node.attrs.get('id', '')))


def _materials(tree, number, desc):
    box = _one(tree.nodes, 'article', 'news-article')
    nodes = _children(box)
    heading = _one(nodes, 'h2', None)
    stamp = _one(nodes, 'p', 'article-meta')
    _require(nodes[:2] == [heading, stamp] and desc[:1] == ['中南大学材料科学与工程学院新闻详情'])
    _counter(stamp, number)
    day = re.fullmatch(r'发布时间：(20\d\d-\d\d-\d\d)浏览次数：\d*', clean(stamp.text()))
    _require(day)
    body = _one(tree.nodes, 'div', 'v_news_content')
    label = clean(heading.text())
    _require(body.parent is _one(nodes, 'div', 'article-body')
             and label.startswith(('材料学院', '材料科学与工程学院', '中南大学材料科学与工程学院')))
    text = _visible_body(body)
    if text == label:
        # The visible heading and body repeat a single Word document title.
        # No file request, no digest of its contents and no attachment URL saved.
        files = _one(nodes, 'div', 'article-attachments')
        items = _children(_one(_children(files), 'ul', None))
        _require(len(items) == 1 and items[0].tag == 'li')
        link = _one(_children(items[0]), 'a', None)
        _require(not _children(link) and clean(link.text()) == label + '.doc'
                 and re.fullmatch(r'/system/_content/download\.jsp\?urltype=news\.DownloadAttachUrl'
                                  r'&owner=\d{1,16}&wbfileid=\d{1,16}', link.attrs.get('href', '')))
    else:
        _require(len(text.replace(label, '')) >= 80)
    return heading, day[1], '-材料科学与工程学院门户网站'


def _computer(tree, number):
    stamp = _one(tree.nodes, 'div', 'details-time')
    form = stamp.parent
    _require(form.tag == 'form' and form.parent is _one(tree.nodes, 'div', 'details details-style'))
    nodes = _children(form)
    heading = _one(nodes, 'h1', None)
    spans = _children(stamp)
    _require(clean(heading.text()).startswith('中南大学计算机学院') and nodes.index(heading) + 1 == nodes.index(stamp)
             and [n.tag for n in spans] == ['span'] * 3 and clean(spans[0].text()) == '来源：'
             and clean(spans[1].text()) == '点击：' and not _children(spans[2]))
    _counter(spans[1], number)
    _visible(spans[2])
    day = re.fullmatch(r'时间：(20\d\d)年(\d\d)月(\d\d)日(?:[01]\d|2[0-3]):[0-5]\d', clean(spans[2].text()))
    body = _one(tree.nodes, 'div', 'v_news_content')
    _require(day and body.parent in nodes and body.parent.tag == 'div' and body.parent.attrs.get('id') == 'vsb_content'
             and len(_visible_body(body)) >= 80)
    return heading, '-'.join(day.groups()), '-中南大学计算机学院'


def _engineering(tree, desc):
    heading = _one(tree.nodes, 'div', 'sbt')
    stamp = _one(tree.nodes, 'div', 'ssj')
    body = _one(tree.nodes, 'div', 'snr')
    _require(desc == ['机械与动力工程学院研究生教学网'] and '机械与动力工程学院' in clean(heading.text())
             and heading.parent.attrs.get('class') == 'd2' and _children(heading.parent)[1:] == [heading, stamp, body]
             and len(_visible_body(body)) >= 80 and not _children(stamp))
    day = re.fullmatch(r'发布时间：(20\d\d-\d\d-\d\d)', clean(stamp.text()))
    _require(day)
    return heading, day[1], '-通知公告-考生与访客-研究生教学网'


def read(source, content):
    """Only after the normal reader has verified a public, complete HTML response."""
    uri = urlsplit(source['url'])
    if uri.netloc not in ARTICLE_UNITS:
        return None
    # Supplement only the gap the normal reader cannot verify. A known
    # article or an independently dated page keeps its normal body and checks.
    meta = source.get('_discovery', {})
    if meta.get('kind') != 'unknown' or meta.get('publication_text'):
        return None
    engineering = uri.netloc == 'me.sjtu.edu.cn'
    path = re.fullmatch(r'/YanJS/mainnotice/(\d{1,10})\.html' if engineering else r'/info/\d{1,10}/(\d{1,10})\.htm', uri.path)
    if not path:
        return None
    from .service import _without_contacts, follow_content_error
    _require(uri.scheme == 'https' and not uri.query and not uri.fragment and not source['text_truncated']
             and not meta.get('warnings') and not meta.get('publication_conflict')
             and not follow_content_error(source, None, False))
    tree = Tree()
    try:
        tree.feed(content.decode('utf-8'))
        tree.close()
    except (UnicodeError, ValueError):
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
    # Visible challenge text or login controls fail closed. CSE has an empty
    # about:blank search form target, separate from the published article.
    if (re.search(r'验证码|安全验证|访问受限|人机验证|请(?:先)?登录|登录后|校内访问|权限不足|暂无正文|正文加载中|'
                  r'captcha|verifyyouarehuman|accessdenied|justamoment|challenge-platform', clean(tree.root.text()), re.I)
            or any(n.tag in ('object', 'embed') or n.attrs.get('type', '').lower() == 'password'
                   or n.attrs.get('http-equiv', '').lower() == 'refresh'
                   or (n.tag == 'iframe' and not (uri.netloc == 'cse.csu.edu.cn' and _blank_search_target(n)))
                   for n in tree.nodes)):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')
    _require(sum(n.tag == 'body' for n in tree.nodes) == 1)
    desc = [clean(n.attrs.get('content')) for n in tree.nodes if n.tag == 'meta' and n.attrs.get('name') == 'description']
    if engineering:
        heading, stamp, suffix = _engineering(tree, desc)
    elif uri.netloc == 'cse.csu.edu.cn':
        heading, stamp, suffix = _computer(tree, path[1])
    else:
        heading, stamp, suffix = _materials(tree, path[1], desc)
    label = clean(heading.text())
    _require(not _children(heading) and 8 <= len(label) <= 200 and _without_contacts(label) == label
             and [clean(n.text()) for n in tree.nodes if n.tag == 'title'] == [label + suffix]
             and clean(source['title']) == label + suffix)
    try:
        date.fromisoformat(stamp)
    except ValueError:
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
    return proof(source['url'], label, stamp, 'article_header')
