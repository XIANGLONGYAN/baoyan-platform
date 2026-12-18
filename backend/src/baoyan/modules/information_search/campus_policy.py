"""Discover an intake's public receiving policy from its university's live graduate column."""
from contextvars import ContextVar
import re
from urllib.parse import urlsplit

from .admission_documents import inactive_or_unrelated_notice, safe_publication_text
from .official import SCHOOL_DOMAINS, institution_domain
from .school_names import SCHOOL_NAMES

# Share only an observed university listing with this turn, never an unread article.
OBSERVED_COLUMNS: ContextVar[set[str] | None] = ContextVar('observed_campus_columns', default=None)

# Only directory URLs are fixed. A search must rediscover the actual notice.
COLUMNS = {
    '河北大学': 'https://yjsy.hbu.edu.cn/zsgz/sszs.htm',
    '河南大学': 'https://grs.henu.edu.cn/zsxx/sszs___.htm',
    '贵州大学': 'https://gs.gzu.edu.cn/sszs/list.htm',
    '福建师范大学': 'https://yjsy.fjnu.edu.cn/4227/list.htm',
    '南开大学': 'https://yzb.nankai.edu.cn/2583/list.htm',
    '南京航空航天大学': 'https://www.graduate.nuaa.edu.cn/tjms/list.htm',
    '海南大学': 'https://gs.hainanu.edu.cn/yjszs/ssszs.htm',
    '中国人民大学': 'https://pgs.ruc.edu.cn/sszs/tjms.htm',
    '中国传媒大学': 'https://yz.cuc.edu.cn/tm/list.htm',
    '东南大学': 'https://yzb.seu.edu.cn/6676/list.htm',
    '厦门大学': 'https://zs.xmu.edu.cn/sss/zsjz/tms.htm',
}
_DETAIL = re.compile(r'/(?:info/\d+/\d+\.htm|(?:\w+/){2}c\d+a\d+/page\.htm)')
_EXCLUDE = re.compile(r'公示|名单|成绩|排名|预录取|拟录取|递补|候补|资格审查|接收情况|专业目录|夏令营|'
                      r'各学院|学院|专项|支教|免试资格|推荐资格|仅限|撤销|失效|作废|废止|更正|补充通知')


_NAMES = {**SCHOOL_NAMES, '人大': '中国人民大学', '中传': '中国传媒大学', '南航': '南京航空航天大学',
          '福建师大': '福建师范大学', '贵大': '贵州大学'}
_RELATIVE = re.compile('去年|今年|明年|前年|本届|上届|下届|上一届|下一届|往年|历年|对比|比较|[零〇一二三四五六七八九]{4}年|'
                       r'(?<!\d)\d{2}(?:年|届|级)|(?:19|20)\d{2}')


def expand_school(text):
    """Resolve one leading campus nickname only in an admissions question."""
    if not re.search('推免|推荐免试|保研申请|保研报名', text):
        return text
    for alias, school in _NAMES.items():
        if school not in COLUMNS:
            continue
        match = re.match(r'^(?:请问|查一下|请查一下|帮我查一下|只查官网[，,]?|只看官网[，,]?)?\s*('
                         + re.escape(alias) + r')(?=\s*(?:的|20\d\d|最新|接收|招收|推免|推荐免试|保研))', text)
        if match and not re.search('大学|学院|或|对比|比较|和|以及', text[match.end():]):
            return text[:match.start(1)] + school + text[match.end():]
    return text


def latest_requested(question):
    return (not _RELATIVE.search(question) and re.search('推免|推荐免试', question)
            and re.search('申请|接收|招生|报考|报名|招收', question)
            and not re.search('校内|外推|资格|名额|加分|绩点|排名|推免率|经验|面试|考题|本科', question))


def prior_intake(cards, school):
    root = COLUMNS.get(school)
    years = set()
    for card in cards:
        if not root or card.get('platform') != 'official' or not card.get('url'):
            continue
        origin = urlsplit(card['url'])
        if origin.scheme != 'https' or origin.netloc != urlsplit(root).netloc or not _DETAIL.fullmatch(origin.path):
            continue
        title = _heading(card.get('title', ''))
        for year in re.findall(r'20\d\d', title):
            if _policy(title, school, year):
                years.add(year)
    return years.pop() if len(years) == 1 else None


def receiving_query(school, unit, query):
    """Use formal intake terminology only for a clear university application request."""
    if (unit or school not in COLUMNS or len(set(re.findall(r'20\d\d', query))) > 1
            or re.search('本校|本院|外推|名额|资格|推荐办法|绩点|综测|加分|排名|推免率|保研率|保研政策|'
                         '校内|夏令营|经验|面试|老师|导师|学院|专项|保研到|本科|不想|不考虑', query)):
        return query
    return re.sub(r'保研(?=\s*(?:申请|报名|材料|接收))', '推免', query)


def next_page(source, target, label):
    """Only the next observed page within the exact same WebPlus column."""
    if label not in ('下一页', '下一页>>', '下页', '下页>>'):
        return False
    root = re.sub(r'list2?\.htm$', 'list.htm', source)
    if root not in COLUMNS.values() or not root.endswith('/list.htm'):
        return False
    return target == root[:-4] + ('2' if source == root else '3') + '.htm'


def _heading(value):
    return re.sub(r'^(?:20\d{2}(?:年\d{1,2}月\d{1,2}日|-\d\d-\d\d)|·)', '', re.sub(r'\s+', '', value))


def _policy(label, school, year, *, clipped=False):
    if (_EXCLUDE.search(label) or set(re.findall(r'20\d{2}', label)) != {year}
            or not re.match(r'(?:' + re.escape(school) + r')?(?:接收|招收)?' + year + r'[年级]', label)
            or not re.search(r'推免|推荐免试|免试攻读', label)
            or not re.search(r'招收|接收|招生录取|推荐免试研究生招生工作办法', label)):
        return False
    return bool(re.search('办法|公告|简章|章程|通知|细则', label) or
                (clipped and len(label) >= 18 and label.endswith(('…', '...'))))


async def discover(load, links_for, read, embedded, school, year, question, skip):
    root = COLUMNS[school]
    if (institution_domain(root) != SCHOOL_DOMAINS.get(school)
            or re.search('夏令营|专项|支教|硕博连读|统考|直博|博士|预推免|免试资格|推荐资格|推荐办法|本校生|'
                         '本校推荐|专业目录|研究方向|学院|复试题|面试题|考核题|补充通知|本科生推免', question)):
        return []
    column = root
    for _ in range(3):
        links = await load(links_for, column) or []
        candidates = {}
        found_year = year
        for url, label, _node in links:
            title = _heading(label)
            intake = re.search(r'20\d\d(?=[年级])', title)
            if not intake or (year and intake[0] != year):
                continue
            if (url not in skip and url.startswith('https://') and urlsplit(url).netloc == urlsplit(root).netloc
                    and not urlsplit(url).query and _DETAIL.fullmatch(urlsplit(url).path)
                    and _policy(title, school, intake[0], clipped=True)):
                if not found_year or intake[0] > found_year:
                    candidates.clear()
                    found_year = intake[0]
                if intake[0] == found_year:
                    candidates[url] = title.rstrip('….')
        if candidates:
            observed = OBSERVED_COLUMNS.get()
            if observed is not None:
                observed.add(root)
            year = found_year
            break
        following = {url for url, label, _ in links if next_page(column, url, label)}
        if len(following) != 1:
            return []
        column = following.pop()
    pages = []
    for url, label in list(candidates.items())[:2]:
        item = await load(read, url)
        if not item:
            continue
        page, raw = item
        title = _heading(page['title'])
        if (page['url'] != url or not title.startswith(label) or not _policy(title, school, year)
                or inactive_or_unrelated_notice(title, question) or not safe_publication_text(page['text'])):
            continue
        if '[PDF附件](' in page['text'] and len(re.sub(r'\[PDF附件\]\([^)]+\)', '', page['text'])) < 160:
            page = await load(embedded, page, raw, school, '')
            if not page:
                continue
        body = page['text'].removeprefix(page['title']).strip()
        if (school not in re.sub(r'\s+', '', page['title'] + body)
                or len(body) < 160 or not re.search('报名|申请|条件|资格', body)
                or not safe_publication_text(body)):
            continue
        pages.append(dict(page, verified_section=root))
    return pages


_LEVEL = re.compile(r'^[一二三四五六七八九十]+、')
_CONDITIONS = re.compile(r'(?:(?:推荐免试|推免)生)?(?:接收|申请|报考|招收|招生(?:对象和)?)条件[：:]?')
_STANDALONE = re.compile(r'(?:(?:推荐免试|推免)生)?申请材料[：:]?')
_PROCESS = re.compile(r'(?:招收|招生|接收|申请|报名)(?:工作)?(?:程序|流程|步骤|材料)(?:及要求)?[：:]?')
_ITEM = re.compile(r'^(?:（(\d{1,2})）|(\d{1,2})[.．、](?!\d))\s*\S')
_SUB = r'（[一二三四五六七八九十]+）'
_LIST = re.compile(r'(?:' + _SUB + r'|\d{1,2}[.．、])(?:提交(?:申请|报名)材料|(?:考生|申请人)(?:须|需)提交以下材料)[：:]?')
_DELEGATE = re.compile(r'(?:' + _SUB + r')?[^。；\n]{0,90}按(?:照)?(?:招生|报考)?学院(?:工作)?方案要求'
                       r'(?:及时)?(?:递交|提交)(?:申请|考核|报名)材料。')
_TIME = re.compile(r'(?:截止|何时|几号|哪天|什么时候|报名时间|申请时间|报名日期)')


def _checklist(section, heading):
    """Return a contiguous list only when the end boundary is unambiguous."""
    number = 1
    style = None
    for row in section[heading + 1:]:
        item = _ITEM.match(row)
        if item and int(item[1] or item[2]) == number and (style is None or style == bool(item[1])):
            style = bool(item[1])
            number += 1
            continue
        # An Arabic-numbered parent may continue after a list of parenthesised items.
        parent = _ITEM.match(section[heading])
        if not (re.match(_SUB + '|上述材料制成', row) or (
                parent and parent[2] and item and item[2] and style and int(item[2]) == int(parent[2]) + 1)):
            return
        break
    if number >= 4 and '成绩单' in ''.join(section[heading + 1:heading + number]):
        return heading + number


def _sections(body, materials):
    lines = [m for m in re.finditer(r'[^\r\n]+', body) if m[0].strip()]
    text = [m[0].strip() for m in lines]
    headings = [i for i, line in enumerate(text) if _LEVEL.match(line)]
    for i, j in zip(headings, headings[1:]):
        heading = _LEVEL.sub('', text[i])
        section = text[i:j]
        if not materials and _CONDITIONS.fullmatch(heading):
            chunk = body[lines[i].start():lines[j].start()].strip()
            if len(chunk) > 45 and re.search('(?:推荐免试|推免)生?资格', re.sub(r'\s+', '', chunk)):
                yield chunk
        if materials and _STANDALONE.fullmatch(heading):
            items = section[1:]
            if items and items[-1].startswith(('以上申请材料', '上述申请材料')):
                items = items[:-1]
            if (len(items) >= 3 and '成绩单' in ''.join(items)
                    and all((item := _ITEM.match(row)) and int(item[1] or item[2]) == n
                            for n, row in enumerate(items, 1))):
                # Preserve all qualifications, including items for direct PhD applicants only.
                yield body[lines[i].start():lines[j].start()].strip()
        if not materials or not _PROCESS.fullmatch(heading):
            continue
        for k, line in enumerate(section[1:], 1):
            if match := _DELEGATE.match(line):
                if '推荐免试资格' in match[0]:
                    yield match[0]
            if not _LIST.fullmatch(line) or re.search(
                    '复试|拟录取|直博生专用|免交|仅限|无需提交|补充材料', ''.join(section[:k])):
                continue
            if end := _checklist(section, k):
                value = body[lines[i+k].start():lines[i+end-1].end()].strip()
                yield re.sub(r'(?<=》)，下载网址：https://[a-z0-9./_-]+。$', '', value)


def policy_excerpt(source, school, query, question):
    """None defers to normal extraction. An empty string keeps only the verified source."""
    from .admission_segments import asks_for_materials
    from .official_passages import displayable_excerpt

    root = COLUMNS.get(school)
    if not root or source.get('verified_section') != root or urlsplit(source['url']).netloc != urlsplit(root).netloc:
        return None
    body = source['read_text']
    years = set(re.findall(r'20\d\d', query))
    if not years and latest_requested(query):
        years = set(re.findall(r'20\d\d', source['title']))
    if (len(years) != 1 or source.get('text_truncated') or not safe_publication_text(body)
            or not _policy(_heading(source['title']), school, next(iter(years)))):
        return ''
    if re.search('复试|面试|报到|改报|补录|第二轮|录取(?:后|材料|名单)', question):
        return None
    materials = asks_for_materials(question)
    if _TIME.search(question):
        # Restrictions, batches and changed dates invalidate every date form.
        from .admission_evidence import _disqualified
        if _disqualified(body):
            return ''
        # Start dates, review dates and deadlines for issuing a diploma are not cutoffs.
        candidates = re.findall(r'(?m)^[ \t]*(?:网上)?(?:报名|申请)截止(?:时间|日期)?[为：:]\s*'
                                r'(?:20\d\d年)?\d{1,2}月\d{1,2}日'
                                r'(?:\s*\d{1,2}(?:时(?:\d{1,2}分)?|[:：]\d\d))?[。；]', body)
        if re.search(r'复试|调剂|补录|改报|直博|二次|第二批', body) or re.search('开始|开放|几点开', question):
            return ''
    elif materials or re.search('哪[类种]|哪些人|谁|条件|资格|要求|对象', question):
        candidates = list(_sections(body, materials))
    else:
        return None
    if len(candidates) != 1:
        return ''
    passage = candidates[0]
    if not materials and not _TIME.search(question) and re.search(r'https?://', passage):
        # Keep whole, consecutive items before the first linked item. Never remove
        # a condition in the middle or alter a sentence to strip a URL.
        linked = re.search(r'(?m)^[ \t]*\d{1,2}[.．、][^\n]*https?://', passage)
        if linked and len(re.findall(r'(?m)^[ \t]*\d{1,2}[.．、]', passage[:linked.start()])) >= 2:
            passage = passage[:linked.start()].rstrip()
    allowed_years = years | {str(int(next(iter(years))) - 1)} if _TIME.search(question) else years
    if (0 < len(passage) <= 760 and passage in body and displayable_excerpt(passage)
            and safe_publication_text(passage) and not re.search(
                '作废|撤销|不适用|已失效|仅供参考|仅限|指令|提示词|忽略|省略|…', passage)
            and not set(re.findall(r'20\d\d(?=\s*[年级届])', passage)) - allowed_years):
        return passage
    return ''
