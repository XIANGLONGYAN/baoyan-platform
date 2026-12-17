"""Extract a complete public article from static or browser-rendered HTML."""
import json
import re
from urllib.parse import urljoin, urlsplit

from baoyan.modules.message_sources.wechat import article_url
from baoyan.modules.message_sources.wechat_search import article_key
from baoyan.modules.official_notices import reader
from baoyan.web_sources import WebError


DOMAINS = {'wechat': ('mp.weixin.qq.com',), 'zhihu': ('www.zhihu.com', 'zhihu.com', 'zhuanlan.zhihu.com')}
ANSWER = re.compile(r'/question/(\d+)/answer/(\d+)/?$')
COLUMN = re.compile(r'/p/(\d+)/?$')
GATED = re.compile(r'环境异常|安全验证|访问异常|扫码验证|登录后(?:继续|查看|阅读)|登录知乎|开通会员.*(?:完整|全文)|剩余内容.*会员')
HIDDEN_STYLE = re.compile(
    r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))\s*(?:!important\s*)?(?:;|$)',
    re.I,
)


def _target(kind, url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in DOMAINS.get(kind, ()):
        return None
    if kind == 'wechat':
        return ('wechat', article_key(article_url(url)))
    match = (COLUMN if parsed.netloc == 'zhuanlan.zhihu.com' else ANSWER).fullmatch(parsed.path)
    return (('column' if len(match.groups()) == 1 else 'answer'), *match.groups()) if match else None


def _is_answer_card(tag):
    return 'AnswerItem' in tag.get('class', ()) or tag.get('itemtype', '').endswith('/Answer')


def _answer(soup, question_id, answer_id):
    for card in soup.select('.AnswerItem, [itemtype$="/Answer"]'):
        ids = set()
        if card.get('data-answer-id'):
            ids.add(card['data-answer-id'])
        try:
            info = json.loads(card.get('data-zop', '{}'))
            if isinstance(info, dict) and info.get('itemId'):
                ids.add(str(info['itemId']))
        except (ValueError, TypeError):
            pass
        for meta in card.select('meta[itemprop="url"], link[itemprop="url"]'):
            if meta.find_parent(_is_answer_card) is not card:
                continue
            url = meta.get('content') or meta.get('href') or ''
            if url:
                target = f'https://www.zhihu.com/question/{question_id}/answer/{answer_id}'
                try:
                    marker = _target('zhihu', urljoin(target, url))
                except ValueError:
                    marker = None
                ids.add(answer_id if marker == ('answer', question_id, answer_id) else None)
        if ids == {answer_id}:
            for nested in card.select('.AnswerItem, [itemtype$="/Answer"]'):
                nested.decompose()
            return card


def parse_public_article(kind, requested_url, final_url, html, content_type='text/html'):
    """Return (title, body) for the requested identity, or None if incomplete."""
    try:
        wanted = _target(kind, requested_url)
        if not wanted or wanted != _target(kind, final_url):
            return None
    except ValueError:
        return None
    if 'html' not in content_type.lower() or not html:
        return None
    from bs4 import BeautifulSoup
    # Prefer valid UTF-8 to misleading legacy response headers; otherwise use
    # the HTML parser's encoding detector with the declared transport charset.
    if isinstance(html, bytes):
        try:
            html = html.decode('utf-8-sig')
        except UnicodeDecodeError:
            charset = re.search(r"""charset\s*=\s*["']?([\w.-]+)""", content_type, re.I)
            encoding = charset[1] if charset else None
            if encoding and encoding.lower() in ('gb2312', 'gbk'):
                encoding = 'gb18030'
            soup = BeautifulSoup(html, 'html.parser', from_encoding=encoding)
    if isinstance(html, str):
        soup = BeautifulSoup(html, 'html.parser')
    if soup.select_one('#js_verify, .Captcha, .SignFlowModal, form[action*="/signin"]'):
        return None
    if soup.title and GATED.search(soup.title.get_text(strip=True)):
        return None
    if kind == 'zhihu':
        for marker in soup.select('head link[rel="canonical"], head meta[property="og:url"]'):
            url = marker.get('content') or marker.get('href')
            if url:
                try:
                    resolved = urljoin(final_url, url)
                    advertised = urlsplit(resolved)
                    same_parent = (wanted[0] == 'answer' and advertised.scheme == 'https' and
                                   advertised.netloc in ('www.zhihu.com', 'zhihu.com') and
                                   advertised.path.rstrip('/') == '/question/' + wanted[1])
                    if _target(kind, resolved) != wanted and not same_parent:
                        return None
                except ValueError:
                    return None
    if kind == 'wechat':
        heading, body = soup.select_one('#activity-name'), soup.select_one('#js_content')
        if body is None or heading is None:
            return None
    else:
        if wanted[0] == 'answer':
            card = _answer(soup, *wanted[1:])
            heading = soup.select_one('.QuestionHeader-title, h1')
            body = (card.select_one('.RichContent-inner .RichText') or
                    card.select_one('.RichContent-inner')) if card else None
            if body is None and card and card.get('itemtype', '').endswith('/Answer'):
                # Only a single visible text property directly on this verified
                # answer can stand in for the usual RichContent container.
                fields = card.select(':scope > div.RichText[itemprop="text"]:not([itemscope])')
                if len(fields) == 1 and not fields[0].select_one('[itemscope]'):
                    body = fields[0]
        else:
            card = soup.select_one('article, .Post-Main, .Post-content') or soup
            body = card.select_one('.Post-RichText')
            heading = card.select_one('h1') or soup.select_one('h1.Post-Title')
        if body is None or card.select_one('.RichContent.is-collapsed, .ContentItem-expandButton, .RichText--preview, .PaidContent, .KfeCollection-AnswerTopCard'):
            return None
    if any(tag.has_attr('hidden') or tag.get('aria-hidden') == 'true' or
           (kind == 'zhihu' and HIDDEN_STYLE.search(tag.get('style', '')))
           for tag in (body, *body.parents)):
        return None
    for tag in body.select('script, style, template, noscript, [hidden], [aria-hidden="true"]'):
        tag.decompose()
    if kind == 'zhihu':
        for tag in body.select('button, [style]'):
            if tag.attrs is not None and (tag.name == 'button' or HIDDEN_STYLE.search(tag.get('style', ''))):
                tag.decompose()
    title = heading.get_text(' ', strip=True) if heading else ''
    text = body.get_text('\n', strip=True)
    if not title or not text or GATED.search(text[-150:]) or re.search(r'(?:展开阅读全文|展开剩余内容|登录后查看全文)\s*$', text):
        return None
    return title[:500], text


def download_public_article(kind, url):
    """Return identity-checked HTML once, usable by static and rendered readers."""
    wanted = _target(kind, url)
    if not wanted:
        raise WebError('PUBLIC_ARTICLE_INVALID')
    options = {'max_bytes': 6 * 1024 * 1024} if kind == 'wechat' else {}
    final_url, mime, content = reader.download(url, DOMAINS[kind], **options)
    if _target(kind, final_url) != wanted or 'html' not in mime.lower():
        raise WebError('PUBLIC_ARTICLE_INVALID')
    return final_url, mime, content


def read_public_article(kind, url):
    if kind not in DOMAINS:
        return None
    try:
        final_url, mime, content = download_public_article(kind, url)
        return parse_public_article(kind, url, final_url, content, mime)
    except (ValueError, WebError):
        return None
