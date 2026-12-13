"""Resolve a named follow-up only against what this user just saw."""
from contextvars import ContextVar
from dataclasses import dataclass
import re

from .workflow_fallback import term

_AI = r'(?:AI\s*for\s*Science|AI4S|科学智能)'
_INITIAL = re.compile(
    r'(?:请问|请|帮我)?(?:推荐|有哪些|哪些)?\s*' + _AI
    + r'\s*(?:相关的?|方向的?|的)?(?:导师|老师|教师|师资)(?:推荐|有哪些)?[?？。]?', re.I)
FOLLOWUP = re.compile(
    r'(?:再看看|请问|那)?(?P<name>[㐀-鿿]{2,4}?)(?:老师|教授)'
    r'(?:怎么样|如何|呢|的研究方向(?:是什么|有哪些)?|主要研究什么)[？?。，,！!；;]?\s*'
    r'(?P<more>(?:再)?(?:补充|推荐|找)(?:一些|几位|一下|几名)?\s*' + _AI
    + r'\s*(?:相关的?|方向的?|的)?(?:导师|老师|教师))?[?？。]?', re.I)


@dataclass(frozen=True)
class Selected:
    name: str
    url: str
    more: bool


PREFERRED = ContextVar('preferred_official_profile', default=None)


def visible_documents(turn, requested):
    """Older clients omit the page. Do not expand an omitted page to the entire roster."""
    page = set(turn.get('displayed_doc_ids') or ())
    if not requested:
        return page
    shown = set(requested)
    known = page.union(turn.get('exposed_doc_ids') or ())
    return shown if shown <= known else set()


def resolve(match, initial_topic, goal, history, displayed, profile_name):
    if (not history or not _INITIAL.fullmatch(initial_topic)
            or (term(goal, 'direction') and not re.fullmatch(_AI, term(goal, 'direction'), re.I))):
        return
    name = match['name']
    rows = [c for c in history[-1].get('cards', []) if c['platform'] == 'official'
            and c.get('retrieval_method') == 'official_reader' and profile_name(c['title']) == name]
    if len(rows) != 1 or rows[0]['doc_id'] not in visible_documents(history[-1], displayed):
        return
    return Selected(name, rows[0]['url'], bool(match['more']))


def prioritize(candidates, identify):
    """Reorder a *fresh* roster. Never visit a URL just because it appeared in history."""
    person = PREFERRED.get()
    if not person:
        return candidates
    rows = [item for item in candidates if identify(item)[0] == person.name]
    if len(rows) != 1 or identify(rows[0])[1] != person.url:
        return []
    if not person.more:
        return rows
    return rows + [item for item in candidates if item != rows[0]]
