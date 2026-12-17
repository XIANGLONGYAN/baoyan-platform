"""Optional, metadata-only alerts for a narrow class of official listing rows."""
from datetime import date, datetime
import hashlib
import os
import re
from urllib.parse import urljoin, urlsplit

from baoyan.web_sources import WebError
from .follow_index import school_scope
from .discovery import DATED_ARTICLE


def enabled():
    return os.getenv('OFFICIAL_NOTICE_TITLE_ALERTS') == '1'


class ArticleRedirect(WebError):
    """A refusal with source provenance. Never save the redirect target."""
    def __init__(self, origin, article_key=None):
        super().__init__('OFFICIAL_REDIRECT_BLOCKED')
        self.origin = origin
        self.article_key = article_key


def check_location(origin, location):
    # Only classify a direct absolute article Location, never a login or challenge.
    if not enabled() or not location.startswith('https://mp.weixin.qq.com/s'):
        return
    from .service import DOMAINS
    if not origin.startswith('https://') or not school_scope(origin, DOMAINS):
        return
    from ..message_sources.wechat import link_key
    if len(location) > 2048 or re.search(r'[\x00-\x20\\\x7f]', location):
        return
    try:
        key = link_key(location)
    except ValueError:
        return
    raise ArticleRedirect(origin, hashlib.sha256(repr(key).encode()).hexdigest())


# The label and date must be bound to a single observed anchor. A whole
# section's context may concatenate many unrelated titles and dates.
ANCHOR = re.compile(r'\[([^\[\]]{1,320})\]\(([^\s)]+)\)([^\r\n]*)')
DATE = r'20\d{2}-\d{2}-\d{2}'


def listing_row(page, url, context, *, mirrored=False):
    from .service import DOMAINS, CUE, compact
    base = page['url']
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (not school_scope(url, DOMAINS) or parsed.scheme != 'https'
            or parsed.netloc != urlsplit(base).netloc or urlsplit(base).scheme != 'https'
            or not re.fullmatch(r'/[A-Za-z0-9_./-]+', parsed.path)
            or not (re.search(r'/(?:\d+\.html?|pagem?\.html?|article/\d+)$', parsed.path)
                    or DATED_ARTICLE.fullmatch(parsed.path))
            or parsed.query or parsed.fragment or '..' in parsed.path):
        return None
    meta = page.get('_discovery', {})
    unit = compact(context['school'] + context['department'])
    if (meta.get('kind') != 'section' or meta.get('first_page') or meta.get('no_notice_rows')
            or unit not in compact(meta.get('identity_text'))):
        return None
    details = [item for item in meta.get('links', ())
               if item['role'] == 'detail' and item['url'] == url]
    labels = [item['label'] for item in details]
    try:
        anchors = [m for m in ANCHOR.finditer(page['text']) if urljoin(base, m[2]) == url]
    except ValueError:
        return None
    if mirrored and len(anchors) == 2 and not anchors[1][3].strip():
        # Some templates repeat one desktop row as a mobile card. Both must
        # bind the same date and full title; never resolve a disagreement.
        parts = [s.strip() for s in anchors[1][1].splitlines() if s.strip()]
        if (len(parts) == 3 and parts[0].startswith(unit)
                and re.fullmatch(r'[㐀-鿿]{2,4}', parts[1]) and parts[1] in parts[0]
                and re.fullmatch(DATE, parts[2]) and compact(anchors[0][1]) == parts[2] + parts[0]):
            anchors = anchors[:1]
    if len(anchors) != 1:
        return None
    text, _, tail = anchors[0].groups()
    if [compact(text)] != labels:
        return None
    title = ' '.join(text.split()).lstrip('· ')
    cell_day = details[0].get('listed_date')
    dated = DATED_ARTICLE.fullmatch(parsed.path)
    if dated and cell_day != '-'.join(dated.groups()):
        return None
    prefix = re.match(DATE, title)
    if cell_day and re.search(DATE, title):
        return None
    if prefix and not tail.strip():
        published, title = prefix[0], title[prefix.end():].strip()
    elif not prefix and re.fullmatch(DATE, tail.strip()):
        published = tail.strip()
    elif (not prefix and tail.strip() in ('', '查看详情')
          and isinstance(cell_day, str) and re.fullmatch(DATE, cell_day)):
        published = cell_day
    else:
        return None
    if cell_day and published != cell_day:
        return None
    if (not 8 <= len(title) <= 200 or not re.search(CUE, title)
            or re.search(r'置顶|名单|成绩查询|公示|…|\.\.\.|https?://', title)):
        return None
    # A shared listing proves where a title appeared, not who wrote it.
    # Exclude explicit conflicts without treating an acronym as a verified issuer.
    school, dept = compact(context['school']), compact(context['department'])
    if (re.search(r'[\u3400-\u9fff]{2,14}大学(?!生)', title) and school not in compact(title)) or (
            re.search(re.escape(school) + r'[\u3400-\u9fff]{1,20}?(?:学院|研究院|研究所)', compact(title))
            and dept not in compact(title)):
        return None
    try:
        return title, date.fromisoformat(published)
    except ValueError:
        return None


def historical_redirect(job, parent, error):
    """A blocked article can be older than the first verified listing.

    Bind its original public title, day and destination identity to that
    exact column. Keep only a digest, never the article URL or parameters.
    """
    from .following import SHANGHAI
    context, state = job['_follow'], job['_state']
    index = context.get('listings', {}).get(parent)
    if (not enabled() or not error.article_key or not context.get('background')
            or not index or parent not in state.get('sections', {})):
        return False
    url = error.origin
    page = state['sources'][parent]
    row = listing_row(page, url, context)
    if not row:
        return False
    title, day = row
    from .service import compact, department_mentioned
    school, unit = context['school'], compact(context['department'])
    if not department_mentioned(school, unit, title):
        # An abbreviated heading alone is not evidence. Require a consistent
        # short form plus two independent entries naming the full department.
        short = re.match(r'^(?:【[^】]+】)?([\u3400-\u9fff])([\u3400-\u9fff])学院', compact(title))
        other = {link['url'] for link in page['_discovery']['links']
                 if link['role'] == 'detail' and link['url'] != url
                 and department_mentioned(school, unit, link.get('label'))}
        if (not short or len(other) < 2 or not unit.endswith('学院') or len(unit) <= 4
                or not unit.startswith(short[1]) or unit.startswith(short[1] + short[2])
                or short[2] not in unit[2:-2]):
            return False
    cutoff = datetime.fromisoformat(context['cutoff']).astimezone(SHANGHAI).date()
    if day >= cutoff:
        return False
    identity = (page['url'], context['school'], context['department'], title, day.isoformat(), error.article_key)
    digest = hashlib.sha256(repr(identity).encode()).hexdigest()
    if not context.get('since') and not index.get('repeat_baseline') and url in index['baseline']:
        index.setdefault('historic', {}).setdefault(url, digest)
    return index.get('historic', {}).get(url) == digest


def exists(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                           "AND name='notice_listing_alerts'").fetchone())


def _confirmed_detail(source, url, title, published, issuer=None):
    """No unvisited links, substituted pages, challenge pages or partial bodies."""
    from .service import compact, follow_content_error
    meta = source.get('_discovery', {})
    expected = {compact(title)}
    if meta.get('publication_conflict'):
        return False
    if meta.get('chapter_heading'):
        if not issuer or meta['chapter_heading'] != compact(title) or not meta.get('publication_text'):
            return False
        expected = {compact(title) + '-' + issuer}
    if issuer and compact(title).startswith(issuer):
        expected.update(compact(title) + separator + issuer for separator in ('|', '-'))
    if (source.get('url') != url or source.get('text_truncated', True) or not source.get('text')
            or compact(source.get('title')) not in expected
            or meta.get('kind') not in ('detail', 'unknown')
            or meta.get('warnings') or follow_content_error(source, None, False)):
        return False
    # Numeric .html articles can have no route classifier. In that case require
    # the article header's complete publication date independently of the column.
    stamp = meta.get('publication_text')
    if stamp or meta.get('kind') == 'unknown':
        digits = re.findall(r'\d+', stamp or '')
        if len(digits) != 3 or tuple(map(int, digits)) != (published.year, published.month, published.day):
            return False
    body = compact(source['text']).replace(compact(title), '').replace(compact(stamp), '')
    if len(body) < 20:
        return False
    return not re.search(r'验证码|请.{0,8}验证|安全验证|访问受限|人机验证|请登录|captcha|verifyyouarehuman|'
                         r'accessdenied|justamoment|challenge-platform', compact(source['text']), re.I)


def registered_mark(page, url, context):
    """Never carry the raw title into the next scheduled job."""
    from .service import compact, _without_contacts
    row = listing_row(page, url, context, mirrored=True)
    if (not row or _without_contacts(row[0]) != row[0]
            or not compact(row[0]).startswith(compact(context['school'] + context['department']))):
        return None
    title, published = row
    return [published.isoformat(), hashlib.sha256(compact(title).encode()).hexdigest()]


def changed_baseline(page, index, url, context):
    from .following import SHANGHAI
    marks = index.get('registered_marks')
    old = marks.get(url) if isinstance(marks, dict) else None
    if not (context.get('since') and index.get('registered') and isinstance(old, list)
            and len(old) == 2 and all(isinstance(x, str) for x in old)
            and re.fullmatch('[0-9a-f]{64}', old[1])):
        return False
    try:
        earlier = date.fromisoformat(old[0])
    except ValueError:
        return False
    current = registered_mark(page, url, context)
    if not current or current[1] == old[1] or old[0] != earlier.isoformat():
        return False
    # With extraction paused the provisional title is also a high-water mark.
    # Permit recovery of that very issue, never a rollback or same-day rename.
    pending = index.get('pending_reissues', {}).get(url)
    if pending and current != pending and (current[0] <= pending[0] or current[1] == pending[1]):
        return False
    published = date.fromisoformat(current[0])
    start = datetime.fromisoformat(context['since']).astimezone(SHANGHAI).date()
    end = datetime.fromisoformat(context['cutoff']).astimezone(SHANGHAI).date()
    return earlier < published <= end and (start <= published or current == pending)


def reissue_columns(context, url):
    # One public address may be listed on two monitored columns. Do not let
    # the last column silently replace the first one's evidence.
    return [key for key, index in context['listings'].items()
            if url in index['baseline'] or url in index['known']]


def confirmed_reissue(page, source, url, context, state, store, owner):
    from .following import SHANGHAI
    from .service import compact
    mark = registered_mark(page, url, context)
    start = datetime.fromisoformat(context['since']).astimezone(SHANGHAI).date()
    if not mark:
        return None
    if mark[0] < start.isoformat():
        # A provisional article may have moved off page one for a day. Only
        # its exact original owner, column, date and title permit restoration.
        with store.db() as db:
            if not exists(db):
                return None
            prior = db.execute('''SELECT title FROM notice_listing_alerts
                WHERE owner=? AND school=? AND department=? AND section=? AND url=? AND published=?''',
                (owner, context['school'], context['department'], page['url'], url, mark[0])).fetchone()
        if not prior or hashlib.sha256(compact(prior[0]).encode()).hexdigest() != mark[1]:
            return None
        context.setdefault('resumed_reissues', {})[url] = mark[0]
    for key in reissue_columns(context, url):
        index = context['listings'][key]
        if (key not in state['sections'] or url not in index['baseline']
                or not changed_baseline(state['sources'][key], index, url, context)
                or registered_mark(state['sources'][key], url, context) != mark):
            return None
    row = listing_row(page, url, context, mirrored=True)
    issuer = compact(context['school'] + context['department'])
    if (row and source.get('_discovery', {}).get('publication_text')
            and compact(row[0]).startswith(issuer)
            and _confirmed_detail(source, url, *row, issuer)):
        return row
    return None


def remember_reissue(context, state, url, parent, *, pending):
    mark = registered_mark(state['sources'][parent], url, context)
    for key in reissue_columns(context, url):
        index = context['listings'][key]
        if pending:
            index.setdefault('pending_reissues', {})[url] = mark
        else:
            index.get('pending_reissues', {}).pop(url, None)
            index['registered_marks'][url] = mark


def reverted_reissues(context, state):
    # Absence from page one is not a withdrawal. Only retire a provisional
    # title if every column explicitly restores the same earlier dated title.
    for key, index in context['listings'].items():
        for url, mark in list(index.get('pending_reissues', {}).items()):
            restored = registered_mark(state['sources'][key], url, context) if key in state['sections'] else None
            if not restored or restored[0] >= mark[0] or restored[1] == mark[1]:
                continue
            columns = reissue_columns(context, url)
            if not columns or not all(
                    parent in state['sections']
                    and context['listings'][parent].get('pending_reissues', {}).get(url) == mark
                    and registered_mark(state['sources'][parent], url, context) == restored for parent in columns):
                continue
            for parent in columns:
                row = context['listings'][parent]
                row['registered_marks'][url] = row['pending_reissues'].pop(url)
            state.setdefault('reverted_titles', {})[url] = mark[0]


def record(db, job, detected_at, zone):
    context, state = job['_follow'], job['_state']
    if not enabled() or not context.get('background') or not context.get('since') or job.get('cancel_requested'):
        return
    quota = job['status'] == 'failed' and job.get('error') == 'MODEL_QUOTA'
    if not quota and (job['status'] not in ('succeeded', 'partial') or job.get('error')):
        return
    if state.get('reverted_titles') and job['status'] == 'succeeded' and exists(db):
        for url, day in state['reverted_titles'].items():
            for key in reissue_columns(context, url):
                db.execute('''DELETE FROM notice_listing_alerts
                    WHERE owner=? AND url=? AND school=? AND department=? AND section=? AND published=?''',
                    (job['_owner'], url, context['school'], context['department'], key, day))
    verified = quota or context.get('official_only')
    key = 'verified_titles' if context.get('official_only') else 'quota_detail' if quota else 'article_redirects'
    targets = state.get(key, {})
    for url, parent in targets.items():
        if parent not in state.get('sections', {}):
            continue
        indexes = context.get('listings', {})
        reissued = verified and state.get('reissue_checked', {}).get(url) == parent
        if not reissued and any(url in index['baseline'] for index in indexes.values()):
            continue
        pending = next((item for item in indexes.get(parent, {}).get('waiting', ())
                        if item['url'] == url and item.get('new_listing')), None)
        if reissued:
            pending = {'since': context['since']}
        if not pending:
            continue
        # Only a real, dated detail read can corroborate a mirrored row.
        stamp = state['sources'].get(url, {}).get('_discovery', {}).get('publication_text')
        mirrored = verified and indexes[parent].get('registered') and stamp
        if context.get('official_only') and url in state.get('second_rows', {}):
            from .official_retry import confirmed_row
            row = confirmed_row(state, context, parent, url, stamp)
        else:
            row = listing_row(state['sources'][parent], url, context, mirrored=mirrored)
        if not row:
            continue
        title, published = row
        issuer = context['school'] + context['department'] if indexes[parent].get('registered') else None
        source = state['sources'].get(url, {})
        if context.get('official_only') and source.get('_discovery', {}).get('kind') in ('attachment_header', 'article_header'):
            from .official_header import matches
            if not matches(context, source, url, row):
                continue
        elif verified and not _confirmed_detail(source, url, title, published, issuer):
            continue
        start = datetime.fromisoformat(pending['since']).astimezone(zone).date()
        end = datetime.fromisoformat(context['cutoff']).astimezone(zone).date()
        if not start <= published <= end:
            continue
        owner = job['_owner']
        previous = db.execute("""SELECT json_extract(body,'$.data.published_on'), json_extract(body,'$.data.school'),
            json_extract(body,'$.data.department') FROM notices WHERE owner=? AND url=?""", (owner, url)).fetchone()
        if previous and not (reissued and previous[0] and previous[0] < published.isoformat()
                             and tuple(previous[1:]) == (context['school'], context['department'])):
            continue
        # Lazy upgrade within finish()'s existing transaction. No executescript
        # here: it would commit an incomplete follow before writing its state.
        db.execute("""CREATE TABLE IF NOT EXISTS notice_listing_alerts(
            owner TEXT NOT NULL,url TEXT NOT NULL,school TEXT NOT NULL,department TEXT NOT NULL,
            section TEXT NOT NULL,title TEXT NOT NULL,published TEXT NOT NULL,detected_at TEXT NOT NULL,
            PRIMARY KEY(owner,url))""")
        if reissued:
            # Only a strictly newer corroborated issue gets a fresh timestamp.
            db.execute('''DELETE FROM notice_listing_alerts
                WHERE owner=? AND url=? AND school=? AND department=? AND section=? AND published<?''',
                (owner, url, context['school'], context['department'], parent, published.isoformat()))
        db.execute("""INSERT INTO notice_listing_alerts VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(owner,url) DO UPDATE SET title=excluded.title
            WHERE school=excluded.school AND department=excluded.department
            AND section=excluded.section AND published=excluded.published""",
            (owner, url, context['school'], context['department'], parent,
             title, published.isoformat(), detected_at))


def promote(db, owner, context, record, detected_at):
    """A recovered article replaces the title alert on the original delivery day."""
    final = record['source']['url']
    url = context.get('original_urls', {}).get(final, final)
    row = db.execute('''SELECT detected_at,published,title FROM notice_listing_alerts
        WHERE owner=? AND url=? AND school=? AND department=?''',
        (owner, url, context['school'], context['department'])).fetchone()
    if row:
        db.execute('DELETE FROM notice_listing_alerts WHERE owner=? AND url=?', (owner, url))
        reissued = context.get('reissued', {}).get(url)
        if reissued:
            from .service import compact
            if reissued == row[1] and compact(record['data']['title']) == compact(row[2]):
                return row[0]
        elif record['revision'] == 1:
            return row[0]
    return detected_at


def entries(db, owner, bounds):
    if not exists(db):
        return
    for row in db.execute("""SELECT title, school, department, published, url, unixepoch(detected_at)
            FROM notice_listing_alerts WHERE owner=? AND unixepoch(detected_at)>=?
            AND unixepoch(detected_at)<? ORDER BY detected_at DESC, rowid DESC""", (owner, *bounds)):
        title, school, department, published, url, stamp = row
        source = f'{school} · {department}栏目 · {published} 发布 · 官网标题'
        yield stamp, title, source, url, 'official', None
