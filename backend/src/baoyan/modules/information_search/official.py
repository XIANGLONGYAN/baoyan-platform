from contextvars import ContextVar
"""Read a bounded set of candidate university pages for cross-source search."""
import asyncio
import re
from urllib.parse import urljoin, urlsplit

from baoyan.modules.official_notices.discovery import SECTION, Tree, inspect_text, pdf_target
from baoyan.modules.official_notices.service import CUE
from baoyan.modules.official_notices.reader import direct_read, download
from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, NativeWeb, WebError, official_url
from .admission_documents import (publication_listing, read_publication, safe_publication_hits,
                                  safe_publication_text)
from .campus_admissions import OFFICES as CAMPUS_NOTICE_OFFICES, campus_matches, campus_scope

DOMAINS = DEFAULT_DOMAINS
MAX_PAGES = 3
# Workflow owns a wall-clock budget; legacy endpoints retain their page default.
# A caller that already observed a billing failure must not retry any paid discovery.
WORKFLOW_DIRECT_ONLY = ContextVar("workflow_direct_only", default=False)
WORKFLOW_SEEN_URLS = ContextVar("workflow_seen_official_urls", default=frozenset())
WORKFLOW_READ_ALL = ContextVar("workflow_read_all_official", default=False)
WORKFLOW_ORIGINAL_QUERY = ContextVar("workflow_original_official_query", default=False)
ADMISSION_HTML = ContextVar("workflow_admission_html", default=None)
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
    (r'导师|师资|教师|课题组|主页|研究方向|研发方向', r'导师|师资|教师|课题组|研究方向|研发方向|研究领域|研究兴趣|主要从事|个人主页'),
)
DETAIL_TERMS = re.compile(r'报名|申请|时间|截止|截至|条件|流程|要求|方式|安排|研究方向|研发方向|招生')
LIST_PATH = re.compile(r'/listm?\d*\.psp$|/search(?:[/.]|$)|/ssjgy?\.jsp$|/(?:list\d*|more|p\d+)\.(?:html?|aspx?)$', re.I)
INDEX_PATH = re.compile(r'/index(?:_\d+)?\.(?:html?|aspx?)$', re.I)
REPOST = re.compile(r'转载|转发|转自|摘自')
BLOCKED = {'OFFICIAL_ADDRESS_BLOCKED', 'OFFICIAL_REDIRECT_BLOCKED', 'OFFICIAL_URL_REQUIRED'}
FINAL_PAGE_ERRORS = BLOCKED | {'OFFICIAL_TLS_INVALID', 'OFFICIAL_ACCESS_RESTRICTED'}
UNREADABLE_BROWSER_ERRORS = {'OFFICIAL_CONTENT_UNAVAILABLE', 'OFFICIAL_PAGE_UNREADABLE'}
SHARED_DOWNLOAD_ERRORS = {'OFFICIAL_DNS_FAILED', 'OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_HTTP_ERROR', 'OFFICIAL_REDIRECT_LIMIT'}
# Confirmed institutional domains from the universities' own sites.
SCHOOL_DOMAINS = {
    '云南大学': 'ynu.edu.cn',
    '华中农业大学': 'hzau.edu.cn',
    '山东师范大学': 'sdnu.edu.cn',
    '天津大学': 'tju.edu.cn',
    '上海交通大学': 'sjtu.edu.cn',
    '华东理工大学': 'ecust.edu.cn',
    '南京大学': 'nju.edu.cn',
    '北京邮电大学': 'bupt.edu.cn',
    '中南大学': 'csu.edu.cn',
    '浙江大学': 'zju.edu.cn',
    '复旦大学': 'fudan.edu.cn',
    '东南大学': 'seu.edu.cn',
    '南开大学': 'nankai.edu.cn',
    '南京航空航天大学': 'nuaa.edu.cn',
    '北京航空航天大学': 'buaa.edu.cn',
    '大连理工大学': 'dlut.edu.cn',
    '兰州大学': 'lzu.edu.cn',
    '中国传媒大学': 'cuc.edu.cn',
    '苏州大学': 'suda.edu.cn',
    '西安建筑科技大学': 'xauat.edu.cn',
    '广西大学': 'gxu.edu.cn',
    '新疆大学': 'xju.edu.cn',
    '海南大学': 'hainanu.edu.cn',
    '中国人民大学': 'ruc.edu.cn',
    '厦门大学': 'xmu.edu.cn',
    '太原理工大学': 'tyut.edu.cn',
    '湖南师范大学': 'hunnu.edu.cn',
    '东北师范大学': 'nenu.edu.cn',
    '南昌大学': 'ncu.edu.cn',
    '贵州大学': 'gzu.edu.cn',
    '福建师范大学': 'fjnu.edu.cn',
    '哈尔滨工程大学': 'hrbeu.edu.cn',
    '西南财经大学': 'swufe.edu.cn',
    '河北大学': 'hbu.edu.cn',
    '河南大学': 'henu.edu.cn',
    '江苏大学': 'ujs.edu.cn',
    '四川农业大学': 'sicau.edu.cn',
    '武汉理工大学': 'whut.edu.cn',
    '东北林业大学': 'nefu.edu.cn',
    '上海理工大学': 'usst.edu.cn',
    '暨南大学': 'jnu.edu.cn',
    '中国农业大学': 'cau.edu.cn',
    '吉林大学': 'jlu.edu.cn',
    '北京科技大学': 'ustb.edu.cn',
}


# Public faculty directories verified against the issuing department, not keyword results.
FACULTY_DIRECTORIES = {
    ('中山大学', '材料学院'): (
        'https://materials.sysu.edu.cn/faculty/associate-professor',
        'https://materials.sysu.edu.cn/faculty/associate-professor?page=1',
    ),
    ('厦门大学', '能源学院'): ('https://energy.xmu.edu.cn/szll/jsdw.htm',),
}
# Name-only rosters lack research descriptions. These paths bound the AI-topic
# branch and still have to appear in the live roster and pass the profile read.
FACULTY_TOPIC_SEEDS = {
    'https://energy.xmu.edu.cn/szll/jsdw.htm': frozenset({'/info/1509/17399.htm', '/info/1529/15559.htm'}),
}
DISCOVERY_UNAVAILABLE = {
    'MODEL_NOT_CONFIGURED', 'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE', 'WEB_INVALID_RESPONSE',
    'OFFICIAL_SEARCH_TIMEOUT', 'MODEL_INSUFFICIENT_BALANCE', 'MODEL_QUOTA_OR_AUTH',
}


def query_scope(query, *, explicit=False):
    cleaned = LEADING.sub('', query.strip()).strip()
    school = INSTITUTION.search(cleaned)
    remaining = cleaned
    if school:
        query_after_school = re.sub(r'^(?:的|下设的)\s*', '', cleaned[school.end():].strip())
        department = DEPARTMENT.match(query_after_school)
        if not department and (office := CAMPUS_NOTICE_OFFICES.get(school.group())):
            department = re.match(re.escape(office), query_after_school)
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
        department.group() if department else (campus_scope(school.group(), remaining)
                                                if school and not explicit else ''),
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


ADMISSION_SECTIONS = {'夏令营公示', '预推免公示', '推免公示'}
ADMISSION_SECTION_LINKS = {'招生管理办法公示', '入营名单公示', '结果公示'}


def navigation_only_admissions_section(title, text):
    heading = re.split(r'\s*(?:[|｜]| - | — )\s*', title.strip(), maxsplit=1)[0]
    if (heading not in ADMISSION_SECTIONS or '快速链接' not in text
            or sum(label in text for label in ADMISSION_SECTION_LINKS) < 2):
        return False
    # Direct-reader output retains link URLs and both desktop and mobile menus.
    # Count distinct visible lines so those menus do not turn into article text.
    stripped = re.sub(r'\[([^\[\]]*)\]\([^\n)]*\)', lambda m: m[1].strip(), text)
    lines = {line.strip() for line in stripped.splitlines() if line.strip()}
    return sum(map(len, lines)) <= 600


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
        admission_navigation = navigation_only_admissions_section(page['title'], page['text'])
        if (discovery.get('kind') in ('home', 'section') or admission_navigation or
                (section_heading(page['title']) and (not heading or is_site_label(heading, page.get('site_name')) or section_heading(heading)))):
            links = [(link['label'], official_url(link['url'], DOMAINS)) for link in
                     (page.get('links') or discovery.get('links', []))]
            observed = [href for label, href in sorted(links, key=lambda pair: not bool(topic.search(pair[0])))
                        if href and urlsplit(href).netloc == urlsplit(page['url']).netloc
                        and NOTICE_TITLE.search(label) and not section_heading(label) and not portal(href, label)
                        and (not admission_navigation or (
                            re.search(r'夏令营|推免|推荐免试', label)
                            and label not in ADMISSION_SECTIONS | ADMISSION_SECTION_LINKS
                        ))]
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
            or re.fullmatch(r'[㐀-鿿]{1,40}(?:大学|学院|学部|系|研究生院|研究院|研究所|官网|通知公告|新闻中心|招生(?:信息)?网)', value))


def split_site_labels(title, site_name):
    labels = []
    for match in reversed(list(re.finditer(r'\s*[-|｜—_]+\s*([^-|｜—_]+)', title))):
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


PUBLISHER_PREFIX = (r'(?:(?:版权所有|Copyright)\s*[：:]?\s*'
                    r'(?:©\s*)?(?:(?:19|20)\d{2}(?:\s*[-—]\s*(?:19|20)\d{2})?\s*)?'
                    r'|(?:网站主办|主办单位|主办方|主办)\s*[：:]?\s*)')


def school_owns_page(page, school):
    if not school:
        return True
    if re.search(r'/search(?:[./]|$)', urlsplit(page['url']).path, re.I):
        return False
    domain = institution_domain(page['url'])
    verified_domain = SCHOOL_DOMAINS.get(school)
    if verified_domain and domain != verified_domain:
        return False
    if page.get('_admissions_issuer') == (school, page['url']):
        return True
    if verified_domain and school in re.sub(r'\s+', '', page['title'] + page['text']):
        return True
    site_name = re.sub(r'\s+', '', page.get('site_name') or '')
    if any(label.startswith(school) for label in re.split(r'[|｜·—]', site_name)):
        return True
    # University CMS templates often put the issuing unit after the article title.
    if any(re.fullmatch(re.escape(school) + r'(?:研究生院|(?:研究生)?招生(?:信息)?网)', label)
           for label in page.get('site_labels', ())):
        return True
    if any(re.fullmatch(re.escape(school) + r'(?:[㐀-鿿]{1,24}(?:学院|学部|系|研究院|研究生院))?', label)
           for label in page.get('site_labels', ())):
        return True
    # A footer or header counts only when it identifies its issuing institution.
    # A reference in article text or a school listed among partner links does not.
    publisher = page.get('publisher_text') or ''
    return bool(re.search(PUBLISHER_PREFIX + re.escape(school), publisher, re.I))


def _signed_department_alias(page, department, school):
    """Only an internal reader can supply this tuple. Never trust a title alone."""
    sections = {'浙江大学': ('https://mse.zju.edu.cn/ssszs/listm.htm', 'https://mse.zju.edu.cn/yjszs/list.htm'),
                '中南大学': ('https://mse.csu.edu.cn/index/tzgg.htm',)}
    url = official_url(page.get('url', ''))
    if (not url or school not in sections or department != '材料科学与工程学院'
            or page['_verified_department_alias'] != (school, department, '材料学院')
            or page.get('site_name') != school + department or page.get('text_truncated')
            or page.get('verified_section') not in sections[school]
            or not url.startswith('https://' + urlsplit(page['verified_section']).netloc + '/')):
        return False
    title = re.sub(r'\s+', '', page['title']).removesuffix('-' + department + '门户网站')
    if school == '浙江大学' and page['verified_section'] == sections[school][1]:
        if (not re.fullmatch(r'浙江大学材料学院20\d\d年博士(?:研究)?生招生简章', title)
                or '浙江大学材料科学与工程学院（以下简称材料学院）' not in re.sub(r'\s+', '', page['text'][:260])):
            return False
        title = title.removeprefix(school)
    if not title.startswith('材料学院') or re.search('学院|学系|学部|研究院|研究所|大学(?!生)', title[4:]):
        return False
    # The Zhejiang HTML uses a stand-alone signature. The CSU PDF may have no line breaks.
    ending = r'20\d\d年\d{1,2}月(?:\d{1,2}日)?\Z'
    if school == '中南大学':
        return bool(re.search(re.escape(school + department) + ending, re.sub(r'\s+', '', page['text'])))
    return bool(re.search(r'\n\s*' + re.escape(department) + r'\s*\n\s*' + ending, page['text'].rstrip()))


def department_owns_page(page, department, school):
    if '_verified_interview' in page:
        from .admission_zju_assessment import owns
        return owns(page, department, school)
    if '_verified_external_intake' in page:
        from .admission_zju_mse import owns
        return owns(page, department, school)
    if '_verified_department_alias' in page:
        return _signed_department_alias(page, department, school)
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
    if re.search(PUBLISHER_PREFIX + registered_school + name, publisher, re.I):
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


def _visible_portal_evidence(tag):
    return not any(node.name in ('article', 'main', 'aside', 'blockquote', 'template', 'head', 'noscript')
                   or node.get('role') == 'main' or node.has_attr('hidden') or node.has_attr('inert')
                   or node.get('aria-hidden') == 'true'
                   or re.search(r'display\s*:\s*none|visibility\s*:\s*hidden', node.get('style', ''), re.I)
                   for node in (tag, *tag.parents))


def _graduate_portal_links_home(tree, domain):
    """A generic graduate portal title needs an explicit link to the campus root."""
    for link in tree.select('a[href]'):
        if (link.get_text(strip=True) not in ('学校主页', '学校首页', '学校官网', '校主页')
                or not re.fullmatch(r'https?://(?:www\.)?' + re.escape(domain) + '/?', link['href'].strip())):
            continue
        if not _visible_portal_evidence(link) or link.find_parent('footer'):
            continue
        if link.find_parent(['header', 'nav']) or link.find_parent(class_='header'):
            return True
    return False


def admissions_home_matches(raw, domain, school):
    from bs4 import BeautifulSoup, NavigableString

    tree = BeautifulSoup(raw, 'html.parser')
    if not tree.title or not re.search(r'研招|研究生(?:院|招生)', tree.title.get_text(strip=True)):
        return False
    for link in tree.select('a[href]'):
        if link.get_text(strip=True) != school:
            continue
        if re.fullmatch(r'https?://(?:www\.)?' + re.escape(domain) + '/?', link['href'].strip()):
            return True
    if any(meta['content'].strip() == school + '研究生院' for meta in tree.select('meta[content]')):
        return True
    copyright_line = re.compile(r'版权所有[©\s]*' + re.escape(school) + r'(?=\s|$|[，,。])|'
                                + re.escape(school) + r'(?:研究生招生办公室|研究生院)?[@\s]*版权所有')
    if any(copyright_line.search(line) for line in tree.stripped_strings):
        return True
    # Some admission portals name the graduate office in a copyright line
    # at the bottom of the page. Never infer ownership from an article quote.
    office = re.compile(r'^版权所有\s*[：:]\s*©?\s*' + re.escape(school)
                        + r'(?:研究生院|研究生招生办公室)?(?=$|[\s|｜，,。])')
    title = tree.title.get_text(strip=True)
    generic = title in ('研究生院', '研究生招生网', '研究生招生信息网', '研招网')
    # Legacy campus templates sometimes omit the optional body tag.
    body = tree.body or (tree.html if generic else None)
    if not body or not (title.startswith(school) or (generic and _graduate_portal_links_home(tree, domain))):
        return False
    lines = body.find_all(string=lambda value: type(value) is NavigableString and value.strip())
    for line in lines[-20:]:
        if generic and not re.fullmatch(r'版权所有\s*[：:]\s*©?\s*' + re.escape(school)
                                        + r'(?:研究生院|研究生招生办公室)', line.strip()):
            continue
        if (office.match(line.strip()) and line.parent.name in ('p', 'div', 'span', 'h1', 'h2', 'footer', 'small')
                and not line.find_parent(['nav', 'a']) and _visible_portal_evidence(line.parent)):
            return True
    return False


def campus_links_office(raw, school, office_host):
    """Require a named university home page and a direct graduate-office link."""
    from bs4 import BeautifulSoup

    tree = BeautifulSoup(raw, 'html.parser')
    if not tree.title or not re.fullmatch(
            re.escape(school) + r"(?:[\s|｜—-]+[A-Za-z .&'-]{1,85}(?:University|College))?",
            tree.title.get_text(strip=True), re.I):
        return False
    for link in tree.select('a[href]'):
        if (not re.fullmatch(r'研究生(?:教育|培养|院|招生(?:信息网|网|办公室)?)|研招网', ''.join(link.stripped_strings))
                or link.has_attr('hidden') or link.find_parent(hidden=True)
                or link.find_parent(['article', 'blockquote', 'template'])):
            continue
        target = official_url(link['href'].strip())
        if not target:
            continue
        dest = urlsplit(target)
        if dest.netloc.lower() == office_host and dest.path == '/' and not dest.query:
            return True
    return False


def verify_admissions_home(page, school):
    url = page['url']
    origin = urlsplit(url)
    domain = institution_domain(url)
    if (not domain.endswith('.edu.cn')
            or not official_url(url, DOMAINS) or competing_school(page['title'], school)
            or SCHOOL_DOMAINS.get(school, domain) != domain
            or any(host == domain and name != school for name, host in SCHOOL_DOMAINS.items())):
        return False
    text = re.sub(r'\s+', '', page['title'] + page['text'][:1200])
    if school not in text or not re.search('推免|推荐免试|免试攻读', text):
        return False

    # Some admissions offices still publish HTTP articles. Only corroborate
    # explicit university-wide titles against the HTTPS institutional homepage.
    campus = origin.scheme == 'http'
    if campus:
        title = re.sub(r'[\s\u200b\ufeff]', '', page['title'])
        if not re.match(re.escape(school) + r'(?:关于|20\d{2}年)', title) or not re.search(
                r'推免|推荐免试|免试攻读', title):
            return False
    home = f'https://www.{domain}/' if campus else urljoin(url, '/')

    def read_home(address):
        def check(target):
            parsed = urlsplit(target)
            if parsed.scheme != 'https' or parsed.netloc != urlsplit(address).netloc:
                raise WebError('OFFICIAL_REDIRECT_BLOCKED')

        final, mime, html = download(address, DOMAINS, check_redirect=check)
        check(final)
        return html if 'html' in mime.casefold() else None

    raw = read_home(home)
    if not raw:
        return False
    if campus:
        from bs4 import BeautifulSoup
        heading = BeautifulSoup(raw, 'html.parser').title
        return bool(heading and heading.get_text(strip=True) == school)
    if admissions_home_matches(raw, domain, school):
        return True
    # Some graduate sites give their full name in the title but omit a
    # copyright or university backlink. Check the reverse link on the HTTPS
    # campus root. Never visit an address extracted from an untrusted page.
    title = re.sub(r'\s+', '', page['title'])
    if (school in SCHOOL_DOMAINS or origin.hostname == 'www.' + domain
            or not re.match(re.escape(school) + r'(?:关于)?20\d{2}年接收(?:推荐免试|推免|优秀应届)', title)
            or not re.search(r'推免|推荐免试|免试攻读', title)
            or re.search('学院|学部|转载|转发|目录|名单|汇总|推荐资格', title)):
        return False
    from bs4 import BeautifulSoup
    office_title = BeautifulSoup(raw, 'html.parser').title
    if not office_title or not _admission_portal_title(office_title.get_text(strip=True), school):
        return False
    campus_home = read_home(f'https://www.{domain}/')
    return bool(campus_home and campus_links_office(campus_home, school, origin.hostname))


def _admission_portal_title(title, school):
    return bool(school and re.fullmatch(
        re.escape(school) + r'(?:研究生招生(?:信息)?网|研招网|研究生院)', re.sub(r'\s+', '', title)))


def admission_body_heading(page, school):
    """Some admission sites title every document with the portal name."""
    if (not school or page.get('article_heading') or urlsplit(page['url']).scheme != 'https'
            or not _admission_portal_title(page['title'], school)):
        return None
    heading = (r'^' + re.escape(school) + r'(?:关于)?20\d{2}年(?:招收|接收)'
               r'(?:推荐免试研究生|推免生|推荐免试攻读研究生)(?:[（(]含直博生[）)])?'
               r'(?:工作|招生)?(?:办法|章程|通知|细则)[ \t]*$')
    matches = list(re.finditer(heading, page['text'][:3000], re.M))
    if len(matches) != 1:
        return None
    match = matches[0]
    body = page['text'][match.end():]
    if (not re.match(r'\s*(?:发布时间|发布日期|时间)[：:]\s*20\d{2}[-年./]\d{1,2}[-月./]\d{1,2}', body)
            or not re.search('我校|本校', body[:600])
            or not re.search('申请条件|报名条件|接收条件|推免资格|推荐免试资格|申请材料', body[:2500])):
        return None
    return dict(page, article_heading=match[0].strip(), text=page['text'][match.start():])


def _intake_heading(tree, school, title):
    """Distinguish an actual notice heading from the reader's synthetic title prefix."""
    if (not school or not re.match(re.escape(school) + r'(?:关于)?20\d{2}年(?:招收|接收)', title)
            or len(YEAR.findall(title)) != 1 or not re.search('推免|推荐免试', title)
            or not title.endswith(('通知', '办法', '章程', '细则', '简章'))
            or re.search('名单|汇总|转载|转发|作废|更正|撤销|补录', title)):
        return False
    matches = [n for n in tree.nodes if n.tag in ('h1', 'h2') and n.text().strip() == title]
    if len(matches) != 1:
        return False
    nodes = []
    pending = [matches[0]]
    while pending:
        node = pending.pop()
        nodes.append(node)
        pending.extend(child for child in node.children if not isinstance(child, str))
    parent = matches[0].parent
    while parent:
        nodes.append(parent)
        parent = parent.parent
    for node in nodes:
        if (node.tag in ('nav', 'a', 'footer', 'aside', 'template', 'blockquote', 'noscript', 'script', 'style')
                or {'hidden', 'inert'} & node.attrs.keys() or node.attrs.get('aria-hidden') == 'true'
                or re.search(r'display\s*:\s*none|visibility\s*:\s*hidden', node.attrs.get('style', ''), re.I)):
            return False
    return True


def static_admission_page(url, school, department):
    """Read static campus notices with an issuer outside the article body."""
    document = download(url, DOMAINS)
    final, mime, raw = document
    if 'html' not in mime.casefold() or not official_url(final, DOMAINS):
        return None
    tree = Tree()
    tree.feed(raw.decode('utf8', errors='replace'))
    publisher = []
    for node in tree.nodes:
        if not (node.tag == 'footer' or node.attrs.get('role') == 'contentinfo' or
                (node.tag == 'div' and ('copyright' in node.attrs.get('class','').split()
                                        or node.attrs.get('id') == 'copyright'))):
            continue
        ancestor = node.parent
        while ancestor:
            if (ancestor.tag in ('article','main','blockquote','aside','nav')
                    or ancestor.attrs.get('role') == 'main'
                    or re.search(r'wp_articlecontent|v_news_content|article[-_](body|content)',
                                 ancestor.attrs.get('class',''), re.I)):
                break
            ancestor = ancestor.parent
        else:
            publisher.append(node.text().strip()[:500])
    title = next((node.text() for node in tree.nodes if node.tag == 'title'), '')
    _, labels = split_site_labels(title, None)
    if not publisher and not labels and (department or not school):
        return None
    page = None
    if not department and _admission_portal_title(title, school):
        # A site-wide menu can link unrelated PDFs before this article. Never
        # derive the article heading or its evidence from those attachments.
        try:
            body = direct_read(final, DOMAINS, downloaded=document, attachments=False)
            page = admission_body_heading(body, school)
        except WebError as exc:
            if exc.code != 'OFFICIAL_CONTENT_UNAVAILABLE':
                raise
    if page is None:
        page = direct_read(final, DOMAINS, downloaded=document)
    page['publisher_text'] = ' '.join(publisher)[:1000]
    page['site_labels'] = labels
    if not department and school and not school_owns_page(page, school) and verify_admissions_home(page, school):
        page['_admissions_issuer'] = (school, page['url'])
    if not school_owns_page(page, school) or not department_owns_page(page, department, school):
        return None
    # A missing "<" in the portal title's closing tag can join it to a
    # second, valid title. Only keep the notice heading for this same school.
    if school and not department and not page.get('article_heading'):
        portal, _, tail = page['title'].partition('/title>')
        heading = re.fullmatch(r'\s*<title>\s*(' + re.escape(school) + r'[^<>\r\n]{5,140})\s*', tail)
        if (heading and _admission_portal_title(portal, school) and re.search('推免|推荐免试', heading[1])
                and page['text'].startswith(page['title'])):
            notice = heading[1].strip()
            page['text'] = page['text'].replace(page['title'], notice)
            page['title'] = page['article_heading'] = notice
    if not department and _intake_heading(tree, school, page['title']):
        page['_verified_intake_heading'] = page['title']
    return page


async def read_candidate(url):
    from .browser import is_unavailable_page, read_in_browser

    document_url = pdf_target(url) or url
    if not official_url(document_url, DOMAINS):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')
    browser_error = None
    if not urlsplit(document_url).path.lower().endswith('.pdf'):
        scope = ADMISSION_HTML.get()
        if scope:
            try:
                # An unlisted university may require two sequential reads: the
                # policy and the issuing office's HTTPS homepage. The outer
                # search deadline still bounds the entire operation.
                school, department = scope
                domain = institution_domain(document_url)
                corroborate = (school and not department and school not in SCHOOL_DOMAINS
                               and domain.endswith('.edu.cn') and domain not in SCHOOL_DOMAINS.values())
                static = await asyncio.wait_for(
                    asyncio.to_thread(static_admission_page, document_url, *scope),
                    timeout=12 if corroborate else 7,
                )
                if static and not is_unavailable_page(static['title'], static['text']):
                    return static, 'official_reader'
            except WebError as error:
                if error.code in FINAL_PAGE_ERRORS:
                    raise
            except TimeoutError:
                pass
        try:
            page = await asyncio.wait_for(read_in_browser(url), timeout=18)
            if is_unavailable_page(page['title'], page['text']) or len(page['text'].strip()) < 25:
                raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
            final_url = official_url(page.get('url'), DOMAINS)
            if not final_url:
                raise WebError('OFFICIAL_REDIRECT_BLOCKED')
            return {**page, 'url': final_url}, 'browser'
        except WebError as error:
            if error.code in FINAL_PAGE_ERRORS or error.code in SHARED_DOWNLOAD_ERRORS:
                raise
            browser_error = error
        except TimeoutError:
            pass
    try:
        downloaded = getattr(browser_error, 'downloaded', None)
        options = {'downloaded': downloaded} if downloaded is not None else {}
        page = await asyncio.wait_for(
            asyncio.to_thread(direct_read, document_url, DOMAINS, **options), timeout=12,
        )
        if is_unavailable_page(page['title'], page['text']):
            raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
        return page, 'official_reader'
    except TimeoutError as error:
        if browser_error and browser_error.code in UNREADABLE_BROWSER_ERRORS:
            raise browser_error from None
        raise WebError('OFFICIAL_CONNECTION_FAILED') from error
    except WebError as error:
        if error.code == 'OFFICIAL_CONNECTION_FAILED' and browser_error and browser_error.code in UNREADABLE_BROWSER_ERRORS:
            raise browser_error from None
        raise


def unsupported_browser_title(title):
    return bool(re.search(r'浏览器版本(?:过于)?老旧|浏览器版本过低', title))


async def read_indexed_candidates(web, query, urls, deadline, faculty_scope=None):
    """Recover only indexed article bodies tied to the exact discovered public URL."""
    from .browser import is_unavailable_page

    attachment_path = re.compile(r'\.(?:pdf|docx?|xlsx?|zip)$|/download\.jsp$', re.I)
    eligible = {
        url for url in urls
        if urlsplit(url).scheme == 'https' and not pdf_target(url)
        and not attachment_path.search(urlsplit(url).path)
    }
    remaining = deadline - asyncio.get_running_loop().time()
    if not eligible or remaining <= 1:
        return {}
    try:
        data = await asyncio.wait_for(
            web.post('search', {'query': query, 'count': 6, 'need_content': True}), min(7, remaining),
        )
    except (TimeoutError, WebError):
        return {}
    rows = data.get('results') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {}
    pages = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = official_url(row.get('url'), DOMAINS)
        title, text = row.get('title'), row.get('content')
        if url not in eligible or not isinstance(title, str) or not isinstance(text, str):
            continue
        title, text = title.strip()[:500], text.strip()
        if (not title or len(text) < 120 or text in (row.get('snippet'), row.get('summary'))
                or is_unavailable_page(title, text) or section_heading(title)
                or (portal(url, title) and not (
                    faculty_scope and listed_profile(url, title, text, *faculty_scope)))
                or unsupported_browser_title(title) or navigation_only_admissions_section(title, text)):
            continue
        discovery = inspect_text(url, title, text[:18000])
        if discovery['kind'] in ('home', 'section'):
            continue
        site_name = row.get('site_name')
        pages.setdefault(url, ({
            'url': url, 'title': title, 'text': text[:18000], 'text_truncated': len(text) > 18000,
            'site_name': site_name.strip()[:150] if isinstance(site_name, str) else '',
            '_discovery': discovery,
        }, 'official_index'))
    return pages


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


def joint_direction(text):
    """Keep an explicit cross-field expression distinct from its broad first term."""
    # Colloquial “AI 加电化学” is a research intersection. Preserve normal
    # verbs such as “AI 加速筛选” and never split ordinary words at 加.
    text = re.sub(
        r'(?<![A-Za-z0-9])(AI|人工智能|机器学习|深度学习)\s*加(?!\s*[速持强工油入热密快深大载权成])',
        r'\1+', text, flags=re.I)
    match = re.search(
        r'(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9-]{1,12}|人工智能|机器学习|深度学习)\s*[+＋]\s*'
        r'([㐀-鿿]{2,16}?|[A-Za-z0-9-]{2,20})(?=相关|方向|方面|领域|的|导师|教师|老师|交叉|结合|[?？！，。；、,;\s]|$)',
        text)
    return match.groups() if match else ()


_AI_DIRECTION = re.compile(r'(?<![a-z])ai(?:4s)?(?![a-z])|人工智能|科学智能', re.I)


def direction_terms(direction):
    terms = [direction]
    if _AI_DIRECTION.search(direction):
        terms += ['AI for Science', 'AI4S', '科学智能', '人工智能', '机器学习', '深度学习']
    terms.extend(joint_direction(direction))
    return list(dict.fromkeys(terms))


def mentions_term(text, term):
    if re.fullmatch(r'[A-Za-z]{2,12}', term):
        # AI is not the "ai" in an email address, "training", or a surname.
        return bool(re.search(r'(?<![a-z])' + re.escape(term) + r'(?![a-z])', text, re.I))
    return term.casefold() in text.casefold()


def direction_matches(text, direction):
    pair = joint_direction(direction)
    if pair:
        return (mentions_term(text, pair[1])
                and any(mentions_term(text, term) for term in direction_terms(pair[0])))
    return any(mentions_term(text, term) for term in direction_terms(direction))


def faculty_directory_hits(directory, terms):
    host = urlsplit(directory).hostname
    final, mime, raw = download(directory, (host,), max_bytes=500_000)
    if urlsplit(final).hostname != host or 'html' not in mime.casefold():
        return []
    tree = Tree()
    tree.feed(raw.decode('utf-8', errors='replace'))
    hits = {}
    seed_paths = faculty_topic_paths(directory, terms)
    for node in tree.nodes:
        if node.tag != 'a' or not node.attrs.get('href'):
            continue
        url = official_url(urljoin(final, node.attrs['href']), (host,))
        if not url or urlsplit(url).hostname != host:
            continue
        path = urlsplit(url).path
        if path in seed_paths:
            hits.setdefault(url, (1, node.text().strip()))
            continue
        if not re.fullmatch(r'/teacher/\d+', path):
            continue
        card = node.parent
        for _ in range(4):
            if card is None:
                break
            text = card.text()
            if len(text) > 800:
                break
            if '研究方向' in text:
                heading = next((child.text().strip() for child in card.children
                                if hasattr(child, 'tag') and child.tag in ('h3','h4')), '')
                score = sum(mentions_term(text, term) for term in terms)
                if terms and joint_direction(terms[0]) and direction_matches(text, terms[0]):
                    score += len(terms)
                if score and score > hits.get(url, (0, ''))[0]:
                    hits[url] = score, heading
                break
            card = card.parent
    return [(score, {'url': url, 'title': title}) for url, (score, title) in hits.items()]


def faculty_topic_paths(directory, terms):
    if any(_AI_DIRECTION.search(term) or re.search('机器学习|深度学习', term) for term in terms):
        return FACULTY_TOPIC_SEEDS.get(directory, ())
    return ()


_FACULTY_UNIT = re.compile(r'(?m)^[ \t]*(?:所在单位|单位|所属学院|所在学院|所在院系)\s*[:：]?\s*\[?([㐀-鿿]{2,40}(?:学院|学部|系))\]?(?:\([^\n)]*\))?[ \t]*$')


def _unit_mentioned(value, school, department):
    # A suffix such as 材料学院 in 新材料学院 is not an exact affiliation.
    value = re.sub(r'大学[ \t·]+', '大学', value)
    prefix = '(?:' + re.escape(school) + ')?' if school else ''
    return bool(re.search(r'(?<![㐀-鿿])' + prefix + re.escape(department), value))


def _conflicting_faculty(page, school, department):
    if not department:
        return False
    field = _FACULTY_UNIT.search(page['text'])
    if field:
        return field[1].removeprefix(school) != department
    for label in (page.get('site_name'), page.get('title'), page.get('article_heading')):
        if label and department in label and not _unit_mentioned(label, school, department):
            return True
    return False


def directory_excerpt(title, text, department, direction, school=''):
    if not department or not direction or not re.search(r'导师|师资|教师', title):
        return ''
    for row in text.splitlines():
        if _unit_mentioned(row, school, department) and direction_matches(row, direction):
            return row.strip()[:260]
    return ''


def faculty_excerpt(site_title, text, school, department):
    """Recognize an institution's faculty template, not mentions in a CV or related links."""
    if not school or not re.search(r'[-—|｜]\s*' + re.escape(school) + r'(?:教师|师资|学者)?个人主页\s*$', site_title):
        return ''
    field = _FACULTY_UNIT.search(text)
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


def listed_name(url, title):
    """Some university CMS profile pages are named list.htm, just like directories."""
    if not re.search(r'/list\.html?$', urlsplit(url).path, re.I):
        return ''
    name, _ = split_site_labels(title, None)
    if (re.fullmatch(r'[㐀-鿿]{2,4}', name)
            and not re.search(r'学院|大学|招生|方向|导师|个人|师资|研究|教师|教授|成员|名单|简介|团队|通知|公告', name)):
        return name
    return ''


def listed_profile(url, title, text, school, department):
    """Require a current, named affiliation and research field, never directory links alone."""
    name = listed_name(url, title)
    if not name or not school or not department:
        return ''
    from .browser import is_unavailable_page

    if is_unavailable_page(title, text):
        return ''
    unit = re.escape(school + department)
    intro = re.search(
        r'(?m)^[ \t]*' + re.escape(name) + r'[，,：:\s]+(?:现任|现为)?' + unit
        + r'(?:特聘|长聘|副|助理)?(?:教授|研究员|讲师)(?=[\s，。；,;、]|$)', text[:1600])
    if not intro:
        return ''
    body = text[intro.start():intro.end() + 1300]
    # Do not attach the next teacher's research field to a short personal entry.
    if re.search(r'(?m)^\s*[㐀-鿿]{2,4}[，,：:\s]+(?:现任|现为)?[㐀-鿿]{2,45}(?:教授|研究员|讲师)', body[intro.end()-intro.start():]):
        return ''
    direction = re.search(r'(?:研究方向|主要从事|研究领域)[：:\s]*([^。\n]{5,180})', body)
    if not direction or re.match(r'^(?:暂无|待定|待补充|详见|点击|参见|请查看|https?://)', direction[1].strip()):
        return ''
    return intro[0].strip() + ' · ' + direction[0].strip()


def profile_heading(site_title, article_heading, site_name=None):
    """A CV section heading must not displace the profile's actual title."""
    if article_heading.strip() not in {'个人履历', '个人简介', '个人简历', '教师简介', '导师简介',
                                       '个人介绍', '教育背景', '研究方向', '基本信息', '工作经历'}:
        return ''
    candidate, labels = split_site_labels(site_title, site_name)
    if (labels and re.fullmatch(r'[㐀-鿿]{2,4}', candidate)
            and not re.search(r'简介|介绍|研究|履历|简历|师资|教师|导师|教授|主页|学院|大学|团队|概况|信息|历程|方向|队伍', candidate)):
        return candidate
    return ''


ADMISSION_STAGE = re.compile(r'夏令营|预推免|推荐免试|推免|复试')
EXPERIENCE_TERMS = re.compile(r'面试经验|面试|面经|项目经历|经验分享|经验')
ADMISSION_YEAR = re.compile(r'(?<![\d])20\d{2}(?:年|届)?(?![\d])')


def empty_admission_query(question, school, department):
    """Retry discovery for narrowly scoped admission questions framed as experience."""
    if not school or not department:
        return None
    prefix = re.match(r'\s*' + re.escape(school) + r'\s*(?:的\s*)?' + re.escape(department), question)
    if prefix is None:
        return None
    tail = question[prefix.end():]
    stages = list(dict.fromkeys(ADMISSION_STAGE.findall(tail)))
    years = ADMISSION_YEAR.findall(tail)
    if (set(stages) in ({'推免', '复试'}, {'推荐免试', '复试'}) and len(years) <= 1):
        # 推免复试 denotes one admission pathway. Keep both requirements on
        # retry. Never broaden a date range, an exclusion, or a second stage.
        remaining = ADMISSION_STAGE.sub('', ADMISSION_YEAR.sub('', tail))
        remaining = re.sub(r'面试经验|面试|面经|项目经历|经验分享|经验|英语|英文|外语|科研项目|考核|通知', '', remaining)
        if not re.sub(r'[\s，、,。！？?]+', '', remaining):
            focus = list(dict.fromkeys(re.findall(r'英语|英文|外语|科研项目|项目经历', tail)))
            retry = ' '.join([school, department, *years, '推荐免试', '复试', *focus, '实施方案'])
            return retry if retry != question else None
    if len(stages) != 1 or len(years) > 1 or not EXPERIENCE_TERMS.search(tail):
        return None
    unknown = EXPERIENCE_TERMS.sub('', ADMISSION_STAGE.sub('', ADMISSION_YEAR.sub('', tail)))
    # Reject remaining qualifiers, including exclusions, extra entities, site scopes and date ranges.
    if re.sub(r'[\s，、,。！？?]+', '', unknown):
        return None
    return ' '.join([school, department, *years, stages[0], '通知'])


def admission_index(url, title):
    path = urlsplit(url).path
    heading, _ = split_site_labels(title, None)
    return bool(LIST_PATH.search(path)
                or (re.fullmatch(r'/(?:[\w-]+/)*(?:graduate-admission|graduate|announcement)/?', path)
                    and SECTION.fullmatch(heading.strip())))


async def admission_section_hits(hits, school, department, deadline):
    """Follow one verified college index to actual recommendation notices."""
    for hit in hits:
        url = official_url(hit['url'], DOMAINS)
        if not url or not admission_index(url, hit['title']) or competing_school(hit['title'], school):
            continue
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 1:
            return []
        try:
            page, _ = await asyncio.wait_for(read_candidate(url), min(remaining, 9))
        except (WebError, TimeoutError):
            return []
        heading, labels = split_site_labels(page['title'], page.get('site_name'))
        page = dict(page, site_labels=labels)
        if (urlsplit(page['url']).netloc != urlsplit(url).netloc
                or not (section_heading(heading) or SECTION.fullmatch(heading))
                or not school_owns_page(page, school) or not department_owns_page(page, department, school)):
            return []
        links = page.get('links') or page.get('_discovery', {}).get('links', [])
        found = {}
        for link in links:
            target = official_url(link['url'], DOMAINS)
            label = link.get('label', '')
            if (not target or urlsplit(target).netloc != urlsplit(url).netloc or portal(target, label)
                    or not re.search(r'推免|推荐免试|免试攻读', label) or not re.search('复试|面试', label)):
                continue
            found.setdefault(target, {'url':target, 'title':label})
        return sorted(found.values(), key=lambda row: not bool(re.search(
            r'实施|安排|办法|方案|细则', row['title'])))[:MAX_PAGES]
    return []


def university_policy_terms(query, school, department):
    """Use policy titles for general eligibility searches, retaining any explicit intake."""
    if not school or department:
        return ''
    match = re.fullmatch(
        r'(site:[\w.-]+\s+)?' + re.escape(school)
        + r'\s*(?:(20\d{2})年?\s*)?(?P<receiving>接收\s*)?(?:推荐免试研究生|推免生?)\s*'
          r'(?:(?:申请|接收|报名)\s*条件|申请\s*资格|(?P<bare>条件))(?:\s*(?:官网|通知))?', query.strip())
    if not match or (match['bare'] and not match['receiving']):
        return ''
    year = f' {match[2]}' if match[2] else ''
    return f"{match[1] or ''}{school}{year} 接收推荐免试研究生 章程 研究生院"


def university_policy_details(query, school, department):
    """Read specific application details directly without replacing them with general eligibility terms."""
    # Treat a trailing site filter exactly like a leading one for reader
    # selection. Leave it in place in the actual search.
    plain = re.sub(r'\s+site:[\w.-]+(?=(?:\s+官网)?$)', '', query.strip())
    if plain != query.strip() and plain.startswith('site:'):
        return False
    if plain != query.strip() and university_policy_terms(plain, school, department):
        return True
    return bool(school and not department and re.fullmatch(
        r'(?:site:[\w.-]+\s+)?' + re.escape(school)
        + r'\s*(?:20\d{2}年?\s*)?(?:接收\s*)?(?:推荐免试研究生|推免生?)\s*'
          r'(?:(?:申请|报名)\s*(?:提交\s*)?材料(?:\s*提交\s*截止(?:时间|日期))?|提交\s*材料|'
          r'(?:报名|申请|材料\s*提交)\s*截止时间|(?:工作办法|接收)\s*申请条件)'
          r'(?:\s*(?:官网|通知))?', plain))


def distinct_policy_query(query, prior, school, department):
    """Two proposed phrases can become the same search after title normalization."""
    terms = university_policy_terms(query, school, department)
    if terms and any(university_policy_terms(old, school, department) == terms for old in prior):
        prefix = terms.removesuffix(' 接收推荐免试研究生 章程 研究生院')
        alternative = prefix + ' 接收推免生 工作办法 申请条件'
        if len(alternative) <= 90:
            return alternative
    return query


async def search_official(owner, query, *, notices_only=False, notice_store=None):
    """Share public search while retaining the owner-bound adapter interface."""
    deadline = asyncio.get_running_loop().time() + NOTICE_TOTAL_SECONDS
    explicit_urls = URL_PATTERN.findall(query)
    question = URL_PATTERN.sub(' ', query)
    school, department, topic, remaining = query_scope(question, explicit=bool(explicit_urls))
    requested_years = set(YEAR.findall(question))
    recommendation_interview = bool(
        WORKFLOW_READ_ALL.get() and not notices_only and not explicit_urls and school and department
        and re.search(r'推免|推荐免试', question) and '复试' in question
        and not re.search(r'统考|考研|夏令营|对比|比较|排除|不要', question))
    notice_terms = []
    if notices_only:
        remaining = YEAR.sub(' ', remaining)
        remaining = re.sub(r'官方公告|通知公告|公告|通知|(?<=\s)年', ' ', remaining)
        for term in re.findall(r'[^\s，、,]+', remaining):
            # Preserve literal context, especially the distinct pre-admission stage.
            pattern = re.sub(r'(?<!预)(?:推荐免试|推免)', '(?:推荐免试|推免)', re.escape(term))
            notice_terms.append(re.compile(pattern))
        topic = re.compile('|'.join(term.pattern for term in notice_terms)) if notice_terms else NOTICE_TITLE
    index_query = None
    directory_urls = FACULTY_DIRECTORIES.get((school, department), ())
    faculty_search = bool(school and not notices_only and re.search(r'导师|师资|教师|研究方向|个人主页', question))
    context = FACULTY_SCOPE.get()
    directory_direction = context[2] if context and context[:2] == (school, department) else ''
    if not directory_direction:
        match = re.search(r'(?<![A-Za-z])AI\s*(?:for\s*Science|4S)(?![A-Za-z])|人工智能|机器学习|深度学习', remaining, re.I)
        directory_direction = '+'.join(joint_direction(remaining)) or (match[0] if match else '')
    from .workflow_fallback import named_mentor

    use_directory = directory_urls and faculty_search and directory_direction and not named_mentor({}, question)

    async def read_directory():
        terms = tuple(term.casefold() for term in direction_terms(directory_direction))
        seconds = min(7, deadline - asyncio.get_running_loop().time())
        if seconds <= 0:
            return []
        try:
            rows = await asyncio.wait_for(asyncio.gather(
                *(asyncio.to_thread(faculty_directory_hits, url, terms) for url in directory_urls),
                return_exceptions=True,
            ), seconds)
        except TimeoutError:
            return []
        ranked = sorted((row for group in rows if isinstance(group, list) for row in group),
                        key=lambda row: -row[0])
        # A roster often mentions only one of two requested disciplines. Read
        # one extra bounded batch from the same roster for explicit combinations.
        limit = MAX_PAGES * 2 if WORKFLOW_READ_ALL.get() and joint_direction(directory_direction) else MAX_PAGES
        candidates = list({hit['url']: hit for _, hit in ranked}.values())[:limit]
        if not candidates:
            return []
        seconds = deadline - asyncio.get_running_loop().time()
        if seconds <= 0:
            return []
        try:
            records = await asyncio.wait_for(read_hits(candidates), timeout=seconds)
        except TimeoutError:
            return []
        except WebError as error:
            if error.code != 'OFFICIAL_CONTENT_UNAVAILABLE':
                raise
            return []
        related = [record for record in records if any(mentions_term(record['match_text'], term) for term in terms)]
        return sorted(related, key=lambda record: not direction_matches(record['match_text'], directory_direction))

    discovery_error = None
    read_policy = False
    if explicit_urls:
        hits = [
            {'url': url.rstrip('.,!?;)]}'), 'title': ''}
            for url in explicit_urls
        ]
    else:
        try:
            if WORKFLOW_DIRECT_ONLY.get():
                raise WebError('WEB_UNAVAILABLE')
            web = NativeWeb(NativeSettings.from_env(), domains=DOMAINS)
            original_query = WORKFLOW_ORIGINAL_QUERY.get()
            search_query = query if original_query else query[:128]
            if WORKFLOW_READ_ALL.get() and not original_query and not notices_only:
                policy_terms = university_policy_terms(query, school, department)
                read_policy = bool(policy_terms) or university_policy_details(query, school, department)
                search_query = policy_terms or search_query
                # Only scope a generic policy lookup. Keep explicit site
                # filters, department queries and the original fallback intact.
                domain = SCHOOL_DOMAINS.get(school)
                if read_policy and domain and not re.search(r'(?:^|\s)site:', search_query):
                    scoped = f'site:{domain} {search_query}'
                    if len(scoped) <= 128:
                        search_query = scoped
            if not original_query and notices_only:
                search_query = query[:120] + ' 官方公告'
            if original_query:
                hits = await asyncio.wait_for(web.search(search_query, original_query=True), timeout=14)
            else:
                hits = await asyncio.wait_for(web.search(search_query), timeout=14)
            if not hits and WORKFLOW_READ_ALL.get() and not (notices_only or original_query):
                retry_query = empty_admission_query(question, school, department)
                remaining_seconds = deadline - asyncio.get_running_loop().time()
                if retry_query and remaining_seconds > 1:
                    hits = await asyncio.wait_for(web.search(retry_query), timeout=min(6, remaining_seconds))
                    search_query = retry_query
            if not notices_only:
                index_query = search_query
        except TimeoutError:
            discovery_error = WebError('OFFICIAL_SEARCH_TIMEOUT')
        except WebError as error:
            if error.code not in DISCOVERY_UNAVAILABLE:
                raise
            discovery_error = error
        if discovery_error:
            hits = []
    async def read_hits(items, index_query=None, *, prepared=None, unit=department, observed=None):
        async def indexed_search(urls):
            if faculty_search and department:
                return await read_indexed_candidates(web, index_query, urls, deadline, (school, department))
            return await read_indexed_candidates(web, index_query, urls, deadline)

        return await _read_hits(items, school, unit, topic, requested_years, notice_terms,
                                notices_only, explicit_urls, faculty_search, deadline,
                                campus_request=(question if unit and CAMPUS_NOTICE_OFFICES.get(school) == unit
                                                and not (notices_only or faculty_search or explicit_urls) else ''),
                                prepared=prepared, observed=observed,
                                recommendation_interview=recommendation_interview,
                                indexed_search=indexed_search if index_query else None)
    if discovery_error:
        from .admission_documents import BULLETINS
        from .admission_preselection import SECTIONS, eligible
        from .official_direct import directory_pages

        # The two document readers below know how to validate the original
        # posting and attachments without a search provider. Never broaden a
        # failed document check to an unrelated file in the same directory.
        key = school, department
        if school and not notices_only and re.search('老师|教授', question):
            faculty_search = True
        dedicated = not (faculty_search or notices_only) and (
            (key in SECTIONS and eligible(question)) or
            (key in BULLETINS and publication_listing(
                school, department, question, requested_years, [], SCHOOL_DOMAINS.get(school))))
        if not dedicated:
            if use_directory and not WORKFLOW_DIRECT_ONLY.get() and discovery_error.code == 'WEB_UNAVAILABLE':
                result = await read_directory()
                if result:
                    return result
                raise discovery_error
            pages, unit = await directory_pages(
                school, department, question, requested_years, faculty_search, directory_direction, deadline,
                owner=owner, notice_store=notice_store if WORKFLOW_DIRECT_ONLY.get() else None)
            if pages:
                prepared = {page['url']: (page, 'official_reader') for page in pages}
                result = await read_hits(pages, prepared=prepared, unit=unit)
                if result:
                    return result
            raise discovery_error
    if faculty_search and not explicit_urls:
        first_error = None
        primary = []
        observed = {}
        context = FACULTY_SCOPE.get()
        direction = context[2] if context and context[:2] == (school, department) else ''
        try:
            primary = await read_hits(hits, index_query, observed=observed)
            if primary and (not direction or any(direction_matches(item.get('excerpt', ''), direction)
                                                  for item in primary)):
                return primary
        except WebError as error:
            if error.code != 'OFFICIAL_CONTENT_UNAVAILABLE':
                raise
            first_error = error
        if use_directory and not primary:
            verified = await read_directory()
            if verified:
                return verified
        # A school-wide programme directory can carry department-specific staff and research fields.
        if direction:
            query_parts = [school, department, direction, '导师名单 研究方向']
            if '人工智能' in direction_terms(direction) and '人工智能' not in direction:
                query_parts.append('人工智能')
            seconds = deadline - asyncio.get_running_loop().time()
            if seconds > 1:
                try:
                    directory_query = ' '.join(query_parts)[:128]
                    directory_hits = await asyncio.wait_for(web.search(directory_query), min(8, seconds))
                    directory_hits = [hit for hit in directory_hits if re.search(r'一览|名单|名录|导师库|师资队伍', hit['title'])]
                    seconds = deadline - asyncio.get_running_loop().time()
                    if directory_hits and seconds > 1:
                        result = await asyncio.wait_for(read_hits(directory_hits[:MAX_PAGES], directory_query), seconds)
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
        if (WORKFLOW_READ_ALL.get() and school in SCHOOL_DOMAINS and department
                and not directory_urls and not named_mentor({}, question)):
            # The school may call a department by a short name in ordinary use.
            # Keep the user's scope, and resolve the name for this lookup only.
            from .faculty_discovery import campus_pages

            focus = re.search(
                r'(?:机器学习|人工智能|深度学习|AI)\s*(?:用于|应用于|做|[+＋])\s*[㐀-鿿]{1,12}?'
                r'(?=相关|方向|的(?:老师|导师)|\s|[？?，,。]|$)', question, re.I)
            aim = direction or (focus[0] if focus else directory_direction)
            if not aim and '机器学习' in question:
                aim = '机器学习'
            prior = {official_url(hit['url'], DOMAINS) for hit in hits}
            pages, unit = await campus_pages(
                web, school, department, aim, min(deadline, asyncio.get_running_loop().time() + 15),
                prior, list(observed.values()),
            )
            if pages:
                prepared = {page['url']: (page, method) for page, method in pages}
                records = await read_hits([p for p, _ in pages], prepared=prepared, unit=unit)
                if records:
                    return records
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
                    result = await asyncio.wait_for(read_hits(alternative_hits[:MAX_PAGES], detail_query[:128]), remaining)
                    if result:
                        return result
            except TimeoutError:
                raise WebError('OFFICIAL_READ_TIMEOUT') from None
        if first_error:
            raise first_error
        return []
    if (WORKFLOW_READ_ALL.get() or discovery_error) and not (explicit_urls or notices_only):
        from .admission_preselection import eligible, preselection, safe_fallback

        if department and school in SCHOOL_DOMAINS and eligible(question):
            seconds = min(10, deadline - asyncio.get_running_loop().time())
            if seconds > 1:
                try:
                    selected = await asyncio.wait_for(asyncio.to_thread(
                        preselection, hits, school, department, SCHOOL_DOMAINS[school],
                        question, requested_years, seconds), seconds)
                    if selected:
                        page, cohort, historic, excerpt = selected
                        rows = await _read_hits([page], school, department, topic, {cohort}, notice_terms,
                                                False, [], False, deadline,
                                                prepared={page['url']: (page, 'official_reader')})
                        if rows:
                            if excerpt and excerpt in rows[0]['read_text']:
                                rows[0]['excerpt'] = excerpt
                            if historic:
                                rows[0]['title'] += '（历史通知）'
                            return rows
                except (OSError, ValueError, RecursionError):
                    pass
            hits = safe_fallback(hits)
        listing = publication_listing(school, department, question, requested_years, hits,
                                      SCHOOL_DOMAINS.get(school))
        if listing:
            year = next(iter(requested_years))
            seconds = min(12, deadline - asyncio.get_running_loop().time())
            if seconds <= 1:
                raise WebError('OFFICIAL_READ_TIMEOUT')
            try:
                page = await asyncio.wait_for(asyncio.to_thread(
                    read_publication, listing, school, department, year, timeout=seconds - 0.3,
                ), seconds)
                if page:
                    # Feed the verified article back through the normal scope and relevance checks.
                    rows = await read_hits([page], prepared={page['url']: (page, 'official_reader')})
                    if rows:
                        return rows
            except WebError as error:
                if error.code in FINAL_PAGE_ERRORS or error.code == 'OFFICIAL_PUBLICATION_AMENDED':
                    raise WebError('OFFICIAL_CONTENT_UNAVAILABLE') from None
            except TimeoutError:
                pass
            # Do not reopen the stale viewer, unrelated attachments or candidate
            # lists after the publishing college supplied a different document.
            if discovery_error:
                raise discovery_error
            permitted = safe_publication_hits(hits, school, department, year)
            rows = await read_hits(permitted) if permitted else []
            return [row for row in rows if safe_publication_text(row['read_text'])]
    if discovery_error:
        raise discovery_error
    if not recommendation_interview:
        token = ADMISSION_HTML.set((school, department)) if read_policy else None
        try:
            rows = await read_hits(hits, index_query)
        finally:
            if token is not None:
                ADMISSION_HTML.reset(token)
        if (not rows and WORKFLOW_READ_ALL.get() and not (explicit_urls or notices_only)
                and department and CAMPUS_NOTICE_OFFICES.get(school) == department
                and len(requested_years) == 1 and deadline > asyncio.get_running_loop().time() + 1):
            from .official_direct import directory_pages
            pages, unit = await directory_pages(
                school, department, question, requested_years, False, '', deadline, owner=owner)
            if pages:
                prepared = {page['url']: (page, 'official_reader') for page in pages}
                return await read_hits(pages, prepared=prepared, unit=unit)
        return rows
    token = ADMISSION_HTML.set((school, department))
    try:
        rows = await read_hits(hits, index_query)
        if rows and (re.search('成绩|双选|双向选择|拟录取|名单|分数线', question)
                     or not all(re.search('成绩|双选|双向选择|拟录取|名单|分数线', row['title']) for row in rows)):
            return rows
        # Result notices often outrank the interview plan in the index. If
        # they are all we found, check one verified listing within the same
        # deadline. Never lose the originals if this optional read fails.
        if rows:
            deadline = min(deadline, asyncio.get_running_loop().time() + 9)
        linked = await admission_section_hits(hits, school, department, deadline)
        if rows:
            seen = {row['url'] for row in rows}
            linked = [hit for hit in linked if hit['url'] not in seen and
                      re.search('方案|实施|安排|办法|细则|考核内容',hit['title'])][:1]
        seconds = deadline - asyncio.get_running_loop().time()
        if linked and seconds > 1:
            try:
                extra = await asyncio.wait_for(read_hits(linked), seconds)
            except TimeoutError:
                return rows
            except WebError:
                if not rows:
                    raise
                return rows
            additions = [item for item in extra if item['url'] not in {row['url'] for row in rows}]
            return [*additions, *rows]
        return rows
    finally:
        ADMISSION_HTML.reset(token)


async def _read_hits(hits, school, department, topic, requested_years, notice_terms,
                     notices_only, explicit_urls, faculty_search, deadline, *, indexed_search=None,
                     recommendation_interview=False, prepared=None, observed=None, campus_request=''):
    candidates = {}
    listed_urls = {}
    scope_directories = FACULTY_DIRECTORIES.get((school, department)) if faculty_search and not explicit_urls else None
    faculty_host = urlsplit(scope_directories[0]).hostname if scope_directories else None
    for hit in hits:
        url = official_url(hit['url'], DOMAINS)
        title = hit['title']
        if recommendation_interview and url and admission_index(url,title):
            continue
        if not url or competing_school(title, school):
            continue
        if campus_request and title and not campus_matches(title, campus_request):
            continue
        if not explicit_urls and portal(url, title) and not (notices_only and section_heading(title)):
            name = listed_name(url, title) if faculty_search and department else ''
            if not name:
                continue
            listed_urls[url] = name
        if school in SCHOOL_DOMAINS and institution_domain(url) != SCHOOL_DOMAINS[school]:
            continue
        if faculty_host and urlsplit(url).hostname != faculty_host:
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
    if prepared is not None:
        pages = [prepared[url] for url in selected]
    elif notices_only:
        pages = await read_notice_candidates(selected, topic, deadline)
    else:
        pages = await asyncio.gather(*(read_candidate(url) for url in selected), return_exceptions=True)
        for index, (requested, item) in enumerate(zip(selected, pages)):
            if (requested in listed_urls and not isinstance(item, BaseException)
                    and item[0].get('url') != requested):
                pages[index] = WebError('OFFICIAL_REDIRECT_BLOCKED')
        failed_urls = [url for url, page in zip(selected, pages)
                       if isinstance(page, WebError) and page.code == 'OFFICIAL_CONNECTION_FAILED']
        if indexed_search and failed_urls:
            indexed_pages = await indexed_search(failed_urls)
            pages = [indexed_pages.get(url, page) for url, page in zip(selected, pages)]
        if WORKFLOW_READ_ALL.get() and school and not (faculty_search or explicit_urls):
            from .admission_issuer import confirm_missing_issuers
            pages = await confirm_missing_issuers(pages, school, deadline)
    results = []
    seen = set()
    published_pages = set()
    blocked = False
    for item in pages:
        if isinstance(item, WebError):
            blocked = True
            continue
        if isinstance(item, BaseException):
            raise item
        page, method = item
        if (observed is not None and method != 'official_index'
                and page['url'] in selected and institution_domain(page['url']) == SCHOOL_DOMAINS.get(school)):
            observed[page['url']] = (page, method)
        site_title, text = page['title'], page['text']
        title = page.get('article_heading') or site_title
        cleaned_title, site_labels = split_site_labels(site_title, page.get('site_name'))
        profile = profile_heading(site_title, title, page.get('site_name')) if not notices_only else ''
        if notices_only:
            if not page.get('article_heading') or is_site_label(title, page.get('site_name')):
                title = cleaned_title
        elif profile:
            title = profile
        elif (topic.search(site_title) and not topic.search(title)) or (YEAR.search(site_title) and not YEAR.search(title)):
            title = site_title
        if campus_request and not campus_matches(title, campus_request):
            continue
        if requested_years:
            article_years = set(YEAR.findall(title)) or set(YEAR.findall(text[:1200]))
            if requested_years.isdisjoint(article_years):
                continue
        for heading in (site_title, title):
            if heading.strip():
                text = text.removeprefix(heading.strip() + '\n')
        url = official_url(page['url'], DOMAINS)
        if not url or url in seen or (faculty_host and urlsplit(url).hostname != faculty_host):
            continue
        listed = ''
        if portal(url, title):
            if not faculty_search or url not in listed_urls or competing_school(site_title, school):
                continue
            listed = listed_profile(url, site_title, text, school, department)
            if not listed or listed_urls[url] != listed_name(url, site_title):
                continue
            title = listed_urls[url]
        kind = (page.get('_discovery') or inspect_text(url, title, text)).get('kind')
        if kind in ('home', 'section') or navigation_only_admissions_section(site_title, text):
            continue
        if recommendation_interview and (
                not re.search(r'推免|推荐免试|免试攻读', title + text[:1200])
                or not re.search(r'复试|面试|考核', title + text[:1200])
                or (re.search(r'统考|博士研究生招生', title) and not re.search(r'推免|推荐免试', title))):
            continue
        if notices_only:
            if not NOTICE_TITLE.search(title) or PROFILE_TITLE.search(title) or (NEWS_TITLE.search(title) and not re.search(r'报名(?:即将|即刻|即日|将于[0-9一二三四五六七八九十年月日号时分点：:./ -]{0,30})?结束$', title)):
                continue
            if not all(term.search(title) or term.search(text) for term in notice_terms):
                continue
        excerpt = listed
        if faculty_search and not listed:
            if _conflicting_faculty(page, school, department):
                continue
            if prepared is not None:
                from .faculty_discovery import identified_profile

                identity = identified_profile(page, school)
                if identity and identity[1] == department:
                    title, excerpt = identity[0], identity[2][:260]
                    text = site_title + '\n' + text.lstrip()
                elif (school in site_title and re.search(r'导师.{0,10}一览表', site_title)
                      and department in text and institution_domain(url) == SCHOOL_DOMAINS.get(school)):
                    excerpt = next((line for line in text.splitlines() if department in line), '')[:260]
            context = FACULTY_SCOPE.get()
            if not excerpt and context and context[:2] == (school, department) and (school_owns_page(page, school) or (school in title and institution_domain(url) in context[3])):
                excerpt = directory_excerpt(title, text, department, context[2], school)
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
            if profile and not text.lstrip().startswith(site_title + '\n'):
                text = site_title + '\n' + text.lstrip()
            is_pdf = urlsplit(url).path.casefold().endswith('.pdf') or pdf_target(url)
            if not explicit_urls and method != 'official_index' and not is_pdf and not page.get('text_truncated'):
                same_page = (urlsplit(url).hostname, title, text)
                if same_page in published_pages:
                    continue
                published_pages.add(same_page)
            seen.add(url)
            # A CMS may place the dated H1 outside the body. Retain it only
            # for reading and citation, never to qualify a search hit.
            read_text = text if WORKFLOW_READ_ALL.get() else ''
            if (read_text and method == 'official_reader' and page.get('_verified_intake_heading') == title
                    and title not in read_text.splitlines()):
                read_text = title + '\n' + read_text
            results.append({
                'platform': 'official',
                'title': title or '院校官网原文',
                'url': url,
                'excerpt': excerpt,
                'read_status': 'readable',
                'retrieval_method': method,
                'match_text': text[:12_000],
                **({'verified_section': page['verified_section']} if WORKFLOW_DIRECT_ONLY.get()
                   and page.get('verified_section') and WORKFLOW_READ_ALL.get() else {}),
                'read_text': read_text,
                'text_truncated': page.get('text_truncated') is True or (not WORKFLOW_READ_ALL.get() and len(text)>12_000),
                'invitation': notice_invitation(page, site_labels, school, department),
            })
    if blocked and not results:
        if explicit_urls and len(pages) == 1 and isinstance(pages[0], WebError):
            raise pages[0]
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
    return results


async def search_official_fallback(owner, query, *, original_query, notice_store=None):
    token = WORKFLOW_ORIGINAL_QUERY.set(original_query)
    # School-level policies often publish their eligibility criteria in an attached PDF.
    policy = re.fullmatch(r'([^\s]+大学) (?:20\d{2} )?接收推免生 (?:办法 研究生招生网|报名材料|报名截止时间)', query)
    scope = ADMISSION_HTML.set((policy[1], '')) if policy and not original_query else None
    try:
        return await search_official(owner, query, notice_store=notice_store)
    finally:
        if scope is not None:
            ADMISSION_HTML.reset(scope)
        WORKFLOW_ORIGINAL_QUERY.reset(token)
