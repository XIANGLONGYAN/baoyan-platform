"""A fresh timed follow must not become a paid manual search immediately after save."""
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.information_search import official_direct
from baoyan.modules.official_notices import following, service
from test_notice_quota import DATE, FLAG, SECTION, STOP, TITLE, host


def panel(host, monkeypatch, enqueue, owner='one'):
    monkeypatch.setitem(official_direct._ADMISSIONS, (host.target.school, host.target.department), SECTION)
    class Clock(following.datetime):
        @classmethod
        def now(cls, tz=None):
            return host.clock.astimezone(tz)

    monkeypatch.setattr(following, 'datetime', Clock)
    app = FastAPI()
    app.include_router(following.create_router(host.store, lambda: owner, enqueue))
    return TestClient(app)


def save(host, client, *, periodic=True, enabled=True, explicit=False):
    state = following.read(host.store, 'one')
    target = host.target.model_dump()
    if not explicit:
        target['source_url'] = ''
    response = client.put('/following', json=dict(
        expected_revision=state['revision'], targets=[target], enabled=enabled, periodic=periodic,
        entry_year=2027, schedule=dict(time_of_day='12:00', interval_minutes=10)))
    assert response.status_code == 200
    return response.json()


def complete(host, identifier):
    service.execute(identifier, host.store, engine=lambda job, db: service.run(job, db, web=host, model=host.model))
    job = host.store.get(identifier)
    assert following.finish(host.store, job) is None
    return job


def test_periodic_save_starts_baseline_immediately_then_respects_quota_and_pause(host, monkeypatch):
    queue = []
    client = panel(host, monkeypatch, queue.append)
    result = save(host, client)
    assert result['running'] and result['last_attempt_at'] and result['next_check_at']
    assert len(queue) == 1
    assert client.post('/following/check').status_code == 200 and len(queue) == 1
    first = complete(host, queue.pop())
    assert first['_follow']['background'] and first['status'] == 'succeeded'
    assert host.reads == [SECTION] and not host.calls and not host.daily()
    assert not save(host, client)['running'] and not queue
    host.rows.append((STOP, TITLE + '三', DATE))
    host.limit = STOP
    assert host.tick()['error'] == 'MODEL_QUOTA'
    assert not following.read(host.store, 'one')['enabled'] and not host.tick()
    assert [item.url for item in host.daily()] == [STOP] and not host.daily('two')
    host.limit = None
    assert not save(host, client)['running'] and not queue
    assert not host.tick()['error']
    assert following.feed(host.store, 'one').total == 1
    assert not save(host, client, enabled=False)['enabled'] and not host.tick()


@pytest.mark.parametrize('mode', ['explicit', 'paused', 'manual', 'off', 'inactive', 'database', 'missing'])
def test_periodic_save_does_not_bypass_other_modes(host, monkeypatch, mode):
    queue = []
    client = panel(host, monkeypatch, queue.append)
    if mode == 'off':
        monkeypatch.delenv(FLAG)
    elif mode == 'inactive':
        host.active = False
    elif mode == 'database':
        def unavailable(owner):
            raise sqlite3.OperationalError
        monkeypatch.setattr('baoyan.accounts.can_run_background_job', unavailable)
    elif mode == 'missing':
        monkeypatch.delenv('DEEPSEEK_API_KEY')
        monkeypatch.delenv('MODEL_API_KEY', raising=False)
    result = save(host, client, periodic=mode != 'manual', enabled=mode != 'paused', explicit=mode == 'explicit')
    assert not result['running'] and not queue
    if mode == 'manual':
        assert client.post('/following/check').status_code == 200
        assert len(queue) == 1 and not host.store.get(queue[0])['_follow']['background']
    if mode == 'missing':
        assert client.post('/following/check').status_code == 409


def test_periodic_save_queue_failure_retries_only_with_original_authorization(host, monkeypatch):
    def unavailable(identifier):
        raise RuntimeError

    client = panel(host, monkeypatch, unavailable)
    result = save(host, client)
    assert not result['running'] and result['last_error'] == 'QUEUE_UNAVAILABLE'
    assert not host.reads
    host.active = False
    assert not host.tick() and not host.reads
    host.active = True
    assert host.tick()['status'] == 'succeeded'
    assert host.reads == [SECTION] and not host.calls


def test_mixed_account_quota_stop_does_not_change_another_owners_choice(host, monkeypatch):
    from baoyan.web_sources import WebError

    queue = []
    client = panel(host, monkeypatch, queue.append)
    targets = [dict(school=host.target.school, department=unit)
               for unit in (host.target.department, '未登记学院', '第三学院')]
    spec = dict(enabled=True, periodic=True, targets=targets, entry_year=2027, schedule=dict(interval_minutes=10))
    paused = following.FollowWrite.model_validate(dict(spec, enabled=False, expected_revision=0))
    following.save(host.store, 'two', paused)
    other = following.read(host.store, 'two')
    payload = dict(spec, expected_revision=following.read(host.store, 'one')['revision'])
    assert client.put('/following', json=payload).status_code == 200
    assert len(queue) == 1

    async def search(query):
        raise WebError('MODEL_INSUFFICIENT_BALANCE')

    host.search = search
    jobs = []
    while queue:
        ident = queue.pop()
        service.execute(ident, host.store, engine=lambda job, db: service.run(job, db, web=host, model=host.model))
        job = host.store.get(ident)
        jobs.append(job)
        rest = following.finish(host.store, job)
        if rest:
            queue.append(rest)
    assert [job['error'] for job in jobs] == [None, 'MODEL_QUOTA']
    assert [job['usage']['search_requests'] for job in jobs] == [0, 1]
    assert not following.read(host.store, 'one')['enabled'] and not host.tick()
    assert following.read(host.store, 'two') == other
