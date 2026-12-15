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


_ARTICLE = re.compile(
    r'新闻|报道|通讯|访谈|专访|荣获|获奖|获评|获批|入选|讲座|论坛|进展|发布|出席|受邀|团[队组]|课题组|'
    r'\b(?:news|awards?|events?|interview|seminar|announcements?)\b', re.I)


def name_heading(name, title):
    if not title or _DIRECTORY_WORDS.search(title) or _ARTICLE.search(title):
        return False
    heading = re.split(r'[-_|—–｜·]', title.strip(), maxsplit=1)[0].strip()
    return bool(re.fullmatch(
        r'(?:[一-龥]{2,20}大学\s+)?' + re.escape(name.strip()) +
        r'\s*(?:教授|副教授|研究员|讲师|老师)?\s*(?:个人主页|教师主页|中文主页|简介)?', heading, re.I))


def profile_source(name, source):
    """Require a profile heading or a personal bio on a generically titled page."""
    title = (source.get('title') or '').strip()
    if _ARTICLE.search(title) or (urlsplit(source['url']).hostname or '').startswith('news.'):
        return False
    if name_heading(name, title):
        return True
    if title in ('资料', '教师简介', '个人资料', '个人主页', '教师主页', '个人简介', '教师信息'):
        return True
    text = source.get('text') or ''
    return (name in text[:500] and bool(re.search(r'个人简介|教育经历|工作经历|个人简历', text))
            and bool(re.search(r'研究方向|研究领域|代表性论文|科研项目', text)))


def personal_homepage(candidate, sources):
    """Use an established personal link or uniquely corroborate it from saved pages."""
    name = candidate['name'].strip()
    if not name:
        return ''
    explicit = official_url(candidate.get('official_profile') or '')
    # A cited URL can support a claim without being a faculty profile.
    if explicit:
        pages = [s for s in sources if s.get('url') and same_page(explicit, s['url'])]
        # Directory links can be independently audited without fetching the target.
        if not pages or any(profile_source(name, s) for s in pages):
            return explicit
    refs = {quote['source_id'] for key in ('identity_evidence', 'research_evidence')
            for quote in candidate.get(key, ())}
    linked = []
    for source in sources:
        url = homepage_url(source.get('url', ''))
        if (source['id'] in refs and url and name_heading(name, source.get('title', '')) and profile_source(name, source)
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
    rejected = any(same_page(old, s['url']) and not profile_source(row['target']['name'], s)
                   for s in row.get('sources', ()) if old and s.get('url'))
    if old and override and same_page(old, override) and (not homepage_url(old) or rejected):
        preferences = {**preferences, 'personal_info': {**personal, 'homepage': verified}}
    return {**row, 'homepage': verified, 'preferences': preferences,
            'target': {**row['target'], 'official_profile': verified or None}}
