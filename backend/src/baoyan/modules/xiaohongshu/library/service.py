"""Resolve existing, authenticated sources without network or model requests."""
import json
import sqlite3

from .schemas import Capture, SourceHit, SourcePage
from .store import freeze


class SourceError(ValueError):
    pass


def capture_source(owner, payload, tasks, notices):
    if payload.kind == 'xhs':
        task = tasks.get(payload.task_id, owner)
        source = next((s for s in task.result.sources if s.note_id == payload.note_id), None) if task else None
        if source is None:
            raise SourceError('LIBRARY_SOURCE_NOT_FOUND')
        if not source.detail_read or not source.text or not source.text.strip():
            raise SourceError('LIBRARY_SOURCE_UNREAD')
        return freeze(dict(kind='xhs', key='xhs:'+source.note_id,
                           title=source.title or '未命名笔记', url=source.source_url,
                           origin_path='/research/'+task.id, fetched_at=source.fetched_at,
                           text=source.text, text_truncated=source.text_truncated,
                           source_revision=None, queries=source.queries, image_count=len(source.image_urls),
                           warnings=['图片内容未纳入这份正文快照'] if source.image_urls else []))
    record = notices.notice(owner, payload.notice_id, payload.source_revision)
    if record is None:
        raise SourceError('LIBRARY_SOURCE_NOT_FOUND')
    source = record['source']
    if not source['text'].strip():
        raise SourceError('LIBRARY_SOURCE_UNREAD')
    return freeze(dict(kind='notice', key=f"notice:{record['id']}:v{record['revision']}",
                       title=record['data']['title'], url=source['url'], origin_path='/notices?notice='+record['id'],
                       fetched_at=source['fetched_at'], text=source['text'], text_truncated=source['text_truncated'],
                       source_revision=record['revision'], queries=[], image_count=0,
                       warnings=list(record['warnings'])))


def source_search(owner, tasks, notices, library, *, query='', kind=None, offset=0, limit=20):
    """Search stored text. Each hit names the exact task/notice revision to freeze.

    No writes to legacy databases, no provider requests. SQL filters all the
    owner's task history, not just the most recent UI history page.
    """
    terms = query.casefold().split()[:12]
    hits = []
    if kind in (None, 'xhs'):
        where = [
            "t.owner_id=?",
            "t.id NOT IN (SELECT task_id FROM research_evidence_tasks)",
            "json_extract(s.value,'$.detail_read')=1",
            "length(trim(json_extract(s.value,'$.text')))>0",
        ]
        values = [owner]
        for term in terms:
            where.append("instr(lower(coalesce(json_extract(s.value,'$.title'),'') || char(10) || coalesce(json_extract(s.value,'$.text'),'')),?)>0")
            values.append(term)
        sql = '''WITH matching AS (
            SELECT t.id, t.created_at, s.value AS source,
            row_number() OVER(PARTITION BY json_extract(s.value,'$.note_id') ORDER BY t.created_at DESC,t.id DESC) AS position
            FROM research_tasks t,json_each(t.result_json,'$.sources') s WHERE '''+' AND '.join(where)+''')
            SELECT id,json_extract(source,'$.note_id'),json_extract(source,'$.title'),
            substr(json_extract(source,'$.text'),1,400),json_extract(source,'$.fetched_at')
            FROM matching WHERE position=1'''
        with sqlite3.connect(f'{tasks.path.as_uri()}?mode=ro', uri=True) as db:
            for task_id, note_id, title, excerpt, fetched in db.execute(sql, values):
                hits.append(SourceHit(capture=Capture(kind='xhs', task_id=task_id, note_id=note_id),
                                      title=title or '未命名笔记', excerpt=excerpt, fetched_at=fetched,
                                      origin_path='/research/'+task_id))
    if kind in (None, 'notice'):
        where, values = ['owner=?'], [owner]
        for term in terms:
            where.append("instr(lower(json_extract(body,'$.data.title') || char(10) || json_extract(body,'$.source.text')),?)>0")
            values.append(term)
        with sqlite3.connect(f'{notices.path.absolute().as_uri()}?mode=ro', uri=True) as db:
            for identifier, body in db.execute('SELECT id,body FROM notices WHERE '+' AND '.join(where), values):
                row = json.loads(body)
                hits.append(SourceHit(capture=Capture(kind='notice', notice_id=identifier, source_revision=row['revision']),
                                      title=row['data']['title'], excerpt=row['source']['text'][:400], fetched_at=row['source']['fetched_at'],
                                      origin_path='/notices?notice='+identifier))
    hits.sort(key=lambda h: (h.fetched_at, h.title), reverse=True)
    total = len(hits)
    hits = hits[offset:offset+limit]
    for hit in hits:
        c = hit.capture
        key = 'xhs:'+c.note_id if c.kind == 'xhs' else f'notice:{c.notice_id}:v{c.source_revision}'
        saved = library.by_key(owner, key)
        if saved and saved.active:
            hit.saved_id = saved.id
    return SourcePage(items=hits, total=total, offset=offset, limit=limit)


def owned_note_snapshot(tasks, owner, source_key):
    """Reuse a detail only when it is visible in this user's normal task history."""
    if not source_key.startswith('xhs:'):
        return None
    note_id = source_key.removeprefix('xhs:')
    with sqlite3.connect(f'{tasks.path.as_uri()}?mode=ro', uri=True) as db:
        row = db.execute("""
            SELECT t.id FROM research_tasks t, json_each(t.result_json,'$.sources') s
            WHERE t.owner_id=? AND NOT EXISTS (
                SELECT 1 FROM research_evidence_tasks e WHERE e.task_id=t.id)
                AND json_extract(s.value,'$.note_id')=? AND json_extract(s.value,'$.detail_read')=1
                AND length(trim(json_extract(s.value,'$.text')))>0
            ORDER BY t.created_at DESC,t.id DESC LIMIT 1
        """, (owner, note_id)).fetchone()
    if row:
        return capture_source(owner, Capture(kind='xhs', task_id=row[0], note_id=note_id), tasks, None)
    return None


def owned_note_search_hint(tasks, owner, note_id, *, expired=False):
    """Choose a same-owner, exact-note hint from durable user records."""
    with sqlite3.connect(f'{tasks.path.as_uri()}?mode=ro', uri=True) as db:
        row = db.execute("""
            SELECT json_extract(s.value,'$.title'),json_extract(t.request_json,'$.keywords[0]')
            FROM research_tasks t, json_each(t.result_json,'$.sources') s
            WHERE t.owner_id=? AND json_extract(s.value,'$.note_id')=?
                AND (NOT ? OR (json_extract(t.request_json,'$.mode')='collect'
                    AND json_array_length(t.request_json,'$.keywords')=1))
                AND NOT EXISTS (SELECT 1 FROM research_evidence_tasks e WHERE e.task_id=t.id)
            ORDER BY t.created_at DESC,t.id DESC LIMIT 1
        """, (owner, note_id, expired)).fetchone()
    if expired:
        return ' '.join(row[1].split())[:96] if row and isinstance(row[1], str) else ''
    if row:
        hint = row[0] if isinstance(row[0], str) and row[0].strip() else row[1]
        if isinstance(hint, str):
            return ' '.join(hint.split())[:96]
    library = tasks.path.parent / 'information-library.sqlite3'
    if library.is_file():
        with sqlite3.connect(f'{library.as_uri()}?mode=ro', uri=True) as db:
            saved = db.execute(
                "SELECT snapshot FROM information_items WHERE owner=? AND source_key=?",
                (owner, 'xhs:' + note_id),
            ).fetchone()
        if saved:
            snapshot = json.loads(saved[0])
            if '小红书平台标题，正文未读取' in snapshot.get('warnings', []):
                title = snapshot.get('title')
                if isinstance(title, str):
                    return ' '.join(title.split())[:96]
    return ''
