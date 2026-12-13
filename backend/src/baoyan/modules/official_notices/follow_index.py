"""Prioritize newly listed official notices across bounded scheduled checks."""
from datetime import datetime, timedelta
import re
from urllib.parse import urlsplit


def school_scope(url, domains):
    """An edu.cn registration, never edu.cn itself, may span college subdomains."""
    from baoyan.web_sources import official_url
    if not official_url(url, domains):
        return None
    host = urlsplit(url).hostname
    if host in domains:
        return None
    if host.endswith('.edu.cn'):
        labels = host.split('.')
        return '.'.join(labels[-3:]) if all(labels) else None
    return host


def other_column(state, page, unit):
    """Keep one same-college hit from a second VSB column, e.g. admissions."""
    if '通知公告' not in page['title']:
        return None
    host = urlsplit(page['url']).hostname

    def column(url):
        parsed = urlsplit(url)
        if parsed.hostname == host and (match := re.search(r'/info/(\d+)/\d+\.html?$', parsed.path)):
            return match[1]
        return None

    seen = {column(link['url']) for link in page['_discovery']['links'] if link['role'] == 'detail'}
    if not seen - {None}:
        return None
    for ref in state['pending'][1:]:
        hit = state['refs'][ref]
        title = re.sub(r'\s+', '', hit['title'])
        if (not hit.get('role') and unit in title and re.search('研究生|推免|硕士|博士', title)
                and column(hit['url']) not in seen | {None}):
            return hit
    return None


def balance_listings(state, seeds):
    """Reserve a turn for each monitored column, within the existing page cap."""
    pending, known = state['pending'], state.get('sections', {})
    if not known or len(pending) < 2:
        return
    queue, counts = [], {}
    for ref in pending[1:]:
        link = state['refs'][ref]
        parent = link.get('from_url')
        if link['url'] in seeds or link.get('role') in ('related_listing', 'related_hit'):
            priority = 0
        elif parent in known and link.get('role') == 'detail':
            priority = counts[parent] = counts.get(parent, 0) + 1
        elif parent in known and link.get('role') == 'pagination':
            priority = 1000
        else:
            # Once the current column is confirmed, stop consuming unrelated
            # search hits and site-wide navigation as admission articles.
            continue
        queue.append((priority, ref))
    pending[1:] = [ref for _, ref in sorted(queue, key=lambda item: item[0])]


def previous_lists(job):
    """Only pass verified section metadata to the next job for the same target."""
    state = job['_state']
    indexes = job.get('_follow', {}).get('listings', {})
    manual = not job['_follow'].get('background')
    done = set(state.get('processed', ()))
    if job['_follow'].get('official_only') and (job.get('cancel_requested')
            or job.get('status') not in ('succeeded', 'partial')):
        # The title was checked, but a cancelled or interrupted run cannot
        # deliver it. Recheck the link in the next authorized run instead.
        done.difference_update(state.get('verified_titles', ()))
    failed = {s['url'] for s in job['trace'] if s['step'] in ('read_failed', 'extraction_failed')}
    deferred = set(state.get('unconfirmed_details', ()))
    failed.update(state.get('incomplete_attachments', ()))
    # A quota stop can interrupt extraction of an existing, revised URL.
    # Like older jobs, it may not carry an extraction_failed trace.
    quota = job.get('error') == 'MODEL_QUOTA'
    interrupted = not manual and job['_follow'].get('since') and job.get('status') == 'failed'
    if (not indexes or quota) and interrupted and state.get('pending'):
        current = state.get('refs', {}).get(state['pending'][0], {})
        if (current.get('role') == 'detail' and current.get('from_url') in state.get('sections', {})
                and current.get('url') in state.get('sources', {}) and current['url'] not in done):
            failed.add(current['url'])
    cutoff = job['_follow']['cutoff']
    for url in state.get('sections', {}):
        if url not in indexes:
            # Jobs created before listing tracking still contain the verified index.
            page = state.get('sources', {}).get(url, {})
            rows = page.get('_discovery', {}).get('links', ())
            links = [row['url'] for row in rows if row['role'] == 'detail']
            if not links or len(indexes) >= 8:
                continue
            # A legacy job can have a successful prior watermark and a failed
            # detail. Keep the retry below eligible for delivery after upgrade.
            pending = []
            if quota and interrupted:
                # A pre-index worker recorded the rest of this verified section
                # only in pending. Recheck under the usual scope and page limits.
                tail = {link['url'] for ref in state.get('pending', ())[1:]
                        if (link := state.get('refs', {}).get(ref, {})).get('role') == 'detail'
                        and link.get('from_url') == url and link['url'] not in done}
                pending = [dict(url=key, attempts=0, since=job['_follow']['since'], legacy_pending=True)
                           for key in links if key in tail][:250]
            excluded = failed | {item['url'] for item in pending}
            baseline = [key for key in links if key not in excluded] if job['_follow'].get('since') else links
            indexes[url] = dict(known=links, baseline=baseline, waiting=pending)
        elif manual:
            # A manual read neither drains nor replaces the scheduled backlog.
            continue
        index = indexes[url]
        pending = []
        if not job['_follow'].get('since'):
            # A failed baseline detail has never supplied a readable record.
            for key in index['baseline']:
                if key in failed:
                    pending.append(dict(url=key, since=job['_follow']['cutoff'], attempts=1))
            index['baseline'] = [key for key in index['baseline'] if key not in failed]
        queue = {item['url']: item for item in index['waiting']}
        # A previously complete article can lose a PDF temporarily. An error
        # during routine refresh also needs a retry if it leaves the first page.
        if job['_follow'].get('since'):
            for key in index['known']:
                # Reused baseline URLs require a new dated listing each time.
                # They must never be retried as ordinary off-list articles.
                if key in failed and key not in state.get('reissue_candidates', {}):
                    queue.setdefault(key, dict(url=key, since=job['_follow']['since'], attempts=0))
        for key, item in queue.items():
            if key not in done:
                pending.append(item)
            elif key in failed or key in deferred:
                # Keep the original publication watermark. A moving list must
                # not lose a slow detail just because newer rows pushed it off.
                # Retry only in normal scheduled checks, never in overflow.
                first = item.get('retry_from', cutoff)
                age = datetime.fromisoformat(cutoff) - datetime.fromisoformat(first)
                if (item['attempts'] < 2 or age < timedelta(days=7)
                        or (key in failed and key in index['known'])):
                    # A user can schedule checks every ten minutes. Keep the
                    # first retry prompt, then back off within that schedule.
                    attempts = item['attempts'] + 1
                    hours = (0, 1, 3, 6, 12, 24)[min(attempts - 1, 5)]
                    after = datetime.fromisoformat(cutoff) + timedelta(hours=hours)
                    pending.append(dict(item, attempts=attempts, retry_from=first, retry_at=after.isoformat()))
        # Once a detail is readable, a later redirect is a new failure.
        for key in done - failed - deferred:
            index.get('historic', {}).pop(key, None)
        index['waiting'] = pending
        # Remember only details actually read on this verified listing. A
        # previously archived notice can move below the per-check page limit.
        known = set(index['known'])
        read = known.intersection(done, state.get('confirmed_details', ())) - failed - deferred
        index['review'] = ([key for key in index.get('review', ()) if key in known and key not in done]
                           + [key for key in index['known'] if key in read])
    return indexes


def prioritize(job, url, links):
    """Called only after the same college and section have been verified again."""
    follow = job['_follow']
    indexes = follow.setdefault('listings', {})
    from .service import DOMAINS
    host = school_scope(job['_state']['sources'][url]['url'], DOMAINS)
    if not host:
        return []
    current = {item['url']: item for item in links if item['role'] == 'detail'
               and school_scope(item['url'], DOMAINS) == host}
    links = [item for item in links if school_scope(item['url'], DOMAINS) == host]
    if url not in indexes and len(indexes) >= 8:
        job['warnings'].append('DISCOVERY_LINKS_TRUNCATED')
        return links
    previous = indexes.get(url)
    had_listing = previous is not None
    if not follow.get('since'):
        indexes[url] = dict(known=list(current), baseline=list(current), waiting=[])
        if previous is not None:
            # Failed baselines may repeat across midnight. Never reclassify
            # yesterday's new or undated notices as confirmed old redirects.
            indexes[url].update(repeat_baseline=True, historic=previous.get('historic', {}))
        return links
    if previous is None:
        previous = indexes[url] = dict(known=[], baseline=[], waiting=[])
    # Never fetch a retired hostname on the strength of a different index.
    if follow.get('overflow'):
        return [current.get(item['url'], dict(url=item['url'], role='detail', label=''))
                for item in previous['waiting'] if not item['attempts']
                and school_scope(item['url'], DOMAINS) == host]
    known = set(previous['known']) | set(previous['baseline'])
    waiting = {item['url']: item for item in previous['waiting']}
    for key in current:
        if key not in known:
            waiting.setdefault(key, dict(url=key, since=follow['since'], attempts=0, new_listing=had_listing))
    if len(waiting) > 250:
        job['warnings'].append('DISCOVERY_LINKS_TRUNCATED')
    # Keep the original ordering and watermark of overflow items, even after
    # the notice moves off the first page. Failed URLs get bounded priority.
    queue = list(waiting.values())
    if len(queue) > 250 and follow.get('official_only'):
        # A displaced, still-unconfirmed link cannot take the last slot
        # from an article visible on the current verified first page.
        queue.sort(key=lambda item: item['url'] not in current)
    queue = queue[:250]
    instant = datetime.fromisoformat(follow['cutoff'])
    cooling = {item['url'] for item in queue if item.get('retry_at')
               and datetime.fromisoformat(item['retry_at']) > instant}
    retry = sorted((item for item in queue if item['attempts'] and item['url'] not in cooling),
                   key=lambda item: item['attempts'])
    ready = [item for item in queue if not item['attempts']]
    previous.update(known=list(current), waiting=queue)
    priority = {}
    for item in retry[:2] + ready + retry[2:]:
        key = item['url']
        if school_scope(key, DOMAINS) == host:
            priority[key] = current.get(key, dict(url=key, role='detail', label=''))
    # Rotate one previously read detail after new arrivals and retries. Only
    # a link still visible in the current same-school section is eligible.
    for key in previous.get('review', ()):
        if key in current and key not in waiting:
            priority[key] = current[key]
            break
    return list(priority.values()) + [item for item in links
                                      if item['url'] not in priority and item['url'] not in cooling]


def publication_start(context, record, since):
    """Do not send a historic row simply because it moved up the same index."""
    if record['revision'] != 1:
        return since
    url = record['source']['url']
    url = context.get('original_urls', {}).get(url, url)
    # Only the current run can authorize a verified, newly dated baseline URL.
    reissued = context.get('reissued', {}).get(url)
    if reissued and reissued == record['data'].get('published_on'):
        if context.get('resumed_reissues', {}).get(url) == reissued:
            from .following import SHANGHAI
            return datetime.fromisoformat(reissued).replace(tzinfo=SHANGHAI)
        return since
    # A second column may pin a baseline article or mirror a pending one
    # with a later date. Neither decision depends on the order of the columns.
    starts = []
    for index in context.get('listings', {}).values():
        if url in index['baseline'] or (url in index.get('historic', {}) and not record['data'].get('published_on')):
            return None
        for item in index['waiting']:
            if item['url'] == url:
                start = datetime.fromisoformat(item['since'])
                if item.get('legacy_pending'):
                    # A queued but unseen legacy link has no proof of novelty
                    # without an explicit date after the last successful day.
                    from .following import SHANGHAI
                    published = record['data'].get('published_on')
                    if not published or published <= start.astimezone(SHANGHAI).date().isoformat():
                        return None
                starts.append(start)
    return min(starts, default=since)


def needs_second_batch(job):
    """Only overflow of verified new links can request one bounded follow-up."""
    context = job['_follow']
    if (not context.get('background') or context.get('overflow') or not context.get('since')
            or job.get('error') or job.get('cancel_requested') or job['status'] != 'succeeded'
            or 'PAGE_BUDGET_LIMITED_COVERAGE' not in job['warnings']):
        return False
    refuse = {'OFFICIAL_ACCESS_RESTRICTED', 'OFFICIAL_ADDRESS_BLOCKED',
              'OFFICIAL_REDIRECT_BLOCKED', 'SECTION_IDENTITY_UNVERIFIED'}
    if refuse.intersection(job['warnings']):
        return False
    state = job['_state']
    done = set(state.get('processed', ()))
    for url in state.get('sections', {}):
        queue = context.get('listings', {}).get(url, {}).get('waiting', ())
        if any(not item['attempts'] and item['url'] not in done for item in queue):
            return True
    return False
