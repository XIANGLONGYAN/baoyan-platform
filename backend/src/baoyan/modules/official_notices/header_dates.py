"""Check dated publication headers without interpreting dates in the article body."""
from datetime import date
import re

from .discovery import Node, clean


def _marked(node, tag, name):
    return node is not None and node.tag == tag and name in node.attrs.get('class', '').split()


def _visible(node):
    while node:
        if (node.tag in ('noscript', 'template', 'script', 'style') or 'hidden' in node.attrs
                or node.attrs.get('aria-hidden', '').lower() == 'true'
                or re.search('display:none|visibility:hidden', clean(node.attrs.get('style')).lower())
                or set(node.attrs.get('class', '').split()) & {'wp_articlecontent', 'v_news_content'}):
            return False
        node = node.parent
    return True


def _elements(node):
    return [item for item in node.children if isinstance(item, Node)]


def _webplus_stamp(node):
    """WebPlus has two label layouts and one table layout, all inside its article widget."""
    parent = node.parent
    container = parent.parent if parent else None
    if node.tag == 'span' and _marked(container, 'div', 'article'):
        if ((_marked(node, 'span', 'arti-update') and _marked(parent, 'p', 'arti-metas'))
                or (_marked(node, 'span', 'arti_update') and _marked(parent, 'p', 'arti_metas'))):
            pattern = r'\s*(?:(?:发布)?时间[：:]\s*)?(20\d\d-\d\d-\d\d)\s*'
        elif _marked(node, 'span', 'special_time') and _marked(parent, 'div', 'special'):
            pattern = r'\s*发布时间[：:]\s*(20\d\d-\d\d-\d\d)\s+(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d\s*'
        else:
            return
        if _elements(node) or not any(_marked(item, 'div', 'entry') for item in _elements(container)):
            return
    elif (node.tag == 'td' and node.attrs.get('align') == 'center' and parent.tag == 'tr'
          and _marked(container, 'table', 'border2')):
        container = container.parent
        children = _elements(node)
        if not container or len(children) != 1 or not _marked(children[0], 'span', 'WP_VisitCount'):
            return
        pattern = r'\s*发布时间[：:]\s*(20\d\d-\d\d-\d\d)\s+访问次数[：:]\s*\d+\s+作者[：:]\s*'
    else:
        return
    if container.attrs.get('portletmode') != 'simpleArticleAttri':
        return
    match = re.fullmatch(pattern, node.text())
    # An invalid or hidden header cannot be treated as an undated article.
    return match[1] if match and _visible(node) else ''


def _chapter(node, title):
    """A chapter page includes an explicit publisher suffix and a separate counter."""
    if not _marked(node, 'div', 'chapter-info') or node.parent.tag != 'form':
        return
    if not _marked(node.parent.parent, 'div', 'chapter'):
        return
    row = _elements(node.parent)
    scripts = _elements(node)
    match = re.fullmatch(r'发布时间[：:](20\d\d)年(\d{1,2})月(\d{1,2})日点击量[：:]', clean(node.text()))
    if not (len(row) == 3 and _marked(row[0], 'div', 'chapter-title') and row[1] is node
            and _marked(row[2], 'div', 'content') and _visible(row[0]) and _visible(node)
            and match and len(scripts) == 1 and scripts[0].tag == 'script'
            and any(isinstance(code, str) and '_showDynClicks' in code for code in scripts[0].children)):
        return '', ''
    heading = clean(row[0].text())
    if not heading or not clean(title).startswith(heading + '-'):
        return '', ''
    try:
        return date(*map(int, match.groups())).isoformat(), heading
    except ValueError:
        return '', ''


def header_date(tree, title, publication):
    """Reject competing publication dates. Never substitute a deadline for a publication date."""
    stamps = []
    fields = {}
    for node in tree.nodes:
        stamp = _webplus_stamp(node)
        if stamp is not None:
            stamps.append(stamp)
        chapter = _chapter(node, title)
        if chapter is not None:
            stamps.append(chapter[0])
            fields['chapter_heading'] = chapter[1]
    if not stamps:
        return publication, {}
    invalid = {'publication_conflict': True}
    if len(stamps) != 1 or sum(node.tag == 'title' for node in tree.nodes) != 1:
        return '', invalid
    try:
        day = date.fromisoformat(stamps[0])
        if publication and date(*map(int, re.findall(r'\d+', publication))) != day:
            return '', invalid
    except (ValueError, TypeError, OverflowError):
        return '', invalid
    return day.isoformat(), fields
