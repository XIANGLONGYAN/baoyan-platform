"""Recovery of suspended periodic jobs must be driven by their subscription."""
import pytest

from baoyan.modules.official_notices import following as f, service, store as storage
from test_notice_quota import STOP, host


def test_disabled_background_failed_job_cannot_requeue_through_history(host):
    host.prepare()
    job = host.tick()
    assert job['error'] == 'MODEL_QUOTA' and not f.read(host.store, 'one')['enabled']
    assert not storage.public_job(job).can_resume
    assert host.store.action('two', job['id'], resume=True) is None
    with pytest.raises(storage.Conflict, match='NOTICE_NOT_RESUMABLE'):
        host.store.action('one', job['id'], resume=True)
    assert host.store.get(job['id'])['status'] == 'failed'


def test_revoked_permission_during_extraction_cannot_send_title(host):
    host.prepare()
    original = host.model

    async def model(config, criteria, page, refs, facts):
        if page['url'] == STOP:
            host.active = False
        return await original(config, criteria, page, refs, facts)

    host.model = model
    job = host.tick()
    assert not any('官网标题' in i.source for i in host.daily())
    assert job['error'] == 'FOLLOW_OWNER_INACTIVE'


@pytest.mark.parametrize('kind, error, expected', [
    ('once', 'MODEL_QUOTA', True),
    ('watch', 'MODEL_QUOTA_OR_AUTH', False),
    ('watch', 'MODEL_INSUFFICIENT_BALANCE', False),
    ('watch', 'MODEL_INVALID_RESULT', True),
    ('follow', 'MODEL_NOT_CONFIGURED', False),
    ('follow', 'OFFICIAL_CONNECTION_FAILED', True),
])
def test_history_visibility_agrees_with_resume_api(tmp_path, kind, error, expected):
    from test_official_notices import setup

    store, job, _ = setup(tmp_path)
    job.update(status='failed', stage='stopped', error=error)
    if kind == 'watch':
        job['watch_id'] = job['id']
    if kind == 'follow':
        job['_follow'] = {'background': True}
    store.save(job)
    assert storage.public_job(job).can_resume is expected
    if expected:
        assert store.action('one', job['id'], resume=True)['status'] == 'queued'
    else:
        with pytest.raises(storage.Conflict, match='NOTICE_NOT_RESUMABLE'):
            store.action('one', job['id'], resume=True)
