"""Offline subscriber clock: resuming an original is not a full publication scan."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


@pytest.mark.parametrize('case', [
    'daily', 'half_day', 'weekly', 'several_slots', 'concurrent', 'still_blocked', 'new_challenge',
    'on_time', 'already_scanned', 'imminent', 'paused', 'removed', 'cancel_during_read', 'inactive',
    'restart_imminent', 'rescheduled', 'changed_before_resume', 'delayed_worker', 'reschedule_during_read',
])
def test_resume_catches_one_missed_publication_scan(tmp_path, monkeypatch, case):
    slot = int(datetime(2026, 12, 13, 12, tzinfo=timezone(timedelta(hours=8))).timestamp())
    start = slot - 300
    now = start
    monkeypatch.setattr(time, 'time', lambda: now)
    for name, value in [('SELECTED_IDS', '[]'), ('UNIVERSITY_ACCOUNTS', '{}'), ('PUBLIC_SOURCE_PAGES', '{}')]:
        monkeypatch.setenv('BAOYAN_WECHAT_' + name, value)
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    path = tmp_path / 'follows.sqlite'
    store = Store(path)
    owner = 'alice'
    publisher = 'synthetic01'
    fid = store.add(owner, 'wechat', 'biz:' + publisher, '保研人',
                    dict(name='保研人', publisher_id=publisher, unlisted_publisher=True),
                    enabled=True, recurring_on_create=True)
    period = {'half_day': 43200, 'weekly': 604800}.get(case, 86400)
    if period != 86400:
        store.set_schedule(owner, fid, {'time_of_day': '12:00', 'interval_minutes': period // 60})
    old, first, later = ['https://mp.weixin.qq.com/s/notice' + str(i) for i in range(3)]
    published = {old: start - 1, first: start + 5, later: start + 120}
    batch = [first]
    blocked = {first}
    reads = Counter()
    searches = []

    async def search(self, query, **kwargs):
        searches.append(query)
        return [{'title': '通知', 'url': url} for url in batch]

    def read(url, **kwargs):
        reads[url] += 1
        if url in blocked:
            raise WebError('VERIFICATION_REQUIRED')
        if url == later and case == 'cancel_during_read':
            assert store.toggle(owner, fid, False)
        if url == later and case == 'reschedule_during_read':
            assert store.set_schedule(owner, fid, {'time_of_day':'16:00', 'interval_minutes':1440})
        return dict(title='通知' + url[-1], text='原文', publisher='保研人', publisher_id=publisher,
                    publisher_alias='', article_key=(publisher, url[-1], '1'), published_at=published[url])

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)

    def tick(verification=None, active=True):
        return follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False, clock=lambda: now,
                                     verification=verification, wechat_only=True, owner_active=lambda u: active)

    def inbox():
        with store.database() as db:
            return [row['url'] for row in db.execute('SELECT owner,url FROM wechat_inbox ORDER BY url')
                    if row['owner'] == owner]

    def resume():
        target = store.list(owner)[0]['verification']
        token = target['token']
        assert target['url'] == first
        assert store.resume_verification(owner, fid, token) == 'ok'
        assert tick((owner, fid, token))
        assert not tick((owner, fid, token))

    now = slot if period != 86400 or case == 'already_scanned' else start + 60
    assert tick() and not inbox()
    batch[:] = [later, first, old]
    missed = slot + (period if period != 86400 else 0)
    if case == 'several_slots':
        missed += 4 * period
    now = missed + 30
    if case == 'still_blocked':
        resume()
        assert not inbox() and not tick()
        now += 20
    if case == 'on_time':
        now = slot - 10
    if case == 'imminent':
        now = slot + period - 30
    if case == 'changed_before_resume':
        assert store.set_schedule(owner, fid, {'time_of_day':'16:00', 'interval_minutes':1440})
    searches.clear()
    blocked.clear()
    resume()
    assert inbox() == [first] and not searches
    if case in ('on_time', 'already_scanned', 'imminent'):
        assert not tick()
        assert store.list(owner)[0]['due'] == (slot if case == 'on_time' else slot + period)
        return
    if case in ('rescheduled','changed_before_resume'):
        if case == 'rescheduled':
            assert store.set_schedule(owner, fid, {'time_of_day':'16:00', 'interval_minutes':1440})
        assert not tick() and not searches and store.list(owner)[0]['due'] == slot + 4 * 3600
        return
    assert store.list(owner)[0]['due'] == missed + period
    assert store.list(owner)[0]['verification'] is None
    if case == 'restart_imminent':
        now = missed + period - 60
        assert not tick() and not searches
        missed += period
        now = missed
    if case == 'delayed_worker':
        missed += period
        now = missed + 60
    if case in ('paused', 'removed'):
        assert store.toggle(owner, fid, False) if case == 'paused' else store.remove(owner, fid)
        assert not tick() and not searches
        assert later not in inbox()
        return
    if case == 'new_challenge':
        blocked.add(later)
    if case == 'concurrent':
        with ThreadPoolExecutor(max_workers=3) as pool:
            assert sum(pool.map(lambda _: tick(), range(3))) == 1
    else:
        assert tick(active=case != 'inactive')
    if case == 'reschedule_during_read':
        assert later not in inbox() and not tick() and store.list(owner)[0]['due'] == slot + 4 * 3600
        return
    if case in ('cancel_during_read', 'inactive'):
        assert later not in inbox() and not tick()
        assert not store.list(owner)[0]['enabled']
        return
    if case == 'new_challenge':
        target = store.list(owner)[0]['verification']
        assert target['url'] == later and not tick()
        blocked.clear()
        assert store.resume_verification(owner, fid, target['token']) == 'ok'
        assert tick((owner, fid, target['token']))
    assert not tick() and searches and inbox() == [first, later]
    assert store.list(owner)[0]['due'] == missed + period
    assert reads[first] == (3 if case == 'still_blocked' else 2)
    now = missed + period
    assert tick() and not tick() and inbox() == [first, later]
    assert store.list(owner)[0]['due'] == missed + 2 * period
