"""Rank the existing energy faculty list with current XMU interdisciplinary PI cards.

Cards are hints only. The caller must still open and verify each ranked profile.
"""
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urljoin

from baoyan.modules.official_notices.discovery import Tree
from baoyan.web_sources import official_url

_HOME = 'https://ai.xmu.edu.cn/'
_AI = re.compile(r'(?<![a-z])AI(?:4S)?(?![a-z])|人工智能|机器学习|深度学习|科学智能', re.I)
_ENERGY = re.compile('能源|电化学|电池|储能|燃料|光伏')
_MEMBER = re.compile(r'([㐀-鿿]{2,4})\s+(?:特任|特聘|助理|副){0,2}(?:研究员|教授|讲师)(?:（[^（）]{1,12}）)?\s+能源学院')
_SECTION = re.compile(r'https://ai\.xmu\.edu\.cn/(?:[\w-]+/)*PI(20\d\d)\.htm')
_DETAIL = re.compile(r'https://ai\.xmu\.edu\.cn/info/\d+/\d+\.htm')


def _year():
    return str(datetime.now(timezone(timedelta(hours=8))).year)


def _read(url):
    # Imported lazily because the direct reader calls this ranker.
    from .official_direct import _html

    item = _html(url)
    if not item or '厦门大学人工智能学院' not in item[0]['title']:
        raise ValueError('Unexpected directory')
    tree = Tree()
    tree.feed(item[1].decode('utf8', errors='replace'))
    return re.sub(r'\s+', '', item[0]['title']), tree


def _link(tree, source, label, path):
    from .official_direct import _visible

    for node in tree.nodes:
        if node.tag != 'a' or not node.attrs.get('href') or not _visible(node):
            continue
        if not label(re.sub(r'\s+', '', node.text())):
            continue
        target = official_url(urljoin(source, node.attrs['href'].strip()))
        if target and path.fullmatch(target):
            return target
    raise ValueError('No current directory link')


def _members(tree):
    from .official_direct import _visible

    result = set()
    for node in tree.nodes:
        if node.tag != 'p' or not node.parent or not _visible(node):
            continue
        match = _MEMBER.fullmatch(' '.join(node.text().split()))
        if not match:
            continue
        fields = [c for c in node.parent.children if getattr(c, 'tag', '') == 'p' and c.text().strip()]
        if (len(fields) == 2 and fields[0] is node and _visible(fields[1])
                and _AI.search(fields[1].text()) and not re.search('招生要求|应聘|申请者|离职|曾任', fields[1].text())):
            result.add(match[1])
    return result


async def _team_names(year):
    # The home page often links the next cohort first. Read at most one
    # alternate year and one relevant team, never an archive or all teams.
    _, home = await asyncio.to_thread(_read, _HOME)
    section = _link(home, _HOME, lambda label: label == 'PI团队', _SECTION)
    heading, catalog = await asyncio.to_thread(_read, section)
    if _SECTION.fullmatch(section)[1] != year:
        selected = _link(catalog, section, lambda label: label == year + '年', _SECTION)
        if _SECTION.fullmatch(selected)[1] != year:
            return set()
        section = selected
        heading, catalog = await asyncio.to_thread(_read, section)
    if not heading.startswith(year + '年-'):
        return set()
    prefix = year + '年PI团队'

    def relevant(label):
        return label.startswith(prefix) and '学科交叉' in label and _AI.search(label) and _ENERGY.search(label)

    team = _link(catalog, section, relevant, _DETAIL)
    title, tree = await asyncio.to_thread(_read, team)
    name = title.partition('-')[0]
    if not name.startswith(prefix) or not _AI.search(name) or not _ENERGY.search(name):
        return set()
    return _members(tree)


async def rank_team_members(school, department, direction, candidates, deadline):
    """Reorder current, unambiguous faculty links only. At most four public requests."""
    if ((school, department) != ('厦门大学', '能源学院') or not _AI.search(direction or '')
            or len(candidates) < 2 or not all(re.fullmatch(
                r'https://energy\.xmu\.edu\.cn/info/\d+/\d+\.htm', url) for url in candidates)):
        return candidates
    left = min(4.5, deadline - asyncio.get_running_loop().time() - 1.5)
    if left < 1:
        return candidates
    try:
        names = await asyncio.wait_for(_team_names(_year()), left)
    except (OSError, ValueError, RecursionError):
        return candidates
    counts = Counter(name for _, name in candidates.values())
    matched = {name for name in names if counts[name] == 1}
    if not matched:
        return candidates
    return dict(sorted(candidates.items(), key=lambda item: item[1][1] not in matched))
