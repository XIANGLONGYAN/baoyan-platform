import json
"""Reader for explicit or search-discovered public WeChat articles."""
import re
from urllib.parse import unquote, urlsplit

from baoyan.modules.official_notices.reader import download
from baoyan.web_sources import WebError

MAX_ARTICLE_BYTES = 6 * 1024 * 1024
VERIFICATION_PATH = "/mp/wappoc_appmsgcaptcha"


def query_params(query, *, keep_blank_values=False):
    """Decode query values with unquote so a literal '+' in __biz is preserved."""
    values = {}
    for part in query.split("&"):
        if not part:
            continue
        key, separator, value = part.partition("=")
        if not separator and not keep_blank_values:
            continue
        if separator and value == "" and not keep_blank_values:
            continue
        values.setdefault(unquote(key), []).append(unquote(value))
    return values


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
    url_ids = query_params(urlsplit(url).query).get('__biz', [])
    if len(aliases) > 1 or len(identifiers) > 1 or (identifiers and url_ids and set(url_ids) != identifiers):
        return publisher, '', ''
    return publisher, next(iter(identifiers), ''), next(iter(aliases), '')


def link_key(url):
    parsed = urlsplit(article_url(url))
    if parsed.path != '/s':
        return parsed.path
    query = query_params(parsed.query, keep_blank_values=True)
    parts = []
    for key, pattern in [('__biz', r'[A-Za-z0-9_+/=-]{1,80}'), ('mid', r'\d{1,20}'), ('idx', r'\d{1,4}')]:
        values = query.get(key, [])
        if len(values) != 1 or not re.fullmatch(pattern, values[0]):
            raise ValueError('MESSAGE_ARTICLE_URL_INVALID')
        parts.append(values[0])
    return tuple(parts)


class _PublicArticle(dict):
    """Retain verified identity internally, never in the public response."""
    article_key: tuple[str, str, str] | None = None


def read_article(url, *, include_publisher=False):
    url = article_url(url)
    expected = link_key(url)

    def check_target(target):
        loc = urlsplit(target)
        if loc.scheme == 'https' and loc.netloc == 'mp.weixin.qq.com' and loc.path == VERIFICATION_PATH:
            raise WebError('VERIFICATION_REQUIRED')
        if link_key(target) != expected:
            raise ValueError('MESSAGE_ARTICLE_ID_MISMATCH')

    try:
        final, mime, content = download(url, ('mp.weixin.qq.com',), max_bytes=MAX_ARTICLE_BYTES,
                                        check_redirect=check_target)
    except WebError as error:
        if error.code == 'OFFICIAL_PAGE_TOO_LARGE':
            raise ValueError('MESSAGE_ARTICLE_TOO_LARGE') from None
        raise
    check_target(final)
    if mime.partition(';')[0].strip().lower() not in ('text/html', 'application/xhtml+xml'):
        raise ValueError('MESSAGE_ARTICLE_UNREADABLE')
    result = parse_article(content, url, include_publisher=True)
    if include_publisher:
        return result
    public = _PublicArticle({key: result[key] for key in ('title', 'text', 'url', 'deadline_excerpts')})
    public.article_key = result.get('article_key')
    return public


def parse_article(data, url, *, include_publisher=False):
    url = article_url(url)
    if len(data) > MAX_ARTICLE_BYTES:
        raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        raise ValueError('MESSAGE_ARTICLE_DISABLED') from None
    soup = BeautifulSoup(data.decode('utf-8', errors='replace'), 'html.parser')
    title, body = soup.select_one('#activity-name'), soup.select_one('#js_content')
    challenge = soup.title and soup.title.get_text(strip=True) in {'环境异常', '安全验证'}
    verify = soup.select_one('#js_verify')
    # A verification page can keep the article shell and a preview. Never
    # use a marker inside the author-written body to classify a valid page.
    if challenge and verify and body not in verify.parents:
        raise WebError('VERIFICATION_REQUIRED')
    if (not title or not title.get_text(strip=True) or not body or body in title.parents
            or not body.get_text(strip=True)):
        if challenge or verify:
            raise WebError('VERIFICATION_REQUIRED')
        raise ValueError('MESSAGE_ARTICLE_UNREADABLE')
    requested = link_key(url)
    full_keys = {requested} if isinstance(requested, tuple) else set()
    for node in soup.select('head meta[property="og:url"], head link[rel~="canonical"]'):
        canonical = link_key(node.get('content') or node.get('href') or '')
        if isinstance(canonical, tuple):
            full_keys.add(canonical)
        if isinstance(requested, type(canonical)) and canonical != requested:
            raise ValueError('MESSAGE_ARTICLE_ID_MISMATCH')
    heading, article = title.get_text(strip=True), body.get_text(' ', strip=True)
    if len(article) > 200000:
        raise ValueError('MESSAGE_ARTICLE_TOO_LARGE')
    result = {'title': heading, 'text': article, 'url': url,
              'deadline_excerpts': re.findall(r'[^。！？]{0,50}(?:截止|截至)[^。！？]{0,80}', article)[:30]}
    if include_publisher or full_keys:
        result['publisher'], result['publisher_id'], result['publisher_alias'] = article_identity(soup, url)
        if result['publisher_id']:
            timestamps = {int(value) for script in soup.select('head script, body > script[nonce][reportloaderror]')
                          for value in re.findall(r'''(?m)^\s*(?:var|let|const)\s+(?:ct|create_time)\s*=\s*["']?(\d{10})["']?\s*;''', script.get_text())}
            if len(timestamps)==1:
                result['published_at']=timestamps.pop()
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
        if full_keys and full_keys != {result.get('article_key')}:
            raise ValueError('MESSAGE_ARTICLE_ID_MISMATCH')
        if not include_publisher:
            for field in ('article_key', 'publisher', 'publisher_id', 'publisher_alias', 'published_at'):
                result.pop(field, None)
    return result


def matches_article(url, identity):
    params = query_params(urlsplit(url).query, keep_blank_values=True)
    return all(name not in params or params[name] == [part]
               for name, part in zip(('__biz', 'mid', 'idx'), identity, strict=True))


def stored_article_key(value):
    # Only reader metadata can associate different short and long URLs.
    if not isinstance(value, str) or len(value) > 256:
        return None
    try:
        parts = json.loads(value)
    except ValueError:
        return None
    if (isinstance(parts, list) and len(parts) == 3 and all(isinstance(part, str) for part in parts)
            and re.fullmatch(r'[A-Za-z0-9_+/=-]{8,80}', parts[0])
            and re.fullmatch(r'[0-9]{1,20}', parts[1]) and re.fullmatch(r'[0-9]{1,4}', parts[2])):
        return tuple(parts)
    return None
