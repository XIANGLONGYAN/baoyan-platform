"""Extract a complete public article from static or browser-rendered HTML."""
import re
from urllib.parse import urlsplit

from baoyan.modules.message_sources.wechat import article_url
from baoyan.modules.message_sources.wechat_search import article_key
from baoyan.modules.official_notices import reader
from baoyan.web_sources import WebError


DOMAINS = {'wechat': ('mp.weixin.qq.com',)}
GATED = re.compile(r'环境异常|安全验证|访问异常|扫码验证|登录后(?:继续|查看|阅读)|登录知乎|开通会员.*(?:完整|全文)|剩余内容.*会员')


def _target(kind, url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in DOMAINS.get(kind, ()):
        return None
    return ('wechat', article_key(article_url(url)))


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
    heading, body = soup.select_one('#activity-name'), soup.select_one('#js_content')
    if body is None or heading is None:
        return None
    if any(tag.has_attr('hidden') or tag.get('aria-hidden') == 'true'
           for tag in (body, *body.parents)):
        return None
    for tag in body.select('script, style, template, noscript, [hidden], [aria-hidden="true"]'):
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
    final_url, mime, content = reader.download(url, DOMAINS[kind], max_bytes=6 * 1024 * 1024)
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
