"""Shared article reader. Only an explicit user-supplied WeChat article is read."""
import re
from urllib.parse import urlsplit

import httpx2


def article_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'mp.weixin.qq.com'
            or not re.fullmatch(r'/s(?:/[A-Za-z0-9_-]+)?', parsed.path)):
        raise ValueError('MESSAGE_ARTICLE_URL_INVALID')
    return parsed._replace(fragment='').geturl()


def read_article(url):
    url = article_url(url)
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        raise ValueError('MESSAGE_ARTICLE_DISABLED') from None
    with httpx2.stream('GET', url, follow_redirects=False, timeout=10, trust_env=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > 4_000_000:
                raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    soup = BeautifulSoup(data.decode('utf-8', errors='replace'), 'html.parser')
    title, body = soup.select_one('#activity-name'), soup.select_one('#js_content')
    if not title or not body or not body.get_text(strip=True):
        raise ValueError('MESSAGE_ARTICLE_UNREADABLE')
    heading, article = title.get_text(strip=True), body.get_text(' ', strip=True)
    if len(article) > 200000:
        raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    return {'title': heading, 'text': article, 'url': url,
            'deadline_excerpts': re.findall(r'[^。！？]{0,50}(?:截止|截至)[^。！？]{0,80}', article)[:30]}
