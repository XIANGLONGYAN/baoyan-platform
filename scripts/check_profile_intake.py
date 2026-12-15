#!/usr/bin/env python3
"""Live deployment smoke with disposable synthetic users; never logs credentials.

Run as the server operator after activating a release. It touches only UUIDs
created by this invocation and removes their sessions, profiles and AI records.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.profile_intake.store import ProfileStore

ORIGIN = 'https://yanluai.cn'
HEADERS = {'Origin': ORIGIN, 'X-Workspace-Client': 'web'}


async def check_model(client):
    ai_body = {'payload': {'major': '计算机科学与技术'}, 'consent': True, 'request_id': str(uuid4())}
    response = await client.post('/web-api/profile-intake/assist/suggest-fields', json=ai_body)
    assert response.status_code == 200 and response.json().get('field_ids'), 'Live DeepSeek call did not complete'
    usage = response.json().get('model_usage', {}).get('token_usage', {})
    print(json.dumps({'live_deepseek': True, 'token_usage': usage}))


async def check_legacy_mentor(client):
    mentor = await client.post('/web-api/mentor-matching/start', json={'profile_revision': 1})
    assert mentor.status_code == 200, 'Mentor start failed'
    run_id = mentor.json()['id']
    for _ in range(55):
        response = await client.get('/web-api/mentor-matching/runs/' + run_id)
        assert response.status_code == 200, 'Mentor polling failed'
        result = response.json()
        if result.get('status') in {'complete', 'failed', 'awaiting_clarification'}:
            break
        await asyncio.sleep(2)
    print(json.dumps({'mentor_state': result.get('status'), 'error': result.get('error'), 'steps': [item.get('step') for item in result.get('trace', [])]}, ensure_ascii=True))
    reopened = await client.post('/web-api/mentor-matching/start', json={'profile_revision': 1})
    assert reopened.status_code == 200 and reopened.json()['id'] == run_id, 'Same-version reopening failed'
    assert result.get('status') == 'complete' and result.get('report', {}).get('candidates'), 'Live mentor workflow did not complete'
    print(json.dumps({'mentor_cloud_smoke': 'passed', 'candidates': len(result['report']['candidates'])}))


async def smoke(scope='all'):
    if os.geteuid() != 0:
        raise RuntimeError('Run this synthetic check as the deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name, value = line.split('=', 1)
            os.environ[name.strip()] = value
    accounts = Accounts(AccountSettings.from_env())
    profiles = ProfileStore(Path(os.environ['XHS_APP_DATA_DIR']) / 'profile-intake.sqlite3')
    identities = [(uuid4(), f'profile-smoke-{uuid4().hex}@example.com', secrets.token_urlsafe(32)) for _ in range(2)]
    owners = [str(row[0]) for row in identities]
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier, email, password in identities:
                    session.add(User(id=identifier, email=email, display_name='合成部署验收',
                                     hashed_password=PasswordHelper().hash(password),
                                     is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN, headers=HEADERS, timeout=85) as client:
                async def login(index):
                    _, email, password = identities[index]
                    response = await client.post('/web-api/auth/login', data={'username': email, 'password': password})
                    assert response.status_code == 204, 'Synthetic sign-in failed'

                await login(0)
                response = await client.get('/web-api/profile-intake/original/state')
                assert response.status_code == 200 and response.json()['latest'] is None
                if scope in ('model', 'all'):
                    assert response.json()['ai']['ready'] is True, 'Profile AI configuration is not enabled'
                state = {'questionnaire': {'v': 6, 'data': {'background': {'school': '部署验收虚构大学'}}, 'feedback': {}, 'resume': {}, 'ai_consent': False}, 'page': 0, 'remember': False}
                response = await client.post('/web-api/profile-intake/original/draft', json={'state': state, 'expected_revision': 0})
                assert response.status_code == 200 and response.json()['draft_revision'] == 1
                profile = {
                    'application': {'progress': ['正在了解学校和导师']}, 'path': {'accepted_paths': ['学术型硕士']},
                    'goal': {'goals': ['找到方向契合的导师']},
                    'background': {'school': '部署验收虚构大学', 'major': '计算机', 'entry_year': 2027, 'qualification': '尚未确认，较有把握'},
                    'english': {'languages': ['暂无可补充信息']}, 'experience': {'status': '暂无相关经历'},
                    'interests': {'clarity': '已有明确想法', 'custom_topic': '开放环境机器学习', 'future_goal': {'priority_domains': ['机器学习']}}, 'methods': {'accepted_methods': ['计算模拟与算法研究']},
                    'transition': {'cross_scope': '本专业及相近领域'}, 'career': {'routes': ['尚未确定，希望保留选择']},
                    'priorities': {'selected': ['研究方向与问题契合']}, 'location': {'mode': '全国均可'},
                    'strategy': {'strategy': '暂不确定，希望系统建议'}, 'constraints': {'mode': '暂无硬性条件'},
                }
                body = {'profile': {'student_profile': profile, 'raw_answers': state['questionnaire']['data']}, 'state': state,
                        'expected_revision': 0, 'request_id': str(uuid4()), 'confirmed': True, 'data_processing_consent': True}
                response = await client.post('/web-api/profile-intake/original/confirm', json=body)
                assert response.status_code == 200 and response.json()['profile_revision'] == 1, 'Profile confirmation failed'
                first = response.json()
                repeated = await client.post('/web-api/profile-intake/original/confirm', json=body)
                assert repeated.status_code == 200 and repeated.json() == first, 'Idempotent retry failed'
                if scope in ('model', 'all'):
                    await check_model(client)
                if scope in ('legacy-mentor', 'all'):
                    await check_legacy_mentor(client)
                await client.post('/web-api/auth/logout')
                await login(1)
                state_response = await client.get('/web-api/profile-intake/original/state')
                assert state_response.json()['latest'] is None and state_response.json()['state'] is None
                assert (await client.get('/web-api/profile-intake/original/revisions/1')).status_code == 404
                await client.post('/web-api/auth/logout')
                assert (await client.get('/web-api/profile-intake/original/state')).status_code == 401
                assert (await client.get('/application-profile')).status_code == 200
                print(json.dumps({'profile_cloud_smoke': 'passed', 'account_isolation': True,
                                  'draft_confirm_history': True, 'scope': scope}))
        finally:
            with profiles.connection() as connection:
                for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                    for owner in owners:
                        connection.execute(f'DELETE FROM {table} WHERE owner=?', (owner,))
            mentor_db = profiles.path.with_name('mentor-matching.sqlite3')
            if mentor_db.exists():
                import sqlite3
                with sqlite3.connect(mentor_db) as connection:
                    for owner in owners:
                        connection.execute('DELETE FROM runs WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                for identifier, _, _ in identities:
                    await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                    await session.execute(delete(User).where(User.id == identifier))
                await session.commit()
            print(json.dumps({'synthetic_users_and_records_removed': True}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=['profile', 'model', 'legacy-mentor', 'all'], default='all')
    asyncio.run(smoke(parser.parse_args().scope))
