"""Read a department's published admission notice and its current attachments.

A university may replace a PDF without changing the notice URL. Keep the article
as the citation, read its embedded rules, and never harvest neighbouring rosters.
"""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import BoundedSemaphore
from time import monotonic
from unicodedata import normalize
import re
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree
import zipfile
import zlib

from baoyan.modules.official_notices.discovery import Tree
from baoyan.modules.official_notices.reader import MAX_TEXT_CHARS, direct_read, download
from baoyan.web_sources import DEFAULT_DOMAINS, WebError, official_url

# Verified issuing directories only. No articles, attachment paths or dates are stored.
BULLETINS = {
    ('南京大学', '计算机学院'): 'https://cs.nju.edu.cn/1702/list1.htm',
}
_STUDENT_LIST = re.compile(r'名单|公示|结果|成绩排名|拟录取|拟推荐|递补|候补')
_APPLICATION = re.compile(r'(?:接收|招收).{0,15}(?:推荐免试|推免).{0,18}(?:细则|通知|方案|办法|安排|公告|简章)')
_CHECKLIST = re.compile(r'(?:申请|提交|报考|报名)材料清单')
_WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _compact(text):
    return re.sub(r'\s+', '', text)


_AMENDMENT = re.compile(r'更正|修订|修正|补充|变更|勘误|作废|替代|更新版')
_EXCLUDED = re.compile('专项|夏令营|直博|校内|遴选|推荐资格')
_ATTACHMENT = re.compile(r'/(?:viewer|download|attachment)(?:[./?]|$)|[?&](?:file|download|attachment)=|'
                         r'\.(?:pdf|docx?|xlsx?|zip|rar)(?:$|[/?&#.])', re.I)
_PAGE = re.compile(r'\d{1,2}/\d{1,2}|[-—]?\d{1,2}[-—]?|附件[一二三四五六七八九十\d]*[：:]?')
_PRIVATE = re.compile(
    r'(?:姓名|申请人|考生|学生)[:：][㐀-鿿]{2,5}(?=$|[，,。；;、（(]|[0-9]|(?:学号|编号|手机|邮箱|性别|专业|学院))|'
    r'(?:[0-9][-()]*){15}|1[3-9](?:[-()]?[0-9]){9}')
_TABLE = re.compile(
    r'(?:考生编号|报名号|报名编号|申请编号|准考证号|学号|序号|身份证号)(?:考生|学生|申请人)?姓名|'
    r'姓名(?:考生编号|报名号|身份证号|学号|性别|毕业院校|本科院校|报考专业|申请专业|复试成绩|总成绩|得分|录取专业)')
_OPTIONAL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='admission-docx')
_CAPACITY = BoundedSemaphore(2)


def inactive_or_unrelated_notice(heading, question):
    """A withdrawn draft or an unrelated special track is not a live general call."""
    title = _compact(heading)
    if re.search(r'作废|已撤(?:回|销)|已废止|已失效|征求意见(?:稿)?|讨论稿|草案|草稿|拟定稿', title):
        return True
    categories = (r'退役|士兵计划', r'少数民族|少民骨干|少骨|民族骨干|骨干计划')
    found = {i for i, pattern in enumerate(categories) if re.search(pattern, title)}
    asked = {i for i, pattern in enumerate(categories) if re.search(pattern, question)}
    if not found and '专项' not in title:
        return False
    if re.search(r'非专项|普通推免|(?:不含|不考虑|不要|不看|排除).{0,8}专项', question):
        return True
    return not bool(found & asked) if asked else '专项' not in question


def safe_publication_text(text):
    """Distinguish instructions about a roster or ID copy from actual personal records."""
    if not text:
        return False
    lines = [_compact(line) for line in normalize('NFKC', text).splitlines() if line.strip()]
    compact = ''.join(lines)
    if (not compact or _TABLE.search(compact) or re.search(
            r'(?:报名号|申请编号|考生编号|准考证号|学号|身份证号(?:码)?)[:：]?[A-Za-z]{0,5}\d{4,}|'
            r'姓名[:：][㐀-鿿]{2,5}(?:学号|编号|手机|邮箱|性别|专业|学院|\d|$)', compact)):
        return False
    # A colon can introduce instructions for a group of applicants. Exempt only
    # that grammatical prefix; still examine the remainder for names and IDs.
    instruction = re.compile(r'((?:硕博连读|普通招考|直接攻博)考生):(?=参照学院通知[,，])')
    return not any(_PRIVATE.search(instruction.sub(r'\1', line)) or re.fullmatch(
        r'(?:附件[一二三四五六七八九十\d]*[:：、.]?)?(?:拟录取|复试|入围|候补|递补|推免生|推荐免试生|拟接收)'
        r'(?:考生|学生|人员)?名单(?:[（(].*[)）])?', line) for line in lines)


def _phase(label):
    for stage in ('报名|申请材料|材料提交|材料补交', '复试|面试|笔试|考核', '资格审查|初审', '录取|确认'):
        if re.search(stage, label):
            return stage
    return ''


def _amendment(label, rule, school, department, year):
    if (not _AMENDMENT.search(label) or _EXCLUDED.search(label) or _STUDENT_LIST.search(label)
            or year not in label or not re.search(r'推免|推荐免试', label)):
        return False
    if rule and rule in label:
        return True
    if ('大学' in label and school not in label) or ('学院' in label and department not in label):
        return False
    return _phase(label) == _phase(rule)


def safe_publication_hits(hits, school, department, year):
    """Only allow scoped HTML rules through the ordinary reader after a failed lookup."""
    if not school or not department or not year:
        return []
    allowed = []
    labels = [_compact(hit.get('title') or '') for hit in hits]
    for hit, title in zip(hits, labels):
        url = official_url(hit.get('url'))
        if (not url or not url.startswith('https://') or _ATTACHMENT.search(unquote(url))
                or not urlsplit(url).path.lower().endswith(('.htm', '.html', '.shtml', '.psp'))
                or _STUDENT_LIST.search(title) or _EXCLUDED.search(title) or _AMENDMENT.search(title)
                or school + department not in title or year not in title or not _APPLICATION.search(title)):
            continue
        if not any(_amendment(label, title, school, department, year) for label in labels):
            allowed.append(hit)
    return allowed


def _matches_heading(text, title):
    # PDF page counters and a split title are common. A quote in a preamble,
    # a bibliography, or the title of a different attachment is not a heading.
    heading = ''
    for line in text.splitlines()[:10]:
        line = _compact(line)
        if not line or (not heading and _PAGE.fullmatch(line)):
            continue
        heading += line
        if heading == title:
            return True
        if not title.startswith(heading):
            break
    return False


def publication_listing(school, department, question, years, hits, domain):
    """Use a verified listing or an actual school-scoped search hit, never a guessed parent."""
    if (not school or not department or len(years) != 1 or not re.search('推免|推荐免试', question)
            or _STUDENT_LIST.search(question) or re.search('夏令营|校内|推荐资格|推免资格|加分|推荐工作|遴选|比较|对比', question)):
        return None
    fixed = BULLETINS.get((school, department))
    if fixed:
        return fixed
    if not domain:
        return None
    for hit in hits:
        url = official_url(hit.get('url'))
        title = _compact(hit.get('title') or '')
        if (url and urlsplit(url).scheme == 'https' and urlsplit(url).hostname.endswith('.' + domain)
                and school + department in title and re.search(r'/list\d*\.html?$', urlsplit(url).path)
                and re.search('系内公告|通知公告|研究生招生|招生公告', title)):
            return url
    return None


def _read_file(url):
    """No redirects to other sites, login pages or replacement downloads."""
    def reject_redirect(_):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    return download(url, DEFAULT_DOMAINS, check_redirect=reject_redirect)


def _same_site(base, href, suffix=''):
    if not href:
        return None
    try:
        target = official_url(urljoin(base, href))
    except ValueError:
        return None
    if target:
        uri = urlsplit(target)
        if uri.scheme == 'https' and uri.netloc == urlsplit(base).netloc and uri.path.lower().endswith(suffix):
            return target
    return None


def _checklist_text(raw, label):
    """Read only small, unencrypted Word XML. No extraction, macros or external relationships."""
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        parts = [e for e in entries if e.filename == 'word/document.xml']
        if (len(entries) > 300 or len(parts) != 1 or parts[0].file_size > 512_000
                or parts[0].compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or any(e.flag_bits & 1 or e.filename.lower().endswith('vbaproject.bin') for e in entries)):
            return ''
        with archive.open(parts[0]) as part:
            xml = part.read(512_001)
        if len(xml) > 512_000 or b'<!' in xml or b'\0' in xml:
            return ''
    root = ElementTree.fromstring(xml.decode('utf-8-sig'))
    if root.tag != _WORD + 'document':
        return ''
    lines = [''.join(t.text or '' for t in p.iter(_WORD + 't')).strip() for p in root.iter(_WORD + 'p')]
    lines = [s for s in lines if s]
    stem = re.sub(r'^附件[一二三四五六七八九十\d]*[.：:、]*', '', _compact(label))[:-5]
    heading = re.sub(r'^附件[一二三四五六七八九十\d]*[.：:、]*', '', _compact(''.join(lines[:4])))
    if not stem or not heading.startswith(stem):
        return ''
    # Do not include the applicant details block above the numbered requirements.
    start = next((i for i, line in enumerate(lines) if re.match(r'^1[.．、]', line)), None)
    if start is None:
        return ''
    body = re.split(r'(?m)^(?:本人承诺|申请人[（(：:]|签名[（(：:])', '\n'.join(lines[start:]), 1)[0].strip()
    if (len(body) > 6000 or not safe_publication_text(body) or re.search(r'身份证号|准考证号|学号[：:]|\d{11}|@|名单', body)
            or not re.search(r'(?m)^2[.．、]', body)):
        return ''
    return stem + '\n' + body


def _checklist(page, school, year):
    candidates = {}
    for link in page['_discovery'].get('links', []):
        label = _compact(link.get('label', ''))
        url = _same_site(page['url'], link.get('url'), '.docx')
        if (not url or not label.endswith('.docx') or school + year not in label or _STUDENT_LIST.search(label)
                or not _CHECKLIST.search(label)):
            continue
        candidates[url] = label
    if len(candidates) != 1:
        return ''
    url, label = next(iter(candidates.items()))
    try:
        _, _, raw = _read_file(url)
        return _checklist_text(raw, label)
    except (WebError, ValueError, KeyError, OSError, zipfile.BadZipFile, ElementTree.ParseError,
            UnicodeError, NotImplementedError, RuntimeError, zlib.error, EOFError):
        return ''


def _optional_checklist(page, school, year, deadline):
    # Reserve time for the verified rules. Slow optional downloads cannot
    # accumulate in the executor or displace a completed PDF result.
    remaining = deadline - monotonic()
    if remaining < 0.1 or not _CAPACITY.acquire(blocking=False):
        return ''
    try:
        future = _OPTIONAL.submit(_checklist, page, school, year)
    except RuntimeError:
        _CAPACITY.release()
        return ''
    future.add_done_callback(lambda _: _CAPACITY.release())
    try:
        return future.result(timeout=min(3.0, remaining))
    except TimeoutError:
        return ''


_FOLIO = re.compile(r'([1-9]\d?)\s*/\s*([1-9]\d?)')
_ITEM = re.compile(
    r'^(?:[一二三四五六七八九十百]+、|第[一二三四五六七八九十百\d]+[章节条]|'
    r'[（(][一二三四五六七八九十百\d]+[）)]|\d{1,2}[.．、](?=\D|\d{1,2}月|20\d\d年|$)|'
    r'[^。！？；，、：]{1,14}(?<!\d)[：:](?!//))')


def _unwrap_rules(text):
    """Keep each numbered requirement and its conditions in the same evidence span."""
    lines = [line.strip() for line in text.splitlines()]
    # A printed page header can interrupt a single sentence. A lone fraction
    # (e.g. a date or a ranking) does not establish that a document is paginated.
    markers = [match.groups() for line in lines if (match := _FOLIO.fullmatch(line))]
    pages = {total for _, total in markers if int(total) > 1 and ('1', total) in markers
             and (total, total) in markers}
    if not pages and not any(re.match(r'^\d{1,2}[.．、](?=\D|\d{1,2}月|20\d\d年|$)', line) for line in lines):
        return text
    parts = []
    new = True
    for line in lines:
        if not line:
            new = True
            continue
        marker = _FOLIO.fullmatch(line)
        if marker and marker[2] in pages and int(marker[1]) <= int(marker[2]):
            continue
        if marker:
            parts.append(line)
            new = True
            continue
        if (new or _ITEM.match(line) or len(parts[-1]) + len(line) > 720
                or parts[-1].endswith(('。', '！', '？', '：', '；', '细则', '办法', '简章'))):
            parts.append(line)
        else:
            parts[-1] += line
        new = False
    return '\n'.join(parts)


def _embedded_rules(page, html, title):
    tree = Tree()
    tree.feed(html.decode('utf-8', errors='replace'))
    # A linked list of candidates can be the next attachment after the embedded article.
    pdfs = {_same_site(page['url'], node.attrs.get('pdfsrc'), '.pdf') for node in tree.nodes
            if node.attrs.get('pdfsrc')}
    if len(pdfs) != 1 or not (url := next(iter(pdfs))):
        return ''
    document = _read_file(url)
    if not document[2].startswith(b'%PDF-'):
        return ''
    pdf = direct_read(url, DEFAULT_DOMAINS, attachments=False, downloaded=document)
    if (pdf['text_truncated'] or not _matches_heading(pdf['text'], title)
            or not safe_publication_text(pdf['text'])):
        return ''
    return _unwrap_rules(pdf['text'])


def read_publication(listing, school, department, year, *, timeout=9.0):
    """Read only a current, unambiguous publication within the caller's budget."""
    if timeout <= 0 or not official_url(listing) or _ATTACHMENT.search(unquote(listing)):
        return None
    try:
        return _publication(listing, school, department, year, monotonic() + timeout)
    except WebError:
        raise
    except (ValueError, RecursionError):
        return None


def _publication(listing, school, department, year, deadline):
    """Return a single verified notice from a current listing. Do not reuse an old PDF hint."""
    from .browser import is_unavailable_page

    index = direct_read(listing, DEFAULT_DOMAINS, attachments=False, downloaded=_read_file(listing))
    if index['url'] != listing or is_unavailable_page(index['title'], index['text']):
        return None
    prefix = school + department + year
    candidates = {}
    for link in index['_discovery'].get('links', []):
        label = _compact(link.get('label', ''))
        target = _same_site(listing, link.get('url'), ('.htm', '.html'))
        if (target and not _ATTACHMENT.search(unquote(target)) and label.startswith(prefix) and _APPLICATION.search(label)
                and not _STUDENT_LIST.search(label) and not _EXCLUDED.search(label) and not _AMENDMENT.search(label)):
            candidates[target] = label
    if any(_amendment(_compact(link.get('label') or ''), expected, school, department, year)
           for link in index['_discovery'].get('links', []) for expected in (candidates.values() or [''])):
        # The caller must not reopen an old index hit when only the listing
        # knows about a correction.
        raise WebError('OFFICIAL_PUBLICATION_AMENDED')
    if len(candidates) != 1 or monotonic() >= deadline:
        return None
    url, expected = next(iter(candidates.items()))
    document = _read_file(url)
    if 'html' not in document[1].lower() or document[0] != url:
        return None
    page = direct_read(url, DEFAULT_DOMAINS, attachments=False, downloaded=document)
    if (_compact(page['title']) != expected or is_unavailable_page(page['title'], page['text'])
            or page['_discovery'].get('kind') in ('home', 'section')):
        return None
    if monotonic() >= deadline:
        return None
    body = _embedded_rules(page, document[2], expected)
    if not body:
        return None
    checklist = _optional_checklist(page, school, year, deadline)
    if checklist and len(body) + len(checklist) + 2 <= MAX_TEXT_CHARS:
        body += '\n\n' + checklist
    return {'url': url, 'title': page['title'], 'text': body, 'text_truncated': False,
            '_discovery': {'kind': 'detail', 'links': []}}
