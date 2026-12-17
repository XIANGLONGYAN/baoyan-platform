"""Authenticated orchestration for bounded, source-backed information retrieval."""
import asyncio
from datetime import datetime, timedelta, timezone
from itertools import zip_longest
import re
import sqlite3
import unicodedata
from typing import Literal
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from baoyan.modules.message_sources.wechat_search import candidate_url as wechat_article_url, search_wechat
from baoyan.modules.zhihu.connector import ZhihuSearch, ZhihuSearchError
from baoyan.web_sources import DEFAULT_DOMAINS, NativeSettings, WebError, official_url
from .official import URL_PATTERN, WORKFLOW_READ_ALL
from .school_names import SCHOOL_NAMES

DEFAULT_PLATFORMS = ('official', 'wechat', 'xiaohongshu')
PLATFORMS = (*DEFAULT_PLATFORMS, 'zhihu')
PLATFORM_TERMS = {
    'official': r'学校官网|学院官网|院校官网|学院网站|学校网站|招生官网|官网',
    'wechat': r'微信公众号|公众号|微信',
    'xiaohongshu': r'小红书|XHS',
    'zhihu': r'知乎',
}
QQ_GROUP_TERMS = r'(?<![a-zA-Z0-9.])QQ(?:\s*群)?(?![a-zA-Z0-9.])'
ALL_PLATFORM_TERMS = '|'.join((*PLATFORM_TERMS.values(), QQ_GROUP_TERMS))
MAX_TARGETS = 3
MAX_SOURCES = 6
YEAR = re.compile(r'(?<![0-9])20[0-9]{2}(?![0-9])')
LEADING_SCHOOL = re.compile(r'^([\u3400-\u9fff]{2,18}?大学)')
TOPICS = ('预推免', '夏令营', '面经', '申请背景', 'BG', '招生', '评价', '课题组', '科研方向', '招生简章', '截止')
EVIDENCE_TOPICS = {
    '招生': ('招生', '招收', '招募', '名额', '推免', '夏令营', '报名'),
    '评价': ('评价', '指导', '带学生', '组会', '氛围', '亲历'),
    '面经': ('面经', '面试', '笔试', '复试'),
    '申请背景': ('申请背景', 'bg', '绩点', '排名', '背景'),
}
Platform = Literal['official', 'wechat', 'xiaohongshu', 'zhihu']
UnavailableReason = Literal[
    'not_configured', 'quota_unavailable', 'login_required', 'verification_required', 'rate_limited',
    'timeout', 'connection_failed', 'busy', 'upstream_unavailable',
]


class InformationQuery(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=1000)
    exclude_saved: bool | None = None
    official_notices_only: bool | None = None
    discovery_id: UUID | None = None
    candidate_indices: list[StrictInt] | None = Field(default=None, max_length=MAX_TARGETS)
    sources: list[Platform] | None = Field(default=None, min_length=1, max_length=len(PLATFORMS))

    @field_validator('sources')
    @classmethod
    def validate_sources(cls, sources):
        if sources is not None and len(sources) != len(set(sources)):
            raise ValueError('来源不能重复')
        return sources


class TopicRecoveryQuery(InformationQuery):
    recovery_task_id: str = Field(pattern=r'^[0-9a-f]{32}$')


class Mentor(BaseModel):
    name: str
    school: str
    department: str


class WechatInvitation(BaseModel):
    destination: Literal["notices", "messages"]
    account: str
    label: str
    id: str = ''
    subscribed: bool = False


class Invitation(BaseModel):
    kind: Literal['notice']
    label: str
    school: str = ''
    department: str = ''
    id: str = ''
    subscribed: bool = False
    source_url: str = ''


RetrievalMethod = Literal['browser', 'official_reader', 'official_index']


class Source(BaseModel):
    invitation: Invitation | None = None
    wechat_invitation: WechatInvitation | None = None
    platform: Platform
    title: str
    url: str
    excerpt: str = ''
    read_text: str = ''
    text_truncated: bool = False
    read_status: Literal['readable', 'verification_required', 'unavailable', 'excerpt_only']
    publisher: str = ''
    bucket: Literal['university', 'selected', 'unverified'] | None = None
    evidence_url: str | None = None
    retrieval_method: RetrievalMethod | None = None
    created_at: int | None = None
    edited_at: int | None = None


class EvidencePoint(BaseModel):
    topic: str
    excerpt: str
    source_url: str


class SearchBlock(BaseModel):
    mentor: Mentor | None = None
    status: Literal['evidence', 'no_evidence', 'source_blocked']
    sources: list[Source]
    blocked_sources: list[Platform]
    busy_sources: list[Platform] = Field(default_factory=list)
    points: list[EvidencePoint]
    unavailable_reasons: dict[Platform, UnavailableReason] = Field(default_factory=dict)
    unattributed_sources: list[Source] = Field(default_factory=list)
    xhs_recovery_task_id: str | None = None


class SearchResponse(BaseModel):
    blocks: list[SearchBlock]


def normalize(query: str) -> str:
    text = ' '.join(unicodedata.normalize('NFKC', query).split())
    year = datetime.now(timezone(timedelta(hours=8))).year
    for relative, resolved in (('今年', year), ('去年', year - 1), ('明年', year + 1)):
        text = text.replace(relative, f'{resolved}年')
    return re.sub(r'^(?:(?:请|帮我|我想|想要)(?:帮我)?(?:查一下|找一下|搜索|看看|查找)\s*)', '', text).strip(' ，,。？?') or text


def scoped_query(mentor: Mentor, question: str) -> str:
    # Keep the selected identity ahead of topic hints. User prose cannot add a second target.
    identity = ' '.join((mentor.name, mentor.school, mentor.department)).strip()
    years = list(dict.fromkeys(YEAR.findall(question)))
    cues = [cue for cue in TOPICS if cue.casefold() in question.casefold()]
    return ' '.join((identity, *years, *(cues or ['招生', '评价'])))[:96]


def explicit_source_restriction(question):
    return re.search(
        r'(?:只|仅)(?:查|搜|看)?\s*(?:在|从)?\s*((?:' + ALL_PLATFORM_TERMS + r')(?:\s*[、和与及]\s*(?:' + ALL_PLATFORM_TERMS + r'))*)',
        question, re.I,
    )


def retired_qq_only(question, explicit=None):
    restriction = explicit if explicit is not None else explicit_source_restriction(question)
    if restriction:
        return bool(re.fullmatch(QQ_GROUP_TERMS, restriction.group(1), re.I))
    return bool(re.match(
        r'(?:请|帮我|请帮我)?\s*(?:查|搜|找|查一下|搜一下)?\s*(?:在|从)\s*' + QQ_GROUP_TERMS,
        question, re.I,
    ))


def source_plan(question: str, *, selected_sources=None, authoritative=False, defaults=DEFAULT_PLATFORMS):
    explicit = explicit_source_restriction(question)
    if retired_qq_only(question, explicit):
        return ()
    if authoritative and selected_sources is not None:
        return tuple(platform for platform in PLATFORMS if platform in selected_sources)
    if bare_official_url(question):
        return ('official',)
    if has_official_link(question):
        question = URL_PATTERN.sub(' ', question)
        if not re.search(ALL_PLATFORM_TERMS, question, re.I):
            return ('official',)
    selected_text = explicit.group(1) if explicit else question
    selected = []
    excluded = []
    for platform, aliases in PLATFORM_TERMS.items():
        excluded_pattern = (r'(?:(?:(?<!分)别|不|不要)(?:查|搜|看|检索|在|用|从)|排除|不需要|无需|不要|不用)\s*(?:'
                            + aliases + r')|(?:' + aliases + r')\s*(?:不看|不查|不搜|不用|无需|不需要)(?=[，,。；;！!\s]|$)')
        if re.search(excluded_pattern, question, re.I):
            excluded.append(platform)
        elif re.search(aliases, selected_text, re.I):
            selected.append(platform)
    fallback = tuple(platform for platform in PLATFORMS if platform in selected_sources) if selected_sources else defaults
    return tuple(platform for platform in (selected or fallback)
                 if platform not in excluded)


def bare_official_url(question: str) -> bool:
    return bool(re.fullmatch(r'https?://\S+', question) and official_url(question, DEFAULT_DOMAINS))


def has_official_link(question: str) -> bool:
    return any(official_url(value, DEFAULT_DOMAINS) for value in URL_PATTERN.findall(question))


def direct_wechat_url(question: str) -> str | None:
    value = question.strip()
    return wechat_article_url(value) if URL_PATTERN.fullmatch(value) else None


def verification_article_url(url: str) -> str | None:
    """Only expose the public article, never verification, session or redirect parameters."""
    from baoyan.modules.message_sources.wechat import link_key, query_params

    article = wechat_article_url(url)
    if not article:
        return None
    try:
        key = link_key(article)
    except ValueError:
        return None
    parsed = urlsplit(article)
    if isinstance(key, str):
        return parsed._replace(query='').geturl() if len(parsed.path) <= 256 else None
    fields = dict(zip(('__biz', 'mid', 'idx'), key, strict=True))
    sn = query_params(parsed.query).get('sn', [])
    if len(sn) == 1 and re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', sn[0]):
        fields['sn'] = sn[0]
    return parsed._replace(query=urlencode(fields)).geturl()


def question_without_platform_terms(question: str) -> str:
    question = re.sub(ALL_PLATFORM_TERMS, ' ', question, flags=re.I)
    question = re.sub(r'^\s*(?:只查|只搜|只看|仅查|仅搜|仅看|优先查|查一下|搜一下|查|搜|在|从)+(?:[ 的里:：]*)', '', question)
    return ' '.join(question.split())


def active_query(question: str) -> str:
    question = question_without_platform_terms(question)
    if len(question) <= 96:
        return question
    carried_years = [year for year in dict.fromkeys(YEAR.findall(question)) if year not in question[:80]][:3]
    suffix = ' ' + ' '.join(carried_years) if carried_years else ''
    return question[:96 - len(suffix)] + suffix


def explicit_schools(question: str) -> tuple[str, ...]:
    # Only enforce literal, leading institution names. Ambiguous shorthand stays a search hint.
    question = re.sub(r'^(?:想了解|想知道|我想了解|我想知道|关于|求|帮我找)\s*', '', question)
    schools = []
    while match := LEADING_SCHOOL.match(question):
        if match[1].startswith(('哪些', '哪个', '什么', '国内', '全国', '所有', '推荐')):
            break
        schools.append(compact(match[1]))
        separator = re.match(r'\s*(?:和|与|、|以及|及|或)\s*', question[match.end():])
        if not separator:
            break
        question = question[match.end() + separator.end():]
    return tuple(schools)


def compact(text: str) -> str:
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def matches_follow_terms(terms, title: str, content: str) -> bool:
    """Each term must occur in one field, even if different terms occur in different fields."""
    fields = compact(title), compact(content)

    def matches(term, field):
        if term in SCHOOL_NAMES and SCHOOL_NAMES[term] in field:
            return True
        if term == '北大':
            # Ignore embedded matches without hiding a second school in the same field.
            field = re.sub(r'[东西中湖河台臺淮]北大学', ' ', field)
        return term in field

    return all(any(matches(term, field) for field in fields) for term in map(compact, terms))


def identity_excerpt(mentor: Mentor, text: str) -> str:
    # Require name, institution and department in the same original clause.
    # Search-result titles and adjacent unrelated clauses do not establish identity.
    name, school, department = map(compact, (mentor.name, mentor.school, mentor.department))
    if not all((name, school, department)):
        return ''
    for clause in re.split(r'[。！？!?；;，,\n]', text):
        passage = compact(clause)
        if len(clause) <= 260 and name in passage and school in passage and department in passage:
            return clause.strip()
    return ''


def source_url(platform: Platform, url: str) -> bool:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if platform == 'official':
        return official_url(url, DEFAULT_DOMAINS) is not None
    allowed = {
        'wechat': {'mp.weixin.qq.com'},
        'xiaohongshu': {'www.xiaohongshu.com', 'xiaohongshu.com', 'xhslink.com', 'xhslink.cn'},
        'zhihu': {'www.zhihu.com', 'zhuanlan.zhihu.com'},
    }
    return parsed.scheme == 'https' and parsed.netloc in allowed[platform]


async def wechat_sources(query: str) -> list[dict]:
    direct_url = direct_wechat_url(query)
    from .wechat_leads import first_article
    if direct_url:
        results = await search_wechat(query, direct_urls=(direct_url,))
    elif WORKFLOW_READ_ALL.get() and (priority := first_article(query)):
        results = await search_wechat(query, workflow_priority=priority)
    else:
        results = await search_wechat(query)
    records = []
    from .wechat_invites import CAMPUS_UNITS
    for hit in results.items:
        row = {'platform': 'wechat', **hit.model_dump(), 'read_text': hit._read_text}
        # An HTTP access refusal alone (including a rate limit) is not
        # evidence of an interactive challenge the user can complete.
        if hit._access_restricted:
            row['read_status'] = 'unavailable'
        if hit.read_status == 'readable' and hit.bucket == 'selected' and (hit.follow_account or '').startswith('biz:') and hit.publisher:
            row['wechat_invitation'] = dict(destination='messages', account=hit.follow_account, label=hit.publisher)
        elif hit.read_status == 'readable' and hit.bucket == 'university' and hit.follow_account in CAMPUS_UNITS:
            row['wechat_invitation'] = dict(destination='notices', account=hit.follow_account,
                                            label=' · '.join(CAMPUS_UNITS[hit.follow_account]))
        records.append(row)
    return records


async def official_sources(owner: str, query: str) -> list[dict]:
    from .official import search_official

    return await search_official(owner, query)


async def zhihu_sources(searcher: ZhihuSearch | None, query: str) -> list[dict]:
    from ..zhihu.experience import search_candidates

    if searcher is None:
        raise ZhihuSearchError('ZHIHU_NOT_CONFIGURED')
    return [{
        'title': hit.title, 'url': hit.url, 'excerpt': hit.excerpt,
        'publisher': hit.author, 'created_at': hit.created_at, 'edited_at': hit.edited_at,
        'read_status': 'excerpt_only',
    } for hit in await search_candidates(searcher, query)]


def unavailable_reason(code: str) -> UnavailableReason | None:
    return {
        'MODEL_NOT_CONFIGURED': 'not_configured',
        'WECHAT_SEARCH_CONFIGURATION': 'not_configured',
        'MODEL_INSUFFICIENT_BALANCE': 'quota_unavailable',
        'ZHIHU_QUOTA_BUSY': 'busy',
        'OFFICIAL_READ_TIMEOUT': 'timeout',
        'XHS_COLLECTION_DISABLED': 'not_configured',
        'CONNECTION_FAILED': 'connection_failed',
        'ZHIHU_NOT_CONFIGURED': 'not_configured',
        'ZHIHU_FREE_QUOTA_UNAVAILABLE': 'quota_unavailable',
        'LOGIN_REQUIRED': 'login_required',
        'ZHIHU_API_20001': 'not_configured',
        'ZHIHU_HTTP_401': 'not_configured',
        'ZHIHU_HTTP_403': 'not_configured',
        'VERIFICATION_REQUIRED': 'verification_required',
        'UPSTREAM_RATE_LIMITED': 'rate_limited',
        'ZHIHU_HTTP_429': 'rate_limited',
        'OFFICIAL_SEARCH_TIMEOUT': 'timeout',
        'OFFICIAL_CONNECTION_FAILED': 'connection_failed',
        'OFFICIAL_DNS_FAILED': 'connection_failed',
    }.get(code)


async def run_source(call):
    from .xhs import XhsSearchUnavailable
    from .xhs_queue import BUSY_CODES

    try:
        return await asyncio.wait_for(call(), timeout=48), None, None, None
    except XhsSearchUnavailable as error:
        busy = error.code in BUSY_CODES
        reason = unavailable_reason(error.code) or ('busy' if busy else 'upstream_unavailable')
        return error.records, 'busy' if busy else 'blocked', reason, error.recovery_task_id
    except ZhihuSearchError as error:
        return [], 'blocked', unavailable_reason(str(error)) or 'upstream_unavailable', None
    except WebError as error:
        return [], 'blocked', unavailable_reason(error.code) or 'upstream_unavailable', None
    except TimeoutError:
        return [], 'blocked', 'timeout', None
    except OSError:
        return [], 'blocked', 'connection_failed', None
    except (ValueError, sqlite3.Error):
        return [], 'blocked', 'upstream_unavailable', None


async def build_block(owner, xhs_search, query: str, mentor: Mentor | None,
                      platforms=None, *, zhihu_searcher: ZhihuSearch | None = None, official_notices_only=False,
                      include_source=None, result_limit=MAX_SOURCES, school_targets=None,
                      zhihu_public_links=False) -> SearchBlock:
    search_term = scoped_query(mentor, query) if mentor else active_query(query)
    platforms = source_plan(query) if platforms is None else platforms
    direct_official = mentor is None and has_official_link(query)
    direct_wechat = mentor is None and direct_wechat_url(query)
    official_term = query if direct_official else search_term
    wechat_term = direct_wechat or search_term
    if not search_term:
        return SearchBlock(mentor=mentor, status='no_evidence', sources=[], blocked_sources=[], points=[])
    from .official import search_official

    calls = {
        'official': lambda: (search_official(owner, query, notices_only=True) if official_notices_only
                             else official_sources(owner, official_term)),
        'wechat': lambda: wechat_sources(wechat_term),
        'xiaohongshu': lambda: xhs_search(owner, search_term),
        'zhihu': lambda: zhihu_sources(zhihu_searcher, search_term),
    }
    if zhihu_public_links and zhihu_searcher is None and mentor is None:
        from .zhihu_body import public_links
        calls['zhihu'] = lambda: public_links(search_term)
    sources_status = await asyncio.gather(*(run_source(calls[platform]) for platform in platforms))
    evidence_by_platform = []
    candidates_by_platform = []
    blocked = []
    unavailable_reasons = {}
    unattributed = []
    busy = []
    seen = set()
    requested_years = set(YEAR.findall(URL_PATTERN.sub(' ', query) if direct_official or direct_wechat else query))
    requested_topics = {
        topic: terms for topic, terms in EVIDENCE_TOPICS.items()
        if any(term in query.casefold() for term in terms)
    }
    schools = explicit_schools(search_term) if mentor is None else ()
    if school_targets is not None:
        schools = school_targets
    recovery_task_id = None
    for platform, (records, unavailable, reason, task_id) in zip(platforms, sources_status, strict=True):
        if platform == 'xiaohongshu':
            recovery_task_id = task_id
        evidence = []
        candidates = []
        if unavailable == 'busy':
            busy.append(platform)
        elif unavailable == 'blocked' or any(record['read_status'] in ('verification_required', 'unavailable') for record in records):
            blocked.append(platform)
        if reason is not None:
            unavailable_reasons[platform] = reason
        elif any(record['read_status'] == 'verification_required' for record in records):
            unavailable_reasons[platform] = 'verification_required'
        for record in records[:MAX_SOURCES]:
            url = record['url']
            if not source_url(platform, url) or (include_source is not None and not include_source(platform, url)):
                continue
            title = str(record['title'] or '')[:500]
            excerpt = str(record.get('excerpt') or '')[:260]
            if platform == 'zhihu':
                if mentor:
                    excerpt = identity_excerpt(mentor, excerpt)
                    if not excerpt:
                        continue
                if url not in seen:
                    seen.add(url)
                    hit = Source(platform=platform, title=title, url=url, excerpt=excerpt,
                                 read_status='excerpt_only', publisher=record.get('publisher') or '',
                                 created_at=record.get('created_at'), edited_at=record.get('edited_at'))
                    (unattributed if mentor else candidates).append(hit)
                continue
            readable = record['read_status'] == 'readable'
            raw = str(record.get('match_text') or excerpt)[:12_000]
            text = f'{title}\n{raw}'
            if readable and schools and not official_notices_only and not any(school in compact(text) for school in schools):
                continue
            if readable and requested_years and requested_years.isdisjoint(YEAR.findall(text)):
                continue
            if mentor:
                if not readable:
                    continue
                excerpt = identity_excerpt(mentor, raw)
                if not excerpt:
                    continue
            claim_text = excerpt if mentor else raw
            if readable and requested_topics and not official_notices_only and not any(
                term in claim_text.casefold() for terms in requested_topics.values() for term in terms
            ):
                continue
            if readable and requested_years and requested_years.isdisjoint(YEAR.findall(f'{title}\n{excerpt}')):
                continue
            key = urlsplit(url)._replace(fragment='').geturl()
            if key in seen:
                continue
            seen.add(key)
            body_text=(record.get('read_text') or record.get('match_text') or '') if readable and platform in ('official','wechat','xiaohongshu') else ''
            truncated=bool(record.get('text_truncated')) or (not WORKFLOW_READ_ALL.get() and len(body_text)>12_000)
            if not WORKFLOW_READ_ALL.get():body_text=body_text[:12_000]
            source = Source(platform=platform, title=title, url=url, excerpt=excerpt if readable or platform == 'wechat' else '',
                            read_text=body_text, text_truncated=truncated,
                            read_status=record['read_status'], publisher=record.get('publisher') or '',
                            bucket=record.get('bucket'), evidence_url=record.get('evidence_url'),
                            retrieval_method=record.get('retrieval_method'), invitation=record.get('invitation') if readable else None,
                            wechat_invitation=record.get('wechat_invitation') if readable else None)
            (evidence if readable else candidates).append(source)
        if platform == 'zhihu' and len(schools) == 1 and not mentor:
            school = schools[0]
            names = [school, *(alias for alias, full in SCHOOL_NAMES.items() if full == school)]
            candidates.sort(key=lambda hit: not any(
                matches_follow_terms([name], hit.title, hit.excerpt) for name in names
            ))
        evidence_by_platform.append(evidence)
        candidates_by_platform.append(candidates)
    status = 'evidence' if any(evidence_by_platform) else 'source_blocked' if blocked or busy else 'no_evidence'
    sources = [
        source
        for groups in (evidence_by_platform, candidates_by_platform)
        for row in zip_longest(*groups)
        for source in row if source is not None
    ][:result_limit]
    points = []
    for topic, terms in requested_topics.items():
        for source in sources:
            # Match the quote itself so a search title alone never creates a claim.
            if source.read_status == 'readable' and any(term in source.excerpt.casefold() for term in terms):
                points.append(EvidencePoint(topic=topic, excerpt=source.excerpt, source_url=source.url))
                break
    return SearchBlock(mentor=mentor, status=status, sources=sources, blocked_sources=blocked, busy_sources=busy,
                       points=points, unavailable_reasons=unavailable_reasons, unattributed_sources=unattributed,
                       xhs_recovery_task_id=recovery_task_id)


def create_router(message_path, discoveries, owner_dependency, *, xhs_search=None, collection_enabled=True,
                  follow_path=None, source_stores=None, recoverable_xhs_search=None, verification_enqueue=None):
    from pathlib import Path
    from .follow_api import create_router as create_follow_router
    from .follows import Store

    router = APIRouter(prefix='/web-api/information-search', tags=['information-search'])
    follow_store = Store(follow_path or Path(message_path).with_name('information-follows.sqlite3'))
    router.include_router(create_follow_router(follow_store, discoveries, owner_dependency, verification_enqueue=verification_enqueue))

    from .invites import Invitations as OfficialInvitations
    official_invitations = OfficialInvitations(follow_store, source_stores[1] if source_stores else None)
    router.include_router(official_invitations.router(owner_dependency))
    from .wechat_invites import Invitations
    invitations = Invitations(follow_store, source_stores[1] if source_stores else None)
    router.include_router(invitations.router(owner_dependency))

    if not collection_enabled:
        async def xhs_search(owner, query):
            raise WebError('XHS_COLLECTION_DISABLED')
    elif xhs_search is None:
        async def xhs_search(owner, query):
            raise WebError('XHS_WORKER_UNAVAILABLE')

    try:
        zhihu_searcher = ZhihuSearch.from_environment(quota_lock=follow_store.path.with_name('zhihu-quota.sqlite3'))
    except ValueError:
        zhihu_searcher = None

    @router.get('/platform-capabilities', response_model=dict[str, bool])
    async def platform_capabilities(_owner: str = Depends(owner_dependency)):
        import os
        from . import diandian
        result = {'zhihu_search_configured': zhihu_searcher is not None,
                  'xhs_collection_enabled': collection_enabled}
        if zhihu_searcher is None:
            try:
                NativeSettings.from_env()
            except ValueError:
                pass
            else:
                result['zhihu_public_links'] = True
        root = os.environ.get('XHS_DIANDIAN_PROFILE_ROOT')
        if root and diandian.enabled() and os.environ.get('BAOYAN_LOCAL_DIANDIAN_OWNER') == str(_owner):
            result['xhs_local_login'] = True
            if collection_enabled and diandian.local_profile_root(_owner):
                result['xhs_local_only'] = True
            result['xhs_window_confirmed'] = await diandian.authorization_state(root, str(_owner))
            result['xhs_window_open'] = diandian.authorization_window_open(root, str(_owner))
        return result

    def discovery_filter(owner):
        from .experience import library_context, unsaved_filter
        saved, _, _ = library_context(source_stores[2] if source_stores else None, owner, None, ())
        return unsaved_filter(saved)

    @router.post('/search', response_model=SearchResponse)
    async def search(payload: InformationQuery, owner: str = Depends(owner_dependency)):
        return await execute_search(payload, owner, xhs_search)

    async def execute_search(payload, owner, xhs_handler, *, authoritative=False):
        from .scope import ScopeError, resolve_scope
        from .xhs import XhsSearchUnavailable

        try:
            scope = resolve_scope(discoveries, owner, payload.discovery_id, payload.candidate_indices)
        except ScopeError as error:
            status = {'DISCOVERY_SCOPE_NOT_FOUND': 404, 'DISCOVERY_SCOPE_NOT_COMPLETE': 409}.get(str(error), 422)
            raise HTTPException(status, detail={'code': str(error)}) from None
        mentors = [Mentor.model_validate(item) for item in scope] if scope else [None]
        if has_official_link(payload.query) or direct_wechat_url(payload.query):
            # Preserve encoded paths, query parameters and case while normalizing the surrounding question.
            parts = re.split(f'({URL_PATTERN.pattern})', payload.query, flags=re.I)
            query = ' '.join(part if i % 2 else normalize(part) for i, part in enumerate(parts) if part.strip())
        else:
            query = normalize(payload.query)
        platforms = tuple(platform for platform in source_plan(query, selected_sources=payload.sources, authoritative=authoritative)
                          if payload.sources is None or platform in payload.sources)
        if payload.official_notices_only:
            if payload.sources != ['official'] or scope:
                raise HTTPException(422, detail={'code': 'INFORMATION_SEARCH_SOURCE_CONFLICT'})
            platforms = ('official',)
        if not platforms:
            raise HTTPException(422, detail={'code': 'INFORMATION_SEARCH_SOURCE_CONFLICT'})
        xhs_slot = asyncio.Lock()
        xhs_blocked = None

        async def serial_xhs(identity, term):
            nonlocal xhs_blocked
            try:
                async with asyncio.timeout(46), xhs_slot:
                    if xhs_blocked:
                        raise XhsSearchUnavailable(xhs_blocked, [])
                    try:
                        return await xhs_handler(identity, term)
                    except XhsSearchUnavailable as error:
                        if error.code in {'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED'}:
                            xhs_blocked = error.code
                        raise
            except TimeoutError:
                raise XhsSearchUnavailable('XHS_WORKER_BUSY', []) from None

        include = await asyncio.to_thread(discovery_filter, owner) if payload.exclude_saved else None
        workflow_zhihu = authoritative and WORKFLOW_READ_ALL.get() and payload.sources == ['zhihu'] and not scope
        blocks = await asyncio.gather(*(build_block(
            owner, serial_xhs, query, mentor, platforms, zhihu_searcher=zhihu_searcher,
            zhihu_public_links=workflow_zhihu and zhihu_searcher is None,
            official_notices_only=payload.official_notices_only, include_source=include,
        ) for mentor in mentors))
        if workflow_zhihu and zhihu_searcher is not None:
            from .zhihu_body import read_candidates
            await read_candidates(blocks)
        official_invitations.prepare(owner, [s for block in blocks for s in block.sources])
        invitations.prepare(owner, [s for block in blocks for s in block.sources])
        return SearchResponse(blocks=blocks)

    from . import topic
    import time

    topic_path = Path(message_path).with_name('topic-evidence.sqlite3')

    @router.post('/topic-plan', response_model=topic.TopicPlan)
    def topic_plan(payload: InformationQuery, owner: str = Depends(owner_dependency)):
        question = normalize(payload.query)
        platforms = source_plan(question, selected_sources=payload.sources,
                                authoritative=True, defaults=PLATFORMS)
        if not platforms:
            raise HTTPException(422, detail={'code': 'INFORMATION_SEARCH_SOURCE_CONFLICT'})
        scoped = payload.discovery_id is not None or payload.candidate_indices is not None
        fresh = bool(re.search(r'最新|最近|近期|今天|刚刚|实时|联网|重新核验|重新查', payload.query))
        explicit = bool(payload.sources or re.search(ALL_PLATFORM_TERMS, question, re.I) or has_official_link(question))
        plan = topic.plan(topic_path, owner, question, platforms, fresh, scoped, source_stores, explicit=explicit,
                          include_source=discovery_filter(owner) if payload.exclude_saved else None)
        official_invitations.prepare(owner, [hit.source for hit in plan.cached if not hit.user_supplied_text])
        invitations.prepare(owner, [hit.source for hit in plan.cached if not hit.user_supplied_text])
        return plan

    in_flight = {}

    async def run_topic_source(payload, owner):
        started = time.monotonic()
        handler = recoverable_xhs_search if collection_enabled and payload.sources == ['xiaohongshu'] else None
        result = await execute_search(payload, owner, handler or xhs_search, authoritative=True)
        recoveries = [block.xhs_recovery_task_id for block in result.blocks if block.xhs_recovery_task_id]
        if recoveries:
            await asyncio.to_thread(topic.store_recoveries, topic_path, owner, payload, recoveries)
        if not payload.exclude_saved and payload.discovery_id is None and payload.candidate_indices is None:
            await asyncio.to_thread(topic.record, topic_path, owner, normalize(payload.query), payload.sources[0],
                                    result, time.monotonic()-started)
        return result

    @router.post('/topic-source', response_model=SearchResponse)
    async def topic_source(payload: InformationQuery, owner: str = Depends(owner_dependency)):
        if not payload.sources or len(payload.sources) != 1:
            raise HTTPException(422, detail={'code': 'INFORMATION_SEARCH_SOURCE_CONFLICT'})
        if payload.discovery_id is not None:
            return await run_topic_source(payload, owner)
        key = asyncio.get_running_loop(), owner, payload.model_dump_json()
        task = in_flight.get(key)
        if task is None:
            task = asyncio.create_task(run_topic_source(payload, owner))
            in_flight[key] = task
            def finished(done):
                in_flight.pop(key, None)
                if not done.cancelled():
                    done.exception()
            task.add_done_callback(finished)
        return await asyncio.shield(task)

    from .experience import create_experience_router

    router.include_router(create_experience_router(
        Path(message_path).with_name('experience-discovery.sqlite3'), owner_dependency,
        source_stores[2] if source_stores else None, xhs_search, zhihu_searcher,
    ))

    @router.post('/topic-recover', response_model=SearchResponse)
    async def topic_recover(payload: TopicRecoveryQuery, owner: str = Depends(owner_dependency)):
        from .xhs_queue import evidence_records

        query = InformationQuery.model_validate(payload.model_dump(exclude={'recovery_task_id'}))
        if query.sources != ['xiaohongshu'] or not source_stores or not await asyncio.to_thread(
            topic.recovery_matches, topic_path, owner, query, payload.recovery_task_id,
        ):
            raise HTTPException(404, detail={'code': 'INFORMATION_SEARCH_RECOVERY_NOT_FOUND'})
        task = await asyncio.to_thread(source_stores[0].get, payload.recovery_task_id, owner)
        if task is None:
            raise HTTPException(404, detail={'code': 'INFORMATION_SEARCH_RECOVERY_NOT_FOUND'})
        if task.status not in ('succeeded', 'partial') or task.error:
            raise HTTPException(409, detail={'code': 'INFORMATION_SEARCH_RECOVERY_NOT_READY'})

        async def recovered_xhs(identity, term):
            return evidence_records(task) if identity == owner and task.request.keywords == [term] else []

        return await execute_search(query, owner, recovered_xhs, authoritative=True)

    from .experience_sessions import install as install_experience_sessions
    def experience_preferences(owner):
        from .experience import database, preferences_for
        with database(Path(message_path).with_name('experience-discovery.sqlite3')) as db:
            return preferences_for(db, owner).model_dump()
    async def experience_execute(payload, owner, *, authoritative=False, xhs_handler=None):
        return await execute_search(payload, owner, xhs_handler or recoverable_xhs_search or xhs_search, authoritative=authoritative)
    def personal_feedback(owner):
        from .wechat_preferences import PersonalStore, read_profile
        return read_profile(PersonalStore(follow_store.path),owner)
    install_experience_sessions(router, Path(message_path).with_name('experience-rounds.sqlite3'), owner_dependency, experience_execute, topic_plan, experience_preferences, source_stores[0] if source_stores else None, source_stores[2] if source_stores else None, feedback_reader=personal_feedback,
                                notice_store=source_stores[1] if source_stores else None, zhihu_searcher=zhihu_searcher)

    return router
