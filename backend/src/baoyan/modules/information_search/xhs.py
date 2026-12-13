"""Small, read-only Xiaohongshu evidence adapter for information search."""

import asyncio
import re

from baoyan.modules.xiaohongshu.connector import ConnectorError
from baoyan.modules.xiaohongshu.sessions import owner_client
from baoyan.modules.xiaohongshu.connector.client import isolated_demo_owner
from baoyan.modules.xiaohongshu.sessions import personal_sessions
from baoyan.modules.xiaohongshu.note_url import canonical_note_url
from baoyan.web_sources import WebError

from .official import WORKFLOW_READ_ALL

MAX_CANDIDATES = 8
# This is the current adapter candidate batch, not a three-article reading quota.
# All ranked candidates in the batch are eligible within the shared deadline.
MAX_READS = MAX_CANDIDATES
DEADLINE_SECONDS = 40
NOTE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
YEAR = re.compile(r'(?<![0-9])20[0-9]{2}(?![0-9])')
STOP_CODES = {
    'VERIFICATION_REQUIRED', 'LOGIN_REQUIRED', 'UPSTREAM_RATE_LIMITED',
    'UPSTREAM_TIMEOUT', 'UPSTREAM_FAILURE', 'CONNECTION_FAILED',
}
TOPIC_WORDS = (
    ('评价', '组会', '指导', '带学生', '课题组', '导师风评'),
    ('招生', '招收', '招募', '名额', '推免', '夏令营', '报名'),
    ('面经', '面试', '笔试', '复试'),
    ('申请背景', 'bg', '绩点', '排名'),
)


class XhsSearchUnavailable(WebError):
    def __init__(self, code: str, records: list[dict]):
        super().__init__(code)
        self.status = 'verification_required' if code == 'VERIFICATION_REQUIRED' else 'unavailable'
        self.records = records.copy()
        self.recovery_task_id = None


def _result_data(response: dict, records: list[dict]) -> dict:
    if not response.get('ok'):
        raise XhsSearchUnavailable(response.get('error', {}).get('code', 'UPSTREAM_ERROR'), records)
    data = response.get('data')
    if not isinstance(data, dict):
        raise XhsSearchUnavailable('INVALID_UPSTREAM_RESPONSE', records)
    return data


def _evidence_text(text: str, terms: tuple[str, ...]) -> str:
    flattened = ' '.join(text.split())
    offsets = [position for term in terms if (position := flattened.casefold().find(term)) >= 0]
    start = max(0, min(offsets, default=0) - 55)
    return flattened[start:start + 260]


def query_terms(query: str):
    query_text = query.casefold()
    keywords = tuple(dict.fromkeys(query_text.split()))
    topics = tuple(word for group in TOPIC_WORDS if any(cue in query_text for cue in group) for word in group)
    return keywords, topics, set(YEAR.findall(query))


def _search_candidate(note, schools, topics, years):
    note_id = note['note_id']
    url = canonical_note_url(note_id, note.get('source_url'))
    if not re.fullmatch(r'[0-9a-fA-F]{24}', note_id) or url is None:
        return None
    title = note.get('title')
    title = title.strip() if isinstance(title, str) else ''
    if (schools and not any(school in title.casefold() for school in schools)
            or years and years.isdisjoint(YEAR.findall(title))
            or title and topics and not any(term in title.casefold() for term in topics)):
        return None
    return {
        'platform': 'xiaohongshu', 'title': title, 'url': url,
        'excerpt': '', 'read_status': 'excerpt_only',
    }


async def search_xhs(owner: str, query: str, *, connector_factory=None) -> list[dict]:
    # The authenticated owner is resolved by the caller; do not send it upstream.
    bound_owner = None if personal_sessions() else isolated_demo_owner()
    if bound_owner is not None and (not bound_owner or owner != bound_owner):
        raise XhsSearchUnavailable('XHS_PERSONAL_SESSION_REQUIRED', [])
    query = ' '.join(query.split())
    if not owner or not 1 <= len(query) <= 96:
        raise XhsSearchUnavailable('SEARCH_QUERY_INVALID', [])
    keywords, topics, years = query_terms(query)
    schools = tuple(word for word in keywords if len(word) > 2 and word.endswith('大学'))
    search_args = {'keyword': query, 'limit': MAX_CANDIDATES}
    if any(cue in query for cue in ('最新', '最近', '近期', '新发布')):
        search_args['sort_by'] = 'latest'
    records: list[dict] = []
    unread_notes = iter(())
    try:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with (connector_factory() if connector_factory else owner_client(owner)) as connector:
                login = _result_data(await connector.call_tool('xhs_check_login', {}), records)
                if login.get('status') == 'not_logged_in':
                    raise XhsSearchUnavailable('LOGIN_REQUIRED', records)
                found = _result_data(await connector.call_tool('xhs_search', search_args), records)
                notes = found.get('notes')
                if not isinstance(notes, list):
                    raise XhsSearchUnavailable('INVALID_UPSTREAM_RESPONSE', records)
                candidates = {}
                for note in notes[:MAX_CANDIDATES]:
                    if not isinstance(note, dict):
                        continue
                    note_id = note.get('note_id', '')
                    if isinstance(note_id, str) and NOTE_ID.fullmatch(note_id) and (
                        note.get('note_ref') or _search_candidate(note, schools, topics, years)
                    ):
                        candidates.setdefault(note_id, note)
                ranked = sorted(candidates.values(), key=lambda note: sum(
                    term in (note.get('title') or '').casefold() for term in keywords + topics
                ), reverse=True)
                last_error = None
                unread_notes = iter(ranked)
                for note in unread_notes:
                    candidate = _search_candidate(note, schools, topics, years)
                    if candidate:
                        records.append(candidate)
                    if not note.get('note_ref'):
                        continue
                    try:
                        detail = _result_data(await connector.call_tool(
                            'xhs_read_note', {'note_ref': note['note_ref']},
                        ), records)
                    except XhsSearchUnavailable as error:
                        if error.code in STOP_CODES:
                            raise
                        last_error = error
                        continue
                    text = detail.get('text')
                    url = detail.get('source_url')
                    note_id = note['note_id']
                    opened = canonical_note_url(note_id, url if isinstance(url, str) else None)
                    if detail.get('note_id') != note_id or opened is None:
                        if candidate:
                            records.pop()
                        last_error = XhsSearchUnavailable('NOTE_ID_MISMATCH', records)
                        continue
                    if 'xsec_token=' not in opened:
                        card_url = canonical_note_url(note_id, note.get('source_url'))
                        opened = card_url or opened
                    if not isinstance(text, str) or not text.strip():
                        continue
                    if candidate:
                        records.pop()
                    normalized_text = text.casefold()
                    if schools and not any(school in normalized_text for school in schools):
                        continue
                    if years and years.isdisjoint(YEAR.findall(text)):
                        continue
                    if topics and not any(term in normalized_text for term in topics):
                        continue
                    records.append({
                        'platform': 'xiaohongshu', 'title': detail.get('title') or note.get('title') or '小红书笔记',
                        'url': opened, 'excerpt': _evidence_text(text, tuple(sorted(years)) or topics or keywords),
                        'match_text': text[:12_000], 'read_status': 'readable',
                        'read_text': text if WORKFLOW_READ_ALL.get() else '',
                        'text_truncated': detail.get('text_truncated') is True or (not WORKFLOW_READ_ALL.get() and len(text)>12_000),
                    })
                if last_error and not any(row['read_status'] == 'readable' for row in records):
                    raise XhsSearchUnavailable(last_error.code, records)
                if notes and not candidates:
                    raise XhsSearchUnavailable('NO_READABLE_EVIDENCE', records)
    except TimeoutError as error:
        # The search already returned these links even if a preceding detail request stalled.
        for note in unread_notes:
            candidate = _search_candidate(note, schools, topics, years)
            if candidate:
                records.append(candidate)
        raise XhsSearchUnavailable('UPSTREAM_TIMEOUT', records) from error
    except ConnectorError as error:
        raise XhsSearchUnavailable(error.code, records) from error
    return records
