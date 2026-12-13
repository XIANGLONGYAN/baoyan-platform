from datetime import date, timedelta

import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following, reader, service, title_alerts
from test_notice_quota import BASE, DATE, SECTION, TITLE, host
from test_notice_registered import configure

SECOND = SECTION.replace('list.htm', 'other.htm')
OLD = (BASE, TITLE + '一', '2026-08-31')
A = (BASE, TITLE + '二', DATE)
B = (BASE, TITLE + '三', '2026-09-02')
C = (BASE, TITLE + '四', '2026-09-03')


def setup(host, monkeypatch, double=False):
    configure(host, monkeypatch)
    original, extract = host.read, host.model
    if double:
        monkeypatch.setitem(official_direct._ADMISSIONS_EXTRA, (host.target.school, host.target.department), SECOND)
    host.other = None

    async def read(url):
        if url == SECOND:
            from test_notice_title_alerts import listing
            host.reads.append(url)
            return dict(listing(host.other or host.rows), url=SECOND)
        if url != BASE:
            return await original(url)
        host.reads.append(url)
        _, label, stamp = host.rows[0]
        html = (f'<title>{label}</title><div class="article-header"><div class="article-submit">'
                f'<span class="article-date">发布日期：{stamp}</span></div></div>'
                f'<h1>{label}</h1><p>发布时间：{stamp}</p>'
                '<p>申请对象须具备推免资格，材料提交要求请自行核对。申请截止时间为2026年9月25日17:00。</p>')
        return reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html.encode()))

    async def model(config, criteria, page, refs, facts):
        result, usage, name = await extract(config, criteria, page, refs, facts)
        _, label, stamp = host.rows[0]
        result.notice.title = label
        result.notice.identity_evidence = [label]
        result.notice.year_quote = label
        result.notice.published_on = date.fromisoformat(stamp)
        result.notice.published_quote = '发布时间：' + stamp
        return result, usage, name

    host.read, host.model = read, model
    assert host.tick()['status'] == 'succeeded'
    assert not host.daily()


def row(host):
    with host.store.db() as db:
        if title_alerts.exists(db):
            return db.execute('SELECT title,published,detected_at FROM notice_listing_alerts WHERE owner=? AND url=?',
                              ('one', BASE)).fetchone()


def run(host, item, *, limited=False, advance=False):
    if advance:
        host.clock += timedelta(days=1)
    if not following.read(host.store, 'one')['enabled']:
        host.save()
    host.rows = [item]
    host.limit = BASE if limited else None
    job = host.tick()
    return job


def test_prior_archived_issue_is_distinct_from_new_quota_title(host, monkeypatch):
    setup(host, monkeypatch)
    assert run(host, A)['status'] == 'succeeded'
    record = host.store.notice('one', None, url=BASE)
    assert host.store.read_notice('one', record['id'])
    assert run(host, B, limited=True, advance=True)['error'] == 'MODEL_QUOTA'
    assert [item.title for item in host.daily()] == [B[1]]
    older = host.store.notice('one', None, url=BASE)
    assert not older['unread'] and older['data']['title'] == A[1]
    assert run(host, B, advance=True)['status'] == 'succeeded'
    assert not row(host) and not host.daily()
    feed = following.feed(host.store, 'one')
    assert feed.total == feed.unread == 1 and feed.items[0].notice.data.title == B[1]
    assert host.store.notice('one', record['id'], 1)['data']['title'] == A[1]


@pytest.mark.parametrize('last', [B, C])
def test_newer_reissues_during_quota_replace_the_pending_title_only(host, monkeypatch, last):
    setup(host, monkeypatch)
    for item in [A, B]:
        assert run(host, item, limited=True, advance=item == B)['error'] == 'MODEL_QUOTA'
        alert = row(host)
        assert tuple(alert[:2]) == item[1:] and [i.title for i in host.daily()] == [item[1]]
        assert not host.daily('two')
        assert run(host, item, limited=True)['error'] == 'MODEL_QUOTA'
        assert tuple(row(host)) == tuple(alert)
    assert run(host, last, advance=True)['status'] == 'succeeded'
    assert not row(host)
    assert [item.title for item in host.daily()] == ([C[1]] if last == C else [])
    assert following.feed(host.store, 'one').total == 1
    assert host.store.notice('one', None, url=BASE)['data']['title'] == last[1]


def test_reverted_to_original_does_not_keep_stale_title(host, monkeypatch):
    setup(host, monkeypatch)
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    assert run(host, OLD)['status'] == 'succeeded'
    assert not row(host) and not host.daily() and not following.feed(host.store, 'one').total


def test_two_sections_do_not_replay_same_issue(host, monkeypatch):
    setup(host, monkeypatch, double=True)
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    assert run(host, A, advance=True)['status'] == 'succeeded'
    assert not host.daily() and not row(host)
    assert run(host, A)['status'] == 'succeeded'
    assert host.calls == [BASE, BASE] and following.feed(host.store, 'one').total == 1


def test_restoring_previous_quota_issue_retires_newer_title_without_republishing(host, monkeypatch):
    setup(host, monkeypatch)
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    assert run(host, B, limited=True, advance=True)['error'] == 'MODEL_QUOTA'
    assert run(host, A)['status'] == 'succeeded'
    assert not host.daily() and not row(host)
    assert run(host, B)['status'] == 'succeeded'
    assert not host.daily() and not following.feed(host.store, 'one').total
    assert host.calls == [BASE, BASE]


def test_mismatched_columns_and_same_day_revisions_cannot_replace_a_title(host, monkeypatch):
    setup(host, monkeypatch, double=True)
    host.other = [OLD]
    assert run(host, A)['warnings']
    assert not host.calls and not host.daily()
    host.other = None
    assert run(host, A, limited=True)['error'] == 'MODEL_QUOTA'
    stamp = tuple(row(host))
    assert run(host, (BASE, TITLE + '同日改字', DATE))['status'] == 'succeeded'
    assert tuple(row(host)) == stamp
    assert run(host, A)['status'] == 'succeeded'
    assert run(host, A)['status'] == 'succeeded'
    assert host.calls == [BASE, BASE]
