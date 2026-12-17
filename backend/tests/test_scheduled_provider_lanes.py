from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from threading import Barrier, Event
from types import SimpleNamespace

import pytest

from baoyan.modules.message_sources import scheduled as plan, scheduled_sources as jobs
from baoyan.modules.official_notices.store import NoticeStore


def test_slow_keyword_does_not_hold_shared_worker_across_ticks(tmp_path, monkeypatch):
    from huey.consumer import Worker
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.settings import Settings

    queue, _ = build_queue(Settings(tmp_path, 'x' * 32))
    entered, release = Event(), Event()
    calls = []

    def controlled(*args, lane):
        calls.append(lane)
        if lane == 'xiaohongshu':
            entered.set()
            assert release.wait(10)

    monkeypatch.setattr(jobs, 'dispatch', controlled)

    def tick(minute):
        task = next(t for t in queue.read_periodic(datetime(2026, 12, 14, 12, minute))
                    if t.name == 'baoyan.message_sources.scheduled_keywords')
        return queue.execute(task)

    with ThreadPoolExecutor(max_workers=1) as worker:
        try:
            first = worker.submit(tick, 0)
            assert entered.wait(4)
            futures = first.result(timeout=2)
            assert len(futures) == 3
            for check in futures[:2]:
                check.result(timeout=3)
            again = worker.submit(tick, 1).result(timeout=2)
            assert len(again) == 2
            for check in again:
                check.result(timeout=3)
            assert sorted(calls) == ['web', 'web', 'xiaohongshu', 'zhihu', 'zhihu']
            release.set()
            futures[-1].result(timeout=3)
            for check in worker.submit(tick, 2).result(timeout=2):
                check.result(timeout=3)
            assert calls.count('xiaohongshu') == 2
        finally:
            release.set()
            Worker(queue, Event(), 0.1, 1, 1).shutdown()
            queue.storage.close()


def test_failed_lane_reopens_without_leaking_error_detail(tmp_path, monkeypatch, caplog):
    calls = []

    def controlled(*args, lane):
        if lane == 'zhihu':
            calls.append(lane)
            if len(calls) == 1:
                raise RuntimeError('private detail')

    monkeypatch.setattr(jobs, 'dispatch', controlled)
    settings = SimpleNamespace(data_dir=tmp_path)
    pool = jobs.KeywordDispatch()
    try:
        first = pool.submit(settings)
        with pytest.raises(RuntimeError):
            first[1].result(timeout=3)
        for check in pool.submit(settings):
            check.result(timeout=3)
        assert calls == ['zhihu', 'zhihu']
        assert 'private detail' not in caplog.text
    finally:
        pool.close()


def test_slow_source_does_not_block_two_other_deliveries(tmp_path, monkeypatch):
    db = tmp_path/'message-sources.sqlite3'
    notices = NoticeStore(tmp_path/'official-notices.sqlite3')
    notices.init()
    monkeypatch.delenv('BAOYAN_MESSAGE_DB', raising=False)
    rule = plan.Rule(enabled=True, keywords=['招生'], scopes=[plan.Scope(school='天津大学')], time_of_day='12:00')
    channels = {'web', 'zhihu', 'diandian'}
    now = 1000
    for channel in channels:
        plan.save(db, 'a', channel, rule, now)
    seen = []
    ready = Barrier(3, timeout=6)

    async def collect(settings, owner, source, scope, keyword):
        seen.append(source)
        ready.wait()
        if now == 1000:
            return []
        return [(source, '招生', 'https://example.org/' + source, '天津大学')]

    settings = SimpleNamespace(data_dir=tmp_path)
    monkeypatch.setattr(jobs, 'dispatch', partial(plan.dispatch, clock=lambda: now, owner_active=lambda owner: True))
    monkeypatch.setattr(jobs, 'collect', collect)
    pool = jobs.KeywordDispatch()

    def tick():
        for check in pool.submit(settings):
            check.result(timeout=10)

    try:
        tick()
        assert len(seen) == 3 and set(seen) == channels
        assert not plan.state(db, notices, 'a').items
        now = next(r.due for r in plan.state(db, notices, 'a').channels if r.enabled)
        tick()
        tick()
    finally:
        pool.close()
    assert not pool.submit(settings)
    assert len(seen) == 6
    assert {r.channel for r in plan.state(db, notices, 'a').items} == channels
