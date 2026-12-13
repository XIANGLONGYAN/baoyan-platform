"""Shanghai clock scheduling, independent from page loads and manual checks."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from baoyan.modules.official_notices import following as f, store as storage


NOON = datetime(2026, 12, 12, 4, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    monkeypatch.setattr(f, 'now', lambda: (NOON - timedelta(hours=2)).isoformat())
    db = storage.NoticeStore(tmp_path / 'notice.sqlite3')
    db.init()
    return db


def configure(store, owner, **options):
    targets = [f.FollowTarget(school='合成大学', department=f'学院{i}') for i in range(3)]
    request = dict(expected_revision=f.read(store, owner)['revision'], periodic=True,
                   entry_year=2027, schedule=f.NoticeSchedule(), targets=targets)
    return f.save(store, owner, f.FollowWrite(**(request | options)))


def finish_check(store, job_id):
    # The worker finished its reads. Persist a successful section per school.
    while job_id:
        job = store.get(job_id)
        job.update(status='succeeded', stage='completed')
        job['_state']['sources'] = {'source': {}}
        with store.db() as db:
            db.execute("UPDATE notice_jobs SET status='succeeded',body=? WHERE id=?",
                       (f.dump(job), job_id))
        job_id = f.finish(store, job)


def tick(store, instant, enqueue=lambda _: None, **options):
    return f.dispatch_due(store, enqueue, instant=instant, owner_active=lambda _: True, **options)


@pytest.mark.parametrize('minutes,offset', [(720, 12), (1440, 24), (10080, 168)])
def test_calendar_not_postponed_by_page_open(store, minutes, offset):
    state = configure(store, 'one', schedule={'interval_minutes': minutes})
    assert state['next_check_at'] == NOON.isoformat()
    first = tick(store, NOON - timedelta(hours=2))
    assert first
    finish_check(store, first)
    _, manual = f.start(store, 'one', instant=NOON - timedelta(minutes=1))
    assert manual
    finish_check(store, manual)
    assert tick(store, NOON - timedelta(microseconds=1)) is None
    noon = tick(store, NOON.astimezone(f.SHANGHAI))
    assert noon
    finish_check(store, noon)
    assert tick(store, NOON + timedelta(minutes=1)) is None
    assert f.read(store, 'one')['next_check_at'] == (NOON + timedelta(hours=offset)).isoformat()


def test_missed_slot_runs_once_after_restart_and_preserves_cadence(store):
    configure(store, 'one', schedule={'interval_minutes': 97})
    finish_check(store, tick(store, NOON - timedelta(hours=1)))
    late = NOON + timedelta(minutes=97 * 41 + 8)
    reopened = storage.NoticeStore(store.path)
    queued = []
    identifier = tick(reopened, late, queued.append)
    assert queued == [identifier]
    finish_check(reopened, identifier)
    assert not tick(reopened, late + timedelta(minutes=1))
    assert f.read(store, 'one')['next_check_at'] == (NOON + timedelta(minutes=97 * 42)).isoformat()


def test_reenable_reschedule_and_legacy_clients(store):
    configure(store, 'one')
    finish_check(store, tick(store, NOON - timedelta(hours=1)))
    modified = configure(store, 'one', schedule={'time_of_day': '11:57'})
    assert modified['last_attempt_at'] and modified['checked'] == 3
    assert modified['next_check_at'] == (NOON - timedelta(minutes=3)).isoformat()
    disabled = configure(store, 'one', periodic=False, schedule=modified['schedule'])
    assert not disabled.get('next_check_at') and not tick(store, NOON)
    enabled = f.save(store, 'one', f.FollowWrite(expected_revision=disabled['revision'],
        periodic=True, entry_year=2027, targets=[
            {k: row[k] for k in ('school', 'department', 'source_url')} for row in disabled['targets']]))
    assert enabled['schedule'] == modified['schedule']
    assert enabled['next_check_at'] == modified['next_check_at']


def test_failed_dispatch_retries_same_slot_then_returns_to_noon(store):
    configure(store, 'one')
    finish_check(store, tick(store, NOON - timedelta(hours=1)))
    def fail(_):
        raise RuntimeError('queue down')
    assert tick(store, NOON, fail)
    retry = tick(store, NOON + timedelta(minutes=1))
    assert retry
    finish_check(store, retry)
    assert f.read(store, 'one')['next_check_at'] == (NOON + timedelta(days=1)).isoformat()
    assert not tick(store, NOON + timedelta(minutes=2))


def test_simultaneous_owners_dispatch_bounded_batches(store):
    owners = [f'account-{n}' for n in range(7)]
    for owner in owners:
        configure(store, owner)
        finish_check(store, tick(store, NOON - timedelta(minutes=40)))
    queued = []
    tick(store, NOON, queued.append, batch_limit=5)
    assert len(queued) == 5
    tick(store, NOON + timedelta(minutes=1), queued.append, batch_limit=5)
    assert len(queued) == 7
    assert sorted(store.get(identifier)['_owner'] for identifier in queued) == owners
    for identifier in queued:
        finish_check(store, identifier)
    assert not tick(store, NOON + timedelta(minutes=2))


@pytest.mark.parametrize('trigger', ['manual', 'periodic', 'inactive', 'status_unavailable'])
def test_saved_result_precedes_a_competing_start(store, monkeypatch, trigger):
    import sqlite3
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import service
    from test_official_notices import source, data

    def enabled(owner):
        assert owner == 'one'
        if trigger == 'status_unavailable':
            raise sqlite3.OperationalError
        return trigger != 'inactive'

    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    configure(store, 'one')
    finish_check(store, tick(store, NOON - timedelta(hours=1)))
    identifier = tick(store, NOON)

    async def extract(job, db):
        record, changed = db.upsert('one', source(), data(), [], None)
        job['_state']['sources'] = {'source': {}}
        job['notice_ids'].append(record['id'])
        job['trace'].append(dict(step='saved', notice_id=record['id'], revision=record['revision'], changed=changed))

    service.execute(identifier, store, engine=extract)
    saved = store.get(identifier)
    assert saved['status'] == 'succeeded' and not f.feed(store, 'one').total
    monkeypatch.setattr(accounts, 'can_run_background_job', enabled)
    if trigger == 'periodic':
        queue = []
        next_id = tick(store, NOON + timedelta(days=1), queue.append)
        assert queue == [next_id]
    else:
        _, next_id = f.start(store, 'one', instant=NOON + timedelta(seconds=1))
    # The delayed original worker arriving now cannot deliver a duplicate,
    # advance a second target or queue the next college again.
    assert f.finish(store, saved) is None
    assert not f.feed(store, 'other').total
    state = f.read(store, 'one')
    if trigger in ('inactive', 'status_unavailable'):
        assert state['last_error'] == ('FOLLOW_OWNER_INACTIVE' if trigger == 'inactive'
                                       else 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE')
        assert not state['running'] and not next_id and not f.feed(store, 'one').total
        return
    assert next_id and state['checked'] == 1 and state['targets'][1]['last_job_id'] == next_id
    assert store.queued_ids() == [next_id]
    finish_check(store, next_id)
    assert f.read(store, 'one')['checked'] == 3
    assert f.feed(store, 'one').total == 1


def test_invitation_baseline_does_not_delay_or_repeat_daily_checks(store):
    configure(store, 'one')
    finish_check(store, tick(store, NOON))
    prior = f.read(store, 'one')
    invitation = f.FollowTarget(school='合成大学', department='新增学院')
    f.add_verified(store, 'one', invitation)
    f.add_verified(store, 'one', invitation)
    key = tick(store, NOON + timedelta(hours=1))
    assert key and store.get(key)['_follow']['department'] == invitation.department
    finish_check(store, key)
    state = f.read(store, 'one')
    assert state['next_check_at'] == prior['next_check_at']
    assert state['targets'][:-1] == prior['targets'] and state['targets'][-1]['last_success_at']
    assert not tick(store, NOON + timedelta(hours=2))
    finish_check(store, tick(store, NOON + timedelta(days=1)))
    assert f.read(store, 'one')['checked'] == 4


def test_invitation_does_not_enable_paused_subscriptions(store):
    configure(store, 'one', periodic=False)
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='新增学院'))
    assert not tick(store, NOON + timedelta(days=1))
    assert not f.read(store, 'one')['periodic']


def test_invitation_during_queue_retry_preserves_unfinished_schools(store):
    configure(store, 'one')

    def unavailable(key):
        raise RuntimeError('offline')

    tick(store, NOON, unavailable)
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='新增学院'))
    finish_check(store, tick(store, NOON + timedelta(minutes=1)))
    state = f.read(store, 'one')
    assert state['checked'] == 4 and all(t['last_success_at'] for t in state['targets'])
    assert not tick(store, NOON + timedelta(hours=1))


@pytest.mark.parametrize('payload', [
    dict(time_of_day='24:00'), dict(time_of_day='12:65'), dict(time_of_day='7:00'),
    dict(interval_minutes=True), dict(interval_minutes=0), dict(interval_minutes=525601),
])
def test_reject_invalid_calendar(payload):
    with pytest.raises(ValidationError):
        f.NoticeSchedule(**payload)


@pytest.mark.parametrize('scenario', ['manual_first', 'manual_last', 'resave', 'pause', 'replace'])
def test_failed_invitation_baseline_remains_due_until_dispatched(store, scenario):
    def unavailable(_):
        raise RuntimeError('offline')

    configure(store, 'one')
    finish_check(store, tick(store, NOON))
    invited = f.FollowTarget(school='合成大学', department='新增学院')
    f.add_verified(store, 'one', invited)
    later = NOON + timedelta(hours=1)
    if scenario.startswith('manual'):
        _, key = f.start(store, 'one', instant=later)
        if scenario == 'manual_last':
            for _ in range(3):
                job = store.get(key)
                job.update(status='succeeded', stage='completed')
                job['_state']['sources'] = {'source': {}}
                with store.db() as db:
                    db.execute("UPDATE notice_jobs SET status='succeeded',body=? WHERE id=?", (f.dump(job), key))
                key = f.finish(store, job)
        f.enqueue_check(store, key, unavailable)
    else:
        tick(store, later, unavailable)
        targets = [f.FollowTarget(school='合成大学', department=f'学院{i}') for i in range(3)]
        if scenario == 'replace':
            invited = f.FollowTarget(school='合成大学', department='替换学院')
        configure(store, 'one', targets=[*targets, invited], periodic=scenario != 'pause')
    key = tick(store, later + timedelta(minutes=1))
    if scenario == 'pause':
        assert not key and not tick(store, later + timedelta(days=1))
        return
    assert key and store.get(key)['_follow']['department'] == invited.department
    assert store.get(key)['_follow']['background']
    finish_check(store, key)
    assert all(t['last_success_at'] for t in f.read(store, 'one')['targets'])
    assert f.read(store, 'one')['next_check_at'] == (NOON + timedelta(days=1)).isoformat()
    assert not tick(store, later + timedelta(hours=1))
