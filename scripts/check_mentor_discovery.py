"""Disposable-account HTTPS checks. --model starts one real paid discovery job."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pwd
import secrets
from time import monotonic
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.mentor_matching.discovery import DiscoveryRequest, DiscoveryStore
from baoyan.modules.profile_intake.store import ProfileStore

def verify_result(result, discipline):
    """Accept both v2 shapes: roster results carry college progress; topic results carry candidates."""
    assert result['status'] in ('succeeded', 'partial'), (
        'Real discovery did not finish: ' + str(result.get('error') or result['status']))
    report = result['result']
    college = report.get('college')
    candidates = report.get('candidates') or []
    usage = report.get('usage') or {}
    assert all(usage.get(name, 0) > 0 for name in ('model_requests', 'audit_requests', 'fetch_requests'))
    if college:
        assert college.get('directory_source_ids') and college.get('profiles_checked', 0) > 0, (
            'Roster result is missing directory progress')
        assert college.get('faculty'), 'Roster result has no reviewed faculty'
        if discipline == 'tianjin':
            assert college.get('school') == '天津大学' and college.get('department') == '化工学院', (
                'Roster result is not from the requested Tianjin college: '
                + str(college.get('school')) + ' ' + str(college.get('department')))
            assert all(person.get('name') for person in college['faculty'])
    else:
        assert candidates, 'Real discovery did not produce verified candidates'
        if discipline == 'tianjin':
            assert all(candidate['school'] == '天津大学' and candidate['department'] == '化工学院'
                       for candidate in candidates)
        assert usage.get('search_requests', 0) > 0
    return college is not None


ORIGIN = 'https://yanluai.cn'
HEADERS = {'Origin': ORIGIN, 'X-Workspace-Client': 'web'}
BASE = '/web-api/mentor-discovery'


async def run(with_model, discipline):
    from check_materials import profile
    if os.geteuid() != 0: raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name, value = line.split('=', 1); os.environ[name.strip()] = value
    service = pwd.getpwnam('yanluai')
    os.initgroups(service.pw_name, service.pw_gid); os.setgid(service.pw_gid); os.setuid(service.pw_uid)
    accounts = Accounts(AccountSettings.from_env())
    root = Path(os.environ['XHS_APP_DATA_DIR'])
    store = DiscoveryStore(root / 'mentor-discovery.sqlite3')
    profiles = ProfileStore(root / 'profile-intake.sqlite3')
    identities = [(uuid4(), f'discovery-smoke-{uuid4().hex}@example.com', secrets.token_urlsafe(32)) for _ in range(2)]
    owners = [str(row[0]) for row in identities]
    result = None
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier, email, password in identities:
                    session.add(User(id=identifier, email=email, display_name='合成导师检索验收', hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN, headers=HEADERS, timeout=30) as client:
                async def login(index):
                    response = await client.post('/web-api/auth/login', data={'username': identities[index][1], 'password': identities[index][2]})
                    assert response.status_code == 204, 'Synthetic login failed'
                await login(0)
                assert (await client.get('/mentor-discovery')).status_code == 200
                caps = await client.get(BASE + '/capabilities')
                assert caps.status_code == 200 and caps.headers['cache-control'] == 'no-store'
                student = profile()
                if discipline == 'sociology':
                    student['background']['major'] = '社会学'
                    student['interests']['custom_topic'] = '数字劳动、劳动社会学与平台治理'
                    student['methods']['accepted_methods'] = ['访谈与田野研究']
                confirmed = await client.post('/web-api/profile-intake/confirm', json={'student_profile': student, 'expected_revision': 0, 'request_id': str(uuid4()), 'confirmed': True, 'data_processing_consent': True})
                assert confirmed.status_code == 200
                if with_model:
                    assert caps.json()['ready'], 'Native provider not configured'
                    goals = {
                        'sociology': '寻找国内大学研究数字劳动或劳动社会学的导师，优先具体教师官网。',
                        'cs': '寻找清华大学或北京大学研究机器学习的导师，读取具体教师官网。',
                        'tianjin': '天津大学化工学院研究分离工程的老师',
                    }
                    body = {'profile_revision': None if discipline == 'tianjin' else 1,
                            'request_id': str(uuid4()), 'question': goals[discipline],
                            'max_searches': 4, 'max_pages': 12 if discipline == 'tianjin' else 6}
                    started = await client.post(BASE + '/jobs', json=body)
                    assert started.status_code == 202, f'Discovery create HTTP{started.status_code}'
                    identifier = started.json()['id']
                    replay = await client.post(BASE + '/jobs', json=body)
                    assert replay.status_code == 202 and replay.json()['id'] == identifier
                    deadline = monotonic() + 510
                    while monotonic() < deadline:
                        read = await client.get(f'{BASE}/jobs/{identifier}')
                        assert read.status_code == 200
                        result = read.json()
                        if result['status'] not in ('queued', 'running'): break
                        await asyncio.sleep(3)
                    assert result is not None, 'Timed out waiting for mentor discovery'
                    verify_result(result, discipline)
                    assert result['request']['profile_revision'] == body['profile_revision']
                    for source in result['result']['sources']:
                        snapshot = await client.get(f"{BASE}/jobs/{identifier}/sources/{source['id']}")
                        assert snapshot.status_code == 403 and snapshot.json()['detail']['code'] == 'ADMIN_REQUIRED'
                else:
                    # No enqueue: validate private routes without spending on provider calls.
                    request = DiscoveryRequest(profile_revision=1, request_id=uuid4(), question='合成隔离验收，不调用模型')
                    local, _ = store.create(owners[0], request, confirmed.json())
                    identifier = local['id']
                    cancelled = await client.post(f'{BASE}/jobs/{identifier}/cancel')
                    assert cancelled.status_code == 200 and cancelled.json()['status'] == 'cancelled'
                await login(1)
                assert (await client.get(BASE + '/jobs')).json() == []
                for path in (f'/jobs/{identifier}', f'/jobs/{identifier}/sources/S1'):
                    assert (await client.get(BASE + path)).status_code == 404
                assert (await client.post(f'{BASE}/jobs/{identifier}/cancel')).status_code == 404
                client.cookies.clear()
                assert (await client.get(BASE + '/jobs')).status_code == 401
                print(json.dumps({
                    'mentor_discovery_cloud_smoke': 'passed', 'account_isolation': True,
                    'discipline': discipline, 'real_model': with_model,
                    'status': result['status'] if result else 'isolation_only',
                    'usage': result['result']['usage'] if result else {},
                    'candidate_count': (len(result['result']['candidates']) + len((result['result'].get('college') or {}).get('faculty') or [])) if result else 0,
                }, ensure_ascii=False))
        finally:
            # Cancel only this run's synthetic jobs, then allow an in-flight request to stop.
            for owner in owners:
                for job in store.list(owner):
                    if job['status'] in ('queued', 'running'): store.action(owner, job['id'])
            deadline = monotonic() + 90
            while any(job['status'] in ('queued', 'running') for owner in owners for job in store.list(owner)) and monotonic() < deadline:
                await asyncio.sleep(2)
            retained = []
            for owner in owners:
                if any(job['status'] in ('queued', 'running') for job in store.list(owner)):
                    retained.append(owner); continue
                with store.db() as db: db.execute('DELETE FROM discovery_jobs WHERE owner=?', (owner,))
                with profiles.connection() as db:
                    for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                        db.execute('DELETE FROM ' + table + ' WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                for identifier, _, _ in identities:
                    if str(identifier) not in retained:
                        await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                        await session.execute(delete(User).where(User.id == identifier))
                await session.commit()
            if retained: print(json.dumps({'cleanup_pending_for_running_synthetic_jobs': retained}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', action='store_true')
    parser.add_argument('--discipline', choices=['sociology', 'cs', 'tianjin'], default='sociology')
    args = parser.parse_args()
    asyncio.run(run(args.model, args.discipline))
