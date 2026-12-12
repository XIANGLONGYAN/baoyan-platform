from contextvars import ContextVar
"""Read a bounded set of candidate university pages for cross-source search."""
import asyncio
import re
from urllib.parse import urlsplit

from baoyan.modules.official_notices.discovery import SECTION, inspect_text, pdf_target
from baoyan.modules.official_notices.service import CUE
from baoyan.modules.official_notices.reader import direct_read
from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url

DOMAINS = DEFAULT_DOMAINS
MAX_PAGES = 3
# Workflow owns a wall-clock budget; legacy endpoints retain their page default.
WORKFLOW_READ_ALL = ContextVar("workflow_read_all_official", default=False)
WORKFLOW_ORIGINAL_QUERY = ContextVar("workflow_original_official_query", default=False)
# The source router allows 48s. Leave time for cancellation, filtering and serialization.
NOTICE_TOTAL_SECONDS = 40
NOTICE_PAGE_SECONDS = 18
URL_PATTERN = re.compile(r'https?://[^\s<>"\'，。！？；、]+', re.I)
INSTITUTION = re.compile(r'[\u3400-\u9fff]{2,24}?(?:大学(?!生)|理工学院|研究院|研究所)')
DEPARTMENT = re.compile(r'[\u3400-\u9fff]{2,22}?(?:学院|学部|学系)')
YEAR = re.compile(r'(?<![0-9])20[0-9]{2}(?![0-9])')
LEADING = re.compile(
    r'^(?:(?:请问|请|帮我|为我|搜索|搜一下|查询|查找|查一下|查|找|看看|想了解|我想|来自|关于|'
    r'在|从|浏览器(?:中|里|上)?|官网|官方网站|学校|今年|去年|明年|最近|有哪些|以及|与|和|20[0-9]{2}年?)\s*)+'
)
TOPICS = (
    (r'夏令营', r'夏令营'),
    (r'预推免|推免|推荐免试', r'预推免|推免|推荐免试|免试攻读'),
    (r'招生|简章|名额', r'招生|招收|录取|接收.*研究生|名额'),
    (r'面试|面经|复试|笔试', r'面试|复试|笔试|考核'),
    (r'导师|师资|教师|课题组|主页', r'导师|师资|教师|课题组|研究方向|个人主页'),
)
DETAIL_TERMS = re.compile(r'报名|申请|时间|截止|截至|条件|流程|要求|方式|安排|研究方向|招生')
LIST_PATH = re.compile(r'/search(?:[/.]|$)|/(?:list\d*|more|p\d+)\.(?:html?|aspx?)$', re.I)
INDEX_PATH = re.compile(r'/index(?:_\d+)?\.(?:html?|aspx?)$', re.I)
REPOST = re.compile(r'转载|转发|转自|摘自')
BLOCKED = {'OFFICIAL_ADDRESS_BLOCKED', 'OFFICIAL_REDIRECT_BLOCKED', 'OFFICIAL_URL_REQUIRED'}
# Confirmed institutional domains from the universities' own sites.
SCHOOL_DOMAINS = {
    '天津大学': 'tju.edu.cn',
    '上海交通大学': 'sjtu.edu.cn',
    '华东理工大学': 'ecust.edu.cn',
}


def query_scope(query, *, explicit=False):
    cleaned = LEADING.sub('', query.strip()).strip()
    school = INSTITUTION.search(cleaned)
    remaining = cleaned
    if school:
        query_after_school = re.sub(r'^(?:的|下设的)\s*', '', cleaned[school.end():].strip())
        department = DEPARTMENT.match(query_after_school)
        tail = query_after_school[department.end():] if department else cleaned[school.end():]
        remaining = cleaned[:school.start()] + ' ' + tail
    else:
        department = DEPARTMENT.match(cleaned)
        if department:
            remaining = cleaned[department.end():]
    topic_patterns = [pattern for cue, pattern in TOPICS if re.search(cue, query)]
    if not topic_patterns and explicit:
        topic_patterns = [r'.']
    elif not topic_patterns:
        topic_patterns = [r'公告|通知|招生|推免|夏令营|教师|科研|研究方向']
    return (
        school.group() if school else '',
        department.group() if department else '',
        re.compile('|'.join(topic_patterns)), remaining,
    )


def portal(url, title):
    path = urlsplit(url).path
    heading = re.split(r'\s*(?:[|｜]| - | — )\s*', title.strip(), maxsplit=1)[0]
    return (
        path in ('/', '/index.htm', '/index.html')
        or bool(LIST_PATH.search(path))
        or bool(INDEX_PATH.search(path) and SECTION.fullmatch(heading))
    )


def section_heading(title):
    # The CMS may append a publisher or a site-version label to the section name.
    heading = re.split(r'[-|｜—]', title, maxsplit=1)[0].strip()
    return bool(re.fullmatch(
        r'(?:(?:面向学生的|培养|招生|学院|学生|教务|新闻|研究生|本科生|重要|最新)?'
        r'(?:通知|通告|公告|公示){1,2}(?:栏目|列表|栏)?|招生信息)', heading
    ))


async def read_notice_candidates(urls, topic, deadline):
    pending = list(urls)
    attempted = set()
    pages = []
    sections = {}
    while pending and (WORKFLOW_READ_ALL.get() or len(attempted) < MAX_PAGES):
        url = pending.pop(0)
        if url in attempted:
            continue
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            pages.append(WebError('OFFICIAL_READ_TIMEOUT'))
            break
        attempted.add(url)
        try:
            page, method = await asyncio.wait_for(read_candidate(url), min(remaining, NOTICE_PAGE_SECONDS))
        except TimeoutError:
            pages.append(WebError('OFFICIAL_READ_TIMEOUT'))
            continue
        except WebError as error:
            pages.append(error)
            continue
        discovery = page.get('_discovery') or {}
        heading = page.get('article_heading') or ''
        if (discovery.get('kind') in ('home', 'section') or
                (section_heading(page['title']) and (not heading or is_site_label(heading, page.get('site_name')) or section_heading(heading)))):
            links = [(link['label'], official_url(link['url'], DOMAINS)) for link in
                     (page.get('links') or discovery.get('links', []))]
            observed = [href for label, href in sorted(links, key=lambda pair: not bool(topic.search(pair[0])))
                        if href and urlsplit(href).netloc == urlsplit(page['url']).netloc
                        and NOTICE_TITLE.search(label) and not section_heading(label) and not portal(href, label)]
            if discovery.get('kind') == 'section' or section_heading(page['title']):
                for href in observed:
                    sections[href] = page['url']
            pending[:0] = list(dict.fromkeys(observed))
            continue
        if url in sections and urlsplit(page["url"]).netloc == urlsplit(sections[url]).netloc:
            page = dict(page, verified_section=sections[url])
        pages.append((page, method))
    return pages


def competing_school(title, school):
    if REPOST.search(title):
        return True
    named = INSTITUTION.findall(LEADING.sub('', title))
    if len(named) > 1 and re.search(r'汇总|排名|对比|合集|盘点', title):
        return True
    return bool(school and named and school not in named[0])


def institution_domain(url):
    return '.'.join((urlsplit(url).hostname or '').lower().split('.')[-3:])


def is_site_label(value, site_name):
    return (value == site_name or value in {'通知公告', '研究生院', '官网', '新闻中心', '招生网'}
            or re.fullmatch(r'[㐀-鿿]{1,40}(?:大学|学院|学部|系|研究生院|研究院|研究所|官网|通知公告|新闻中心|招生网)', value))


def split_site_labels(title, site_name):
    labels = []
    for match in reversed(list(re.finditer(r'\s*[-|｜—]+\s*([^-|｜—]+)', title))):
        label = match[1].strip()
        if not is_site_label(label, site_name):
            break
        labels.append(label)
        title = title[:match.start()].strip()
    return title, labels


def notice_invitation(page, labels, school, department):
    # Infer identities only from issuer metadata; article subjects and search terms
    # can name a different institution. A known domain can supply the school.
    domain = institution_domain(page['url'])
    known = next((name for name, host in SCHOOL_DOMAINS.items() if host == domain), '')
    article_url = urlsplit(page['url'])
    verified_site = article_url.hostname == 'me.sjtu.edu.cn' and article_url.path.startswith('/YanJS/')
    unit_label = '上海交通大学机械与动力工程学院' if verified_site else ''
    for label in [page.get('site_name') or '', *labels, unit_label]:
        issuer = re.sub(r'\s+', '', label)
        named = INSTITUTION.match(issuer)
        university = named.group() if named else known
        unit = issuer[len(university):] if named else issuer
        if not university or (known and university != known) or (school and school != university):
            continue
        if not DEPARTMENT.fullmatch(unit) or (department and unit != department):
            continue
        return dict(kind='notice', school=university, department=unit, label=university+' · '+unit,
                    source_url=page.get('verified_section',''))


def school_owns_page(page, school):
    if not school:
        return True
    domain = institution_domain(page['url'])
    verified_domain = SCHOOL_DOMAINS.get(school)
    if verified_domain and domain != verified_domain:
        return False
    if verified_domain and school in re.sub(r'\s+', '', page['title'] + page['text']):
        return True
    site_name = re.sub(r'\s+', '', page.get('site_name') or '')
    if any(label.startswith(school) for label in re.split(r'[|｜·—]', site_name)):
        return True
    # University CMS templates often put the issuing unit after the article title.
    if any(re.fullmatch(re.escape(school) + r'(?:[㐀-鿿]{1,24}(?:学院|学部|系|研究院|研究生院))?', label)
           for label in page.get('site_labels', ())):
        return True
    # A footer or header counts only when it identifies its issuing institution.
    # A reference in article text or a school listed among partner links does not.
    publisher = page.get('publisher_text') or ''
    return bool(re.search(r'(?:版权所有|网站主办|主办单位|主办方|主办)\s*[：:]?\s*' + re.escape(school), publisher))


def department_owns_page(page, department, school):
    if not department:
        return True
    title = page['title']
    titled_department = DEPARTMENT.search(re.sub(r'\s+', '', title))
    if titled_department:
        return department in titled_department.group()
    for label in page.get('site_labels', ()):
        prefix = label.removesuffix(department)
        if label.endswith(department) and (prefix == school or (not school and INSTITUTION.fullmatch(prefix))):
            return True
    name = re.escape(department)
    site_name = re.sub(r'\s+', '', page.get('site_name') or '')
    if department in site_name:
        return True
    publisher = page.get('publisher_text') or ''
    registered_school = (r'(?:' + re.escape(school) + r'\s*)?') if school else ''
    if re.search(r'(?:版权所有|网站主办|主办单位|主办方|主办)\s*[：:]?\s*' + registered_school + name, publisher):
        return True
    text = page['text']
    # A contact-table row does not establish who published or hosts the event.
    return bool(
        re.search(name + r'[ \t]*(?:负责解释|发布|主办|组织|举办|承办|开展)', text)
        or re.search(name + r'(?:拟|将)(?:于[0-9一二三四五六七八九十年月日至到\-—]{1,24})?(?:组织|举办|主办)', text)
        or re.search(r'(?m)^\s*' + name + r'[ \t]*(?:研究生)?(?:招生办|教务办|教学办|学工办|办公室)(?:公室)?[ \t]*$', text)
        or re.search(r'(?m)^\s*' + name + r'[ \t]*\n\s*20[0-9]{2}年[0-9]{1,2}月[0-9]{1,2}日', text)
    )


def excerpt_from(page, school, department, topic, *, allow_title_evidence=False):
    title, text = page['title'], page['text']
    if competing_school(title, school) or REPOST.match(text.lstrip('【[\t\n ')) or not school_owns_page(page, school):
        return ''
    if not department_owns_page(page, department, school):
        return ''
    if not topic.search(text) and not topic.search(title):
        return ''
    candidates = []
    for part in re.split(r'(?<=[。！？；])|\n', text[:12_000]):
        part = part.strip()
        if len(part) < 12 or part == title.strip():
            continue
        relevant = bool(topic.search(part))
        concrete = bool(DETAIL_TERMS.search(part))
        if relevant or (concrete and topic.search(title)):
            candidates.append((relevant + 2 * concrete, part))
    if candidates:
        return max(candidates, key=lambda candidate: candidate[0])[1][:260]
    return text.strip()[:260] if allow_title_evidence and topic.search(title) else ''


async def read_candidate(url):
    from .browser import is_unavailable_page, read_in_browser

    document_url = pdf_target(url) or url
    if not official_url(document_url, DOMAINS):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')
    if not urlsplit(document_url).path.lower().endswith('.pdf'):
        try:
            page = await asyncio.wait_for(read_in_browser(url), timeout=18)
            if is_unavailable_page(page['title'], page['text']) or len(page['text'].strip()) < 25:
                raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
            final_url = official_url(page.get('url'), DOMAINS)
            if not final_url:
                raise WebError('OFFICIAL_REDIRECT_BLOCKED')
            return {**page, 'url': final_url}, 'browser'
        except WebError as error:
            if error.code in BLOCKED:
                raise
        except TimeoutError:
            pass
    try:
        page = await asyncio.wait_for(
            asyncio.to_thread(direct_read, document_url, DOMAINS), timeout=12,
        )
        if is_unavailable_page(page['title'], page['text']):
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        return page, 'official_reader'
    except TimeoutError as error:
        raise WebError('OFFICIAL_CONNECTION_FAILED') from error


NOTICE_TITLE = re.compile(
    r'通知|公告|通告|招生简章|报名|公示|拟录取|遴选|工作安排|实施办法'
    + rf'|(?:{CUE}|复试).*?(?:办法|简章|细则|安排|方案|指南|须知|章程|名单|要求|流程|计划)'
)
NEWS_TITLE = re.compile(r'(?:顺利|成功|圆满)?(?:召开|举行|举办|落幕|结束)(?:会议|大会|仪式|活动)?$')
PROFILE_TITLE = re.compile(r'个人主页|教师主页|教师简介|导师简介|师资介绍')


FACULTY_SCOPE = ContextVar("workflow_faculty_direction", default=None)


def faculty_direction(goal):
    direction = goal.get('direction', {}).get('value')
    if isinstance(direction, str) and direction.strip():
        return direction.strip()
    focus = goal.get('focus', {}).get('value')
    for clause in re.split(r'[；;,，。]', focus if isinstance(focus, str) else ''):
        match = re.search(r'([A-Za-z][A-Za-z0-9 +/.-]{1,55}|[\u4e00-\u9fff]{2,18})(?:相关|方向)', clause.strip())
        if match:
            return match[1].strip()
    return ''


def direction_terms(direction):
    terms = [direction]
    if re.search(r'\bAI\b|人工智能', direction, re.I):
        terms += ['人工智能', '机器学习']
    return list(dict.fromkeys(terms))


def directory_excerpt(title, text, department, direction):
    if not department or not direction or not re.search(r'导师|师资|教师', title):
        return ''
    for row in text.splitlines():
        if department in row and any(term.casefold() in row.casefold() for term in direction_terms(direction)):
            return row.strip()[:260]
    return ''


def faculty_excerpt(site_title, text, school, department):
    """Recognize an institution's faculty template, not mentions in a CV or related links."""
    if not school or not re.search(r'[-—|｜]\s*' + re.escape(school) + r'(?:教师|师资|学者)?个人主页\s*$', site_title):
        return ''
    field = re.search(r'(?m)^[ \t]*(?:所在单位|单位|所属学院|所在学院|所在院系)\s*[:：]?\s*\[?([㐀-鿿]{2,40}(?:学院|学部|系))\]?(?:\([^\n)]*\))?[ \t]*$', text)
    if not field:
        return ''
    unit = field[1].removeprefix(school)
    if department and department != unit:
        return ''
    section = re.search(r'(?m)^\s*研究方向[ \t：:]*\n((?:[·•▪][^\n]+\n?){1,8})', text[field.end():])
    if not section:
        return ''
    return (unit + ' · 研究方向：' + '；'.join(line.lstrip('·•▪').strip() for line in section[1].splitlines()))[:260]


def faculty_bio(title, text, school, department):
    if not school or not department or not re.search(r'个人简介|教师简介|导师简介|个人介绍', title):
        return None
    intro = text.strip()[:650]
    name = re.match(r'([㐀-鿿]{2,4}?)(?:副教授|教授|研究员)[，、,。]', intro)
    if not name or not re.search(re.escape(school + department) + r'(?:副教授|教授|研究员)', intro[:220]):
        return None
    return name[1], intro[:260]


async def search_official(owner, query, *, notices_only=False):
    """Share public search while retaining the owner-bound adapter interface."""
    deadline = asyncio.get_running_loop().time() + NOTICE_TOTAL_SECONDS
    explicit_urls = URL_PATTERN.findall(query)
    question = URL_PATTERN.sub(' ', query)
    school, department, topic, remaining = query_scope(question, explicit=bool(explicit_urls))
    requested_years = set(YEAR.findall(question))
    notice_terms = []
    if notices_only:
        remaining = YEAR.sub(' ', remaining)
        remaining = re.sub(r'官方公告|通知公告|公告|通知|(?<=\s)年', ' ', remaining)
        for term in re.findall(r'[^\s，、,]+', remaining):
            # Preserve literal context, especially the distinct pre-admission stage.
            pattern = re.sub(r'(?<!预)(?:推荐免试|推免)', '(?:推荐免试|推免)', re.escape(term))
            notice_terms.append(re.compile(pattern))
        topic = re.compile('|'.join(term.pattern for term in notice_terms)) if notice_terms else NOTICE_TITLE
    if explicit_urls:
        hits = [
            {'url': url.rstrip('.,!?;)]}'), 'title': ''}
            for url in explicit_urls
        ]
    else:
        web = NativeWeb(NativeSettings.from_env(), domains=DOMAINS)
        try:
            if WORKFLOW_ORIGINAL_QUERY.get():
                hits = await asyncio.wait_for(web.search(query, original_query=True), timeout=14)
            else:
                hits = await asyncio.wait_for(web.search((query[:120] + ' 官方公告') if notices_only else query[:128]), timeout=14)
        except TimeoutError as error:
            raise WebError('OFFICIAL_SEARCH_TIMEOUT') from error
    faculty_search = bool(school and not notices_only and re.search(r'导师|师资|教师|研究方向|个人主页', question))
    async def read_hits(items):
        return await _read_hits(items, school, department, topic, requested_years, notice_terms,
                                notices_only, explicit_urls, faculty_search, deadline)
    if faculty_search and not explicit_urls:
        first_error = None
        primary = []
        context = FACULTY_SCOPE.get()
        direction = context[2] if context and context[:2] == (school, department) else ''
        try:
            primary = await read_hits(hits)
            if primary and (not direction or any(
                term.casefold() in item.get('excerpt', '').casefold()
                for item in primary for term in direction_terms(direction)
            )):
                return primary
        except WebError as error:
            if error.code != 'OFFICIAL_CONTENT_UNAVAILABLE':
                raise
            first_error = error
        # A school-wide programme directory can carry department-specific staff and research fields.
        if direction:
            query_parts = [school, department, direction, '导师名单 研究方向']
            if '人工智能' in direction_terms(direction) and '人工智能' not in direction:
                query_parts.append('人工智能')
            seconds = deadline - asyncio.get_running_loop().time()
            if seconds > 1:
                try:
                    directory_hits = await asyncio.wait_for(web.search(' '.join(query_parts)[:128]), min(8, seconds))
                    directory_hits = [hit for hit in directory_hits if re.search(r'一览|名单|名录|导师库|师资队伍', hit['title'])]
                    seconds = deadline - asyncio.get_running_loop().time()
                    if directory_hits and seconds > 1:
                        result = await asyncio.wait_for(read_hits(directory_hits[:MAX_PAGES]), seconds)
                        if result:
                            urls = {item['url'] for item in result}
                            return result + [item for item in primary if item['url'] not in urls]
                except TimeoutError:
                    pass
                except WebError as error:
                    if error.code in BLOCKED:
                        raise
        if primary:
            return primary
        # Search for alternative faculty pages rather than retrying a blocked page.
        subject = re.sub(r'教师主页|个人主页|研究方向|导师|师资|教师|介绍|简介|推荐|名单|教授', ' ', remaining).strip()
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining > 1:
            prior_urls = {official_url(item['url'], DOMAINS) for item in hits}
            try:
                faculty_host = None
                if department:
                    sites = await asyncio.wait_for(web.search(f'{school} {department} 学院官网'[:128]), min(6, remaining))
                    faculty_host = next((urlsplit(hit['url']).hostname for hit in sites
                        if official_url(hit['url'], DOMAINS) and school + department in hit['title']), None)
                detail_query = ' '.join(filter(None, (school, department, subject, '教授 研究方向',
                    'site:' + faculty_host if faculty_host else '博士生导师 个人简介')))
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise TimeoutError
                alternatives = await asyncio.wait_for(web.search(detail_query[:128]), min(8, remaining))
                alternative_hits = [item for item in alternatives if official_url(item['url'], DOMAINS) not in prior_urls]
                remaining = deadline - asyncio.get_running_loop().time()
                if alternative_hits and remaining > 0:
                    alternative_hits.sort(key=lambda item: not bool(re.search(
                        r'教师|师资|导师|教授|个人简介|团队成员|研究人员', item['title'])))
                    result = await asyncio.wait_for(read_hits(alternative_hits[:MAX_PAGES]), remaining)
                    if result:
                        return result
            except TimeoutError:
                raise WebError('OFFICIAL_READ_TIMEOUT') from None
        if first_error:
            raise first_error
        return []
    return await read_hits(hits)


async def _read_hits(hits, school, department, topic, requested_years, notice_terms,
                     notices_only, explicit_urls, faculty_search, deadline):
    candidates = {}
    for hit in hits:
        url = official_url(hit['url'], DOMAINS)
        title = hit['title']
        if not url or (not explicit_urls and portal(url, title) and not (notices_only and section_heading(title))) or competing_school(title, school):
            continue
        if school in SCHOOL_DOMAINS and institution_domain(url) != SCHOOL_DOMAINS[school]:
            continue
        score = 2 * bool(topic.search(title)) + 2 * bool(requested_years.intersection(YEAR.findall(title)))
        score += sum(bool(name and name in title) for name in (school, department))
        if notices_only:
            score += 5 * bool(NOTICE_TITLE.search(title)) + sum(bool(term.search(title)) for term in notice_terms)
            if section_heading(title):
                score -= 12
            if PROFILE_TITLE.search(title):
                continue
        candidates.setdefault(url, score)
    selected = sorted(candidates, key=candidates.get, reverse=True)
    if not WORKFLOW_READ_ALL.get(): selected = selected[:MAX_PAGES]
    if explicit_urls and not selected:
        raise WebError('OFFICIAL_URL_REQUIRED')
    if notices_only:
        pages = await read_notice_candidates(selected, topic, deadline)
    else:
        pages = await asyncio.gather(*(read_candidate(url) for url in selected), return_exceptions=True)
    results = []
    seen = set()
    blocked = False
    for item in pages:
        if isinstance(item, WebError):
            blocked = True
            continue
        if isinstance(item, BaseException):
            raise item
        page, method = item
        site_title, text = page['title'], page['text']
        title = page.get('article_heading') or site_title
        cleaned_title, site_labels = split_site_labels(site_title, page.get('site_name'))
        if notices_only:
            if not page.get('article_heading') or is_site_label(title, page.get('site_name')):
                title = cleaned_title
        elif (topic.search(site_title) and not topic.search(title)) or (YEAR.search(site_title) and not YEAR.search(title)):
            title = site_title
        if requested_years:
            article_years = set(YEAR.findall(title)) or set(YEAR.findall(text[:1200]))
            if requested_years.isdisjoint(article_years):
                continue
        for heading in (site_title, title):
            if heading.strip():
                text = text.removeprefix(heading.strip() + '\n')
        url = official_url(page['url'], DOMAINS)
        if not url or url in seen or portal(url, title):
            continue
        kind = (page.get('_discovery') or inspect_text(url, title, text)).get('kind')
        if kind in ('home', 'section'):
            continue
        if notices_only:
            if not NOTICE_TITLE.search(title) or PROFILE_TITLE.search(title) or (NEWS_TITLE.search(title) and not re.search(r'报名(?:即将|即刻|即日|将于[0-9一二三四五六七八九十年月日号时分点：:./ -]{0,30})?结束$', title)):
                continue
            if not all(term.search(title) or term.search(text) for term in notice_terms):
                continue
        excerpt = ''
        if faculty_search:
            context = FACULTY_SCOPE.get()
            if context and context[:2] == (school, department) and (school_owns_page(page, school) or (school in title and institution_domain(url) in context[3])):
                excerpt = directory_excerpt(title, text, department, context[2])
            excerpt = excerpt or faculty_excerpt(site_title, text, school, department)
            bio = faculty_bio(title, text, school, department)
            if bio:
                name, excerpt = bio
                title = name + ' · ' + department
        excerpt = excerpt or excerpt_from(
            {**page, 'title': title, 'site_labels': site_labels, 'text': text},
            school, department, topic, allow_title_evidence=notices_only,
        )
        if excerpt:
            seen.add(url)
            results.append({
                'platform': 'official',
                'title': title or '院校官网原文',
                'url': url,
                'excerpt': excerpt,
                'read_status': 'readable',
                'retrieval_method': method,
                'match_text': text[:12_000],
                'read_text': text if WORKFLOW_READ_ALL.get() else '',
                'text_truncated': page.get('text_truncated') is True or (not WORKFLOW_READ_ALL.get() and len(text)>12_000),
                'invitation': notice_invitation(page, site_labels, school, department),
            })
    if blocked and not results:
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
    return results


async def search_official_fallback(owner, query, *, original_query):
    token = WORKFLOW_ORIGINAL_QUERY.set(original_query)
    try:
        return await search_official(owner, query)
    finally:
        WORKFLOW_ORIGINAL_QUERY.reset(token)
