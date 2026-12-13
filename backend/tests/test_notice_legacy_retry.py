"""Resuming a stored college watch from before per-listing tracking."""
from datetime import datetime, timedelta, timezone

import pytest

from baoyan.modules.official_notices import following, store as storage
from test_official_notices import data, source


@pytest.mark.parametrize('failure', ['read_failed', 'extraction_failed', 'model_error'])
def test_legacy_failed_detail_is_delivered_once_on_recovery(tmp_path, monkeypatch, failure):
    db = storage.NoticeStore(tmp_path / 'notices.sqlite3')
    db.init()
    now = datetime(2026, 8, 31, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: now.isoformat())
    monkeypatch.setattr(following, 'now', lambda: now.isoformat())
    section = 'https://synthetic.edu.cn/index'
    following.add_verified(db, 'a', following.FollowTarget(
        school='合成大学', department='合成院系', source_url=section))
    detail = source()['url']
    historical = detail + '-old'

    def start():
        _, identifier = following.start(db, 'a', instant=now, background=True)
        job = db.claim(identifier)
        job.update(status='succeeded', stage='complete')
        job['_state'] = {'sections': {section: {}}, 'processed': [section, detail, historical],
                         'sources': {section: {'_discovery': {'links': [
                             {'url': url, 'role': 'detail'} for url in (historical, detail)]}}}}
        return job

    def complete(job):
        db.save(job)
        assert following.finish(db, job) is None

    # The earlier check succeeded. The next legacy job found two links, but
    # one failed. At that time jobs had no _follow.listings metadata.
    initial = start()
    initial['_state']['sources'][section]['_discovery']['links'].pop()
    complete(initial)
    now += timedelta(days=1)
    legacy = start()
    legacy['_follow'].pop('listings', None)
    legacy['trace'] = [{'step': failure, 'url': detail}]
    legacy['warnings'] = ['OFFICIAL_CONNECTION_FAILED']
    if failure == 'model_error':
        legacy.update(status='failed', error='WEB_UNAVAILABLE', warnings=[], trace=[])
        state = legacy['_state']
        state['sources'][detail] = source()
        state.update(processed=[section], pending=['detail', 'other'], refs={
            'detail': dict(url=detail, role='detail', from_url=section),
            'other': dict(url=historical, role='detail', from_url=section)})
    complete(legacy)
    assert not following.feed(db, 'a').total

    for _ in range(2):
        now += timedelta(days=1)
        db = storage.NoticeStore(db.path)
        db.init()
        db.recover()
        job = start()
        for url in (historical, detail):
            row, changed = db.upsert('a', source() | {'url': url}, data(), [], None)
            job['notice_ids'].append(row['id'])
            job['trace'].append(dict(step='saved', notice_id=row['id'], revision=row['revision'], changed=changed))
        complete(job)
        feed = following.feed(db, 'a')
        assert feed.total == feed.unread == 1
        assert feed.items[0].notice.source.url == detail
        assert not following.feed(db, 'b').total
