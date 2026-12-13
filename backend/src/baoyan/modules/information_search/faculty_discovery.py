"""Search a campus's public staff list without guessing departments or profile paths."""
import asyncio
import re
from urllib.parse import urlsplit

from baoyan.modules.official_notices.reader import direct_read
from baoyan.web_sources import DEFAULT_DOMAINS, WebError, official_url
from .browser import is_unavailable_page
from .department_alias import _abbreviates, resolve_department_alias
from .official import (SCHOOL_DOMAINS, _FACULTY_UNIT, competing_school, direction_matches,
                       institution_domain)

_ROLE = r'(?:特聘|长聘|副|助理)?(?:教授|研究员|讲师)'
_RESEARCH = re.compile('主要从事|研究方向[：:]|主要研究|研究领域[：:]|致力于|研究兴趣|研究工作|研究重点|课题组从事')
_PROFILE_HOST = {'faculty', 'teachers', 'teacher', 'person', 'facultyhome'}
_ROSTER = re.compile(r'导师.{0,10}(?:信息一览表|名录|名单|一览表)')
_INTRO = re.compile('学院概况|学院简介|院系概况|学院介绍|欢迎词|院系设置|学院一览|组织机构|学院设置')


def _profile_site(url, domain):
    return (urlsplit(url).hostname or '') in {host + '.' + domain for host in _PROFILE_HOST}


def identified_profile(page, school):
    """Require a named faculty-host page, its current unit, a position and a personal bio."""
    domain = SCHOOL_DOMAINS.get(school)
    if not domain or not _profile_site(page['url'], domain):
        return None
    title = re.fullmatch(re.escape(school) + r'[\s·\-—]+([㐀-鿿]{2,4})', page['title'].strip())
    if not title or re.search('学院|大学|研究|教授|教师|团队|个人|师资|名录|简介|导师|新闻|通知', title[1]):
        return None
    name = title[1]
    text = page['text']
    units = list(_FACULTY_UNIT.finditer(text))
    if (len(units) != 1 or not re.search(r'(?m)^[ \t]*' + _ROLE + r'(?:[ \t]+[博硕]士生导师){0,2}[ \t]*$',
                                        text[:units[0].end()+350])
            or is_unavailable_page(page['title'], text)):
        return None
    unit = units[0][1].removeprefix(school)
    bio = re.search(r'(?m)^[ \t]*' + re.escape(name) + r'[，,：:][^\n]{18,}', text[units[0].end():])
    if not bio or re.search('已离职|调离|离退休|已退休|讣告|离岗', text[:1400]) or re.search('曾任|原任', bio[0][:36]):
        return None
    return name, unit, bio[0].strip()


def _current_alias(identity, school, short):
    name, full, bio = identity
    if not _abbreviates(short, full):
        return False
    # Units are labels on the same teacher's campus page. The second label
    # must be a current appointment, never a degree, prior placement or footnote.
    return bool(re.match(re.escape(name) + r'[，,：:]\s*(?:(?:男|女)[，,])?(?:\d{4}年(?:\d{1,2}月)?出生[，,])?'
                         r'(?:现任|现为)?' + re.escape(school + short) + _ROLE + r'(?=[，。；、,\s]|$)', bio))


async def _read_pages(hits, school, deadline):
    pages = []
    remaining = deadline - asyncio.get_running_loop().time()
    if not hits or remaining < 1:
        return pages
    async def read(url):
        page = await asyncio.to_thread(direct_read, url, DEFAULT_DOMAINS, attachments=False)
        if (page['url'] == url and not is_unavailable_page(page['title'], page['text'])
                and not competing_school(page['title'], school)):
            return page
    tasks = [asyncio.create_task(read(url)) for url in hits]
    try:
        await asyncio.wait(tasks, timeout=min(7, remaining))
        for task in tasks:
            if task.done() and not task.cancelled() and task.exception() is None:
                if page := task.result():
                    pages.append(page)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
    return pages


async def campus_pages(web, school, department, direction, deadline, skipped=(), previous=()):
    """Resolve an abbreviation only inside one search. All facts come from live documents."""
    domain = SCHOOL_DOMAINS.get(school)
    if not domain or not department:
        return [], department
    seen = set(skipped)

    async def lookup(q):
        seconds = deadline - asyncio.get_running_loop().time()
        if seconds < 1:
            return []
        try:
            hits = await asyncio.wait_for(web.search(q[:128]), min(5, seconds))
        except (WebError, TimeoutError):
            return []
        rows = {}
        for hit in hits:
            url = official_url(hit.get('url'))
            if (not url or url in seen or institution_domain(url) != domain
                    or competing_school(hit.get('title', ''), school)
                    or re.search(r'\.(?:pdf|zip|docx?|xlsx?)$|/download\.jsp$|/viewer\.html?$', urlsplit(url).path, re.I)):
                continue
            rows[url] = hit.get('title', '')
        return list(rows.items())

    short = len(department) <= 6 and department.endswith('学院')
    profile_query = f'{school} {department} 个人主页 教师简介 研究方向'
    roster_query = f'{school} {department} 教授 名单 师资 校内导师'
    queries = [profile_query, roster_query]
    if short:
        queries.append(f'{school} {department} 简称 学院简介')
    groups = await asyncio.gather(*(lookup(query) for query in queries))
    profiles = [url for url, _ in groups[0] if _profile_site(url, domain)][:3]
    intro = [url for url, title in groups[2] if _INTRO.search(title)][:2] if short else []
    rosters = [url for url, title in groups[1] if school in title and _ROSTER.search(title)][:1]
    urls = list(dict.fromkeys(profiles + intro))
    seen.update(urls)
    pages = [page for page, _ in previous] + await _read_pages(urls, school, deadline)
    details = [(p, identity) for p in pages if (identity := identified_profile(p, school))]
    units = {identity[1] for _, identity in details if _current_alias(identity, school, department)}
    if short and (resolved := resolve_department_alias(school, department, pages)):
        units.add(resolved['department'])
    if len(units) > 1 or any(identity[1] == department for _, identity in details):
        units.clear()
    unit = next(iter(units), department)
    selected = [page for page, (_, college, bio) in details if college == unit and _RESEARCH.search(bio)]
    if direction:
        selected.sort(key=lambda p: not direction_matches(p['text'], direction))
    if selected and (not direction or any(direction_matches(p['text'], direction) for p in selected)):
        return _records(selected, previous), unit
    if rosters and deadline - asyncio.get_running_loop().time() > 1:
        from .faculty_roster import read_roster
        try:
            roster = await asyncio.wait_for(asyncio.to_thread(
                read_roster, rosters[0], school, unit, direction,
            ), min(7, deadline - asyncio.get_running_loop().time()))
            if roster:
                selected.append(roster)
        except (WebError, TimeoutError):
            pass
    if not selected or (direction and not any(direction_matches(p['text'], direction) for p in selected)):
        focus = '机器学习 人工智能' if re.search(r'AI\s*(for\s*Science|4S)', direction, re.I) else direction
        goal = f'教师 {focus} 研究方向 个人主页' if focus else '教授 研究方向 个人主页'
        hits = await lookup(f'{school} {unit} {goal}')
        urls = [url for url, _ in hits if _profile_site(url, domain)][:3]
        for page in await _read_pages(urls, school, deadline):
            identity = identified_profile(page, school)
            if identity and identity[1] == unit and _RESEARCH.search(identity[2]):
                selected.append(page)
    return _records(selected, previous), unit


def _records(selected, previous):
    methods = {page['url']: method for page, method in previous}
    return [(page, methods.get(page['url'], 'official_reader')) for page in selected]
