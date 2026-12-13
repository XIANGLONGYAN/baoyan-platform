"""Read the graduate roster published by CSU Materials, then verify individual pages."""
import asyncio
from collections import Counter
import csv
import re

from baoyan.modules.official_notices.discovery import Tree
from baoyan.modules.official_notices.reader import download
from .faculty_followup import prioritize
from .official import SCHOOL_DOMAINS, WORKFLOW_SEEN_URLS, _FACULTY_UNIT, query_scope
from .official_materials import METHOD, PROJECT, STUDY, applied_to_materials
from .official_passages import displayable_excerpt

SCHOOL = '中南大学'
UNIT = '材料科学与工程学院'
# The college uses 材料学院 for itself on this site and in current staff bios.
# This pair applies only to this graduate roster, never to other schools or units.
UNITS = (UNIT, '材料学院')
_HOST = 'mse.' + SCHOOL_DOMAINS[SCHOOL]
_ROSTER = 'https://' + _HOST + '/szdw/yjsds.htm'
_FILE = 'data/teachers/list.txt'
_PROFILE = re.compile(r'https?://faculty\.' + re.escape(SCHOOL_DOMAINS[SCHOOL])
                      + r'/[a-zA-Z0-9_-]+/(?:zh_CN/index\.htm)?')
_ROLE = re.compile('(?:特聘|副|助理)?(?:教授|研究员|讲师)')
_AI = re.compile(r'AI\s*for\s*Science|AI4S|科学智能', re.I)
_TEACHER = r'(?:推荐)?(?:相关的?)?(?:导师|老师|教授|教师|师资)(?:推荐|介绍|有哪些)?'
_APPLICATION = re.compile(
    r'(?:机器学习|人工智能|深度学习|AI4S|AI\s*for\s*Science|科学智能)'
    r'[^，,：:、；;。]{0,30}?(?:材料|合金|电池|晶体|金属|聚合物|催化剂)', re.I)


def _roster(html, visible, block):
    item = html(_ROSTER)
    if not item or item[0]['title'] != '研究生导师-' + UNIT + '门户网站':
        return []
    tree = Tree()
    tree.feed(item[1].decode('utf8'))
    if not any(n.tag == 'main' and visible(n) and n.attrs.get('data-teacher-page') == 'graduate'
               and n.attrs.get('data-teacher-file') == _FILE and '博士生导师' in n.text()
               for n in tree.nodes):
        return []
    # Read only the public TSV attached to this page. No page scripts are executed.
    path = 'https://' + _HOST + '/' + _FILE
    final, mime, raw = download(path, (_HOST,), max_bytes=150_000, check_redirect=block)
    if final != path or mime.partition(';')[0].strip() != 'text/plain':
        return []
    try:
        rows = csv.reader(raw.decode('utf-16').splitlines(), delimiter='\t', strict=True)
        if next(rows, []) != ['姓名', '链接', '系所', '职称', '导师类型']:
            return []
        records = []
        for row in rows:
            if len(row) != 5:
                continue
            name, url, group, role, kinds = row
            if (re.fullmatch('[㐀-鿿]{2,4}', name) and _PROFILE.fullmatch(url)
                    and re.fullmatch('材料[㐀-鿿]{1,8}系', group) and _ROLE.fullmatch(role)
                    and set(kinds.split(';')) <= {'博士生导师', '硕士生导师'}):
                records.append((name, url.replace('http://', 'https://'), group))
    except csv.Error:
        return []
    names = Counter(n for n, _, _ in records)
    urls = Counter(u for _, u, _ in records)
    return [r for r in records if names[r[0]] == urls[r[1]] == 1]


_MATERIALS = re.compile(
    r'(?:推荐|想找|有没有|有哪些)?(?:研究|从事|做)?(?P<method>' + METHOD + r')'
    r'(?:(?:[+＋]|用于|应用于)?材料)?(?:相关的?)?(?:方向的?)?' + _TEACHER)
_OTHER = re.compile(r'^(?:申请|应聘|课程|教学|讲座|招生条件|报考要求|合作人员|合作团队|合作者|指导教师|研究生招生|教师介绍|成员介绍|'
                    r'[㐀-鿿]{2,4}(?:教授|老师|研究员)[：:]|[㐀-鿿]{2,4}[：:]\Z)')


def _research(lines, ai, method=''):
    for i, line in enumerate(lines):
        if method and i and _OTHER.match(line):
            break
        if i and re.match(r'^[㐀-鿿]{2,4}[，,].{0,12}(?:教授|研究员|博士|讲师)', line):
            break
        if re.match('团队介绍|团队成员|其他成员|学生培养|讲授课程|承担课程|学术论文|课题组成员|合作导师|研究生介绍', line):
            break
        for sentence in re.split('(?<=。)', line):
            if not 12 <= len(sentence) <= 240 or not displayable_excerpt(sentence):
                continue
            if re.search('教学|课程|教改|讲座|招生|招聘|学生|曾任|访问|其他成员|尚未|不再|并非|没有|拟开展|不涉及|不从事|不包括', sentence):
                continue
            if not (STUDY.match(sentence) or (sentence.endswith('主持') and PROJECT.match(sentence))):
                continue
            if method and not applied_to_materials(sentence, method):
                continue
            if ai and not _APPLICATION.search(sentence):
                continue
            yield sentence


def _profile(item, name, url, ai, method=''):
    if not item:
        return
    page = item[0]
    if page['url'] != url or page['title'].split() != [SCHOOL, name]:
        return
    text = page['text']
    if (_FACULTY_UNIT.findall(text) != [UNIT] or re.search('已退休|已离职|已调离|已离岗|已故|讣告', text)
            or re.findall(r'(?m)^在职信息[:：](.*)$', text) != ['在职']):
        return
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    header = lines[:36]
    if (name not in header or '在职信息：在职' not in header or '所在单位：' + UNIT not in header
            or not any(_ROLE.fullmatch(x) for x in header)
            or not {'博士生导师', '硕士生导师'}.intersection(header)):
        return
    bio = next((i for i, line in enumerate(lines[:48]) if line.startswith((name + '，', name + ','))), None)
    if bio is None:
        return
    # Retain exact source lines only; contact and student details do not leave the reader.
    research = list(_research(lines[bio:bio + 42], ai, method))[:2]
    if not research:
        return
    if ai or method:
        intro = next(_research(lines[bio:bio + 8], False), '')
        if intro and intro not in research and not (method and re.search(METHOD, intro)):
            research.append(intro)
    fields = [x for x in header if x in (name, '博士生导师', '硕士生导师', '在职信息：在职')
              or _FACULTY_UNIT.fullmatch(x)]
    return dict(url=url, title=page['title'], article_heading=name, site_name=SCHOOL + UNIT,
                text='\n'.join(fields + research), text_truncated=True,
                _discovery={'kind': 'detail', 'links': []})


async def pages(load, html, visible, block, question, direction):
    topic = re.sub(r'\s+', '', query_scope(question)[-1]).strip('，。？?')
    ai = _AI.search(topic)
    method = ''
    match = _MATERIALS.fullmatch(topic)
    if match:
        method = match['method']
        normalized = re.sub(r'\s+', '', direction)
        if normalized and normalized != method and not (
                normalized in topic and re.fullmatch(METHOD + r'(?:[+＋]|用于|应用于)?材料', normalized)):
            return []
    elif ai:
        topic = re.sub(r'(?:希望是|想找|想看|希望找|有没有|有哪些)?(?:AIforScience|AI4S|科学智能)(?:相关的?)?(?:方向的?)?',
                       '', topic, count=1, flags=re.I)
        topic = re.sub(r'(?<=推荐)(?:导师|老师)$', '', topic)
    if not method and ((direction and (not ai or not _AI.fullmatch(direction))) or not re.fullmatch(_TEACHER, topic)):
        return []
    roster = await load(_roster, html, visible, block)
    if not roster:
        return []
    unseen = [(n, u, g) for n, u, g in roster if u not in WORKFLOW_SEEN_URLS.get()]
    # A section is just a reading priority. A science query still needs a direct
    # method and materials application on that teacher's current personal page.
    if ai or method:
        unseen.sort(key=lambda r: r[2] != '材料物理系')
    unseen = prioritize(unseen, lambda r: r[:2])
    slots = asyncio.Semaphore(2)

    async def read(name, url, _):
        async with slots:
            return _profile(await load(html, url), name, url, ai, method)

    return [p for p in await asyncio.gather(*(read(*r) for r in unseen[:3])) if p]
