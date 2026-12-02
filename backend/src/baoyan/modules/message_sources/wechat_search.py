"""Bounded discovery and source verification for public WeChat articles."""
import asyncio
import json
import os
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, PrivateAttr

from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url
from ..official_notices.reader import download
from . import wechat

WECHAT_DOMAIN = 'mp.weixin.qq.com'
UNIVERSITY_WECHAT_IDS = {
    'tju_yz': 'https://yzb.tju.edu.cn/xwzx/zxxx/202310/t20231009_323410.htm',
    'SJTUME-PG': 'https://me.sjtu.edu.cn/YanJS/mainnotice/7569.html',
    'shsmuyzb': 'https://yzb.sjtu.edu.cn/contact',
}


class WeChatHit(BaseModel):
    title: str
    url: str
    publisher: str = ''
    bucket: Literal['university', 'selected', 'unverified'] = 'unverified'
    read_status: Literal['readable', 'verification_required', 'unavailable'] = 'unavailable'
    evidence_url: str | None = None
    follow_account: str | None = None
    excerpt: str | None = None
    _read_text: str = PrivateAttr(default="")
    _article_key: tuple[str, str, str] | None = PrivateAttr(default=None)
    _access_restricted: bool = PrivateAttr(default=False)

    _publisher_id: str = PrivateAttr(default='')
    _publisher_alias: str = PrivateAttr(default='')

    @property
    def verified_publisher_id(self):
        return self._publisher_id

    def source_key(self):
        return self._article_key or article_key(self.url)


class WeChatResults(BaseModel):
    items: list[WeChatHit]


def candidate_url(value):
    try:
        parsed = urlsplit(value)
        if parsed.scheme == 'http' and parsed.netloc == WECHAT_DOMAIN:
            value = parsed._replace(scheme='https').geturl()
        return wechat.article_url(value)
    except (TypeError, ValueError):
        return None


def article_key(url):
    parsed = urlsplit(url)
    if parsed.path != '/s':
        return parsed.path
    query = wechat.query_params(parsed.query)
    if all(len(query.get(key, [])) == 1 for key in ('__biz', 'mid', 'idx')):
        return tuple(query[key][0] for key in ('__biz', 'mid', 'idx'))
    return url


def selected_ids():
    try:
        config = json.loads(os.environ.get('BAOYAN_WECHAT_SELECTED_IDS', '[]'))
    except ValueError:
        raise WebError('WECHAT_SEARCH_CONFIGURATION') from None
    if not isinstance(config, list) or any(
        not isinstance(item, str) or not re.fullmatch(r'[A-Za-z0-9_+/=-]{8,80}', item) for item in config
    ):
        raise WebError('WECHAT_SEARCH_CONFIGURATION')
    return set(config)


def university_accounts():
    """Use operator-reviewed university pages that identify their own accounts."""
    try:
        config = json.loads(os.environ.get('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}'))
    except ValueError:
        raise WebError('WECHAT_SEARCH_CONFIGURATION') from None
    if not isinstance(config, dict) or any(
        not re.fullmatch(r'[A-Za-z0-9_+/=-]{8,80}', account) or not isinstance(url, str) or not official_url(url)
        for account, url in config.items()
    ):
        raise WebError('WECHAT_SEARCH_CONFIGURATION')
    return {account: official_url(url) for account, url in config.items()}


async def read_hit(hit, *, metadata_only=False):
    try:
        options = {'metadata_only': True} if metadata_only else {}
        data = await asyncio.to_thread(wechat.read_article, hit.url, include_publisher=True, **options)
    except WebError as error:
        hit._access_restricted = error.code == 'OFFICIAL_ACCESS_RESTRICTED'
        if hit._access_restricted or error.code == 'VERIFICATION_REQUIRED':
            hit.read_status = 'verification_required'
        return '', ''
    except ValueError:
        return '', ''
    hit._article_key = data.get('article_key')
    if metadata_only: hit.url = data['url']
    hit.title = data['title'][:500]
    hit.publisher = data['publisher']
    hit._read_text = data['text']
    hit.read_status = 'readable'
    hit.excerpt = data['text'][:260]
    return data['publisher_id'], data['publisher_alias']


def verified_identity(hit):
    identity = hit._article_key
    return bool(hit.read_status == 'readable' and hit.publisher and hit.verified_publisher_id
                and identity and identity[0] == hit.verified_publisher_id)


def public_article_links(page_url):
    from bs4 import BeautifulSoup

    try:
        final_url, media, html = download(page_url, DEFAULT_DOMAINS, max_bytes=2 * 1024 * 1024)
    except WebError:
        return {}
    if 'html' not in media.partition(';')[0].lower():
        return {}
    document = BeautifulSoup(html, 'html.parser')
    for hidden in document.select('script, style, template, noscript'):
        hidden.decompose()
    headings = ' '.join(' '.join(node.stripped_strings) for node in document.select('title, h1, h2')[:4])
    candidates = {}
    for anchor in document.select('a[href]'):
        url = candidate_url(anchor.get('href'))
        if url:
            row = anchor.find_parent(['tr', 'li', 'p']) or anchor
            candidates.setdefault(url, row.get_text(' ', strip=True)[:500])
    # Some official notices publish the original address as table text, without an anchor.
    for text in document.find_all(string=re.compile(r'https?://mp\.weixin\.qq\.com/s')):
        row = text.find_parent(['tr', 'li', 'p']) or text.parent
        for address in re.findall(r'https?://mp\.weixin\.qq\.com/s(?:/[A-Za-z0-9_-]+|\?[^\s<>”"。]+)', text):
            url = candidate_url(address)
            if url:
                candidates.setdefault(url, row.get_text(' ', strip=True)[:500])
    return {url: (final_url, headings[:800], context) for url, context in list(candidates.items())[:6]}


async def university_article_links(query):
    """Find WeChat links on university pages without promoting account affiliation."""
    settings = NativeSettings.from_env()
    web = NativeWeb(settings, domains=DEFAULT_DOMAINS)
    rows = await web.search(query + ' 夏令营 公众号 site:edu.cn')
    found = await asyncio.gather(*(asyncio.to_thread(public_article_links, row['url']) for row in rows[:3]))
    references = {}
    for links in found:
        for url, evidence in links.items():
            references.setdefault(url, evidence)
    return dict(list(references.items())[:6])


async def search_wechat(query, *, campus_alias=None, publisher_id=None, short_links=None,
                        allow_unlisted_publisher=False, direct_urls=(), metadata_only=False):
    selected = selected_ids()
    campus_accounts = university_accounts()
    if direct_urls:
        rows = [{'url': url, 'title': ''} for url in direct_urls]
    else:
        search_web = NativeWeb(NativeSettings.from_env(), domains=(WECHAT_DOMAIN,))
        rows = await search_web.search(query + ' site:' + WECHAT_DOMAIN)
    hits = {}
    expected_by_url = {}
    rejected_identity = False
    targeted = campus_alias is not None or publisher_id is not None
    for row in rows:
        url = candidate_url(row['url'])
        if not url:
            continue
        if publisher_id:
            try:
                key = wechat.link_key(url)
            except ValueError:
                rejected_identity = True
                continue
        else:
            key = article_key(url)
        if publisher_id and isinstance(key, tuple) and key[0] != publisher_id:
            rejected_identity = True
            continue
        if publisher_id and isinstance(key, tuple) and short_links:
            original = short_links.get(json.dumps(key))
            if original and candidate_url(original) == original and urlsplit(original).path.startswith('/s/'):
                expected_by_url[original] = key
                url = original
                key = article_key(original)
        hits.setdefault(key, WeChatHit(title=row['title'], url=url, excerpt=row.get('snippet') or None))
        if len(hits) == 6:
            break

    publisher_ids = await asyncio.gather(*(read_hit(hit, metadata_only=True) if metadata_only else read_hit(hit) for hit in hits.values()))
    if targeted and any(hit._access_restricted for hit in hits.values()):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')
    checked = []
    for hit, (publisher, alias) in zip(hits.values(), publisher_ids, strict=True):
        expected = expected_by_url.get(hit.url)
        if expected and hit.read_status == 'readable' and (hit._article_key != expected or publisher != expected[0]):
            rejected_identity = True
            continue
        by_id = campus_accounts.get(publisher)
        by_alias = UNIVERSITY_WECHAT_IDS.get(alias)
        conflicting = (by_id and by_alias and by_id != by_alias) or ((by_id or by_alias) and publisher in selected)
        if not conflicting:
            hit._publisher_id = publisher
            hit._publisher_alias = alias
            hit.evidence_url = by_alias or by_id
            if by_alias:
                hit.follow_account = alias
            if hit.evidence_url:
                hit.bucket = 'university'
            elif publisher in selected:
                hit.bucket = 'selected'
            if publisher and hit.bucket != 'unverified' and not hit.follow_account:
                hit.follow_account = 'biz:' + publisher
        if targeted and hit.read_status == 'readable' and (
            (campus_alias is not None and alias != campus_alias)
            or (publisher_id is not None and publisher != publisher_id)
            or (hit.bucket == 'unverified' and not (
                allow_unlisted_publisher and publisher_id and verified_identity(hit)))
        ):
            rejected_identity = True
            continue
        checked.append(hit)
    if publisher_id and not checked and rejected_identity:
        # An explicitly targeted follow retries when every candidate fails identity checks.
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
    unique = {}
    for hit in checked:
        key = hit.source_key()
        previous = unique.get(key)
        if previous is None or (previous.read_status != 'readable' and hit.read_status == 'readable'):
            unique[key] = hit
    return WeChatResults(items=list(unique.values()))
