"""Recover one missing slice of a fully displaced, verified VSB notice list."""
import asyncio
from datetime import date, datetime
import hashlib
import re
from urllib.parse import urlsplit

from baoyan.web_sources import WebError

from . import reader, title_alerts
from .following import SHANGHAI

_NUMERIC_DETAIL = re.compile(r'(/info/\d+/)\d+\.html?')


def _second(page):
    # VSB can number archives backwards. Never fabricate the next path.
    base = page['url']
    uri = urlsplit(base)
    family = re.fullmatch(r'(/[\w/-]+)(\.html?)', uri.path)
    if not family or uri.scheme != 'https':
        return
    url = page['_discovery'].get('second_page', '')
    if re.fullmatch(re.escape('https://' + uri.netloc + family[1]) + r'/[1-9]\d{0,2}' + re.escape(family[2]), url):
        return url


def _read(url):
    def refuse(_):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')
    domains = (urlsplit(url).hostname,)
    content = reader.download(url, domains, max_bytes=524288, check_redirect=refuse)
    mime = content[1].lower()
    if (content[0] != url or mime.partition(';')[0].strip() != 'text/html'
            or 'pdf' in mime or content[2].lstrip().startswith(b'%PDF')):
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
    return reader.direct_read(url, domains, downloaded=content, attachments=False)


async def additional(job, page, links):
    from .service import compact, check_follow_owner
    follow, usage = job['_follow'], job['usage']
    index = follow.get('listings', {}).get(page['url'], {})
    known = set(index.get('known', ()))
    # A timeout reading the archive must not turn today's first page into
    # proof that the gap vanished. Retry once, only for the same transition
    # from a complete baseline to exactly the same first page.
    retry = index.pop('archive_retry', None)
    if retry and known == {r['url'] for r in links}:
        known = set(index['baseline'])
    else:
        retry = None
    if (not follow.get('background') or follow.get('overflow')
            or not follow.get('since') or not index.get('registered') or not known or index.get('waiting')
            or index.get('pending_reissues') or page.get('text_truncated') or job['warnings'] or not links
            or not known.intersection(index.get('registered_marks', {}))
            or usage['fetch_requests'] + len(links) + 2 > job['request']['criteria']['max_pages']):
        return {}
    previous = known | set(index['baseline'])
    live = {r['url'] for r in links}
    if previous.intersection(r['url'] for r in page['_discovery']['links']):
        return {}
    pivot = _second(page)
    if not pivot:
        return {}
    start, end = (datetime.fromisoformat(follow[f]).astimezone(SHANGHAI).date().isoformat()
                  for f in ('since', 'cutoff'))
    columns = set()
    for url in previous | live:
        m = _NUMERIC_DETAIL.fullmatch(urlsplit(url).path)
        if not m or urlsplit(url).netloc != urlsplit(page['url']).netloc:
            return {}
        columns.add(m[1])
    marks = [title_alerts.registered_mark(page, r['url'], follow) for r in links]
    limit = min(3, job['request']['criteria']['max_pages'] - usage['fetch_requests'] - len(links) - 1)
    if len(columns) != 1 or not all(m and start < m[0] <= end for m in marks):
        return {}
    signature = hashlib.sha256(repr((follow['since'], pivot, page['title'], sorted(known),
                                     [r['url'] for r in links], marks)).encode()).hexdigest()
    if retry and signature != retry:
        return {}
    check_follow_owner(job)
    usage['fetch_requests'] += 1
    try:
        other = await asyncio.wait_for(asyncio.to_thread(_read, pivot), timeout=4)
    except (TimeoutError, WebError, ValueError, RecursionError) as error:
        code = error.code if isinstance(error, WebError) else 'OFFICIAL_CONTENT_UNAVAILABLE'
        if isinstance(error, TimeoutError):
            code = 'OFFICIAL_CONNECTION_FAILED'
        if not retry and known == set(index['baseline']) and code in ('OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_HTTP_ERROR'):
            index['archive_retry'] = signature
        job['warnings'].append(code)
        return {}
    check_follow_owner(job)
    meta = other['_discovery']
    if (other['url'] != pivot or meta.get('first_page') != page['url'] or meta['kind'] != 'section'
            or meta.get('warnings') or other.get('text_truncated') or other['title'] != page['title']
            or compact(follow['school'] + follow['department']) not in meta.get('identity_text', '')):
        return {}
    # Prove continuity via one unchanged, previously recorded baseline entry.
    # Only the rows before it and strictly newer than the watermark qualify.
    view = dict(other, _discovery=dict(meta, first_page=None))
    newest = min(m[0] for m in marks)
    candidates = {}
    for row in meta['links']:
        if row['role'] != 'detail':
            continue
        url = row['url']
        match = _NUMERIC_DETAIL.fullmatch(urlsplit(url).path)
        mark = title_alerts.registered_mark(view, url, follow)
        if not mark or not match or match[1] not in columns:
            break
        if url in previous:
            if (url in known and mark == index.get('registered_marks', {}).get(url)
                    and mark[0] <= start and candidates):
                return candidates
            break
        if not start < mark[0] <= newest or url in live or len(candidates) == limit:
            break
        newest = mark[0]
        candidates[url] = mark
    return {}


def confirm(source, url, follow, mark):
    from .service import compact
    if not source.get('_discovery', {}).get('publication_text'):
        return None
    if not isinstance(mark, list) or len(mark) != 2 or not isinstance(mark[0], str):
        return None
    try:
        day = date.fromisoformat(mark[0])
    except ValueError:
        return None
    issuer = compact(follow['school'] + follow['department'])
    title = compact(source['title']).removesuffix('-' + issuer).removesuffix('|' + issuer)
    if (hashlib.sha256(title.encode()).hexdigest() == mark[1]
            and title_alerts._confirmed_detail(source, url, title, day, issuer)):
        return title, day
