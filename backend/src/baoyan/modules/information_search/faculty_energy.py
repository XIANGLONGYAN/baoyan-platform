"""Discover SJTU energy researchers from the live faculty roster and verify each CV."""
import asyncio
from collections import Counter
import re

from baoyan.modules.official_notices.discovery import Tree, clean
from .faculty_followup import prioritize
from .official import WORKFLOW_SEEN_URLS, query_scope
from .official_passages import displayable_excerpt, joint_research, research_focus

SCHOOL = '上海交通大学'
UNIT = '智慧能源创新学院'
UNITS = ('', UNIT, '国家电投' + UNIT)
_SITE = 'https://www.senergy.sjtu.edu.cn'
_ROSTER = _SITE + '/index/ziyoushizi.html'
_CV_PATH = re.compile(r'/index/ziyoushizi/[1-9]\d{0,5}\.html')
_GROUPS = ('新能源与储能研究中心', 'AI+能源研究中心')
_AI = r'(?:AIforScience|AI4S|科学智能)'
_BROAD = re.compile(
    r'(?:请问|请|帮我)?(?:推荐|有哪些|哪些)?' + _AI
    + r'(?:相关的?|方向的?|的)?(?:导师|老师|教授|教师)(?:推荐|有哪些)?[?？。]?', re.I)
_TITLE = re.compile(r'(?:长聘教轨|长聘)?(?:副)?教授')
_ACTIVE = re.compile(r'(?:\d+[.、])?20\d\d[./](?:0?[1-9]|1[012])[-—]至?今上海交通大学'
                     r'(?:国家电投智慧能源创新学院)?(?:长聘教轨|长聘)?(?:副)?教授')
_METHOD = r'(?:人工智能|机器学习|深度学习|(?<![a-z])AI(?![a-z]))'
_SCIENCE = re.compile(r'(?:' + _METHOD + r'(?:赋能|驱动|用于|辅助|设计|与大语言模型设计|[+＋])'
                      r'|基于(?:生成式)?' + _METHOD + r'的)'
                      r'[^，,：:。；;、]{0,18}(?:催化|燃料|电池|新能源材料|能源材料|电化学|储能|电极|反应机理)', re.I)
_SKIP = re.compile(r'不|未|尚无|无关|拟开展|暂无|没有|计划开展|本科|课程|招生|团队成员|讲座|获奖|奖学金|参与|其他项目|已取消|'
                   r'申报材料|汇报材料|实验课|教学|跟随|协助|他人|别的课题组|合作导师|学生项目|[㐀-鿿]{2,4}(?:老师|教授)')
_UNRELATED = object()


def requested(question, direction):
    topic = query_scope(question)[-1].strip()
    scope = clean(direction)
    if _BROAD.fullmatch(clean(topic)):
        return not scope or bool(re.fullmatch(_AI, scope, re.I))
    focus = research_focus(topic)
    return bool(focus and focus[2] == '电化学' and (
        not scope or re.fullmatch(_AI, scope, re.I)
        or scope.casefold().replace('＋', '+') == '+'.join(focus.groups()).casefold()))


def _has(node, name):
    return node and name in node.attrs.get('class', '').split()


def _read(node, visible):
    if not visible(node):
        return ''
    stack = list(node.children)
    while stack:
        child = stack.pop()
        if not isinstance(child, str):
            if child.tag not in ('span', 'strong', 'b', 'em', 'i') or not visible(child):
                return ''
            stack.extend(child.children)
    return ' '.join(node.text().split())


def _roster(html, visible):
    item = html(_ROSTER)
    if not item or item[0]['title'] != '全职师资-' + UNIT or item[0]['url'] != _ROSTER:
        return []
    tree = Tree()
    tree.feed(item[1].decode('utf-8-sig'))
    groups = {}
    for node in tree.nodes:
        if (node.tag == 'b' and _has(node.parent, 'sz-title') and _has(node.parent.parent, 'newstyle')):
            key = clean(_read(node, visible)).removesuffix('（以下均按姓氏拼音的顺序排列）')
            if key in _GROUPS:
                if key in groups.values():
                    return []
                groups[node.parent.parent] = key
    if len(groups) != len(_GROUPS):
        return []
    # A single identity must occur in the main list and under both centers.
    entries = {'main': [], **{key: [] for key in _GROUPS}}
    for node in tree.nodes:
        if node.tag != 'a' or not _has(node, 'people') or not _has(node.parent, 'teachs'):
            continue
        parent = node.parent.parent
        group = 'main' if _has(parent, 'teach-box-1') else groups.get(parent)
        href = node.attrs.get('href', '')
        name = clean(_read(node, visible))
        if group and re.fullmatch('[㐀-鿿]{2,4}', name) and _CV_PATH.fullmatch(href):
            entries[group].append((name, _SITE + href))
    common = set(entries['main'])
    for records in entries.values():
        names = Counter(n for n, _ in records)
        urls = Counter(u for _, u in records)
        common.intersection_update((n, u) for n, u in records if names[n] == urls[u] == 1)
    return [item for item in entries['main'] if item in common]


def _profile(html, visible, name, url, focus):
    item = html(url)
    if not item or item[0]['url'] != url or clean(item[0]['title']) != name + '-' + UNIT:
        return
    tree = Tree()
    tree.feed(item[1].decode('utf-8-sig'))
    headers = [n for n in tree.nodes if n.tag == 'h2' and _has(n.parent, 'js-ot-info') and visible(n)]
    if len(headers) != 1 or clean(_read(headers[0], visible)) != name:
        return
    head = headers[0].parent
    root = head.parent.parent
    header = [clean(_read(n, visible)) for n in tree.nodes if n.tag == 'li' and n.parent.parent is head]
    if (not _has(root, 'new-js-info') or len(header) < 2
            or not _TITLE.fullmatch(header[0])
            or not re.fullmatch(r'新能源与储能研究中心(?:（[㐀-鿿]{2,20}）)?/AI\+能源研究中心', header[1])):
        return
    rows = {}
    unreadable = False
    for node in tree.nodes:
        if (node.tag == 'h2' and _has(node.parent, 'new-auto') and _has(node.parent.parent, 'ot-box')
                and node.parent.parent.parent is root):
            key = clean(_read(node, visible))
            if key in ('工作经历', '研究方向', '科研项目'):
                if key in rows:
                    return
                paragraphs = [p for p in tree.nodes if p.tag == 'p' and _has(p.parent, 'pstyle')
                              and p.parent.parent is node.parent]
                rows[key] = [_read(p, visible) for p in paragraphs]
                if key != '工作经历':
                    unreadable |= any(not line and visible(p) and clean(p.text())
                                      for p, line in zip(paragraphs, rows[key]))
    jobs = [j for j in rows.get('工作经历', ()) if _ACTIVE.fullmatch(clean(j))]
    if len(jobs) != 1:
        return

    def suitable(line):
        return 10 <= len(line) <= 220 and not _SKIP.search(line) and displayable_excerpt(line)

    directions = [line for line in rows.get('研究方向', ()) if suitable(line)]
    projects = [line for line in rows.get('科研项目', ()) if suitable(line) and _SCIENCE.search(line)
                and re.search(r'[，,](?:项目)?(?:主持|负责人)(?:[，,]在研)?[。；;]?\s*$', clean(line))]
    evidence = [line for line in directions if _SCIENCE.search(line)] + projects
    if not directions:
        return
    if not evidence or (focus and not any(joint_research(line, focus) for line in evidence)):
        # A skipped or empty project section cannot establish a negative.
        # A valid match remains usable even when another paragraph was unreadable.
        if unreadable or not any(rows.get('科研项目', ())):
            return
        return _UNRELATED
    lines = [header[0], jobs[0], '研究方向 ' + directions[0], *directions[1:]]
    if projects:
        lines.extend(['科研项目', *projects])
    return dict(url=url, title=item[0]['title'], article_heading=name, site_name=UNIT,
                text='\n'.join(lines), text_truncated=True, _discovery={'kind': 'detail', 'links': []})


def project_details(source, primary):
    """Keep the matched project and a closed, numbered directions section as one literal quote."""
    body = source['read_text']
    url = source['url']
    if (not url.startswith(_SITE + '/') or not _CV_PATH.fullmatch(url[len(_SITE):])
            or not re.fullmatch('[㐀-鿿]{2,4}', source['title'])
            or body.count('研究方向') != 1 or body.count('科研项目') != 1):
        return ''
    lines = body.splitlines()
    # _profile emits only the verified role and current appointment before this section.
    if (len(lines) < 6 or not _TITLE.fullmatch(lines[0])
            or not _ACTIVE.fullmatch(clean(lines[1])) or not lines[1].endswith(lines[0])
            or not lines[2].startswith('研究方向 ') or '科研项目' not in lines):
        return ''
    end = lines.index('科研项目')
    if not 4 <= end <= 10 or end + 1 >= len(lines) or lines[end + 1] != primary or not _SCIENCE.search(primary):
        return ''
    for number, row in enumerate(lines[2:end], 1):
        if not re.fullmatch(str(number) + r'[.、](?!\d)\s*.{6,160}', row.removeprefix('研究方向 ')):
            return ''
    quote = '\n'.join(lines[2:end + 2])
    if (len(quote) <= 480 and quote in body and not _SKIP.search(quote)
            and not re.search('学院|大学|博士|导师|教师|研究员', quote) and displayable_excerpt(quote)):
        return quote
    return ''


async def pages(load, html, visible, question):
    roster = await load(_roster, html, visible) or []
    fresh = [(name, url) for name, url in roster if url not in WORKFLOW_SEEN_URLS.get()]
    fresh = prioritize(fresh, lambda item: item)
    focus = research_focus(query_scope(question)[-1])
    slots = asyncio.Semaphore(2)

    async def read(name, url):
        async with slots:
            return await load(_profile, html, visible, name, url, focus)

    results = await asyncio.gather(*(read(name, url) for name, url in fresh[:3]))
    if len(results) < len(fresh):
        # Keep the request bound. An unvisited candidate is not a negative result.
        from .official_direct import DIRECTORY_READS
        if (reads := DIRECTORY_READS.get()) is not None:
            reads.append(False)
    return [page for page in results if page and page is not _UNRELATED]
