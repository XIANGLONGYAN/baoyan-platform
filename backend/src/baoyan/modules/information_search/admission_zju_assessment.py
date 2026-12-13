"""Read a cohort's posted interview rules from its original university column."""
from datetime import date
import re
from urllib.parse import urljoin

from ..official_notices.discovery import Tree
from . import admission_zju_cs as cs, admission_zju_mse as mse
from .admission_documents import inactive_or_unrelated_notice, safe_publication_text
from .admission_segments import _CHANGE, _valid, _valid_days

_MSE = mse.UNIT[1]
_UNITS = {cs.UNIT: cs.UNIT, '计算机学院': cs.UNIT, '材料学院': _MSE, _MSE: _MSE}
_DETAIL = re.compile(r'/(20\d\d)/(\d\d)(\d\d)/c51673a\d+/pagem?\.htm')
_TITLE = re.compile(r'(20\d\d)年(计算机科学与技术学院|材料学院)招收推免生综合考核实施细则')
_EXAM = re.compile(r'(?:综合)?考核|面试|复试')


def target(school, department, question, years):
    if school != '浙江大学' or department not in _UNITS or len(years) != 1:
        return
    if not (_EXAM.search(question) and re.search('推免|推荐免试', question)):
        return
    if re.search('考研|统考|夏令营|校内|本校|本院|博士|硕士|直博|专项|单独考试|专业|方向|'
                 '时间|日期|哪天|截止|几点|哪里|地点|名单|成绩|资格|材料清单|哪些材料|申请材料|附件|分数线|'
                 '不含|不要|不看|排除|只有|仅限|对比|比较|换成|改成', question):
        return
    return _UNITS[department]


def _interview(text, query):
    """Use complete paragraphs. Do not strip qualifications, exceptions or weights."""
    matches = re.findall(r'(?m)^五、综合考核\s*\n（[一1]）材料审核\s*\n[^\n]{1,600}'
                         r'(?:\n[^\n]{0,300})?\n（二）面试\s*\n'
                         r'(面试形式[^\n]{10,550}(?:\n[^\n]{1,400})?)\n'
                         r'（三）思想政治素质和品德考核[ \t]*$', text)
    if len(matches) != 1 or _CHANGE.search(text):
        return ''
    fragment, = matches
    # The same interview applies to both groups. Retain the original qualifier
    # in the quoted text; exclude it only when checking for a different track.
    check = fragment.replace('申请直博、硕士的每位申请人', '每位申请人')
    if ('面试内容' not in fragment or not fragment.endswith('。') or not _valid(check, query)
            or not _valid_days(check) or re.search(r'另见|附件|非公开|见下|统一调整', check)):
        return ''
    return fragment


def _tree(item, url, kind, unit, imprint):
    if unit == cs.UNIT:
        return cs._tree(item, url, kind)
    if not item:
        return
    page, raw = item
    meta = page.get('_discovery', {})
    if (page['url'] != url or page['text_truncated'] or meta.get('kind') != kind
            or meta.get('warnings') or meta.get('first_page') or not imprint(raw, ''.join(mse.UNIT))):
        return
    tree = Tree()
    tree.feed(raw.decode('utf-8', errors='replace'))
    return tree


async def discover(load, html, visible, imprint, unit, question, year, skip):
    directory, column, detail = ((cs.DIRECTORY, '招生信息', cs._DETAIL) if unit == cs.UNIT
                                 else (mse.SECTION, '免试推荐研究生', _DETAIL))
    listing = await load(html, directory)
    tree = _tree(listing, directory, 'section', unit, imprint)
    if not tree or listing[0]['title'] != column:
        return []
    details = {item['url'] for item in listing[0]['_discovery']['links'] if item['role'] == 'detail'}
    found = {}
    for node in tree.nodes:
        if node.tag != 'a' or not visible(node):
            continue
        title = re.sub(r'\s+', '', node.text())
        if year in title and '考核' in title and _CHANGE.search(title):
            return []
        path = node.attrs.get('href', '')
        heading, stamp = _TITLE.fullmatch(title), detail.fullmatch(path)
        if (not heading or heading[1] != year or _UNITS[heading[2]] != unit
                or not stamp or int(stamp[1]) + 1 != int(year)):
            continue
        url = urljoin(directory, path)
        if url in details:
            found[url] = title, '-'.join(stamp.groups())
    if len(found) != 1:
        return []
    url, (title, expected) = found.popitem()
    if url in skip:
        return []
    posting = await load(html, url)
    if not _tree(posting, url, 'detail', unit, imprint):
        return []
    page = posting[0]
    text = page['text']
    issuer = '浙江大学' + unit
    signed = re.search(r'\n\s*' + unit + r'\s*\n\s*(20\d\d)年(\d{1,2})月(\d{1,2})日\s*\Z', text)
    if (not signed or page['title'].strip() != title or page.get('site_name') not in (None, '', issuer)
            or inactive_or_unrelated_notice(title, question) or not safe_publication_text(text)
            or not _interview(text, question)):
        return []
    try:
        if date(*map(int, signed.groups())).isoformat() != expected:
            return []
    except ValueError:
        return []
    return [dict(page, site_name=issuer, _verified_interview=(title, url, unit))]


def owns(page, department, school):
    title, url = page['title'], page['url']
    m = _TITLE.fullmatch(title)
    return bool(m and school == '浙江大学' and department == _UNITS[m[2]]
                and page.get('site_name') == school + department and not page.get('text_truncated')
                and page.get('_verified_interview') == (title, url, department)
                and (url.startswith('http://www.cs.zju.edu.cn/csen/') if department == cs.UNIT
                     else mse._DETAIL.fullmatch(url)))


def excerpt(source, query):
    from .official import YEAR, query_scope
    school, department, _, _ = query_scope(query)
    years = set(YEAR.findall(query))
    heading = _TITLE.fullmatch(source['title'])
    if (heading and years == {heading[1]} and target(school, department, query, years) == _UNITS[heading[2]]
            and not source.get('text_truncated')):
        return _interview(source['read_text'], query)
    return ''
