"""Opt-in delivery of verified directory titles without model or search access."""
import asyncio
import sqlite3
from urllib.parse import urlsplit

from baoyan.web_sources import WebError


def available(target):
    from .service import registered_watch
    if target.get('source_url'):
        return ()
    return registered_watch(dict(school=target['school'], department=target['department'], background=True), ())


def check_owner(owner):
    from baoyan.accounts import can_run_background_job
    try:
        if not can_run_background_job(owner):
            raise WebError('FOLLOW_OWNER_INACTIVE')
    except sqlite3.Error:
        raise WebError('FOLLOW_ACCOUNT_STATUS_UNAVAILABLE') from None


def begin(follow):
    columns = available(follow)
    if not columns:
        raise WebError('FOLLOW_OFFICIAL_ONLY_UNAVAILABLE')
    indexes = follow.get('listings', {})
    # Never replay another mode's cached links or manual seeds. A new
    # directory must first establish its own historical baseline.
    retained = {key: indexes[key] for key in columns if indexes.get(key, {}).get('registered')}
    follow['listings'] = retained
    if not retained:
        follow['since'] = None
        follow.pop('overflow', None)
    # Check existing columns first. A newly added mirror cannot swallow
    # their fresh links or queued retries as its own historical baseline.
    return tuple(sorted(columns, key=lambda url: url not in retained))


def baseline_added_column(page, context, links):
    from .title_alerts import registered_mark
    indexes = context['listings']
    if not context.get('since') or page['url'] in indexes:
        return
    queued = {item['url'] for index in indexes.values() for item in index['waiting']
              if item.get('new_listing')}
    known = list(dict.fromkeys(link['url'] for link in links))
    baseline = [url for url in known if url not in queued]
    marks = {key: mark for key in baseline[:120] if (mark := registered_mark(page, key, context))}
    indexes[page['url']] = dict(registered=True, baseline=baseline, registered_marks=marks,
                                 known=known, waiting=[])


def candidates(page, context, links):
    from .service import _without_contacts
    from .title_alerts import listing_row
    from datetime import datetime
    from .following import SHANGHAI
    index = context['listings'][page['url']]
    waiting = {item['url']: item for item in index['waiting'] if item.get('new_listing')}
    visible = {item['url'] for item in page['_discovery']['links'] if item['role'] == 'detail'}
    today = datetime.fromisoformat(context['cutoff']).astimezone(SHANGHAI).date()
    skipped, future, eligible = set(), set(), []
    for link in links:
        key = link['url']
        if key not in waiting or key not in visible:
            continue
        row = listing_row(page, key, context, mirrored=True)
        if not row or _without_contacts(row[0]) != row[0]:
            skipped.add(key)
        elif row[1] > today:
            future.add(key)
        else:
            from .official_retry import observe
            observe(page, waiting[key], row)
            eligible.append(link)
    # Excluded rows must not occupy the retry budget indefinitely. A
    # pre-announced link must still qualify on its actual publication day.
    skipped.update(future)
    index['waiting'] = [item for item in index['waiting'] if item['url'] not in skipped]
    index['known'] = [key for key in index['known'] if key not in future]
    return eligible


def partial_baseline(job, columns):
    """Only an isolated column transport failure can seed a partial baseline."""
    follow, state = job['_follow'], job['_state']
    transient = {'OFFICIAL_CONNECTION_FAILED', 'OFFICIAL_HTTP_ERROR'}
    if (follow.get('since') or state['pending'] or not job['warnings']
            or not set(job['warnings']) <= transient):
        return False
    checked = set(state.get('sections', ()))
    failed = {step['url'] for step in job['trace']
              if step['step'] == 'read_failed' and step['error'] in transient}
    indexes = follow.get('listings', {})
    return (bool(checked) and bool(failed) and checked.isdisjoint(failed)
            and checked | failed == set(columns) == set(state['processed'])
            and checked == set(indexes) == set(state['sources'])
            and all(index.get('registered') and index['baseline'] and not index['waiting']
                    for index in indexes.values()))


def waiting_for_retry(job):
    """A healthy directory does not finish a deferred, still-visible detail."""
    follow, state = job['_follow'], job['_state']
    processed = set(state['processed'])
    for section in state.get('sections', {}):
        index = follow.get('listings', {}).get(section, {})
        visible = set(index.get('known', ()))
        if any(item['attempts'] and item['url'] in visible and item['url'] not in processed
               for item in index.get('waiting', ())):
            return True
    return False


def confirmed(state, context, source, parent, url):
    from .official_retry import confirmed_row
    from .title_alerts import _confirmed_detail
    stamp = source.get('_discovery', {}).get('publication_text')
    row = confirmed_row(state, context, parent, url, stamp)
    if source.get('_discovery', {}).get('kind') in ('attachment_header', 'article_header'):
        from .official_header import matches
        return matches(context, source, url, row)
    return row and _confirmed_detail(source, url, *row, context['school'] + context['department'])


class Direct:
    """No redirects, rendered browsing, attachments, or fallback transport."""
    async def read(self, url):
        from . import reader

        def reject(_):
            raise WebError('OFFICIAL_REDIRECT_BLOCKED')

        def fetch():
            domains = (urlsplit(url).hostname,)
            if reader.pdf_target(url):
                reject(url)
            downloaded = reader.download(url, domains, check_redirect=reject)
            mime = downloaded[1].lower()
            if (downloaded[0] != url or mime.partition(';')[0].strip() != 'text/html'
                    or 'pdf' in mime or downloaded[2].lstrip().startswith(b'%PDF')):
                raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')
            from . import official_header
            header = official_header.read(url, downloaded[2])
            if header:
                return header
            source = reader.direct_read(url, domains, attachments=False, downloaded=downloaded)
            from .official_article import read
            return read(source, downloaded[2]) or source

        try:
            return await asyncio.wait_for(asyncio.to_thread(fetch), timeout=45)
        except TimeoutError:
            raise WebError('OFFICIAL_CONNECTION_FAILED') from None
