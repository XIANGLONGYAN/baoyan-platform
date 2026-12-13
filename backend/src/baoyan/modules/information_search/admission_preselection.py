"""Find a dated receiving-college notice via its actual admissions directory."""
from datetime import datetime, timedelta, timezone
import re
from time import monotonic
from urllib.parse import urlsplit

from baoyan.modules.official_notices.discovery import clean
from baoyan.modules.official_notices.reader import direct_read, download
from baoyan.web_sources import WebError, official_url
from .admission_documents import safe_publication_text


# Public issuing sections only. No article, application date or title is pinned.
SECTIONS = {('复旦大学', '管理学院'): 'https://www.fdsm.fudan.edu.cn/upec/zsxx_graduate/list.psp'}
_LIST = re.compile(r'/listm?\d*\.(?:psp|html?)$', re.I)
_IGNORE = re.compile('名单|公示|结果|校内|本科生推荐|推荐资格|推免资格|加分|遴选|夏令营|专项|港澳台|国际生|'
                     '专硕|专业硕士|更正|补充|转发|转载|对比|比较|不要|排除')
_DATE = re.compile(r'20\d\d[-./]\d{1,2}[-./]\d{1,2}$')


def eligible(question):
    return bool(re.search('预选拔|预审|预推免', question)
                and re.search('接收|推免|推荐免试|招生|招收|面试|复试', question)
                and not _IGNORE.search(question))


def safe_fallback(hits):
    # Do not send a stale or rejected notice through a second, unscoped
    # reader. Independent admissions pages can still supply other information.
    return [hit for hit in hits if not re.search('预选拔|预审|预推免|名单|公示', hit.get('title', ''))]


def _scope(question, years):
    # A notice for the 2025 cohort may have opened applications in 2024.
    text = clean(question)
    cohort = set(re.findall(r'(20\d\d)(?:级|届)', text))
    dated = {name: set(re.findall(r'(20\d\d)年(?:的)?(?:' + verbs + ')', text))
             for name, verbs in [('publication', '发布|公布|发文'), ('registration', '报名|开放报名|申请')]}
    cohort |= years - dated['publication'] - dated['registration']
    return cohort, dated


def _cohort(label, issuer):
    title = _DATE.sub('', clean(label))
    if (_IGNORE.search(title) or not re.search('预选拔|预审|预推免', title)
            or not re.search('推免|推荐免试', title) or not re.search('招[生收]|接收', title)
            or not re.search('通知|公告|安排|办法|细则|简章', title)):
        return None
    match = re.match(r'(?:关于)?' + re.escape(issuer) + r'(?:关于)?(20\d\d)[年级届]', title)
    return (match[1], title) if match else None


def _read(url):
    def blocked(_):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    domain = (urlsplit(url).hostname,)
    item = download(url, domain, check_redirect=blocked)
    if item[0] != url or 'html' not in item[1].lower() or item[2].startswith(b'%PDF'):
        return None
    return direct_read(url, domain, attachments=False, downloaded=item)


def preselection(hits, school, department, domain, question, years, timeout):
    """One listing and one actual HTML article at most. A listing alone is never evidence."""
    limit = monotonic() + timeout
    cohort, dated = _scope(question, years)
    if not domain or timeout <= 0 or len(cohort) > 1 or any(len(values) > 1 for values in dated.values()):
        return None
    current = datetime.now(timezone(timedelta(hours=8))).year
    latest = bool(re.search('今年|本年|当前|当年|本届|最新|现行', question))
    options = {}
    section = SECTIONS.get((school, department))

    def consider(url, label):
        if (not url or not url.startswith('https://') or urlsplit(url).query or _LIST.search(urlsplit(url).path)
                or not urlsplit(url).path.lower().endswith(('.htm', '.html', '.psp', '.shtml'))):
            return
        parsed = _cohort(label, school + department)
        if parsed and (not cohort or parsed[0] in cohort) and (not latest or int(parsed[0]) >= current):
            options[url] = parsed

    for hit in hits:
        url = official_url(hit.get('url'), (domain,))
        if not url or not url.startswith('https://'):
            continue
        if _LIST.search(urlsplit(url).path):
            section = section or url
        else:
            consider(url, hit.get('title', ''))
    if (section and official_url(section, (domain,)) and monotonic() < limit
            and not any(cohort or int(year) >= current for year, _ in options.values())):
        try:
            page = _read(section)
        except (WebError, OSError, ValueError, RecursionError):
            page = None
        for link in (page or {}).get('_discovery', {}).get('links', []):
            url = official_url(link['url'], (domain,))
            if link['role'] == 'detail' and url and urlsplit(url).netloc == urlsplit(section).netloc:
                consider(url, link.get('label', ''))
    if not options or monotonic() >= limit:
        return None
    url = max(options, key=lambda key: options[key][0])
    year, title = options[url]
    page = _read(url)
    if not page or clean(page['title']) != title or page['text_truncated']:
        return None
    body = page['text'].replace(page['title'], '')
    if (not safe_publication_text(body) or not re.search('预选拔|预审|预推免', body)
            or not re.search('报名|申请|考核|面试', body)
            or not re.search(year + '[年级届]', clean(body))):
        return None
    for stamp in dated['publication']:
        if not re.search(r'(?m)^\s*(?:发布时间[:：]\s*)?' + stamp + r'[-./年]\d{1,2}[-./月]\d{1,2}', body[:500]):
            return None
    for stamp in dated['registration']:
        if not re.search(r'(?:报名|申请|开放).{0,25}?' + stamp + r'年\d{1,2}月', clean(body)):
            return None
    excerpt = next((line.strip()[:260] for line in body.splitlines()
                    if len(line.strip()) > 25 and year in line and re.search('报名|申请|开放', line)), '')
    return page, year, int(year) < current, excerpt
