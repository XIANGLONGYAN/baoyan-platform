"""Bounded recovery of an already observed, undelivered title on the next VSB page."""
import asyncio
from datetime import date, datetime, timedelta
import hashlib

from baoyan.web_sources import WebError
from . import follow_next, title_alerts
from .following import SHANGHAI


def _day(instant):
    return datetime.fromisoformat(instant).astimezone(SHANGHAI).date()


def _mark(row):
    from .service import compact
    return [row[1].isoformat(), hashlib.sha256(compact(row[0]).encode()).hexdigest()]


def observe(page, item, row):
    # A date alone cannot prove the publication hour on the first day.
    # Only a date strictly later than the original watermark is eligible.
    if (item.get('since') and _day(item['since']) < row[1] and follow_next._second(page)
            and not page.get('text_truncated') and not page['_discovery'].get('warnings')):
        item.setdefault('first_row', _mark(row))


def _due(state, follow, index, page, instant):
    active = {link['url'] for link in page['_discovery']['links']}
    for column in follow['listings'].values():
        active.update(column['baseline'])
        active.update(column['known'])
    active.update(state['processed'])
    for item in index['waiting']:
        if (item.get('first_row') and item.get('new_listing') and item['url'] not in active
                and item.get('archive_tries', 0) < 3
                and all(not item.get(key) or datetime.fromisoformat(item[key]) <= instant
                        for key in ('retry_at', 'archive_after'))):
            yield item


def _allowed(store, job):
    from .following import read
    from .service import check_follow_owner
    check_follow_owner(job)
    saved = read(store, job['_owner'])
    return (saved['running'] and saved['enabled'] and saved['periodic'] and saved.get('official_only')
            and any(t['id'] == job['_follow']['target_id'] and t['last_job_id'] == job['id']
                    for t in saved['targets']))


async def additional(job, store, persist):
    """One verified page and at most two known URLs, after all first-page work."""
    from .service import compact
    follow, state = job['_follow'], job['_state']
    room = job['request']['criteria']['max_pages'] - job['usage']['fetch_requests']
    if (not follow.get('official_only') or not follow.get('since') or follow.get('overflow')
            or state['pending'] or job['warnings'] or room < 2):
        return []
    instant = datetime.fromisoformat(follow['cutoff'])
    for parent in state.get('sections', {}):
        page, index = state['sources'][parent], follow['listings'][parent]
        pivot = follow_next._second(page)
        if (not pivot or not index.get('registered') or page.get('text_truncated')
                or page['_discovery'].get('warnings')):
            continue
        pending = list(_due(state, follow, index, page, instant))
        if not pending or not _allowed(store, job):
            continue
        chosen = pending[:min(2, room-1)]
        for item in chosen:
            item['archive_tries'] = item.get('archive_tries', 0) + 1
            item['archive_after'] = (instant + timedelta(hours=6)).isoformat()
        job['usage']['fetch_requests'] += 1
        persist('reading')
        try:
            other = await asyncio.wait_for(asyncio.to_thread(follow_next._read, pivot), timeout=4)
        except (TimeoutError, WebError, ValueError, RecursionError) as error:
            job['warnings'].append(error.code if isinstance(error, WebError) else 'OFFICIAL_CONNECTION_FAILED')
            return []
        if not _allowed(store, job):
            return []
        meta = other['_discovery']
        if (other['url'] != pivot or meta.get('first_page') != parent or meta.get('kind') != 'section'
                or meta.get('warnings') or other.get('text_truncated') or other['title'] != page['title']
                or compact(follow['school'] + follow['department']) not in meta.get('identity_text', '')):
            job['warnings'].append('SECTION_IDENTITY_UNVERIFIED')
            return []
        view = dict(other, _discovery=dict(meta, first_page=None))
        selected = []
        for item in chosen:
            url = item['url']
            row = title_alerts.listing_row(view, url, follow, mirrored=True)
            if (row and _day(item['since']) < row[1] <= _day(follow['cutoff']) and item['first_row'] == _mark(row)):
                state.setdefault('second_rows', {})[url] = [parent, row[0], row[1].isoformat()]
                selected.append((parent, url, row[0]))
        if len(selected) < len(chosen):
            job['warnings'].append('FOLLOW_CHECK_INCOMPLETE')
        return selected
    return []


def confirmed_row(state, follow, parent, url, stamp):
    """The second list, first observation and current dated detail must agree."""
    entry = state.get('second_rows', {}).get(url)
    if not entry:
        return title_alerts.listing_row(state['sources'][parent], url, follow, mirrored=bool(stamp))
    if not stamp or entry[0] != parent or not follow.get('official_only'):
        return
    index = follow['listings'][parent]
    row = entry[1], date.fromisoformat(entry[2])
    if any(item['url'] == url and item.get('new_listing') and item.get('first_row') == _mark(row)
           for item in index['waiting']):
        return row
