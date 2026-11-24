"""Reader for explicit or search-discovered public WeChat articles."""
import re
from urllib.parse import parse_qs, urlsplit

import httpx2


def article_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'mp.weixin.qq.com'
            or not re.fullmatch(r'/s(?:/[A-Za-z0-9_-]+)?', parsed.path)):
        raise ValueError('MESSAGE_ARTICLE_URL_INVALID')
    return parsed._replace(fragment='').geturl()


def article_identity(soup, url):
    name = soup.select_one('#js_name')
    content = soup.select_one('#js_content')
    publisher = name.get_text(' ', strip=True)[:100] if name and content not in name.parents else ''
    identifiers = set()
    aliases = set()
    # Read platform metadata outside the article, never the author-written body.
    for script in soup.select('head script, body > script[nonce][reportloaderror]'):
        source = script.get_text()
        identifiers.update(re.findall(r"""(?m)^\s*var\s+biz\s*=\s*["']([A-Za-z0-9_+/=-]{8,80})["']""", source))
        aliases.update(re.findall(r"""(?m)^\s*var\s+alias\s*=\s*["']([A-Za-z0-9_-]{6,32})["']""", source))
    profile = soup.select_one('#js_profile_qrcode')
    if profile and content not in profile.parents:
        for row in profile.select('.profile_meta'):
            label = row.select_one(':scope > .profile_meta_label')
            value = row.select_one(':scope > .profile_meta_value')
            if label and label.get_text(strip=True) == '微信号' and value:
                alias = value.get_text(strip=True)
                if re.fullmatch(r'[A-Za-z0-9_-]{6,32}', alias):
                    aliases.add(alias)
    url_ids = parse_qs(urlsplit(url).query).get('__biz', [])
    if len(aliases) > 1 or len(identifiers) > 1 or (identifiers and url_ids and set(url_ids) != identifiers):
        return publisher, '', ''
    return publisher, next(iter(identifiers), ''), next(iter(aliases), '')


def read_article(url, *, include_publisher=False):
    url = article_url(url)
    with httpx2.stream('GET', url, follow_redirects=False, timeout=10, trust_env=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > 6 * 1024 * 1024:
                raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    return parse_article(data, url, include_publisher=include_publisher)


def parse_article(data, url, *, include_publisher=False):
    url = article_url(url)
    if len(data) > 6 * 1024 * 1024:
        raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        raise ValueError('MESSAGE_ARTICLE_DISABLED') from None
    soup = BeautifulSoup(data.decode('utf-8', errors='replace'), 'html.parser')
    title, body = soup.select_one('#activity-name'), soup.select_one('#js_content')
    if not title or not body or not body.get_text(strip=True):
        raise ValueError('MESSAGE_ARTICLE_UNREADABLE')
    heading, article = title.get_text(strip=True), body.get_text(' ', strip=True)
    if len(article) > 200000:
        raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    result = {'title': heading, 'text': article, 'url': url,
              'deadline_excerpts': re.findall(r'[^。！？]{0,50}(?:截止|截至)[^。！？]{0,80}', article)[:30]}
    if include_publisher:
        result['publisher'], result['publisher_id'], result['publisher_alias'] = article_identity(soup, url)
        if result['publisher_id']:
            keys = set()
            for script in soup.select('head script, body > script[nonce][reportloaderror]'):
                code = script.get_text()
                if not re.search(r'(?m)^\s*var\s+biz\s*=', code):
                    continue
                mids = re.findall(r"""(?m)^\s*var\s+mid\s*=\s*["'](\d{1,20})["']""", code)
                indexes = re.findall(r"""(?m)^\s*var\s+idx\s*=\s*["'](\d{1,4})["']""", code)
                if len(mids) == len(indexes) == 1:
                    keys.add((result['publisher_id'], mids[0], indexes[0]))
            if len(keys) == 1:
                result['article_key'] = keys.pop()
    return result
