"""Read selected public Zhihu answers and columns for the research workflow only."""
import asyncio
import re
from threading import BoundedSemaphore

from ..xiaohongshu.library.public_article_body import read_public_article
from ..zhihu.connector import canonical_content_url


# A slow synchronous reader can outlive the caller's timeout. Hold the slot in
# the reader thread until it really exits, including when a turn is cancelled.
_SLOTS = BoundedSemaphore(3)
_READ_SECONDS = 5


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


def remember_candidate(data, source, question, goal):
    """A repeated search may add a quote to its own lead, never another goal's."""
    url = canonical_content_url(source.url)
    if not url or not source.title.strip():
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
