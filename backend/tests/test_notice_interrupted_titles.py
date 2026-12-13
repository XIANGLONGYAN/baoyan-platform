"""A stopped title check cannot acknowledge an undelivered article."""
import asyncio
from datetime import timedelta

import pytest

from baoyan.modules.official_notices import following as f, service
from test_notice_official_only import complete, panel
from test_notice_quota import DATE, STOP, TITLE, host


@pytest.mark.parametrize('stage', ['checkpoint', 'before_commit', 'timeout', 'second_crash', 'queued'])
def test_unfinished_title_waits_for_next_authorized_check(host, panel, stage, monkeypatch):
    panel(official_only=True)
    complete(host)
    old = f.read(host.store, 'one')['targets'][0]['last_success_at']
    host.rows.append((STOP, TITLE+'三', DATE))
    host.clock += timedelta(days=1)
    queue = []
    assert f.dispatch_due(host.store, queue.append, instant=host.clock)
    identifier = queue.pop()

    async def run(job, store):
        await service.run(job, store, web=host, model=host.model)
        assert STOP in job['_state']['verified_titles']
        if stage == 'before_commit':
            store.action('one', identifier)
        elif stage == 'timeout':
            raise TimeoutError

    if stage == 'checkpoint':
        save = host.store.save

        def interrupt(job):
            if job['_state'].get('verified_titles') and job['status'] == 'running':
                host.store.action('one', identifier)
            save(job)

        with monkeypatch.context() as scoped:
            scoped.setattr(host.store, 'save', interrupt)
            service.execute(identifier, host.store, engine=run)
    elif stage == 'second_crash':
        asyncio.run(run(host.store.claim(identifier), host.store))
        assert host.store.recover() == 1 and host.store.queued_ids() == [identifier]
        assert host.store.claim(identifier)
        assert host.store.recover() == 1
    elif stage == 'queued':
        host.store.action('one', identifier)
    else:
        service.execute(identifier, host.store, engine=run)
    job = host.store.get(identifier)
    assert job['status'] == ('interrupted' if stage in ('timeout', 'second_crash') else 'cancelled')
    assert not f.finish(host.store, job)
    host.store.recover()
    assert not host.store.queued_ids() and not host.daily()
    assert f.read(host.store, 'one')['targets'][0]['last_success_at'] == old
    reads = list(host.reads)
    panel(periodic=False)
    assert not host.tick()
    panel()
    host.active = False
    assert not host.tick()
    assert host.reads == reads and not host.daily()
    host.active = True
    assert host.tick()['status'] == 'succeeded'
    assert host.reads[len(reads):].count(STOP) == 1
    assert [item.url for item in host.daily()] == [STOP]
    assert host.tick()['status'] == 'succeeded'
    assert [item.url for item in host.daily()] == [STOP]
    assert not host.daily('two') and not host.calls
