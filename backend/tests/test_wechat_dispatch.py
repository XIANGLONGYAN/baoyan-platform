"""Real SQLite Huey clocks and leases, isolated owners and no external accounts."""
from datetime import datetime, timedelta, timezone
from functools import partial
from threading import Event, Lock
import time

from huey.consumer import Worker
import pytest

from baoyan.jobs import build_queue
from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import LEASE_SECONDS, MAX_WECHAT_CHECKS, Store
from baoyan.modules.xiaohongshu.settings import Settings
from test_wechat_school_lookup import BASE, source


NOON = datetime(2026, 12, 12, 12, 0, tzinfo=timezone(timedelta(hours=8)))


def tick(queue, minute=0):
    when = NOON + timedelta(minutes=minute)
    task, = [item for item in queue.read_periodic(when) if item.name == 'baoyan.information_search.follows']
    return queue.execute(task)


def wait(checks):
    for check in checks:
        check.result(timeout=10)


def stop(queue):
    Worker(queue, Event(), 0.1, 1, 1).shutdown()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = [int(NOON.timestamp())]
    monkeypatch.setattr(time, 'time', lambda: clock[0])
    monkeypatch.setattr(follow_runner, 'run_due', partial(
        follow_runner.run_due, clock=lambda: clock[0], owner_active=lambda _: True))
    settings = Settings(data_dir=tmp_path, api_key='x' * 32)
    queues = [build_queue(settings)[0] for _ in range(2)]
    store = Store(tmp_path / 'information-follows.sqlite3')

    def add(owner, count):
        ids = []
        for index in range(count):
            publisher = f'testbiz{index}'
            ids.append(store.add(owner, 'wechat', 'biz:' + publisher, publisher, {
                'publisher_id': publisher, 'name': publisher, 'unlisted_publisher': True,
            }, enabled=True, recurring_on_create=True))
        return ids

    yield queues, store, add, clock
    for queue in queues:
        stop(queue)


def test_noon_starts_five_serial_checks_without_blocking_huey_or_repeating(setup, monkeypatch):
    (queue, standby), store, add, clock = setup
    ids = add('alice', 5)
    started, release = Event(), Event()
    seen = []

    async def collect(follow, **_):
        seen.append(follow['id'])
        started.set()
        assert release.wait(8)
        return [], None

    monkeypatch.setattr(follow_runner, 'collect', collect)
    clock[0] -= 60
    wait(tick(queue, -1))
    assert not seen
    clock[0] += 60
    checks = tick(queue)
    try:
        assert started.wait(3)
        wait(tick(standby))
        assert len(seen) == 1
        assert any(not check.done() for check in checks)
    finally:
        release.set()
    wait(checks)
    clock[0] += 60
    wait(tick(queue, 1))
    assert sorted(seen) == sorted(ids)
    assert {r['due'] for r in store.list('alice')} == {int(NOON.timestamp()) + 86400}


def test_all_publishers_deliver_across_ticks_with_one_challenge(setup, source, monkeypatch):
    (queue, standby), store, add, clock = setup
    _, state, _ = source
    add('alice', 30)
    add('bob', 1)
    for index in range(30):
        publisher = f'testbiz{index}'
        state.publishers[str(100 + index)] = (publisher, publisher)
    state.blocked.add(BASE + '117')
    original = follow_runner.search_wechat

    async def search(query, *, publisher_id, **options):
        slug = 100 + int(publisher_id.removeprefix('testbiz'))
        urls = (BASE + str(slug),)
        if '229' in state.publishers and slug == 129:
            urls = (BASE + '229', *urls)
        return await original(query, publisher_id=publisher_id, direct_urls=urls, **options)

    monkeypatch.setattr(follow_runner, 'search_wechat', search)
    noon = clock[0]
    state.stamp = noon + 15
    expected = {BASE + slug for slug in state.publishers} - state.blocked
    for day in range(2):
        if day:
            state.publishers['229'] = state.publishers['129']
            state.published['229'] = noon + 86400 + 15
            expected.add(BASE + '229')
        for minute in range(1, 9):
            clock[0] = noon + day * 86400 + minute * 60
            wait(tick(queue if minute % 2 else standby, day * 1440 + minute))
        rows = store.list('alice')
        blocked, = [row for row in rows if row['verification']]
        assert blocked['error'] == 'VERIFICATION_REQUIRED'
        assert len(rows) == 30
        assert sum(row['due'] == noon + (day + 1) * 86400 for row in rows) == 29
        assert all(row['enabled'] and not row['error'] for row in rows if row != blocked)
        with store.database() as db:
            inbox = db.execute('SELECT owner,url FROM wechat_inbox').fetchall()
        assert len(inbox) == len(expected) + 1
        assert {row['url'] for row in inbox if row['owner'] == 'alice'} == expected
        assert [row['url'] for row in inbox if row['owner'] == 'bob'] == [BASE + '100']
    assert state.originals.count(BASE + '117') == 1


def test_global_slot_limit_and_shutdown_leave_unclaimed_work_for_restart(setup, monkeypatch):
    (queue, standby), store, add, _ = setup
    ids = [fid for owner in ('alice', 'bob', 'carol') for fid in add(owner, 1)]
    started, release, lock = Event(), Event(), Lock()
    seen = []

    async def collect(follow, **_):
        with lock:
            seen.append(follow['id'])
            if len(seen) == MAX_WECHAT_CHECKS:
                started.set()
        assert release.wait(8)
        return [], None

    monkeypatch.setattr(follow_runner, 'collect', collect)
    checks = tick(queue)
    try:
        assert started.wait(3)
        assert tick(queue) == ()
        wait(tick(standby))
        assert len(seen) == MAX_WECHAT_CHECKS
        stop(queue)
    finally:
        release.set()
    wait(checks)
    assert len(seen) == MAX_WECHAT_CHECKS
    wait(tick(standby, 1))
    assert sorted(seen) == sorted(ids)


def test_expired_claim_resumes_once_and_stale_worker_cannot_overwrite(setup, monkeypatch):
    (queue, standby), store, add, clock = setup
    fid, = add('alice', 1)
    abandoned = store.claim(now=clock[0], wechat_only=True)
    seen = []

    async def collect(follow, **_):
        seen.append(follow['id'])
        return [], None

    monkeypatch.setattr(follow_runner, 'collect', collect)
    stop(queue)
    clock[0] += LEASE_SECONDS - 1
    wait(tick(standby, 1))
    assert not seen
    clock[0] += 1
    wait(tick(standby, 2))
    store.finish(abandoned, [], 'VERIFICATION_REQUIRED', now=clock[0], pause=True)
    assert seen == [fid]
    saved, = store.list('alice')
    assert saved['enabled'] and saved['error'] is None and saved['verification'] is None


def test_queued_verification_only_rechecks_target_once(setup, monkeypatch):
    (queue, standby), store, add, clock = setup
    add('alice', 2)
    initial = store.claim(now=clock[0], wechat_only=True)
    initial['verification_url'] = 'https://mp.weixin.qq.com/s/blocked'
    store.finish(initial, [], 'VERIFICATION_REQUIRED', now=clock[0], pause=True)
    request = ('alice', initial['id'], initial['lease_token'])
    assert store.resume_verification(*request) == 'ok'
    seen = []

    async def collect(follow, **_):
        seen.append((follow['id'], follow['verification_retry_url']))
        return [], None

    monkeypatch.setattr(follow_runner, 'collect', collect)
    for instance in (queue, standby):
        instance.verification_enqueue(*request)
        wait(instance.execute(instance.dequeue()))
    assert seen == [(initial['id'], initial['verification_url'])]
    assert sum(r['last_checked'] is None for r in store.list('alice')) == 1


def test_noon_fifo_submits_publishers_before_blocking_keyword_search(setup):
    (queue, _), *_ = setup
    for task in queue.read_periodic(NOON):
        queue.enqueue(task)
    pending = [task.name for task in queue.pending()]
    assert pending.index('baoyan.information_search.follows') < pending.index('baoyan.message_sources.scheduled_keywords')


@pytest.mark.parametrize('edit', ['schedule', 'pause', 'remove'])
def test_inflight_edit_cannot_free_owner_slot_until_request_returns(setup, monkeypatch, edit):
    (queue, standby), store, add, clock = setup
    ids = add('alice', 2)
    seen, started, release = [], Event(), Event()

    async def collect(follow, **_):
        seen.append(follow['id'])
        if len(seen) == 1:
            started.set()
            assert release.wait(8)
            return [], 'VERIFICATION_REQUIRED'
        return [], None

    monkeypatch.setattr(follow_runner, 'collect', collect)
    checks = tick(queue)
    try:
        assert started.wait(3)
        if edit == 'schedule':
            assert store.set_schedule('alice', seen[0], dict(time_of_day='13:00', interval_minutes=1440))
        elif edit == 'pause':
            assert store.toggle('alice', seen[0], False)
        else:
            assert store.remove('alice', seen[0])
        wait(tick(standby))
        assert len(seen) == 1
    finally:
        release.set()
    wait(checks)
    assert sorted(seen) == sorted(ids)
    assert all(not item['verification'] for item in store.list('alice'))
    if edit == 'schedule':
        assert next(item for item in store.list('alice') if item['id']==seen[0])['due'] == clock[0] + 3600


def test_old_slot_release_does_not_displace_new_claim_after_crash(setup):
    _, store, add, clock = setup
    add('alice', 2)
    old = store.claim(now=clock[0], wechat_only=True)
    store.remove('alice', old['id'])
    assert store.claim(now=clock[0], wechat_only=True) is None
    clock[0] += LEASE_SECONDS
    current = store.claim(now=clock[0], wechat_only=True)
    assert current
    store.finish(old, [], None, now=clock[0])
    add('alice', 2)
    assert store.claim(now=clock[0], wechat_only=True) is None
    store.defer_busy(current, now=clock[0])
    assert store.claim(now=clock[0], wechat_only=True)
