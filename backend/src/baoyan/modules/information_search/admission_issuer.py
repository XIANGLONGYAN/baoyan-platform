"""Confirm the issuer of read admission notices on previously unknown university domains."""
import asyncio
import re
from urllib.parse import urlsplit

from baoyan.web_sources import WebError, official_url

_ROOT = re.compile(r'[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.edu\.cn')
_ADMISSION = re.compile('推免|推荐免试|免试攻读|夏令营|暑期研学营')
_SPACE = re.compile(r'[\s\u200b\ufeff]+')


def _campus_matches(domain, school):
    from bs4 import BeautifulSoup
    from .official import DOMAINS, PUBLISHER_PREFIX, download

    home = f'https://www.{domain}/'

    def verify(url):
        if not url.startswith(home) or not official_url(url, DOMAINS):
            raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    final, mime, raw = download(home, DOMAINS, check_redirect=verify)
    verify(final)
    if 'html' not in mime.lower():
        return False
    tree = BeautifulSoup(raw, 'html.parser')
    title = _SPACE.sub('', tree.title.get_text(strip=True)) if tree.title else ''
    if title == school:
        return True
    # A bilingual title needs a second signal identifying the publisher.
    if not re.fullmatch(re.escape(school) + r'[-|｜—·]?[a-zA-Z]{4,100}', title):
        return False
    for footer in tree.select('footer,[role=contentinfo],.copyright,#copyright'):
        if not footer.find_parent(['article', 'main', 'aside', 'template']) and re.search(
                PUBLISHER_PREFIX + re.escape(school), footer.get_text(' ', strip=True), re.I):
            return True
    return False


async def confirm_missing_issuers(pages, school, deadline):
    """Corroborate at most two campus roots, never following a link in an article."""
    from .official import SCHOOL_DOMAINS, competing_school, institution_domain, school_owns_page

    if not school or school in SCHOOL_DOMAINS or not school.endswith('大学'):
        return pages
    pending = {}
    for index, item in enumerate(pages):
        if isinstance(item, BaseException):
            continue
        page, method = item
        url = page['url']
        if method not in ('browser', 'official_reader') or not official_url(url):
            continue
        domain = institution_domain(url)
        if not _ROOT.fullmatch(domain) or domain in SCHOOL_DOMAINS.values():
            continue
        if re.search(r'/search(?:[./]|$)', urlsplit(url).path, re.I):
            continue
        title = _SPACE.sub('', page.get('article_heading') or page['title'])
        if (school not in title or not _ADMISSION.search(title) or competing_school(title, school)
                or competing_school(page['title'], school) or not page['text'].strip()):
            continue
        if school_owns_page(page, school):
            return pages
        pending.setdefault(domain, []).append(index)

    budget = min(4, deadline - asyncio.get_running_loop().time())
    if not pending or budget <= 0:
        return pages

    async def check(domain):
        try:
            return await asyncio.wait_for(asyncio.to_thread(_campus_matches, domain, school), budget)
        except (TimeoutError, OSError, ValueError):
            return False

    domains = list(pending)[:2]
    checks = await asyncio.gather(*(check(domain) for domain in domains))
    updated = list(pages)
    for domain, verified in zip(domains, checks, strict=True):
        if verified:
            for index in pending[domain]:
                page, method = pages[index]
                updated[index] = {**page, '_admissions_issuer': (school, page['url'])}, method
    return updated
