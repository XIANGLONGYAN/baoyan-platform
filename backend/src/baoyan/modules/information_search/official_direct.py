"""Bounded fallback using only live links in verified university directories."""
import asyncio
from contextvars import ContextVar
import re
from urllib.parse import urljoin, urlsplit

from baoyan.modules.official_notices.discovery import Tree
from baoyan.modules.official_notices.reader import PageText, VSB_PDF, direct_read, download
from baoyan.web_sources import WebError, official_url
from .admission_documents import inactive_or_unrelated_notice, safe_publication_text
from .browser import is_unavailable_page
from . import campus_policy
from .campus_admissions import brochure_section, campus_matches
from .department_alias import resolve_department_alias
from .faculty_roster import read_roster
from .faculty_team_rank import rank_team_members
from .official import (CAMPUS_NOTICE_OFFICES, FACULTY_DIRECTORIES, SCHOOL_DOMAINS, WORKFLOW_SEEN_URLS, YEAR, competing_school, direction_matches,
                       faculty_topic_paths, notice_invitation, portal, query_scope, split_site_labels)

# Per-turn observations contain no URLs, queries or personal data. Directory helpers
# can return [] both before a read and after filtering everything they could read.
DIRECTORY_READS: ContextVar[list[bool] | None] = ContextVar('directory_reads', default=None)

# Entrances only. Every result must be found in a fresh listing and read independently.
_ADMISSIONS = {
    ('中山大学', '材料科学与工程学院'): 'https://mse.sysu.edu.cn/recruit/graduate',
    ('中山大学', '材料学院'): 'https://materials.sysu.edu.cn/admission/graduate-admission',
    ('厦门大学', '能源学院'): 'https://energy.xmu.edu.cn/xwzx/tzgg.htm',
    ('上海交通大学', '机械与动力工程学院'): 'https://me.sjtu.edu.cn/YanJS/mainnotice.html',
    ('中南大学', '计算机学院'): 'https://cse.csu.edu.cn/rcpy/yjsjy/zsxx.htm',
    ('中南大学', '材料科学与工程学院'): 'https://mse.csu.edu.cn/yjsjy/zsxx.htm',
    ('南京大学', '化学学院'): 'https://chem.nju.edu.cn/27024/list.htm',
    ('浙江大学', '材料科学与工程学院'): 'https://mse.zju.edu.cn/ssszs/listm.htm',
    ('复旦大学', '研究生院'): 'https://gsao.fudan.edu.cn/15014/list.htm',
    ('河北师范大学', '研究生院'): 'https://yjsy.hebtu.edu.cn/a/tzgg/index.html',
    ('华东理工大学', '化工学院'): 'https://hgxy.ecust.edu.cn/yjstz_14589/list.htm',
    ('厦门大学', '招生网'): 'https://zs.xmu.edu.cn/sss.htm',
    ('中国传媒大学', '招生处'): 'https://yz.cuc.edu.cn/8549/list.htm',
}
# Graduate-admissions sites with a separate, verified second column.
_ADMISSIONS_PARALLEL = {
    ('厦门大学', '招生网'): 'https://zs.xmu.edu.cn/bss.htm',
    ('浙江大学', '材料科学与工程学院'): 'https://mse.zju.edu.cn/yjszs/list.htm',
}
# Some schools publish incoming recommendations under general notices
# while the postgraduate directory carries only exam outlines.
_ADMISSIONS_EXTRA = {
    ('中南大学', '材料科学与工程学院'): 'https://mse.csu.edu.cn/index/tzgg.htm',
    ('中国传媒大学', '招生处'): 'https://yz.cuc.edu.cn/tm/list.htm',
}
# A summer camp is a separate admission track, never a doctoral listing.
_SUMMER_CAMPS = {
    ('中国传媒大学', '招生处'): 'https://yz.cuc.edu.cn/8544/list.htm',
}
_PROJECTS = {'浙江大学': 'https://pi.zju.edu.cn/67858/list.htm'}
_INTROS = {('浙江大学', '化工学院'): 'http://che.zju.edu.cn/checn/15789/list.htm'}
_PRIVATE = re.compile('名单|成绩|排名|公示|结果|拟录取|拟推荐|递补|候补|资格审查通过')
_RECOMMENDATION = r'推免|推荐免试|免试攻读'
_STAGES = (r'夏令营', _RECOMMENDATION, r'复试|面试|考核', r'考试大纲')


def admission_domain(school):
    """A domain must already be registered, never derived from a subscription."""
    if school in SCHOOL_DOMAINS:
        return SCHOOL_DOMAINS[school]
    from .official import institution_domain
    domains = {institution_domain(url) for (name, _), url in _ADMISSIONS.items() if school == name}
    return domains.pop() if len(domains) == 1 else None


def _block(_):
    raise WebError('OFFICIAL_REDIRECT_BLOCKED')


def _html(url, plan=None):
    host = urlsplit(url).hostname
    doc = download(url, (host,), max_bytes=950_000, check_redirect=_block)
    if doc[0] != url or 'html' not in doc[1].lower() or doc[2].startswith(b'%PDF'):
        return None
    try:
        page = direct_read(url, (host,), attachments=False, downloaded=doc)
    except WebError as error:
        if not plan or error.code != 'OFFICIAL_CONTENT_UNAVAILABLE':
            raise
        # Some VSB sites have no article text, just a single inline PDF.
        # Do not enable generic attachments for directories, lists or profiles.
        page = _inline_plan(url, doc[2], *plan)
        if not page:
            return None
    if page['url'] != url or not page['title'] or is_unavailable_page(page['title'], page['text']):
        return None
    return page, doc[2]


def _visible(node, *, pager=False, allow_footer=False):
    while node:
        if (node.tag in ('script', 'style', 'noscript', 'template') or (node.tag == 'footer' and not allow_footer)
                or node.tag == 'nav' and not (pager and 'pb_sys_common' in node.attrs.get('class', '').split())
                or 'hidden' in node.attrs or node.attrs.get('aria-hidden') == 'true'
                or re.search('display:none|visibility:hidden', re.sub(r'\s+', '', node.attrs.get('style', '')), re.I)):
            return False
        node = node.parent
    return True


def _links(url, issuer=None, archive_of=None):
    item = _html(url)
    if not item:
        return []
    tree = Tree()
    tree.feed(item[1].decode('utf8', errors='replace'))
    details = None
    if archive_of:
        root, unit = archive_of
        meta = item[0].get('_discovery', {})
        if (meta.get('first_page') != root or meta.get('kind') != 'section'
                or unit not in meta.get('identity_text', '') or item[0].get('text_truncated')):
            return []
        details = {row['url'] for row in meta['links'] if row['role'] == 'detail'}
    if issuer:
        # Reconfirm both the publisher and the live detail rows. A saved URL
        # is only a starting point and cannot stand in for today's listing.
        meta = item[0].get('_discovery', {})
        labels = re.split(r'[-—|｜·]', re.sub(r'\s+', '', item[0]['title']))
        if (meta.get('kind') != 'section' or meta.get('first_page')
                or issuer not in labels):
            return []
        details = {row['url'] for row in meta['links'] if row['role'] == 'detail'}
    links = {}
    for node in tree.nodes:
        if node.tag != 'a' or not (href := node.attrs.get('href', '').strip()):
            continue
        pager = url in _ADMISSIONS_EXTRA.values() and node.text().strip() in ('2', '3', '4', '5')
        if not _visible(node, pager=pager):
            continue
        try:
            target = official_url(urljoin(url, href))
        except ValueError:
            continue
        if details is not None and target not in details:
            continue
        if (not target or urlsplit(target).netloc != urlsplit(url).netloc
                or not target.startswith('https://') or urlsplit(target).query
                or target == url or (portal(target, '') and not campus_policy.next_page(url, target, node.text().strip()))
                or not re.fullmatch(
                    r'/[\w./-]+(?:\.html?|\.psp|/\d+)', urlsplit(target).path)):
            continue
        label = re.sub(r'\s+', '', node.attrs.get('title') or node.text())
        if label:
            links.setdefault(target, (label, node))
    return [(target, *item) for target, item in links.items()]


def _notice(label, stages, years, *, listing=False):
    clipped = listing and label.endswith(('...', '…'))
    if _PRIVATE.search(label) or (not clipped and not re.search(r'通知|细则|办法|安排|简章|招生章程|公告|方案|指南|要求|考试大纲|招生计划|报名须知|报考须知', label)):
        return False
    if years and YEAR.search(label) and years.isdisjoint(YEAR.findall(label)):
        return False
    return not stages or all(re.search(stage, label) for stage in stages)


def _next_listing(directory, links):
    """Only a visible page two within the same registered VSB column."""
    if not directory.endswith('.htm'):
        return
    path = re.escape(directory[:-4]) + r'/[1-9]\d{0,4}\.htm'
    matches = {target for target, label, node in links
               if label in ('2', '下页', '下一页') and node.parent and node.parent.tag in ('span', 'li')
               and re.fullmatch(path, target)}
    if len(matches) == 1:
        return matches.pop()


async def _prior_intake(load, directory, links, school, department, stages, years):
    """Follow only observed CMS page links when the previous intake rolled off."""
    if len(years) != 1:
        return []
    year = next(iter(years))
    headings = [label for _, label, _ in links if _notice(label, stages, set(), listing=True)]
    if any(year in h for h in headings) or not any(str(int(year) + 1) in h for h in headings):
        return []
    column = re.escape(directory[:-4]) + r'/[1-9]\d{0,3}\.htm'
    columns = {urlsplit(u).path.rsplit('/', 1)[0] for u, label, _ in links if label in headings}
    pages = {label: url for url, label, node in links
             if label in ('2', '3', '4', '5') and re.fullmatch(column, url)
             and node.parent and 'p_no' in node.parent.attrs.get('class', '').split()}
    issuer = school + department
    for number in sorted(pages, reverse=True):
        rows = await load(_links, pages[number], None, (directory, issuer))
        matches = [item for item in rows or () if urlsplit(item[0]).path.rsplit('/', 1)[0] in columns
                   and item[1].startswith(issuer + year + '年')
                   and _notice(item[1], stages, years) and set(YEAR.findall(item[1])) == years]
        if matches:
            return matches
    return []


def _public_admission(page, issuer, year):
    """Drop only standalone teacher contact rows under a designated consultation heading."""
    from ..official_notices.service import _without_contacts
    title = re.sub(r'\s+', '', page['title'])
    if (page.get('text_truncated') or not title.startswith(issuer + year + '年')
            or set(YEAR.findall(title)) != {year} or not re.search('推免.*考核录取工作通知', title)):
        return
    text = page['text']
    staff = re.compile(r'(?m)^[一二三四五六七八九十]+、咨询方式[ \t]*\r?\n'
                       r'(?:\s*[㐀-鿿]{1,3}老师[（(]0\d{2,3}-\d{7,8}/1[3-9]\d{9}[）)]\s*$){1,4}')
    clean, count = staff.subn('', text)
    if count != 1 or not safe_publication_text(clean):
        return
    clean = re.sub(r'\[([\w.+-]+@[\w.-]+)\]\(mailto:\1\)', '…', clean)
    return dict(page, text=_without_contacts(clean))


def _inline_plan(url, raw, school, department, heading):
    """Check the exact school, visible heading and body link before reading one PDF."""
    issuer = school + department
    if (not heading.startswith(issuer) or not re.fullmatch(
            re.escape(issuer) + r'20\d\d年(?:硕士|博士)研究生(?:第[一二三四五六七八九十\d]{1,2}批次?)?招生计划(?:（增量计划）)?',
            heading)):
        return
    html = raw.decode('utf8', errors='replace')
    parser = PageText()
    parser.feed(html)
    parser.close()
    title = ''.join(parser.title).strip()
    if (title != heading + '-' + issuer or not parser.has_main or ''.join(parser.main).strip()
            or re.search(r'访问验证|安全验证|请输入验证码|访问受限|请先登录|just a moment|access denied',
                         ''.join(v for v in parser.parts if isinstance(v, str)), re.I)):
        return
    tree = Tree()
    tree.feed(html)
    matching = [node for node in tree.nodes if node.tag in ('h1', 'h2', 'h3')
                and _visible(node) and node.text().strip() == heading]
    paths = [match[2] for match in VSB_PDF.finditer(html)]
    if (len(matching) != 1 or len(paths) != 1 or paths != parser.attachments
            or not any(node.tag == 'script' and _visible(node.parent)
                       and any(isinstance(child, str) and VSB_PDF.search(child) for child in node.children)
                       for node in tree.nodes)):
        return
    target = official_url(urljoin(url, paths[0]))
    if not target or urlsplit(target).netloc != urlsplit(url).netloc:
        return
    page = _rules_pdf(dict(url=url, title=title, site_name=issuer, text_truncated=False,
                           _discovery=dict(kind='detail', links=[])), heading, target)
    if not page:
        return
    compact = re.sub(r'\s+', '', page['text'].partition('\n')[2])
    if not re.search(r'学位类型招生专业学习方式招生计划', compact) or '全日制' not in compact:
        return
    return page


def _profile(label, node, url, direction):
    if re.fullmatch(r'/teacher/\d+', urlsplit(url).path):
        card = node.parent
        for _ in range(4):
            if not card or len(card.text()) > 800:
                return ''
            if '研究方向' in card.text():
                if direction and not direction_matches(card.text(), direction):
                    return ''
                return next((c.text().strip().split()[0] for c in card.children
                             if getattr(c, 'tag', '') in ('h3', 'h4') and c.text().strip()), '')
            card = card.parent
    elif re.fullmatch(r'/info/\d+/\d+\.htm', urlsplit(url).path):
        return label
    return ''


def _zju_materials_imprint(page, raw, school, department):
    """Require a signed article and an independent, visible college CMS imprint."""
    if ((school, department) != ('浙江大学', '材料科学与工程学院')
            or not page['title'].removeprefix(school).startswith('材料学院') or page.get('text_truncated')
            or not re.search(r'\n\s*材料科学与工程学院\s*\n\s*20\d\d年\d{1,2}月(?:\d{1,2}日)?\s*\Z', page['text'])):
        return None
    if _visible_imprint(raw, school + department):
        return dict(page, site_name=school + department, _verified_department_alias=(school, department, '材料学院'))
    return None


def _campus_imprint(page, raw, school, department, directory):
    """A campus admission office is a publisher, not a department inferred from a topic."""
    if (not department or CAMPUS_NOTICE_OFFICES.get(school) != department
            or not page['url'].startswith('https://' + urlsplit(directory).netloc + '/')
            or page.get('text_truncated') or page.get('_discovery', {}).get('publication_conflict')):
        return
    issuer = school + department
    title = re.sub(r'\s+', '', page['title'])
    meta = page.get('_discovery', {})
    if not meta.get('publication_text') or issuer not in meta.get('identity_text', ''):
        return
    if school == '厦门大学':
        if not meta.get('chapter_heading') or title != meta['chapter_heading'] + '-' + issuer:
            return
    else:
        # A mention in the article, a navigation link or a partner logo is insufficient.
        parsed = Tree()
        parsed.feed(raw.decode('utf8', errors='replace'))
        markers = [node for node in parsed.nodes if node.tag == 'span'
                   and 'copyright' in node.attrs.get('class', '').split()
                   and re.search(r'Copyright|版权所有|©', node.text(), re.I)]
        if (not title.startswith(school) or len(markers) != 1 or not _visible(markers[0], allow_footer=True)
                or not re.fullmatch(r'Copyright©20\d\d' + re.escape(issuer) + r'(?:版权所有)?',
                                    re.sub(r'\s+', '', markers[0].text()))):
            return
        ancestor = markers[0].parent
        while ancestor and ancestor.tag in ('div', 'p'):
            ancestor = ancestor.parent
        if not ancestor or ancestor.tag != 'footer' or not ancestor.parent or ancestor.parent.tag != 'body':
            return
    return dict(page, site_name=issuer)


def _visible_imprint(raw, label):
    tree = Tree()
    tree.feed(raw.decode('utf8', errors='replace'))
    for node in tree.nodes:
        if (node.tag != 'p' or node.attrs.get('class') != 'copyright' or not _visible(node)
                or len(node.children) != 1 or getattr(node.children[0], 'tag', '') != 'span'):
            continue
        span = node.children[0]
        if span.children != [label] or not _visible(span):
            continue
        parent = node.parent
        while parent and parent.tag == 'div' and _visible(parent):
            if re.search(r'friend|links|content|article', parent.attrs.get('class', ''), re.I):
                break
            if parent.attrs.get('id') == 'footer' and parent.parent and parent.parent.tag == 'body':
                return True
            parent = parent.parent
    return False


def _embedded_rules(page, raw, school, department):
    """Read one inline set of rules, never an arbitrary list of downloadable files."""
    title = re.sub(r'\s+', '', split_site_labels(page['title'], None)[0])
    if (not title.startswith(school + department) or len(set(YEAR.findall(title))) != 1
            or not re.search(r'招生|招收|推免|推荐免试', title)
            or not re.search(r'实施细则|实施方案|工作办法|招生简章|研究生招生办法$', title)
            or _PRIVATE.search(title) or not safe_publication_text(page['text'])):
        return None
    tree = Tree()
    tree.feed(raw.decode('utf8', errors='replace'))
    targets = [node.attrs['pdfsrc'] for node in tree.nodes if node.attrs.get('pdfsrc') and _visible(node)]
    if len(targets) != 1 or not re.fullmatch(r'/_upload/article/files/[\w/-]+\.pdf', targets[0], re.I):
        return None
    target = official_url(urljoin(page['url'], targets[0]))
    if (not target or urlsplit(target).netloc != urlsplit(page['url']).netloc
            or '[PDF附件](' + targets[0] + ')' not in page['text']):
        return None
    return _rules_pdf(page, title, target)


def _signed_application(page, raw, school, department):
    """Accept a short unit name only when both the campus and the PDF sign it."""
    from .department_alias import _abbreviates

    heading, _, site = page['title'].partition('-')
    title = re.sub(r'\s+', '', heading)
    unit = re.match(r'([㐀-鿿]{2,16}学院)20\d\d年', title)
    origin = urlsplit(_ADMISSIONS_EXTRA.get((school, department), ''))
    if (not origin.netloc or not unit or not _abbreviates(unit[1], department)
            or site.strip() != department + '门户网站' or len(set(YEAR.findall(title))) != 1
            or urlsplit(page['url']).netloc != origin.netloc or not page['url'].startswith('https://')
            or school + department not in page.get('_discovery', {}).get('identity_text', '')
            or not re.search(r'(?:推荐免试|推免|免试攻读).{0,18}(?:考核|接收|复试).{0,12}(?:通知|办法|细则|安排)', title)
            or _PRIVATE.search(title) or re.search('预推荐|推荐资格|推免资格', title)
            or not safe_publication_text(page['text'])):
        return None
    # Reuse the reader's literal VSB parser. No script execution or downloads
    # of neighbouring forms, lists, or targets outside the article body.
    html = raw.decode('utf8', errors='replace')
    parser = PageText()
    parser.feed(html)
    parser.close()
    paths = [m[2] for m in VSB_PDF.finditer(html)]
    if len(paths) != 1 or paths != parser.attachments or not paths[0].startswith('/__local/'):
        return None
    target = official_url(urljoin(page['url'], paths[0]))
    if not target or urlsplit(target).netloc != origin.netloc:
        return None
    article = _rules_pdf(page, title, target)
    if not article:
        return None
    issuer = school + department
    text = re.sub(r'\s+', '', article['text'])
    if (not re.search(re.escape(issuer) + r'20\d\d年\d{1,2}月\d{1,2}日$', text)
            or not re.search(r'推免生.{0,20}报名|报名.{0,20}推免生', text)
            or not re.search(r'20\d\d年\d{1,2}月\d{1,2}日[^。；]{0,48}报名', text)
            or re.search(r'已作废|已撤销|停止执行', text)):
        return None
    return dict(article, site_name=issuer, _verified_department_alias=(school, department, unit[1]))


def _rules_pdf(page, title, target):
    host = urlsplit(target).hostname
    doc = download(target, (host,), max_bytes=1_500_000, check_redirect=_block)
    if (doc[0] != target or doc[1].split(';')[0].lower() != 'application/pdf'
            or not doc[2].startswith(b'%PDF-') or not doc[2].rstrip().endswith(b'%%EOF')):
        return None
    pdf = direct_read(target, (host,), attachments=False, downloaded=doc)
    text = pdf['text']
    if (pdf['url'] != target or pdf['text_truncated'] or len(text) < 180
            or title not in re.sub(r'\s+', '', text[:250]) or not safe_publication_text(text)
            or is_unavailable_page(pdf['title'], text)):
        return None
    return dict(page, text=page['title'] + '\n' + text)


async def directory_pages(school, department, question, years, faculty, direction, deadline,
                          *, owner=None, notice_store=None):
    """Return original pages to the normal evidence checks, never a directory as an answer."""
    deadline = min(deadline, asyncio.get_running_loop().time() + 10)

    async def load(fn, *args):
        left = deadline - asyncio.get_running_loop().time()
        result = None
        if left >= .5:
            try:
                result = await asyncio.wait_for(asyncio.to_thread(fn, *args), min(left, 5))
            except (OSError, ValueError, RecursionError):
                pass
        reads = DIRECTORY_READS.get()
        if reads is not None:
            reads.append(bool(result))
        return result

    if faculty and not years:
        from . import faculty_csu, faculty_energy
        if school == faculty_csu.SCHOOL and department in faculty_csu.UNITS:
            pages = await faculty_csu.pages(load, _html, _visible, _block, question, direction)
            return pages, faculty_csu.UNIT
        if (school == faculty_energy.SCHOOL and department in faculty_energy.UNITS
                and faculty_energy.requested(question, direction)):
            return await faculty_energy.pages(load, _html, _visible, question), faculty_energy.UNIT

    if not faculty and re.search(_RECOMMENDATION, question):
        from . import faculty_csu
        if school == faculty_csu.SCHOOL and department in faculty_csu.UNITS:
            department = faculty_csu.UNIT
    key = school, department
    campus = not faculty and department and CAMPUS_NOTICE_OFFICES.get(school) == department
    project = bool(faculty and school in _PROJECTS and department)
    if project and key in _INTROS:
        intro = await load(_html, _INTROS[key])
        resolved = intro and resolve_department_alias(school, department, [intro[0]])
        if not resolved:
            return [], department
        department = resolved['department']
    if project and department == '化学工程与生物工程学院' and school == '浙江大学':
        from .faculty_intersection import ai_request, matching_profiles, requested
        broad = ai_request(question, direction)
        if broad or requested(question):
            profiles = await matching_profiles(load, _html, _visible, WORKFLOW_SEEN_URLS.get())
            if profiles or not broad:
                return profiles, department
    directory = _ADMISSIONS.get(key)
    if not faculty and key in _SUMMER_CAMPS and '夏令营' in question:
        directory = _SUMMER_CAMPS[key]
    if (not faculty and key in _ADMISSIONS_PARALLEL and re.search(r'博士(?!后)', question)
            and not re.search(r'硕士|硕博', question)):
        directory = _ADMISSIONS_PARALLEL[key]
    if faculty:
        directory = _PROJECTS[school] if project else FACULTY_DIRECTORIES.get(key, (None,))[0]
    if (faculty and not directory) or (not faculty and _PRIVATE.search(question)):
        return [], department
    from . import admission_zju_assessment, admission_zju_mse
    if not faculty and (unit := admission_zju_assessment.target(school, department, question, years)):
        pages = await admission_zju_assessment.discover(
            load, _html, _visible, _visible_imprint, unit, question, next(iter(years)), WORKFLOW_SEEN_URLS.get())
        return pages, unit
    if (not faculty and school == admission_zju_mse.UNIT[0]
            and department in (admission_zju_mse.UNIT[1], '材料学院') and admission_zju_mse.requested(question)):
        pages = await admission_zju_mse.discover(load, _links, _html, _visible_imprint,
                                                 _ADMISSIONS[admission_zju_mse.UNIT], years, WORKFLOW_SEEN_URLS.get())
        if pages or '外校' in question:
            return pages, admission_zju_mse.UNIT[1]
    stages = [stage for stage in _STAGES if re.search(stage, question)]
    if not stages and re.search(r'招[生收]|报名', question):
        stages.append(r'招[生收]|接收推荐免试|报名|考试')
        # Degree-specific admissions requests must not spend the three reads
        # on another degree's intake. Keep unspecific or mixed requests broad.
        levels = set(re.findall(r'(?<!硕)博士(?!后)|硕士', question))
        if len(levels) == 1 and '硕博' not in question:
            stages.append(r'(?<!硕)博士(?!后)' if '博士' in levels else '硕士')
    if not faculty and re.search(r'排除|不要|仅限|对比|比较|不含', question):
        return [], department
    if not faculty and not stages and not re.search(r'招[生收]|报名|公告|通知|考试大纲', question):
        return [], department
    if (not faculty and school == '浙江大学' and department in ('计算机学院', '计算机科学与技术学院')
            and _RECOMMENDATION in stages and len(years) == 1):
        from .admission_zju_cs import applications
        return await applications(load, _html, _visible, question, years, WORKFLOW_SEEN_URLS.get())
    if (not faculty and not department and school in campus_policy.COLUMNS
            and (len(years) == 1 or (not years and campus_policy.latest_requested(question)))
            and _RECOMMENDATION in stages):
        return await campus_policy.discover(load, _links, _html, _embedded_rules, school, next(iter(years), ''),
                                            question, WORKFLOW_SEEN_URLS.get()), department
    followed = not directory
    if followed:
        from .followed_directory import verified_url
        domain = admission_domain(school)
        if not (domain and department and owner and notice_store and stages):
            return [], department
        try:
            directory = await asyncio.wait_for(asyncio.to_thread(
                verified_url, notice_store, owner, school, department, domain), .5)
        except TimeoutError:
            return [], department
        if not directory:
            return [], department
    focus = None
    if faculty and not project and not years:
        from .official_passages import joint_research, research_focus
        focus = research_focus(query_scope(question)[-1])
    skip = WORKFLOW_SEEN_URLS.get()
    # A continuation can use the next registered faculty page. The directory
    # is always reread, never a saved list of links.
    sections = {}
    if followed:
        links = await load(_links, directory, school + department)
    elif not faculty and key in _ADMISSIONS_EXTRA and _RECOMMENDATION in stages:
        directories = (_ADMISSIONS_EXTRA[key], directory)
        groups = await asyncio.gather(*(load(_links, page) for page in directories))
        if groups[0] and len(years) == 1 and not any(
                _notice(label, stages, years) and YEAR.search(label) for _, label, _ in groups[1] or ()):
            groups[0] += await _prior_intake(load, directories[0], groups[0], school, department, stages, years)
        links = []
        for section, group in zip(directories, groups):
            for link in group or ():
                if link[0] not in sections:
                    links.append(link)
                    sections[link[0]] = section
    elif faculty and not project and (skip or focus):
        directories = FACULTY_DIRECTORIES[key][:2]
        results = await asyncio.gather(*(load(_links, page) for page in directories))
        links = [link for group in results if group for link in group]
    else:
        links = await load(_links, directory)
        # A dedicated, linked brochure column is more precise than a second page
        # of recent notices. Bound the fallback to one extra listing read.
        if (campus and links and not any(
                '/info/' in url and campus_matches(label, question)
                and _notice(label, stages, years) and (not years or years.intersection(YEAR.findall(label)))
                for url, label, _ in links)
                and (section := brochure_section(directory, links, question))):
            extra = await load(_links, section) or []
            sections.update({url: section for url, _, _ in extra})
            links = links + extra
        elif not faculty and len(years) == 1 and links and not any(
                '/info/' in url and years.intersection(YEAR.findall(label))
                and _notice(label, stages, years, listing=True)
                and (not campus or campus_matches(label, question))
                for url, raw, _ in links for label in [re.sub(r'^20\d\d-\d\d-\d\d', '', raw)]):
            if archive := _next_listing(directory, links):
                links = links + (await load(_links, archive) or [])
    candidates = {}
    for target, label, node in links or ():
        if target in skip:
            continue
        if project:
            # The programme label ranks links only. The roster parser requires
            # an exact department and a teacher-specific research column per row.
            tokens = re.findall(r'[㐀-鿿]{2}', department.removesuffix('学院'))
            score = sum(t in label for t in tokens if t not in ('工程', '科学', '技术'))
            if '项目' in label and score:
                candidates[target] = score, ''
        elif faculty:
            # Roster cards often name just the method. Confirm its relationship
            # with the requested subject on the individual profile below.
            name = _profile(label, node, target, focus[1] if focus else direction)
            if re.fullmatch('[㐀-鿿]{2,4}', name):
                candidates[target] = int(name in question), name
        elif re.fullmatch(r'/(?:info/\d+/\d+\.htm|article/\d+|YanJS/mainnotice/\d+\.html|'
                          r'(?:\w+/){2}c\d+a\d+/pagem?\.htm)', urlsplit(target).path):
            label = re.sub(r'^(?:20\d\d-\d\d-\d\d|·)', '', label)
            # Incoming applicants need the receiving notice, not their home
            # school's undergraduate recommendation procedure.
            outbound = '预推荐|推荐资格|推免资格'
            if (_RECOMMENDATION in stages and re.search('报名|申请|接收', question)
                    and not re.search(outbound, question) and re.search(outbound, label)):
                continue
            if (len(label) >= 10 and not inactive_or_unrelated_notice(label, question)
                    and (not campus or campus_matches(label, question))
                    and _notice(label, stages, years, listing=True)
                    and not competing_school(label, school)):
                signed_alias = (key == admission_zju_mse.UNIT and directory == _ADMISSIONS_PARALLEL[key]
                                and re.fullmatch(r'浙江大学材料学院20\d\d年博士(?:研究)?生招生简章', label))
                if (re.match(re.escape(school) + r'[㐀-鿿]{2,20}学院', label)
                        and not label.startswith(school + department) and not signed_alias):
                    continue
                score = 2 * bool(years.intersection(YEAR.findall(label))) + int(label.startswith(school + department))
                if label in re.sub(r'\s+', '', question):
                    score += 2
                if '招生简章' in question:
                    score = 2 * score + int('招生简章' in label)
                candidates[target] = score, label.rstrip('.…')
    pages = []
    tried_pdf = False
    ordered = sorted(candidates, key=lambda k: -candidates[k][0])
    # In mixed archives prefer the exact brochure and all same-intake alternatives
    # over older rounds. Don't skip the originals unless the brochure was read.
    previous = set()
    brochure = ''
    if (not faculty and not followed and not years and '博士研究生招生简章' in question
            and not re.search('往年|往届|去年|历年|上届|上[一两三]|前年|近[几两三四五2-9]|历史|硕士', question)):
        unit = rf'(?:{re.escape(school)})?{re.escape(department)}'
        intake = re.compile(unit + r'(?:关于延长)?(20\d\d)年(?=博士研究生|春季|“申请)')
        dated = {url: m[1] for url, (_, label) in candidates.items() if urlsplit(url).path.startswith('/article/')
                 and len(set(YEAR.findall(label))) == 1 and (m := intake.match(label))}
        brochure = max((url for url, year in dated.items()
                        if candidates[url][1] == school + department + year + '年博士研究生招生简章'),
                       key=dated.get, default='')
        if brochure:
            previous = {url for url, year in dated.items() if year < dated[brochure]}
            ordered.sort(key=lambda url: (url != brochure, url in previous))
    profiles = {}
    if faculty and not project:
        from .faculty_followup import prioritize
        from .workflow_fallback import named_mentor

        named = named_mentor({}, query_scope(question)[-1])
        if named:
            ordered = [url for url in ordered if candidates[url][1] == named]
        elif any(score for score, _ in candidates.values()):
            ordered = [url for url in ordered if candidates[url][0]]
        else:
            # A rank hint never adds a URL. We must find the link in the current
            # directory and match both identity and research on the profile.
            paths = faculty_topic_paths(directory, (direction or '',))
            ordered.sort(key=lambda url: urlsplit(url).path not in paths)
            if len(ordered) > 3:
                ordered = list(await rank_team_members(
                    school, department, direction, {url: candidates[url] for url in ordered}, deadline))
        ordered = prioritize(ordered, lambda url: (candidates[url][1], url))
        slots = asyncio.Semaphore(2)

        async def profile(url):
            async with slots:
                return url, await load(_html, url)

        profiles = dict(await asyncio.gather(*(profile(url) for url in ordered[:3])))
    for url in ordered[:3]:
        if url in previous and any(p['url'] == brochure and not p.get('text_truncated') for p in pages):
            continue
        if project:
            page = await load(read_roster, url, school, department, direction)
            if page and not is_unavailable_page(page['title'], page['text']):
                pages.append(page)
            continue
        label = candidates[url][1]
        if not faculty and label.startswith(school + department) and '招生计划' in label:
            if tried_pdf:
                continue
            tried_pdf = True
            item = await load(_html, url, (school, department, label))
        else:
            item = profiles.get(url) if faculty else await load(_html, url)
        if not item:
            continue
        page = item[0]
        title, text = page['title'], page['text']
        if followed:
            # Do not infer the department from a mention in the body.
            heading, labels = split_site_labels(re.sub(r'\s+', '', title), None)
            if not (heading.startswith(school + department) or school + department in labels):
                continue
        body = re.sub(r'\[[^\]]*\]\([^)]+\)|\s+', '', text.replace(title, ''))
        if competing_school(title, school) or (not faculty and inactive_or_unrelated_notice(title, question)):
            continue
        if (key in _ADMISSIONS_EXTRA and not faculty and len(years) == 1 and _RECOMMENDATION in stages
                and not safe_publication_text(text)):
            page = _public_admission(page, school + department, next(iter(years)))
            if not page:
                continue
            text = page['text']
            body = re.sub(r'\[[^\]]*\]\([^)]+\)|\s+', '', text.replace(title, ''))
        if (key in _ADMISSIONS_EXTRA and not faculty and b'showVsbpdfIframe' in item[1]
                and re.search(_RECOMMENDATION, title) and title.endswith('-' + department + '门户网站')
                and re.search('报名|申请|接收', question)):
            if tried_pdf or candidates[url][1] not in re.sub(r'\s+', '', title) or not _notice(title, stages, years):
                continue
            tried_pdf = True
            page = await load(_signed_application, page, item[1], school, department)
            if not page:
                continue
            text = body = page['text']
        elif (not faculty and not tried_pdf and len(body) < 60 and '[PDF附件](' in text
                and candidates[url][1] in re.sub(r'\s+', '', title) and _notice(title, stages, years)):
            tried_pdf = True
            page = await load(_embedded_rules, page, item[1], school, department)
            if not page:
                continue
            text = body = page['text']
        if len(body) < 60:
            continue
        if faculty:
            if (split_site_labels(title, None)[0] != candidates[url][1]
                    or not re.search('研究方向|研发方向|主要从事|研究领域|研究兴趣|主要研究', text)
                    or (direction and not direction_matches(text, direction))
                    or (focus and not joint_research(text, focus))):
                continue
        elif (not _notice(title, stages, years) or not safe_publication_text(text)
              or candidates[url][1] not in re.sub(r'\s+', '', title)):
            continue
        elif campus:
            if not campus_matches(title, question):
                continue
            page = _campus_imprint(page, item[1], school, department, directory)
            if not page:
                continue
        elif not page.get('site_name'):
            # Reuse the registered issuing-site rule for departments that omit
            # the university in their body. Do not derive a publisher from a query.
            issuer = notice_invitation(page, [], school, department)
            if issuer:
                page = dict(page, site_name=issuer['school'] + issuer['department'])
            else:
                page = _zju_materials_imprint(page, item[1], school, department) or page
        if not faculty and not followed:
            page = dict(page, verified_section=sections.get(url, directory))
        pages.append(page)
    return pages, department
