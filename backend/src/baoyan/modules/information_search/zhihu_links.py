"""A single, keyword-only public search when first-turn interpretation is unavailable."""
import re

from ..zhihu.connector import ZhihuSearchError, canonical_content_url
from .api import unavailable_reason
from .experience_sessions import experience_platforms
from .public_terms import public_terms
from .workflow_models import Goal, Value


_CANDIDATES = 8
_MAX_LINKS = 3
_OTHER_SCOPE = re.compile(
    r'大学|学院|预推免|统考|考研|复试|非夏令营|未参加|没有面试|无面试|未面试|并非|不是'
    r'|没(?:有)?参加|没有入营|未入营|未入选|未获面试|非本人|与(?:面试|夏令营)无关|不含面试')
_INTERVIEW = re.compile(r'面试|面经')


def target(question):
    from .admission_documents import BULLETINS
    from .admission_preselection import SECTIONS
    from .official_direct import _ADMISSIONS, _INTROS

    # Never infer an outbound keyword from a free-text institution, profile or memory.
    terms = re.fullmatch(
        r'(?:请)?(?:只查|只看|只搜|仅查|仅看|仅搜)?知乎[，,:：]?([㐀-鿿]{4,50})'
        r'(?:的)?夏令营(?:的)?(?:面试经验|面试经历|面经)[？?。]?', re.sub(r'\s+', '', question))
    if not terms or public_terms(question) != question or experience_platforms(question) != ('zhihu',):
        return
    for school, unit in (*_ADMISSIONS, *_INTROS, *SECTIONS, *BULLETINS):
        if terms[1] in (school + unit, school + unit + '的'):
            return school, unit


def _title_scope(title, excerpt, school, unit):
    """Expand an unambiguous *result* heading for matching, never for display or queries."""
    full = school + unit
    if school == '上海交通大学':
        title = re.sub(r'(?<![㐀-鿿])(?:上交大?|上海交大)(?=' + re.escape(unit) + ')', school, title)
    elif (school, unit) == ('南京大学', '计算机学院'):
        # 南大 on its own is ambiguous. Require the author's disambiguation.
        if (re.search(r'南京大学|南京[/／、]南大', excerpt)
                and not re.search(r'南昌|南开|南通|中南|东南|软件学院', title + excerpt)):
            title = re.sub(r'(?<![㐀-鿿])南大(?:CS(?![A-Za-z])|计算机学院)', full, title, flags=re.I)
    return title


def _focused_experience(title, excerpt, school, unit):
    # A narrative headline can omit the stage. Only use the excerpt if the
    # full institution, camp and interview are together in the same account.
    full = school + unit
    # Require an independent exact school and department in the excerpt.
    # A short institution name by itself is not enough to identify a campus.
    head = school.removesuffix('大学') + ('管院' if unit == '管理学院' else unit)
    if ((head not in title and full not in title)
            or _OTHER_SCOPE.search(title.replace(full, '').replace(head, ''))):
        return False
    for match in re.finditer(re.escape(full), excerpt):
        before = excerpt[max(0, match.start()-15):match.start()]
        passage = excerpt[match.end():match.end()+140]
        if _OTHER_SCOPE.search(before.replace(school, '')) or _OTHER_SCOPE.search(passage):
            continue
        if re.search(r'夏令营.{0,100}(?:面试|面经)', passage.replace('\r\n', '\n').replace('\n', ' ', 1)):
            return True
    return False


def _leads(hits, school, unit):
    results = {}
    for hit in hits[:_CANDIDATES]:
        url = canonical_content_url(hit.url)
        title = hit.title.strip()
        if (not url or not ('/answer/' in url or '/p/' in url) or not title
                or public_terms(title) != title or re.search(
                    r'[<>@]|https?://|电话|微信号|登录|验证|参考答案|真题答案|付费|加群|领资料|免费领取|培训班', title)):
            continue
        full = school + unit
        excerpt = re.sub(r'[^\S\r\n]', '', hit.excerpt)
        heading = _title_scope(re.sub(r'\s+', '', title), excerpt, school, unit)
        parts = re.split(r'[。！？；;\r\n]', heading + '\n' + excerpt)
        direct = (not any(_OTHER_SCOPE.search(part.replace(full, '')) for part in parts)
                  and any(full in part and '夏令营' in part and _INTERVIEW.search(part) for part in parts))
        if not direct and not _focused_experience(heading, excerpt, school, unit):
            continue
        results.setdefault(url, dict(title=title, url=url, read_status='excerpt_only'))
        if len(results) == _MAX_LINKS:
            break
    return list(results.values())


async def recover(runtime, owner, row, request, data, budget, save):
    searcher = getattr(runtime, 'zhihu_searcher', None)
    if (searcher is None or request.expected_scope_version or data.get('failure_stage') != 'interpreting'
            or data.get('confirmations') or data.get('steering_context') or data.get('draft_scope')
            or data.get('scope') or data.get('zhihu_candidates')
            or runtime.store.initial_question(owner, row['task']) != request.question):
        return False
    pair = target(request.question)
    if not pair:
        return False
    school, unit = pair
    query = f'{school}{unit} 夏令营 面经'
    status = data.setdefault('platform_status', {})
    status['zhihu'] = 'searching'
    save('searching')
    try:
        # Use the existing quota-checked client without ranking, browser or personal session.
        read = runtime._read_recovery(row, lambda: searcher.search(
            query, count=_CANDIDATES, before_search=budget.before_call))
        hits = await budget.wait(read, timeout=8)
    except (ZhihuSearchError, TimeoutError, OSError, TypeError) as error:
        status['zhihu'] = 'unavailable'
        data['platform_reasons']['zhihu'] = ('timeout' if isinstance(error, TimeoutError)
                                             else unavailable_reason(str(error)) or 'upstream_unavailable')
        return False
    leads = _leads(hits, school, unit)
    if not leads:
        status['zhihu'] = 'completed'
        return False

    def explicit(value):
        return Value(value=value, status='explicit', source='turn:' + row['id'])

    goal = Goal(goal_id='g1', school=explicit(school), department=explicit(unit),
                stage=explicit('夏令营'), content=explicit('面试经验'), platforms=explicit(['zhihu']))
    scope = dict(goals=[goal.model_dump()])
    version = runtime.store.commit_confirmed_scope(owner, row['task'], row['id'], row['claim'], 0, scope, [])
    data.update(scope=scope, scope_version=version, raw_question=request.question, questions=[],
                zhihu_candidates=leads, candidate_goals={item['url']: goal.goal_id for item in leads},
                can_continue=True)
    status['zhihu'] = 'partial'
    return True
