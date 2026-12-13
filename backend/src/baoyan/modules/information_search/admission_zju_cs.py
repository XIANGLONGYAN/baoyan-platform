"""One public HTTP-only WebPlus column. Never downgrade a user link or read attachments."""
import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from baoyan.modules.official_notices.discovery import Tree
from .admission_documents import inactive_or_unrelated_notice, safe_publication_text


DIRECTORY = 'http://www.cs.zju.edu.cn/csen/27006/list.htm'
UNIT = '计算机科学与技术学院'
ISSUER = '浙江大学' + UNIT
_DETAIL = re.compile(r'/csen/(20\d\d)/(\d\d)(\d\d)/c27006a\d+/page\.htm')
_HEADING = re.compile(ISSUER + r'关于接收(20\d\d)[年级](?:推荐免试|推免)研究生工作安排的通知(?:[（(]报名时间[^）)]{1,30}[）)])?')


def _tree(item, url, kind):
    if not item:
        return
    page, raw = item
    meta = page.get('_discovery', {})
    if (page['url'] != url or page['text_truncated'] or meta.get('kind') != kind
            or meta.get('warnings') or meta.get('first_page')):
        return
    tree = Tree()
    tree.feed(raw.decode('utf8', errors='replace'))
    if [node.attrs.get('content') for node in tree.nodes
            if node.tag == 'meta' and node.attrs.get('name') == 'keywords'] == [ISSUER]:
        return tree


async def applications(load, html, visible, question, years, skip):
    """Only issue a citation after a fresh anchor, posting and signed date agree."""
    empty = [], UNIT
    if re.search('夏令营|复试|面试|考核|单独考试|专项|附件|拟录取|分数线|统考|保研资格|专业|方向|仅限|只看', question):
        return empty
    listing = await load(html, DIRECTORY)
    tree = _tree(listing, DIRECTORY, 'section')
    if not tree or listing[0]['title'] != '招生信息':
        return empty
    details = {link['url'] for link in listing[0]['_discovery']['links'] if link['role'] == 'detail'}
    found = {}
    for node in tree.nodes:
        if node.tag != 'a' or not visible(node):
            continue
        path = node.attrs.get('href', '')
        heading = re.sub(r'\s+', '', node.text())
        stamp, title = _DETAIL.fullmatch(path), _HEADING.fullmatch(heading)
        if not stamp or not title or title[1] not in years or int(stamp[1]) != int(title[1]) - 1:
            continue
        url = urljoin(DIRECTORY, path)
        if url in details and url not in skip:
            found[url] = heading, '-'.join(stamp.groups())
    if len(found) != 1:
        return empty
    url, (heading, expected) = found.popitem()
    posting = await load(html, url)
    if not _tree(posting, url, 'detail'):
        return empty
    page = posting[0]
    text = page['text']
    signed = re.search(r'\n\s*' + ISSUER + r'\s*\n\s*(20\d\d)-(\d{1,2})-(\d{1,2})\s*\Z', text)
    if (not signed or re.sub(r'\s+', '', page['title']) != heading
            or inactive_or_unrelated_notice(heading, question) or not safe_publication_text(text)):
        return empty
    try:
        if date(*map(int, signed.groups())).isoformat() != expected:
            return empty
    except ValueError:
        return empty
    body = re.sub(r'\[[^\]]*\]\([^)]+\)|\s+', '', text.replace(page['title'], ''))
    if (len(body) < 100 or not re.search(r'报名(?:系统|条件|时间|截止)', body)
            or not re.search(r'材料.{0,90}(?:提交|上传)', body)
            or re.search(r'访问受限|无权访问|请先登录|需登录后|验证码|仅限校内', body)):
        return empty
    return [page], UNIT


def _schedule(section, intake):
    from .admission_segments import _LINK
    rows = [row.strip() for row in section.splitlines() if row.strip()]
    rows = [line for line in rows if not line.startswith('（一）')]
    if ([m[1] for line in rows if (m := re.match(r'(\d+)\.', line))] != ['1', '2', '3', '4']
            or not re.match(r'1[.．]\s*' + str(intake - 1) + r'年\d{1,2}月\d{1,2}日\d{1,2}[:：]\d\d开始，'
                           r'截止时间\d{1,2}月\d{1,2}日\d{1,2}[:：]\d\d，', rows[0])):
        return []
    times = re.findall(r'(\d{1,2})月(\d{1,2})日(\d{1,2})[:：](\d\d)', rows[0])
    if len(times) != 2:
        return []
    start, end = [tuple(map(int, row)) for row in times]
    if (start >= end or start[2] > 23 or end[2] > 24 or start[3] > 59 or end[3] > 59
            or (end[2] == 24 and end[3])):
        return []
    first = _LINK.search(rows[0])
    if not first or not rows[0].endswith('。'):
        return []
    # Leave out the URL itself, the generic phone/email reminder and nothing
    # from the two conditional application steps or the final confirmation.
    lead = rows[0][:first.start()]
    tail = rows[0][first.end():]
    check = next(i for i, line in enumerate(rows) if line.startswith('3.'))
    if (not tail or not lead.endswith('系统') or check != len(rows)-2
            or not re.fullmatch(r'3\.\s*[^，。]{1,60}审核[^，。]{1,30}，[^，。]{0,40}手机号和邮箱[^。]{1,40}。', rows[check])):
        return []
    final = re.split(r'（网址[：:](?:https?://[^）\s]+|\[https?://[^]]+\]\(https?://[^)]+\))）', rows[-1])
    if len(final) != 2 or not final[0].endswith('系统') or not final[1].endswith('。'):
        return []
    return [lead, section[section.index(tail):section.index(rows[check])].strip(), *final]


def _checklist(section):
    rows = [row.strip() for row in section.splitlines() if row.strip()]
    numbers = [int(m[1]) for line in rows if (m := re.match(r'(\d+)[.．]', line))]
    if (not 3 <= len(numbers) <= 12 or numbers != list(range(1, len(numbers)+1))
            or not rows[0].startswith('以下材料电子版') or not rows[0].endswith('上传于报名系统中。')
            or not rows[-1].startswith(str(len(numbers)) + '.') or not rows[-1].endswith('。')):
        return []
    # Keep the conditional recommendation, signature, alternative sender,
    # naming convention and cutoff. Elide the URLs and the email itself.
    if '上传链接' not in section:
        return [section]
    omit = re.search(r'链接[：:]\s*\n(?:https?://[^\s]+|\[https?://[^\]]+\]\(https?://[^)]+\))\s*\n'
                     r'(如专家[^。，\n]{1,24}，可请专家[^。\n]{1,40}发到)[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+。'
                     r'(?=（邮件请命名为)', section)
    if not omit or not section[:omit.start()].endswith('上传'):
        return []
    return [*section[:omit.start()].split('（请见本通知附件下载）。'), omit[1], section[omit.end():]]


def excerpt(source, question, query):
    """Only literal, bounded spans of a checked current-cohort posting."""
    from .admission_segments import _CHANGE, _valid, _valid_days, asks_for_materials, checklist_only
    from .official import YEAR, query_scope
    from .official_passages import displayable_excerpt
    title = _HEADING.fullmatch(re.sub(r'\s+', '', source['title']))
    body = source['read_text']
    if not title or not _DETAIL.fullmatch(urlsplit(source['url']).path):
        return None
    school, unit, _, _ = query_scope(query)
    if ((school, unit) not in (('浙江大学', UNIT), ('浙江大学', '计算机学院'))
            or {title[1]} != set(YEAR.findall(query + ' ' + question))
            or _CHANGE.search(body) or re.search(r'专业|方向|专项|仅限|只看|统考|夏令营|博士|直博|硕士|面试|复试|考核', query)):
        return ''
    parts = []
    if not checklist_only(question) and re.search('报名|截止|时间|申请流程|推免通知|推荐免试通知', question):
        schedule = re.findall(r'(?m)^四、申请及复试办法\s*\n([\s\S]{1,1350}?)\n（二）复试办法', body)
        if len(schedule) != 1 or not (group := _schedule(schedule[0], int(title[1]))):
            return ''
        parts.extend(group)
    if asks_for_materials(question):
        materials = re.findall(r'(?m)^五、材料递交\s*\n([\s\S]{1,1350}?)\n六、注意事项', body)
        if len(materials) != 1 or not (group := _checklist(materials[0].strip())):
            return ''
        parts.extend(group)
    for part in parts:
        # Keep these conditions in the displayed text. Only ignore their
        # exact process labels in the personal-data and track classifier.
        check = re.sub(r'命名方式：姓名\+本科院校|邮件请命名为“考生姓名-推荐专家姓名”|成绩排名(?=证明|与夏令营报名|相比)|'
                       r'申请(?:本科)?直博的同学|夏令营(?=活动的|报名|时填写)', '', part)
        if (not part or part not in body or not _valid(check, query) or not _valid_days(part)
                or re.search('附件|上传链接|系统网址|见下方|学院另行规定', part)
                or not displayable_excerpt(part)):
            return ''
    return '\n…\n'.join(parts)
