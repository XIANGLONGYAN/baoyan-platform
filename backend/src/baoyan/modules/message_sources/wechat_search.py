"""Bounded discovery and source verification for public WeChat articles."""
import asyncio
import hashlib
import json
import os
import re
import unicodedata
from itertools import zip_longest
from typing import Literal
from urllib.parse import urlsplit, urljoin

from pydantic import BaseModel, PrivateAttr

from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url
from ..official_notices.reader import download
from . import wechat

WECHAT_DOMAIN = 'mp.weixin.qq.com'
# Public WeChat publisher IDs checked against university media columns.
# Store the directory, never a sample article or a user's subscription.
SCHOOL_COLUMNS = {
    'MjM5NzUxNjUyMQ==': ('西安交通大学', 'https://news.xjtu.edu.cn/index.htm', '.wechat .w-list1'),
    'MzA3OTQ2MzQzMg==': ('合肥工业大学', 'https://www.hfut.edu.cn/', '.rm-box-right-ul'),
    'MzA3MzQ0NTkwMQ==': ('上海理工大学', 'https://www.usst.edu.cn/', '.post-141'),
    'MjM5MDAyMzM4MA==': ('华中科技大学', 'https://www.hust.edu.cn/',
                         '.hecon .aleft .item1:has(a[href*="mp.weixin.qq.com/s"])'),
    'MzA3MDc5NjAyOA==': ('中山大学', 'https://www.sysu.edu.cn/', '.mediaListBig'),
    'MjM5NzkwNzU0Mg==': ('天津大学', 'https://www.tju.edu.cn/', '.s10-rl'),
    'MzA5MjM3MzUxMA==': ('武汉大学', 'https://www.whu.edu.cn/', '.list7-2'),
    'MzAxNzMxNzgxMQ==': ('同济大学', 'https://www.tongji.edu.cn/', '.tzjs .slick'),
    'MzAxODAzMjQ1NQ==': ('南京大学', 'https://www.nju.edu.cn/', '.slide-banner'),
    'MzAxMzMyMDkzMA==': ('福州大学', 'https://www.fzu.edu.cn/', '.miso-slide:has(.list_box12) .left.fl'),
    'MjM5NDg4NDY2OA==': ('湖南农业大学', 'https://www.hunau.edu.cn/', '.list_bds2 .swiper-wrapper.list7'),
}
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
    _read_interrupted: bool = PrivateAttr(default=False)
    # Only the worker can resume these bounded, unexamined candidates.
    _pending_urls: tuple[str, ...] = PrivateAttr(default=())

    _published_at: int | None = PrivateAttr(default=None)
    _publisher_id: str = PrivateAttr(default='')
    _publisher_alias: str = PrivateAttr(default='')

    @property
    def verified_publisher_id(self):
        return self._publisher_id

    def source_key(self):
        return self._article_key or article_key(self.url)


class WeChatResults(BaseModel):
    items: list[WeChatHit]
    _matched_history: bool = PrivateAttr(default=False)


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
    if 'BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS' not in os.environ:
        return {key: url for key, (_, url, _) in SCHOOL_COLUMNS.items()}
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


async def read_hit(hit):
    try:
        data = await asyncio.to_thread(wechat.read_article, hit.url, include_publisher=True)
    except WebError as error:
        hit._access_restricted = error.code == 'OFFICIAL_ACCESS_RESTRICTED'
        hit._read_interrupted = error.code in ('OFFICIAL_DNS_FAILED', 'OFFICIAL_CONNECTION_FAILED',
                                               'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE')
        if hit._access_restricted or error.code == 'VERIFICATION_REQUIRED':
            hit.read_status = 'verification_required'
        return '', ''
    except ValueError:
        return '', ''
    return _apply_read_result(hit, data)


def _apply_read_result(hit, data):
    hit._article_key = data.get('article_key')
    hit._published_at = data.get('published_at')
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


def publisher_public_pages():
    """Optional reviewed pages; never promote account affiliation or bypass article identity."""
    import soupsieve

    try:
        config = json.loads(os.environ.get('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}'))
        if not isinstance(config, dict):
            raise ValueError
        for publisher, pages in config.items():
            if (not re.fullmatch(r'[A-Za-z0-9_+/=-]{8,80}', publisher)
                    or not isinstance(pages, list) or not 1 <= len(pages) <= 4):
                raise ValueError
            for page in pages:
                if (not isinstance(page, dict) or set(page) - {'url', 'body_selector', 'detail_selector', 'public_only', 'publisher_name'}
                        or not isinstance(page.get('url'), str) or not official_url(page['url'])):
                    raise ValueError
                if 'public_only' in page and (type(page['public_only']) is not bool
                                              or (page['public_only'] and not page.get('body_selector'))):
                    raise ValueError
                if 'publisher_name' in page:
                    name = page['publisher_name']
                    if (page.get('public_only') is not True or not isinstance(name, str)
                            or not 2 <= len(name) <= 96 or not name.isprintable()
                            or name != name.strip() or not any(c.isalnum() for c in name)):
                        raise ValueError
                if 'detail_selector' in page and not page.get('body_selector'):
                    raise ValueError
                for name in ('body_selector', 'detail_selector'):
                    selector = page.get(name)
                    if (selector is not None or (name == 'detail_selector' and name in page)) and (not isinstance(selector, str) or not selector.strip() or len(selector) > 200):
                        raise ValueError
                    if selector is not None:
                        soupsieve.compile(selector)
            if len({unicodedata.normalize('NFC', p['publisher_name']) for p in pages if 'publisher_name' in p}) > 1:
                raise ValueError
    except (ValueError, TypeError, soupsieve.SelectorSyntaxError):
        raise WebError('WECHAT_SEARCH_CONFIGURATION') from None
    # Explicit operator mappings take precedence, including an empty list of
    # trusted accounts. A column alone cannot establish affiliation.
    trusted = university_accounts()
    for key, (name, url, selector) in SCHOOL_COLUMNS.items():
        if trusted.get(key) == url and key not in config:
            config[key] = [dict(url=url, publisher_name=name, body_selector=selector, public_only=True)]
    return config


def named_public_pages(term):
    name = unicodedata.normalize('NFC', term)
    targets = {}
    for publisher, pages in publisher_public_pages().items():
        for page in pages:
            if 'publisher_name' in page and unicodedata.normalize('NFC', page['publisher_name']) == name:
                targets.setdefault(publisher, []).append(page)
    return targets


def reviewed_public_column(pages):
    return bool(pages) and all(page.get('public_only') is True for page in pages)


def _same_public_host(url, host):
    if not official_url(url) or urlsplit(url).hostname != host:
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')


def _column_urls(page, cap):
    """Expand only explicitly selected same-host article anchors, never recurse."""
    from bs4 import BeautifulSoup

    host = urlsplit(page['url']).hostname
    try:
        final, media, html = download(page['url'], DEFAULT_DOMAINS, max_bytes=2 * 1024 * 1024,
            check_redirect=lambda url: _same_public_host(url, host))
        _same_public_host(final, host)
    except WebError:
        return []
    if 'html' not in media.partition(';')[0].lower():
        return []
    urls = []
    for anchor in BeautifulSoup(html, 'html.parser').select(page['detail_selector']):
        if anchor.name != 'a' or not anchor.get('href'):
            continue
        try:
            detail = urlsplit(urljoin(final, anchor['href']))._replace(fragment='')
            url = detail.geturl()
        except ValueError:
            continue
        if (detail.hostname == host and official_url(url)
                and url != final and url not in urls):
            urls.append(url)
            if len(urls) >= cap:
                break
    return urls


def _detail_slice(pages, urls, limit, progress):
    if len(urls) <= limit:
        return urls
    # Keep the top item when capacity allows. Refresh the first batch on
    # change, but resume by stable URL if a new headline appears every day.
    head = int(limit > 1)
    signature = hashlib.sha256(json.dumps([pages, urls], sort_keys=True).encode()).hexdigest()
    previous = progress.get('previous')
    if not isinstance(previous, dict):
        previous = {}
    scope = hashlib.sha256(json.dumps(pages, sort_keys=True).encode()).hexdigest()
    changed = previous.get('scope') == scope and previous.get('key') != signature
    position = head
    if previous.get('key') == signature:
        position = previous.get('position')
    elif changed and previous.get('changed'):
        position = next((i for i, u in enumerate(urls) if publication_retry_key(u) == previous.get('resume')), head)
    if type(position) is not int or not head <= position < len(urls):
        position = head
    end = position + limit - head
    next_position = end if end < len(urls) else head
    progress['next'] = dict(key=signature, scope=scope, position=next_position, changed=changed,
                            resume=publication_retry_key(urls[next_position]))
    return urls[:head] + urls[position:end]


def public_column_details(page, limit=4, *, progress=None):
    if limit <= 0:
        return []
    if progress is None:
        return _column_urls(page, min(4, limit))
    return _detail_slice([page], _column_urls(page, 96), min(4, limit), progress)


def _reviewed_details(pages, progress, seen):
    # One download per approved listing, then interleave its same-host
    # anchors. The metadata budget never changes the four-detail cap.
    columns = [p for p in pages if 'detail_selector' in p]
    by_url = {}
    rows = [_column_urls(p, 96) for p in columns]
    for group in zip_longest(*rows):
        for page, url in zip(columns, group, strict=True):
            if url and url not in seen:
                by_url.setdefault(url, page)
                if len(by_url) >= 96:
                    break
        if len(by_url) >= 96:
            break
    for url in _detail_slice(pages, list(by_url), 4 - len(seen), progress):
        yield by_url[url], [url]


def _detail_groups(pages, progress, seen):
    for page in sorted(pages, key=lambda entry: 'detail_selector' in entry):
        if 'detail_selector' not in page:
            yield page, [page['url']]
        elif progress is None:
            yield page, public_column_details(page, 4 - len(seen))
        else:
            yield from _reviewed_details(pages, progress, seen)
            return


def _article_batch(links, limit, skip_keys):
    """A live page can repeatedly list the same old originals before new ones."""
    if not skip_keys:
        return dict(list(links.items())[:limit])
    fresh, history = {}, {}
    for url, evidence in links.items():
        try:
            key = wechat.link_key(url)
        except ValueError:
            continue
        batch = history if json.dumps(key) in skip_keys else fresh
        batch.setdefault(key, (url, evidence))
        if len(fresh) >= limit:
            break
    # Known originals fill unused slots so history-only pages remain distinct
    # from missing or unreadable pages. The reader will not fetch them again.
    return dict([*fresh.values(), *history.values()][:limit])


def publication_retry_key(url):
    # Scheduling hint only. Never interpreted as delivery history or a known publisher.
    return hashlib.sha256(url.encode()).hexdigest()[:24]


def public_source_article_links(pages, *, skip_keys=(), progress=None, deferred=(), strict_host=False):
    """At most four details per check; fixed detail configurations retain their meaning."""
    links, columns, seen = {}, {}, set()
    for page, details in _detail_groups(pages, progress, seen):
        column = 'detail_selector' in page
        for url in details:
            if url in seen:
                continue
            seen.add(url)
            found = public_article_links(url, body_selector=page.get('body_selector'),
                expected_host=urlsplit(page['url']).hostname if column or strict_host else None,
                **({'inspection': progress} if column and progress is not None else {}),
                **({'skip_keys': skip_keys} if skip_keys else {}), **({'deferred': deferred} if deferred else {}))
            if progress is not None and 'next' in progress:
                if not found and url not in progress.get('unlinked', ()):
                    progress.pop('next')
                else:
                    progress.setdefault('required', set()).update(json.dumps(article_key(u)) for u in found)
            for original, evidence in found.items():
                if original not in links:
                    (columns if column else links).setdefault(original, evidence)
        if len(seen) >= 4:
            break
    # Do not let a long fixed-page history raise the four-article column cap.
    bound = max(4, len(links))
    if deferred:
        columns = _retry_last(columns, deferred)
    links.update(_article_batch(columns, 4, skip_keys))
    if deferred:
        links = _retry_last(links, deferred)
    return _article_batch(links, bound, skip_keys)


def _retry_last(links, deferred):
    # Still read undated originals when there is capacity, oldest attempt first.
    rank = {key: i for i, key in enumerate(deferred)}
    return dict(sorted(links.items(), key=lambda item: rank.get(publication_retry_key(item[0]), -1)))


def _lookup_text(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def public_article_links(page_url, *, body_selector=None, expected_host=None, skip_keys=(), deferred=(),
                         inspection=None, preferred_name=''):
    from bs4 import BeautifulSoup

    try:
        options = {'check_redirect': lambda url: _same_public_host(url, expected_host)} if expected_host else {}
        final_url, media, html = download(page_url, DEFAULT_DOMAINS, max_bytes=2 * 1024 * 1024, **options)
        if expected_host:
            _same_public_host(final_url, expected_host)
    except WebError:
        return {}
    if 'html' not in media.partition(';')[0].lower():
        return {}
    document = BeautifulSoup(html, 'html.parser')
    for hidden in document.select('script, style, template, noscript'):
        hidden.decompose()
    headings = ' '.join(' '.join(node.stripped_strings) for node in document.select('title, h1, h2')[:4])
    scope = document
    if body_selector is not None:
        bodies = document.select(body_selector)
        if len(bodies) != 1:
            return {}
        scope = bodies[0]
    candidates = {}
    for anchor in scope.select('a[href]'):
        url = candidate_url(anchor.get('href'))
        if url:
            row = anchor.find_parent(['tr', 'li', 'p']) or anchor
            candidates.setdefault(url, row.get_text(' ', strip=True)[:500])
    # Some official notices publish the original address as table text, without an anchor.
    for text in scope.find_all(string=re.compile(r'https?://mp\.weixin\.qq\.com/s')):
        row = text.find_parent(['tr', 'li', 'p']) or text.parent
        for address in re.findall(r'https?://mp\.weixin\.qq\.com/s(?:/[A-Za-z0-9_-]+|\?[^\s<>”"。]+)', text):
            url = candidate_url(address)
            if url:
                candidates.setdefault(url, row.get_text(' ', strip=True)[:500])
    if (inspection is not None and body_selector and not candidates and scope.get_text(strip=True)
            and WECHAT_DOMAIN not in str(scope)):
        # A valid notice may have no WeChat links. A failed fetch, missing
        # body, or an unrecognized WeChat link must not count as inspected.
        inspection.setdefault('unlinked', set()).add(page_url)
    if preferred_name:
        # Nearby text affects the read order only. The WeChat original still
        # has to supply the account name, publisher identity and article key.
        candidates = dict(sorted(candidates.items(), key=lambda row: preferred_name not in _lookup_text(row[1])))
    if deferred:
        candidates = _retry_last(candidates, deferred)
    return {url: (final_url, headings[:800], context) for url, context in _article_batch(candidates, 6, skip_keys).items()}


async def university_article_links(query, *, publisher_lookup=False):
    """Find WeChat links on university pages without promoting account affiliation."""
    settings = NativeSettings.from_env()
    web = NativeWeb(settings, domains=DEFAULT_DOMAINS)
    suffix = ' 公众号 site:edu.cn' if publisher_lookup else ' 夏令营 公众号 site:edu.cn'
    rows = await web.search(query + suffix)
    name = _lookup_text(query)
    pages = list(dict.fromkeys(row['url'] for row in rows))[:3]
    found = await asyncio.gather(*(asyncio.to_thread(public_article_links, url, preferred_name=name) for url in pages))
    # Share the six original reads across school pages. Otherwise one page
    # with six unrelated links can even hide a second same-name publisher.
    references = {}
    for group in zip_longest(*(links.items() for links in found)):
        for entry in group:
            if entry:
                references.setdefault(*entry)
    chosen = list(references.items())[:6]
    return dict(sorted(chosen, key=lambda row: name not in _lookup_text(row[1][2])))


async def search_wechat(query, *, campus_alias=None, publisher_id=None, short_links=None,
                        allow_unlisted_publisher=False, direct_urls=(), skip_keys=(), verified_retry_article=None,
                        check_pending=None, lookup_priority=None, workflow_priority=None):
    selected = selected_ids()
    campus_accounts = university_accounts()
    if direct_urls:
        rows = [{'url': url, 'title': ''} for url in direct_urls]
    else:
        search_web = NativeWeb(NativeSettings.from_env(), domains=(WECHAT_DOMAIN,))
        rows = await search_web.search(query + ' site:' + WECHAT_DOMAIN)
    hits = {}
    expected_by_url = {}
    original_urls = {}
    publisher_hints = set()
    rejected_identity = False
    matched_history = False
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
        if publisher_id:
            # A short share URL can also carry __biz. Reject conflicts before
            # asking the user to verify an unrelated publisher. A matching hint
            # only determines read order; the page must still prove its identity.
            hints = wechat.query_params(urlsplit(url).query, keep_blank_values=True).get('__biz', [])
            if hints and hints != [publisher_id]:
                rejected_identity = True
                continue
            if hints:
                publisher_hints.add(url)
        if skip_keys and json.dumps(key) in skip_keys:
            matched_history = True
            continue
        if publisher_id and isinstance(key, tuple) and short_links:
            original = short_links.get(json.dumps(key))
            if original and candidate_url(original) == original and urlsplit(original).path.startswith('/s/'):
                expected_by_url[original] = key
                original_urls[original] = url
                url = original
                key = article_key(original)
        hits.setdefault(key, WeChatHit(title=row['title'], url=url, excerpt=row.get('snippet') or None))
        if len(hits) == 6:
            break

    candidates = list(hits.values())
    probe = None
    priority = lookup_priority or workflow_priority
    if priority is not None and not targeted and not direct_urls:
        ranked = [(rank, hit) for hit in candidates if (rank := priority(hit)) is not None]
        # Without a useful, shareable link, do not let an arbitrary first
        # result hide a genuine verification link for another article.
        if ranked:
            probe = min(ranked, key=lambda entry: entry[0])[1]
    if targeted:
        if publisher_id and not direct_urls:
            candidates.sort(key=lambda hit: original_urls.get(hit.url, hit.url) not in publisher_hints)
        publisher_ids = []
        remaining, candidates = candidates, []
        while remaining:
            hit = remaining.pop(0)
            candidates.append(hit)
            if (verified_retry_article and publisher_id and direct_urls == (hit.url,)
                    and verified_retry_article['url'] == hit.url
                    and verified_retry_article['publisher_id'] == verified_retry_article['article_key'][0] == publisher_id):
                publisher_ids.append(_apply_read_result(hit, verified_retry_article))
            else:
                # A user can pause, remove or restart the subscription during a slow original read.
                if check_pending is not None and not check_pending():
                    raise WebError('FOLLOW_ACCOUNT_STATUS_UNAVAILABLE')
                publisher_ids.append(await read_hit(hit))
            if hit.read_status == 'verification_required':
                hit._pending_urls = tuple(original_urls.get(other.url, other.url) for other in remaining)
                break
            # A short link can resolve to a later long URL. Challenging that
            # duplicate would stop the batch, then be hidden by result dedup.
            publisher, alias = publisher_ids[-1]
            key = hit._article_key
            if (hit.read_status == 'readable' and hit.publisher and publisher and key
                    and key[0] == publisher and expected_by_url.get(hit.url, key) == key
                    and (publisher_id is None or publisher == publisher_id)
                    and (campus_alias is None or alias == campus_alias)):
                remaining = [other for other in remaining
                             if article_key(original_urls.get(other.url, other.url)) != key]
    elif probe is not None:
        # A name lookup often gets a challenge on every result. Check the
        # strongest candidate before spending requests on the other five.
        first_id = await read_hit(probe)
        if probe.read_status == 'verification_required':
            if workflow_priority is not None:
                # Keep the other index titles for navigation. They have neither
                # article bodies nor challenges and cannot establish a publisher.
                publisher_ids = [first_id if hit is probe else ('', '') for hit in candidates]
            else:
                candidates, publisher_ids = [probe], [first_id]
        else:
            # Finish the same list to surface homonyms, in original index order.
            rest = [hit for hit in candidates if hit is not probe]
            others = iter(await asyncio.gather(*(read_hit(hit) for hit in rest)))
            publisher_ids = [first_id if hit is probe else next(others) for hit in candidates]
    else:
        publisher_ids = await asyncio.gather(*(read_hit(hit) for hit in candidates))
    if targeted and any(hit._access_restricted for hit in hits.values()):
        raise WebError('OFFICIAL_ACCESS_RESTRICTED')
    checked = []
    for hit, (publisher, alias) in zip(candidates, publisher_ids, strict=True):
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
    if publisher_id and not checked and rejected_identity and not matched_history:
        # An explicitly targeted follow retries when every candidate fails identity checks.
        raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
    unique = {}
    for hit in checked:
        key = hit.source_key()
        previous = unique.get(key)
        if previous is None or (previous.read_status != 'readable' and hit.read_status == 'readable'):
            unique[key] = hit
    result = WeChatResults(items=list(unique.values()))
    result._matched_history = matched_history
    return result
