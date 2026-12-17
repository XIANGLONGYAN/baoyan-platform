"""Read selected public Zhihu answers and columns for the research workflow only."""
import asyncio
import re
from threading import BoundedSemaphore

from ..xiaohongshu.library.public_article_body import read_public_article
from ..zhihu.connector import canonical_content_url
from .school_names import SCHOOL_NAMES


# A slow synchronous reader can outlive the caller's timeout. Hold the slot in
# the reader thread until it really exits, including when a turn is cancelled.
_SLOTS = BoundedSemaphore(3)
_READ_SECONDS = 5


async def public_links(query):
    """Public navigation only for a workflow without a configured Zhihu connector."""
    from baoyan.web_sources import NativeSettings, NativeWeb
    from .api import YEAR, explicit_schools, matches_follow_terms
    from .public_terms import public_terms

    query = ' '.join(public_terms(query).split())
    if not query or re.search(r'https?://|(?:^|\s)(?:site|inurl|filetype):', query, re.I):
        return []
    schools = explicit_schools(query)
    names = [*schools, *(alias for alias, school in SCHOOL_NAMES.items() if school in schools)]
    years = set(YEAR.findall(query))
    admissions = re.search('保研|推免|推荐免试|夏令营', query)
    web = NativeWeb(NativeSettings.from_env(), domains=('zhihu.com',))
    links = {}
    for found in await web.search(query + ' site:zhihu.com'):
        url = canonical_content_url(found['url'])
        title = found['title'].strip()
        if not url or not title or url in links:
            continue
        preview = found.get('snippet', '')
        if names and not any(matches_follow_terms([name], title, preview) for name in names):
            continue
        if years and years.isdisjoint(YEAR.findall(title + ' ' + preview)):
            continue
        if admissions and not re.search('保研|推免|推荐免试|夏令营|面经|研学营', title + ' ' + preview):
            continue
        # Snippets may help retrieve a relevant link, never stand in for a read article.
        links[url] = dict(title=title, url=url, excerpt='', read_status='excerpt_only')
    return list(links.values())


def _read(url):
    if not _SLOTS.acquire(blocking=False):
        return None
    try:
        return read_public_article('zhihu', url)
    finally:
        _SLOTS.release()


async def read_candidates(blocks):
    selected = {}
    for block in blocks:
        if block.mentor:
            continue
        for source in block.sources:
            if source.platform != 'zhihu' or source.read_status != 'excerpt_only':
                continue
            url = canonical_content_url(source.url)
            if url and ('/answer/' in url or '/p/' in url) and len(selected) < 3:
                selected.setdefault(url, (block, source))

    async def enrich(url, block, source):
        try:
            article = await asyncio.wait_for(asyncio.to_thread(_read, url), _READ_SECONDS)
        except Exception:
            # A single malformed public page must not erase other sources.
            # asyncio.CancelledError propagates to the enclosing workflow.
            return
        if not article:
            return
        title, body = article
        # Leave oversized documents as links rather than silently clipping them.
        if not title.strip() or not 20 <= len(body.strip()) <= 48_000:
            return
        source.title = title
        source.read_text = body
        source.excerpt = body[:260]
        source.read_status = 'readable'
        block.status = 'evidence'
        block.sources[:] = [
            item for item in block.sources
            if item.platform != 'zhihu' or item.read_status != 'excerpt_only'
            or canonical_content_url(item.url) != url
        ]

    await asyncio.gather(*(enrich(url, *pair) for url, pair in selected.items()))


def order_equal_zhihu(approved, documents, rank):
    """Preserve provider order only in tied Zhihu slots for the same goal."""
    positions = {doc['doc_id']: i for i, doc in enumerate(documents) if doc['platform'] == 'zhihu'}
    tied = {}
    for index, pair in enumerate(approved):
        doc = pair[0]
        if doc['doc_id'] in positions:
            tied.setdefault((doc['goal_id'], rank(pair)[:-1]), []).append(index)
    for indices in tied.values():
        ordered = sorted((approved[i] for i in indices), key=lambda pair: positions[pair[0]['doc_id']])
        for index, pair in zip(indices, ordered):
            approved[index] = pair


def interview_excerpt(source, question, goal):
    """One verbatim index sentence beside its link. Never material for synthesis."""
    from . import workflow_model as model
    from .workflow_fallback import term
    from .workflow_reading import _passages
    from .workflow_runtime import time_bounds

    url = canonical_content_url(source.url)
    if (source.platform != 'zhihu' or source.read_status != 'excerpt_only'
            or not url or not ('/answer/' in url or '/p/' in url)
            or not source.excerpt or term(goal, 'exclusions')):
        return ''
    if not re.search('面试|面经|机试|复试|考生.{0,20}回忆', question):
        return ''
    tracks = model._admission_tracks({'question': question}, goal)
    if len(tracks) != 1:
        return ''
    topics = [pattern for pattern in ('英语|英文|外语|口语', '机试|上机|机考') if re.search(pattern, question)]
    school, department = term(goal, 'school'), term(goal, 'department')
    requested_time = re.search(r'近(?:两|2|五|5)年|20\d{2}[年届级]', question)
    period = term(goal, 'time_range') or (requested_time[0] if requested_time else '')
    if '届' in period or '级' in period:
        return ''
    try:
        bounds = time_bounds(period)
    except ValueError:
        return ''
    if period and not bounds:
        return ''
    for part in re.split(r'(?<=[。！])|\n', source.excerpt):
        sentence = part.strip()
        if (not 20 <= len(sentence) <= 160 or not sentence.endswith(('。', '！'))
                or sentence.rstrip('。！') in source.title or _passages(sentence) != sentence
                or re.search(r'点点|diandian|[<>@]|…|\.{3}|招生简章|校级政策|通知|规定|占比|拟录取|截图', sentence, re.I)):
            continue
        if (not tracks[0].search(sentence) or any(t.search(sentence) for t in model._TRACKS if t != tracks[0])
                or '我' not in sentence or not model._FIRST_HAND.search(sentence)
                or not re.search('自我介绍|介绍|提问|被问|问我|用英语|用英文|追问|翻译|朗读|抽到|写了|实现|编程|题目', sentence)
                or not re.search('面试|复试|机试|机考|上机', sentence)
                or (topics and not any(re.search(pattern, sentence) for pattern in topics))
                or model.filter_admission_text(sentence, question, goal) != sentence):
            continue
        if any(label and label not in sentence for label in (school, department)):
            continue
        if school and re.search('大学|学院', sentence.replace(school, '').replace(department, '')):
            continue
        # Do not date an event from publication time, class year or title.
        if bounds:
            years = re.findall(r'(?<!\d)(20\d\d)年', sentence)
            first_full_year = bounds[0].year + int((bounds[0].month, bounds[0].day) != (1, 1))
            if len(years) != 1 or not first_full_year <= int(years[0]) <= bounds[1].year:
                continue
        return sentence
    return ''


_SHORT_SCHOOL_TITLE = re.compile(
    r'(?:^|圆梦|上岸|录取于|保研到|拿到|放弃|[，,、！!：:])'
    r'(?:' + '|'.join(map(re.escape, SCHOOL_NAMES)) + r')'
    r'(?=材料|计算机|面试|保研|推免|复试|夏令营|录取|上岸|经管|法学|化学|经验|[，,、！!：:]|$)')


def _other_school_lead(source, goal):
    from .api import compact, explicit_schools

    school = goal.get('school') or {}
    if not isinstance(school, dict) or school.get('status') not in ('explicit', 'confirmed', 'official_verified'):
        return False
    name = school.get('value')
    if not isinstance(name, str) or not name.strip():
        return False
    target = SCHOOL_NAMES.get(name, name)
    if target not in SCHOOL_NAMES.values():
        return False
    aliases = {target, *(short for short, full in SCHOOL_NAMES.items() if full == target)}
    # Short forms can rescue a relevant lead without authorizing a publisher lookup.
    aliases.update({'西安交通大学': ('XJTU',), '上海交通大学': ('SJTU',),
                    '浙江大学': ('ZJU',)}.get(target, ()))
    title, preview = compact(source.title), compact(source.excerpt or '')
    if target == '北京大学':
        aliases.discard('北大')
        if any(re.search('北大(?!学)', field) for field in (title, preview)):
            return False
    if any(compact(alias) in title or compact(alias) in preview for alias in aliases):
        return False
    # Generic experience titles are useful. Require an explicit competing
    # institution, not a substring such as 北大 in 东北大学.
    if target == '西安交通大学' and any(re.search('西交(?!利物浦)', field) for field in (title, preview)):
        return False
    if target == '上海交通大学' and any(re.search('上交(?!材料清单|申请|文件|资料)', field) for field in (title, preview)):
        return False
    named = explicit_schools(title)
    if named and not re.search('怎么|如何|考上|一所|我的|普通|双非|重点|这所|这样的|理想|目标|本科|选择|其他|各个', named[0]):
        return True
    return any(full in title for full in SCHOOL_NAMES.values()) or bool(_SHORT_SCHOOL_TITLE.search(title))


def interview_retry(question, goal):
    """Offer one shorter query when no lead covers the requested interview."""
    from . import workflow_model as model
    from .api import compact
    from .workflow_fallback import term

    intent = re.sub(r'^\s*(?:只查|仅查|只看|仅看)知乎[，,：:\s]+', '', question)
    if (term(goal, 'direction') or term(goal, 'exclusions') or not model.receiving_interview(question, goal)
            or not re.search('面经|面试经验|复试经验|面试经历|会问|问什么|问过哪些', question)
            or re.search('仅限|限定|只看|必须|不要|排除|不看|英语|英文|机试|笔试|考博|对比|比较|仅看|仅查|只查|限于', intent)):
        return None
    school, department = term(goal, 'school'), term(goal, 'department')
    school = SCHOOL_NAMES.get(school, school)
    alias = next((short for short, full in SCHOOL_NAMES.items() if full == school), '')
    if school == '南京大学':
        alias = school  # Avoid ambiguous abbreviations when searching for this campus.
    subject = re.sub(r'(?:学院|学部|系)$', '', department)
    if (not alias or not re.fullmatch(r'[\u4e00-\u9fff]{2,14}', subject)
            or subject not in question or not (school in question or alias in question)):
        return None
    if any(goal[k].get('status') not in ('explicit', 'confirmed', 'official_verified') for k in ('school', 'department')):
        return None

    def rejected(hit):
        return (_other_school_lead(hit, goal)
                or model.unrelated_index_lead(hit.title, (hit.excerpt or '')[:260], question, goal))

    def mentions_school(text):
        return school in text or (bool(re.search('北大(?!学)', text)) if alias == '北大' else alias in text)

    def matches(hit):
        text = compact(hit.title) + ' ' + compact((hit.excerpt or '')[:260])
        return bool(not rejected(hit) and mentions_school(text) and subject in text
                    and re.search('保研|推免', text) and re.search('面经|面试|复试', text))

    def plan(query, hits):
        short = f'{alias} {subject} 保研 面试'
        if '专业问题' in question:
            short += ' 专业问题'
        if (compact(short) == compact(query) or subject not in query or not mentions_school(query)
                or any(matches(hit) for hit in hits)):
            return None
        return short, matches, [hit for hit in hits if not rejected(hit)]

    return plan


def remember_candidate(data, source, question, goal):
    """A repeated search may add a quote to its own lead, never another goal's."""
    from . import workflow_model as model

    url = canonical_content_url(source.url)
    if not url or not source.title.strip():
        return
    if _other_school_lead(source, goal) or model.unrelated_index_lead(source.title, source.excerpt or '', question, goal):
        return
    candidates = data.setdefault('zhihu_candidates', [])
    owners = data.setdefault('candidate_goals', {})
    item = next((c for c in candidates if c['url'] == url), None)
    if item is None:
        if len(candidates) >= 12:
            return
        item = dict(title=source.title.strip()[:500], url=url, read_status='excerpt_only')
        candidates.append(item)
        owners[url] = goal['goal_id']
    if owners.get(url) == goal['goal_id'] and not item.get('index_excerpt'):
        if quote := interview_excerpt(source, question, goal):
            item['index_excerpt'] = quote
