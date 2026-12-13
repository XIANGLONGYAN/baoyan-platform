import pytest
from test_notice_registered import configure
from test_notice_quota import host, SECTION
from baoyan.modules.official_notices import api, service
from baoyan.modules.information_search.followed_directory import verified_url
from baoyan.modules.message_sources import latest
from fastapi import FastAPI
from fastapi.testclient import TestClient


def directory(host, owner='one'):
    return verified_url(host.store, owner, host.target.school, host.target.department, 'synthetic.edu.cn')


def test_registered_baseline_and_repeat_are_complete_without_archived_details(host, monkeypatch, tmp_path):
    configure(host, monkeypatch)
    app = FastAPI()
    app.include_router(api.create_router(host.store, None, None, lambda: 'one', lambda _: None))
    app.include_router(latest.create_router(host.store, tmp_path/'following.db', tmp_path/'messages.db', lambda: 'one'))
    with TestClient(app) as client:
        for _ in range(2):
            job = host.tick()
            api_job = client.get('/web-api/notices/jobs/' + job['id']).json()
            target = client.get('/web-api/notices/following').json()['targets'][0]
            assert target['last_job_id'] == job['id'] and target['last_success_at'] and not target['last_error']
            assert not api_job['notice_ids'] and api_job['source_count'] == 1
            assert client.get('/web-api/notices/following/feed').json()['total'] == 0
            assert not client.get('/web-api/information-messages/latest?channel=official').json()['items']
            assert client.get('/web-api/notices/records').json()['total'] == 0
            assert (api_job['status'], directory(host)) == ('succeeded', SECTION)
            assert not directory(host, 'two')
    assert host.reads == [SECTION, SECTION] and not host.calls


@pytest.mark.parametrize('case', ['limited', 'truncated', 'revoked'])
def test_incomplete_registered_checks_do_not_authorize_supplemental_search(host, monkeypatch, case):
    configure(host, monkeypatch)
    assert host.tick()['status'] == 'succeeded'
    original = host.read

    async def read(url):
        if case == 'limited':
            raise service.WebError('OFFICIAL_RATE_LIMITED')
        page = await original(url)
        if case == 'truncated':
            page['text_truncated'] = True
        else:
            host.active = False
        return page

    host.read = read
    job = host.tick()
    if case == 'revoked':
        assert job['status'] == 'failed' and job['error'] == 'FOLLOW_OWNER_INACTIVE'
    else:
        assert job['status'] == 'partial' and job['warnings']
    assert not directory(host) and not host.daily()
