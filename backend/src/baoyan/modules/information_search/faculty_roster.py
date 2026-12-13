"""Read only faculty fields from an already scoped university roster page."""
import re
from unicodedata import normalize
from urllib.parse import urlsplit

from baoyan.modules.official_notices.discovery import Node, Tree, clean
from baoyan.modules.official_notices.reader import download
from baoyan.web_sources import WebError, official_url


_NAMES = {'导师', '导师姓名', '校内导师', '校内导师姓名', '招生导师', '招生导师姓名', '教师姓名', '指导教师姓名'}
_UNITS = {'导师所在专业学院', '导师所在学院', '所属学院', '所在学院', '所在院系', '所属院系', '所在单位', '学院', '院系'}
_TOPICS = {'研究方向', '主要研究方向', '培养研究方向', '专业方向', '主要研究领域', '研究领域',
           '拟研究课题名称', '拟研究课题', '课题名称', '研究内容', '主要研究内容', '研究方向及内容'}
_STUDENT = re.compile(r'学生|考生|学号|报名号|准考证|申请人|学员|拟录取|拟推荐|复试名单|录取名单|双选结果|答辩|获奖')
_CONTACT = re.compile(
    r'@|https?:|www\.|[a-z0-9-]+\.[a-z]{2,}|邮箱|电话|手机|联系方式|微信|QQ|住址|地址|个人主页|'
    r'(?:\d[-().+、]*){7}|[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]', re.I,
)
_AI = re.compile(r'(?<![a-z])(?:ai(?:\s*for\s*science|4s)?|ml)(?![a-z])|人工智能|机器学习|深度学习', re.I)


def _safe(value):
    text = normalize('NFKC', clean(value))
    return not (_STUDENT.search(text) or _CONTACT.search(text))


def _hidden(node):
    attrs = node.attrs
    return ('hidden' in attrs or attrs.get('aria-hidden') == 'true'
            or re.search(r'display:none|visibility:hidden', clean(attrs.get('style')).casefold()))


def _field(node):
    if _hidden(node) or node.tag in ('table', 'script', 'style', 'noscript', 'svg', 'template', 'iframe'):
        return ''
    return ''.join(_field(c) if isinstance(c, Node) else c for c in node.children)


def _rows(table):
    for node in table.children:
        if not isinstance(node, Node):
            continue
        if node.tag == 'tr':
            yield [cell for cell in node.children if isinstance(cell, Node) and cell.tag in ('th', 'td')]
        elif node.tag in ('tbody', 'thead', 'tfoot'):
            yield from _rows(node)


def _span(cell, key):
    raw = cell.attrs.get(key, '1').strip()
    if not re.fullmatch('[1-9][0-9]{0,2}', raw):
        raise ValueError('Ambiguous roster span')
    return int(raw)


def _grid(rows, width):
    """A carried cell occupies its original column, never the next free column."""
    carry = {}
    for index, cells in enumerate(rows):
        values = [None] * width
        for column, (until, cell) in carry.items():
            if until > index:
                values[column] = cell
        column = 0
        for cell in cells:
            while column < width and values[column] is not None:
                column += 1
            right = column + _span(cell, 'colspan')
            until = index + _span(cell, 'rowspan')
            if right > width or until > len(rows) or any(values[column:right]):
                raise ValueError('Overlapping roster cells')
            for pos in range(column, right):
                carry[pos] = until, cell
                values[pos] = cell
            column = right
        if None in values:
            raise ValueError('Incomplete roster row')
        yield values


def _rank(text, direction):
    if not direction or not _AI.search(direction):
        return 3 if direction.casefold() in text.casefold() else 0
    # A partial subject match is a retrieval hint only. Do not append any
    # requested methods, inferred interests or explanatory text to the row.
    domain = _AI.sub('', direction)
    domain = re.sub(r'^[+＋\s]*(?:用于|应用于|辅助|驱动|赋能|结合|做)?|(?:相关|领域|方向)$', '', domain).strip()
    domain = re.sub(r'(?:设计|开发|优化|筛选|制备)$', '', domain)
    if domain == '催化剂':
        domain = '催化'
    if domain and domain.casefold() not in text.casefold():
        return 0
    if _AI.search(text):
        return 3 if direction.casefold() in text.casefold() else 2
    return 1 if domain else 0


def _candidates(table, school, department, direction):
    rows = list(_rows(table))
    if not 2 <= len(rows) <= 1000:
        return []
    for index, cells in enumerate(rows[:4]):
        if not 1 <= len(cells) <= 32:
            return []
        headers = [clean(_field(c)) for c in cells]
        if any(_STUDENT.search(h) or h == '姓名' for h in headers):
            return []
        if len(cells) == 1:
            continue
        names, units, topics = ([i for i, h in enumerate(headers) if h in allowed]
                                for allowed in (_NAMES, _UNITS, _TOPICS))
        if (len(names) != 1 or len(units) != 1 or not topics
                or any(_span(c, 'colspan') != 1 or _span(c, 'rowspan') != 1 for c in cells)):
            return []
        break
    else:
        return []
    entries = []
    for row in _grid(rows[index+1:], len(headers)):
        fields = [*names, *units, *topics]
        if any(_hidden(row[j].parent) or _span(row[j], 'colspan') != 1 for j in fields):
            continue
        name, unit = (clean(_field(row[j])) for j in (names[0], units[0]))
        if unit not in {department, school + department} or not re.fullmatch('[㐀-鿿]{2,5}', name):
            continue
        if name in _NAMES | {'待定', '暂无', '待公布', '待确认', '未定'} or not _safe(name + unit):
            continue
        details = []
        for col in topics:
            value = ' '.join(_field(row[col]).split())
            if 2 <= len(value) <= 200 and _safe(value):
                details.append((headers[col], value))
        if details and (score := _rank(' '.join(value for _, value in details), direction)):
            fields = [(headers[names[0]], name), (headers[units[0]], unit), *details]
            entries.append((score, '；'.join(f'{label}：{value}' for label, value in fields)))
    return entries


def read_roster(url: str, school: str, department: str, direction: str = '') -> dict | None:
    """Caller establishes university ownership. Never follow another host or expose raw HTML."""
    url = official_url(url)
    school, department = clean(school), clean(department)
    if not url or not school or not department:
        return None
    host = urlsplit(url).hostname

    def same_host(target):
        if urlsplit(target).hostname != host:
            raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    try:
        final, mime, raw = download(url, (host,), check_redirect=same_host)
        if not official_url(final, (host,)) or urlsplit(final).hostname != host or 'html' not in mime.lower():
            return None
        tree = Tree()
        tree.feed(raw.decode('gb18030' if re.search('gb(?:k|2312|18030)', mime, re.I) else 'utf-8'))
        title = next((clean(node.text()) for node in tree.nodes if node.tag == 'title'), '')
        if (len(title) > 150 or not _safe(title) or '导师' not in title
                or not re.search(r'一览表|名录|名单|目录|汇总表|信息表', title)
                or not re.search(r'(?:^|关于|年|级|届|[（(【“\d])' + re.escape(school), title)
                or '大学' in title.replace(school, '')):
            return None
        found = []
        for table in (n for n in tree.nodes if n.tag == 'table' and not _hidden(n)):
            found.extend(_candidates(table, school, department, direction.strip()))
        lines = list(dict.fromkeys(line for _, line in sorted(found, key=lambda item: -item[0])))
        if lines:
            return dict(url=final, title=title, text='\n'.join(lines[:8]), text_truncated=len(lines) > 8,
                        _discovery={'kind': 'detail', 'links': []})
    except (WebError, OSError, ValueError, RecursionError):
        return None
    return None
