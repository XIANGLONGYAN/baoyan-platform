"""Resolve personal homepages separately from sources that support a quote."""

import re
from urllib.parse import urlsplit

from baoyan.web_sources import official_url

_DIRECTORY_WORDS = re.compile(r'师资力量|师资队伍|在职教师|教师名录|全体教师|学院概况|通知公告|新闻中心')
_NON_PERSONAL_URL = re.compile(
    r'/(?:index|list)(?:[_.-]\d+)?\.[a-z]+/?$|'
    r'/(?:xwzx|tzgg|xygk|news|events|notices)(?:/|$)|'
    r'/(?:szdw|szll|faculty|staff|teachers?)/(?:qb|index|list|zgj|fgj|qt)(?:\.[a-z]+)?/?$', re.I)


def same_page(left, right):
    a, b = urlsplit(left), urlsplit(right)
    return (a.hostname, a.path.rstrip('/'), a.query) == (b.hostname, b.path.rstrip('/'), b.query)


def homepage_url(value):
    url = official_url(value)
    if url and not _NON_PERSONAL_URL.search(urlsplit(url).path):
        return url
    return None


def name_heading(name, title):
    if not title or _DIRECTORY_WORDS.search(title):
        return False
    for alias in (name.strip(), name.strip().split()[-1]):
        if re.match(r'(?:[一-龥]{2,20}大学\s+)?' + re.escape(alias) + r'(?:\s*(?:[-_|—–｜·（(]|教授|研究员|讲师)|$)', title.strip(), re.I):
            return True
    return False


def personal_homepage(candidate, sources):
    """Use an established personal link or uniquely corroborate it from saved pages."""
    # Explicit fields are set from engine-validated references and independently audited.
    # URL shapes cannot veto a model-verified personal page (including index/list/query URLs).
    explicit = official_url(candidate.get('official_profile') or '')
    if explicit:
        return explicit
    name = candidate['name'].strip()
    if not name:
        return ''
    refs = {quote['source_id'] for key in ('identity_evidence', 'research_evidence')
            for quote in candidate.get(key, ())}
    linked = []
    for source in sources:
        url = homepage_url(source.get('url', ''))
        if (source['id'] in refs and url and name_heading(name, source.get('title', ''))
                and not any(same_page(url, old) for old in linked)):
            linked.append(url)
    return linked[0] if len(linked) == 1 else ''


def repair_intent_homepage(row):
    """Repair the public view of old discovery snapshots without rewriting preferences."""
    if row['origin'] != 'discovery':
        return row
    old = row.get('homepage') or ''
    verified = personal_homepage(row['target'], row.get('sources', ()))
    # Some old records saved the generated homepage again in personal_info.
    # Replace that duplicate only when it is the erroneous directory source.
    preferences = row['preferences']
    personal = preferences.get('personal_info') or {}
    override = personal.get('homepage') or ''
    if old and override and same_page(old, override) and not homepage_url(old):
        preferences = {**preferences, 'personal_info': {**personal, 'homepage': verified}}
    return {**row, 'homepage': verified, 'preferences': preferences,
            'target': {**row['target'], 'official_profile': verified or None}}
