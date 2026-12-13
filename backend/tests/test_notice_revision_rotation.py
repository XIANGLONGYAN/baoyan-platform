from datetime import datetime, timedelta, timezone

import baoyan.accounts as accounts
from baoyan.modules.official_notices import following, service, store
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import TEXT, data, source


def test_confirmed_revision_rotates_without_displacing_new_or_retry(tmp_path, monkeypatch):
    clock = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(store, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(following, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    db = store.NoticeStore(tmp_path / 'notices')
    db.init()
    section = source()['url']
    sibling = section + '/other'
    for url, department in [(section, '合成院系'), (sibling, '另一学院')]:
        following.add_verified(db, 'one', following.FollowTarget(
            school='合成大学', department=department, source_url=url))
    earlier = [section + f'/old{i}' for i in range(7)]
    tracked = section + '/current'
    incoming = [section + f'/fresh{i}' for i in range(12)]
    unavailable = set()
    revision = ''
    calls = []

    class Web:
        async def read(self, url):
            calls.append(url)
            if url in (section, sibling):
                department = '合成院系' if url == section else '另一学院'
                links = [{'url': key, 'role': 'detail', 'label': f'报名通知 {clock.day}'}
                         for key in (listing if url == section else [sibling + '/current'])]
                return source() | {'url': url, '_discovery': {
                    'kind': 'section', 'identity_text': '合成大学' + department, 'links': links}}
            if url in unavailable:
                raise service.WebError('OFFICIAL_HTTP_ERROR')
            body = TEXT + ('\n另一学院' if url.startswith(sibling) else '\n合成院系')
            return source(body + (revision if url == tracked else '')) | {'url': url}

    async def model(config, criteria, page, refs, facts):
        item = data()
        item.published_on = item.published_quote = None
        if page['url'].startswith(sibling):
            item.department = '另一学院'
        return PageExtraction(notice=item, follow_refs=[]), {}, 'fixture'

    def tick():
        nonlocal clock
        calls.clear()
        identifier = following.dispatch_due(db, lambda _: None, instant=clock)
        assert identifier
        while identifier:
            service.execute(identifier, db, engine=lambda job, conn: service.run(job, conn, web=Web(), model=model))
            job = db.get(identifier)
            assert job['usage']['fetch_requests'] <= 8
            identifier = following.finish(db, job)
        assert len(calls) == 10 and calls[-2:] == [sibling, sibling + '/current']
        assert following.read(db, 'one')['checked'] == 2
        assert not following.feed(db, 'other').total
        clock += timedelta(days=1)
        return following.feed(db, 'one')

    listing = earlier
    assert tick().total == 0
    listing = [tracked] + earlier
    item, = tick().items
    assert db.read_notice('one', item.notice.id)
    listing = earlier + [tracked]
    revision = '\n面试地点更正。'
    for _ in range(3):
        feed = tick()
    assert feed.total == feed.unread == 1 and feed.items[0].kind == 'updated'
    assert feed.items[0].notice.revision == 2
    assert db.read_notice('one', item.notice.id)
    assert tick().unread == 0
    # Five new links and two retry links consume the entire next batch.
    unavailable = set(incoming[:2])
    listing = incoming[:7] + earlier + [tracked]
    assert tick().total == 6
    assert set(calls[1:8]) == set(incoming[:7])
    unavailable.clear()
    listing = incoming[7:] + earlier + [tracked]
    assert tick().total == 13
    assert set(calls[1:8]) == set(incoming[:2] + incoming[7:])


def test_rotation_drops_redirects_and_never_promotes_unread_archives():
    from baoyan.modules.official_notices.follow_index import previous_lists, prioritize

    section = source()['url']
    active, retired, redirected, unknown = [section + '/' + name for name in ('active', 'retired', 'redirect', 'old')]
    index = dict(known=[unknown, retired, redirected, active], baseline=[], waiting=[],
                 review=[redirected, retired, active])
    follow = dict(background=True, cutoff='2026-09-02T12:00:00+08:00',
                  since='2026-09-01T12:00:00+08:00', listings={section: index})
    state = dict(sections={section: {}}, processed=[section, redirected, active],
                 sources={section: {'url': section}}, confirmed_details=[active])
    history = previous_lists(dict(_follow=follow, _state=state, trace=[]))
    assert history[section]['review'] == [retired, active]
    links = [dict(role='detail', url=url, label='报名通知') for url in [unknown, redirected, active]]
    ranked = prioritize(dict(_follow=follow, _state=state), section, links)
    assert [item['url'] for item in ranked] == [active, unknown, redirected]
